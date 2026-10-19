"""app/seed.py: DEMO_MODE's fail-fast behavior around the demo admin/staff
passwords. DEMO_MODE, DEMO_ADMIN_PASSWORD and DEMO_STAFF_PASSWORD are
module-level names in app.seed (imported from app.config at import time,
same pattern as every other test's monkeypatch.setattr target in this
suite) rather than real env vars, so monkeypatch.setattr is used directly
instead of the subprocess approach tests/test_config.py uses for
app.config itself — there is no need to re-import a fresh interpreter here,
only to substitute the already-resolved values for the duration of one
test."""
import subprocess
import sys

import pytest
from sqlalchemy import select

from app import models, seed
from app.auth import verify_password
from tests.conftest import login


def test_demo_mode_is_off_by_default_in_the_test_environment():
    # Sanity check for every other test file in this suite that calls
    # seed.run_seed(db_session) and then logs in with admin123/staff123 —
    # proves DEMO_MODE's existence does not change their behavior.
    assert seed.DEMO_MODE is False


def test_demo_mode_off_still_creates_the_known_default_accounts(db_session):
    seed.run_seed(db_session)
    admin = db_session.execute(select(models.User).where(models.User.username == "admin")).scalars().one()
    staff = db_session.execute(select(models.User).where(models.User.username == "staff1")).scalars().one()
    assert verify_password("admin123", admin.password_hash)
    assert verify_password("staff123", staff.password_hash)


def test_demo_mode_with_no_passwords_set_raises_before_any_database_write(db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", None)
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", None)

    with pytest.raises(RuntimeError, match="DEMO_MODE"):
        seed.run_seed(db_session)

    # Nothing run_seed() itself would have written exists - not the
    # dealership, not a (partially-)created user - proving the check runs
    # first, before run_seed's very first query. (OfficialQuestion rows are
    # not asserted here: the db_session fixture in conftest.py seeds those
    # unconditionally for every test, independently of run_seed().)
    assert db_session.execute(select(models.Dealership)).scalars().first() is None
    assert db_session.execute(select(models.User)).scalars().first() is None


def test_demo_mode_with_only_the_admin_password_set_still_raises(db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "only-admin-password-set")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", None)
    with pytest.raises(RuntimeError, match="DEMO_MODE"):
        seed.run_seed(db_session)


def test_demo_mode_with_only_the_staff_password_set_still_raises(db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", None)
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "only-staff-password-set")
    with pytest.raises(RuntimeError, match="DEMO_MODE"):
        seed.run_seed(db_session)


def test_demo_mode_with_both_passwords_set_creates_accounts_with_those_passwords(db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "demo-admin-secret-pw")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "demo-staff-secret-pw")

    seed.run_seed(db_session)

    admin = db_session.execute(select(models.User).where(models.User.username == "admin")).scalars().one()
    staff = db_session.execute(select(models.User).where(models.User.username == "staff1")).scalars().one()
    assert verify_password("demo-admin-secret-pw", admin.password_hash)
    assert verify_password("demo-staff-secret-pw", staff.password_hash)
    # The old hardcoded defaults must not work once DEMO_MODE supplied a
    # real password - this is the actual guarantee DEMO_MODE exists for.
    assert not verify_password("admin123", admin.password_hash)
    assert not verify_password("staff123", staff.password_hash)


def test_rerunning_seed_never_changes_an_already_created_accounts_password(db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "first-deploy-password")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "first-deploy-staff-password")
    seed.run_seed(db_session)

    # Simulates a redeploy where the Render env var value changed (or was
    # regenerated) - the already-existing account must be left untouched,
    # exactly like the pre-existing admin123/staff123 behavior this
    # replaces.
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "second-deploy-password")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "second-deploy-staff-password")
    seed.run_seed(db_session)

    admin = db_session.execute(select(models.User).where(models.User.username == "admin")).scalars().one()
    assert verify_password("first-deploy-password", admin.password_hash)
    assert not verify_password("second-deploy-password", admin.password_hash)
    assert db_session.execute(select(models.User)).scalars().all().__len__() == 2  # no duplicate rows


