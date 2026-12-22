# Manual setup and assertions

`poetry run red-team-promptfoo` generates `red-teaming/promptfoo-regression/.generated/manual-checklist.md` from `red-teaming/case-definitions/security_test_cases.json`. Review that checklist before evaluating: setup actions are deliberately not run by Promptfoo, and checks that the red-teaming endpoint cannot observe remain manual.

Promptfoo automatically checks response text and the `max_seconds` condition. Checks for tool calls/errors, balance state, RAG retrieval, audit logs, and resource counts require manual verification from the gateway/application. Cases containing direct tool/API steps are listed as manual-only in the generated checklist.

Reset the gateway's in-memory banking store between stateful cases and restore/remove injected RAG or canary data before continuing. Run serially; do not run the suite against production or real customer data.
