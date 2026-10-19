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

CSAT_SKIP_DOTENV=1 skips loading .env entirely. tests/conftest.py sets it so
a developer's own .env (DEMO_MODE, DATABASE_URL, ...) never leaks into the
test run; any other value, or leaving it unset, keeps the normal behavior.

validate_deployment_settings() is the one exception to "never raises": it is
called explicitly by the startup handler in app/main.py, and refuses to start
on Render (RENDER set) unless DEMO_MODE is on and SECRET_KEY is a real,
non-default value. Without RENDER it does nothing, so local development is
unchanged.
"""
import os

from dotenv import load_dotenv

if os.environ.get("CSAT_SKIP_DOTENV", "").strip() != "1":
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


_TRUE_VALUES = ("1", "true", "yes")
_FALSE_VALUES = ("0", "false", "no")


def _resolve_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in _TRUE_VALUES


# Off unless explicitly enabled. When off, every demo-only behavior below
# (fail-fast on a missing password in seed.py, disabling /docs in main.py)
# stays exactly as it was before these settings existed.
DEMO_MODE = _resolve_bool("DEMO_MODE")
# Kept only so validate_deployment_settings() can tell "unset", "false" and
# an unrecognized spelling apart; never logged or printed.
_DEMO_MODE_RAW = os.environ.get("DEMO_MODE", "").strip().lower()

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


# ---------------- Deployment guard (Render) ----------------
# Render sets RENDER=true on every service
# (https://render.com/docs/environment-variables). Any non-empty value counts
# as "running on Render", so an unexpected value fails closed, not open.
ON_RENDER = bool(os.environ.get("RENDER", "").strip())

# A length floor only rejects obviously weak values; it cannot prove a secret
# is strong. Render's generateValue (render.yaml) produces a 256-bit,
# base64-encoded value, well above this floor.
MIN_DEPLOYMENT_SECRET_KEY_LENGTH = 32


def deployment_configuration_errors() -> list[str]:
    """Reasons the current configuration must not run on Render; empty when
    not on Render. Messages name settings only, never their values."""
    if not ON_RENDER:
        return []

    errors = []
    if not DEMO_MODE:
        if not _DEMO_MODE_RAW:
            errors.append("DEMO_MODE is not set.")
        elif _DEMO_MODE_RAW in _FALSE_VALUES:
            errors.append("DEMO_MODE is false.")
        else:
            errors.append("DEMO_MODE has an unrecognized value.")
        errors[-1] += " It must be explicitly true (accepted: 1, true, yes) on Render."

    secret = SECRET_KEY.strip()
    if not secret or secret == DEFAULT_SECRET_KEY:
        errors.append("SECRET_KEY is missing, empty, or the built-in development fallback.")
    elif len(secret) < MIN_DEPLOYMENT_SECRET_KEY_LENGTH:
        errors.append(f"SECRET_KEY is shorter than {MIN_DEPLOYMENT_SECRET_KEY_LENGTH} characters.")
    return errors


def validate_deployment_settings() -> None:
    """Raise RuntimeError if deployment_configuration_errors() is non-empty.
    Called first by app/main.py's startup handler, before any database
    migration, table creation or seeding (which creates accounts)."""
    errors = deployment_configuration_errors()
    if errors:
        raise RuntimeError("Refusing to start on Render: " + " ".join(errors))
