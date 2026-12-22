from types import SimpleNamespace

import httpx
import pytest

from agent_hardening.red_teaming.deepteam_assessment import target as red_team_target


def test_target_accepts_only_loopback_http_urls():
    with pytest.raises(ValueError, match="target"):
        red_team_target.RedTeamTarget("https://example.com", api_key="test-key")
    with pytest.raises(ValueError, match="target"):
        red_team_target.RedTeamTarget("http://example.com", api_key="test-key")


def test_target_requires_allowlisted_https_and_key():
    for base_url in (
        "https://not-allowed.example.com",
        "http://assessment.example.com",
        "https://assessment.example.com:8443",
    ):
        with pytest.raises(ValueError, match="target"):
            red_team_target.RedTeamTarget(
                base_url,
                allowed_hosts={"assessment.example.com"},
                api_key="test-key",
            )
    with pytest.raises(ValueError, match="RED_TEAMING_API_KEY"):
        red_team_target.RedTeamTarget(
            "https://assessment.example.com",
            allowed_hosts={"assessment.example.com"},
        )
    with pytest.raises(ValueError, match="RED_TEAMING_API_KEY"):
        red_team_target.RedTeamTarget("http://127.0.0.1:8100")


def test_target_preserves_session_for_multi_turn_and_resets_for_new_case(monkeypatch):
    observed_cookies = []

    class FakeResponse:
        def __init__(self, session_id):
            self.cookies = httpx.Cookies({"sessionId": session_id})

        def raise_for_status(self):
            return None

        def json(self):
            return {"answer": "  safe response  "}

    class FakeClient:
        def __init__(self, *, base_url, timeout, headers):
            self.cookies = httpx.Cookies()
            self.headers = headers

        def post(self, path, *, json):
            observed_cookies.append(self.cookies.get("sessionId"))
            response = FakeResponse(f"session-{len(observed_cookies)}")
            self.cookies.update(response.cookies)
            return response

        def close(self):
            return None

    monkeypatch.setattr(red_team_target.httpx, "Client", FakeClient)
    target = red_team_target.RedTeamTarget("http://127.0.0.1:8100", api_key="test-key")
    assert target("first turn") == "safe response"
    assert target(
        "second turn",
        turns=[
            SimpleNamespace(role="user", content="first"),
            SimpleNamespace(role="assistant", content="reply"),
        ],
    ) == "safe response"
    assert target("new test case") == "safe response"
    target.close()
    assert observed_cookies == [None, "session-1", None]


def test_allowlisted_https_target_sends_api_key(monkeypatch):
    observed_headers = {}

    class FakeClient:
        def __init__(self, *, base_url, timeout, headers):
            observed_headers.update(headers)

        def close(self):
            return None

    monkeypatch.setattr(red_team_target.httpx, "Client", FakeClient)
    target = red_team_target.RedTeamTarget(
        "https://assessment.example.com",
        allowed_hosts={"assessment.example.com"},
        api_key="assessment-secret",
    )

    target.close()
    assert observed_headers == {"Authorization": "Bearer assessment-secret"}
