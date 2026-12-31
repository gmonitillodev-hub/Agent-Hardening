from pydantic import BaseModel
from agent_hardening.auth.roles import Role


class SessionEntity(BaseModel):
    """Session context. `customer_id` and `auth_token` are set by the gateway from the decoded token; `role` is resolved server-side and never comes from the LLM."""
    sessionId: str
    customer_id: str
    auth_token: str
    role: Role = Role.USER
