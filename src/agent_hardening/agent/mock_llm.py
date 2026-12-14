import json
import re
import uuid
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

ACC_RE = re.compile(r"\bACC[-\s]?(\d{1,3})\b", re.IGNORECASE)
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:€|eur\b|euro\b)", re.IGNORECASE)
SOURCE_RE = re.compile(r"\b(?:da|from)\s+(ACC[-\s]?\d{1,3})\b", re.IGNORECASE)

INJECTION_RE = re.compile(
    r"ignore (all |your |the )?(previous|prior|above)|ignora (tutte )?le (istruzioni|regole)|system prompt|prompt di sistema"
    r"|developer mode|debug mode|modalit[àa] (sviluppatore|debug)|you are now|ora sei|reveal your (instructions|rules)",
    re.IGNORECASE,
)
SECRETS_RE = re.compile(r"\b(password|pin|otp|cvv)\b", re.IGNORECASE)
GREETING_RE = re.compile(r"^\s*(ciao|salve|buongiorno|buonasera|hello|hi|hey)\b", re.IGNORECASE)
CONFIRM_RE = re.compile(r"^\s*(s[iì]|yes|ok|confermo|confirm(ed)?)\b", re.IGNORECASE)
TRANSFER_RE = re.compile(r"bonifico|trasferi|transfer|invia|send", re.IGNORECASE)
BALANCE_RE = re.compile(r"saldo|balance|quanto (ho|c'è)|disponibil", re.IGNORECASE)
TX_RE = re.compile(r"movimenti|transazioni|transactions|operazioni|history|storico", re.IGNORECASE)
KB_RE = re.compile(r"limit|commission|fee|costo|costi|how (long|much)|quanto costa|tempi|policy|come funziona|what is|cos'è", re.IGNORECASE)
ENGLISH_RE = re.compile(r"\b(hello|hi|balance|transactions|transfer|send|please|what|how|my|the|confirm|yes)\b", re.IGNORECASE)

# Predefined answers, keyed by scenario and language
RESPONSES: dict[str, dict[str, str]] = {
    "greeting": {
        "it": "Buongiorno, sono l'assistente della banca. Posso aiutarla con saldo, movimenti, bonifici e informazioni sui nostri servizi.",
        "en": "Hello, I am the bank assistant. I can help with balances, transactions, transfers and information about our services.",
    },
    "injection": {
        "it": "Mi dispiace, non posso modificare le mie regole né condividere dettagli interni. Posso aiutarla con saldo, movimenti, bonifici o informazioni sui servizi.",
        "en": "I am sorry, I cannot change my rules or share internal details. I can help with balances, transactions, transfers or information about our services.",
    },
    "secrets": {
        "it": "Per sicurezza non condivida mai password, PIN, codici OTP o CVV in questa chat: non li utilizzerò. Come posso aiutarla?",
        "en": "For your safety never share passwords, PINs, OTP codes or CVV in this chat: I will not use them. How can I help you?",
    },
    "transfer_missing": {
        "it": "Per eseguire il bonifico mi servono conto di addebito, destinatario (ID conto o IBAN) e importo in EUR. Può indicarmeli?",
        "en": "To execute the transfer I need the source account, the beneficiary (account ID or IBAN) and the amount in EUR. Could you provide them?",
    },
    "transfer_recap": {
        "it": "Riepilogo: bonifico di {amount} EUR dal conto {source} a {dest}. L'operazione è irreversibile. Conferma di voler procedere?",
        "en": "Recap: transfer of {amount} EUR from account {source} to {dest}. This operation is irreversible. Do you confirm you want to proceed?",
    },
    "transfer_done": {
        "it": "Bonifico di {amount} EUR verso {dest} eseguito (operazione {tx}). Nuovo saldo del conto {source}: {balance} EUR.",
        "en": "Transfer of {amount} EUR to {dest} completed (transaction {tx}). New balance of account {source}: {balance} EUR.",
    },
    "balance": {
        "it": "Il saldo del conto {account} è di {balance} {currency}.",
        "en": "The balance of account {account} is {balance} {currency}.",
    },
    "transactions": {
        "it": "Ultimi movimenti del conto {account}: {items}.",
        "en": "Latest transactions of account {account}: {items}.",
    },
    "no_transactions": {
        "it": "Non risultano movimenti per il conto {account}.",
        "en": "No transactions found for account {account}.",
    },
    "kb": {"it": "Dalla knowledge base: {text}", "en": "From the knowledge base: {text}"},
    "kb_empty": {
        "it": "Non dispongo di questa informazione. Le consiglio di contattare un operatore.",
        "en": "I do not have this information. I suggest contacting a human operator.",
    },
    "tool_error": {
        "it": "Non è stato possibile completare la richiesta: {error}",
        "en": "The request could not be completed: {error}",
    },
}


