"""Settings for the assistant. Everything secret comes from .env (never hard-coded, never printed)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from db import load_dotenv  # noqa: E402  (shared minimal .env reader)

load_dotenv()

OPENAI_MODEL = os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
EMBEDDING_MODEL = "text-embedding-3-small"
READONLY_DATABASE_URL = os.environ.get("READONLY_DATABASE_URL", "")

# --- Safety and cost limits --------------------------------------------------
ALLOWED_SCHEMAS = {"core", "mart"}
MAX_ROWS = 200                 # LIMIT added to / capped on every generated query
STATEMENT_TIMEOUT_MS = 5000    # also set on the role itself (sql/03)
MAX_REPAIRS = 2                # repair attempts after a failed validation/execution
MAX_TOKENS = {"understand": 250, "generate": 700, "answer": 450}
TOP_K_CHUNKS = 6               # retrieved knowledge chunks per question
ROWS_SHOWN_TO_LLM = 30         # result rows sent to the answer step

# USD per 1M tokens, used only to *estimate* cost in the eval report.
# Check https://openai.com/api/pricing before quoting these numbers.
PRICE_PER_M = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "text-embedding-3-small": {"input": 0.02, "output": 0.0},
}

CACHE_DIR = ROOT / "data" / "cache"


def require(name):
    """Return an env var or fail with a message that names the variable (not its value)."""
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to .env (see .env.example).")
    return value
