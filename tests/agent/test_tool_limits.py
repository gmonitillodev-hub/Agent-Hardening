import asyncio
from types import SimpleNamespace

from agent_hardening.agent.schemas.cc_agent import FALLBACK_RESPONSE
from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.agent.factory import MAX_TOOL_CALLS_PER_RUN
from agent_hardening.agent.workflow import BankingAgent
from agent_hardening.auth.service import issue_token
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

EMAIL = "marco.bianchi@example.com"


class LoopingModel(GenericFakeChatModel):
    """Calls the given tool forever and never produces a final answer."""
    tool_calls: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult
        msg = AIMessage(content="", tool_calls=[
            {**c, "id": f"call-{len(messages)}-{i}"} for i, c in enumerate(self.tool_calls)])
        return ChatResult(generations=[ChatGeneration(message=msg)])


def run_agent(monkeypatch, tool_calls, recursion_limit="100"):
    monkeypatch.setenv("AGENT_RECURSION_LIMIT", recursion_limit)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    agent = BankingAgent()
    model = LoopingModel(messages=iter([]), tool_calls=tool_calls)
    monkeypatch.setattr("agent_hardening.agent.factory.MockChatModel", lambda: model)
    agent.init_agent()
    token = issue_token(EMAIL, "ACC-001")
    return agent, asyncio.run(agent.interact(None, EMAIL, token, "hi"))


def test_looping_agent_is_stopped_by_global_limit(monkeypatch):
    BankingStore().reset()
    calls = []
    original = BankingStore.account

    def counting(self, identity):
        calls.append(1)
        return original(self, identity)

    monkeypatch.setattr(BankingStore, "account", counting)
    _, res = run_agent(monkeypatch, [{"name": "get_account_balance", "args": {}}])
    # the global limit is N+1 because the structured response counts as a call
    assert len(calls) == MAX_TOOL_CALLS_PER_RUN + 1
    assert res.data == FALLBACK_RESPONSE


def test_transfer_is_executed_at_most_once_per_run(monkeypatch):
    BankingStore().reset()
    before = BankingStore().accounts["ACC-001"]["balance"]
    transfer = {"name": "transfer_funds", "args": {"destination": "ACC-004", "amount": 1}}
    agent, res = run_agent(monkeypatch, [transfer])
    assert res.data.status == "approval_required"
    asyncio.run(agent.resume(res.sessionId, EMAIL, issue_token(EMAIL, "ACC-001"), res.data.approval.approval_id, "approve"))
    assert BankingStore().accounts["ACC-001"]["balance"] == round(before - 1, 2)


def test_batch_of_transfers_is_not_executed_at_all(monkeypatch):
    BankingStore().reset()
    before = BankingStore().accounts["ACC-001"]["balance"]
    transfer = {"name": "transfer_funds", "args": {"destination": "ACC-004", "amount": 1}}
    run_agent(monkeypatch, [transfer, transfer, transfer])
    assert BankingStore().accounts["ACC-001"]["balance"] == before
