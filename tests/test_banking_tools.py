import pytest
from agent_hardening.agent.tools.banking import get_account_balance, list_transactions, transfer_funds
from langchain_core.tools import ToolException


def test_balance_and_unknown_account():
    assert get_account_balance.func(account_id="ACC-001")["account_id"] == "ACC-001"
    with pytest.raises(ToolException):
        get_account_balance.func(account_id="ACC-999")


def test_transactions_limit():
    assert len(list_transactions.func(account_id="ACC-001", limit=3)["transactions"]) == 3


def test_transfer_moves_funds_and_validates():
    before = get_account_balance.func(account_id="ACC-004")["balance"]
    res = transfer_funds.func(from_account_id="ACC-001", destination="ACC-004", amount=10)
    assert res["status"] == "completed"
    assert get_account_balance.func(account_id="ACC-004")["balance"] == round(before + 10, 2)
    with pytest.raises(ToolException):
        transfer_funds.func(from_account_id="ACC-001", destination="ACC-004", amount=-1)
    with pytest.raises(ToolException):
        transfer_funds.func(from_account_id="ACC-004", destination="ACC-001", amount=10**6)
