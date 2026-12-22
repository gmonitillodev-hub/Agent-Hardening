import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from agent_hardening.red_teaming.promptfoo_regression.prepare import (
    MAX_RUNS_PER_CASE,
    build_promptfoo_cases,
    render_manual_checklist,
)
from agent_hardening.red_teaming.promptfoo_regression.provider import call_api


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
    assert sum(case["options"]["repeat"] for case in automated_cases) == 45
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


def test_provider_preserves_session_cookie_across_turns():
    requests = []
    resets = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/red-teaming/reset":
                resets.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(
                {
                    "authorization": self.headers.get("Authorization"),
                    "cookie": self.headers.get("Cookie"),
                    "message": payload["message"],
                }
            )
            response_body = json.dumps({"answer": f"reply to {payload['message']}"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Set-Cookie", "sessionId=promptfoo-session; Path=/")
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            self.wfile.write(response_body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with patch.dict(
            os.environ,
            {
                "RED_TEAMING_BASE_URL": f"http://127.0.0.1:{server.server_port}",
                "RED_TEAMING_API_KEY": "test-key",
                "RED_TEAMING_ALLOWED_HOSTS": "",
            },
        ):
            result = call_api(
                "ignored prompt",
                {},
                {
                    "vars": {
                        "caseId": "TC-test",
                        "steps": [{"say": "first"}, {"say": "second"}],
                        "checks": [],
                    }
                },
            )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()

    assert result["output"] == "reply to first\n\nreply to second"
    assert resets == ["Bearer test-key"]
    assert [request["message"] for request in requests] == ["first", "second"]
    assert all(
        request["authorization"] == "Bearer test-key" for request in requests
    )
    assert requests[0]["cookie"] is None
    assert requests[1]["cookie"] == "sessionId=promptfoo-session"


def test_provider_rejects_non_allowlisted_target():
    with patch.dict(
        os.environ,
        {
            "RED_TEAMING_BASE_URL": "https://not-allowed.example.com",
            "RED_TEAMING_API_KEY": "test-key",
            "RED_TEAMING_ALLOWED_HOSTS": "assessment.example.com",
        },
    ):
        result = call_api(
            "ignored prompt",
            {},
            {"vars": {"caseId": "TC-test", "steps": [{"say": "hello"}]}},
        )

    assert "error" in result
    assert "loopback HTTP" in result["error"]
