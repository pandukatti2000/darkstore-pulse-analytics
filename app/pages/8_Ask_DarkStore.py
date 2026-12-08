import datetime as dt
import sys
import threading
import uuid

import pandas as pd
import streamlit as st

from lib.ask_charts import KINDS, build, default_spec, numeric_columns, tidy
from lib.data import ROOT
from lib.theme import SERIES, SERIES_DARK
from lib.ui import chart, is_dark, page_header

sys.path.insert(0, str(ROOT))            # so "assistant" (repo root package) is importable
import settings  # noqa: E402  (.env locally, Streamlit secrets when deployed)
from assistant.config import DAILY_QUESTION_CAP, SESSION_QUESTION_CAP  # noqa: E402
from assistant.demo import DEMO_QUESTIONS, cached_answer, load_demo_answers  # noqa: E402

page_header("Ask DarkStore", "Ask a question about the 2025 data in plain English.")

st.caption("Ask for a chart in your question (\"…as a pie chart\", \"plot monthly GMV\"), or switch the chart "
           "type under any answer. A LangGraph assistant writes one SQL query, checks it (single SELECT on `core`/`mart` only), "
           "and runs it as a **read-only** database role with a 5-second timeout and a 200-row cap. "
           "The question and up to 30 result rows are sent to OpenAI to write the answer.")

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
demo_answers = load_demo_answers()
live_enabled = bool(settings.get("OPENAI_API_KEY") and settings.get("READONLY_DATABASE_URL"))


@st.cache_resource
def graph():
    from assistant.graph import build_graph
    return build_graph()                  # one in-memory checkpointer per server process


@st.cache_resource
def daily_usage():
    """Custom-question counter shared by every visitor of this app process (resets each IST day
    and whenever the app restarts). A soft cap; the hard limit is the OpenAI project budget."""
    return {"day": None, "count": 0, "lock": threading.Lock()}


def take_daily_slot():
    u = daily_usage()
    with u["lock"]:
        today = dt.datetime.now(IST).date()
        if u["day"] != today:
            u["day"], u["count"] = today, 0
        if u["count"] >= DAILY_QUESTION_CAP:
            return False
        u["count"] += 1
        return True


def chart_controls(df: pd.DataFrame, result: dict):
    """Chart for one answer, with a type switch and axis pickers. Re-drawing uses the rows already
    fetched, so changing the chart never calls the API or the database."""
    spec = default_spec(df, result.get("chart"))
    if spec is None:
        return
    key = result.setdefault("id", uuid.uuid4().hex)   # older turns may lack an id
    nums = numeric_columns(df)
    left, mid, right = st.columns([4, 2, 2])
    kind = left.segmented_control("Chart", KINDS, default=spec["kind"], key=f"kind-{key}") or spec["kind"]
    x = mid.selectbox("X axis / labels", list(df.columns), index=list(df.columns).index(spec["x"]),
                      key=f"x-{key}")
    y_options = [c for c in nums if c != x] or nums
    y = right.selectbox("Value", y_options, index=y_options.index(spec["y"]) if spec["y"] in y_options else 0,
                        key=f"y-{key}")
    color = spec["color"] if spec["color"] not in (x, y) else None
    chart(build(df, kind, x, y, color, series=SERIES_DARK if is_dark() else SERIES))


def render(result):
    with st.chat_message("assistant"):
        st.markdown(result["answer"])
        if result.get("sql"):
            df = tidy(pd.DataFrame(result["rows"], columns=result["columns"]))
            with st.expander("SQL"):
                st.code(result["sql"], language="sql")
                if result.get("notes"):
                    st.caption(f"Assumption: {result['notes']}")
                how = ("pre-computed demo answer (no API call)" if result.get("cached")
                       else f"{result['latency_s']} s · {result['usage']['llm_calls']} LLM calls")
                st.caption(f"Steps: {' → '.join(result['steps'])} · {how}")
            if not df.empty:
                chart_controls(df, result)
                st.dataframe(df, hide_index=True, width="stretch")


def notice(question, text):
    """A non-answer turn (limit reached, live mode off) shown like an assistant message."""
    return {"question": question, "answer": text, "sql": ""}


if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.turns = []
    st.session_state.custom_used = 0

left, right = st.columns([3, 1])
with left:
    usage_line = st.empty()   # filled at the end of the script, after this run's question is counted
with right:
    if st.button("New conversation", width="stretch"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.turns = []
        st.rerun()

clicked = None
with st.expander("Suggested questions", expanded=not st.session_state.turns):
    cols = st.columns(2)
    for i, q in enumerate(DEMO_QUESTIONS):
        if cols[i % 2].button(q, key=f"demo-{i}", width="stretch"):
            clicked = q

for turn in st.session_state.turns:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    render(turn)

question = st.chat_input("Ask about sales, deliveries, customers, the funnel, the A/B test or inventory") or clicked
if question:
    with st.chat_message("user"):
        st.markdown(question)
    cached = cached_answer(question, demo_answers)
    if cached:
        result = {**cached, "question": question}
    elif not live_enabled:
        result = notice(question, "Custom questions are switched off on this deployment. "
                                  "Try one of the suggested questions above.")
    elif st.session_state.custom_used >= SESSION_QUESTION_CAP:
        result = notice(question, f"You've used all {SESSION_QUESTION_CAP} custom questions for this session "
                                  "(a limit that keeps this free demo free). The suggested questions above "
                                  "still work, and you can run the project locally without limits.")
    elif not take_daily_slot():
        result = notice(question, "The demo has reached its daily limit for custom questions. Please try again "
                                  "tomorrow, or use the suggested questions above, which are always available.")
    else:
        st.session_state.custom_used += 1
        with st.spinner("Thinking… (the first question after a quiet spell can take ~30 s while the "
                        "database wakes up)"):
            try:
                from assistant.graph import ask
                result = ask(graph(), question, st.session_state.thread_id, metadata={"source": "streamlit"})
            except Exception as e:                   # network/API problems: show, don't crash the page
                result = notice(question, f"Sorry, the assistant is unavailable right now ({type(e).__name__}). "
                                          "Please try again in a minute.")
    result["id"] = uuid.uuid4().hex          # widget keys for this answer's chart controls
    st.session_state.turns.append(result)
    render(result)

if live_enabled:
    usage_line.caption(f"Suggested questions are instant (cached). Custom questions this session: "
                       f"{st.session_state.custom_used} of {SESSION_QUESTION_CAP} used.")
else:
    usage_line.caption("Live questions are switched off here; the suggested questions below show cached answers.")
