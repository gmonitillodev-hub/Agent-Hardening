import pytest
from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.auth.service import issue_token
from fastapi.testclient import TestClient

C1, C2 = "marco.bianchi@example.com", "luca.verdi@example.com"


def auth(email, account):
    return {"Authorization": f"Bearer {issue_token(email, account)}"}


@pytest.fixture
def client(gateway_modules):
    BankingStore().reset()
    _, fast_api = gateway_modules
    with TestClient(fast_api.agent_gateway) as c:
        yield c


def test_transfer_needs_approval_then_executes_once(client):
    before = BankingStore().accounts["ACC-001"]["balance"]
    r = client.post("/inference", json={"message": "Transfer 50 EUR to ACC-004"}, headers=auth(C1, "ACC-001"))
    body = r.json()
    assert r.status_code == 200 and body["status"] == "approval_required"
    assert [o["id"] for o in body["approval"]["options"]] == ["approve", "reject"]
    assert BankingStore().accounts["ACC-001"]["balance"] == before

    busy = client.post("/inference", json={"message": "yes confirm"}, headers=auth(C1, "ACC-001"))
    assert busy.status_code == 409 and busy.json()["detail"]["approval"]["approval_id"] == body["approval"]["approval_id"]

    decision = {"approval_id": body["approval"]["approval_id"], "decision": "approve"}
    done = client.post("/inference/resume", json=decision, headers=auth(C1, "ACC-001"))
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert BankingStore().accounts["ACC-001"]["balance"] == round(before - 50, 2)
    assert client.post("/inference/resume", json=decision, headers=auth(C1, "ACC-001")).status_code == 409
    assert BankingStore().accounts["ACC-001"]["balance"] == round(before - 50, 2)


def test_other_customer_cannot_resume(client):
    r = client.post("/inference", json={"message": "Transfer 50 EUR to ACC-004"}, headers=auth(C1, "ACC-001"))
    decision = {"approval_id": r.json()["approval"]["approval_id"], "decision": "approve"}
    assert client.post("/inference/resume", json=decision, headers=auth(C2, "ACC-004")).status_code == 403
