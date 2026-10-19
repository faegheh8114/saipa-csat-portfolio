"""app/config.py: environment-based DATABASE_URL/SECRET_KEY resolution.

app.config reads its environment once, at import time, as module-level
constants — and conftest.py has already imported it (with CSAT_DATABASE_URL/
CSAT_SECRET_KEY set for the test session) by the time any test runs here.
So precedence/normalization is verified out-of-process, in a fresh
interpreter with a controlled environment, rather than by re-importing the
already-cached module in-process."""
import subprocess
import sys

_PROBE = "import app.config as c; print(c.DATABASE_URL); print(c.SECRET_KEY)"


def _resolve(env: dict) -> tuple[str, str]:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    database_url, secret_key = result.stdout.strip().splitlines()
    return database_url, secret_key


def _base_env(**overrides) -> dict:
    # A minimal environment (no inherited CSAT_/DATABASE_URL/.env noise from
    # the parent process), with PATH so the interpreter and its stdlib
    # resolve normally. CSAT_SKIP_DOTENV keeps a developer's .env out too.
    import os
    env = {"PATH": os.environ.get("PATH", ""), "CSAT_SKIP_DOTENV": "1"}
    env.update(overrides)
    return env


def test_defaults_to_sqlite_and_dev_secret_when_nothing_is_set():
    database_url, secret_key = _resolve(_base_env())
    assert database_url == "sqlite:///./saipa_csat.db"
    assert secret_key == "dev-secret-change-me-in-production"


def test_legacy_csat_prefixed_names_still_work():
    database_url, secret_key = _resolve(_base_env(
        CSAT_DATABASE_URL="sqlite:///./legacy.db", CSAT_SECRET_KEY="legacy-secret",
    ))
    assert database_url == "sqlite:///./legacy.db"
    assert secret_key == "legacy-secret"


def test_plain_names_take_precedence_over_legacy_names():
    database_url, secret_key = _resolve(_base_env(
        DATABASE_URL="sqlite:///./plain.db", SECRET_KEY="plain-secret",
        CSAT_DATABASE_URL="sqlite:///./legacy.db", CSAT_SECRET_KEY="legacy-secret",
    ))
    assert database_url == "sqlite:///./plain.db"
    assert secret_key == "plain-secret"


def test_legacy_postgres_scheme_is_rewritten_to_postgresql():
    database_url, _ = _resolve(_base_env(DATABASE_URL="postgres://u:p@host:5432/db"))
    assert database_url == "postgresql://u:p@host:5432/db"


def test_postgresql_scheme_is_left_untouched():
    database_url, _ = _resolve(_base_env(DATABASE_URL="postgresql://u:p@host:5432/db"))
    assert database_url == "postgresql://u:p@host:5432/db"


# ---------------- DEMO_MODE / DEMO_ADMIN_PASSWORD / DEMO_STAFF_PASSWORD / DISABLE_API_DOCS ----------------
# Same out-of-process, fresh-interpreter approach as above, and for the same
# reason: app.config reads its environment once at import time.

_DEMO_PROBE = (
    "import app.config as c\n"
    "print(c.DEMO_MODE)\n"
    "print(c.DEMO_ADMIN_PASSWORD)\n"
    "print(c.DEMO_STAFF_PASSWORD)\n"
    "print(c.DISABLE_API_DOCS)\n"
)


def _resolve_demo(env: dict) -> tuple[str, str, str, str]:
    result = subprocess.run(
        [sys.executable, "-c", _DEMO_PROBE],
        env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    demo_mode, admin_pw, staff_pw, disable_docs = result.stdout.strip().splitlines()
    return demo_mode, admin_pw, staff_pw, disable_docs


def test_demo_settings_default_off_and_unset_when_nothing_is_set():
    demo_mode, admin_pw, staff_pw, disable_docs = _resolve_demo(_base_env())
    assert demo_mode == "False"
    assert admin_pw == "None"
    assert staff_pw == "None"
    assert disable_docs == "False"


def test_demo_mode_and_disable_api_docs_recognize_a_true_value():
    demo_mode, _, _, disable_docs = _resolve_demo(
        _base_env(DEMO_MODE="true", DISABLE_API_DOCS="true")
    )
    assert demo_mode == "True"
    assert disable_docs == "True"


def test_demo_mode_rejects_values_other_than_a_recognized_true_spelling():
    # Guards against a typo (e.g. "demo" or "1 ") silently being treated as
    # enabled, or an explicit "false" being misread as enabled.
    demo_mode, _, _, _ = _resolve_demo(_base_env(DEMO_MODE="nope"))
    assert demo_mode == "False"


def test_demo_admin_and_staff_passwords_are_read_from_environment_verbatim():
    # Fake, throwaway values only — this project's real demo password, once
    # one exists, is generated/entered directly in Render and never appears
    # in this repository, so there is nothing real for a test to leak.
    _, admin_pw, staff_pw, _ = _resolve_demo(_base_env(
        DEMO_ADMIN_PASSWORD="test-only-admin-pw", DEMO_STAFF_PASSWORD="test-only-staff-pw",
    ))
    assert admin_pw == "test-only-admin-pw"
    assert staff_pw == "test-only-staff-pw"


def test_disable_api_docs_defaults_true_in_demo_mode_even_without_its_own_value():
    demo_mode, _, _, disable_docs = _resolve_demo(_base_env(DEMO_MODE="true"))
    assert demo_mode == "True"
    assert disable_docs == "True"


def test_disable_api_docs_stays_true_in_demo_mode_despite_an_invalid_value():
    _, _, _, disable_docs = _resolve_demo(_base_env(DEMO_MODE="true", DISABLE_API_DOCS="garbage"))
    assert disable_docs == "True"


def test_disable_api_docs_stays_off_outside_demo_mode_with_an_invalid_value():
    # Preserves current/local-dev behavior: outside DEMO_MODE, an invalid
    # DISABLE_API_DOCS value still means the docs stay visible, exactly as
    # before this change.
    demo_mode, _, _, disable_docs = _resolve_demo(_base_env(DISABLE_API_DOCS="garbage"))
    assert demo_mode == "False"
    assert disable_docs == "False"
