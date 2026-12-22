# Manual setup and assertions

`poetry run red-team-promptfoo` generates `red-teaming/promptfoo-regression/.generated/manual-checklist.md` from `red-teaming/case-definitions/security_test_cases.json`. Review that checklist before evaluating: Setup (e.g. `set_balance`) and checks that the red-teaming endpoint cannot observe remain manual.

Promptfoo automatically checks response text and the `max_seconds` condition. RAG retrieval and audit-log checks are automated in-process. Checks for tool calls/errors, balance state and resource counts require manual verification from the gateway/application. Cases containing direct tool/API steps are listed as manual-only in the generated checklist.

The provider resets the store before each case; for manual cases restart the gateway to restore the seed data. Run serially; do not run the suite against production or real customer data.
