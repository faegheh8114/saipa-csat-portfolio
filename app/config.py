"""Centralized environment configuration.

Single place that reads a `.env` file (if present) and resolves the two
settings that must change between environments: the database URL and the
session-signing secret. Everything else in the app should import from here
instead of calling os.environ.get() directly, so there is one source of
truth for how configuration is loaded.

Precedence for each setting: the plain name (DATABASE_URL / SECRET_KEY, as
used in a .env file) first, then the legacy CSAT_-prefixed name already used
by tests and any existing deployment (CSAT_DATABASE_URL / CSAT_SECRET_KEY),
then a SQLite/dev fallback. This keeps tests/conftest.py — which sets
CSAT_DATABASE_URL and CSAT_SECRET_KEY directly before importing app.database
— working unchanged, while giving new deployments (e.g. the dealership's
PostgreSQL setup) the plainer, more conventional names.

load_dotenv() never overrides a variable that is already set in the process
environment (its default behavior), so an env var set by the OS, a
deployment tool, or a test fixture always wins over anything in .env.

DEMO_MODE / DEMO_ADMIN_PASSWORD / DEMO_STAFF_PASSWORD / DISABLE_API_DOCS are
resolved the same way (read once, at import time) but, unlike DATABASE_URL/
SECRET_KEY, are never silently defaulted to an insecure value when DEMO_MODE
is on — app/seed.py enforces that by failing startup instead. This module
only resolves the raw values; it deliberately never raises, so importing
app.config always stays side-effect-free.
"""
import os

from dotenv import load_dotenv

load_dotenv()

_DEFAULT_DATABASE_URL = "sqlite:///./saipa_csat.db"
DEFAULT_SECRET_KEY = "dev-secret-change-me-in-production"


def _resolve(plain_name: str, legacy_name: str, default: str) -> str:
    return os.environ.get(plain_name) or os.environ.get(legacy_name) or default


DATABASE_URL = _resolve("DATABASE_URL", "CSAT_DATABASE_URL", _DEFAULT_DATABASE_URL)

# Some hosts (older Heroku-style providers) still hand out the legacy
# "postgres://" scheme, which SQLAlchemy 1.4+/2.0 no longer accepts.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]

SECRET_KEY = _resolve("SECRET_KEY", "CSAT_SECRET_KEY", DEFAULT_SECRET_KEY)


def _resolve_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


# Off unless explicitly enabled. When off, every demo-only behavior below
# (fail-fast on a missing password in seed.py, disabling /docs in main.py)
# stays exactly as it was before these settings existed.
DEMO_MODE = _resolve_bool("DEMO_MODE")

# None (not a default password) when unset — app/seed.py decides what that
# means; this module never substitutes a fallback value for either.
DEMO_ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD") or None
DEMO_STAFF_PASSWORD = os.environ.get("DEMO_STAFF_PASSWORD") or None

# Hiding the API docs is the safe default for DEMO_MODE regardless of this
# flag's own value, so a missing/misspelled DISABLE_API_DOCS (e.g. "tru",
# a blank value) can never leave the Demo's full route/model schema
# unintentionally public. Outside DEMO_MODE - local dev, and the existing
# service, which never sets DEMO_MODE - this is unchanged: docs stay
# visible unless this flag is itself explicitly recognized as true.
DISABLE_API_DOCS = DEMO_MODE or _resolve_bool("DISABLE_API_DOCS")
