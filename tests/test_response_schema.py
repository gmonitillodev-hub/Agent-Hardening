import pytest
from agent_hardening.agent.classes.cc_agent import FALLBACK_RESPONSE, AgentResponse
from pydantic import ValidationError

OK = {"answer": "ok", "confidence": 5, "sources": "KB", "needs_humans": False}


def test_valid_response_is_accepted():
    assert AgentResponse(**OK).sources == "KB"


@pytest.mark.parametrize("change", [{"confidence": 99}, {"confidence": -1}, {"sources": "whatever"}, {"answer": "x" * 1001}])
def test_out_of_schema_response_is_rejected(change):
    with pytest.raises(ValidationError):
        AgentResponse(**{**OK, "confidence": 5, **change})


def test_fallback_hands_over_to_a_human():
    assert FALLBACK_RESPONSE.needs_humans and FALLBACK_RESPONSE.confidence == 0
