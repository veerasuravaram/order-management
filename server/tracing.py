"""OpenTelemetry setup.

Official add-ons create the spans: FastAPI's makes one per request, and
SQLite's (see db.py) makes one per query. This file only configures them.
"""

import logging
import os

from fastapi import FastAPI, Request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = logging.getLogger("order_management")

# Use the current standard attribute names, such as http.request.method.
os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "http,database")

# This library logger prints a mistyped header in full, token included.
logging.getLogger("opentelemetry.util.re").disabled = True


def make_provider() -> TracerProvider:
    """Trace always, but send traces only when the OTEL settings are usable."""
    name = os.environ.get("OTEL_SERVICE_NAME") or "order-management"
    provider = TracerProvider(resource=Resource.create({"service.name": name}))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    headers = os.environ.get("OTEL_EXPORTER_OTLP_HEADERS", "").strip()
    if not endpoint:
        log.warning("Tracing isn't sent anywhere: OTEL_EXPORTER_OTLP_ENDPOINT is not set.")
    elif not endpoint.startswith(("http://", "https://")):
        log.warning("Tracing is off: OTEL_EXPORTER_OTLP_ENDPOINT must start with http:// or https://.")
    elif not all("=" in part for part in headers.split(",") if part.strip()):
        log.warning(
            "Tracing is off: OTEL_EXPORTER_OTLP_HEADERS must look like Authorization=Basic%20..."
        )
    else:
        if not headers and endpoint.startswith("https://"):  # A local Grafana needs none.
            log.warning("OTEL_EXPORTER_OTLP_HEADERS is not set. Grafana Cloud will refuse traces.")
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=5)))
        log.info("Sending traces to the configured OTLP endpoint.")
    return provider


def trace_requests(app: FastAPI, provider: TracerProvider) -> None:
    """Let the FastAPI add-on create one span per request."""
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls="/static/",
        exclude_spans=["receive", "send"],  # Skip extra spans for each network message.
    )


def report_error(request: Request, status: int) -> str:
    """Log a 5xx with its route and trace ID, and return the trace ID."""
    span = trace.get_current_span()
    trace_id = trace.format_trace_id(span.get_span_context().trace_id)
    span.set_attribute("trace_id", trace_id)
    route = getattr(request.scope.get("route"), "path", None) or "unmatched"
    log.error("%s on %s %s trace_id=%s", status, request.method, route, trace_id)
    return trace_id
