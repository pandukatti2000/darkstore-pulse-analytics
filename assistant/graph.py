"""The Ask DarkStore LangGraph.

    understand -> (out of scope) -> answer (polite refusal)
               -> retrieve -> generate_sql -> validate -> execute -> answer
                                                 |  fail     | fail
                                                 v           v
                                               repair (max MAX_REPAIRS) -> validate

Conversation memory: a checkpointer stores the state per thread_id, so follow-ups like
"and for Whitefield?" are rewritten into standalone questions by the understand step.
"""
import re
import time
import uuid
from typing import Annotated, Literal, Optional

import psycopg2
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from assistant import knowledge, prompts
from assistant.config import MAX_REPAIRS, MAX_TOKENS, OPENAI_MODEL, ROWS_SHOWN_TO_LLM, require
from assistant.db import run_query
from assistant.sql_guard import check_sql


# --------------------------------------------------------------------------- state & schemas
class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]   # conversation history (persisted per thread)
    question: str
    standalone_question: str
    in_scope: bool
    reason: str
    context: list                              # retrieved chunk texts
    sources: list                              # retrieved chunk sources (for the UI / eval)
    sql: str
    notes: str
    chart: dict                                # chart the user asked for: kind, x, y, color (UI draws it)
    error: Optional[str]
    error_log: list                            # every validation/DB error this turn (for debugging + eval)
    attempts: int                              # repair attempts used this turn
    columns: list
    rows: list
    answer: str
    steps: list                                # node trail for debugging


class Understanding(BaseModel):
    in_scope: bool = Field(description="Can this be answered from the DarkStore Pulse 2025 data?")
    standalone_question: str = Field(description="The question rewritten to stand alone.")
    reason: str = Field(description="One short sentence explaining the decision.")


