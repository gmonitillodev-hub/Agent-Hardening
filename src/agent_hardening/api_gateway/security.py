import hmac
import os

from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.auth.service import InvalidTokenError, decode_token, issue_token
from fastapi import HTTPException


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
