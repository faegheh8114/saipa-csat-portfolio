"""Render deployment guard (app/config.py validate_deployment_settings, called
first by app/main.py's startup handler) and the CSAT_SKIP_DOTENV opt-out.

app.config resolves its environment once, at import time, so end-to-end
cases run the real app startup in a fresh subprocess with a minimal,
controlled environment and a temporary SQLite path (the same approach as
tests/test_config.py and tests/test_demo_mode_seed.py). All values are
throwaway test strings; nothing here is a real secret or password."""
import subprocess
import sys

import pytest

from app import config, main, seed
from app.config import DEFAULT_SECRET_KEY

# 44 characters, like a Render generateValue secret; test-only.
_GOOD_SECRET = "test-only-render-secret-0123456789abcdefghij"

_STARTUP_PROBE = """
import os, sys
from fastapi.testclient import TestClient
from app.main import app

try:
    with TestClient(app) as client:
        print("STARTUP_SUCCEEDED")
except RuntimeError as e:
    print("STARTUP_FAILED:" + str(e))
print("DB_CREATED" if os.path.exists(sys.argv[1]) else "DB_NOT_CREATED")
"""


def _run_startup(tmp_path, **env_overrides) -> tuple[str, str]:
    import os
    db_path = tmp_path / "probe.db"
    env = {
        "PATH": os.environ.get("PATH", ""),
        "CSAT_SKIP_DOTENV": "1",
        "CSAT_DATABASE_URL": f"sqlite:///{db_path}",
    }
    env.update(env_overrides)
    result = subprocess.run(
        [sys.executable, "-c", _STARTUP_PROBE, str(db_path)],
        env=env, capture_output=True, text=True, timeout=60, check=True,
    )
    status, db_state = result.stdout.strip().splitlines()
    return status, db_state


def _render_env(**overrides) -> dict:
    env = {
        "RENDER": "true",
        "DEMO_MODE": "true",
        "DEMO_ADMIN_PASSWORD": "test-only-admin-pw",
        "DEMO_STAFF_PASSWORD": "test-only-staff-pw",
        "SECRET_KEY": _GOOD_SECRET,
    }
    env.update(overrides)
    return {k: v for k, v in env.items() if v is not None}


# ---------------- Render: DEMO_MODE must be explicitly true ----------------

@pytest.mark.parametrize("demo_mode, reason", [
    (None, "DEMO_MODE is not set."),
    ("", "DEMO_MODE is not set."),
    ("false", "DEMO_MODE is false."),
    ("0", "DEMO_MODE is false."),
    ("on", "DEMO_MODE has an unrecognized value."),
    ("treu", "DEMO_MODE has an unrecognized value."),
])
def test_render_startup_fails_unless_demo_mode_is_explicitly_true(tmp_path, demo_mode, reason):
    status, db_state = _run_startup(tmp_path, **_render_env(DEMO_MODE=demo_mode))
    assert status.startswith("STARTUP_FAILED:Refusing to start on Render:")
    assert reason in status
    # The guard runs before migrations/create_all/seed, so the database
    # file is never even opened.
    assert db_state == "DB_NOT_CREATED"


# ---------------- Render: SECRET_KEY must be a real, non-default value ----------------

@pytest.mark.parametrize("secret_key", [None, "", "   ", DEFAULT_SECRET_KEY])
def test_render_startup_fails_with_missing_empty_or_default_secret_key(tmp_path, secret_key):
    status, db_state = _run_startup(tmp_path, **_render_env(SECRET_KEY=secret_key))
    assert status.startswith("STARTUP_FAILED:Refusing to start on Render:")
    assert "SECRET_KEY is missing, empty, or the built-in development fallback." in status
    assert db_state == "DB_NOT_CREATED"


def test_render_startup_fails_with_default_secret_key_under_the_legacy_name(tmp_path):
    status, _ = _run_startup(tmp_path, **_render_env(SECRET_KEY=None, CSAT_SECRET_KEY=DEFAULT_SECRET_KEY))
    assert "SECRET_KEY is missing, empty, or the built-in development fallback." in status


def test_render_startup_fails_with_a_too_short_secret_key(tmp_path):
    status, db_state = _run_startup(tmp_path, **_render_env(SECRET_KEY="short-test-secret"))
    assert "SECRET_KEY is shorter than 32 characters." in status
    assert db_state == "DB_NOT_CREATED"


def test_render_failure_message_never_contains_the_configured_values(tmp_path):
    status, _ = _run_startup(tmp_path, **_render_env(DEMO_MODE="on", SECRET_KEY="short-test-secret"))
    assert status.startswith("STARTUP_FAILED:")
    assert "short-test-secret" not in status
    assert "test-only-admin-pw" not in status
    assert "'on'" not in status and '"on"' not in status


