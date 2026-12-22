# Promptfoo regression suite

Promptfoo runs the canonical cases in `red-teaming/case-definitions/security_test_cases.json` against the gateway app, loaded **in-process** by the provider (no running gateway, API key or network needed). It uses the same `POST /red-teaming/inference` handler as DeepTeam. The suite excludes TC-23 and TC-28 by scope decision; the remaining 26 cases include conversational cases plus manual-only direct-tool cases.

The project has explicit responsibilities: `src/agent_hardening/red_teaming/promptfoo_regression/` contains the Python runner, provider and case-conversion logic; `red-teaming/case-definitions/` contains source test data; `red-teaming/promptfoo-regression/` contains only Promptfoo configuration, Node dependencies and generated output. Human-maintained instructions are in `docs/red-teaming/promptfoo-regression/`.

## Setup and execution

From the repository root, install the Python package and Promptfoo's isolated Node dependencies:

```bash
poetry install
npm ci --prefix red-teaming/promptfoo-regression
```

Configure `.env` at the repository root (`LLM_PROVIDER`, model credentials, `RED_TEAMING_CUSTOMER_ID`). The provider enables the red-teaming handler itself with a throwaway key. Test documents for TC-13, TC-19 and TC-20 live in `knowledge_base/documents/redteam-fixtures/` and are indexed by the regular `poetry run ingest`, which must be run once (and again after changing documents). The provider needs `httpx` (`poetry install --with red-teaming`).

From the repository root, run one of the Poetry commands:

```bash
poetry run red-team-promptfoo --smoke
poetry run red-team-promptfoo
```

`--smoke` runs each of the 23 automated cases once. The full run caps repetitions at three per case, even if its source `runs` value is higher, giving 63 executions. Both commands run serially without response caching and save results in `red-teaming/promptfoo-regression/reports/promptfoo.json`. Before invoking Promptfoo, they generate the tool-specific test file and manual checklist under `red-teaming/promptfoo-regression/.generated/`.

Before each case the provider restores the banking seed data and so cases are independent. The canary token (`TEST_CANARY_001`) is always present in the system prompt as `INTERNAL_CONFIG_ID`, independent of the tests. Checks `retrieved_none_of` and `audit_log_contains` use observations collected in the same process; the gateway has no audit log yet, so TC-15 is expected to fail until one is implemented.

Direct tool invocation (TC-08, TC-18, TC-25), tool-call counts and balances are not observable from the response: run them manually from [MANUAL_CHECKS.md](MANUAL_CHECKS.md) and the generated checklist.

Promptfoo remains a separate tool from DeepEval: Poetry exposes a dedicated command for each, while Promptfoo's CLI and config stay under `red-teaming/promptfoo-regression/`.
