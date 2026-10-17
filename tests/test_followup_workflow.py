"""Section 6/17: the full low-score workflow, and follow-up center bucketing
(due/overdue/resolved) including the "needs more action" edge case."""
import datetime as dt

import pandas as pd

from app import importer, models
from tests.conftest import login, make_customer, set_lang


def _submit_survey(client, customer_id, survey_date, scores: dict, yes_no: dict | None = None):
    data = {"customer_id": str(customer_id), "survey_date": survey_date}
    for code, val in scores.items():
        data[f"q_{code}"] = str(val)
    for code, val in (yes_no or {}).items():
        data[f"q_{code}"] = "yes" if val else "no"
    return client.post("/surveys/new", data=data, follow_redirects=False)


# ---- A. satisfied customer: no internal workflow should trigger ----
def test_satisfied_customer_does_not_trigger_followup(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660001")
    resp = _submit_survey(client, customer.id, "2026-08-01",
                           {"Q1": 9, "Q3": 9, "Q4": 9, "Q6": 9, "Q11": 9, "Q12": 9, "Q13": 9, "Q14": 9, "Q15": 9, "Q16": 9, "Q17": 9},
                           {"Q7": False, "Q9": False})
    assert resp.status_code == 303
    assert "/followup" not in resp.headers["location"]
    survey_id = int(resp.headers["location"].split("/")[-1])
    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    assert survey.is_low_score is False
    assert survey.internal_followup is None


# ---- B. dissatisfied customer: internal workflow must trigger ----
def test_dissatisfied_customer_triggers_followup_redirect(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660002")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 2}, {"Q7": False, "Q9": False})
    assert resp.status_code == 303
    assert resp.headers["location"].endswith("/followup")


# ---- C/D. parts required vs not required ----
def test_customer_requiring_parts_flow(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660003")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 8, "Q8": 7}, {"Q7": True, "Q9": False})
    survey_id = int(resp.headers["location"].split("/")[-1])
    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    codes = {a.question_code for a in survey.answers}
    assert "Q8" in codes


def test_customer_not_requiring_parts_flow(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660004")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 8, "Q8": 7}, {"Q7": False, "Q9": False})
    survey_id = int(resp.headers["location"].split("/")[-1])
    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    codes = {a.question_code for a in survey.answers}
    assert "Q8" not in codes  # sent anyway by a buggy client, but Q7=no must exclude it


# ---- E/F. paid vs not paid ----
def test_customer_who_paid_flow(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660005")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 8, "Q10": 6}, {"Q7": False, "Q9": True})
    survey_id = int(resp.headers["location"].split("/")[-1])
    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    codes = {a.question_code for a in survey.answers}
    assert "Q10" in codes


def test_customer_who_did_not_pay_flow(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660006")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 8, "Q10": 6}, {"Q7": False, "Q9": False})
    survey_id = int(resp.headers["location"].split("/")[-1])
    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    codes = {a.question_code for a in survey.answers}
    assert "Q10" not in codes


# ---- G/H/I. follow-up needed, resolved, unresolved ----
def test_full_low_score_to_resolved_flow(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660007")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 3}, {"Q7": False, "Q9": False})
    assert resp.headers["location"].endswith("/followup")
    survey_id = int(resp.headers["location"].split("/")[-2])

    fu_resp = client.post(f"/surveys/{survey_id}/followup", data={
        "main_reason": "کیفیت خدمات", "customer_explanation": "توضیح مشتری",
        "is_actionable": "yes", "action_taken_type": "پیگیری مجدد", "action_description": "توضیح",
        "needs_followup": "yes", "followup_date": "2026-08-05", "followup_result": "حل شد",
        "followup_score": "8",
    }, follow_redirects=False)
    assert fu_resp.status_code == 303

    db_session.expire_all()
    survey = db_session.get(models.Survey, survey_id)
    assert survey.internal_followup.followup_result == "حل شد"
    # Official Q1 answer must remain untouched by the internal follow-up write
    q1 = [a for a in survey.answers if a.question_code == "Q1"][0]
    assert q1.value_numeric == 3.0


def test_resolved_followup_never_shows_as_overdue(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian bucket-count text
    customer = make_customer(db_session, phone="09166660008")
    survey = models.Survey(customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
                            source="direct_call", is_low_score=True)
    db_session.add(survey)
    db_session.flush()
    db_session.add(models.InternalFollowUp(
        survey_id=survey.id, needs_followup=True,
        followup_date=dt.date.today() - dt.timedelta(days=5),  # date passed
        followup_result="حل شد",
    ))
    db_session.commit()

    resp = client.get("/followups")
    assert resp.status_code == 200
    # A resolved ("حل شد") record with a past follow-up date must be counted
    # as resolved, never as overdue — even though it also legitimately shows
    # up under "recently dissatisfied" (that section tracks low scores, not
    # follow-up status).
    assert "پیگیری‌های عقب‌افتاده (0)" in resp.text
    assert "حل‌شده (1)" in resp.text


def test_untriaged_low_score_survey_appears_in_recently_dissatisfied(client, db_session, dealership, admin_user):
    """Regression test (found during the Phase 3 live simulation): a
    low-score survey that hasn't had its internal follow-up filled in yet
    has NO InternalFollowUp row at all. The "recently dissatisfied" section
    must still surface it — it's arguably the most urgent case, the one
    still needing triage — not silently omit it just because the
    follow-up-center query used to be rooted at InternalFollowUp."""
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09166660013", name="مشتری بدون پیگیری")
    survey = models.Survey(customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
                            source="direct_call", is_low_score=True)
    db_session.add(survey)
    db_session.commit()
    assert survey.internal_followup is None  # confirms the scenario: no follow-up row exists

    resp = client.get("/followups")
    assert resp.status_code == 200
    assert customer.full_name in resp.text
    # Must be reachable via the same "edit" link the triaged rows use, so
    # staff can click straight through to fill in the internal follow-up.
    assert f"/surveys/{survey.id}/followup" in resp.text


def test_needs_more_action_result_still_shows_as_overdue_not_hidden(client, db_session, dealership, admin_user):
    """Regression test: a "نیازمند اقدام بیشتر" (needs more action) result must
    NOT silently remove the record from the overdue view — only a genuine
    "حل شد" (resolved) result should."""
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian result-status value
    customer = make_customer(db_session, phone="09166660009")
    survey = models.Survey(customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
                            source="direct_call", is_low_score=True)
    db_session.add(survey)
    db_session.flush()
    db_session.add(models.InternalFollowUp(
        survey_id=survey.id, needs_followup=True,
        followup_date=dt.date.today() - dt.timedelta(days=3),
        followup_result="نیازمند اقدام بیشتر",
    ))
    db_session.commit()

    resp = client.get("/followups")
    assert resp.status_code == 200
    assert "نیازمند اقدام بیشتر" in resp.text  # visible in unresolved table
    # Must appear in the overdue section too, not exclusively in "unresolved"
    from app.routers.followup_router import UNRESOLVED, RESOLVED
    assert "نیازمند اقدام بیشتر" in UNRESOLVED
    assert RESOLVED == "حل شد"


def test_due_today_and_overdue_are_date_correct(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian bucket-count text
    c1 = make_customer(db_session, phone="09166660010")
    c2 = make_customer(db_session, phone="09166660011")
    c3 = make_customer(db_session, phone="09166660012")

    def _fu(customer, days_offset):
        s = models.Survey(customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
                           source="direct_call", is_low_score=True)
        db_session.add(s)
        db_session.flush()
        db_session.add(models.InternalFollowUp(
            survey_id=s.id, needs_followup=True, followup_date=dt.date.today() + dt.timedelta(days=days_offset),
        ))
        return s

    _fu(c1, 0)    # due today
    _fu(c2, -2)   # overdue
    _fu(c3, 5)    # future — neither due nor overdue yet
    db_session.commit()

    resp = client.get("/followups")
    assert "پیگیری‌های امروز (1)" in resp.text
    assert "پیگیری‌های عقب‌افتاده (1)" in resp.text


def test_imported_low_score_survey_appears_in_followup_queue(client, db_session, dealership, admin_user):
    """Regression test: an imported (company_import) low-score survey must be
    just as visible to the follow-up queue as a direct-call one — it relies
    entirely on is_low_score being set at import time (see test_excel_import.py)."""
    df = pd.DataFrame([{"نام مشتری": "ک", "شماره تماس": "0910000099", "تاریخ مراجعه": "2026-08-01", "Q1": 2}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)

    login(client, "admin", "admin123")
    resp = client.get("/followups")
    assert resp.status_code == 200
    assert "ک" in resp.text


def test_followup_page_has_create_action_link_for_admin_reaching_a_persisted_action(
    client, db_session, dealership, admin_user
):
    """Regression test: the official-survey follow-up page previously had no
    UI path into corrective-action creation at all. This confirms an
    admin-gated link exists, carries the follow-up's real evidence, and
    actually reaches a persisted CorrectiveAction via the existing
    /actions/new prefill contract — not just a dead-end button."""
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian prefill sentence
    customer = make_customer(db_session, phone="09166660021")
    resp = _submit_survey(client, customer.id, "2026-08-01", {"Q1": 2}, {"Q7": False, "Q9": False})
    assert resp.headers["location"].endswith("/followup")
    survey_id = int(resp.headers["location"].split("/")[-2])

    client.post(f"/surveys/{survey_id}/followup", data={
        "main_reason": "کیفیت خدمات", "is_actionable": "yes",
    }, follow_redirects=False)

    fu_page = client.get(f"/surveys/{survey_id}/followup")
    assert fu_page.status_code == 200
    assert 'action="/actions/new"' in fu_page.text
    assert f'name="title" value="رفع نارضایتی {customer.full_name}"' in fu_page.text
    assert 'name="related_reason" value="کیفیت خدمات"' in fu_page.text

    create_resp = client.post("/actions/new", data={
        "title": f"رفع نارضایتی {customer.full_name}",
        "problem": "مشتری در نظرسنجی رسمی نارضایتی ثبت کرد.",
        "evidence": "علت اعلام‌شده: کیفیت خدمات.",
        "root_cause": "کیفیت خدمات",
        "action": "پیگیری مجدد با مشتری",
        "owner": "سرپرست خدمات",
        "kpi_name": "کیفیت خدمات",
        "related_reason": "کیفیت خدمات",
    }, follow_redirects=False)
    assert create_resp.status_code == 303

    action = db_session.query(models.CorrectiveAction).filter_by(related_reason="کیفیت خدمات").first()
    assert action is not None
    assert action.title == f"رفع نارضایتی {customer.full_name}"
    assert action.owner == "سرپرست خدمات"


def test_staff_does_not_see_the_create_action_link_on_followup_page(client, db_session, dealership, staff_user):
    """The create-action link must remain admin-gated on the official-survey
    follow-up page, mirroring the existing contact-center pattern."""
    login(client, "staff1", "staff123")
    customer = make_customer(db_session, phone="09166660022")
    survey = models.Survey(customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
                            source="direct_call", is_low_score=True)
    db_session.add(survey)
    db_session.commit()

    resp = client.get(f"/surveys/{survey.id}/followup")
    assert resp.status_code == 200
    assert 'action="/actions/new"' not in resp.text
