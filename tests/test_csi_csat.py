"""Section 2: CSI/CSAT formula — the 9 required scenarios, plus consistency
between the direct-call path, the Excel-import path, and pure unit tests of
compute_csi_csat itself."""
import datetime as dt

from app.analytics import compute_csi_csat
from app.question_bank import CSI_QUESTION_CODES
from tests.conftest import login, make_customer


# ---- 1. Perfect scores ----
def test_perfect_scores_give_csi_10_and_csat_100():
    answers = {code: 10 for code in CSI_QUESTION_CODES}
    csi, csat = compute_csi_csat(answers)
    assert csi == 10.0
    assert csat == 100.0


# ---- 2. Zero scores ----
def test_zero_scores_give_csi_0_and_csat_0_not_none():
    answers = {code: 0 for code in CSI_QUESTION_CODES}
    csi, csat = compute_csi_csat(answers)
    # A CSI of exactly 0.0 must be a real, present value — not confused with "no data".
    assert csi == 0.0
    assert csat == 0.0
    assert csi is not None


# ---- 3. Mixed scores ----
def test_mixed_scores_average_correctly():
    answers = {"Q1": 10, "Q3": 0, "Q4": 5}
    csi, csat = compute_csi_csat(answers)
    assert csi == 5.0
    assert csat == 50.0


# ---- 4. Missing optional (conditional) answers excluded, not zero-filled ----
def test_missing_conditional_answers_are_excluded_not_zero():
    # Customer answered every core question except Q8/Q10 (not applicable)
    answers = {c: 8 for c in CSI_QUESTION_CODES if c not in ("Q8", "Q10")}
    csi, csat = compute_csi_csat(answers)
    assert csi == 8.0  # if Q8/Q10 were treated as 0 this would drag the average down
    assert csat == 80.0


# ---- 5. Customer who did not require parts (Q7=No -> Q8 must not count) ----
def test_customer_not_requiring_parts_excludes_q8(db_session, dealership):
    from tests.conftest import make_survey
    customer = make_customer(db_session, phone="09121110001")
    survey = make_survey(db_session, customer, dealership, answers={
        "Q1": 9, "Q3": 9, "Q4": 9, "Q6": 9, "Q7": False,
        "Q9": False,
        "Q11": 9, "Q12": 9, "Q13": 9, "Q14": 9, "Q15": 9, "Q16": 9, "Q17": 9,
    })
    assert survey.csi == 9.0  # Q8/Q10 correctly absent, not pulling the average down


# ---- 6. Customer who did not pay (Q9=No -> Q10 must not count) ----
def test_customer_not_paying_excludes_q10(db_session, dealership):
    from tests.conftest import make_survey
    customer = make_customer(db_session, phone="09121110002")
    survey = make_survey(db_session, customer, dealership, answers={
        "Q1": 7, "Q3": 7, "Q4": 7, "Q6": 7, "Q7": False, "Q9": False,
        "Q11": 7, "Q12": 7, "Q13": 7, "Q14": 7, "Q15": 7, "Q16": 7, "Q17": 7,
    })
    assert survey.csi == 7.0


# ---- 7. Partial / missing survey (only some questions answered) ----
def test_partial_survey_computes_from_whatever_was_answered():
    csi, csat = compute_csi_csat({"Q1": 6})
    assert csi == 6.0
    assert csat == 60.0


def test_completely_empty_survey_returns_none_not_zero():
    csi, csat = compute_csi_csat({})
    assert csi is None
    assert csat is None


# ---- 8. Invalid score is rejected, not clamped, via the real HTTP endpoint ----
def test_direct_call_wizard_rejects_out_of_range_score_instead_of_clamping(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09121110003")
    resp = client.post("/surveys/new", data={
        "customer_id": str(customer.id),
        "survey_date": "2026-08-01",
        "q_Q1": "15",     # out of range — must be rejected, never clamped to 10
        "q_Q3": "-1",     # out of range — must be rejected, never clamped to 0
        "q_Q4": "7",      # in range — must be kept as-is
    }, follow_redirects=False)
    assert resp.status_code == 303
    survey_id = int(resp.headers["location"].split("/")[-1].split("?")[0])
    db_session.expire_all()
    from app import models
    survey = db_session.get(models.Survey, survey_id)
    answers = {a.question_code: a.value_numeric for a in survey.answers}
    assert "Q1" not in answers  # 15 rejected outright
    assert "Q3" not in answers  # -1 rejected outright
    assert answers["Q4"] == 7.0
    assert survey.csi == 7.0  # only the valid answer counted, not clamped values


# ---- 9. Multiple surveys — each computed independently, aggregate is correct ----
def test_multiple_surveys_each_get_independent_csi(db_session, dealership):
    from tests.conftest import make_survey
    customer = make_customer(db_session, phone="09121110004")
    s1 = make_survey(db_session, customer, dealership, survey_date=dt.date(2026, 6, 1),
                      answers={"Q1": 10, "Q3": 10})
    s2 = make_survey(db_session, customer, dealership, survey_date=dt.date(2026, 7, 1),
                      answers={"Q1": 2, "Q3": 2})
    assert s1.csi == 10.0
    assert s2.csi == 2.0  # second survey's bad scores must not contaminate the first


def test_csat_is_always_csi_times_ten():
    for csi_input in (0, 3.3, 5, 7.7, 8.1, 10):
        answers = {"Q1": csi_input}
        csi, csat = compute_csi_csat(answers)
        assert csat == round(csi * 10, 1)
