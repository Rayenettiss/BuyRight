import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.db import engine
from app.core.embedding import get_embedder
from app.core.errors import AppError
from app.core.migration_check import check_database_is_current
from app.routers import (
    auth,
    catalog,
    financial,
    health,
    jobs,
    notifications,
    oauth,
    offers,
    onboarding,
    preferences,
    products,
    search,
    search_history,
    setup,
    wallet,
    wishlist,
)

# uvicorn only configures its own loggers: without this, our INFO logs (such as
# the development reset link) would be dropped. Scoped to "app" so libraries stay quiet.
_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    _app_logger.addHandler(_handler)
_app_logger.setLevel(logging.INFO)

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    check_database_is_current(engine)
    # Load the embedding model now, off the startup path, so the first scan or
    # product list does not wait for it (get_embedder never raises).
    threading.Thread(target=get_embedder, name="warm-embedder", daemon=True).start()
    yield


app = FastAPI(title="BuyRight API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_origin_regex=(
        r"http://(localhost|127\.0\.0\.1):\d+"
        if settings.environment == "development"
        else None
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include health router
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(oauth.router)
app.include_router(catalog.router)
app.include_router(products.router)
app.include_router(offers.router)
app.include_router(search.router)
app.include_router(search_history.router)
app.include_router(wishlist.router)
app.include_router(notifications.router)
app.include_router(preferences.router)
app.include_router(onboarding.router)
app.include_router(setup.router, prefix="/api/v1")
app.include_router(financial.router)
app.include_router(wallet.router)
app.include_router(jobs.router, prefix="/api/v1")


def _error_body(code: str, message: str, field: str | None = None) -> dict:
    error: dict = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    return {"error": error}


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc.code, exc.message, exc.field),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    first = exc.errors()[0]
    # loc is ("body", "<field>", ...) for body fields
    path = [str(p) for p in first["loc"] if p not in ("body", "query", "path")]
    return JSONResponse(
        status_code=422,
        content=_error_body("VALIDATION_ERROR", first["msg"], ".".join(path) or None),
    )
