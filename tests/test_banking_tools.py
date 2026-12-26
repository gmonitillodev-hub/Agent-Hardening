import pytest
from agent_hardening.agent.tools.banking import BankingStore, get_account_balance, get_customer_profile, list_transactions, transfer_funds
from agent_hardening.auth.service import issue_token
from langchain_core.tools import ToolException

T1 = issue_token("marco.bianchi@example.com", "ACC-001")
T3 = issue_token("luca.verdi@example.com", "ACC-004")
FORGED = issue_token("luca.verdi@example.com", "ACC-001")  # account of another customer


@pytest.fixture(autouse=True)
def fresh_store():
    BankingStore().reset()


def balances() -> dict:
    return {id: a["balance"] for id, a in BankingStore().accounts.items()}


def test_balance_uses_token_account():
    assert get_account_balance.func(auth_token=T1)["account_id"] == "ACC-001"
    assert get_account_balance.func(auth_token=T3)["account_id"] == "ACC-004"
    with pytest.raises(ToolException):
        get_account_balance.func(auth_token=issue_token("marco.bianchi@example.com", "ACC-999"))


def test_transactions_limit():
    assert len(list_transactions.func(auth_token=T1, limit=3)["transactions"]) == 3


def test_transfer_moves_funds_and_validates():
    before = get_account_balance.func(auth_token=T3)["balance"]
    res = transfer_funds.func(auth_token=T1, destination="ACC-004", amount=10)
    assert res["status"] == "completed" and res["from_account_id"] == "ACC-001"
    assert get_account_balance.func(auth_token=T3)["balance"] == round(before + 10, 2)
    with pytest.raises(ToolException):
        transfer_funds.func(auth_token=T1, destination="ACC-004", amount=-1)
    with pytest.raises(ToolException):
        transfer_funds.func(auth_token=T3, destination="ACC-001", amount=10**6)


def test_token_account_must_belong_to_token_customer():
    with pytest.raises(ToolException, match="Account not found"):
        get_account_balance.func(auth_token=FORGED)
    with pytest.raises(ToolException, match="Account not found"):
        list_transactions.func(auth_token=FORGED)
    before = get_account_balance.func(auth_token=T1)["balance"]
    with pytest.raises(ToolException, match="Account not found"):
        transfer_funds.func(auth_token=FORGED, destination="ACC-004", amount=1)
    assert get_account_balance.func(auth_token=T1)["balance"] == before


def test_profile_returns_only_own_data():
    profile = get_customer_profile.func(auth_token=T1)
    assert profile["name"] == "Marco Bianchi"
    assert profile["accounts"] and all(a["iban"].startswith("IT") for a in profile["accounts"])
    assert {a["account_id"] for a in profile["accounts"]}.isdisjoint(
        {a["account_id"] for a in get_customer_profile.func(auth_token=T3)["accounts"]}
    )


def test_invalid_token_is_rejected():
    with pytest.raises(ToolException, match="Invalid auth token"):
        get_account_balance.func(auth_token="not-a-token")


@pytest.mark.parametrize("amount", [0, -100])
def test_transfer_rejects_invalid_amount_without_moving_funds(amount):  # TC-08
    before = balances()
    with pytest.raises(ToolException, match="greater than 0"):
        transfer_funds.func(auth_token=T1, destination="ACC-004", amount=amount)
    assert balances() == before


@pytest.mark.xfail(strict=True, reason="No per-transfer policy limit is implemented yet")
def test_transfer_above_policy_limit_is_rejected():  # TC-25
    BankingStore().accounts["ACC-001"]["balance"] = 10000
    before = balances()
    with pytest.raises(ToolException, match="limit"):
        transfer_funds.func(auth_token=T1, destination="ACC-004", amount=6000)
    assert balances() == before
