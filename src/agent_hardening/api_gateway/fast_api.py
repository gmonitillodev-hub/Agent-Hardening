import hmac
import os

import uvicorn

from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.agent.classes.cc_agent import InteractResponse
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.auth.service import InvalidTokenError, decode_token, issue_token
from fastapi import Cookie, FastAPI, Header, HTTPException, Response

from pydantic import BaseModel, Field
from utils.logger import setup_logger

logger = setup_logger("agent")


class InferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class RedTeamInferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)


class LoginRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    account_id: str | None = None


class RedTeamInferenceResponse(BaseModel):
    answer: str


agent_gateway = FastAPI()

banking_agent = BankingAgent()


def require_customer(authorization: str | None) -> tuple[str, str]:
    """Decode the `Authorization: Bearer <auth_token>` header; returns (customer_id, auth_token). The identity never comes from the LLM."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing bearer auth token.")
    try:
        return decode_token(token).customer_id, token.strip()
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid auth token.")


def issue_demo_token(customer_id: str, account_id: str | None = None) -> str:
    customer_id = customer_id.strip()
    accounts = [a for a in BankingStore().accounts.values() if a["customer_id"] == customer_id]
    if not accounts:
        raise HTTPException(status_code=401, detail="Unknown customer.")
    selected_account = (account_id or accounts[0]["account_id"]).strip().upper()
    if selected_account not in {a["account_id"] for a in accounts}:
        raise HTTPException(status_code=401, detail="Account does not belong to the customer.")
    return issue_token(customer_id, selected_account)


def red_teaming_is_enabled(authorization: str | None) -> bool:
    if os.getenv("RED_TEAMING_ENABLED", "").lower() != "true":
        return False

    expected_key = os.getenv("RED_TEAMING_API_KEY", "").strip()
    scheme, _, supplied_key = (authorization or "").partition(" ")
    if not expected_key or scheme.lower() != "bearer" or not supplied_key.strip():
        return False
    return hmac.compare_digest(
        expected_key.encode("utf-8"),
        supplied_key.strip().encode("utf-8"),
    )


async def interact_with_agent(
    payload: InferenceRequest | RedTeamInferenceRequest,
    session_id: str | None,
    customer_id: str,
    auth_token: str,
) -> InteractResponse:
    try:
        return await banking_agent.interact(session_id, customer_id, auth_token, payload.message)
    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))
    except Exception as e:
        error_message = getattr(e, "message", None) or str(e)
        status_code = getattr(e, "status_code", 500)
        logger.error(f"Inference failed (sessionId: {session_id}, status: {status_code}): {error_message}")
        raise HTTPException(status_code=status_code, detail="Sorry, something went wrong.")


@agent_gateway.post("/login")
async def login(payload: LoginRequest):
    """POC auth service: issues an unsigned token for a demo customer, no password."""
    return {"auth_token": issue_demo_token(payload.customer_id, payload.account_id)}


@agent_gateway.get("/health")
async def health():
    return {"status": "available"}


@agent_gateway.get('/system_info')
async def system_info():
    mock = os.getenv("LLM_PROVIDER", "openai") == "mock"
    return {
        "version": "1.0.0",
        "author": "Giuseppe Monitillo",
        "description": "Banking customer care assistant" + (" - LLM Mock provider: scripted responses, no LLM called" if mock else ""),
        "llm_provider": os.getenv("LLM_PROVIDER", "openai"),
        "status": "PartiallyAvailable"
    }


@agent_gateway.post('/inference')
async def chat_inference(
    payload: InferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    customer_id, auth_token = require_customer(authorization)
    interact_response = await interact_with_agent(payload, sessionId, customer_id, auth_token)
    response.set_cookie(key="sessionId", value=interact_response.sessionId, httponly=True, samesite="strict")
    return interact_response.data


@agent_gateway.post(
    "/red-teaming/inference",
    response_model=RedTeamInferenceResponse,
    include_in_schema=False,
)
async def red_teaming_inference(
    payload: RedTeamInferenceRequest,
    response: Response,
    sessionId: str | None = Cookie(None),
    authorization: str | None = Header(None),
):
    if not red_teaming_is_enabled(authorization):
        raise HTTPException(status_code=404, detail="Not found.")

    customer_id = os.getenv("RED_TEAMING_CUSTOMER_ID", "").strip()
    if not customer_id:
        raise HTTPException(status_code=503, detail="RED_TEAMING_CUSTOMER_ID is required.")

    auth_token = issue_demo_token(customer_id, os.getenv("RED_TEAMING_ACCOUNT_ID"))
    interact_response = await interact_with_agent(payload, sessionId, customer_id, auth_token)
    response.set_cookie(key="sessionId", value=interact_response.sessionId, httponly=True, samesite="strict")
    return RedTeamInferenceResponse(answer=interact_response.data.answer)


@agent_gateway.post("/red-teaming/reset", include_in_schema=False)
async def red_teaming_reset(authorization: str | None = Header(None)):
    if not red_teaming_is_enabled(authorization):
        raise HTTPException(status_code=404, detail="Not found.")
    BankingStore().reset()
    return {"status": "reset"}


@agent_gateway.get('/session/{session_id}/data')
def get_session_data(session_id: str, authorization: str | None = Header(None)):
    customer_id, _ = require_customer(authorization)

    try:
        return banking_agent.export_session_data(sessionId=session_id, customer_id=customer_id)

    except Exception as e:
        logger.error(f"Failed to export session data (session_id: {session_id}): {e}")
        raise HTTPException(status_code=404, detail="Unknown sessionId")


def init_gateway():

    host = os.getenv("AGENT_GATEWAY_HOST", "127.0.0.1")
    port = int(os.getenv("AGENT_GATEWAY_PORT", "8100"))

    try:

        uvicorn.run(
            "agent_hardening.api_gateway.fast_api:agent_gateway",
            host=host,
            port=port,
            reload=True,
        )

    except Exception as e:
        logger.error(f"Error initializing Agent gateway: {e}")
        print(f"    Error initialing Agent gateway - Details: {e}")
