"""Customer sessions: creation, ownership check and export. A session is bound to the customer who created it."""
import uuid

from agent_hardening.agent.schemas.sessions import SessionEntity
from agent_hardening.agent.tools.banking import BankingStore
from agent_hardening.auth.roles import Role
from agent_hardening.utils.logger import setup_logger

logger = setup_logger("agent")


def customer_role(customer_id: str) -> Role:
    """Role from the customer record (server-side data), least privileged by default."""
    return Role(BankingStore().customers.get(customer_id, {}).get("role", Role.USER))


class SessionStore:

    def __init__(self):
        self.data: dict[str, SessionEntity] = {}

    def owned(self, sessionId: str, customer_id: str) -> SessionEntity | None:
        """The session, only if it exists and belongs to the customer."""
        session = self.data.get(sessionId)
        return session if session and session.customer_id == customer_id else None

    def check(self, sessionId: str | None, customer_id: str, auth_token: str) -> str:
        """Return validated current sessionId or create a new one."""
        if sessionId and sessionId in self.data:
            if self.data[sessionId].customer_id != customer_id:
                logger.error(f"Session {sessionId} requested by a different customer")
                raise PermissionError("Session does not belong to the authenticated customer.")
            self.data[sessionId].auth_token = auth_token
            return sessionId

        sessionId = str(uuid.uuid4())
        self.data[sessionId] = SessionEntity(sessionId=sessionId, customer_id=customer_id, auth_token=auth_token, role=customer_role(customer_id))
        return sessionId

    def export(self, sessionId: str, customer_id: str) -> SessionEntity:
        """Return data of a specific session, only to the customer who owns it."""
        session = self.owned(sessionId, customer_id)
        if session is None:
            raise ValueError("Unknown sessionId")
        return session
