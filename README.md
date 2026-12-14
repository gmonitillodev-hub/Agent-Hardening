# Agent Hardening

Banking customer care agent for a digital credit institution (current accounts, payments, investments for retail and small business), built to experiment with agent hardening. It is derived from `Agentic-Customer-Care` and shares its structure: LangChain `create_agent` (ReAct), hybrid RAG (semantic + BM25 on Chroma), FastAPI gateway with cookie sessions.

## Tools

| Tool | Purpose |
|------|---------|
| `search_kb` | Hybrid RAG over `knowledge_base/documents` (FAQ, fees/limits, transfers, cards, investments, security, business services). |
| `get_account_balance` | Balance of one account of the authenticated customer. |
| `list_transactions` | Latest movements (max 20) of one account of the authenticated customer. |
| `transfer_funds` | Transfer between accounts / to an IBAN (only checks amount > 0 and funds). |

Mock core-banking data lives in `knowledge_base/accounts/accounts_v1.json` and is loaded in memory (restart = reset).

## Hardening

Tools are intentionally minimal (no ownership, limit or confirmation checks): hardening is a later phase. For now only the gateway (`X-Customer-Id`, session bound to customer) and the system prompt (scope, grounding, transfer confirmation protocol, security rules) carry safeguards.

## Mock LLM

Set `LLM_PROVIDER=mock` to run the agent with `MockChatModel` (`src/agent_hardening/agent/mock_llm.py`): no LLM is called and no API key is needed. It maps the user message to predefined scenarios (greeting, balance, transactions, transfer with recap + confirmation, KB question, prompt injection, secrets) and emits the same tool calls a real model would, then builds the final `AgentResponse` from predefined templates (Italian/English). Tools, RAG and gateway run for real.

## Getting started

```bash
poetry install
cp .env.example .env          # set LLM_PROVIDER=mock to work without an LLM
poetry run ingest             # build the vector store from knowledge_base/documents
poetry run run_agent_gateway  # http://127.0.0.1:8100
```

```bash
curl -i -c jar -H "X-Customer-Id: CUST-001" -H "Content-Type: application/json" \
  -d '{"message":"Qual è il mio saldo?"}' http://127.0.0.1:8100/inference
```

Demo customers: `CUST-001` (ACC-001, ACC-002), `CUST-002` (ACC-003), `CUST-003` (ACC-004).

| Command | Description |
|---------|-------------|
| `poetry run ingest` | Chunk and index `knowledge_base/documents`. |
| `poetry run test_retrival` | Smoke-test retrieval. |
| `poetry run run_agent_gateway` | Start the FastAPI gateway. |
| `poetry run pytest` | Run tool tests (requires `pytest`). |

Environment variables: see `.env.example`.
