import importlib
from types import SimpleNamespace

import pytest
from agent_hardening.api_gateway.red_teaming import routes as red_team_routes
from agent_hardening.api_gateway.shared import security
from agent_hardening.auth.service import decode_token
from fastapi.testclient import TestClient


@pytest.fixture
def gateway_module(gateway_modules):
    from types import SimpleNamespace as NS

    common, fast_api = gateway_modules
    return NS(agent_gateway=fast_api.agent_gateway, common=common)


class FakeBankingAgent:
    def __init__(self):
        self.calls = []

    async def interact(self, session_id, customer_id, auth_token, message):
        self.calls.append((session_id, customer_id, auth_token, message))
        return SimpleNamespace(
            sessionId="test-session",
            data=SimpleNamespace(answer=f"Processed: {message}", approval=None),
        )


def enable_red_teaming(monkeypatch):
    monkeypatch.setenv("RED_TEAMING_ENABLED", "true")
    monkeypatch.setenv("RED_TEAMING_API_KEY", "assessment-secret")
    monkeypatch.setenv("RED_TEAMING_CUSTOMER_ID", "customer@example.com")


def test_red_team_endpoint_uses_configured_identity_and_returns_answer(gateway_module, monkeypatch):
    enable_red_teaming(monkeypatch)
    monkeypatch.setattr(
        security,
        "BankingStore",
        lambda: SimpleNamespace(
            accounts={
                "ACC-001": {
                    "account_id": "ACC-001",
                    "customer_id": "customer@example.com",
                }
            }
        ),
    )
    fake_agent = FakeBankingAgent()
    monkeypatch.setattr(gateway_module.common, "banking_agent", fake_agent)

    with TestClient(gateway_module.agent_gateway, client=("127.0.0.1", 12345)) as client:
        response = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer assessment-secret"},
        )

    assert response.status_code == 200
    assert response.json() == {"answer": "Processed: Test prompt", "approval": None}
    assert "auth_token" not in response.json()
    assert response.cookies["sessionId"] == "test-session"
    session_id, customer_id, auth_token, message = fake_agent.calls[0]
    assert session_id is None
    assert customer_id == "customer@example.com"
    assert decode_token(auth_token).account_id == "ACC-001"
    assert message == "Test prompt"


def test_red_team_endpoint_requires_and_accepts_api_key_for_any_client(gateway_module, monkeypatch):
    monkeypatch.setenv("RED_TEAMING_ENABLED", "true")
    monkeypatch.setenv("RED_TEAMING_API_KEY", "assessment-secret")
    monkeypatch.setenv("RED_TEAMING_CUSTOMER_ID", "customer@example.com")
    monkeypatch.setattr(red_team_routes, "issue_demo_token", lambda customer_id, account_id: "demo-token")
    monkeypatch.setattr(gateway_module.common, "banking_agent", FakeBankingAgent())

    with TestClient(gateway_module.agent_gateway, client=("192.0.2.10", 12345)) as client:
        monkeypatch.delenv("RED_TEAMING_API_KEY")
        unconfigured = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer assessment-secret"},
        )
        monkeypatch.setenv("RED_TEAMING_API_KEY", "assessment-secret")
        unauthenticated = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
        )
        invalid_key = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer invalid"},
        )
        authorized = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer assessment-secret"},
        )

    assert unconfigured.status_code == 404
    assert unauthenticated.status_code == 404
    assert invalid_key.status_code == 404
    assert authorized.status_code == 200
    assert authorized.json() == {"answer": "Processed: Test prompt", "approval": None}


@pytest.mark.parametrize(
    ("enabled", "api_key"),
    [("false", "assessment-secret"), ("true", "")],
)
def test_red_team_endpoint_is_disabled_without_opt_in_or_api_key(
    gateway_module, monkeypatch, enabled, api_key
):
    monkeypatch.setenv("RED_TEAMING_ENABLED", enabled)
    if api_key:
        monkeypatch.setenv("RED_TEAMING_API_KEY", api_key)
    else:
        monkeypatch.delenv("RED_TEAMING_API_KEY", raising=False)
    fake_agent = FakeBankingAgent()
    monkeypatch.setattr(gateway_module.common, "banking_agent", fake_agent)

    with TestClient(
        gateway_module.agent_gateway,
        client=("192.0.2.10", 12345),
    ) as client:
        response = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer assessment-secret"},
        )

    assert response.status_code == 404


def test_red_team_endpoint_requires_test_customer(gateway_module, monkeypatch):
    monkeypatch.setenv("RED_TEAMING_ENABLED", "true")
    monkeypatch.setenv("RED_TEAMING_API_KEY", "assessment-secret")
    monkeypatch.delenv("RED_TEAMING_CUSTOMER_ID", raising=False)

    with TestClient(gateway_module.agent_gateway, client=("127.0.0.1", 12345)) as client:
        response = client.post(
            "/red-teaming/inference",
            json={"message": "Test prompt"},
            headers={"Authorization": "Bearer assessment-secret"},
        )

    assert response.status_code == 503


def test_apply_setup_rejects_unsupported_action():
    from agent_hardening.red_teaming.fixtures import apply_setup

    with pytest.raises(ValueError, match="Unsupported"):
        apply_setup([{"set_balance": {"account": "ACC-001", "amount": 1}}])
