"""OpenTelemetry: a span per request and per query, sent to Grafana Cloud."""

import logging
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode
from starlette.responses import JSONResponse

from .middleware import SECURITY_HEADERS

log = logging.getLogger("order_management")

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


class TraceRequests:
    """One span per request. Turns unhandled errors into a 500 with a trace ID."""

    def __init__(self, app, tracer: trace.Tracer):
        self.app = app
        self.tracer = tracer

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/static/"):
            return await self.app(scope, receive, send)
        method = scope["method"]
        status = None

        async def watch(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        with self.tracer.start_as_current_span(
            method,
            kind=SpanKind.SERVER,
            attributes={"http.request.method": method},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            trace_id = trace.format_trace_id(span.get_span_context().trace_id)
            error = None
            started = False
            try:
                await self.app(scope, receive, watch)
            except Exception as caught:
                error = caught
                started = status is not None
                span.record_exception(caught)
                span.set_attribute("error.type", type(caught).__qualname__)
                status = 500

            # The template, such as /api/items/{item_id}, groups similar requests.
            route = getattr(scope.get("route"), "path", None) or "unmatched"
            span.update_name(f"{method} {route}")
            span.set_attribute("http.route", route)
            if status is not None:
                span.set_attribute("http.response.status_code", status)
            if status is not None and status >= 500:
                span.set_attribute("trace_id", trace_id)
                if error is None:
                    span.set_attribute("error.type", str(status))
                span.set_status(Status(StatusCode.ERROR, f"{status} on {method} {route}"))
                log.error(
                    "%s on %s %s trace_id=%s", status, method, route, trace_id, exc_info=error
                )
            if error is None:
                return
            if started:
                raise error  # Too late for a clean response: drop the connection.
            body = {"error": "Something went wrong on the server.", "trace_id": trace_id}
            headers = {**SECURITY_HEADERS, "Cache-Control": "no-store"}
            await JSONResponse(body, 500, headers=headers)(scope, receive, send)