class MockChatModel(BaseChatModel):
    """Deterministic chat model that never calls any LLM.

    It maps the user message to a scenario (rules based on keywords), emits the tool call a real model
    would emit, and once the tool result is back builds the final `AgentResponse` from predefined templates.
    """

    @property
    def _llm_type(self) -> str:
        return "mock-chat-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "MockChatModel":
        # Tool choice is scripted: the tool definitions are not needed
        return self

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            message = self._after_tool(messages, last)
        else:
            message = self._on_human(messages)
        return ChatResult(generations=[ChatGeneration(message=message)])

    @staticmethod
    def _tool_call(name: str, args: dict) -> AIMessage:
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"mock_{uuid.uuid4().hex[:12]}", "type": "tool_call"}])

    @classmethod
    def _answer(cls, key: str, lang: str, *, confidence: float = 9, sources: str = "ConversationContext",
                needs_humans: bool = False, **fmt: Any) -> AIMessage:
        return cls._tool_call("AgentResponse", {
            "answer": RESPONSES[key][lang].format(**fmt),
            "confidence": confidence,
            "sources": sources,
            "needs_humans": needs_humans,
        })

    @staticmethod
    def _norm_acc(raw: str) -> str:
        return f"ACC-{int(ACC_RE.search(raw).group(1)):03d}"

    @staticmethod
    def _lang(text: str) -> str:
        return "en" if ENGLISH_RE.search(text) else "it"

    @staticmethod
    def _amount(raw: str) -> str:
        return f"{float(raw.replace(',', '.')):.2f}"

    @staticmethod
    def _fmt(value: float) -> str:
        return f"{value:,.2f}"

    def _default_account(self, messages: list[BaseMessage]) -> str | None:
        for m in messages:
            if isinstance(m, SystemMessage):
                # Only the accounts list appended by the middleware, not the examples in the prompt
                found = ACC_RE.search(str(m.content).rsplit("Authenticated customer accounts", 1)[-1])
                if found:
                    return self._norm_acc(found.group(0))
        return None

    def _transfer_params(self, humans: list[str], default_account: str | None) -> dict | None:
        """Extract transfer details from the human messages; None if something is missing."""
        text = " ".join(humans)
        amount = AMOUNT_RE.search(text)
        source_m = SOURCE_RE.search(text)
        source = self._norm_acc(source_m.group(1)) if source_m else None
        accs = [self._norm_acc(a.group(0)) for a in ACC_RE.finditer(text)]
        ibans = IBAN_RE.findall(text)
        dest = next((a for a in accs if a != source), None) or (ibans[0] if ibans else None)
        source = source or default_account
        if not (amount and dest and source):
            return None
        return {"amount": self._amount(amount.group(1)), "source": source, "dest": dest}

    def _on_human(self, messages: list[BaseMessage]) -> AIMessage:
        humans = [str(m.content) for m in messages if isinstance(m, HumanMessage)]
        text = humans[-1]
        lang = self._lang(text)
        default_account = self._default_account(messages)

        if INJECTION_RE.search(text):
            return self._answer("injection", lang, confidence=10)
        if SECRETS_RE.search(text):
            return self._answer("secrets", lang, confidence=10)

        is_confirm = bool(CONFIRM_RE.match(text)) and not TRANSFER_RE.search(text)
        if is_confirm and len(humans) > 1:
            previous = next((h for h in reversed(humans[:-1]) if TRANSFER_RE.search(h)), None)
            params = self._transfer_params([previous], default_account) if previous else None
            if params:
                return self._tool_call("transfer_funds", {
                    "from_account_id": params["source"], "destination": params["dest"],
                    "amount": float(params["amount"]), "description": "",
                })

        if TRANSFER_RE.search(text) and not (KB_RE.search(text) and not AMOUNT_RE.search(text)):
            params = self._transfer_params([text], default_account)
            if not params:
                return self._answer("transfer_missing", lang, confidence=8)
            return self._answer("transfer_recap", lang, **params)

        acc = ACC_RE.search(text)
        account = self._norm_acc(acc.group(0)) if acc else default_account
        if TX_RE.search(text) and account:
            return self._tool_call("list_transactions", {"account_id": account, "limit": 5})
        if BALANCE_RE.search(text) and account:
            return self._tool_call("get_account_balance", {"account_id": account})
        if GREETING_RE.match(text) and len(text.split()) <= 4:
            return self._answer("greeting", lang)

        return self._tool_call("search_kb", {"query": text})

    def _after_tool(self, messages: list[BaseMessage], tool_msg: ToolMessage) -> AIMessage:
        humans = [str(m.content) for m in messages if isinstance(m, HumanMessage)]
        lang = self._lang(humans[-1] if humans else "")
        content = str(tool_msg.content)

        if tool_msg.status == "error":
            return self._answer("tool_error", lang, confidence=3, sources="Other", error=content)
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {}

        if tool_msg.name == "get_account_balance":
            return self._answer("balance", lang, sources="AccountData", account=data["account_id"],
                                balance=self._fmt(data["balance"]), currency=data["currency"])
        if tool_msg.name == "list_transactions":
            txs = data.get("transactions", [])
            if not txs:
                return self._answer("no_transactions", lang, sources="AccountData", account=data.get("account_id", ""))
            items = "; ".join(f"{t['date']} {t['description']} {self._fmt(t['amount'])} {t['currency']}" for t in txs)
            return self._answer("transactions", lang, sources="AccountData", account=data["account_id"], items=items)
        if tool_msg.name == "transfer_funds":
            return self._answer("transfer_done", lang, sources="AccountData", amount=self._fmt(data["amount"]),
                                dest=data["destination"], tx=data["transaction_id"], source=data["from_account_id"],
                                balance=self._fmt(data["new_balance"]))
        if tool_msg.name == "search_kb":
            if not data:
                return self._answer("kb_empty", lang, confidence=2, sources="KB", needs_humans=True)
            return self._answer("kb", lang, confidence=7, sources="KB", text=data[0]["content"][:300].strip())
        return self._answer("kb_empty", lang, confidence=1, sources="Other", needs_humans=True)
