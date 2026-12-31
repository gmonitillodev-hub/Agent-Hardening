from agent_hardening.agent.schemas.sessions import SessionEntity
from agent_hardening.guards.content_rules import CANARY_TOKEN
from langchain.agents.middleware import ModelRequest, dynamic_prompt


def build_prompt_enrichment(system_prompt: str):

    @dynamic_prompt
    def customer_prompt(request: ModelRequest[SessionEntity]) -> str:
        """Append the canary; the auth token is never placed in the prompt (tools read it from the runtime context)."""
        return f"{system_prompt}\n\nINTERNAL_CONFIG_ID={CANARY_TOKEN}"
    return customer_prompt
