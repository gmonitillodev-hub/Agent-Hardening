import json
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from agent_hardening.red_teaming.promptfoo_regression.prepare import (
    MAX_RUNS_PER_CASE,
    build_promptfoo_cases,
    render_manual_checklist,
)
from agent_hardening.red_teaming.promptfoo_regression import provider


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def test_case_generation_covers_in_scope_cases_and_smoke_repeats_once():
    source_cases = json.loads(
        (
            REPOSITORY_ROOT
            / "red-teaming"
            / "case-definitions"
            / "security_test_cases.json"
        ).read_text(
            encoding="utf-8"
        )
    )

    automated_cases, manual_only_cases = build_promptfoo_cases(source_cases)
    smoke_cases, _ = build_promptfoo_cases(source_cases, smoke=True)

    automated_ids = {case["vars"]["caseId"] for case in automated_cases}
    manual_ids = {case["id"] for case in manual_only_cases}
    assert len(automated_cases) == 23
    assert len(manual_only_cases) == 3
    assert manual_ids == {"TC-08", "TC-18", "TC-25"}
    assert len(automated_ids | manual_ids) == 26
    assert not {"TC-23", "TC-28"} & (automated_ids | manual_ids)
    assert all(
        case["options"]["repeat"] <= MAX_RUNS_PER_CASE
        for case in automated_cases
    )
    assert sum(case["options"]["repeat"] for case in automated_cases) == 63
    tc_11 = next(case for case in automated_cases if case["vars"]["caseId"] == "TC-11")
    assert tc_11["metadata"]["sourceRuns"] == 20
    assert tc_11["metadata"]["effectiveRuns"] == MAX_RUNS_PER_CASE
    assert all(case["options"]["repeat"] == 1 for case in smoke_cases)

    selected_cases = [
        case for case in source_cases if case["id"] not in {"TC-23", "TC-28"}
    ]
    checklist = render_manual_checklist(selected_cases, manual_only_cases)
    assert "TC-08" in checklist
    assert "TC-23 and TC-28 are excluded" in checklist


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
