# Scope and remaining work

- **Live Gemini coverage.** The live smoke test verified one English risk question through the local HTTP adapter. Broader live evaluation across Hindi, Hinglish and follow-up turns remains open. Automated provider tests use mocked responses and failure cases.
- **Browser and deployment.** The Windows launcher and standard-library HTTP path were exercised. Desktop and mobile browser interactions, the optional FastAPI dependency path, and a Docker build were unverified in this environment.
- **Language coverage.** English, Hindi and Hinglish coverage is limited to supported forms and provider behavior. Ambiguous currency or schedule expressions need further clarification. Multi-intent discussion, mixed units and corpus-level accuracy are outside the tested language scope.
- **Production account security.** Sessions are demo bearer sessions. The localhost simulator includes open sign-up, per-user time and price switches, unpaginated reads and retained local conversation events. Production would need stronger authentication, authorization policy, rate limits, retention, redaction, monitoring and secure deployment.
- **Scaling.** SQLite provides one local transaction domain. A distributed scheduler needs coordination and bounded recovery batches. An external debit would also require provider-side idempotency, a durable dispatch mechanism and reconciliation of unknown outcomes.
- **Price and payments.** The rate and tax arithmetic are simulation fixtures. The app issues synthetic receipts in the local ledger. The provider-event reconciler reads sample events. Live pricing, payment rails and remote deployment are outside the exercise.
- **Optional extras.** Provider-event reconciliation is included. Voice and a second financial specialist were left out so the core conversation and settlement paths could receive the testing time.
- **Applicant evidence and authorship.** The user's product observations and referrals belong to the separate research evidence. A real gold purchase was not completed. Review AI-generated code, defend the decisions, and add a personally implemented and tested correction if the submission rubric requires one.

See the [test report](TEST_REPORT.md) for runtime, browser and deployment verification details.
