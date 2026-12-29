"""OpenTelemetry setup.

Official add-ons create the spans: FastAPI's makes one per request, and
SQLite's (see db.py) makes one per query. The logging add-on sends the app's own
error lines. This file only configures them.
"""

import logging
import os
import traceback
from pathlib import Path

from fastapi import FastAPI, Request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging.handler import LoggingHandler
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from .config import ROOT

log = logging.getLogger("order_management")

# Use the current standard attribute names, such as http.request.method.
os.environ.setdefault("OTEL_SEMCONV_STABILITY_OPT_IN", "http,database")

# This library logger prints a mistyped header in full, token included.
logging.getLogger("opentelemetry.util.re").disabled = True


def make_resource() -> Resource:
    """Say which app and which copy of it (production or local) the data is from."""
    return Resource.create(
        {
            "service.name": os.environ.get("OTEL_SERVICE_NAME") or "order-management",
            "deployment.environment.name": os.environ.get("APP_ENV") or "local",
        }
    )


def make_provider() -> TracerProvider:
    """Trace always, but send data only when the OTEL settings are usable."""
    provider = TracerProvider(resource=make_resource())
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
        send_error_logs(OTLPLogExporter(timeout=5))
        log.info("Sending traces and error logs to the configured OTLP endpoint.")
    return provider


def send_error_logs(exporter) -> LoggerProvider:
    """Send this app's own error lines. Other libraries' logs stay on this computer."""
    # The provider sends what is left when the program exits.
    provider = LoggerProvider(resource=make_resource())
    provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
    log.addHandler(LoggingHandler(level=logging.ERROR, logger_provider=provider))
    return provider


def trace_requests(app: FastAPI, provider: TracerProvider) -> None:
    """Let the FastAPI add-on create one span per request."""
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls="/static/",
        exclude_spans=["receive", "send"],  # Skip extra spans for each network message.
    )


def own_frames(exc: Exception) -> str:
    """List where the error passed through this app's code, with the failing line last.

    Grafana cuts long stack traces off before the failing line, so library code is left
    out. The exception's message is left out too: it could hold someone's data.
    """
    lines = []
    for frame in traceback.extract_tb(exc.__traceback__):
        path = Path(frame.filename)
        if path.is_relative_to(ROOT / "server"):
            name = path.relative_to(ROOT).as_posix()
            lines.append(f'File "{name}", line {frame.lineno}, in {frame.name}\n    {frame.line}')
    return "\n".join([*lines, type(exc).__name__])


def report_error(request: Request, status: int, exc: Exception) -> str:
    """Log a 5xx with its route and trace ID, and return the trace ID.

    Only the exception's type is logged: its message could hold someone's data.
    """
    span = trace.get_current_span()
    trace_id = trace.format_trace_id(span.get_span_context().trace_id)
    span.set_attribute("trace_id", trace_id)
    route = getattr(request.scope.get("route"), "path", None) or "unmatched"
    log.error(
        "%s on %s %s trace_id=%s", status, request.method, route, trace_id,
        extra={
            "http.request.method": request.method,
            "http.route": route,
            "http.response.status_code": status,
            "error.type": type(exc).__name__,
            "exception.stacktrace": own_frames(exc),
        },
    )
    return trace_id
