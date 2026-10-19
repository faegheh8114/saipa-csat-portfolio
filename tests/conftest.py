"""
Test infrastructure.

IMPORTANT: the CSAT_DATABASE_URL / CSAT_SECRET_KEY env vars must be set
before `app.database` (and therefore anything importing it) is first
imported, since the engine is created at module import time. That's why
this happens at the very top of this file, before any `from app...` import.

For the same reason, CSAT_SKIP_DOTENV=1 is set first, so app/config.py never
loads a developer's own .env into the test run, and the plain-name settings
that would otherwise outrank the CSAT_-prefixed test values (DATABASE_URL,
SECRET_KEY) or change startup behavior (DEMO_*, DISABLE_API_DOCS, RENDER) are
removed from this process's environment. Subprocess-based tests pass
CSAT_SKIP_DOTENV=1 to their child interpreters explicitly.
"""
import os
import tempfile

os.environ["CSAT_SKIP_DOTENV"] = "1"
for _name in ("DATABASE_URL", "SECRET_KEY", "DEMO_MODE", "DEMO_ADMIN_PASSWORD",
              "DEMO_STAFF_PASSWORD", "DISABLE_API_DOCS", "RENDER"):
    os.environ.pop(_name, None)

_TMP_DIR = tempfile.mkdtemp(prefix="saipa_csat_test_")
os.environ["CSAT_DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/startup.db"
os.environ["CSAT_SECRET_KEY"] = "test-secret-key-not-for-production"

import datetime as dt

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database import Base
from app import models  # noqa: F401 - registers all tables on Base.metadata
from app.auth import hash_password


@pytest.fixture()
def db_session(tmp_path):
    """A fresh, isolated SQLite file per test — never shared with the
    dev/demo database or with other tests."""
    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    # Mirror app.database's PRAGMA foreign_keys=ON exactly, so tests observe
    # the same FK-enforcement behavior production actually has — this engine
    # is separate from app.database.engine (isolation per test), so the
    # pragma has to be re-applied here rather than inherited.
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = TestingSessionLocal()

    # official_questions is static reference data mirroring question_bank.py
    # (exactly what seed.run_seed() populates on real app startup) — every
    # SurveyAnswer.question_code FK needs a matching row here, so it's seeded
    # unconditionally for every test rather than requiring each test to know
    # about this incidental table.
    from app.question_bank import OFFICIAL_QUESTIONS
    for q in OFFICIAL_QUESTIONS:
        session.add(models.OfficialQuestion(code=q.code, order=q.order, text=q.text, qtype=q.qtype, short_label=q.short_label))
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(autouse=True)
def _isolate_uploads_dir(monkeypatch, tmp_path):
    """Redirect every importer's on-disk UPLOAD_DIR to a per-test tmp_path
    directory so no test writes into the real repository uploads/ folder.
    autouse=True so this applies even to tests that write to an importer's
    UPLOAD_DIR directly, without going through the client/db_session
    fixtures."""
    test_uploads = tmp_path / "uploads"
    test_uploads.mkdir()

    from app import importer, alt_importer
    from app.routers import quarterly_kpi_router

    monkeypatch.setattr(importer, "UPLOAD_DIR", test_uploads)
    monkeypatch.setattr(alt_importer, "UPLOAD_DIR", test_uploads)
    monkeypatch.setattr(quarterly_kpi_router, "UPLOAD_DIR", test_uploads)


@pytest.fixture()
def dealership(db_session):
    d = models.Dealership(name="سایپا مشایخ کد DEMO-0001", code="DEMO-0001")
    db_session.add(d)
    db_session.commit()
    db_session.refresh(d)
    return d


@pytest.fixture()
def admin_user(db_session):
    u = models.User(username="admin", full_name="مدیر", role="admin", password_hash=hash_password("admin123"))
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)
    return u


@pytest.fixture()
def staff_user(db_session):
    u = models.User(username="staff1", full_name="کارشناس", role="staff", password_hash=hash_password("staff123"))
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)
    return u


@pytest.fixture()
def client(db_session):
    from app.main import app
    from app.database import get_db

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login(client, username, password):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=False)


def set_lang(client, lang):
    """Explicitly switches the test client's session language. The app's
    own default is English; tests that assert literal Persian business/UI
    text call this first to make that expectation explicit rather than
    relying on an implicit default."""
    return client.get(f"/set-language?lang={lang}", follow_redirects=False)


def make_customer(db_session, name="مشتری آزمایشی", phone="09120000000", **kwargs):
    c = models.Customer(full_name=name, phone=phone, **kwargs)
    db_session.add(c)
    db_session.commit()
    db_session.refresh(c)
    return c


def make_survey(db_session, customer, dealership, staff=None, survey_date=None, source="direct_call",
                 answers: dict | None = None):
    """answers: {question_code: value} — numeric -> value_numeric, bool -> value_bool,
    str -> value_text, datetime -> value_datetime."""
    from app.analytics import compute_csi_csat
    from app.question_bank import CSI_QUESTION_CODES, SCORE_QUESTION_CODES

    survey = models.Survey(
        customer_id=customer.id, dealership_id=dealership.id,
        staff_id=staff.id if staff else None,
        survey_date=survey_date or dt.date.today(), source=source,
    )
    db_session.add(survey)
    db_session.flush()

    score_values = {}
    for code, val in (answers or {}).items():
        a = models.SurveyAnswer(survey_id=survey.id, question_code=code)
        if isinstance(val, bool):
            a.value_bool = val
        elif isinstance(val, (int, float)):
            a.value_numeric = float(val)
            if code in SCORE_QUESTION_CODES:
                score_values[code] = float(val)
        elif isinstance(val, dt.datetime):
            a.value_datetime = val
        else:
            a.value_text = val
        db_session.add(a)

    csi, csat = compute_csi_csat(score_values)
    survey.csi = csi
    survey.csat = csat
    from app.question_bank import LOW_SCORE_THRESHOLD
    survey.is_low_score = any(v < LOW_SCORE_THRESHOLD for v in score_values.values())
    db_session.commit()
    db_session.refresh(survey)
    return survey


def make_alt_admission(db_session, dealership, customer, admission_number="ADM-0001",
                        imported_at: dt.datetime | None = None, imported_by=None, **kwargs):
    """Creates an AltAdmission and its auto-generated ContactRecord (status
    CONTACT_PENDING), mirroring exactly what alt_importer.commit_import does
    for a single row."""
    from app.question_bank import CONTACT_PENDING

    admission = models.AltAdmission(
        admission_number=admission_number,
        customer_full_name=customer.full_name,
        customer_id=customer.id, dealership_id=dealership.id,
        imported_at=imported_at or dt.datetime.utcnow(),
        imported_by=imported_by.id if imported_by else None,
        **kwargs,
    )
    db_session.add(admission)
    db_session.flush()
    contact = models.ContactRecord(
        admission_id=admission.id, customer_id=customer.id, dealership_id=dealership.id,
        status=CONTACT_PENDING,
    )
    db_session.add(contact)
    db_session.commit()
    db_session.refresh(contact)
    return contact
