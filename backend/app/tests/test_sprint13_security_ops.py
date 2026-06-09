from __future__ import annotations

from datetime import UTC, datetime
import os

from backend.app.core.redaction import audit_risk_level, redact_sensitive_data
from backend.app.schemas.system import DeploymentCheckItem
from backend.app.services.backup_status import latest_matching_file
from backend.app.services.deployment_check import aggregate_status


def test_redaction_masks_nested_sensitive_values() -> None:
    payload = {
        "name": "prometheus",
        "connection_config": {
            "env": {
                "PROMETHEUS_TOKEN": "secret-token-value",
                "PROMETHEUS_URL": "http://localhost:9090",
            }
        },
        "headers": {"Authorization": "Bearer abcdefghijklmnop"},
        "metadata": {"safe": "visible"},
    }

    redacted = redact_sensitive_data(payload)

    assert redacted["metadata"]["safe"] == "visible"
    assert redacted["connection_config"] == {"env": "***"}
    assert redacted["headers"] == {"Authorization": "***"}


def test_audit_risk_level_classifies_high_risk_actions() -> None:
    assert audit_risk_level("agent.publish", "agent") == "high"
    assert audit_risk_level("knowledge.update", "knowledge_base") == "medium"
    assert audit_risk_level("auth.login", "auth") == "low"


def test_latest_matching_file_returns_newest_artifact(tmp_path) -> None:
    older = tmp_path / "postgres_20260101_000000.dump"
    newer = tmp_path / "postgres_20260102_000000.dump"
    older.write_text("older", encoding="utf-8")
    newer.write_text("newer", encoding="utf-8")
    old_time = datetime(2026, 1, 1, tzinfo=UTC).timestamp()
    new_time = datetime(2026, 1, 2, tzinfo=UTC).timestamp()
    os.utime(older, (old_time, old_time))
    os.utime(newer, (new_time, new_time))

    artifact = latest_matching_file(tmp_path, ("postgres_*.dump",))

    assert artifact is not None
    assert artifact.name == newer.name


def test_deployment_check_aggregate_status() -> None:
    assert aggregate_status([DeploymentCheckItem(name="a", status="ok", message="ok")]) == "ok"
    assert aggregate_status([DeploymentCheckItem(name="a", status="warn", message="warn")]) == "warn"
    assert aggregate_status([DeploymentCheckItem(name="a", status="danger", message="danger")]) == "danger"
