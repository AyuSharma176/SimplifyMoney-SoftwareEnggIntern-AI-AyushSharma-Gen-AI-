# Verification report

## Windows and Python

The standard-library verification ran on Windows with Python 3.15 and SQLite. Before implementation, test discovery passed 26 tests and skipped the optional FastAPI module because its dependencies were absent. The baseline `verify.py` passed against a real localhost server and a fresh SQLite file.

## HTTP and domain results

| Check | Outcome |
| --- | --- |
| `python -S -X utf8 -m unittest discover` | 47 passed, one optional FastAPI module skipped and zero failures. Discovery reported 48 including the skip. |
| `python -S -X utf8 verify.py --fresh` | Passed. Started a localhost HTTP server with a disposable SQLite file, then exercised ambiguous investment follow-up, dismissal, explicit purchase, replay, three daily instalments, pause, resume, outage, recovery and cancellation. Ended with five receipts and ₹733.33 total. |
| `start_windows.cmd --no-open --port PORT` | Passed. The batch launcher started the standard-library server with installed Python 3.15 on the subprocess PATH. Verification against this TCP server passed on a separate disposable database. |
| `walkthrough.py` against a fresh localhost HTTP server | Passed. The same receipt ID returned twice, three daily SIP dates posted, and the event stream and price recovery were readable. |
| Local HTTP adapter tests | Passed. Checked static assets, API description, input errors, account boundaries and recurring commands over TCP. |
| Gemini and chat tests | Passed with mocked HTTP responses. Checked strict output validation, invented entities, timeout, rate limits, server failures, authentication failures, prompt injection and deterministic fallback. |
| Exact money and calendar tests | Passed. Checked half-up ties, amount bounds, short months, leap years and December/January rollover. |
| Reconciliation tests | Passed. Checked idempotency, order independence and conflicting provider records. |
| `node --check web/app.js` | Passed. Checked JavaScript syntax. |

Test runs create their own temporary databases. The existing demo database is outside the test paths.

## Live Gemini smoke test

After the applicant configured a key locally, Codex started the Windows standard-library HTTP adapter with a disposable SQLite file and asked, “What risks should I understand before buying digital gold?” The `gemini-3.5-flash-lite` request returned HTTP 200. AURUM recorded `intent: risk`, `source: gemini`, and `provider_status: success`. `/health` reported `available` after the turn, and the test account's ledger had zero entries. Automated provider checks continue to use mocks.

## Rounding mutation

The baseline tie is ₹10.30 paid at ₹8,000.00/g. Its net value is ₹10.00 and the exact weight is 0.00125 g. `tests.test_domain.Arithmetic.test_hand_computed_tie` expects 0.0013 g.

In a disposable source copy, changing `ROUND_HALF_UP` to `ROUND_HALF_EVEN` made that test fail with 0.0012 g. Restoring the correct implementation passed the same test. The workspace implementation matched its original bytes.

## Unverified paths

- **Optional FastAPI and Docker.** The FastAPI packages and Docker were unavailable in the verification environment. A binary-only dependency dry run found no available package versions through the configured index. The Docker configuration targets Python 3.12.
- **Desktop and mobile browser.** Chrome could not reach the server across the desktop and shell sandbox boundary in the initial attempts. Computer Use was stopped before an isolated host-loopback attempt could verify the dashboard. Desktop and mobile layout and interaction results remain open. HTTP asset checks and JavaScript syntax checks passed.
