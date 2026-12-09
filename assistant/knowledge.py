"""Context for the SQL generator: a compact schema summary + a small RAG index.

* schema_context(): every core table and mart view with its columns, read from
  information_schema once per process (lru_cache). It is the same text on every call, so it
  sits at the start of the system prompt where OpenAI's automatic prompt caching can reuse it.
* retrieve(question): top-k chunks from docs/METRICS_GLOSSARY.md, docs/SCHEMA.md and the
  phase-3 analysis SQL (one chunk per CREATE VIEW, which doubles as a few-shot example of how
  a metric is computed). Embeddings are cached on disk (data/cache/), keyed by a hash of the
  chunk text, so the documents are embedded once and only the question is embedded per call.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from assistant.config import CACHE_DIR, EMBEDDING_MODEL, ROOT, TOP_K_CHUNKS

# Counters the eval reads to report embedding calls/tokens (embeddings emit no LLM callbacks).
EMBED_STATS = {"calls": 0, "tokens": 0}


@dataclass
class Chunk:
    source: str      # e.g. "docs/METRICS_GLOSSARY.md#Delivery SLA" or "sql/22_delivery_sla.sql:mart.sla_by_store"
    text: str


# --------------------------------------------------------------------------- schema context
# One line per view: grain + what it is for. Mirrors the "Output:" headers of sql/2x_*.sql, so the model
# picks the view that already answers a question instead of rebuilding the metric (a common error).
VIEW_NOTES = {
    "delivered_orders": "one row per delivered order with gmv/net_revenue (building block)",
    "kpi_overall": "1 row: full-year GMV, orders, AOV, customers, repeat rate",
    "kpi_monthly": "12 rows, one per month: GMV, orders, AOV, new/active customers, MoM growth",
    "kpi_store_scorecard": "12 rows, one per store: GMV, GMV per open day + ranks, AOV, repeat/cancel rate",
    "kpi_store_month": "one row per store x month: delivered orders, GMV, AOV",
    "sla_deliveries": "one row per valid delivery: stage minutes, total_min, is_on_time (building block)",
    "sla_overall": "1 row: on-time %, median/p90/avg delivery minutes",
    "sla_by_store": "12 rows: on-time %, median/p90 minutes, avg distance, worst_rank (1 = worst)",
    "sla_by_hour": "24 rows: on-time % and median minutes by order hour",
    "sla_by_month_weather": "month x day type (dry/rain/heavy_rain): on-time %, median minutes",
    "sla_stage_by_store": "12 rows: avg minutes per stage and late-minus-on-time gaps; main_bottleneck",
    "sla_worst_cells": "one row per store x order_hour (one hour at one store), worst first; ONLY for "
                       "\"worst hours/time slots\". It is NOT a store's overall rate: for best/worst "
                       "store use sla_by_store",
    "cohort_retention": "cohort_month x month_number: retention_pct (month_number 0 = 100%)",
    "cohort_order_gaps": "one row per cohort: median days between orders, % within 7/30 days",
    "rfm_customers": "one row per customer: R/F/M scores and segment",
    "rfm_segment_summary": "one row per segment: customers, pct_customers, gmv, pct_gmv (shares of the total)",
    "funnel_sessions": "one row per session with stage flags (building block)",
    "funnel_stage_counts": "sessions per stage by dimension (building block)",
    "funnel_overall": "5 rows, one per stage: sessions, pct_of_sessions, step_conversion_pct, step_drop_off_pct. "
                      "Overall session conversion = pct_of_sessions at stage order_placed; never SUM sessions "
                      "across stages (every stage row re-counts the same sessions)",
    "funnel_by_segment": "5 rows per (dimension, dim_value): same columns as funnel_overall",
    "funnel_by_month": "5 rows per month: sessions, pct_of_sessions, step_conversion_pct",
    "ab_user_metrics": "one row per assigned customer: variant, converted, revenue",
    "ab_srm": "1 row: sample-ratio-mismatch chi-square check",
    "ab_variant_summary": "2 rows (control, treatment): users, conversion_rate, revenue per user, AOV",
    "ab_results": "1 row per metric: control/treatment values, diff, rel_lift_pct, ci95_low/high, z",
    "ab_naive_session_level": "deliberately WRONG session-level analysis (teaching example)",
    "inv_daily": "one row per store x product x day: stock-out flag, lost units/revenue estimates",
    "inv_by_store": "12 rows: stock-out rate, estimated lost revenue, worst_rank",
    "inv_by_category": "12 rows: stock-out rate and estimated lost revenue per category",
    "inv_by_month": "12 rows: stock-out rate and estimated lost revenue per month",
    "inv_top_lost_skus": "top 15 store x product by estimated lost revenue",
    "inv_dead_stock": "one row per store x product with no sales in 60 days: units, value at cost",
    "store_zones": "12 rows: each store's city zone (Central, North, North-East, East, South-East, South, "
                   "South-West, West, North-West), is_north/is_south/is_east/is_west (broad sides, diagonals "
                   "included), km_from_centre; JOIN on store_id to filter or group by area of the city",
}

@lru_cache(maxsize=1)
def schema_context():
    from assistant.db import connect_readonly
    sql = """SELECT c.table_schema, c.table_name, t.table_type,
                    string_agg(c.column_name || ' ' || CASE
                        WHEN c.data_type LIKE 'timestamp%' THEN 'ts'
                        WHEN c.data_type IN ('integer','bigint','smallint') THEN 'int'
                        WHEN c.data_type IN ('numeric','double precision','real') THEN 'num'
                        WHEN c.data_type LIKE 'character%' OR c.data_type = 'text' THEN 'text'
                        ELSE c.data_type END, ', ' ORDER BY c.ordinal_position)
             FROM information_schema.columns c
             JOIN information_schema.tables t USING (table_schema, table_name)
             WHERE c.table_schema IN ('core', 'mart')
               AND c.table_name NOT IN ('dq_log', 'validation_results', 'locality_alias')
             GROUP BY 1, 2, 3 ORDER BY 1 DESC, 2"""
    conn = connect_readonly()
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
    finally:
        conn.rollback()
        conn.close()
    lines = ["MART VIEWS (pre-computed answers; business rules already applied, prefer these):"]
    last_schema = "mart"
    for schema, table, _type, cols in rows:
        if schema != last_schema:
            lines.append("\nCORE TABLES (cleaned, typed; use for questions the views do not cover):")
            last_schema = schema
        note = VIEW_NOTES.get(table) if schema == "mart" else None
        lines.append(f"- {schema}.{table}({cols})" + (f"  -- {note}" if note else ""))
    return "\n".join(lines)


# --------------------------------------------------------------------------- chunking
def _markdown_chunks(path, level="## "):
    text = path.read_text(encoding="utf-8")
    parts = re.split(rf"(?m)^(?={re.escape(level)})", text)
    rel = path.relative_to(ROOT).as_posix()
    out = []
    for part in parts:
        part = part.strip()
        if len(part) < 80:
            continue
        title = part.splitlines()[0].lstrip("# ").strip()
        out.append(Chunk(f"{rel}#{title}", part[:4000]))
    return out


def _sql_chunks(path):
    """One chunk per CREATE VIEW, including the comment block right above it."""
    text = path.read_text(encoding="utf-8")
    rel = path.relative_to(ROOT).as_posix()
    header = text.split("\n\n", 1)[0]
    out = [Chunk(f"{rel}:header", header)]
    for m in re.finditer(r"((?:--[^\n]*\n)*)CREATE OR REPLACE VIEW (\S+) AS(.*?);\s*$", text, re.S | re.M):
        comments, view, body = m.groups()
        note = VIEW_NOTES.get(view.split(".")[-1], "")
        label = (f"-- {view}: {note}\n"   # plain-English summary first, so retrieval can match the question
                 f"-- How {view} is BUILT (reference only). {view} already exists: to use it, SELECT its\n"
                 f"-- output columns (listed in the schema) FROM {view}. Columns used inside this definition,\n"
                 f"-- such as those of its source tables, are NOT columns of {view}.\n")
        out.append(Chunk(f"{rel}:{view}", f"{label}{comments}CREATE OR REPLACE VIEW {view} AS{body};"[:4000]))
    return out


@lru_cache(maxsize=1)
def all_chunks():
    chunks = []
    chunks += _markdown_chunks(ROOT / "docs" / "METRICS_GLOSSARY.md")
    chunks += _markdown_chunks(ROOT / "docs" / "SCHEMA.md")
    for p in sorted((ROOT / "sql").glob("2[0-9]_*.sql")):
        chunks += _sql_chunks(p)
    return chunks


# --------------------------------------------------------------------------- embeddings
def _token_count(texts):
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return sum(len(enc.encode(t)) for t in texts)
    except Exception:                       # estimate if tiktoken is unavailable
        return sum(len(t) // 4 for t in texts)


@lru_cache(maxsize=1)
def _embedder():
    from langchain_openai import OpenAIEmbeddings
    return OpenAIEmbeddings(model=EMBEDDING_MODEL)


def _embed(texts):
    EMBED_STATS["calls"] += 1
    EMBED_STATS["tokens"] += _token_count(texts)
    return _embedder().embed_documents(texts)


@lru_cache(maxsize=1)
def _index():
    """Matrix of normalised chunk embeddings, filling the on-disk cache for new chunks only."""
    chunks = all_chunks()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"embeddings_{EMBEDDING_MODEL}.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    keys = [hashlib.sha256(c.text.encode()).hexdigest() for c in chunks]
    missing = [i for i, k in enumerate(keys) if k not in cache]
    if missing:
        vectors = _embed([chunks[i].text for i in missing])
        for i, v in zip(missing, vectors):
            cache[keys[i]] = v
        cache_file.write_text(json.dumps({k: cache[k] for k in keys}))
    m = np.array([cache[k] for k in keys], dtype=np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def retrieve(question, k=TOP_K_CHUNKS):
    matrix = _index()
    q = np.array(_embed([question])[0], dtype=np.float32)
    scores = matrix @ (q / np.linalg.norm(q))
    best = np.argsort(-scores)[:k]
    chunks = all_chunks()
    return [chunks[i] for i in best]
