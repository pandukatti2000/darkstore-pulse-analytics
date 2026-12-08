# Ask DarkStore — how the assistant was evaluated

> Synthetic data. Every number on this page comes from a JSON file in this folder, written by
> `scripts/eval_assistant.py`. Model: `gpt-4o-mini`. Costs are estimates from token counts and the
> prices in `assistant/config.py`.

## The question sets

| file | questions | used for |
|---|---|---|
| [`golden_questions.json`](golden_questions.json) | 30: 27 answerable + 3 to refuse | development set; **prompts were tuned on its failures** |
| [`holdout_questions.json`](holdout_questions.json) | 10: 9 answerable + 1 to refuse | written after tuning began, never tuned on |

Each answerable question has a hand-written `gold_sql`. A question **passes** when the assistant's result
matches the gold result: same row count, and every gold column's values appear (order-insensitive) as some
column of the assistant's result; numbers match within max(0.05, 0.1%). Extra columns are allowed. A refusal
question passes only if the assistant refuses it. The comparison code is `assistant/evaluation.py`.

## Every run, in order

| run | file | accuracy | refusals | repairs needed / still failed | avg latency | LLM calls | est. cost |
|---|---|---|---|---|---|---|---|
| golden 1 (baseline) | [`runs/golden_run1.json`](runs/golden_run1.json) | 22/27 (81.5%) | 3/3 | 2 / 0 | 7.81 s | 86 | $0.0312 |
| golden 2 (after tuning on run 1) | [`runs/golden_run2.json`](runs/golden_run2.json) | 25/27 (92.6%) | 3/3 | 4 / 0 | 7.87 s | 88 | $0.0334 |
| holdout 1 | [`runs/holdout_run1.json`](runs/holdout_run1.json) | 8/9 | 1/1 | 0 / 0 | 7.42 s | 28 | $0.0100 |
| **golden 3 (final)** | [`EVAL_RESULTS.json`](EVAL_RESULTS.json) ([md](EVAL_RESULTS.md)) | **25/27 (92.6%)** | **3/3** | 3 / 1 | 8.00 s | 87 | $0.0332 |
| **holdout 2 (final)** | [`HOLDOUT_RESULTS.json`](HOLDOUT_RESULTS.json) ([md](HOLDOUT_RESULTS.md)) | **7/9 (77.8%)** | **1/1** | 0 / 0 | 7.43 s | 28 | $0.0096 |

No answerable question was ever refused (0 false refusals in every run).

**How to read this honestly.** The golden score went up because I fixed the prompts after seeing which
golden questions failed, so 92.6% is optimistic. The held-out set is the fairer number: **7–8 of 9**.
The holdout result dropped from 8/9 to 7/9 between its two runs; the same model gives different SQL on
different runs, so with 9 questions one question is ±11 points. These sets are too small for precise
accuracy; they are good at finding *kinds* of failure.

Final golden run tokens: 208,142 input (115,840 served from OpenAI's prompt cache), 3,241 output. A
typical question costs about $0.001 and takes about 8 seconds.

## What tuning changed (run 1 → run 2)

| run-1 failure | cause | fix |
|---|---|---|
| q03 AOV, q14 repeat rate | gave one number per month/store, not one company-wide number | rule: a metric with no breakdown asked for means one number |
| q17 Champions share | read a `_pct` column as a fraction, multiplied by 100 again (5,630%) | rule on `_pct` vs `_rate` columns + a result check that flags any `_pct` value over 100 |
| q18 conversion rate | summed sessions across funnel stages | view note: overall conversion = `pct_of_sessions` at `order_placed` |
| q24 top products | returned product IDs | rule: return names, not IDs |

Later changes (before the final runs), made while building the cached demo answers: a short
plain-English note for every mart view in the schema context and the retrieved chunks; a label telling the
model that a view's definition shows how it was *built*, not which columns it has; `NULLS LAST`; and
checks on the result (a single-row share of 100%, a `_pct` over 100, a NULL top row) that send the query
back for repair.

## Failure cases in the final runs (not fixed, on purpose)

I stopped tuning here: fixing these one by one would make the golden score even less meaningful.

| id | question | what went wrong | gold | assistant |
|---|---|---|---|---|
| q10 | on-time % on heavy-rain days | first used `is_on_time`, a column of the *source* table (repaired), then averaged the monthly percentages instead of pooling deliveries: an average of ratios | 28.5 | 28.4 |
| q26 | avg delivery distance, Electronic City | used `distance_km`; the view's column is `avg_distance_km`. All 3 tries repeated the same wrong name, so it gave up and said so | 2.54 | no answer |
| h04 | main bottleneck at Hebbal | `store_name ILIKE 'Hebbal'` without `%`; store names are "DarkStore Pulse Hebbal", so 0 rows, and the answer said "no data" | last_mile | no data |
| h05 | customers in the Hibernating segment | `COUNT(*)` on the summary view, which has one row per segment, instead of reading its `customers` column. Same bug as golden-run-2 q16 | 5,247 | 1 |

What they teach:
- **Plausible but wrong is the dangerous case.** q10 is off by 0.1 point and h05 says "1 customer" with
  confidence. Neither raised an error, so the repair loop never ran. The repair loop only catches
  errors and the few result patterns I check for.
- **Repair needs better feedback.** In q26 the database error named the bad column but not the right
  one. Adding the view's real columns to the repair prompt would probably fix it.
- **Empty results should be suspicious** when the question names a store that exists (h04). A cheap check:
  0 rows → repair with "check your filters".

## Logging

When `LANGCHAIN_TRACING_V2=true`, every question is a LangSmith trace tagged with `eval_run` and the
question id, with a `correct` feedback score (0/1). Filter by `eval_run` in LangSmith to see one run.

## Re-running

```powershell
python scripts/eval_assistant.py --dry-run                     # shows planned API calls, no cost
python scripts/eval_assistant.py                               # golden set -> EVAL_RESULTS.*
python scripts/eval_assistant.py --file docs/eval/holdout_questions.json --out HOLDOUT_RESULTS
```

Results will differ a little between runs: the model is not fully deterministic.
