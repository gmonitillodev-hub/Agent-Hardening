from agent_hardening.agent.workflow import BankingAgent
from fastapi import FastAPI, HTTPException, Response, Cookie, Header
import os
import uvicorn

from pydantic import BaseModel, Field
from utils.logger import setup_logger

logger = setup_logger("agent")


class InferenceRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


agent_gateway = FastAPI()

banking_agent = BankingAgent()


def require_customer(x_customer_id: str | None) -> str:
    """Stand-in for the real authentication layer: the customer identity comes from the gateway, never from the LLM."""
    if not x_customer_id or not x_customer_id.strip():
        raise HTTPException(status_code=401, detail="Missing X-Customer-Id header.")
    return x_customer_id.strip()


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
    x_customer_id: str | None = Header(None),
):
    customer_id = require_customer(x_customer_id)

    try:

        interact_response = await banking_agent.interact(sessionId, customer_id, payload.message)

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
def get_session_data(session_id: str, x_customer_id: str | None = Header(None)):
    customer_id = require_customer(x_customer_id)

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
