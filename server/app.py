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
from .middleware import Guards
from .setup import prepare
from .tracing import TraceRequests

WEB = ROOT / "web"
PAGES = ("/", "/dashboard", "/items", "/vendors", "/users", "/change-password")
ASSETS = {
    "main.js": WEB / "dist" / "main.js",
    "styles.css": WEB / "styles.css",
    "icon.svg": WEB / "icon.svg",
}


def create_app(settings: Settings, provider: TracerProvider | None = None) -> FastAPI:
    provider = provider or TracerProvider()
    tracer = provider.get_tracer("order_management")
    with tracer.start_as_current_span("startup"):
        prepare(settings, tracer)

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
    app.state.open_db = lambda: Db(settings.data_dir / "app.db", tracer)

    app.add_middleware(Guards)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.add_middleware(TraceRequests, tracer=tracer)  # Added last, so it runs first.

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, exc.status_code, headers=exc.headers)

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
