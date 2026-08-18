"""FastAPI entry point for the RPTM Spoolman Helper."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import router
import app.services.release110_patch  # noqa: F401 - registers 1.1.0 runtime hooks
from app.core.config import settings
from app.core.ingress import HomeAssistantIngressMiddleware
from app.core.i18n import get_catalog, resolve_language
from app.core.logging import configure_logging
from app.services.status_service import health_payload, version_payload

configure_logging()
LOGGER = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent

@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    LOGGER.info(
        "RPTM Spoolman Helper %s gestartet; Datenpfad: %s",
        settings.version,
        settings.data_dir,
    )
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(HomeAssistantIngressMiddleware, slug=settings.slug)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
app.include_router(router, prefix="/api")


def _render_index(request: Request) -> HTMLResponse:
    """Render the single-page Helper for normal and QR deep-link routes."""
    ingress_path = str(getattr(request.state, "ingress_path", "")).rstrip("/")
    language = resolve_language(request.query_params.get("lang"))
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.app_name,
            "version": settings.version,
            "api_base": f"{ingress_path}/api",
            "static_base": f"{ingress_path}/static",
            "language": language,
            "i18n_catalog": get_catalog(language),
            "i18n_meta": {
                "language": language,
                "default_language": settings.default_language,
                "fallback_language": settings.fallback_language,
                "supported_languages": settings.supported_languages,
            },
        },
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index(request: Request) -> HTMLResponse:
    return _render_index(request)


@app.get("/s/{spool_id}", response_class=HTMLResponse, include_in_schema=False)
async def short_spool_link(request: Request, spool_id: int) -> HTMLResponse:
    """Legacy compact QR target; JS opens the spool directly from the path."""
    return _render_index(request)


@app.get("/rptm_sm-helper/s/{spool_id}", response_class=HTMLResponse, include_in_schema=False)
async def branded_short_spool_link(request: Request, spool_id: int) -> HTMLResponse:
    """Stable branded QR target, independent from the Home Assistant app slug."""
    return _render_index(request)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return health_payload()


@app.get("/version", tags=["system"])
async def version() -> dict[str, str]:
    return version_payload()
