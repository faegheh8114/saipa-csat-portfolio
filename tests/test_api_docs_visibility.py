"""app/main.py: /docs, /redoc and /openapi.json visibility, controlled only
by DISABLE_API_DOCS (app/config.py). app.main builds its FastAPI app once,
at import time, from the already-resolved config value, so - exactly like
tests/test_config.py does for DATABASE_URL/SECRET_KEY - this is verified
out-of-process, in a fresh interpreter with a controlled environment,
rather than by re-importing the already-cached app.main module in-process.
"""
import subprocess
import sys

_PROBE = """
import os, tempfile
db_path = tempfile.mktemp(suffix=".db")
os.environ.setdefault("CSAT_DATABASE_URL", f"sqlite:///{db_path}")
os.environ.setdefault("CSAT_SECRET_KEY", "test-secret-not-for-production")

from fastapi.testclient import TestClient
from app.main import app

print(app.docs_url)
print(app.redoc_url)
print(app.openapi_url)
with TestClient(app) as client:
    print(client.get("/docs").status_code)
    print(client.get("/redoc").status_code)
    print(client.get("/openapi.json").status_code)

os.remove(db_path)
"""


def _run(**env_overrides) -> list[str]:
    import os
    env = {"PATH": os.environ.get("PATH", ""), "CSAT_SKIP_DOTENV": "1"}
    env.update(env_overrides)
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    return result.stdout.strip().splitlines()


def test_api_docs_enabled_by_default_matching_pre_existing_behavior():
    """Without DISABLE_API_DOCS - local dev, and the existing
    dashboard-managed service, which never sets this var - all three
    routes must stay exactly as they were before DISABLE_API_DOCS existed."""
    docs_url, redoc_url, openapi_url, docs_status, redoc_status, openapi_status = _run()
    assert docs_url == "/docs"
    assert redoc_url == "/redoc"
    assert openapi_url == "/openapi.json"
    assert docs_status == "200"
    assert redoc_status == "200"
    assert openapi_status == "200"


def test_api_docs_fully_disabled_when_disable_api_docs_is_set():
    docs_url, redoc_url, openapi_url, docs_status, redoc_status, openapi_status = _run(
        DISABLE_API_DOCS="true",
    )
    assert docs_url == "None"
    assert redoc_url == "None"
    assert openapi_url == "None"
    assert docs_status == "404"
    assert redoc_status == "404"
    assert openapi_status == "404"


def test_api_docs_disable_flag_recognizes_only_a_true_spelling():
    docs_url, _, _, docs_status, _, _ = _run(DISABLE_API_DOCS="nope")
    assert docs_url == "/docs"
    assert docs_status == "200"


def test_api_docs_stay_disabled_in_demo_mode_even_with_an_invalid_disable_api_docs_value():
    """A typo in DISABLE_API_DOCS must never leave the Demo's full API
    schema unintentionally public: DEMO_MODE=true alone is enough to hide
    /docs, /redoc and /openapi.json (see app/config.py). DEMO_ADMIN_PASSWORD/
    DEMO_STAFF_PASSWORD are set here only so this probe's startup succeeds
    at all (DEMO_MODE's own fail-fast check, unrelated to this test) and
    does not mask the docs-visibility assertions below with an unrelated
    startup failure."""
    docs_url, redoc_url, openapi_url, docs_status, redoc_status, openapi_status = _run(
        DEMO_MODE="true",
        DEMO_ADMIN_PASSWORD="probe-only-admin-pw",
        DEMO_STAFF_PASSWORD="probe-only-staff-pw",
        DISABLE_API_DOCS="not-a-real-value",
    )
    assert docs_url == "None"
    assert redoc_url == "None"
    assert openapi_url == "None"
    assert docs_status == "404"
    assert redoc_status == "404"
    assert openapi_status == "404"
