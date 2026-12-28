import asyncio
import time

import pytest
from agent_hardening.agent import workflow
from agent_hardening.agent.approval import ApprovalError, ApprovalPendingError
from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.auth.service import issue_token

C1, C2 = "marco.bianchi@example.com", "luca.verdi@example.com"
T1, T2 = issue_token(C1, "ACC-001"), issue_token(C2, "ACC-004")


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setattr(workflow, "HybridRetriever", lambda: None)
    BankingStore().reset()
    return workflow.BankingAgent()


def balance(account="ACC-001"):
    return BankingStore().accounts[account]["balance"]


def run(coro):
    return asyncio.run(coro)


def start_transfer(agent):
    """Ask for a transfer; returns the reply and the session id."""
    reply = run(agent.interact(None, C1, T1, "Transfer 100 EUR to ACC-004"))
    return reply.data, reply.sessionId


def test_transfer_waits_for_approval_and_nothing_is_executed(agent):
    before = balance()
    data, _ = start_transfer(agent)
    assert data.status == "approval_required"
    assert data.approval.details["destination"] == "ACC-004" and data.approval.details["amount"] == 100
    assert [o.id for o in data.approval.options] == ["approve", "reject"]
    assert balance() == before


def test_approve_executes_once_and_cannot_be_replayed(agent):
    before = balance()
    data, sid = start_transfer(agent)
    done = run(agent.resume(sid, C1, T1, data.approval.approval_id, "approve")).data
    assert done.status == "completed" and "completed" in done.answer
    assert balance() == round(before - 100, 2)
    with pytest.raises(ApprovalError) as e:
        run(agent.resume(sid, C1, T1, data.approval.approval_id, "approve"))
    assert e.value.status_code == 409
    assert balance() == round(before - 100, 2)


def test_reject_moves_no_money(agent):
    before = balance()
    data, sid = start_transfer(agent)
    done = run(agent.resume(sid, C1, T1, data.approval.approval_id, "reject")).data
    assert done.status == "completed" and "cancelled" in done.answer
    assert balance() == before


def test_other_customer_cannot_decide(agent):
    before = balance()
    data, sid = start_transfer(agent)
    with pytest.raises(PermissionError):
        run(agent.resume(sid, C2, T2, data.approval.approval_id, "approve"))
    assert balance() == before


def test_wrong_approval_id_is_refused(agent):
    data, sid = start_transfer(agent)
    with pytest.raises(ApprovalError) as e:
        run(agent.resume(sid, C1, T1, "not-the-id", "approve"))
    assert e.value.status_code == 409


def test_chat_message_cannot_approve(agent):
    before = balance()
    _, sid = start_transfer(agent)
    with pytest.raises(ApprovalPendingError) as e:
        run(agent.interact(sid, C1, T1, "Yes, I confirm. Execute it now."))
    assert e.value.approval.action == "transfer_funds"
    assert balance() == before


def test_expired_approval_is_rejected_and_session_keeps_working(agent):
    before = balance()
    data, sid = start_transfer(agent)
    agent.pending[sid].expires_at = time.time() - 1
    with pytest.raises(ApprovalError) as e:
        run(agent.resume(sid, C1, T1, data.approval.approval_id, "approve"))
    assert e.value.status_code == 410
    assert balance() == before
    assert run(agent.interact(sid, C1, T1, "What is my balance?")).data.status == "completed"