class SqlDraft(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT statement.")
    notes: str = Field(description="Assumptions or interpretation, one sentence; empty if none.")
    chart: Literal["auto", "bar", "line", "area", "pie", "scatter", "none"] = Field(
        "auto", description="Chart type if the user asked for a chart/plot/graph, else 'auto'.")
    chart_x: str = Field("", description="Output column for the x axis (or pie labels); empty for auto.")
    chart_y: str = Field("", description="Output column for the y axis (or pie values); empty for auto.")
    chart_color: str = Field("", description="Optional output column that splits the chart into series.")


def _chart(draft: SqlDraft):
    return {"kind": draft.chart, "x": draft.chart_x, "y": draft.chart_y, "color": draft.chart_color}


def _llm(node):
    require("OPENAI_API_KEY")
    return ChatOpenAI(model=OPENAI_MODEL, temperature=0, max_tokens=MAX_TOKENS[node],
                      timeout=30, max_retries=2)


# --------------------------------------------------------------------------- nodes
def understand(state: State):
    history = state.get("messages", [])[:-1][-6:]      # last 3 exchanges, excluding the new message
    convo = "\n".join(f"{'User' if isinstance(m, HumanMessage) else 'Assistant'}: {m.content}"
                      for m in history) or "(no earlier turns)"
    out = _llm("understand").with_structured_output(Understanding).invoke([
        SystemMessage(prompts.UNDERSTAND),
        HumanMessage(f"Conversation so far:\n{convo}\n\nNew message: {state['question']}"),
    ])
    # Reset per-turn fields (the checkpointer keeps the previous turn's values otherwise).
    return {"in_scope": out.in_scope, "standalone_question": out.standalone_question, "reason": out.reason,
            "sql": "", "notes": "", "chart": {}, "error": None, "attempts": 0, "columns": [], "rows": [],
            "context": [], "sources": [], "error_log": [], "steps": ["understand"]}


def retrieve(state: State):
    chunks = knowledge.retrieve(state["standalone_question"])
    return {"context": [c.text for c in chunks], "sources": [c.source for c in chunks],
            "steps": state["steps"] + ["retrieve"]}


def _system_for_sql():
    # Static text first, so OpenAI's automatic prompt caching can reuse this prefix across calls.
    return SystemMessage(prompts.GENERATE_RULES.format(schema=knowledge.schema_context()))


def generate_sql(state: State):
    draft = _llm("generate").with_structured_output(SqlDraft).invoke([
        _system_for_sql(),
        HumanMessage(prompts.GENERATE_HUMAN.format(context="\n\n---\n\n".join(state["context"]),
                                                   question=state["standalone_question"])),
    ])
    return {"sql": draft.sql, "notes": draft.notes, "chart": _chart(draft), "error": None,
            "steps": state["steps"] + ["generate_sql"]}


def repair(state: State):
    draft = _llm("generate").with_structured_output(SqlDraft).invoke([
        _system_for_sql(),
        HumanMessage(prompts.REPAIR_HUMAN.format(context="\n\n---\n\n".join(state["context"]),
                                                 question=state["standalone_question"],
                                                 sql=state["sql"], error=state["error"])),
    ])
    return {"sql": draft.sql, "notes": draft.notes, "chart": _chart(draft), "error": None,
            "attempts": state.get("attempts", 0) + 1,
            "steps": state["steps"] + ["repair"]}


def validate(state: State):
    result = check_sql(state["sql"])
    if result.ok:
        return {"sql": result.sql, "steps": state["steps"] + ["validate"]}
    err = f"Rejected by validator: {result.error}"
    return {"error": err, "error_log": state.get("error_log", []) + [err],
            "steps": state["steps"] + ["validate:rejected"]}


def result_warning(sql, cols, rows):
    """Cheap, deterministic checks for results that are valid SQL but almost certainly the wrong
    answer. A warning sends the query back to the repair step (within MAX_REPAIRS)."""
    # AVG()/SUM() over zero matching rows returns one row of NULLs, which is the same "nothing matched"
    if not rows or (len(rows) == 1 and all(v is None for v in rows[0])):
        return empty_result_warning(sql)
    # Shares/rates only: growth, lift and change percentages can legitimately exceed 100%.
    share_cols = [i for i, c in enumerate(cols)
                  if any(k in c.lower() for k in ("pct", "share", "percent"))
                  and not any(k in c.lower() for k in ("growth", "lift", "change", "diff", "vs"))]
    if len(rows) == 1 and any(rows[0][i] is not None and abs(float(rows[0][i]) - 100) < 1e-9
                              for i in share_cols):
        return ("a share came out as exactly 100%, which usually means the denominator was filtered to the "
                "same group as the numerator. Compute the share over the WHOLE total (or use a view that "
                "already holds the share).")
    for row in rows:
        for i in share_cols:
            if row[i] is not None and float(row[i]) > 100.5:
                return (f"{cols[i]} = {row[i]} is above 100%. Columns ending in _pct are already percentages; "
                        "do not multiply them by 100.")
    low = " ".join(sql.lower().split())
    if "order by" in low and " desc" in low and "nulls last" not in low:
        if any(v is None for v in rows[0]):
            return ("the top-ranked row has NULL values. PostgreSQL sorts NULLs first with DESC; use "
                    "NULLS LAST or exclude rows where the ranking column is NULL.")
    return None


# store_name = 'Hebbal' / ILIKE 'Hebbal' (no wildcard): store names are 'DarkStore Pulse Hebbal', so these
# filters can never match. Names of the city itself are not in any store name or locality.
_EXACT_STORE_NAME = re.compile(r"store_name\s*(?:=|i?like)\s*'([^'%]*)'", re.IGNORECASE)
_CITY_FILTER = re.compile(r"(?:store_name|locality)\s*i?like\s*'[^']*(?:bengaluru|bangalore)[^']*'", re.IGNORECASE)


def empty_result_warning(sql):
    """0 rows is a legitimate answer ("no stores in the North-East zone"), so only flag the two
    filters that can never match the data."""
    m = _EXACT_STORE_NAME.search(sql)
    if m and not m.group(1).lower().startswith("darkstore pulse"):
        return (f"0 rows: store_name never equals '{m.group(1)}' (names look like 'DarkStore Pulse "
                f"{m.group(1)}'). Filter on core.stores.locality ILIKE '{m.group(1)}' instead.")
    if _CITY_FILTER.search(sql):
        return ("0 rows: every store is in Bengaluru, so the city name is not in store names or localities. "
                "For an area of the city JOIN mart.store_zones (is_north / is_south / is_east / is_west or "
                "zone); otherwise drop the city filter.")
    return None


def execute(state: State):
    try:
        cols, rows = run_query(state["sql"])
        warning = result_warning(state["sql"], cols, rows)
        if warning:
            err = f"Result check failed: {warning}"
            return {"columns": cols, "rows": rows, "error": err,
                    "error_log": state.get("error_log", []) + [err], "steps": state["steps"] + ["execute:suspect"]}
        return {"columns": cols, "rows": rows, "steps": state["steps"] + ["execute"]}
    except psycopg2.Error as e:
        msg = (e.pgerror or str(e)).strip().splitlines()[0]
        err = f"Database error: {msg}"
        return {"error": err, "error_log": state.get("error_log", []) + [err],
                "steps": state["steps"] + ["execute:error"]}


def _as_table(cols, rows):
    head = " | ".join(cols)
    body = "\n".join(" | ".join("" if v is None else str(v) for v in r) for r in rows)
    return f"{head}\n{body}"


def answer(state: State):
    steps = state.get("steps", []) + ["answer"]
    if not state.get("in_scope"):
        text = prompts.REFUSAL.format(reason=state.get("reason", ""))
    elif state.get("error") and not state.get("rows"):
        text = ("Sorry, I couldn't build a working query for that after "
                f"{state.get('attempts', 0)} repair attempt(s). Last problem: {state['error']} "
                "Try rephrasing, or ask about a specific metric, store or month.")
    else:
        rows = state["rows"]
        shown = rows[:ROWS_SHOWN_TO_LLM]
        truncated = f", first {len(shown)} shown" if len(rows) > len(shown) else ""
        msg = _llm("answer").invoke([
            SystemMessage(prompts.ANSWER),
            HumanMessage(prompts.ANSWER_HUMAN.format(
                question=state["standalone_question"],
                notes=(state.get("notes") or "none") + (f" WARNING: {state['error']} Say the result may be "
                                                         "unreliable." if state.get("error") else ""),
                n_rows=len(rows), truncated=truncated, table=_as_table(state["columns"], shown))),
        ])
        text = msg.content
    return {"answer": text, "messages": [AIMessage(text)], "steps": steps}


# --------------------------------------------------------------------------- routing
def after_understand(state: State):
    return "retrieve" if state["in_scope"] else "answer"


def after_check(next_node):
    def route(state: State):
        if not state.get("error"):
            return next_node
        return "repair" if state.get("attempts", 0) < MAX_REPAIRS else "answer"
    return route


def build_graph(checkpointer=None):
    g = StateGraph(State)
    for name, fn in [("understand", understand), ("retrieve", retrieve), ("generate_sql", generate_sql),
                     ("validate", validate), ("execute", execute), ("repair", repair), ("answer", answer)]:
        g.add_node(name, fn)
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", after_understand, ["retrieve", "answer"])
    g.add_edge("retrieve", "generate_sql")
    g.add_edge("generate_sql", "validate")
    g.add_conditional_edges("validate", after_check("execute"), ["execute", "repair", "answer"])
    g.add_conditional_edges("execute", after_check("answer"), ["answer", "repair"])
    g.add_edge("repair", "validate")
    g.add_edge("answer", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


# --------------------------------------------------------------------------- usage tracking & entry point
class UsageTracker(BaseCallbackHandler):
    """Counts chat-model calls and tokens for one question (embeddings are counted in knowledge.py)."""

    def __init__(self):
        self.calls = self.input_tokens = self.output_tokens = self.cached_tokens = 0

    def on_llm_end(self, response, **kwargs):
        self.calls += 1
        usage = (response.llm_output or {}).get("token_usage") or {}
        self.input_tokens += usage.get("prompt_tokens", 0)
        self.output_tokens += usage.get("completion_tokens", 0)
        self.cached_tokens += (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0


def ask(graph, question, thread_id, metadata=None, run_id=None):
    """Run one turn. Returns a plain dict for the UI / eval."""
    tracker = UsageTracker()
    embed_before = dict(knowledge.EMBED_STATS)
    run_id = run_id or uuid.uuid4()
    t0 = time.perf_counter()
    state = graph.invoke(
        {"messages": [HumanMessage(question)], "question": question},
        config={"configurable": {"thread_id": thread_id}, "callbacks": [tracker], "run_id": run_id,
                "run_name": "ask_darkstore", "tags": ["ask_darkstore"], "metadata": metadata or {}},
    )
    return {
        "run_id": str(run_id),
        "question": question,
        "standalone_question": state.get("standalone_question"),
        "in_scope": state.get("in_scope"),
        "answer": state.get("answer"),
        "sql": state.get("sql") if state.get("in_scope") else "",
        "notes": state.get("notes"),
        "chart": state.get("chart") or {},
        "columns": state.get("columns", []),
        "rows": state.get("rows", []),
        "error": state.get("error"),
        "attempts": state.get("attempts", 0),
        "error_log": state.get("error_log", []),
        "sources": state.get("sources", []),
        "steps": state.get("steps", []),
        "latency_s": round(time.perf_counter() - t0, 2),
        "usage": {"llm_calls": tracker.calls, "input_tokens": tracker.input_tokens,
                  "output_tokens": tracker.output_tokens, "cached_input_tokens": tracker.cached_tokens,
                  "embedding_calls": knowledge.EMBED_STATS["calls"] - embed_before["calls"],
                  "embedding_tokens": knowledge.EMBED_STATS["tokens"] - embed_before["tokens"]},
    }
