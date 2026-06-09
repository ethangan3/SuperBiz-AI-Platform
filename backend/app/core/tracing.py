from __future__ import annotations

from contextlib import nullcontext
import logging
from typing import Any

from backend.app.core.config import Settings
from backend.app.core.redaction import redact_sensitive_data

logger = logging.getLogger("backend.tracing")


def configure_tracing(app, settings: Settings) -> None:
    """Configure optional OpenTelemetry tracing for FastAPI."""
    if not settings.otel_enabled:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import TraceIdRatioBased
    except Exception as exc:
        logger.warning("OpenTelemetry is enabled but dependencies are unavailable: %s", exc)
        return

    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(
        resource=resource,
        sampler=TraceIdRatioBased(settings.otel_sample_ratio),
    )
    if settings.otel_exporter_otlp_endpoint:
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
        )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider)
    logger.info("OpenTelemetry tracing configured service=%s", settings.otel_service_name)


def start_span(name: str, attributes: dict[str, Any] | None = None):
    """Start an optional span and safely redact attributes."""
    try:
        from opentelemetry import trace
    except Exception:
        return nullcontext()

    tracer = trace.get_tracer("backend.app")
    if attributes:
        safe_attributes = flatten_span_attributes(redact_sensitive_data(attributes))
        return tracer.start_as_current_span(name, attributes=safe_attributes)
    return tracer.start_as_current_span(name)


def flatten_span_attributes(attributes: dict[str, Any], prefix: str = "") -> dict[str, str | int | float | bool]:
    """Flatten nested values into OpenTelemetry-compatible primitive attributes."""
    flattened: dict[str, str | int | float | bool] = {}
    for key, value in attributes.items():
        attribute_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            flattened.update(flatten_span_attributes(value, attribute_key))
        elif isinstance(value, (str, int, float, bool)):
            flattened[attribute_key] = value
        elif value is not None:
            flattened[attribute_key] = str(value)
    return flattened
