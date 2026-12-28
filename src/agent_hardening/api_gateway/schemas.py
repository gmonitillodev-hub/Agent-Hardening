from pydantic import BaseModel, Field


class InferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class RedTeamInferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)


class LoginRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    account_id: str | None = None


class RedTeamInferenceResponse(BaseModel):
    answer: str
