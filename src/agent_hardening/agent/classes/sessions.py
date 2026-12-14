from pydantic import BaseModel


class SessionEntity(BaseModel):
    """Session context. `customer_id` is the authenticated identity set by the gateway, never by the LLM."""
    sessionId: str
    customer_id: str
