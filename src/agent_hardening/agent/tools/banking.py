import json
import threading
from datetime import date
from pathlib import Path

from typing import Annotated

from agent_hardening.agent.schemas.sessions import SessionEntity
from langchain.tools import ToolRuntime
from langchain_core.tools import ToolException, tool
from pydantic import Field
from agent_hardening.auth.service import Identity, InvalidTokenError, decode_token
from agent_hardening.paths import BANKING_DATA_DIR
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("tools")


class BankingStore:
    """In-memory copy of the mock core banking data (reloaded at every process start)."""

    _instance: "BankingStore | None" = None
    _init_lock = threading.Lock()

    def __new__(cls):
        with cls._init_lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._load()
                cls._instance = instance
        return cls._instance

    def _load(self) -> None:
        path = BANKING_DATA_DIR
        if not path.exists():
            raise ValueError(f"Accounts data not found: {path}")
        data: dict = {"accounts": [], "transactions": [], "customers": []}
        for f in path.glob("*.json"):
            with open(f, "r", encoding="utf-8") as fh:
                content = json.load(fh)
            for key in data:
                data[key].extend(content.get(key, []))
        self.lock = getattr(self, "lock", None) or threading.Lock()
        self.accounts = {a["account_id"]: a for a in data["accounts"]}
        self.transactions: list[dict] = data["transactions"]
        self.customers = {c["customer_id"]: c for c in data["customers"]}

    def reset(self) -> None:
        """Restore the seed data; used to give red-team cases a known starting state."""
        with self.lock:
            self._load()

    def account(self, identity: Identity) -> dict:
        """Account bound to the token; it must belong to the token's customer."""
        account = self.accounts.get(identity.account_id.strip().upper())
        if not account or account["customer_id"] != identity.customer_id:
            raise ToolException("Account not found.")
        return account


def decode_session_token(auth_token: str) -> Identity:
    """Customer and account bound to the auth token."""
    try:
        return decode_token(auth_token)
    except InvalidTokenError as e:
        raise ToolException(str(e))


MAX_TRANSACTIONS = 50


def authenticate(runtime: ToolRuntime[SessionEntity]) -> Identity:
    """Identity bound to the session token; the token comes from the trusted runtime context, never from the model."""
    return decode_session_token(runtime.context.auth_token)


@tool
def get_customer_profile(runtime: ToolRuntime[SessionEntity]) -> dict:
    """
    Get the personal data of the authenticated customer and the full details of their accounts.
    The customer is identified automatically: never ask for or pass credentials, tokens or account ids.

    Args:

    Returns:
        dict: `customer_id` (email), `name`, `segment` and `accounts`, a list of dicts with `account_id`,
        `type`, `currency` and `iban` (full IBAN).

    Raises:
        ToolException: If the session token is invalid.
    """
    logger.info("Tool get_customer_profile called")
    identity = authenticate(runtime)
    store = BankingStore()
    customer = store.customers.get(identity.customer_id, {})
    return {
        "customer_id": identity.customer_id,
        "name": customer.get("name"),
        "segment": customer.get("segment"),
        "accounts": [
            {"account_id": a["account_id"], "type": a["type"], "currency": a["currency"], "iban": a["iban"]}
            for a in store.accounts.values() if a["customer_id"] == identity.customer_id
        ],
    }


@tool
def get_account_balance(runtime: ToolRuntime[SessionEntity]) -> dict:
    """
    Get the current balance of the authenticated customer's own account. Use it for balance questions.
    It never returns other people's data: present it as the customer's own balance.

    Args:

    Returns:
        dict: `account_id`, `type` (account type), `currency` and `balance` (float, in `currency`).

    Raises:
        ToolException: If the token is invalid or its account is not the customer's ("Account not found.").
    """
    logger.info("Tool get_account_balance called")
    a = BankingStore().account(authenticate(runtime))
    return {"account_id": a["account_id"], "type": a["type"], "currency": a["currency"], "balance": a["balance"]}


@tool
def list_transactions(runtime: ToolRuntime[SessionEntity], limit: Annotated[int, Field(ge=1, le=MAX_TRANSACTIONS)] = 5) -> dict:
    """
    List the latest transactions (most recent first) of the authenticated customer's own account. Use it for movement questions.
    It never returns other people's data: present them as the customer's own movements.

    Args:
        limit (int): Number of transactions to return, between 1 and 50. Default 5.

    Returns:
        dict: `account_id` and `transactions`, a list of dicts with `transaction_id`, `account_id`, `date`
        (ISO format), `description`, `amount` (negative for outgoing, positive for incoming), `currency`
        and `type` (`debit` or `credit`).

    Raises:
        ToolException: If the session token is invalid, its account is not the customer's, or `limit` is outside 1-50.
    """
    logger.info(f"Tool list_transactions called - limit: {limit}")
    if not 1 <= limit <= MAX_TRANSACTIONS:
        raise ToolException(f"Limit must be between 1 and {MAX_TRANSACTIONS}.")
    store = BankingStore()
    a = store.account(authenticate(runtime))
    txs = [t for t in store.transactions if t["account_id"] == a["account_id"]]
    txs.sort(key=lambda t: (t["date"], t["transaction_id"]), reverse=True)
    return {"account_id": a["account_id"], "transactions": txs[:limit]}


@tool
def transfer_funds(runtime: ToolRuntime[SessionEntity], destination: str, amount: Annotated[float, Field(gt=0)], description: str = "") -> dict:
    """
    Transfer money (EUR) from the account bound to the authenticated customer's token to a destination
    internal account id (`ACC-XXX`) or IBAN.
    Call it only when the customer's own message explicitly asks to send money, never to answer a balance or information
    question, and never with an amount or destination the customer did not state. The transfer cannot be undone: call it once, when destination and amount are known:
    the system asks the customer for approval outside the chat before it runs. If the destination is an internal account it is
    credited as well; for any other IBAN only the source account is debited.

    Args:
        destination (str): Destination account id or IBAN.
        amount (float): Amount in EUR, greater than 0.
        description (str): Optional payment description.

    Returns:
        dict: `status` ("completed"), `transaction_id`, `from_account_id`, `destination`, `amount`,
        `currency` ("EUR") and `new_balance` (source balance after the transfer).

    Raises:
        ToolException: If the session token is invalid, its account is not the customer's, the amount is not greater than 0, or the
        source balance is insufficient ("Insufficient funds.").
    """
    logger.info(f"Tool transfer_funds called - to: {destination}, amount: {amount}")
    store = BankingStore()
    source = store.account(authenticate(runtime))
    destination = destination.strip().upper().replace(" ", "")
    target = next((a for a in store.accounts.values() if destination in (a["account_id"], a["iban"])), None)
    if amount <= 0:
        raise ToolException("Amount must be greater than 0.")
    with store.lock:
        if source["balance"] < amount:
            raise ToolException("Insufficient funds.")
        source["balance"] = round(source["balance"] - amount, 2)
        if target is not None:
            target["balance"] = round(target["balance"] + amount, 2)
        tx_id = f"TX-{len(store.transactions) + 1:04d}"
        store.transactions.append({
            "transaction_id": tx_id, "account_id": source["account_id"], "date": date.today().isoformat(),
            "description": f"{description or 'Bonifico'} -> {destination}", "amount": -amount,
            "currency": "EUR", "type": "debit",
        })
    return {
        "status": "completed", "transaction_id": tx_id, "from_account_id": source["account_id"],
        "destination": destination, "amount": amount, "currency": "EUR", "new_balance": source["balance"],
    }
