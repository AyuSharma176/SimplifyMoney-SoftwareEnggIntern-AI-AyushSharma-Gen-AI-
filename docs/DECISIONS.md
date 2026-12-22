# Engineering decisions

## 1. Keep the standard-library Windows launcher

- **Problem.** The previous local dependency install reached a native `pydantic-core` build and failed.
- **Choice.** Keep `run_local.py` as the default and share the application service with the optional FastAPI adapter.
- **Alternative.** Ship only FastAPI and require a Python version with usable wheels.
- **Reason.** The default app starts on Python 3.15 with SQLite and no dependency setup. FastAPI remains viable in its pinned Python 3.12 container.
- **Trade-off.** Two adapters require behavior parity checks and a maintained static OpenAPI description.

## 2. Use an optional REST classifier

- **Problem.** A small interpreter misses natural paraphrases, but an external service can fail or be absent.
- **Choice.** Call Gemini `generateContent` with a structured schema and a bounded request policy. Retain deterministic local routes and fallback.
- **Alternative.** Use only keyword routes or make Gemini required for each operation.
- **Reason.** The model can identify unfamiliar wording while core flows remain measurable without infrastructure or credentials. Google documents the chosen Flash-Lite model for low-latency text extraction. [Model reference](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
- **Trade-off.** Hosted interpretation brings latency, quota limits and classification variance. The fallback covers a narrower vocabulary.

## 3. Separate proposals and authorization

- **Problem.** “How much gold can I buy for ₹500?” contains a purchase verb and an amount. An invented entity or a generic “yes” can make that ambiguity dangerous.
- **Choice.** Validate intent suggestions and entity provenance. Produce estimates or time-bounded previews. Only a user-owned offer confirmed through its explicit action can create an order or mandate.
- **Alternative.** Let a model/tool call or affirmative chat reply dispatch the financial action.
- **Reason.** The server can verify reviewed terms and distinguish interest from authorization.
- **Trade-off.** The extra review step is deliberate friction, and unclear wording may need clarification.

## 4. Store bounded per-user dialogue state

- **Problem.** “What about 5000?” needs context. A long transcript includes irrelevant and possibly personal content.
- **Choice.** Keep history and short-lived dialogue state in SQLite. Send only current eligible text and relevant typed context to Gemini. A changed term invalidates an incompatible preview.
- **Alternative.** Send a full conversation transcript each turn or keep state only in browser storage.
- **Reason.** Reload restores the conversation, the same identity scopes follow-ups, and the hosted request stays small.
- **Trade-off.** Expired or unsupported context can require restating terms. Persisted local history needs retention controls before production.

## 5. Round money in a fixed order

- **Problem.** Floating-point ties and independent rounding of price components can produce inconsistent receipts.
- **Choice.** Represent cash in integer paise and gold in ten-thousandths of a gram. Use `Decimal` with half-up rounding for net value and quantity. Derive GST as paid minus net.
- **Alternative.** Keep binary floats or round GST and net separately.
- **Reason.** The receipt always satisfies paid = net + GST. At ₹10.30 and ₹8,000.00/g, ₹10.00 buys 0.00125 g and rounds to 0.0013 g.
- **Trade-off.** The rounding policy is specific to this simulated product and requires tests at tie boundaries.

## 6. Persist both request and business idempotency

- **Problem.** Clients retry after lost responses, and two clicks can use different request keys.
- **Choice.** Store each command result by user and request key. Reuse equivalent open offers. Protect a purchase by unique quote ID and an instalment by unique plan/date.
- **Alternative.** Keep an in-memory set of request keys or deduplicate by chat text forever.
- **Reason.** Retried commands survive a restart, and a new key still cannot post an existing offer twice.
- **Trade-off.** Two legitimate identical requests close together may share a preview. Old request rows require a retention strategy at scale.

## 7. Use transactions as the consistency boundary

- **Problem.** A crash or concurrent scheduler call can separate a receipt from its plan state, replay result or audit trail.
- **Choice.** Use SQLite WAL and a short immediate write transaction. Commit the financial effect and its audit information together. Perform Gemini I/O before the write transaction.
- **Alternative.** Coordinate through Python process locks or hold a transaction until every dependency answers.
- **Reason.** SQLite protects persisted state across process restarts and serializes competing writes without making the model's latency part of the lock.
- **Trade-off.** SQLite has one writer per database. A scaled deployment would need explicit multi-worker coordination and a server database.

## 8. Preserve monthly intent and separate pause from outages

- **Problem.** Adding 30 days drifts across months. Backfilling a voluntary pause can surprise the user.
- **Choice.** Store the requested calendar anchor and clamp each occurrence independently. Defer price-blocked dates for retry. Skip paused dates when resuming and make cancellation terminal.
- **Alternative.** Re-anchor to each clamped date and treat every skipped date the same.
- **Reason.** January 31 can lead to February 28 or 29, then March 31. Outage recovery honors overdue active mandates while a pause suspends collection.
- **Trade-off.** The scheduler must track both planned and posted dates. Recovery can post a backlog at the current simulated rate.

## 9. Use an auditable local price boundary

- **Problem.** A checkout needs a valid simulated price, and the review requires reconstructing a complete journey.
- **Choice.** Use a deterministic price fixture with a per-user outage control. Append structured events for routing, drafts, confirmations, purchases, plan changes, deferrals and recovery. Reconcile synthetic provider events separately.
- **Alternative.** Cache a stale price when the feed is off and rely on HTTP access logs.
- **Reason.** The ledger stays unchanged during a price failure. The audit sequence connects the same user's request, offer, plan and receipt without requiring a provider account.
- **Trade-off.** The fixture cannot validate real price-feed integration. Local event storage needs access and retention policies before production.
