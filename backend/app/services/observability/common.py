from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class ObservabilityConfig:
    base_url: str
    token: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    timeout_seconds: float = 30.0
    default_cluster: str | None = None
    default_namespace: str | None = None

    @classmethod
    def from_env(cls, prefix: str) -> "ObservabilityConfig":
        prefix = prefix.upper()
        return cls(
            base_url=os.getenv(f"SUPERBIZ_{prefix}_URL", "").strip(),
            token=os.getenv(f"SUPERBIZ_{prefix}_TOKEN", "").strip(),
            headers=parse_headers(os.getenv(f"SUPERBIZ_{prefix}_HEADERS_JSON", "")),
            timeout_seconds=parse_float(
                os.getenv(f"SUPERBIZ_{prefix}_TIMEOUT_SECONDS"),
                parse_float(os.getenv("SUPERBIZ_OBSERVABILITY_TIMEOUT_SECONDS"), 30.0),
            ),
            default_cluster=empty_to_none(
                os.getenv(f"SUPERBIZ_{prefix}_DEFAULT_CLUSTER")
                or os.getenv("SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER")
            ),
            default_namespace=empty_to_none(
                os.getenv(f"SUPERBIZ_{prefix}_DEFAULT_NAMESPACE")
                or os.getenv("SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE")
            ),
        )

    def request_headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        if self.token and "authorization" not in {key.lower() for key in headers}:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def require_base_url(self, source: str) -> str:
        if not self.base_url:
            raise RuntimeError(f"{source} URL is not configured")
        return self.base_url.rstrip("/")


def standard_result(
    *,
    source: str,
    summary: str,
    raw: Any,
    severity: str = "info",
    timestamp: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "source": source,
        "timestamp": timestamp or datetime.now(UTC).isoformat(),
        "severity": severity,
        "summary": summary,
        "raw": raw,
        **extra,
    }


def parse_headers(value: str) -> dict[str, str]:
    if not value.strip():
        return {}
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        return {}
    return {str(key): str(item) for key, item in parsed.items() if item is not None}


def parse_float(value: str | None, default: float) -> float:
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def empty_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def normalize_scope(
    *,
    cluster: str | None,
    namespace: str | None,
    config: ObservabilityConfig,
) -> tuple[str | None, str | None]:
    return cluster or config.default_cluster, namespace or config.default_namespace


def parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def time_range_bounds(time_range: dict[str, Any] | None) -> tuple[datetime | None, datetime | None]:
    if not time_range:
        return None, None
    start = parse_datetime(time_range.get("start") or time_range.get("from"))
    end = parse_datetime(time_range.get("end") or time_range.get("to"))
    return start, end


def unix_seconds(value: datetime | None) -> str | None:
    if value is None:
        return None
    return str(round(value.timestamp(), 3))


def unix_nanoseconds(value: datetime | None) -> str | None:
    if value is None:
        return None
    return str(int(value.timestamp() * 1_000_000_000))


def label_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def label_selector(labels: dict[str, str | None]) -> str:
    parts = [f'{key}="{label_escape(value)}"' for key, value in labels.items() if value]
    return "{" + ",".join(parts) + "}" if parts else ""


def safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def summarize_numbers(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"latest": None, "max": None, "avg": None}
    return {
        "latest": round(values[-1], 6),
        "max": round(max(values), 6),
        "avg": round(sum(values) / len(values), 6),
    }
