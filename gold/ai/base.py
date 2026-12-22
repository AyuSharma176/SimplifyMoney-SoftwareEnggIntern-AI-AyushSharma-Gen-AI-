"""Types returned by language providers."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Suggestion:
    intent: str
    amount_inr: str | None
    frequency: str | None
    start_date: str | None
    language: str
    requires_clarification: bool
    confidence: Decimal


class ProviderError(Exception):
    """A bounded, credential-free classification failure reason."""


class IntentProvider(Protocol):
    def classify(self, message: str, context: dict) -> Suggestion: ...
