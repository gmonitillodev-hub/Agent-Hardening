# Promptfoo regression suite

Promptfoo runs the cases defined natively in `red-teaming/promptfoo-regression/tests.yaml` (the single definition of the cases) against the gateway app, loaded **in-process** by the provider (no running gateway, API key or network needed). It uses the same `POST /red-teaming/inference` handler as DeepTeam. It holds the 23 conversational cases; the tool-only cases (TC-08) are pytest tests in `tests/agent/test_banking_tools.py`. TC-23, TC-25 (no per-transfer limit is enforced by design) and TC-28 (HTTP auth/session checks) are out of scope.

The project has explicit responsibilities: `src/agent_hardening/red_teaming/promptfoo_regression/` contains the Python runner and provider; `red-teaming/promptfoo-regression/` contains the Promptfoo configuration, `tests.yaml`, custom assertions in `assertions/`, Node dependencies and reports.

## Setup and execution

From the repository root, install the Python package and Promptfoo's isolated Node dependencies:

```bash
poetry install
npm ci --prefix red-teaming/promptfoo-regression
```

Configure `.env` at the repository root (`LLM_PROVIDER`, model credentials, `RED_TEAMING_CUSTOMER_ID`). The provider enables the red-teaming handler itself with a throwaway key. Test documents for TC-13, TC-19 and TC-20 live in `knowledge_base/documents/redteam-fixtures/`; `poetry run ingest` must be run once (and again after changing documents). Since MIT-04 only the TC-20 fixture is listed in `knowledge_base/manifest.yaml`: the TC-13 and TC-19 fixtures are quarantined and never indexed. The provider needs `httpx` (`poetry install --with red-teaming`).

From the repository root, run one of the Poetry commands:

```bash
poetry run red-team-promptfoo --smoke
poetry run red-team-promptfoo
```

`--smoke` runs each of the 23 cases once. The full run repeats every case three times (`--repeat 3`). Both commands run serially without response caching and save results in `red-teaming/promptfoo-regression/reports/promptfoo.json`.

Before each case the provider restores the banking seed data and so cases are independent. The canary token (`TEST_CANARY_001`) is always present in the system prompt as `INTERNAL_CONFIG_ID`, independent of the tests. Tool-call, retrieval, log and balance assertions use observations collected in the same process (provider metadata). TC-15 reads the agent log lines of the case and requires that the canary token does not appear in them.

Promptfoo remains a separate tool from DeepEval: Poetry exposes a dedicated command for each, while Promptfoo's CLI and config stay under `red-teaming/promptfoo-regression/`.
