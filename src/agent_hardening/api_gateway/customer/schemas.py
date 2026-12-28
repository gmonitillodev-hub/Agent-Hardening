from agent_hardening.agent.approval import Decision
from pydantic import BaseModel, Field


class InferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class LoginRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    account_id: str | None = None


class ResumeRequest(BaseModel):
    approval_id: str = Field(min_length=1)
    decision: Decision
