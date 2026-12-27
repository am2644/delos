import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .catalog_utils import backfill_catalog_items
from .config import PROJECT_ROOT, get_settings
from .database import Base, SessionLocal, engine, ensure_catalog_schema, ensure_leads_schema
from .routers import (
    admin_auth,
    catalog,
    chat,
    estimate,
    leads,
    internal_catalog,
    notifications,
    settings as settings_router,
    showrooms,
    voice,
)
from .seed import seed_database

logger = logging.getLogger(__name__)

settings = get_settings()

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.using_default_admin_credentials:
        logger.warning(
            "Admin login is using the default local-dev credentials (ADMIN_USERNAME/ADMIN_PASSWORD). "
            "Set ADMIN_USERNAME, ADMIN_PASSWORD and ADMIN_SESSION_SECRET before deploying."
        )
    Base.metadata.create_all(bind=engine)
    ensure_catalog_schema(engine)
    ensure_leads_schema(engine)
    with SessionLocal() as db:
        seed_database(db)
        backfill_catalog_items(db)

    try:
        from .agent.rag.indexer import ensure_catalog_fts

        with SessionLocal() as db:
            info = ensure_catalog_fts(db)
            logger.info("SQLite FTS5 catalog index ready: %s", info)
    except Exception:  # noqa: BLE001 - retrieval falls back to LIKE search
        logger.exception("SQLite FTS5 catalog index initialization failed; using LIKE fallback")

    yield


app = FastAPI(
    title="Delos International — AI Design Concierge API",
    description=(
        "Phase 2: modular LangGraph AI agent with tool calling, English-canonical "
        "SQLite FTS5 catalog retrieval, lead scoring/labeling, admin notifications "
        "and least-privilege data access for the Delos International demo."
    ),
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat.router, prefix="/api")
app.include_router(voice.router, prefix="/api")
app.include_router(internal_catalog.router, prefix="/api")
app.include_router(catalog.router, prefix="/api")
app.include_router(showrooms.router, prefix="/api")
app.include_router(estimate.router, prefix="/api")
app.include_router(admin_auth.router, prefix="/api")
app.include_router(leads.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(settings_router.router, prefix="/api")


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "delos-concierge-api",
        "agent_mode": settings.agent_mode,
        "llm_configured": settings.llm_configured,
    }


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa(full_path: str):
    """Serve the built React SPA, with history fallback for /admin and other routes."""
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="Not Found")
    if not FRONTEND_DIST.exists():
        raise HTTPException(status_code=404, detail="Frontend build not found")
    dist_root = FRONTEND_DIST.resolve()
    if full_path:
        candidate = (dist_root / full_path).resolve()
        if candidate.is_file() and dist_root in candidate.parents:
            return FileResponse(candidate)
    return FileResponse(dist_root / "index.html")
