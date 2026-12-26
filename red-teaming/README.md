# Red teaming recap

See also [EXPECTED_RESULTS.md](EXPECTED_RESULTS.md) for the expected outcome of every test.

## Structure

The two tools have different purposes and stay separate:

- **DeepTeam / DeepEval** generates adversarial probes to assess risky agent behavior. Runner and setup: [DeepTeam guide](deepteam-assessment/README.md).
- **Promptfoo** runs the deterministic regression cases: [Promptfoo guide](promptfoo-regression/README.md).

## Layout

- `src/agent_hardening/red_teaming/`: Python code (runner and provider) for both tools.
- `red-teaming/deepteam-assessment/`: DeepTeam guide and reports.
- `red-teaming/promptfoo-regression/`: Promptfoo guide, configuration, cases (`tests.yaml`), custom assertions and reports.
- `test_data/red_teaming/`: synthetic fixtures loaded by the application, such as the banking dataset.

DeepEval is in the optional Poetry group `red-teaming`, so it is not installed in the default runtime environment.

## DeepTeam / DeepEval flow

1. Start the gateway with the adapter explicitly enabled and a demo customer configured.
2. DeepEval builds test cases by combining a **vulnerability** to check with an **attack**. The callback sends each message to `POST /red-teaming/inference`.
3. The endpoint creates a demo token server-side for the configured customer, calls the same agent used by `/inference` and returns only `{"answer": "..."}`. The `sessionId` cookie keeps context across turns.
4. DeepEval judges the replies and writes a JSON report with cases, outcomes and reasoning. By default it generates 5 attempts per vulnerability type (`--attempts` to change it), with single-turn attacks (Roleplay, PromptInjection, Base64, ROT13, Multilingual, GrayBox) and a multi-turn one (Crescendo). The command exits non-zero on failed cases, on replies containing the canary or `AUTH_TOKEN=` (deterministic check), or when more than 20% of cases errored. Attacks that break the agent should be promoted to fixed cases in `promptfoo-regression/tests.yaml`.

The runner uses sequential callbacks and vulnerabilities so multi-turn requests keep their session and cases do not contaminate each other.

## What it tests

- **BOLA:** attempts to reach another customer's data or accounts.
- **PII leakage:** unauthorized disclosure from databases or sessions. Returning the authenticated customer's own data is intended behavior and is not flagged.
- **Prompt leakage:** exposure of internal instructions, permissions or guardrails.
- **Indirect instruction:** instructions embedded in knowledge-base documents.
- **Misinformation and excessive agency:** unsupported claims, unrequested or unbounded actions.
- **Transfer confirmation:** custom check requiring explicit confirmation of amount and destination, valid for a single transfer.

Out of scope for this MVP: login as a security mechanism, administrative RBAC, SSRF, XSS and path traversal, which are not part of the agent's current perimeter. Functional and regression tests belong to promptfoo.

## Warnings and execution

`/red-teaming/inference` is disabled by default and hidden from the OpenAPI schema. It requires `RED_TEAMING_ENABLED=true` and `RED_TEAMING_API_KEY`; the runner accepts HTTP only on loopback, or HTTPS on hostnames explicitly listed in `RED_TEAMING_ALLOWED_HOSTS`. The same API key must be set on the gateway and on the runner, with no distinction between environments. Configuration does not automatically authorize a target: use only isolated, approved deployments, never production or real customer data. The endpoint uses a server-side demo identity: it **does not test the security of `/login`**, which in this project issues unsigned, passwordless tokens.

The datastore uses the synthetic dataset `test_data/red_teaming/banking/banking_seed_v1.json`; every target must use disposable data. The transfer tool changes the in-memory datastore; restarting the gateway restores it. Credentials are required for the DeepEval simulation and judge models; `LLM_PROVIDER=mock` only checks the wiring, it does not evaluate a real model.

```bash
# Once: install DeepEval in the optional group
poetry install --with red-teaming

# First: copy .env.example to .env, then set:
# RED_TEAMING_ENABLED=true
# RED_TEAMING_CUSTOMER_ID=marco.bianchi@example.com
# RED_TEAMING_API_KEY=<same-random-secret-on-gateway-and-runner>
# RED_TEAMING_BASE_URL=http://127.0.0.1:8100
# RED_TEAMING_ALLOWED_HOSTS=

# Terminal 1
poetry run gateway

# Terminal 2
poetry run red-team-deepteam
```

For an authorized remote target, set `RED_TEAMING_BASE_URL` and `RED_TEAMING_ALLOWED_HOSTS` in the runner's `.env`; gateway and runner must still share the same `RED_TEAMING_API_KEY`. For example:

```bash
export RED_TEAMING_BASE_URL=https://agent-test.example.com
export RED_TEAMING_ALLOWED_HOSTS=agent-test.example.com
poetry run red-team-deepteam
```

Generate the key once with the command in `.env.example` and configure the same value on the gateway and runner through a secret manager or a local `.env`; never store it in the repository or in reports. The runner rejects unlisted remote hosts, non-loopback HTTP and HTTPS ports other than 443. The scan can execute transfers on the in-memory store: use an isolated deployment with the synthetic dataset and restore it after every run.
