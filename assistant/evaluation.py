"""Compare an assistant result with a reference (gold) result. Used by the eval and the demo builder.

Relaxed execution match: every gold column's values (order-insensitive) appear as some column of the
prediction; extra columns are allowed. Numbers match within 0.05 or 0.1%; store names match with or
without the "DarkStore Pulse " prefix; dates match as YYYY-MM-DD; NULL and 'unknown' are equal.
"""
import datetime as dt
import re

def _norm(v):
    if v is None:
        return None
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().lower()
    if s in ("unknown", "null", "none", "n/a", "not specified"):
        return None                                  # a NULL group may be labelled either way
    s = re.sub(r"^darkstore pulse ", "", s)          # 'DarkStore Pulse Hebbal' == 'Hebbal'
    if re.fullmatch(r"\d{4}-\d{2}", s):
        s += "-01"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[ t].*", s):
        s = s[:10]
    try:
        return float(s)
    except ValueError:
        return s


def _same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= max(0.05, 0.001 * abs(a))
    return a == b


def _column_matches(gold_col, pred_col):
    key = lambda x: (isinstance(x, str), x if x is not None else "")  # noqa: E731
    g, p = sorted(gold_col, key=key), sorted(pred_col, key=key)
    return len(g) == len(p) and all(_same(x, y) for x, y in zip(g, p))


def results_match(gold_rows, pred_rows):
    if len(gold_rows) != len(pred_rows):
        return False
    if not gold_rows:
        return True
    gold_cols = [[_norm(r[i]) for r in gold_rows] for i in range(len(gold_rows[0]))]
    pred_cols = [[_norm(r[i]) for r in pred_rows] for i in range(len(pred_rows[0]))]
    return all(any(_column_matches(g, p) for p in pred_cols) for g in gold_cols)


def results_contain(gold_rows, pred_rows):
    """Looser check for list questions: every gold value appears in some predicted column."""
    if not gold_rows:
        return True
    if not pred_rows:
        return False
    gold_cols = [[_norm(r[i]) for r in gold_rows] for i in range(len(gold_rows[0]))]
    pred_cols = [[_norm(r[i]) for r in pred_rows] for i in range(len(pred_rows[0]))]
    return all(any(all(any(_same(g, p) for p in pc) for g in gc) for pc in pred_cols) for gc in gold_cols)
