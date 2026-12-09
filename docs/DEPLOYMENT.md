# Deployment — DarkStore Pulse (free tier)

> The public app shows **synthetic data** about a fictional company. This page explains how it is
> hosted for free, where every secret lives, and how to redeploy.

## Architecture

```mermaid
flowchart LR
    U["Visitor's browser"] --> S["Streamlit Community Cloud<br/>app/Home.py + 8 pages<br/>(code from GitHub)"]
    S -->|"READONLY_DATABASE_URL<br/>role darkstore_readonly<br/>SELECT on core + mart only"| N[("Neon Postgres (free)<br/>schemas core + mart")]
    S -->|"custom questions only<br/>(capped per session and per day)"| O["OpenAI API<br/>gpt-4o-mini"]
    S -.->|"traces (optional)"| L["LangSmith"]
    D["app/demo_answers.json<br/>8 pre-computed answers"] --> S
    P["Your laptop: local Postgres"] -->|"scripts/deploy_to_neon.py<br/>(owner connection, local only)"| N
```

| Piece | Free tier used | Notes |
|---|---|---|
| **Streamlit Community Cloud** | free, public apps | Deploys from the GitHub repo; redeploys on every push to `main`. Sleeps after a period with no visitors; the first visit wakes it. |
| **Neon** | Free plan: 1 GB storage per project, 100 CU-hours compute per month | Only `core` (~280 MB locally) and the `mart` views are deployed; `raw` is not. The compute suspends when idle and wakes on the next query (a few seconds). |
| **OpenAI** | pay-as-you-go | Only *custom* questions call the API. The 8 suggested questions are served from `app/demo_answers.json`. |
| **LangSmith** | free developer plan | Optional; traces each assistant run. |

## Where secrets live

| Secret | Local (`.env`, git-ignored) | Streamlit Cloud (App settings → Secrets) |
|---|---|---|
| Neon **owner** connection string | `NEON_DATABASE_URL` | **never**: only used by the loader on your laptop |
| Neon **read-only** connection string | `NEON_READONLY_DATABASE_URL` (written by the loader) | `READONLY_DATABASE_URL` |
| OpenAI key | `OPENAI_API_KEY` | `OPENAI_API_KEY` (optional: without it the app runs in demo-only mode) |
| LangSmith key | `LANGCHAIN_API_KEY` | `LANGCHAIN_API_KEY` (optional) |

`settings.py` is the single config module: real env vars → `.env` → Streamlit secrets. The template
for the Secrets box is `.streamlit/secrets.toml.example`. `.env` and `.streamlit/secrets.toml` are
git-ignored.

## Safety and cost controls on the public app

- **Database:** the app connects only as `darkstore_readonly` (SELECT on `core`/`mart`, read-only
  transactions, 5 s statement timeout, connection limit). The assistant's SQL guard additionally
  allows only one `SELECT` on those schemas, with a `LIMIT` of at most 200.
- **OpenAI spend:**
  - demo mode: 8 suggested questions with cached answers (zero API cost);
  - custom questions: **10 per browser session** and a **global daily cap (100)** per app process
    (`SESSION_QUESTION_CAP`, `DAILY_QUESTION_CAP`); friendly message when a cap is hit;
  - `gpt-4o-mini`, `temperature=0`, `max_tokens` capped per step (250 / 700 / 450), at most
    2 repair attempts;
  - **set a hard monthly budget on the OpenAI project** (below). The in-app caps are soft: the
    daily counter resets when the app restarts.
- **Cold starts:** database connections retry with back-off (1.5 s, 3 s, 6 s) and reconnect once
  if a cached connection went stale while Neon was suspended; pages show a "waking up" message.

## First deployment

### 1. Neon (you do this)
1. Sign up at [neon.com](https://neon.com) (Free plan).
2. **Create project**: name `darkstore-pulse`; Postgres version: the default; region: a **US East**
   region (Streamlit Community Cloud runs in the US, so the app ↔ database hop stays short).
3. On the project dashboard click **Connect**, keep database `neondb` and the owner role, turn
   **Connection pooling off** (direct connection), and copy the connection string.
4. Paste it into your local `.env` as `NEON_DATABASE_URL=...` and save. Don't paste it anywhere else.

### 2. Load the data (run locally)
```powershell
python scripts/deploy_to_neon.py --dry-run
python scripts/deploy_to_neon.py
```
This recreates `core` and `mart` on Neon, copies all rows, creates `darkstore_readonly` with a random
password, writes `NEON_READONLY_DATABASE_URL` into `.env`, and verifies row counts and that the role
cannot write. Re-running is safe (it rebuilds); `--rotate-readonly-password` issues a new password.

### 3. Demo answers (uses the OpenAI key, ~24 chat calls, a few cents)
```powershell
python scripts/build_demo_answers.py
```
Commit `app/demo_answers.json`.

### 4. OpenAI budget (you do this)
In the OpenAI platform, create a **separate project** for this demo with its own API key, and set a
**monthly budget** on that project (e.g. a few dollars). Use that key only in Streamlit secrets, so
a leak or abuse is contained to the demo.

### 5. GitHub (you do this)
Create a GitHub repository and push `main`. Before pushing, check that no secret is tracked:
```powershell
git ls-files | Select-String -Pattern "\.env$|secrets\.toml$"
```
(no output = good).

### 6. Streamlit Community Cloud (you do this)
1. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. **Create app** → deploy a public app from GitHub.
3. Repository: your repo; Branch: `main`; **Main file path: `app/Home.py`**; pick an app URL.
4. **Advanced settings**: Python **3.13** (or the newest offered); paste the **Secrets** using
   `.streamlit/secrets.toml.example` as the template, with `READONLY_DATABASE_URL` set to the value
   of `NEON_READONLY_DATABASE_URL` from `.env`.
5. **Deploy**. The first build installs `requirements.txt` (a few minutes).
6. Put the app URL into the README badge and live-demo line (this deployment: https://darkstore-pulse.streamlit.app).

## Redeploying

| Change | What to do |
|---|---|
| Code / docs | `git push` to `main`; Streamlit Cloud redeploys automatically. |
| Assistant code (`assistant/`), prompts or new mart views | Push, then **reboot the app** (Manage app → ⋮ → Reboot app). A push only re-runs the page scripts: the running process keeps the `assistant` package, the cached graph (`st.cache_resource`) and the cached schema/RAG text (`lru_cache`) from before. |
| SQL views or cleaned data | Rebuild locally (`run_sql.py --all-cleaning` / `--all-analyses`), then `python scripts/deploy_to_neon.py`. The read-only password is kept. |
| Demo questions | Edit `assistant/demo.py`, run `scripts/build_demo_answers.py`, commit the JSON. |
| A secret leaked | Rotate it at the source (OpenAI / LangSmith / `deploy_to_neon.py --rotate-readonly-password`), then update the Secrets box (App settings → Secrets) and reboot the app. |
| Dependencies | Change `requirements.txt` (pinned versions), push. |

## Troubleshooting

- **First load is slow:** expected after idle time (Streamlit wakes the app, Neon wakes the compute).
- **"Live questions are switched off":** `OPENAI_API_KEY` or `READONLY_DATABASE_URL` missing in Secrets.
- **Database errors after a while:** the app reconnects automatically; if Neon's monthly compute quota
  is used up, Neon suspends the compute until the next month.
