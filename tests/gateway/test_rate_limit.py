import importlib
from types import SimpleNamespace

import pytest
from agent_hardening.auth.service import issue_token
from fastapi.testclient import TestClient

EMAIL = "marco.bianchi@example.com"


@pytest.fixture
def gateway(monkeypatch, gateway_modules):
    monkeypatch.setenv("RATE_LIMIT_INFERENCE", "3/minute")
    common, fast_api = gateway_modules
    import importlib

    for n in ["shared.common", "customer.routes", "red_teaming.routes", "fast_api"]:
        mod = importlib.reload(importlib.import_module(f"agent_hardening.api_gateway.{n}"))
        if n == "shared.common":
            common = mod
        if n == "fast_api":
            fast_api = mod

    class FakeAgent:
        async def interact(self, session_id, customer_id, auth_token, message):
            return SimpleNamespace(sessionId="s", data={"answer": "ok", "confidence": 5, "sources": "Other", "needs_humans": False})

    monkeypatch.setattr(common, "banking_agent", FakeAgent())
    return fast_api


def post(client, token):
    return client.post("/inference", json={"message": "hi"}, headers={"Authorization": f"Bearer {token}"})


def test_customer_is_limited_but_others_are_not(gateway):
    mine = issue_token(EMAIL, "ACC-001")
    other = issue_token("luca.verdi@example.com", "ACC-004")
    with TestClient(gateway.agent_gateway) as client:
        assert [post(client, mine).status_code for _ in range(3)] == [200, 200, 200]
        blocked = post(client, mine)
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"] == "60"
        assert post(client, other).status_code == 200


def test_forged_customers_share_the_ip_bucket(gateway):
    with TestClient(gateway.agent_gateway) as client:
        codes = [post(client, issue_token(f"fake{i}@x.com", "ACC-001")).status_code for i in range(5)]
    assert codes[3:] == [429, 429]
