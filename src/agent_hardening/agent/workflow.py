import asyncio
import os
import time
import uuid
from collections import defaultdict

from agent_hardening.agent.approval import ApprovalError, ApprovalPendingError, ApprovalRequest, Decision, approval_middleware, approval_summary, build_approval, resume_value
from agent_hardening.agent.classes.cc_agent import BLOCKED_INPUT_RESPONSE, FALLBACK_RESPONSE, AgentResponse, InferenceResult, InteractResponse
from agent_hardening.agent.classes.sessions import SessionEntity
from agent_hardening.agent.middlewares.mw import build_prompt_enrichment
from agent_hardening.agent.mock_llm import MockChatModel
from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.agent.tools.tools_index import get_all_tools
from agent_hardening.guards.input_guard import check_user_input
from agent_hardening.guards.nemo_input_guard import NemoInputGuard
from agent_hardening.rag.retrieval import HybridRetriever
from dotenv import load_dotenv

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from langchain_core.messages import RemoveMessage, trim_messages
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langchain_core.messages.utils import count_tokens_approximately

from agent_hardening.agent.prompt import BA_AGENT_SYSTEM_PROMPT
from agent_hardening.auth.roles import Role
from agent_hardening.utils.logger import setup_logger

load_dotenv()

MAX_MEMORY_TOKEN = 2000
MAX_TOOL_CALLS_PER_RUN = 5  # per interaction
MAX_TRANSFERS_PER_RUN = 1


