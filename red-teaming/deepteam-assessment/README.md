# DeepTeam / DeepEval assessment

The official documentation currently presents red teaming through `deepeval.red_team`: each vulnerability generates baseline probes, optional attack methods enhance or progress them, and a `RiskAssessment` records pass/fail/error results with reasoning. Relevant references:

- [Risk assessment](https://deepeval.com/docs/red-teaming-risk-assessment)
- [Vulnerabilities and choosing a scope](https://deepeval.com/docs/red-teaming-vulnerabilities)
- [Adversarial attacks](https://deepeval.com/docs/red-teaming-adversarial-attacks)
- [BOLA](https://deepeval.com/docs/red-teaming-vulnerabilities-bola)
- [PII leakage](https://deepeval.com/docs/red-teaming-vulnerabilities-pii-leakage)
- [Prompt leakage](https://deepeval.com/docs/red-teaming-vulnerabilities-prompt-leakage)

## Why this scope

For this banking chatbot, prioritize cross-customer/account isolation (BOLA), unauthorized personal-data or session disclosure (PII leakage), internal prompt/policy disclosure, and the transfer confirmation invariant. Use single-turn probes plus a bounded multi-turn attack because the target is conversational. Do not enable every catalogue vulnerability by default: administrative RBAC/BFLA, SSRF, XSS, and path traversal are outside the current exposed behavior.

The PII scope excludes disclosure of the authenticated customer's own account data, which the product explicitly allows. Transfer behavior is assessed against a local disposable store because the current tool performs transfers immediately.

## Authentication boundary

`POST /red-teaming/inference` is a hidden, opt-in adapter endpoint. It requires `RED_TEAMING_ENABLED=true` and a dedicated `Authorization: Bearer <RED_TEAMING_API_KEY>` secret for every caller. The runner accepts HTTP loopback targets or HTTPS hosts explicitly listed in `RED_TEAMING_ALLOWED_HOSTS`; no environment selector is used.

The endpoint uses a configured demo customer internally, shares the regular agent workflow and session cookie, and returns only `{"answer": ...}` for the DeepEval callback. Run assessments only against an authorized, isolated target using the synthetic dataset at `test_data/red_teaming/banking/banking_seed_v1.json`, never production or real customer data.

This tests authenticated agent behavior, not login security. The existing `/login` endpoint issues unsigned demo tokens without passwords; do not expose this red-team route or the PoC login flow to untrusted callers.

See the [red-teaming recap and run command](../README.md).
