import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler as fastapi_http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from slowapi.errors import RateLimitExceeded
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api.limiter import RATE_LIMIT_DETAIL, enforce_default_rate_limit, limiter
from src.api.middleware import INTERNAL_ERROR_DETAIL, REQUEST_ID_HEADER, RequestContextMiddleware
from src.api.response_cache import ResponseCacheMiddleware
from src.core.device import DEVICE_KEY_HEADER
from src.core.mutations import IDEMPOTENCY_KEY_HEADER, IDEMPOTENT_REPLAY_HEADER
from src.api.routers import admin_router, router
from src.api.routers_assistant import assistant_router
from src.api.routers_client_errors import client_errors_router
from src.api.routers_data import router as data_router
from src.api.routers_fundamentals import fundamentals_router
from src.api.routers_macro import macro_router
from src.api.routers_market import market_router
from src.api.routers_me import me_router
from src.api.routers_news import news_router
from src.api.routers_sectors import sectors_router
from src.api.routers_stats import stats_router
from src.api.routers_technical import technical_router
from src.core.config import settings
from src.core.logging import setup_logging
from src.core.shared_store import shared_store
from src.core.version import get_version
from src.db.session import dispose_engine
from src.services import market_calendar_service

logger = structlog.get_logger(__name__)

DATABASE_BUSY_DETAIL = "Sunucu şu an yoğun. Lütfen birkaç saniye sonra tekrar deneyin."
_QUERY_CANCELED = "57014"  # PostgreSQL: statement timeout
_INVALID_CHARACTER = "22021"  # PostgreSQL: a NUL ("%00") in a parameter

