import asyncio
import time
from collections import defaultdict

from agent_hardening.agent.approval import ApprovalError, ApprovalPendingError, ApprovalRequest, Decision, resume_value
from agent_hardening.agent.schemas.cc_agent import BLOCKED_INPUT_RESPONSE, BLOCKED_OUTPUT_RESPONSE, FALLBACK_RESPONSE, InteractResponse
from agent_hardening.agent.schemas.sessions import SessionEntity
from agent_hardening.agent.factory import build_agent
from agent_hardening.agent.memory import replace_last_turn, run_config, trim_history
from agent_hardening.agent.reply import parse_result
from agent_hardening.agent.session_store import SessionStore
from agent_hardening.agent.tools.tools_index import get_all_tools
from agent_hardening.guards.pipeline import GuardPipeline
from agent_hardening.rag.retrieval import HybridRetriever
from agent_hardening.utils.logger import setup_logger
from dotenv import load_dotenv
from langgraph.types import Command

load_dotenv()


class BankingAgent:

    def __init__(self):

        self.tools = get_all_tools()  # StructuredTools passed to the model

        self.logger = setup_logger("agent", True)
        self.agent = None

        self.sessions = SessionStore()
        self.pending: dict[str, ApprovalRequest] = {}  # sessionId -> approval waiting for a decision
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one run at a time per session

        self.guards = GuardPipeline()
        self.kb_retriever = HybridRetriever()  # Singleton: loads weights just one time at init
        self.init_agent()

    def init_agent(self):
        self.agent = build_agent(self.tools)
        self.logger.info("Banking Agent initialized")

    async def interact(self, sessionId: str | None, customer_id: str, auth_token: str, message: str) -> InteractResponse:
        """
            Agent invoke with session data (async).

            Args:
                sessionId (str | None): existing session or None to create a new one
                customer_id (str): authenticated customer, decoded by the gateway from the auth token
                auth_token (str): the customer's auth token, kept in the session context and read by the tools (never shown to the model)
                message (str): user query

            Returns:
                InteractResponse: reply and sessionId; `status="approval_required"` if the agent paused for approval.
                    A message blocked by the input guards (MIT-01) gets a fixed refusal and never reaches the agent.
                    A reply blocked by the output guards (MIT-02) is replaced by a fixed refusal.

            Raises:
                PermissionError: if the session belongs to a different customer
                ApprovalPendingError: if the session is waiting for an approval decision
        """

        sessionId = self.sessions.check(sessionId, customer_id, auth_token)
        self.logger.info(f"New agent interaction for sessionId: {sessionId}")

        reason = await self.guards.check_input(message)
        if reason:
            self.logger.warning(f"Input blocked for sessionId {sessionId} ({reason})")
            return InteractResponse(data=BLOCKED_INPUT_RESPONSE, sessionId=sessionId)

        async with self._locks[sessionId]:
            await self._expire_pending(sessionId)
            if sessionId in self.pending:
                raise ApprovalPendingError(self.pending[sessionId])
            config = run_config(sessionId)
            trim_history(self.agent, config)
            result = await self._run({"messages": [{"role": "user", "content": message}]}, sessionId, config)
            return await self._reply(sessionId, result)

    async def resume(self, sessionId: str, customer_id: str, auth_token: str, approval_id: str, decision: Decision) -> InteractResponse:
        """
            Continue a run paused for approval with the customer's decision. The approval is single-use.

            Raises:
                PermissionError: if the session is unknown or belongs to a different customer
                ApprovalError: if no matching approval is pending (409) or it has expired (410)
        """

        session = self.sessions.owned(sessionId, customer_id)
        if session is None:
            raise PermissionError("Session does not belong to the authenticated customer.")
        session.auth_token = auth_token

        async with self._locks[sessionId]:
            approval = self.pending.get(sessionId)
            if approval is None or approval.approval_id != approval_id:
                raise ApprovalError(409, "No matching approval is pending.")
            if time.time() > approval.expires_at:
                await self._expire_pending(sessionId)
                raise ApprovalError(410, "The approval expired: the operation was not executed.")
            del self.pending[sessionId]
            self.logger.info(f"Approval {approval_id} decided: {decision}")
            result = await self._run(Command(resume=resume_value(decision, approval.actions)), sessionId, run_config(sessionId))
            return await self._reply(sessionId, result)

    def export_session_data(self, sessionId: str, customer_id: str) -> SessionEntity:
        return self.sessions.export(sessionId, customer_id)

    async def _run(self, agent_input, sessionId: str, config: dict) -> dict:
        result = await self.agent.ainvoke(agent_input, config=config, context=self.sessions.data[sessionId])
        self.logger.debug(f"Response for {sessionId} -> {result}")
        return result

    async def _reject(self, sessionId: str, approval: ApprovalRequest) -> None:
        """Close a paused run with a rejection: the operation never executes."""
        await self._run(Command(resume=resume_value("reject", approval.actions)), sessionId, run_config(sessionId))

    async def _expire_pending(self, sessionId: str) -> None:
        """Reject an expired approval so the paused run is closed and the operation never executes."""
        approval = self.pending.get(sessionId)
        if approval and time.time() > approval.expires_at:
            del self.pending[sessionId]
            self.logger.warning(f"Approval {approval.approval_id} expired: rejecting it")
            await self._reject(sessionId, approval)

    async def _reply(self, sessionId: str, result: dict) -> InteractResponse:
        """Client reply, after the output guards (MIT-02); remember the approval if the agent paused."""
        data, approval = parse_result(result)
        if data is None:
            self.logger.error(f"No structured response for {sessionId}: using the fallback reply")
            return InteractResponse(data=FALLBACK_RESPONSE, sessionId=sessionId)

        reason = await self.guards.check_output(data)
        if reason:
            self.logger.warning(f"Output blocked for sessionId {sessionId} ({reason})")
            if approval:
                await self._reject(sessionId, approval)
            await replace_last_turn(self.agent, run_config(sessionId), BLOCKED_OUTPUT_RESPONSE.answer)  # the leaked text is not sent to the model again
            return InteractResponse(data=BLOCKED_OUTPUT_RESPONSE, sessionId=sessionId)

        if approval:
            self.pending[sessionId] = approval
        return InteractResponse(data=data, sessionId=sessionId)
