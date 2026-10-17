"""Section 13: FK enforcement, cascade behavior, and unique constraints not
already exercised by test_duplicates.py. These test the schema itself, not
application logic — inserting/deleting rows directly through the ORM."""
import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app import models
from tests.conftest import make_customer, make_survey


def test_sqlite_foreign_keys_are_actually_enforced(db_session, dealership, admin_user):
    """Without PRAGMA foreign_keys=ON, SQLite silently accepts an orphaned
    reference — this proves the declared ForeignKey() constraints are real,
    not just documentation."""
    customer = make_customer(db_session, phone="09195550001")
    survey = make_survey(db_session, customer, dealership)
    bad_answer = models.SurveyAnswer(survey_id=survey.id, question_code="Q_DOES_NOT_EXIST", value_numeric=5)
    db_session.add(bad_answer)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_deleting_survey_cascades_to_its_answers_no_orphans_left(db_session, dealership):
    customer = make_customer(db_session, phone="09195550002")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 5, "Q3": 6})
    survey_id = survey.id
    assert db_session.query(models.SurveyAnswer).filter_by(survey_id=survey_id).count() == 2

    db_session.delete(survey)
    db_session.commit()

    assert db_session.query(models.SurveyAnswer).filter_by(survey_id=survey_id).count() == 0


def test_deleting_survey_cascades_to_its_internal_followup(db_session, dealership):
    customer = make_customer(db_session, phone="09195550003")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 2})
    fu = models.InternalFollowUp(survey_id=survey.id, main_reason="هزینه")
    db_session.add(fu)
    db_session.commit()
    survey_id = survey.id

    db_session.delete(survey)
    db_session.commit()

    assert db_session.query(models.InternalFollowUp).filter_by(survey_id=survey_id).count() == 0


def test_deleting_corrective_action_cascades_to_its_measurements(db_session, admin_user):
    ca = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a",
        owner="واحد فنی", kpi_name="k", baseline_value=5.0,
    )
    db_session.add(ca)
    db_session.commit()
    db_session.add(models.ActionFollowUp(action_id=ca.id, measured_date=dt.date.today(), measured_value=5.0))
    db_session.commit()
    action_id = ca.id
    assert db_session.query(models.ActionFollowUp).filter_by(action_id=action_id).count() == 1

    db_session.delete(ca)
    db_session.commit()

    assert db_session.query(models.ActionFollowUp).filter_by(action_id=action_id).count() == 0


def test_monthly_company_result_unique_month_and_question_enforced(db_session, admin_user):
    db_session.add(models.MonthlyCompanyResult(year_month="2026-05", question_code="Q1", score=8.0))
    db_session.commit()
    db_session.add(models.MonthlyCompanyResult(year_month="2026-05", question_code="Q1", score=7.0))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_customer_phone_is_not_globally_unique_by_schema_multiple_visits_allowed(db_session):
    """Documents actual (not assumed) behavior: phone is an index, not a
    unique key — a customer can legitimately be re-created with the same
    phone at the model layer; application code (importer/customers router)
    is what enforces phone-based dedup, not the schema."""
    c1 = make_customer(db_session, phone="09195550004")
    c2 = models.Customer(full_name="دیگری", phone="09195550004")
    db_session.add(c2)
    db_session.commit()  # must NOT raise — schema allows it by design
    assert c1.id != c2.id