def test_render_reports_all_problems_at_once(tmp_path):
    status, _ = _run_startup(tmp_path, **_render_env(DEMO_MODE=None, SECRET_KEY=None))
    assert "DEMO_MODE is not set." in status
    assert "SECRET_KEY is missing" in status


# ---------------- Render: valid configuration starts ----------------

def test_render_startup_succeeds_with_demo_mode_both_passwords_and_a_real_secret(tmp_path):
    status, db_state = _run_startup(tmp_path, **_render_env())
    assert status == "STARTUP_SUCCEEDED"
    assert db_state == "DB_CREATED"


def test_render_with_valid_settings_still_requires_both_demo_passwords(tmp_path):
    # The existing app/seed.py check still applies after the guard passes.
    status, _ = _run_startup(tmp_path, **_render_env(DEMO_STAFF_PASSWORD=None))
    assert status.startswith("STARTUP_FAILED:DEMO_MODE is enabled")


# ---------------- Local development (RENDER absent) is unchanged ----------------

def test_local_startup_without_render_still_works_with_nothing_set(tmp_path):
    # No RENDER, no DEMO_MODE, no SECRET_KEY: the pre-existing local
    # behavior (built-in defaults, startup warning only) is preserved.
    status, db_state = _run_startup(tmp_path)
    assert status == "STARTUP_SUCCEEDED"
    assert db_state == "DB_CREATED"


def test_local_startup_without_render_accepts_demo_mode_with_the_default_secret(tmp_path):
    status, _ = _run_startup(
        tmp_path, DEMO_MODE="true",
        DEMO_ADMIN_PASSWORD="test-only-admin-pw", DEMO_STAFF_PASSWORD="test-only-staff-pw",
    )
    assert status == "STARTUP_SUCCEEDED"


def test_guard_reports_nothing_when_not_on_render(monkeypatch):
    monkeypatch.setattr(config, "ON_RENDER", False)
    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(config, "_DEMO_MODE_RAW", "")
    monkeypatch.setattr(config, "SECRET_KEY", DEFAULT_SECRET_KEY)
    assert config.deployment_configuration_errors() == []
    config.validate_deployment_settings()  # does not raise


def test_test_session_is_not_treated_as_render():
    assert config.ON_RENDER is False


# ---------------- Ordering: validation runs before anything touches the database ----------------

def test_startup_validation_runs_before_migrations_and_seeding(monkeypatch):
    calls = []
    monkeypatch.setattr(config, "ON_RENDER", True)
    monkeypatch.setattr(config, "DEMO_MODE", False)
    monkeypatch.setattr(config, "_DEMO_MODE_RAW", "")
    monkeypatch.setattr(main, "_apply_lightweight_migrations", lambda: calls.append("migrations"))
    monkeypatch.setattr(main.Base.metadata, "create_all", lambda **kw: calls.append("create_all"))
    monkeypatch.setattr(seed, "run_seed", lambda db: calls.append("seed"))

    with pytest.raises(RuntimeError, match="Refusing to start on Render"):
        main.on_startup()
    assert calls == []


def test_startup_order_when_validation_passes(monkeypatch):
    calls = []
    monkeypatch.setattr(config, "validate_deployment_settings", lambda: calls.append("validate"))
    monkeypatch.setattr(main, "_apply_lightweight_migrations", lambda: calls.append("migrations"))
    monkeypatch.setattr(main.Base.metadata, "create_all", lambda **kw: calls.append("create_all"))
    monkeypatch.setattr(seed, "run_seed", lambda db: calls.append("seed"))

    main.on_startup()
    assert calls == ["validate", "migrations", "create_all", "seed"]


# ---------------- CSAT_SKIP_DOTENV ----------------
# Verified without creating, reading or touching any .env file: the probe
# replaces dotenv.load_dotenv with a recorder before app.config imports it.

_DOTENV_PROBE = """
import dotenv
calls = []
dotenv.load_dotenv = lambda *a, **k: calls.append(1) or False
import app.config
print(len(calls))
"""


def _dotenv_calls(**env_overrides) -> int:
    import os
    env = {"PATH": os.environ.get("PATH", "")}
    env.update(env_overrides)
    result = subprocess.run(
        [sys.executable, "-c", _DOTENV_PROBE],
        env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    return int(result.stdout.strip())


def test_skip_dotenv_prevents_loading_dotenv():
    assert _dotenv_calls(CSAT_SKIP_DOTENV="1") == 0


def test_dotenv_is_loaded_normally_without_the_opt_out():
    assert _dotenv_calls() == 1
    assert _dotenv_calls(CSAT_SKIP_DOTENV="0") == 1


def test_test_session_has_the_dotenv_opt_out_set():
    import os
    assert os.environ.get("CSAT_SKIP_DOTENV") == "1"
