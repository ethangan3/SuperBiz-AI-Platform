from __future__ import annotations

import json
import os
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


DEFAULT_ENDPOINTS = (
    ("health", "GET", "/health"),
    ("system_health", "GET", "/api/system/health"),
    ("tasks_page", "GET", "/api/tasks?paged=true&page=1&page_size=20"),
    ("incidents_page", "GET", "/api/incidents?paged=true&page=1&page_size=20"),
    ("audit_logs_page", "GET", "/api/system/audit-logs?paged=true&page=1&page_size=20"),
    ("tool_call_logs_page", "GET", "/api/mcp/tool-call-logs?paged=true&page=1&page_size=20"),
)


def percentile(values: list[float], percentile_value: float) -> float:
    """Return a simple percentile for a small benchmark sample."""
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((percentile_value / 100) * (len(ordered) - 1))))
    return ordered[index]


def summarize(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a compact latency summary from raw request samples."""
    durations = [sample["duration_ms"] for sample in samples if sample["ok"]]
    failures = [sample for sample in samples if not sample["ok"]]
    return {
        "count": len(samples),
        "success": len(durations),
        "failed": len(failures),
        "p50_ms": round(statistics.median(durations), 2) if durations else None,
        "p95_ms": round(percentile(durations, 95), 2) if durations else None,
        "max_ms": round(max(durations), 2) if durations else None,
        "failures": failures[:3],
    }


def login(client: httpx.Client, username: str, password: str) -> str:
    """Login with the local API and return an access token."""
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    if response.status_code == 404:
        raise RuntimeError(
            "Login endpoint returned 404. The benchmark base URL is probably not the FastAPI backend. "
            "For local development use SUPERBIZ_BENCHMARK_BASE_URL=http://127.0.0.1:9900."
        )
    response.raise_for_status()
    body = response.json()
    if body.get("code") != 0:
        raise RuntimeError(body.get("message") or "login failed")
    return body["data"]["access_token"]


def measure_endpoint(client: httpx.Client, name: str, method: str, path: str, repeat: int) -> list[dict[str, Any]]:
    """Measure one endpoint several times and return raw samples."""
    samples: list[dict[str, Any]] = []
    for _ in range(repeat):
        started_at = time.perf_counter()
        try:
            response = client.request(method, path)
            duration_ms = (time.perf_counter() - started_at) * 1000
            ok = response.status_code < 400
            samples.append(
                {
                    "name": name,
                    "method": method,
                    "path": path,
                    "status_code": response.status_code,
                    "duration_ms": round(duration_ms, 2),
                    "ok": ok,
                    "error": None if ok else response.text[:500],
                }
            )
        except Exception as exc:
            duration_ms = (time.perf_counter() - started_at) * 1000
            samples.append(
                {
                    "name": name,
                    "method": method,
                    "path": path,
                    "status_code": None,
                    "duration_ms": round(duration_ms, 2),
                    "ok": False,
                    "error": str(exc),
                }
            )
    return samples


def main() -> None:
    base_url = os.getenv("SUPERBIZ_BENCHMARK_BASE_URL", "http://127.0.0.1:9900")
    username = os.getenv("SUPERBIZ_BENCHMARK_USERNAME", os.getenv("SUPERBIZ_DEFAULT_ADMIN_USERNAME", "admin"))
    password = os.getenv("SUPERBIZ_BENCHMARK_PASSWORD", os.getenv("SUPERBIZ_DEFAULT_ADMIN_PASSWORD", "Admin@123456"))
    repeat = int(os.getenv("SUPERBIZ_BENCHMARK_REPEAT", "5"))
    report_dir = Path(os.getenv("SUPERBIZ_BENCHMARK_REPORT_DIR", "reports/perf"))
    report_dir.mkdir(parents=True, exist_ok=True)

    raw_samples: list[dict[str, Any]] = []
    with httpx.Client(base_url=base_url, timeout=30) as client:
        token = login(client, username, password)
        client.headers.update({"Authorization": f"Bearer {token}"})

        for name, method, path in DEFAULT_ENDPOINTS:
            raw_samples.extend(measure_endpoint(client, name, method, path, repeat))

    grouped = {
        name: summarize([sample for sample in raw_samples if sample["name"] == name])
        for name, _, _ in DEFAULT_ENDPOINTS
    }
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "base_url": base_url,
        "repeat": repeat,
        "summary": grouped,
        "samples": raw_samples,
    }
    output_path = report_dir / f"phase2_baseline_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote benchmark report: {output_path}")
    print(json.dumps(grouped, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
