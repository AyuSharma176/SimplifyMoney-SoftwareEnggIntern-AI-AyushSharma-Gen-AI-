"""Read local provider settings and expose process-local observations."""
import os
import re
from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
from threading import Lock

DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT = 3.0
ENV_KEYS = {"GEMINI_API_KEY", "GEMINI_MODEL", "AI_ENABLED", "AI_TIMEOUT_SECONDS",
            "GOLD_LLM_URL", "GOLD_LLM_KEY", "GOLD_MODEL"}
_lock = Lock()
_observations: dict[tuple[str, str | None], str] = {}


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    model: str | None = None
    timeout: float = DEFAULT_TIMEOUT
    key: str = field(default="", repr=False)


def load_env(path: Path | None = None) -> None:
    """Read allowlisted KEY=value assignments. Process environment wins."""
    path = path if path is not None else Path(__file__).resolve().parents[2] / ".env"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return
    for line in lines:
        key, sep, value = line.partition("=")
        if not sep or key.strip() not in ENV_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] in "\"'" and value[0] == value[-1]:
            value = value[1:-1]
        if "\x00" not in value:
            os.environ.setdefault(key.strip(), value)


def configuration() -> ProviderConfig:
    if os.getenv("AI_ENABLED", "").strip().lower() in {"0", "false", "no", "off"}:
        return ProviderConfig("rules")
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key and key != "your_gemini_api_key_here":
        model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
        try:
            timeout = float(os.getenv("AI_TIMEOUT_SECONDS", ""))
        except ValueError:
            timeout = DEFAULT_TIMEOUT
        if not isfinite(timeout) or not 0.1 <= timeout <= 15:
            timeout = DEFAULT_TIMEOUT
        return ProviderConfig("gemini", model, timeout, key)
    if os.getenv("GOLD_LLM_URL", "").strip():
        return ProviderConfig("legacy", os.getenv("GOLD_MODEL", "local"), 2.0)
    return ProviderConfig("rules")


def observe(config: ProviderConfig, succeeded: bool) -> None:
    with _lock:
        _observations[config.provider, config.model] = "available" if succeeded else "unavailable"


def gemini_model(name: str | None) -> str | None:
    model = (name or "").removeprefix("models/")
    return model if re.fullmatch(r"gemini-[A-Za-z0-9][A-Za-z0-9_.-]{0,72}", model) else None


def provider_status() -> dict:
    config = configuration()
    configured = config.provider != "rules"
    with _lock:
        availability = _observations.get((config.provider, config.model), "unverified")
    public_model = gemini_model(config.model) if config.provider == "gemini" else None
    return {"configured": configured, "provider": config.provider,
            "availability": availability if configured else "offline", "model": public_model}
