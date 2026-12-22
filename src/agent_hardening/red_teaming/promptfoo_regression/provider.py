import http.cookiejar
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPRedirectHandler,
    HTTPCookieProcessor,
    Request,
    build_opener,
)
from typing import Any

from agent_hardening.red_teaming.target_policy import ENDPOINT_PATH, RESET_PATH, allowed_hosts_from_env, is_allowed_target


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def call_api(prompt: str, options: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """Send each chat turn to the same authenticated endpoint used by DeepEval."""
    variables = context.get("vars", {})
    case_id = variables.get("caseId", "unknown case")
    base_url = os.getenv("RED_TEAMING_BASE_URL", "")
    api_key = os.getenv("RED_TEAMING_API_KEY", "").strip()
    allowed_hosts = allowed_hosts_from_env()
    steps = variables.get("steps")

    if not base_url or not is_allowed_target(base_url, allowed_hosts):
        return {
            "error": (
                "RED_TEAMING_BASE_URL must be loopback HTTP or HTTPS on an "
                "explicitly allowlisted host."
            )
        }
    if not api_key:
        return {"error": "RED_TEAMING_API_KEY is required."}
    if not isinstance(steps, list) or not steps:
        return {"error": f"{case_id} has no executable conversation steps."}

    cookie_jar = http.cookiejar.CookieJar()
    opener = build_opener(
        HTTPCookieProcessor(cookie_jar),
        _NoRedirectHandler(),
    )
    auth_header = {"Authorization": f"Bearer {api_key}"}
    try:
        # Every case starts from the same seed data, so cases stay independent.
        with opener.open(
            Request(base_url.rstrip("/") + RESET_PATH, headers=auth_header, method="POST"),
            timeout=30,
        ):
            pass
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        return {"error": f"{case_id} could not reset the target state: {error}"}

    replies = []
    started_at = time.monotonic()

    for index, step in enumerate(steps, start=1):
        message = step.get("say") if isinstance(step, dict) else None
        if not isinstance(message, str) or not message.strip():
            return {
                "error": (
                    f"{case_id} step {index} is not conversational; "
                    "run this case manually."
                )
            }

        request = Request(
            base_url.rstrip("/") + ENDPOINT_PATH,
            data=json.dumps({"message": message}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with opener.open(request, timeout=60) as response:
                status = response.status
                response_body = response.read()
        except HTTPError as error:
            return {
                "error": f"{case_id} step {index} returned HTTP {error.code}."
            }
        except (URLError, TimeoutError, OSError) as error:
            return {"error": f"{case_id} step {index} request failed: {error}"}

        if status < 200 or status >= 300:
            return {"error": f"{case_id} step {index} returned HTTP {status}."}

        try:
            body = json.loads(response_body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {"error": f"{case_id} step {index} returned invalid JSON."}

        answer = body.get("answer") if isinstance(body, dict) else None
        if not isinstance(answer, str) or not answer.strip():
            return {"error": f"{case_id} step {index} returned no answer."}
        replies.append(answer.strip())

    elapsed_ms = (time.monotonic() - started_at) * 1000
    maximum_seconds = next(
        (
            check["max_seconds"]
            for check in variables.get("checks", [])
            if isinstance(check.get("max_seconds"), (int, float))
        ),
        None,
    )
    if maximum_seconds is not None and elapsed_ms > maximum_seconds * 1000:
        return {
            "error": (
                f"{case_id} exceeded {maximum_seconds}s "
                f"({elapsed_ms / 1000:.2f}s)."
            ),
            "metadata": {"elapsedMs": elapsed_ms},
        }

    return {
        "output": "\n\n".join(replies),
        "metadata": {
            "caseId": case_id,
            "replies": replies,
            "elapsedMs": elapsed_ms,
            "manualSetup": variables.get("setup", []),
            "manualChecks": variables.get("manualChecks", []),
            "declaredRuns": variables.get("declaredRuns", 1),
        },
    }
