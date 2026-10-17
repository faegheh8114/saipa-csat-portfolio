"""Multi-user LAN deployment means many independent HTTP requests hit the
same running FastAPI process concurrently. app/database.py's get_db()
dependency hands each request its own SQLAlchemy Session (SessionLocal =
sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True))
— these tests exercise that exact session-construction pattern directly
(two independent Session objects bound to the same engine) to verify one
session's pending work or failed transaction never leaks into another,
mirroring two real concurrent requests. The shared `client`/`db_session`
fixtures used elsewhere in this suite intentionally route every request in
a single test through one shared session for test-isolation simplicity —
that shortcut wouldn't actually exercise cross-session isolation, which is
why these tests build their own second session instead."""
import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy import select

from app import models
from tests.conftest import login, make_customer, make_alt_admission


def _second_session(db_session: Session) -> Session:
    """A second, fully independent Session bound to the same engine as
    db_session — what two concurrent requests' get_db() calls would each
    receive in production."""
    SessionForTest = sessionmaker(bind=db_session.get_bind(), autoflush=False, autocommit=False, future=True)
    return SessionForTest()


def test_two_independent_sessions_see_each_others_committed_work(db_session, dealership):
    session_a = db_session
    session_b = _second_session(db_session)
    try:
        customer = make_customer(session_a, phone="09190000001")
        session_a.commit()

        # session_b never touched this row, but a fresh query sees it once
        # committed — same database, independent Session objects, exactly
        # like two concurrent requests sharing one PostgreSQL database.
        found = session_b.execute(
            select(models.Customer).where(models.Customer.id == customer.id)
        ).scalars().first()
        assert found is not None
        assert found.phone == "09190000001"
    finally:
        session_b.close()


def test_failed_transaction_in_one_session_does_not_affect_another(db_session, dealership):
    """The same duplicate-survey IntegrityError + rollback pattern
    survey_router.create_survey() uses in production, exercised here at the
    session level to prove it can never disturb a second, concurrently
    active session's own unrelated pending work."""
    session_a = db_session
    session_b = _second_session(db_session)
    try:
        customer = make_customer(session_a, phone="09190000002")
        session_a.commit()
        survey_date = dt.date.today()

        first = models.Survey(
            customer_id=customer.id, dealership_id=dealership.id,
            survey_date=survey_date, source="direct_call",
        )
        session_a.add(first)
        session_a.commit()

        # session_b has its own unrelated, not-yet-committed work in flight
        # *before* session_a's failure below.
        other_customer = models.Customer(full_name="مشتری دوم", phone="09190000003")
        session_b.add(other_customer)

        # session_a now attempts a duplicate (same customer/date/source),
        # which the DB's unique constraint rejects.
        duplicate = models.Survey(
            customer_id=customer.id, dealership_id=dealership.id,
            survey_date=survey_date, source="direct_call",
        )
        session_a.add(duplicate)
        with pytest.raises(IntegrityError):
            session_a.commit()
        session_a.rollback()

        # session_a recovers cleanly after rollback — only the one real survey exists.
        remaining = session_a.execute(
            select(models.Survey).where(models.Survey.customer_id == customer.id)
        ).scalars().all()
        assert len(remaining) == 1

        # session_b's pending insert, made before session_a ever failed, was
        # never touched by session_a's rollback and commits normally.
        session_b.commit()
        persisted = session_b.execute(
            select(models.Customer).where(models.Customer.phone == "09190000003")
        ).scalars().first()
        assert persisted is not None
    finally:
        session_b.close()


def test_alt_admission_number_uniqueness_enforced_at_database_level(db_session, dealership):
    """alt_importer.commit_import()'s check-before-insert dedup relies on
    AltAdmission.admission_number being unique=True at the schema level —
    this is the real safety net against a race (two near-simultaneous
    imports both passing an app-level "not already imported" check before
    either commits), and it is a standard SQL UNIQUE constraint, enforced
    identically by SQLite and PostgreSQL — not a SQLite-only assumption."""
    customer = make_customer(db_session, phone="09190000004")
    make_alt_admission(db_session, dealership, customer, admission_number="DUP-DB-1")

    conflicting = models.AltAdmission(
        admission_number="DUP-DB-1", customer_full_name=customer.full_name,
        customer_id=customer.id, dealership_id=dealership.id,
    )
    db_session.add(conflicting)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # the session recovers and reflects only the original admission
    count = db_session.execute(
        select(models.AltAdmission).where(models.AltAdmission.admission_number == "DUP-DB-1")
    ).scalars().all()
    assert len(count) == 1


def test_authentication_and_rbac_unaffected_by_concurrent_session_pattern(client, db_session, dealership, admin_user, staff_user):
    """Sanity check that ordinary request-response auth/RBAC (already
    covered exhaustively in test_rbac.py) keeps working when exercised
    alongside a second, independently-open session on the same database —
    i.e. this phase's session changes/additions don't alter request-level
    behavior at all."""
    second_session = _second_session(db_session)
    try:
        # unrelated concurrent activity on a second session
        second_session.execute(select(models.User)).scalars().all()

        login(client, "staff1", "staff123")
        assert client.get("/contact-center").status_code == 200
        assert client.get("/contact-center/import").status_code == 403  # staff still can't import ALT

        login(client, "admin", "admin123")
        assert client.get("/contact-center/import").status_code == 200
    finally:
        second_session.close()