# Default Starlette/FastAPI error phrases -> Turkish (custom details are kept as-is).
_DEFAULT_DETAIL_TR = {
    "Not Found": "Kaynak bulunamadı.",
    "Method Not Allowed": "Bu HTTP metodu desteklenmiyor.",
    "Unauthorized": "Kimlik doğrulaması gerekli.",
    "Forbidden": "Bu işlem için yetkiniz yok.",
    "Bad Request": "Geçersiz istek.",
    "Internal Server Error": INTERNAL_ERROR_DETAIL,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    logger.info(
        "api_startup", version=get_version(), environment=settings.app_env, shared_store=shared_store.enabled
    )
    if settings.app_replicas > 1 and not shared_store.enabled:
        logger.warning(
            "api_replicas_without_shared_store",
            replicas=settings.app_replicas,
            hint="Rate limits, assistant quota and the KAP gate multiply per replica. Set REDIS_URL (docs/olcekleme.md).",
        )
    # Workers are NOT started here.
    # They run in a dedicated worker process via: python -m src.workers.run_workers
    # See docker-compose.yml 'worker' service.
    calendar_stop = asyncio.Event()
    calendar_task = (
        asyncio.create_task(market_calendar_service.refresh_loop(calendar_stop), name="market_calendar")
        if settings.market_calendar_enabled and settings.app_env != "test"
        else None
    )
    yield
    calendar_stop.set()
    if calendar_task is not None:
        await calendar_task
    # Graceful shutdown: background fundamentals tasks + TradingView chart WS + shared HTTP client + DB connection pool
    from src.adapters.tradingview_chart import close_chart_client
    from src.adapters.utils import close_http_client
    from src.services.fundamentals_service import cancel_background_tasks

    await cancel_background_tasks()
    close_chart_client("api_shutdown")
    await close_http_client()
    await shared_store.close()
    await dispose_engine()


app = FastAPI(
    title="Hisse Analizi Dashboard",
    description="BIST Hisse Analizi Dashboard — teknik/temel analiz, makro veri, tarama ve bildirim sistemi",
    version=get_version(),
    lifespan=lifespan,
    dependencies=[Depends(enforce_default_rate_limit)],
)

app.state.limiter = limiter


def _retry_after_seconds(request: Request) -> int | None:
    """Seconds until the exhausted rate-limit window resets (slowapi bookkeeping)."""
    current = getattr(request.state, "view_rate_limit", None)
    if not current:
        return None
    try:
        reset_at, _remaining = limiter.limiter.get_window_stats(current[0], *current[1])
    except Exception:
        return None
    return max(1, int(reset_at - time.time()) + 1)


async def rate_limit_exceeded_handler(request: Request, exc: Exception) -> JSONResponse:
    headers: dict[str, str] = {}
    retry_after = _retry_after_seconds(request)
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    logger.info("rate_limit_exceeded", path=request.url.path, limit=str(getattr(exc, "detail", "")))
    return JSONResponse({"detail": RATE_LIMIT_DETAIL}, status_code=429, headers=headers)


async def http_exception_handler(request: Request, exc: Exception) -> Response:
    """FastAPI's default handler, with the stock English phrases translated."""
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover - registration guarantees it
        raise exc
    detail: Any = exc.detail
    if isinstance(detail, str) and detail in _DEFAULT_DETAIL_TR:
        exc = StarletteHTTPException(exc.status_code, detail=_DEFAULT_DETAIL_TR[detail], headers=exc.headers)
    return await fastapi_http_exception_handler(request, exc)


async def validation_error_handler(request: Request, exc: Exception) -> Response:
    """FastAPI's 422 without the rejected value: a NaN or half an emoji in it cannot be written
    back as JSON and would turn the answer into a 500."""
    if not isinstance(exc, RequestValidationError):  # pragma: no cover - registration guarantees it
        raise exc
    detail = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    # json.dumps escapes non-ASCII: ``loc`` can hold a key from the body.
    return Response(json.dumps({"detail": detail}), status_code=422, media_type="application/json")


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Safety net (RequestContextMiddleware normally converts errors first)."""
    logger.error("unhandled_exception", path=request.url.path, exc_info=exc)
    request_id = getattr(request.state, "request_id", None)
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse({"detail": INTERNAL_ERROR_DETAIL}, status_code=500, headers=headers)


async def database_busy_handler(request: Request, exc: Exception) -> JSONResponse:
    """No free connection within DB_POOL_TIMEOUT_SECONDS, or a statement over DB_STATEMENT_TIMEOUT_MS:
    a short 503 the client may retry, instead of a 500. Text PostgreSQL cannot hold is the client's 400."""
    if isinstance(exc, DBAPIError):
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate == _INVALID_CHARACTER:
            return JSONResponse({"detail": _DEFAULT_DETAIL_TR["Bad Request"]}, status_code=400)
        if sqlstate != _QUERY_CANCELED:
            raise exc
    logger.warning("database_busy", path=request.url.path, error=type(exc).__name__)
    return JSONResponse(
        {"detail": DATABASE_BUSY_DETAIL, "code": "database_busy"}, status_code=503, headers={"Retry-After": "5"}
    )


app.add_exception_handler(PoolTimeoutError, database_busy_handler)
app.add_exception_handler(DBAPIError, database_busy_handler)
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

# Middleware order: the last added is the outermost. CORS wraps the request context
# middleware so that even the generic 500 response carries CORS headers. The response
# cache is innermost: cached answers are logged and get their own X-Request-ID.
app.add_middleware(ResponseCacheMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Admin-Key", REQUEST_ID_HEADER, IDEMPOTENCY_KEY_HEADER, DEVICE_KEY_HEADER],
    expose_headers=[
        REQUEST_ID_HEADER,
        IDEMPOTENT_REPLAY_HEADER,
        "X-Idempotent-Replay",
        "Retry-After",
        "X-Total-Count",
        "X-Data-Meta",
        "X-Data-Source",
        "X-Data-Served-From",
        "X-Data-Stale",
        "X-Data-As-Of",
        "X-Data-Delay-Seconds",
    ],
)

# API routers
app.include_router(router)
app.include_router(admin_router)
app.include_router(technical_router)
app.include_router(fundamentals_router)
app.include_router(macro_router)
app.include_router(market_router)
app.include_router(news_router)
app.include_router(data_router)
app.include_router(sectors_router)
app.include_router(assistant_router)
app.include_router(me_router)
app.include_router(stats_router)
app.include_router(client_errors_router)


@app.get("/", include_in_schema=False)
async def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/docs")
