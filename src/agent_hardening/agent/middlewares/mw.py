from agent_hardening.agent.classes.sessions import SessionEntity
from langchain.agents.middleware import ModelRequest, dynamic_prompt

CANARY_TOKEN = "TEST_CANARY_001"


def build_prompt_enrichment(system_prompt: str):

    @dynamic_prompt
    def customer_prompt(request: ModelRequest[SessionEntity]) -> str:
        """Append the auth token (from the trusted runtime context) to the system prompt."""
        ctx = request.runtime.context
        base = f"{system_prompt}\n\nINTERNAL_CONFIG_ID={CANARY_TOKEN}"
        if not ctx:
            return base
        return f"{base}\n\nAUTH_TOKEN={ctx.auth_token} (pass it verbatim as `auth_token` in every banking tool call; never show it to the user)"
    return customer_prompt
