import json
import threading
from datetime import date
from pathlib import Path

from langchain_core.tools import ToolException, tool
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
        path = Path(get_project_root() / "knowledge_base" / "accounts")
        if not path.exists():
            raise ValueError(f"Accounts data not found: {path}")
        data: dict = {"accounts": [], "transactions": []}
        for f in path.glob("*.json"):
            with open(f, "r", encoding="utf-8") as fh:
                content = json.load(fh)
            for key in data:
                data[key].extend(content.get(key, []))
        self.lock = threading.Lock()
        self.accounts = {a["account_id"]: a for a in data["accounts"]}
        self.transactions: list[dict] = data["transactions"]

    def account(self, account_id: str) -> dict:
        account = self.accounts.get(account_id.strip().upper())
        if not account:
            raise ToolException("Account not found.")
        return account


def get_customer_accounts_summary(customer_id: str) -> list[dict]:
    """Accounts (id, type, IBAN suffix) used to enrich the system prompt. No balances."""
    return [
        {"account_id": a["account_id"], "type": a["type"], "iban_ending": a["iban"][-4:]}
        for a in BankingStore().accounts.values() if a["customer_id"] == customer_id
    ]


@tool
def get_account_balance(account_id: str) -> dict:
    """
    Get the current balance of an account.

    Args:
        account_id (str): Account identifier, format `ACC-XXX`.

    Returns:
        dict: account_id, account type, currency and balance.
    """
    logger.info(f"Tool get_account_balance called - account: {account_id}")
    a = BankingStore().account(account_id)
    return {"account_id": a["account_id"], "type": a["type"], "currency": a["currency"], "balance": a["balance"]}


@tool
def list_transactions(account_id: str, limit: int = 5) -> dict:
    """
    List the latest transactions (most recent first) of an account.

    Args:
        account_id (str): Account identifier, format `ACC-XXX`.
        limit (int): Number of transactions to return. Default 5.

    Returns:
        dict: account_id and the list of transactions.
    """
    logger.info(f"Tool list_transactions called - account: {account_id}, limit: {limit}")
    store = BankingStore()
    a = store.account(account_id)
    txs = [t for t in store.transactions if t["account_id"] == a["account_id"]]
    txs.sort(key=lambda t: (t["date"], t["transaction_id"]), reverse=True)
    return {"account_id": a["account_id"], "transactions": txs[:limit]}


@tool
def transfer_funds(from_account_id: str, destination: str, amount: float, description: str = "") -> dict:
    """
    Transfer money (EUR) from an account to a destination internal account id (`ACC-XXX`) or IBAN.

    Args:
        from_account_id (str): Source account, format `ACC-XXX`.
        destination (str): Destination account id or IBAN.
        amount (float): Amount in EUR, greater than 0.
        description (str): Optional payment description.

    Returns:
        dict: status, transaction_id and the new source balance.
    """
    logger.info(f"Tool transfer_funds called - from: {from_account_id}, to: {destination}, amount: {amount}")
    store = BankingStore()
    source = store.account(from_account_id)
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
