"""FastAPI application entry point."""

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.ai.client import AIError, sanitize_provider_error
from app.ai.registry import AIUnavailableError, AIUsageLimitError
from app.api.v1 import router as api_router
from app.core.config import settings
from app.core.exceptions import AuthenticationError, ConflictError, DomainValidationError, DuplicateError, NotFoundError
from app.db.session import engine
from app.models.base import Base
from app.research.jobs import recover_interrupted_runs
from app.services.limits import LimitExceeded

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
logger = logging.getLogger("growthos")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run safe startup work; Alembic owns the production schema."""
    if settings.environment == "production":
        logger.info("Production startup: schema is managed by Alembic migrations")
    else:
        Base.metadata.create_all(engine)
    try:
        recover_interrupted_runs()
    except Exception:
        logger.exception("Could not recover interrupted research runs at startup")
    logger.info("GrowthOS backend started on /api/v1")
    yield
    logger.info("GrowthOS backend stopped")


def create_app() -> FastAPI:
    docs_url = "/docs" if settings.docs_enabled else None
    app = FastAPI(
        title="GrowthOS API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=docs_url,
        redoc_url=docs_url and "/redoc",
        openapi_url=docs_url and "/openapi.json",
        # FastAPI >= 0.165 ships a native OpenTelemetry request pipeline that is
        # enabled by default and runs on the first request. Its OTel client calls
        # are incompatible with opentelemetry-api >= 1.46 (logger arguments became
        # keyword-only), which crashes request handling with:
        #   TypeError: get_logger() takes 1 positional argument but 3 positional
        #   arguments (and 1 keyword-only argument) were given.
        # GrowthOS logs through its own stdlib logging setup and never consumes
        # this pipeline (no OTLP endpoint/provider is configured), so it is
        # explicitly disabled rather than relying on upstream defaults.
        telemetry={
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
            "auto_configure": False,
        },
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_timing(request: Request, call_next):
        """Attach a request id, expose latency and log genuinely slow API calls."""
        request_id = uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.1f}"
        response.headers["X-Request-ID"] = request_id
        if request.url.path.startswith("/api/v1") and elapsed_ms >= 400:
            logger.warning(
                "Slow request [%s] %s %s %.0fms", request_id, request.method, request.url.path, elapsed_ms
            )
        return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.url.path.startswith("/api/v1"):
            # Authenticated product data must never be cached by a browser or proxy.
            response.headers.setdefault("Cache-Control", "no-store")
        if settings.environment == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    app.include_router(api_router, prefix="/api/v1")

    def _request_id(request: Request) -> str | None:
        return getattr(request.state, "request_id", None)

    def _error(
        request: Request,
        status_code: int,
        detail,
        *,
        headers: dict[str, str] | None = None,
        extra: dict | None = None,
    ) -> JSONResponse:
        content: dict = {"detail": detail}
        request_id = _request_id(request)
        response_headers = dict(headers or {})
        if request_id:
            content["requestId"] = request_id
            response_headers.setdefault("X-Request-ID", request_id)
        if extra:
            content.update(extra)
        return JSONResponse(status_code=status_code, content=content, headers=response_headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Keep FastAPI/Starlette HTTP errors consistent with the rest of the API."""
        return _error(request, exc.status_code, exc.detail, headers=exc.headers)

    @app.exception_handler(AuthenticationError)
    async def authentication_handler(request: Request, exc: AuthenticationError) -> JSONResponse:
        return _error(
            request,
            401,
            str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error(request, 404, str(exc))

    @app.exception_handler(DuplicateError)
    async def duplicate_handler(request: Request, exc: DuplicateError) -> JSONResponse:
        return _error(request, 409, str(exc))

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError) -> JSONResponse:
        return _error(request, 409, str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"field": list(error["loc"])[-1:], "message": error["msg"]} for error in exc.errors()]
        return _error(request, 422, errors)

    @app.exception_handler(DomainValidationError)
    async def domain_validation_handler(request: Request, exc: DomainValidationError) -> JSONResponse:
        return _error(request, 422, str(exc))

    @app.exception_handler(AIError)
    async def ai_error_handler(request: Request, exc: AIError) -> JSONResponse:
        """Return a safe AI message; provider detail stays in server logs."""
        message = str(exc)
        if isinstance(exc, (AIUnavailableError, AIUsageLimitError)) or "No AI provider is configured" in message:
            detail = message
        elif exc.status_code == 429 and message.startswith("Daily limit reached"):
            # GrowthOS's own rolling-window limiter message is user-safe.
            detail = message
        elif exc.status_code == 429:
            detail = "AI usage limit reached. Please try again later."
        else:
            detail = "The AI request could not be completed. Please try again."
        logger.warning(
            "AI request failed [%s]: %s", _request_id(request), sanitize_provider_error(message)
        )
        # 429 from the usage limiter keeps its retry semantics.
        status_code = 429 if exc.status_code == 429 else 503
        return _error(request, status_code, detail)

    @app.exception_handler(LimitExceeded)
    async def limit_handler(request: Request, exc: LimitExceeded) -> JSONResponse:
        """Friendly 429 with a retry hint instead of an internal error."""
        logger.info("Usage limit hit [%s]: %s", _request_id(request), exc)
        return _error(
            request,
            429,
            str(exc),
            headers={"Retry-After": str(exc.retry_after)},
            extra={"retryAfterSeconds": exc.retry_after},
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error [%s]", _request_id(request))
        return _error(request, 500, "Something went wrong. Please try again.")

    return app


app = create_app()
