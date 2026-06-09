from backend.app.services.observability.alertmanager import build_alert_params
from backend.app.services.observability.common import standard_result
from backend.app.services.observability.loki import build_logql
from backend.app.services.observability.prometheus import build_promql, extract_values


def test_standard_result_contract() -> None:
    result = standard_result(source="prometheus", severity="warning", summary="cpu high", raw={"ok": True})

    assert result["source"] == "prometheus"
    assert result["severity"] == "warning"
    assert result["summary"] == "cpu high"
    assert "timestamp" in result
    assert result["raw"] == {"ok": True}


def test_prometheus_promql_includes_service_scope() -> None:
    query = build_promql(
        "p95_latency_ms",
        service_name="payment-api",
        cluster="prod-cn",
        namespace="checkout",
    )

    assert query.startswith("p95_latency_ms")
    assert 'cluster="prod-cn"' in query
    assert 'namespace="checkout"' in query
    assert 'service="payment-api"' in query


def test_prometheus_extract_values_from_vector_and_matrix() -> None:
    payload = {
        "data": {
            "result": [
                {"value": [1, "2.5"]},
                {"values": [[2, "3.5"], [3, "4.5"]]},
            ]
        }
    }

    assert extract_values(payload) == [2.5, 3.5, 4.5]


def test_loki_logql_includes_filters() -> None:
    query = build_logql(
        service_name="payment-api",
        cluster="prod-cn",
        namespace="checkout",
        keyword="timeout",
        level="ERROR",
    )

    assert 'cluster="prod-cn"' in query
    assert 'namespace="checkout"' in query
    assert 'service="payment-api"' in query
    assert '|= "ERROR"' in query
    assert '|= "timeout"' in query


def test_alertmanager_filters_include_scope() -> None:
    params = build_alert_params(
        service_name="payment-api",
        alert_name="CPUHigh",
        cluster="prod-cn",
        namespace="checkout",
        active=True,
    )

    assert ("filter", "alertname=CPUHigh") in params
    assert ("filter", "service=payment-api") in params
    assert ("filter", "cluster=prod-cn") in params
    assert ("filter", "namespace=checkout") in params
    assert ("active", "true") in params
