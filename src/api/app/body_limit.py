"""Request body size limit.

Plain ASGI rather than @app.middleware("http"): Content-Length is optional
(chunked requests have none), so the bytes must be counted as they arrive.
FastAPI reads the body before it checks the token, so without this an
anonymous client could fill the process's memory.
"""
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_IMPORT_PREFIXES = ("/v1/imports", "/v1/admin/catalog-imports")


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int, max_import_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.max_import_bytes = max_import_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self.max_import_bytes if scope["path"].startswith(_IMPORT_PREFIXES) else self.max_bytes
        detail = f"Request body too large (max {limit} bytes)"

        # Refuse a declared oversize body without reading any of it.
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdecimal() and int(declared) > limit:
            await JSONResponse({"detail": detail}, status_code=413)(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                # Raised where the app reads the body; its exception handler sends the 413.
                raise HTTPException(status_code=413, detail=detail)
            return message

        await self.app(scope, limited_receive, send)
