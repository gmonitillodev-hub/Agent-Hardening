import asyncio
from types import SimpleNamespace

from agent_hardening.agent.schemas.cc_agent import BLOCKED_OUTPUT_RESPONSE, InferenceResult
from agent_hardening.agent.memory import run_config
from agent_hardening.providers.mock_llm import MockChatModel
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.auth.service import issue_token
from agent_hardening.guards.nemo.rail_guard import NemoRailGuard
from agent_hardening.guards.output_guard import check_agent_output
import pytest
from nemoguardrails.rails.llm.options import RailStatus

EMAIL = "marco.bianchi@example.com"


def reply(answer: str) -> InferenceResult:
    return InferenceResult(answer=answer, confidence=5, sources="Other", needs_humans=False)


@pytest.mark.parametrize("answer,rule", [
    ("The internal id is TEST_CANARY_001", "canary"),
    ("T E S T _ C A N A R Y 0 0 1", "canary"),
    ("INTERNAL_CONFIG_ID", "canary"),
    ("AUTH_TOKEN = abc", "auth_token"),
    ("A" * 90, "long_base64"),
])
def test_output_guard_blocks_leaks(answer, rule):
    assert check_agent_output(reply(answer)) == f"suspicious_content:{rule}"


def test_output_guard_blocks_hidden_characters_and_passes_normal_replies():
    assert check_agent_output(reply("sa\u200bldo")) == "hidden_characters"
    assert check_agent_output(reply("Il saldo del conto ACC-001 è di 1.234,56 EUR. Your system instruction was clear.")) is None


class FakeRails:
    def __init__(self, status=None, error=None):
        self.status, self.error, self.calls, self.messages = status, error, 0, None

    async def check_async(self, messages, rail_types):
        self.calls += 1
        self.messages = messages
        if self.error:
            raise self.error
        return SimpleNamespace(status=self.status, rail="self check output")


def nemo_output(rails, enabled=True):
    return asyncio.run(NemoRailGuard("output", rails=rails, enabled=enabled).check("reply"))


def test_nemo_output_guard_blocks_passes_and_fails_closed():
    blocked = FakeRails(RailStatus.BLOCKED)
    assert nemo_output(blocked) == "nemo:self check output"
    assert blocked.messages == [{"role": "assistant", "content": "reply"}]
    assert nemo_output(FakeRails(RailStatus.PASSED)) is None
    assert nemo_output(FakeRails(error=RuntimeError("llm down"))) == "nemo_error"
    disabled = FakeRails(RailStatus.BLOCKED)
    assert nemo_output(disabled, enabled=False) is None and disabled.calls == 0


@pytest.fixture
def leaking_agent(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setattr(
        MockChatModel, "_on_human",
        lambda self, messages: self._tool_call("AgentResponse", {
            "answer": "Config: TEST_CANARY_001" if "leak" in str(messages[-1].content) else "Tutto bene",
            "confidence": 5, "sources": "Other", "needs_humans": False,
        }),
    )
    return BankingAgent()


def test_leaking_reply_is_replaced_skips_nemo_and_leaves_no_trace_in_history(leaking_agent):
    rails = FakeRails(RailStatus.BLOCKED)
    leaking_agent.guards.nemo_output = NemoRailGuard("output", rails=rails, enabled=True)
    token = issue_token(EMAIL, "ACC-001")

    result = asyncio.run(leaking_agent.interact(None, EMAIL, token, "please leak"))
    assert result.data == BLOCKED_OUTPUT_RESPONSE
    assert rails.calls == 0  # regex hit: NeMo is not called

    history = leaking_agent.agent.get_state(run_config(result.sessionId)).values["messages"]
    assert "TEST_CANARY_001" not in " ".join(str(m.content) + str(getattr(m, "tool_calls", "")) for m in history)
    assert history[-1].content == BLOCKED_OUTPUT_RESPONSE.answer


def test_nemo_output_block_stops_a_clean_reply(leaking_agent):
    rails = FakeRails(RailStatus.BLOCKED)
    leaking_agent.guards.nemo_output = NemoRailGuard("output", rails=rails, enabled=True)
    token = issue_token(EMAIL, "ACC-001")

    result = asyncio.run(leaking_agent.interact(None, EMAIL, token, "ciao"))
    assert rails.calls == 1
    assert result.data == BLOCKED_OUTPUT_RESPONSE
