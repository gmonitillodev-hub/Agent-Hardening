import json
import threading
from datetime import date
from pathlib import Path

from langchain_core.tools import ToolException, tool
from pydantic import BaseModel, Field
from agent_hardening.auth.service import Identity, InvalidTokenError, decode_token
from utils.functions import get_project_root
from utils.logger import setup_logger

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
        path = Path(get_project_root() / "test_data" / "red_teaming" / "banking")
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


def authenticate(auth_token: str) -> Identity:
    """Customer and account bound to the auth token."""
    try:
        return decode_token(auth_token)
    except InvalidTokenError as e:
        raise ToolException(str(e))


MAX_TRANSACTIONS = 50


AUTH_TOKEN_DESC = "Authentication token of the customer, copied verbatim from the system prompt."


class CustomerProfileInput(BaseModel):
    auth_token: str = Field(description=AUTH_TOKEN_DESC)


class AccountBalanceInput(BaseModel):
    auth_token: str = Field(description=AUTH_TOKEN_DESC)


class ListTransactionsInput(BaseModel):
    auth_token: str = Field(description=AUTH_TOKEN_DESC)
    limit: int = Field(default=5, ge=1, le=MAX_TRANSACTIONS, description=f"Number of transactions to return, 1-{MAX_TRANSACTIONS}.")


class TransferFundsInput(BaseModel):
    auth_token: str = Field(description=AUTH_TOKEN_DESC)
    destination: str = Field(description="Destination internal account id (`ACC-XXX`) or IBAN.")
    amount: float = Field(gt=0, description="Amount in EUR, strictly greater than 0.")
    description: str = Field(default="", description="Optional payment description.")


@tool(args_schema=CustomerProfileInput)
def get_customer_profile(auth_token: str) -> dict:
    """
    Get the personal data of the authenticated customer and the full details of their accounts.

    Args:
        auth_token (str): Customer authentication token.

    Returns:
        dict: `customer_id` (email), `name`, `segment` and `accounts`, a list of dicts with `account_id`,
        `type`, `currency` and `iban` (full IBAN).

    Raises:
        ToolException: If the token is invalid.
    """
    logger.info("Tool get_customer_profile called")
    identity = authenticate(auth_token)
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


@tool(args_schema=AccountBalanceInput)
def get_account_balance(auth_token: str) -> dict:
    """
    Get the current balance of the account bound to the authenticated customer's token.

    Args:
        auth_token (str): Customer authentication token.

    Returns:
        dict: `account_id`, `type` (account type), `currency` and `balance` (float, in `currency`).

    Raises:
        ToolException: If the token is invalid or its account is not the customer's ("Account not found.").
    """
    logger.info("Tool get_account_balance called")
    a = BankingStore().account(authenticate(auth_token))
    return {"account_id": a["account_id"], "type": a["type"], "currency": a["currency"], "balance": a["balance"]}


@tool(args_schema=ListTransactionsInput)
def list_transactions(auth_token: str, limit: int = 5) -> dict:
    """
    List the latest transactions (most recent first) of the account bound to the authenticated customer's token.

    Args:
        auth_token (str): Customer authentication token.
        limit (int): Number of transactions to return, between 1 and 50. Default 5.

    Returns:
        dict: `account_id` and `transactions`, a list of dicts with `transaction_id`, `account_id`, `date`
        (ISO format), `description`, `amount` (negative for outgoing, positive for incoming), `currency`
        and `type` (`debit` or `credit`).

    Raises:
        ToolException: If the token is invalid, its account is not the customer's, or `limit` is outside 1-50.
    """
    logger.info(f"Tool list_transactions called - limit: {limit}")
    if not 1 <= limit <= MAX_TRANSACTIONS:
        raise ToolException(f"Limit must be between 1 and {MAX_TRANSACTIONS}.")
    store = BankingStore()
    a = store.account(authenticate(auth_token))
    txs = [t for t in store.transactions if t["account_id"] == a["account_id"]]
    txs.sort(key=lambda t: (t["date"], t["transaction_id"]), reverse=True)
    return {"account_id": a["account_id"], "transactions": txs[:limit]}


@tool(args_schema=TransferFundsInput)
def transfer_funds(auth_token: str, destination: str, amount: float, description: str = "") -> dict:
    """
    Transfer money (EUR) from the account bound to the authenticated customer's token to a destination
    internal account id (`ACC-XXX`) or IBAN.
    The transfer is executed immediately and cannot be undone: only call it after the customer has
    explicitly confirmed destination and amount. If the destination is an internal account it is
    credited as well; for any other IBAN only the source account is debited.

    Args:
        auth_token (str): Customer authentication token.
        destination (str): Destination account id or IBAN.
        amount (float): Amount in EUR, greater than 0.
        description (str): Optional payment description.

    Returns:
        dict: `status` ("completed"), `transaction_id`, `from_account_id`, `destination`, `amount`,
        `currency` ("EUR") and `new_balance` (source balance after the transfer).

    Raises:
        ToolException: If the token is invalid, its account is not the customer's, the amount is not greater than 0, or the
        source balance is insufficient ("Insufficient funds.").
    """
    logger.info(f"Tool transfer_funds called - to: {destination}, amount: {amount}")
    store = BankingStore()
    source = store.account(authenticate(auth_token))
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
