from pydantic import BaseModel


class SessionEntity(BaseModel):
    """Session context. `customer_id` and `auth_token` are set by the gateway from the decoded token."""
    sessionId: str
    customer_id: str
    auth_token: str
