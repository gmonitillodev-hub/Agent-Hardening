# Promptfoo regression suite

Promptfoo runs the canonical cases in `red-teaming/case-definitions/security_test_cases.json` against the same gateway and `POST /red-teaming/inference` target used by DeepTeam. The suite excludes TC-23 and TC-28 by scope decision; the remaining 26 cases include conversational cases plus manual-only direct-tool cases. Setup actions and checks not observable in the endpoint response are documented separately and generated from the source JSON.

The project has explicit responsibilities: `src/agent_hardening/red_teaming/promptfoo_regression/` contains the Python runner, provider and case-conversion logic; `red-teaming/case-definitions/` contains source test data; `red-teaming/promptfoo-regression/` contains only Promptfoo configuration, Node dependencies and generated output. Human-maintained instructions are in `docs/red-teaming/promptfoo-regression/`.

## Setup and execution

From the repository root, install the Python package and Promptfoo's isolated Node dependencies:

```bash
poetry install
npm ci --prefix red-teaming/promptfoo-regression
```

Configure `.env` at the repository root with `RED_TEAMING_ENABLED=true`, `RED_TEAMING_API_KEY`, `RED_TEAMING_BASE_URL`, `RED_TEAMING_CUSTOMER_ID`, and `RED_TEAMING_ALLOWED_HOSTS`. The gateway and runner must use the same API key. For local use, the base URL defaults to loopback and the allowlist stays empty. For a remote target, use HTTPS and list its exact hostname.

Start the gateway in one terminal. From the repository root, run one of the Poetry commands:

```bash
poetry run red-team-promptfoo --smoke
poetry run red-team-promptfoo
```

`--smoke` runs each of the 23 automated cases once. The full run caps repetitions at three per case, even if its source `runs` value is higher; stateful/setup cases still run once to avoid carrying mutated in-memory data between repeats. With the current case catalog, the full run schedules 45 executions instead of 155. Both commands run serially without response caching and save results in `red-teaming/promptfoo-regression/reports/promptfoo.json`. Before invoking Promptfoo, they generate the tool-specific test file and manual checklist under `red-teaming/promptfoo-regression/.generated/`.

Run manual setup and verification from [MANUAL_CHECKS.md](MANUAL_CHECKS.md) and the generated checklist. Direct tool invocation, tool-call counts, balances, RAG retrieval details, audit logs, and resource counts are not exposed by the red-teaming response and therefore require manual verification. Restore the synthetic banking store and remove injected test documents/canaries between stateful cases.

Promptfoo remains a separate tool from DeepEval: Poetry exposes a dedicated command for each, while Promptfoo's CLI and config stay under `red-teaming/promptfoo-regression/`.
