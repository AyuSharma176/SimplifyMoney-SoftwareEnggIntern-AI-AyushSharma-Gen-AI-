# AURUM | Conversational digital gold simulator

AURUM is the Task 2 submission for Simplify Money's Software Engineering Intern take-home. Ask a question about digital gold, estimate how much an amount buys, review a one-time order or set up a daily, weekly or monthly SIP. The dashboard shows the resulting portfolio, receipts and user event timeline.

All transactions are simulated. AURUM uses a fixed demonstration price and a local SQLite ledger. Use synthetic inputs for demos, especially when sending a message to Gemini.

## Start on Windows

Run the command below from the AURUM project folder.

```powershell
python -S -X utf8 run_local.py --open
```

Double-clicking `start_windows.cmd` starts the same service. The launcher tries the Windows Python launcher and then `python`. Keep the terminal open and press Ctrl+C to stop. Append `--port 8010` if the default port is occupied. For a terminal run of the batch file, add `--no-open` to skip auto-opening. [Local dashboard](http://127.0.0.1:8000)

The standard-library path uses Python 3.10+ with SQLite and supports Python 3.15. Startup needs no pip install, native compilation, API key or internet access. Local mode binds to loopback and serves this guide at `/docs` and an API description at `/openapi.json`.

## Configure Gemini locally

1. Copy `.env.example` to `.env` in the project directory.
2. Add a Google AI Studio key under `GEMINI_API_KEY` and set `AI_ENABLED=true`. An existing process environment setting takes precedence.
3. Restart AURUM and send a synthetic chat message. Open **Event log** and inspect the routing event. It records the actual intent source and any fallback reason. A configured label on its own indicates local configuration.

Use `gemini-3.5-flash-lite` for low-latency text classification with structured outputs. AURUM calls `generateContent` through Python's standard-library HTTP client. The hosted request can contain the current user message and a small set of conversation fields. The browser gets no provider credential. [Google AI Studio keys](https://aistudio.google.com/docs/api-key) · [Gemini model reference](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite) · [Structured output reference](https://aistudio.google.com/docs/structured-output?generate-content=true)

| Environment variable | Meaning |
| --- | --- |
| `GEMINI_API_KEY` | Optional server-side key. Keep `.env` local and ignored by Git. |
| `GEMINI_MODEL` | Model ID. Defaults to `gemini-3.5-flash-lite`. |
| `AI_ENABLED` | `true` or `false`. With no override, a supplied key enables Gemini. |
| `AI_TIMEOUT_SECONDS` | Network timeout per attempt from 0.1 to 15 seconds. Defaults to 3 seconds. |
| `GOLD_DB` | SQLite path. Defaults to `data/gold.sqlite`. |
| `PORT` | HTTP port. Defaults to `8000`. |
| `GOLD_URL` | Verification and walkthrough target. Defaults to `http://127.0.0.1:8000`. |
| `GOLD_HOST` | FastAPI bind address. Local standard-library mode always binds to loopback. |
| `GOLD_LLM_URL`, `GOLD_LLM_KEY`, `GOLD_MODEL` | Legacy informational classifier settings. |

The offline router handles English, Hindi and Hinglish patterns, purchases, SIPs and common follow-ups. Gemini retries transient errors once. Failed calls, unsupported structured output and inconsistent entities fall back to deterministic responses. The service generates replies from templates and server data. A purchase or SIP mandate always goes through explicit confirmation.

`GET /health` reports `offline` in rules-only mode, `configured` before the process has an observation, `available` after a successful observed classification, or `fallback` after a failed one. The health route itself makes no model request.

## FastAPI and Docker

FastAPI is an optional HTTP adapter over the same services. Use Python 3.12 and binary wheels for a separate FastAPI environment.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

Docker Compose starts FastAPI with a named SQLite volume.

```sh
docker compose up --build
```

The dashboard assets are local. Swagger UI may fetch its own assets. Run checks inside the container with `docker compose exec gold python verify.py` or `docker compose exec gold python -m unittest discover -v`. [Dashboard](http://127.0.0.1:8000) · [FastAPI docs](http://127.0.0.1:8000/docs)

## Architecture

```mermaid
flowchart LR
    UI[Vanilla JS dashboard] --> HTTP[Local HTTP or FastAPI]
    HTTP --> Router[Safety, context and intent routing]
    Router --> AI[Optional Gemini REST classifier]
    AI --> Validation[Structured output and entity checks]
    Validation --> Service[Deterministic application services]
    Router --> Service
    HTTP -->|Explicit confirmation| Service
    Worker[SIP scheduler] --> Service
    Service --> Domain[Exact money and calendar rules]
    Service --> DB[(SQLite ledger and event log)]
    DB --> HTTP
```

The `users` table binds each demo bearer session to a private conversation and simulation clock. `chat_turns` holds saved messages and responses. `offers` hold preview terms and outcomes, `plans` hold recurring schedules, and `ledger` holds settled receipts. `requests` persist per-user idempotency results. `events` carry the chronological audit trail. [Architecture and data flow](docs/ARCHITECTURE.md)

The fixture uses ₹8,000.00/g and an inclusive simulated GST calculation of 3%. Simulated orders range from ₹10.00 to ₹1,00,000.00. The amount paid is stored in paise, with gold stored in ten-thousandths of a gram. The preview lasts five simulated minutes. [Simplify Money's digital gold product example](https://www.simplifymoney.in/digital-gold.html)

## API contract

`POST /sessions` returns a public user ID and a bearer token. Send `Authorization: Bearer <token>` on customer routes. For every later POST, send an `Idempotency-Key` of one to 100 ASCII letters, digits or `._:-`. Retry a lost response with the same key and command. Use a fresh key for a new command.

| Route | Input or result |
| --- | --- |
| `POST /sessions` | `{}` creates a fresh demo account. |
| `POST /chat` | `{"message":"Buy gold worth 333.33 rupees"}` creates a review. An estimate leaves the ledger empty. |
| `POST /offers/{offer_id}/confirm` | `{}` confirms a stored purchase or SIP mandate. Repeated confirmation returns the original result. |
| `POST /offers/{offer_id}/dismiss` | `{}` dismisses a pending review. |
| `POST /plans/{plan_id}/{action}` | `{}` with pause, resume or cancel as the action. |
| `GET /state` | Simulated time, current rate, open offers, plans, holdings and receipts. |
| `GET /ledger` | Receipts with their source and, for SIPs, their due date. |
| `GET /history` | Up to 100 recent chat turns in chronological order for the authenticated user. |
| `GET /events` | Chronological, authenticated audit events. |
| `POST /demo/advance` | `{"days":3}` advances this account's clock. Zero runs the worker at the current date. |
| `POST /demo/feed` | `{"available":false}` simulates an outage. True restores the source and runs due instalments. |
| `GET /health` | Public simulation and model configuration and availability status. |

Validation errors return 422 and conversational clarification returns 200. Key conflicts and conflicting plan changes return 409. Expired previews return 410. Resources belonging to another user return 404. A price outage returns 503 when the operation needs a price.

PowerShell can create a demo session and request an estimate.

```powershell
$aurumUrl = 'http://127.0.0.1:8000'
$aurumSession = Invoke-RestMethod -Method Post -Uri "$aurumUrl/sessions" -ContentType application/json -Body '{}'
$aurumHeaders = @{
  Authorization = "Bearer $($aurumSession.token)"
  'Idempotency-Key' = [guid]::NewGuid().ToString()
}
Invoke-RestMethod -Method Post -Uri "$aurumUrl/chat" -Headers $aurumHeaders -ContentType application/json -Body '{"message":"How much gold can I buy for 500 rupees?"}'
```

The estimate fields are returned as decimal strings.

```json
{
  "intent": "estimate",
  "estimate": {
    "total": "500.00",
    "gold_value": "485.44",
    "gst": "14.56",
    "rate": "8000.00",
    "grams": "0.0607"
  }
}
```

## Verify and demonstrate

| Goal | Command |
| --- | --- |
| Full test discovery | `python -m unittest discover -v` |
| Standard-library verification with a disposable server and database | `python -S -X utf8 verify.py --fresh` |
| Verify against an already running server | `python -S -X utf8 verify.py` |
| Short HTTP walkthrough with duplicate confirmation | `python -S -X utf8 walkthrough.py` |
| Reconstruct the session by public user ID | `python -S -X utf8 -m gold.trace USER_ID` |
| Reconcile the synthetic provider fixture | `python -S -X utf8 -m gold.reconcile examples/provider.jsonl` |

FastAPI-specific coverage requires the optional packages in `requirements.txt`. Each HTTP script creates an isolated user and prints its user ID. For a disposable run, set `GOLD_DB` to a fresh file before starting the server, and set the same path in the terminal running the trace command.

1. Ask “How much gold can I buy for 500 rupees?” to see an estimate and an empty ledger.
2. Ask “Buy gold worth 333.33 rupees”. Review and confirm. Expect one ₹333.33 receipt and 0.0405 g.
3. Enter “SIP of Rs 100 daily”. Review the first due date and confirm. Open **Developer simulation controls** and select **Advance 3 days**. Expect three new instalments and ₹633.33 total across four receipts.
4. Run due instalments again. The ledger stays at four receipts. Disable the price feed and advance one day. The fifth receipt remains pending until recovery. Restore the price feed to see the missed instalment post once.
5. Open the event timeline or run the trace command for the printed user ID. Read in sequence order and join steps by request ID, offer ID, plan ID and receipt ID.

Reconciliation reads synthetic JSON Lines and reports repeated provider events, multiple debits for one order, unmatched confirmations and payload conflicts. It is independent of the demo ledger.

## Git history

In a Git checkout, review the implementation milestones in chronological order.

```sh
git log --oneline --reverse
```

## Review guide

- [Prompt behavior and examples](docs/BEHAVIOR.md)
- [Engineering decisions and trade-offs](docs/DECISIONS.md)
- [AI contributions and historical correction](docs/AI_DISCLOSURE.md)
- [Verification results](docs/TEST_REPORT.md)
- [Scope, known limits and applicant review](docs/UNFINISHED.md)
