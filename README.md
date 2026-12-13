# Talent Market Scout Agent (Joveo)

LangGraph agent that turns a hiring-manager request into a **traceable talent market brief** using **Groq (Qwen)** for reasoning and **Adzuna** for live job postings. Supports human-in-the-loop via `interrupt()` / `Command(resume=...)`, optional Streamlit UI, and LangGraph `Store` for in-session currency preferences.

## Requirements

- Python 3.11+
- [Groq API key](https://console.groq.com/)
- [Adzuna app id + key](https://developer.adzuna.com/)

## Setup

From the repository root in Windows PowerShell, using a fresh environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

On macOS/Linux use `python3 -m venv .venv`, `source .venv/bin/activate`, then `python -m pip install -r requirements.txt` and `cp -n .env.example .env`.
Set `GROQ_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` in `.env`. Never paste credentials into requests or publish the file.
Confirm access to `GROQ_MODEL=qwen/qwen3.8-27b` and set `GROQ_TPM_BUDGET` below the account's actual tokens/minute limit. The default 6000 is a local estimate, not a provider guarantee. The agent does not switch models.

## Run (CLI)

```bash
python -m app.main "Data Analyst, Bangalore" --user-id demo --currency INR --output data/clear_request
python -m app.main "Engineer, Texas" --user-id demo --currency USD --output data/ambiguous_request
```

Answer each clarification in plain text. Blank answers mean unresolved scope: review the assumptions before approving.
At the plan pause enter `{"approved":true}` or `{"approved":true,"search_plan":{...}}` with the complete edited plan on one line. The target must be a positive integer. Invalid edits pause again without calling Adzuna.
`--output` writes UTF-8 JSON, Markdown and the actual questions and answers. Use a separate directory per run; existing files of the same name are replaced. A `run_notice` is not a submission brief.

## Adzuna trial budget

The CLI and Streamlit share a **25-request total** in this checkout, with **3 HTTP attempts per run** by default. The first request searches the main title. If fewer than `min(15, target_count)` relevant unique ads remain, the next request uses one approved alternative and the last uses one approved title in the wider date window. Each page returns up to 50 ads. A timeout or service retry uses another slot, so not every run can complete both broaden steps.

The app reserves each attempt before sending it, including failures. Run notes show remaining local slots. The ignored `.adzuna-quota.sqlite3` survives process restarts and does not reset automatically. It cannot track calls made outside this checkout, and separate deployments or replacement disks do not share this file. Check the Adzuna dashboard for actual account usage.

Only for larger searches, `ADZUNA_RUN_LIMIT` can explicitly change the per-run cap (1–25). This never raises the 25-request total. For example, a limit of 7 allows up to five pages in the first round for the 201-ad test. Offline tests use isolated counters and simulated APIs.

## Run (Streamlit)

```bash
python -m streamlit run ui/streamlit_app.py
```

### Deploy to Streamlit Community Cloud

1. In [Community Cloud](https://share.streamlit.io/), select **Create app** and the [public repository](https://github.com/mandeepsingh2007/Talent-Market-Scout-Agent), branch `main`. The branch must contain `requirements.txt` and `ui/streamlit_app.py`.
2. Set the entry point to `ui/streamlit_app.py` and Python to 3.12. In Advanced settings → Secrets, add the five `.env.example` settings as top-level TOML strings, one per line, with quoted values. Do not commit a secrets file.
3. Before deploying, budget for reviewer traffic. Cloud and local counters are independent; the provider's account limit applies across both. A redeploy may replace Cloud's local disk.
4. Open the hosted URL in a private window. Check that a vague request pauses, an edited plan is used after approval and both downloads match the page. Share the hosted link only after verifying it.

## Tests

```bash
python -m pytest tests -q
```

## Architecture

- `app/graph.py` — `StateGraph`, routes, `MemorySaver` checkpointer, `InMemoryStore`
- `app/state.py` — typed `ScoutState`
- `app/nodes/` — intake, clarify, plan, fetch, analyse (`Send` batches), brief, notices
- `app/tools/adzuna.py` — `@tool` job search
- `app/schemas/` — Pydantic `SearchPlan`, `MarketBrief`, `RunNotice`

### Decision highlights

- Each run gets a fresh thread. A clarification pause is optional; approval is mandatory. Only the pause node replays on resume.
- Check the threshold after deduplication **and** after the model rejects off-role ads. Broaden at most twice, without reanalysing IDs already reviewed. A failed request or exhausted budget stops further fetches. Keep partial data, or return `fetch_failed` if no ads survive an incomplete search. Successful empty searches return `insufficient_evidence`.
- Up to two parallel `Send` workers share a process-wide token budget with planning, tool calls and retries. Rate limits can add minutes. Groq uses function calling for clarification, planning and the brief, and JSON Schema for batched extraction. Invalid structured output gets one JSON Schema repair. Failed batches retain listing fields only.
- Confidence uses unique supporting IDs per finding: 1–14 Low, 15–39 Medium, 40+ High only with consistent evidence. Python validates the facts, including the fallback brief.

## Known limitations

- Store/checkpointer are in-memory. Only explicit currency choices are remembered across new threads in the same live session. A fresh session, CLI process or server restart clears them. No exchange rates are applied.
- Salary disclosure excludes predictions. Missing periods, currencies and non-full-time hourly pay cannot enter the annual comparison. The comparable sample may be much smaller than the disclosure count.
- Ad descriptions are partial. Matching by title, company and location when IDs are absent can merge similar openings.
- Agent analyses **job demand from ads**, not candidate supply.

## Samples

These snapshots use live Adzuna results and Groq, with scripted demo answers and plan approvals. The CLI examples above save new results separately. Posting availability, recency and model output change over time.

- [Data Analyst, Bangalore](samples/clear_request/README.md) — [Markdown](samples/clear_request/brief.md) · [JSON](samples/clear_request/brief.json) · [No questions](samples/clear_request/questions.json)
- [Engineer, Texas](samples/ambiguous_request/README.md) — [Markdown](samples/ambiguous_request/brief.md) · [JSON](samples/ambiguous_request/brief.json) · [Questions and answers](samples/ambiguous_request/questions.json)

[One-page design write-up](WRITEUP.md)