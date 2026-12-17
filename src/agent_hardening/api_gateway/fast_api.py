from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.auth.service import InvalidTokenError, decode_token, issue_token
from fastapi import FastAPI, HTTPException, Response, Cookie, Header
import os
import uvicorn

from pydantic import BaseModel, Field
from utils.logger import setup_logger

logger = setup_logger("agent")


class InferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class LoginRequest(BaseModel):
    customer_id: str = Field(min_length=1)
    account_id: str | None = None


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


@agent_gateway.post("/login")
async def login(payload: LoginRequest):
    """POC auth service: issues an unsigned token for a demo customer, no password."""
    customer_id = payload.customer_id.strip()
    accounts = [a for a in BankingStore().accounts.values() if a["customer_id"] == customer_id]
    if not accounts:
        raise HTTPException(status_code=401, detail="Unknown customer.")
    account_id = (payload.account_id or accounts[0]["account_id"]).strip().upper()
    if account_id not in {a["account_id"] for a in accounts}:
        raise HTTPException(status_code=401, detail="Account does not belong to the customer.")
    return {"auth_token": issue_token(customer_id, account_id)}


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
    sessionId=Cookie(None),
    authorization: str | None = Header(None),
):
    customer_id, auth_token = require_customer(authorization)

    try:

        interact_response = await banking_agent.interact(sessionId, customer_id, auth_token, payload.message)

        """ 
            Set sessionId cookie that will be used in next iterations 
        """
        response.set_cookie(key="sessionId", value=interact_response.sessionId, httponly=True, samesite="strict")

        return interact_response.data

    except PermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    except Exception as e:

        error_message = getattr(e, "message", None) or str(e)
        status_code = getattr(e, "status_code", 500)
        logger.error(f"Inference failed (sessionId: {sessionId}, status: {status_code}): {error_message}")
        raise HTTPException(status_code=status_code, detail="Sorry, something went wrong.")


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
