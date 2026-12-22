# AURUM architecture

AURUM is a localhost simulator with a vanilla browser dashboard, two HTTP adapters, deterministic Python services and SQLite. Gemini is an optional language classifier. The fixed local rate and the simulated clock make outcomes reproducible.

## Request lifecycle

1. A session creates a public user ID and an opaque bearer token. SQLite stores the token digest. Customer requests resolve the authenticated user before reading or changing state.
2. The HTTP adapter validates envelopes and requires an idempotency key for commands. A request key is scoped to the resolved user. Repeating the same key and command returns the persisted result. A different command under that key conflicts.
3. Chat reads the user's bounded dialogue context and simulated date. Input checks handle recognizable injection, malformed input and ambiguous terms. Eligible messages can go to the configured classifier along with relevant typed context. The HTTP model call runs outside the SQLite write transaction.
4. The provider response must match the expected schema and enum. Python checks proposed amounts, dates and frequencies against text and valid pending context. Invalid or unavailable model output falls back to deterministic rules. Replies use controlled text and validated service values.
5. The service rechecks the current context and replay state within the write transaction. A quote or SIP preview supplies an owned offer ID with explicit terms and expiry.
6. Confirmation reads that offer under the same user and validates its status and time. A valid purchase adds a receipt, or a valid SIP review creates its recurring plan. A stale or dismissed offer cannot subsequently post. A replay of a confirmed ID returns its existing result.
7. A successful transaction commits the ledger or plan changes and related audit events together. A dependency error leaves no new receipt. An exception rolls back the write transaction.

```mermaid
sequenceDiagram
    participant Browser
    participant API as HTTP adapter
    participant Chat as Chat service
    participant AI as Optional Gemini
    participant DB as SQLite
    Browser->>API: POST chat with session and request key
    API->>Chat: Validated message and user ID
    Chat->>DB: Read context and replay state
    opt Configured and eligible
        Chat->>AI: Message and bounded typed context
        AI-->>Chat: Candidate intent and entities
    end
    Chat->>DB: Recheck context, persist preview and events
    API-->>Browser: Offer ID, terms and expiry
    Browser->>API: POST confirm with offer ID and key
    API->>DB: Validate ownership and atomically post or replay
    API-->>Browser: Stored result
```

## Schema and responsibilities

| Table | Responsibility and constraints |
| --- | --- |
| `users` | Public ID, unique bearer digest, conversation context and per-user demo controls. |
| `chat_turns` | Local message/response pairs, timestamps and request IDs. History serves the latest 100 turns in chronological order. |
| `offers` | User-owned preview ID, serialized terms, expiry, status and persisted confirmed result. |
| `plans` | User-owned recurring mandate, amount, frequency, original day, next due date and retry deadline. |
| `ledger` | Receipt ID, owner, payment parts, gold units and posting date. A unique quote ID protects purchases. A unique plan/date pair protects SIP occurrences. |
| `requests` | Original command, status and response under the primary key `(user_id, key)`. |
| `events` | Logical event sequence, user, time, request ID, kind and structured details. |

SQLite WAL permits reads during short write transactions. `BEGIN IMMEDIATE` serializes updates from concurrent commands and the worker. The schema upgrade reconstructs saved turns from legacy events. Undated legacy dialogue context expires on upgrade. Existing balances keep their identifiers and amounts, and receipts remain readable during a feed outage.

## Money and calendar

INR is converted to integer paise. For a tax-inclusive amount, `Decimal` divides by 1.03 and rounds the net to the nearest paise, half up. Simulated GST is the difference. The net is divided by the rate and rounded half up to 0.0001 g. JSON uses two-decimal INR strings and four-decimal gram strings.

The worker wakes every 15 seconds while the service runs. Each active plan advances from its stored due date. Monthly plans use the original day of month as an anchor. Short months clamp to their last day, and longer months can return to the original anchor. Pausing stops collection and resuming skips through the current day. Cancelling is terminal. An unavailable price defers the occurrence and retains the due date. Restoration can post eligible dates with their original due dates and actual simulated posting time.

## Trace a user's journey

Read the authenticated `GET /events` stream or run `python -S -X utf8 -m gold.trace USER_ID` against the same database as the server. Use `seq` for sequence order and the request ID to connect received, routed and finished events. Look for offer IDs on preview and confirmation events, plan IDs on schedule events, and receipt IDs on posting and replay. Use the outage and recovery events to explain a delay between an instalment's due date and its posting date.

The browser uses session storage for the bearer token. Reloading the same tab recovers the same user and local history. The server expires dialogue context after 30 minutes of real elapsed time. Offer expiry uses the simulation clock. The hosted classifier receives the current eligible message and selected typed slots. Recognizable credentials, emails, app identifiers and `+91` mobile numbers are redacted from stored chat and skip provider calls. Account history and bearer tokens stay in the local system. Use synthetic text in this local demo.