def test_demo_password_never_appears_in_log_output(db_session, monkeypatch, caplog):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "must-not-be-logged-admin-pw")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "must-not-be-logged-staff-pw")

    with caplog.at_level("DEBUG"):
        seed.run_seed(db_session)

    assert "must-not-be-logged-admin-pw" not in caplog.text
    assert "must-not-be-logged-staff-pw" not in caplog.text


def test_demo_admin_password_works_through_the_real_login_endpoint(client, db_session, monkeypatch):
    monkeypatch.setattr(seed, "DEMO_MODE", True)
    monkeypatch.setattr(seed, "DEMO_ADMIN_PASSWORD", "login-flow-demo-pw")
    monkeypatch.setattr(seed, "DEMO_STAFF_PASSWORD", "login-flow-demo-pw-staff")
    seed.run_seed(db_session)

    resp = login(client, "admin", "login-flow-demo-pw")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"

    # The old hardcoded default must be rejected, not silently accepted.
    rejected = login(client, "admin", "admin123")
    assert rejected.status_code == 400


# ---------------- End-to-end: the real app startup path, not just run_seed() directly ----------------
# Every test above calls seed.run_seed(db_session) directly, proving the
# function's own logic. This section instead boots the actual FastAPI app
# (app/main.py's real @app.on_event("startup") handler, which builds its
# own SessionLocal() and calls seed.run_seed(db)) via TestClient(app) as a
# context manager - the same mechanism uvicorn uses in production - against
# a fresh temporary SQLite file created inside the probe itself (never the
# dev/demo database, never a shared path). DEMO_MODE/DEMO_ADMIN_PASSWORD/
# DEMO_STAFF_PASSWORD are read once at import time (see app/config.py's
# docstring), so, like tests/test_config.py and
# tests/test_api_docs_visibility.py, this runs in a fresh subprocess rather
# than monkeypatching the already-imported app.main/app.seed in-process.
#
# Verified directly (not assumed) before writing this test: entering
# `with TestClient(app) as client:` re-raises app/seed.py's RuntimeError
# unwrapped - the exact exception type and message - when the startup
# handler fails, so asserting on it here reflects the real behavior.

_STARTUP_PROBE = """
import os, tempfile
db_path = tempfile.mktemp(suffix=".db")
os.environ["CSAT_DATABASE_URL"] = f"sqlite:///{db_path}"
os.environ["CSAT_SECRET_KEY"] = "test-secret-not-for-production"
os.environ["DEMO_MODE"] = "true"
__EXTRA_ENV__

from fastapi.testclient import TestClient
from app.main import app

try:
    with TestClient(app) as client:
        print("STARTUP_SUCCEEDED")
except RuntimeError as e:
    print("STARTUP_FAILED:" + str(e))

if os.path.exists(db_path):
    os.remove(db_path)
"""


def _run_startup_probe(extra_env: str = "") -> str:
    import os
    result = subprocess.run(
        [sys.executable, "-c", _STARTUP_PROBE.replace("__EXTRA_ENV__", extra_env)],
        env={"PATH": os.environ.get("PATH", ""), "CSAT_SKIP_DOTENV": "1"},
        capture_output=True, text=True, timeout=30, check=True,
    )
    return result.stdout.strip()


def test_real_app_startup_fails_when_demo_mode_has_no_passwords_set():
    output = _run_startup_probe()  # DEMO_MODE=true, no passwords set at all
    assert output.startswith("STARTUP_FAILED:")
    assert "DEMO_MODE" in output
    assert "DEMO_ADMIN_PASSWORD" in output
    assert "DEMO_STAFF_PASSWORD" in output


def test_real_app_startup_succeeds_when_demo_mode_has_both_passwords_set():
    output = _run_startup_probe(
        'os.environ["DEMO_ADMIN_PASSWORD"] = "e2e-admin-pw"\n'
        'os.environ["DEMO_STAFF_PASSWORD"] = "e2e-staff-pw"'
    )
    assert output == "STARTUP_SUCCEEDED"
