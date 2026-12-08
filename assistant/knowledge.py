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
        lines.append(f"- {schema}.{table}({cols})")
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
        out.append(Chunk(f"{rel}:{view}", f"{comments}CREATE OR REPLACE VIEW {view} AS{body};"[:4000]))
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
