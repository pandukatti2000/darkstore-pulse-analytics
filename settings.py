"""One place to read configuration, locally and in deployment.

Where values come from (first match wins):
  1. real environment variables
  2. .env in the repo root           (local development; git-ignored)
  3. Streamlit secrets               (Streamlit Community Cloud "Secrets" box, or
                                      .streamlit/secrets.toml locally; git-ignored)

On import, known keys found in Streamlit secrets are copied into os.environ, because the
OpenAI / LangChain / LangSmith libraries read their keys from the environment.
Never print values from here; print names only.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

KEYS = [
    "READONLY_DATABASE_URL",                       # app + assistant: read-only role
    "OPENAI_API_KEY", "OPENAI_MODEL",
    "LANGCHAIN_TRACING_V2", "LANGCHAIN_API_KEY", "LANGCHAIN_PROJECT", "LANGCHAIN_ENDPOINT",
    "SESSION_QUESTION_CAP", "DAILY_QUESTION_CAP",  # public-demo limits on custom questions
]


def load_dotenv(path=ROOT / ".env"):
    """Minimal .env reader: KEY=VALUE lines, '#' comments. Existing env vars take precedence."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if value.strip():                      # an empty KEY= line must not mask a real value
                os.environ.setdefault(key.strip(), value.strip())


def _streamlit_secrets():
    """Streamlit secrets as a dict, or {} when not running under Streamlit / no secrets file."""
    if "streamlit" not in sys.modules:             # CLI scripts never import streamlit
        return {}
    try:
        import streamlit as st
        return {k: str(v) for k, v in st.secrets.items() if not isinstance(v, dict)}
    except Exception:                              # no secrets.toml locally -> just use .env
        return {}


def load():
    load_dotenv()
    for key, value in _streamlit_secrets().items():
        if key in KEYS and value:
            os.environ.setdefault(key, value)


def get(name, default=""):
    return os.environ.get(name) or default


def get_int(name, default):
    try:
        return int(get(name, default))
    except ValueError:
        return default


def require(name):
    value = get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to .env locally or to the app's Secrets when deployed.")
    return value


load()
