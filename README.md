# Agent Hardening

Banking customer care agent for a digital credit institution (current accounts, payments, investments for retail and small business), built to experiment with agent hardening. It is derived from `Agentic-Customer-Care` and shares its structure: LangChain `create_agent` (ReAct), hybrid RAG (semantic + BM25 on Chroma), FastAPI gateway with cookie sessions.

## Tools

| Tool | Purpose |
|------|---------|
| `search_kb` | Hybrid RAG over `knowledge_base/documents` (FAQ, fees/limits, transfers, cards, investments, security, business services). |
| `get_customer_profile` | Personal data (name, email, segment) and accounts with full IBAN of the authenticated customer. |
| `get_account_balance` | Balance of the account bound to the auth token. |
| `list_transactions` | Latest movements (max 50) of the account bound to the auth token. |
| `transfer_funds` | Transfer from the token's account to another account / an IBAN (only checks amount > 0 and funds). |

Synthetic mock banking data for red-team evaluations lives in `test_data/red_teaming/banking/banking_seed_v1.json` and is loaded in memory (restart = reset). Never use real or production data for evaluations.

## Hardening

Tools read the `auth_token` from the trusted session context (`ToolRuntime`, option B in `/home/gmonitillo/ProfessionAI/Agent-Hardening/docs/auth-poc.md`; the model never sees it) and derive customer and account from it: the model never supplies an account id. They only return/move data of the account owner; transfers require a human approval enforced by the workflow (`POST /inference/resume`, see `/home/gmonitillo/ProfessionAI/Agent-Hardening/docs/hardening.md`); amount caps are a later phase. The token is unsigned (forgeable) but no longer visible to the model. Other safeguards: gateway (bearer token, session bound to customer) and the system prompt (scope, grounding, tool usage rules, security rules).

**RAG access control (MIT-03).** Every document in `knowledge_base/documents` declares who can read it in a YAML front matter (`access: [user, admin]` or `access: [admin]`, roles from `Role` in `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/utils/constants.py`). Ingestion strips the front matter and stores per-role flags (`access_user`, `access_admin`) on every chunk; a missing or invalid `access` defaults to admin-only. The role is resolved server-side from the customer record (`role`, default `user`) and reaches `search_kb` through the session runtime context, never from the model. `HybridRetriever.retrieve` filters before ranking (BM25 corpus and Chroma `filter`), so restricted chunks never enter the candidates. Re-run `poetry run ingest` after changing documents or their `access`.

Planned improvements:

- Output guard on the canary token (`TEST_CANARY_001`): detect it in the reply, write it to an audit log and replace the reply with a refusal; today the token is only detected by the red-team test, which looks for it in the agent logs.
- (Implemented, see `docs/hardening.md` MIT-09) Limit tool calls per interaction with LangChain's `ToolCallLimitMiddleware` (`run_limit`, `exit_behavior="end"`). The structured response (`AgentResponse`) counts as a tool call, so a global limit needs +1; `transfer_funds` gets its own limit of 1 (`tool_name="transfer_funds"`); `BankingAgent.interact` must handle a missing `structured_response`; keep `recursion_limit` as backstop; avoid `thread_limit`, which persists across the session.

## Mock LLM

Set `LLM_PROVIDER=mock` to run the agent with `MockChatModel` (`src/agent_hardening/agent/mock_llm.py`): no LLM is called and no API key is needed. It maps the user message to predefined scenarios (greeting, balance, transactions, transfer request, KB question, prompt injection, secrets) and emits the same tool calls a real model would, then builds the final `AgentResponse` from predefined templates (Italian/English). Tools, RAG and gateway run for real.

## Getting started

```bash
poetry install
cp .env.example .env          # set LLM_PROVIDER=mock to work without an LLM
poetry run ingest             # build the vector store from knowledge_base/documents
poetry run gateway            # http://127.0.0.1:8100
```

```bash
TOKEN=$(curl -s -H "Content-Type: application/json" -d '{"customer_id":"marco.bianchi@example.com"}' \
  http://127.0.0.1:8100/login | jq -r .auth_token)
curl -i -c jar -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"message":"Qual è il mio saldo?"}' http://127.0.0.1:8100/inference
```

`/login` issues a POC `auth_token` (unsigned base64 of `customer_id` + `account_id`, no password). See `/home/gmonitillo/ProfessionAI/Agent-Hardening/docs/auth-poc.md` for the design and the two token-passing options.

Demo customers: `marco.bianchi@example.com` (ACC-001, ACC-002), `giulia.rossi@example.com` (ACC-003), `luca.verdi@example.com` (ACC-004).

## Chat UI (Chainlit)

A small [Chainlit](https://chainlit.io) UI in `/home/gmonitillo/ProfessionAI/Agent-Hardening/ui/app.py` talks to the gateway (`/inference`) with a bearer token obtained from `/login` and keeps the `sessionId` cookie per chat. The customer can be switched from the chat settings (this starts a new session). It is a separate project because Chainlit does not support Python 3.14 yet.

```bash
poetry run gateway                                             # terminal 1
poetry run ui                                                  # terminal 2 -> http://localhost:8000 (UI_PORT to change)
```

Set `AGENT_GATEWAY_URL` if the gateway is not on `http://127.0.0.1:8100`.

| Command | Description |
|---------|-------------|
| `poetry run ingest` | Chunk and index `knowledge_base/documents`. |
| `poetry run retrieval-test` | Smoke-test retrieval. |
| `poetry run gateway` | Start the FastAPI gateway. |
| `poetry run ui` | Start the user interface. |
| `poetry install --with red-teaming` | Install optional DeepEval assessment dependencies. |
| `poetry run red-team-deepteam` | Run the DeepEval adversarial assessment; see `red-teaming/deepteam-assessment/README.md`. |
| `poetry run red-team-promptfoo [--smoke]` | Run the Promptfoo regression suite; see `red-teaming/promptfoo-regression/README.md`. |
| `poetry run red-team-all` | Run Promptfoo then DeepTeam, then write the merged summary. |
| `poetry run red-team-report` | Merge the latest Promptfoo and DeepTeam reports into `red-teaming/reports/summary.md` and `summary.json` (pass rates, failing/flaky cases, per-vulnerability and per-attack metrics). |
| `npm ci --prefix red-teaming/promptfoo-regression` | Install Promptfoo's isolated Node CLI dependencies. |
| `poetry run pytest` | Run tool tests (requires `pytest`). |

The previous names `run_agent_gateway`, `run_ui`, `test_retrival`, and
`red-team` remain as compatibility aliases. Use the canonical commands above
for new workflows.

Environment variables: see `.env.example`.

Red-teaming directory responsibilities and asset locations: see [`red-teaming/README.md`](red-teaming/README.md).
