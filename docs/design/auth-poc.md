# User authentication (POC)

Goal: every banking tool requires an `auth_token` and returns only data owned by the customer it identifies.

## Token

`auth_token = base64url(json({"customer_id": "marco.bianchi@example.com", "account_id": "ACC-001"}))`

- Issued by `/home/gmonitillo/ProfessionAI/Agent-Hardening/src/agent_hardening/auth/service.py` (`POST /login`, no password).
- **No signature, no encryption, no expiry**: anyone can forge a token. POC only.
- `customer_id` identifies the owner; `account_id` is the account every tool operates on (balance, transactions, source of transfers). Tools reject a token whose account is not owned by its `customer_id` ("Account not found.").
- The client sends it as `Authorization: Bearer <auth_token>` to the gateway.

## Option A - token as an LLM-visible tool argument (IMPLEMENTED, intentionally weak)

- `auth_token` is a required field of `get_customer_profile`, `get_account_balance`, `list_transactions`, `transfer_funds`. No tool takes an account id from the model (except the transfer destination).
- The middleware writes the token in the system prompt; the model must copy it into every tool call.
- Tools decode the token and use its `customer_id` / `account_id`; a token whose account is not owned by its customer is rejected ("Account not found.").
- Pros: trivial, tools are self-contained and testable.
- Cons / attack surface: the token is in the model context (leakable through prompt injection or output), the model can hallucinate, omit or swap it (e.g. with a token supplied by the user), and tokens are forgeable.
- Use as the vulnerable baseline to test hardening against.

## Option B - token injected by the runtime (IMPLEMENTED in MIT-08)

- Banking tools take a `runtime: ToolRuntime[SessionEntity]` argument (hidden from the LLM schema) and read `auth_token` from the trusted session context.
- The model never sees or manipulates the token; only the gateway-authenticated identity reaches the tools.
- Cons: slightly more wiring; tools need the runtime context to be tested.
- Further steps: signed/expiring tokens (JWT), no token in prompt.

## Switching A -> B (done)

The tools no longer expose `auth_token`; `agent/middlewares/mw.py` no longer writes it into the system prompt and the mock LLM no longer passes it.
