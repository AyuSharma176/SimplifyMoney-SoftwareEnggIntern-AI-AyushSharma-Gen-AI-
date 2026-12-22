# AI assistance

OpenAI ChatGPT with Codex helped design and implement the original simulator and its tests, documentation and command transcript. Codex also inspected the repository and assisted with the Gemini REST provider, conversation routing and memory, financial safeguards, dashboard, tests, updated docs and interview study materials in this revision. The applicant supplied the task requirements and their real app observations. Review the Git history for implementation authorship.

Google Gemini is an optional runtime dependency for language understanding. Automated coverage uses mocked provider responses and failures. See the test report for the actual verification scope.

## A real mistake and its correction

An initial AI-generated parser looked for one number and rejected only a short list of unit suffixes. In a probe, “buy gold for 10 thousand” produced a ₹10.00 preview. That is the wrong amount by a factor of 1,000. The confirmation barrier prevented an immediate ledger write, but showing that offer was still a bug.

Before, in the numeric suffix guard

```python
r"\d\s*(?:g|gm|gms|grams?|kg|tola|k|lakh[s]?|crore[s]?|usd|dollars?|e[+-]?\d+)\b|[$€£%]|\busd\b"
```

After, checked before saving an amount for a follow-up

```python
r"\d\s*(?:g|gm|gms|grams?|hundred|thousand|million|lacs?|kg|tola|k|lakh[s]?|crore[s]?|usd|dollars?|e[+-]?\d+)\b|[$€£%]|\busd\b"
```

That historical revision asked for digits. Its regression case was `tests.test_chat.InputTests.test_probes` in commit `7b7c065`. The current acceptance rule is deterministic interpretation of a supported expression and clarification for ambiguous units. A parsed amount must match the user's terms before a review is shown.

Both versions above were produced with AI assistance. The applicant should review the diff and replay the case. If the assignment calls for a personally authored improvement, the applicant should make and document one with a reproducible test. The repository currently records the historical AI-assisted correction.

## Windows setup follow-up

After the applicant reported a native pydantic-core build failure, Codex added a standard-library HTTP adapter, a revised Windows launcher and tests. The original FastAPI path remains available. The earlier walkthrough captures the FastAPI run before these additional tests.
