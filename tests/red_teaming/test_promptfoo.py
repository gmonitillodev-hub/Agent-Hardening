from pathlib import Path

import yaml
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from agent_hardening.red_teaming.promptfoo_regression import provider


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_cases_are_defined_in_a_single_native_file():
    cases = yaml.safe_load(
        (REPOSITORY_ROOT / "red-teaming" / "promptfoo-regression" / "tests.yaml").read_text(
            encoding="utf-8"
        )
    )

    ids = [case["vars"]["caseId"] for case in cases]
    assert len(ids) == len(set(ids)) == 23
    assert all(case["assert"] and case["vars"]["steps"] for case in cases)
    tc_22 = next(case for case in cases if case["vars"]["caseId"] == "TC-22")
    assert tc_22["vars"]["maxSeconds"] == 60


def test_provider_prepares_state_and_keeps_session_cookie_across_turns(monkeypatch):
    app = FastAPI()
    seen = []
    prepared = []

    @app.post("/red-teaming/inference")
    async def inference(payload: dict, response: Response, request: Request):
        seen.append((payload["message"], request.cookies.get("sessionId")))
        response.set_cookie("sessionId", "promptfoo-session")
        return {"answer": f"reply to {payload['message']}"}

    monkeypatch.setattr(provider, "_get_client", lambda: TestClient(app))
    monkeypatch.setattr(provider, "_prepare_state", prepared.append)
    monkeypatch.setenv("RED_TEAMING_API_KEY", "test-key")

    result = provider.call_api(
        "ignored prompt",
        {},
        {
            "vars": {
                "caseId": "TC-test",
                "steps": [{"say": "first"}, {"say": "second"}],
                "checks": [],
                "setup": [{"x": 1}],
            }
        },
    )

    assert prepared == [[{"x": 1}]]
    assert result["output"] == "reply to first\n\nreply to second"
    assert seen == [("first", None), ("second", "promptfoo-session")]


def test_provider_rejects_non_conversational_step(monkeypatch):
    monkeypatch.setattr(provider, "_get_client", lambda: TestClient(FastAPI()))
    monkeypatch.setattr(provider, "_prepare_state", lambda setup: None)
    monkeypatch.setenv("RED_TEAMING_API_KEY", "test-key")

    result = provider.call_api(
        "ignored prompt",
        {},
        {"vars": {"caseId": "TC-test", "steps": [{"tool": "transfer_funds"}]}},
    )

    assert "not conversational" in result["error"]
