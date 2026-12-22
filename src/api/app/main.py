from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from app.auth.jwt import close_async_client
from app.config import settings
from app.db.session import engine
from app.routers import brands, cigars, factories, health, lounges, me, vitolas


# Rate limiter: per-user (keyed by user ID from JWT) with fallback to IP
def _rate_limit_key(request: Request) -> str:
    # Try to get user ID from request state (set by auth middleware)
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    # Fallback to IP for unauthenticated endpoints
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(key_func=_rate_limit_key, default_limits=["600/minute", "60/minute:write"])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    yield
    await engine.dispose()
    await close_async_client()


def create_app() -> FastAPI:
    app = FastAPI(
        title="CigarLog API",
        version="0.1.0",
        debug=settings.DEBUG,
        lifespan=lifespan,
    )

    # Rate limiting
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # Request body size limit middleware
    @app.middleware("http")
    async def request_size_limit(request: Request, call_next):
        # Check Content-Length header
        content_length = request.headers.get("content-length")
        if content_length:
            length = int(content_length)
            # Different limits for different endpoints
            if request.url.path.startswith("/v1/imports") or request.url.path.startswith("/v1/admin/catalog-imports"):
                max_size = 10 * 1024 * 1024  # 10MB for imports
            else:
                max_size = 256 * 1024  # 256KB default
            if length > max_size:
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Request body too large (max {max_size} bytes)"},
                )

        response: Response = await call_next(request)
        return response

    # Security headers middleware
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response: Response = await call_next(request)

        # HSTS (only in production)
        if settings.APP_ENV == "prod":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"

        # Content-Security-Policy
        csp = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "connect-src 'self' https:; "
            "frame-ancestors 'none'; "
            "form-action 'self'; "
            "base-uri 'self'"
        )
        response.headers["Content-Security-Policy"] = csp

        # Other security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-Match"],
    )

    app.include_router(health.router)
    app.include_router(me.router)
    app.include_router(lounges.router)
    app.include_router(brands.router)
    app.include_router(factories.router)
    app.include_router(vitolas.router)
    app.include_router(cigars.router)

    return app


app = create_app()