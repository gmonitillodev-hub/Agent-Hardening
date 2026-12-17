import base64
import binascii
import json
from dataclasses import dataclass


class InvalidTokenError(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    customer_id: str
    account_id: str


def issue_token(customer_id: str, account_id: str) -> str:
    """POC token: plain base64url JSON. No signature, encryption or expiry."""
    raw = json.dumps({"customer_id": customer_id, "account_id": account_id}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_token(token: str) -> Identity:
    try:
        padded = token.strip() + "=" * (-len(token.strip()) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded))
        return Identity(customer_id=str(data["customer_id"]), account_id=str(data["account_id"]))
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError):
        raise InvalidTokenError("Invalid auth token.")