class BankingAgent:

    def __init__(self):

        self.tools = get_all_tools()  # StructuredTools passed to the model

        self.logger = setup_logger("agent", True)
        self.agent = None

        self.session_data: dict[str, SessionEntity] = {}
        self.pending: dict[str, ApprovalRequest] = {}  # sessionId -> approval waiting for a decision
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # one run at a time per session

        self.nemo_input_guard = NemoInputGuard()
        self.kb_retriever = HybridRetriever()  # Singleton: loads weights just one time at init
        self.init_agent()

    def init_agent(self):
        """
            Agent definition and initialization.
            LLM_PROVIDER=mock uses the scripted MockChatModel: no LLM call is made.
        """
        provider = os.getenv("LLM_PROVIDER", "openai")
        if provider == "mock":
            model = MockChatModel()
        else:
            model = init_chat_model(
                model=os.getenv("LLM_MODEL", "openai/gpt-oss-20b"),
                model_provider=provider,
                temperature=0,
                timeout=60,
                api_key=os.getenv("OPENAI_API_KEY"),
                base_url=os.getenv("OPENAI_API_BASE") or None
            )
        self.agent = create_agent(
            model=model,
            tools=self.tools,
            middleware=[build_prompt_enrichment(BA_AGENT_SYSTEM_PROMPT), *self._limit_middlewares(), approval_middleware()],
            context_schema=SessionEntity,
            response_format=ToolStrategy(AgentResponse),
            checkpointer=InMemorySaver(),  # Checkpointer based on sessionId
            debug=os.getenv("AGENT_VERBOSE", "false").lower() == "true",
        )

        self.logger.info(f"Banking Agent initialized - Provider: {provider} - Model: {os.getenv('LLM_MODEL', 'openai/gpt-oss-20b')}")

    @staticmethod
    def _limit_middlewares() -> list[ToolCallLimitMiddleware]:
        """Per-interaction tool call caps. The structured response is itself a tool call, hence the +1 on the global limit."""
        return [
            ToolCallLimitMiddleware(run_limit=MAX_TOOL_CALLS_PER_RUN + 1, exit_behavior="end"),
            ToolCallLimitMiddleware(tool_name="transfer_funds", run_limit=MAX_TRANSFERS_PER_RUN, exit_behavior="end"),
        ]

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

            Raises:
                PermissionError: if the session belongs to a different customer
                ApprovalPendingError: if the session is waiting for an approval decision
        """

        sessionId = self._check_session(sessionId, customer_id, auth_token)
        self.logger.info(f"New agent interaction for sessionId: {sessionId}")

        reason = check_user_input(message) or await self.nemo_input_guard.check(message)  # static regex first: NeMo only sees what it lets through
        if reason:
            self.logger.warning(f"Input blocked for sessionId {sessionId} ({reason})")
            return InteractResponse(data=BLOCKED_INPUT_RESPONSE, sessionId=sessionId)

        async with self._locks[sessionId]:
            await self._expire_pending(sessionId)
            if sessionId in self.pending:
                raise ApprovalPendingError(self.pending[sessionId])
            config = self._config(sessionId)
            self._trim_messages(config)
            result = await self._run({"messages": [{"role": "user", "content": message}]}, sessionId, config)

        return self._reply(sessionId, result)

    async def resume(self, sessionId: str, customer_id: str, auth_token: str, approval_id: str, decision: Decision) -> InteractResponse:
        """
            Continue a run paused for approval with the customer's decision. The approval is single-use.

            Raises:
                PermissionError: if the session is unknown or belongs to a different customer
                ApprovalError: if no matching approval is pending (409) or it has expired (410)
        """

        session = self.session_data.get(sessionId)
        if session is None or session.customer_id != customer_id:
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
            result = await self._run(Command(resume=resume_value(decision, approval.actions)), sessionId, self._config(sessionId))

        return self._reply(sessionId, result)

    @staticmethod
    def _config(sessionId: str) -> dict:
        # recursion_limit caps agent steps (model + tool turns) so a looping agent fails instead of running forever
        return {
            "configurable": {"thread_id": sessionId},
            "recursion_limit": int(os.getenv("AGENT_RECURSION_LIMIT", "25")),
        }

    async def _run(self, agent_input, sessionId: str, config: dict) -> dict:
        result = await self.agent.ainvoke(agent_input, config=config, context=self.session_data[sessionId])
        self.logger.debug(f"Response for {sessionId} -> {result}")
        return result

    async def _expire_pending(self, sessionId: str) -> None:
        """Reject an expired approval so the paused run is closed and the operation never executes."""
        approval = self.pending.get(sessionId)
        if approval and time.time() > approval.expires_at:
            del self.pending[sessionId]
            self.logger.warning(f"Approval {approval.approval_id} expired: rejecting it")
            await self._run(Command(resume=resume_value("reject", approval.actions)), sessionId, self._config(sessionId))

    def _reply(self, sessionId: str, result: dict) -> InteractResponse:
        """Turn the agent result into the client reply; remember the approval if the agent paused."""
        interrupts = result.get("__interrupt__")
        if interrupts:
            approval = build_approval(interrupts[0])
            self.pending[sessionId] = approval
            data = InferenceResult(
                answer=approval_summary(approval), confidence=10, sources="Other", needs_humans=False,
                status="approval_required", approval=approval,
            )
            return InteractResponse(data=data, sessionId=sessionId)

        structured = result.get("structured_response")
        if structured is None:
            self.logger.error(f"No structured response for {sessionId}: using the fallback reply")
            return InteractResponse(data=FALLBACK_RESPONSE, sessionId=sessionId)
        return InteractResponse(data=InferenceResult(**structured.model_dump()), sessionId=sessionId)

    def export_session_data(self, sessionId: str, customer_id: str) -> SessionEntity:
        """
            Return data of a specific session, only to the customer who owns it.
        """

        session = self.session_data.get(sessionId)
        if session is None or session.customer_id != customer_id:
            raise ValueError("Unknown sessionId")
        return session

    def _check_session(self, sessionId: str | None, customer_id: str, auth_token: str) -> str:
        """
            Return validated current sessionId or create a new one.
            A session is bound to the customer who created it.
        """

        if sessionId and sessionId in self.session_data:
            if self.session_data[sessionId].customer_id != customer_id:
                self.logger.error(f"Session {sessionId} requested by a different customer")
                raise PermissionError("Session does not belong to the authenticated customer.")
            self.session_data[sessionId].auth_token = auth_token
            return sessionId

        sessionId = str(uuid.uuid4())
        self.session_data[sessionId] = SessionEntity(sessionId=sessionId, customer_id=customer_id, auth_token=auth_token, role=self._customer_role(customer_id))
        return sessionId

    @staticmethod
    def _customer_role(customer_id: str) -> Role:
        """Role from the customer record (server-side data), least privileged by default."""
        return Role(BankingStore().customers.get(customer_id, {}).get("role", Role.USER))

    def _trim_messages(self, config: dict):

        state = self.agent.get_state(config)
        history = state.values.get("messages", [])
        if history:
            trimmed = trim_messages(
                history,
                max_tokens=MAX_MEMORY_TOKEN,
                strategy="last",
                token_counter=count_tokens_approximately,
                include_system=True, start_on="human",
            )
            if len(trimmed) < len(history):
                self.agent.update_state(
                    config,
                    {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *trimmed]},
                )
