"""Regression tests: a nonexistent record ID must return a clean 404, not an
unhandled 500 — for the three routes previously found to crash (survey
detail, survey follow-up form, corrective-action detail). A valid,
existing ID must continue to behave exactly as before."""
from app import models
from tests.conftest import login, make_customer, make_survey


def test_survey_detail_404_for_nonexistent_id(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/surveys/999999")
    assert resp.status_code == 404


def test_survey_detail_still_works_for_a_real_survey(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09177770001")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 9})
    resp = client.get(f"/surveys/{survey.id}")
    assert resp.status_code == 200


def test_followup_form_404_for_nonexistent_survey(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/surveys/999999/followup")
    assert resp.status_code == 404


def test_followup_form_still_works_for_a_real_survey(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09177770002")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 2})
    resp = client.get(f"/surveys/{survey.id}/followup")
    assert resp.status_code == 200


def test_action_detail_404_for_nonexistent_action(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/actions/999999")
    assert resp.status_code == 404


def test_action_detail_still_works_for_a_real_action(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    action = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o", kpi_name="k",
    )
    db_session.add(action)
    db_session.commit()
    db_session.refresh(action)
    resp = client.get(f"/actions/{action.id}")
    assert resp.status_code == 200
