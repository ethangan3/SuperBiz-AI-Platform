from __future__ import annotations

from typing import Any


SENSITIVE_KEYWORDS = (
    "api_key",
    "apikey",
    "authorization",
    "connection_config",
    "credential",
    "headers",
    "password",
    "secret",
    "token",
)

HIGH_RISK_ACTION_KEYWORDS = (
    "archive",
    "bind",
    "cancel",
    "delete",
    "disable",
    "permission",
    "publish",
    "rollback",
    "role",
    "secret",
    "status_update",
    "sync",
)

MEDIUM_RISK_ACTION_KEYWORDS = (
    "create",
    "diagnose",
    "evaluate",
    "reindex",
    "run",
    "update",
    "upload",
)


def is_sensitive_key(key: str) -> bool:
    """Return whether a key name should be treated as sensitive."""
    normalized = key.lower()
    return any(keyword in normalized for keyword in SENSITIVE_KEYWORDS)


def mask_secret(value: Any) -> str:
    """Mask a sensitive scalar value while preserving a tiny troubleshooting hint."""
    if value in ("", None):
        return ""
    text = str(value)
    if len(text) <= 10:
        return "***"
    return f"{text[:4]}***{text[-4:]}"


def redact_sensitive_data(value: Any) -> Any:
    """Recursively redact sensitive values in dictionaries and lists."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if is_sensitive_key(str(key)):
                redacted[str(key)] = redact_sensitive_container(item)
            else:
                redacted[str(key)] = redact_sensitive_data(item)
        return redacted
    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive_data(item) for item in value]
    return value


def redact_sensitive_container(value: Any) -> Any:
    """Redact an entire sensitive field, retaining only safe structural hints."""
    if isinstance(value, dict):
        return {str(key): "***" for key in value.keys()}
    if isinstance(value, list):
        return ["***" for _ in value]
    return mask_secret(value)


def audit_risk_level(action: str, resource_type: str | None = None) -> str:
    """Classify audit actions into low / medium / high risk buckets."""
    target = f"{action}.{resource_type or ''}".lower()
    if any(keyword in target for keyword in HIGH_RISK_ACTION_KEYWORDS):
        return "high"
    if any(keyword in target for keyword in MEDIUM_RISK_ACTION_KEYWORDS):
        return "medium"
    return "low"
