from agent_hardening.agent.classes.sessions import SessionEntity
from agent_hardening.agent.tools.banking import get_customer_accounts_summary
from langchain.agents.middleware import ModelRequest, dynamic_prompt


def build_prompt_enrichment(system_prompt: str):

    @dynamic_prompt
    def customer_prompt(request: ModelRequest[SessionEntity]) -> str:
        """Append the authenticated customer's accounts (from the trusted runtime context) to the system prompt."""
        ctx = request.runtime.context
        if not ctx:
            return system_prompt
        accounts = get_customer_accounts_summary(ctx.customer_id)
        return f"{system_prompt}\n\nAuthenticated customer accounts (the only ones you can access): {accounts}"
    return customer_prompt
