"""Validate every model field independently of JSON schema enforcement."""
import json
import re
from datetime import date
from decimal import Decimal

from .base import Suggestion
from ..domain import paise

INTENTS = (
    "GOLD_INFORMATION", "GOLD_PRICE", "GOLD_INVESTMENT_EDUCATION", "GOLD_RISK",
    "GOLD_VS_FD", "GOLD_ESTIMATE", "BUY_GOLD", "CREATE_SIP", "PAUSE_SIP", "RESUME_SIP",
    "CANCEL_SIP", "VIEW_PORTFOLIO", "VIEW_TRANSACTIONS", "VIEW_ACTIVE_SIPS",
    "CONFIRMATION_REQUEST", "GREETING", "OUT_OF_SCOPE", "AMBIGUOUS_REQUEST", "UNSAFE_REQUEST",
)
LANGUAGES = ("en", "hi", "hinglish")
FREQUENCIES = ("daily", "weekly", "monthly")
PROPERTIES = {
    "intent": {"type": "string", "enum": list(INTENTS)},
    "amount_inr": {"type": ["string", "null"], "description": "Total INR, e.g. 500.00, or null"},
    "frequency": {"type": ["string", "null"], "enum": [*FREQUENCIES, None]},
    "start_date": {"type": ["string", "null"], "description": "Resolved ISO date or null"},
    "language": {"type": "string", "enum": list(LANGUAGES)},
    "requires_clarification": {"type": "boolean"},
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
}
SCHEMA = {"type": "object", "properties": PROPERTIES, "required": list(PROPERTIES),
          "additionalProperties": False}


def unique_values(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate field")
    return values


def invalid_constant(_):
    raise ValueError("Non-finite number")


def parse_suggestion(text: str) -> Suggestion:
    data = json.loads(text, object_pairs_hook=unique_values, parse_float=Decimal,
                      parse_constant=invalid_constant)
    if not isinstance(data, dict) or set(data) != set(PROPERTIES):
        raise ValueError("Unexpected fields")
    if data["intent"] not in INTENTS or data["language"] not in LANGUAGES:
        raise ValueError("Unsupported classification")
    if data["frequency"] is not None and data["frequency"] not in FREQUENCIES:
        raise ValueError("Unsupported frequency")
    start = data["start_date"]
    if start is not None and (not isinstance(start, str) or date.fromisoformat(start).isoformat() != start):
        raise ValueError("Invalid ISO date")
    amount = data["amount_inr"]
    if amount is not None:
        if not isinstance(amount, str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{2}", amount):
            raise ValueError("Invalid INR format")
        paise(amount)
    confidence = data["confidence"]
    if type(data["requires_clarification"]) is not bool or type(confidence) not in (int, Decimal):
        raise ValueError("Invalid flag or confidence")
    if not 0 <= confidence <= 1:
        raise ValueError("Invalid confidence range")
    data["confidence"] = Decimal(confidence)
    return Suggestion(**data)
