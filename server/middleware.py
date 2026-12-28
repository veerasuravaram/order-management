"""Request guards that apply to every route."""

from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 3 * 1024 * 1024  # Leaves room for a 2 MB image plus form overhead.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' blob:; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


class Guards:
    """Reject cross-site writes and oversized bodies; add security headers."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        is_api = scope["path"].startswith("/api/")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    out[name] = value
                if is_api:
                    out["Cache-Control"] = "no-store"
            await send(message)

        origin = headers.get("origin")
        if (
            scope["method"] not in SAFE_METHODS
            and origin
            and urlsplit(origin).netloc != headers.get("host")
        ):
            response = JSONResponse({"error": "Cross-site request blocked."}, 403)
            return await response(scope, receive, send_with_headers)

        length = headers.get("content-length", "0")
        if length.isdigit() and int(length) > MAX_BODY:
            response = JSONResponse({"error": "The request is too large."}, 413)
            return await response(scope, receive, send_with_headers)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY:
                raise HTTPException(413, "The request is too large.")
            return message

        await self.app(scope, limited_receive, send_with_headers)
