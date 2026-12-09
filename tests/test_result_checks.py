"""Offline tests for the assistant's empty-result check (assistant/graph.py: empty_result_warning).

0 rows can be a correct answer ("no stores in the North-East zone"), so the check must only flag
name filters that can never match the data. No database or API calls.

    python tests/test_result_checks.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.graph import empty_result_warning, result_warning  # noqa: E402

# (sql, should it be flagged?, why)
CASES = [
    ("SELECT 1 FROM mart.sla_stage_by_store WHERE store_name ILIKE 'Hebbal'", True, "exact store_name, no %"),
    ("SELECT 1 FROM mart.sla_by_store WHERE store_name = 'Electronic City'", True, "store_name = locality"),
    ("SELECT 1 FROM mart.sla_worst_cells WHERE store_name ILIKE '%Bangalore%'", True, "city name as a filter"),
    ("SELECT 1 FROM core.stores WHERE locality ILIKE '%bengaluru%'", True, "city name on locality"),
    ("SELECT 1 FROM mart.sla_by_store WHERE store_name ILIKE '%Hebbal%'", False, "wildcard match is fine"),
    ("SELECT 1 FROM mart.sla_by_store WHERE store_name = 'DarkStore Pulse Hebbal'", False, "full store name"),
    ("SELECT * FROM mart.store_zones WHERE zone = 'North-East'", False, "empty zone is a real answer"),
    ("SELECT 1 FROM core.stores s WHERE s.locality ILIKE 'Hebbal'", False, "locality filter"),
]


def main():
    failures = 0
    for sql, want, why in CASES:
        got = empty_result_warning(sql) is not None
        if got != want:
            failures += 1
            print(f"FAIL ({why}): flagged={got}, expected {want}: {sql}")
        else:
            print(f"ok   ({why})")
    # AVG() over zero matching rows returns one all-NULL row: it must be checked like 0 rows
    sql = ("SELECT AVG(distance_km) FROM mart.sla_deliveries d JOIN core.stores s USING (store_id) "
           "WHERE s.store_name ILIKE 'Electronic City'")
    if result_warning(sql, ["avg"], [(None,)]) is None:
        failures += 1
        print("FAIL (all-NULL aggregate row): not flagged")
    else:
        print("ok   (all-NULL aggregate row treated as empty)")
    print(f"\n{len(CASES) + 1 - failures} passed, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
