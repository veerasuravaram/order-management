import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from starlette.exceptions import HTTPException

from server.app import create_app
from server.tracing import make_provider, send_error_logs

from .conftest import ADMIN, log_in


@pytest.fixture(autouse=True)
def keep_log_handlers():
    """Remove the log senders that a test adds to the app's shared logger."""
    logger = logging.getLogger("order_management")
    before = list(logger.handlers)
    yield
    logger.handlers = before


@pytest.fixture
def spans():
    return InMemorySpanExporter()


@pytest.fixture
def app(settings, spans):
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    app = create_app(replace(settings, enable_test_error=True), provider)

    @app.get("/api/unavailable")
    def unavailable():
        raise HTTPException(503, "Try later.")

    @app.get("/api/bad-query")
    def bad_query():
        db = app.state.open_db()
        try:
            db.execute("SELECT nope FROM items")
        finally:
            db.close()

    spans.clear()
    return app


def request_span(spans):
    return next(s for s in reversed(spans.get_finished_spans()) if s.kind.name == "SERVER")


def trace_id(span):
    return f"{span.context.trace_id:032x}"


def test_each_request_and_query_has_a_span(admin, spans):
    spans.clear()
    missing = "00000000-0000-4000-8000-000000000000"
    assert admin.get(f"/api/items/{missing}").status_code == 404
    finished = spans.get_finished_spans()
    server = request_span(spans)
    assert server.name == "GET /api/items/{item_id}"
    assert server.attributes["http.route"] == "/api/items/{item_id}"
    assert server.attributes["http.response.status_code"] == 404
    assert server.status.status_code.name == "UNSET"
    queries = [s for s in finished if s.kind.name == "CLIENT"]
    assert len(queries) == 2  # The session lookup and the item lookup.
    for query in queries:
        assert query.parent.span_id == server.context.span_id
        assert query.context.trace_id == server.context.trace_id
        assert query.attributes["db.query.text"].startswith("SELECT")
    # The ID was a query value, so no query span may hold it.
    assert missing not in str([dict(q.attributes) for q in queries])


def test_unhandled_error_has_route_and_trace_id(admin, spans, caplog):
    response = admin.post("/api/test-error")
    span = request_span(spans)
    assert response.status_code == 500
    assert response.json() == {
        "error": "Something went wrong on the server.", "trace_id": trace_id(span),
    }
    assert "Test error" not in response.text
    assert span.status.status_code.name == "ERROR"
    assert span.attributes["http.route"] == "/api/test-error"
    assert span.attributes["trace_id"] == trace_id(span)
    assert [e.attributes["exception.type"] for e in span.events] == ["RuntimeError"]
    assert "/api/test-error" in caplog.text and trace_id(span) in caplog.text


def test_a_5xx_response_is_an_error_too(client, spans, caplog):
    assert client.get("/api/unavailable").status_code == 503
    span = request_span(spans)
    assert span.status.status_code.name == "ERROR"
    assert span.attributes["http.route"] == "/api/unavailable"
    assert trace_id(span) in caplog.text


def test_a_failed_query_marks_its_span(client, spans):
    assert client.get("/api/bad-query").status_code == 500
    query = next(s for s in spans.get_finished_spans() if s.kind.name == "CLIENT")
    assert query.status.status_code.name == "ERROR"


def test_test_error_is_admin_only_and_off_by_default(app, specialist, settings):
    assert specialist.post("/api/test-error").status_code == 403
    plain = create_app(settings)
    assert log_in(plain, *ADMIN).post("/api/test-error").status_code == 404


def test_secrets_never_reach_spans_or_logs(app, spans, caplog):
    caplog.set_level(logging.DEBUG)
    session = log_in(app, *ADMIN)
    session.post("/api/auth/login", json={"username": ADMIN[0], "password": "wrong-guess-123"})
    session.post(
        "/api/auth/change-password",
        json={"current_password": ADMIN[1], "new_password": "another-password-1"},
    )
    seen = caplog.text + "".join(s.to_json() for s in spans.get_finished_spans())
    for secret in (ADMIN[1], "wrong-guess-123", "another-password-1", session.cookies["session"]):
        assert secret not in seen
    assert "scrypt$" not in seen


@pytest.mark.parametrize(
    "endpoint,warns", [("http://localhost:4318", False), ("https://otlp.example.test/otlp", True)]
)
def test_only_cloud_endpoints_warn_about_missing_headers(monkeypatch, caplog, endpoint, warns):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", endpoint)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_HEADERS", raising=False)
    make_provider().shutdown()
    assert ("HEADERS is not set" in caplog.text) is warns


@pytest.mark.parametrize(
    "endpoint,headers",
    [
        ("", ""),
        ("not a url", ""),
        ("https://otlp.example.test/otlp", "Authorization Basic SECRETTOKEN"),
        ("http://127.0.0.1:9", "Authorization=Basic%20SECRETTOKEN"),
    ],
)
def test_app_runs_with_missing_or_bad_settings(settings, monkeypatch, caplog, endpoint, headers):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", endpoint)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", headers)
    caplog.set_level(logging.DEBUG)
    provider = make_provider()
    app = create_app(settings, provider)
    assert TestClient(app, base_url="http://localhost").get("/").status_code == 200
    log_in(app, *ADMIN)
    assert "SECRETTOKEN" not in caplog.text


def test_an_error_log_is_sent_with_its_route_and_trace(admin, spans, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    sent = InMemoryLogRecordExporter()
    provider = send_error_logs(sent)
    admin.get("/api/items/not-a-guid")  # A mistake by the caller, so no error log.
    logging.getLogger("uvicorn.error").error("another library")
    assert admin.post("/api/test-error").status_code == 500
    provider.force_flush()

    [data] = sent.get_finished_logs()
    record = data.log_record
    assert data.resource.attributes["deployment.environment.name"] == "production"
    attributes = dict(record.attributes)
    stack = attributes.pop("exception.stacktrace").splitlines()
    assert stack[-3].startswith('File "server/app.py", line ') and stack[-3].endswith("in test_error")
    assert stack[-1] == "RuntimeError"
    assert not any("site-packages" in line for line in stack)
    assert attributes == {
        "http.request.method": "POST",
        "http.route": "/api/test-error",
        "http.response.status_code": 500,
        "error.type": "RuntimeError",
    }
    assert f"{record.trace_id:032x}" == trace_id(request_span(spans))


@pytest.mark.parametrize("value,label", [(None, "local"), ("production", "production")])
def test_traces_say_which_copy_they_are_from(monkeypatch, value, label):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    if value:
        monkeypatch.setenv("APP_ENV", value)
    assert make_provider().resource.attributes["deployment.environment.name"] == label


def test_an_error_log_never_holds_the_exception_message(app, admin, caplog):
    sent = InMemoryLogRecordExporter()
    provider = send_error_logs(sent)

    @app.get("/api/crash")
    def crash(name: str):
        raise ValueError(f"No such customer: {name}")

    assert admin.get("/api/crash", params={"name": "Jo Private"}).status_code == 500
    provider.force_flush()
    [data] = sent.get_finished_logs()
    assert data.log_record.attributes["error.type"] == "ValueError"
    assert "Jo Private" not in data.to_json()
    assert "Jo Private" not in "".join(r.getMessage() for r in caplog.records if r.name == "order_management")
