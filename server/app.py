"""Builds the web app: API routes, pages and error responses."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from opentelemetry.sdk.trace import TracerProvider
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, dashboard, items, users, vendors
from .config import ROOT, Settings
from .db import Db
from .deps import admin_only
from .middleware import SECURITY_HEADERS, Guards
from .setup import prepare
from .tracing import report_error, trace_requests

WEB = ROOT / "web"
PAGES = ("/", "/dashboard", "/items", "/vendors", "/users", "/change-password")
ASSETS = {
    "main.js": WEB / "dist" / "main.js",
    "styles.css": WEB / "styles.css",
    "icon.svg": WEB / "icon.svg",
}


def create_app(settings: Settings, provider: TracerProvider | None = None) -> FastAPI:
    provider = provider or TracerProvider()
    # Groups the setup queries into one trace.
    with provider.get_tracer("order_management").start_as_current_span("startup"):
        prepare(settings, provider)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        provider.shutdown()  # Sends the last traces before the app stops.

    app = FastAPI(
        title="Order Management Utility",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.open_db = lambda: Db(settings.data_dir / "app.db", provider)

    app.add_middleware(Guards)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    trace_requests(app, provider)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        body = {"error": exc.detail}
        if exc.status_code >= 500:
            body["trace_id"] = report_error(request, exc.status_code, exc)
        return JSONResponse(body, exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception):
        # The add-on has already put the exception on the span.
        body = {
            "error": "Something went wrong on the server.",
            "trace_id": report_error(request, 500, exc),
        }
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store"}
        return JSONResponse(body, 500, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Never echo the input: it may hold a password.
        fields = {}
        for error in exc.errors():
            name = str(error["loc"][-1]) if error["loc"] else "body"
            fields.setdefault(name, error["msg"].removeprefix("Value error, "))
        message = "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in fields.items())
        return JSONResponse({"error": message, "fields": fields}, 422)

    for module in (auth, vendors, items, users, dashboard):
        app.include_router(module.router)

    if settings.enable_test_error:

        @app.post("/api/test-error", dependencies=[Depends(admin_only)])
        def test_error():
            raise RuntimeError("Test error requested by an admin")

    async def page():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    for path in PAGES:
        app.add_api_route(path, page, methods=["GET"])

    @app.get("/static/{name}")
    async def asset(name: str):
        if name not in ASSETS or not ASSETS[name].is_file():
            raise HTTPException(404, "Not found.")
        return FileResponse(ASSETS[name], headers={"Cache-Control": "no-cache"})

    return app
