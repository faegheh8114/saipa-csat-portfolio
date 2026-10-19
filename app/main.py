import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import SECRET_KEY, DEFAULT_SECRET_KEY, DISABLE_API_DOCS
from .database import Base, engine, SessionLocal
from . import config, seed, i18n
from .routers import (
    auth_router, customers, survey_router, followup_router, actions_router,
    comparison_router, import_router, export_router, dashboard_router, reports_router, admin_router,
    contact_center_router, quarterly_kpi_router, quarterly_kpi_dashboard_router,
    cross_source_analysis_router, i18n_router,
)

logger = logging.getLogger("saipa_csat")

# Off by default — /docs, /redoc and /openapi.json stay enabled exactly as
# before everywhere this env var isn't set (local dev, the existing
# dashboard-managed service). Only the demo deployment sets
# DISABLE_API_DOCS, to keep its full route/model schema from being publicly
# browsable without authentication.
app = FastAPI(
    title="سامانه رضایت مشتری - سایپا مشایخ DEMO-0001",
    docs_url=None if DISABLE_API_DOCS else "/docs",
    redoc_url=None if DISABLE_API_DOCS else "/redoc",
    openapi_url=None if DISABLE_API_DOCS else "/openapi.json",
)

if SECRET_KEY == DEFAULT_SECRET_KEY:
    # A known, hardcoded secret lets anyone forge a signed session cookie
    # (e.g. {"user_id": <admin id>}) and log in as any user without a
    # password. This is fine for local/demo use but must never ship as-is.
    logger.warning(
        "SECRET_KEY is not set — using the default development secret. "
        "Session cookies can be forged. Set SECRET_KEY (or CSAT_SECRET_KEY) before any real deployment."
    )

@app.middleware("http")
async def _resolve_language_middleware(request: Request, call_next):
    """Resolves the active Demo language once per request from the existing
    session (key "lang", additive — never touches the "user_id" session key
    auth.py already uses) and stores it on request.state so every template
    (which already receives `request` in its context) can read
    request.state.lang/request.state.dir without any router passing it
    explicitly. Defaults to English when no language has been chosen yet."""
    lang = i18n.resolve_language(request.session.get("lang"))
    request.state.lang = lang
    request.state.dir = "rtl" if lang == "fa" else "ltr"
    return await call_next(request)


# Starlette's Starlette.add_middleware() inserts each new middleware at the
# *front* of the internal list, and the stack is then built by wrapping
# outward from that list — so the middleware added LAST ends up OUTERMOST
# and runs first on every request. SessionMiddleware must therefore be
# added after the language middleware above, so it initializes
# request.session before _resolve_language_middleware ever reads it.
app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie="csat_session",
    same_site="lax",
)

# Absolute path (not "app/static") so static files still resolve correctly
# if the process is ever started from a different working directory (a
# desktop shortcut, a scheduled task, etc.) — matches the same
# Path(__file__)-based pattern already used for UPLOAD_DIR in importer.py.
_STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

app.include_router(auth_router.router)
app.include_router(dashboard_router.router)
app.include_router(customers.router)
app.include_router(survey_router.router)
app.include_router(followup_router.router)
app.include_router(actions_router.router)
app.include_router(comparison_router.router)
app.include_router(import_router.router)
app.include_router(export_router.router)
app.include_router(reports_router.router)
app.include_router(admin_router.router)
app.include_router(contact_center_router.router)
app.include_router(quarterly_kpi_router.router)
app.include_router(quarterly_kpi_dashboard_router.router)
app.include_router(cross_source_analysis_router.router)
app.include_router(i18n_router.router)


def _apply_lightweight_migrations():
    """No Alembic in this project — for the handful of additive, nullable
    columns introduced after the initial schema, add them to an existing
    database file in place instead of requiring a fresh database. Safe to
    run on every startup: it only ever adds a missing column, never touches
    existing data."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "surveys" not in inspector.get_table_names():
        return  # fresh database — create_all() will create the column already
    existing_columns = {c["name"] for c in inspector.get_columns("surveys")}
    if "promised_delivery_datetime" not in existing_columns:
        # SQLite accepts "DATETIME" as a loose type-affinity name; PostgreSQL
        # does not and requires the standard "TIMESTAMP" keyword instead.
        col_type = "DATETIME" if engine.dialect.name == "sqlite" else "TIMESTAMP"
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE surveys ADD COLUMN promised_delivery_datetime {col_type}"))

    if "contact_records" in inspector.get_table_names():
        contact_columns = {c["name"] for c in inspector.get_columns("contact_records")}
        if "followup_explanation" not in contact_columns:
            # "TEXT" is valid, unqualified in both SQLite and PostgreSQL.
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE contact_records ADD COLUMN followup_explanation TEXT"))


@app.on_event("startup")
def on_startup():
    # First, before touching the database: on Render, refuse to start with
    # DEMO_MODE off or a missing/default SECRET_KEY (see app/config.py). A
    # no-op when RENDER is not set.
    config.validate_deployment_settings()
    _apply_lightweight_migrations()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed.run_seed(db)
    finally:
        db.close()
