"""Section 7/8: corrective action measurement outcomes and evidence-grounded
recommendation generation (no unsupported numeric claims, no bare causation)."""
import datetime as dt

from app import analytics, models
from app.corrective_actions import generate_suggestions
from tests.conftest import make_customer, make_survey


def _action(db_session, baseline=6.4, target=7.8):
    a = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o",
        kpi_name="k", baseline_value=baseline, target_value=target, status="در حال اجرا",
    )
    db_session.add(a)
    db_session.commit()
    db_session.refresh(a)
    return a


def _measure(db_session, action, value, days_after=10):
    db_session.add(models.ActionFollowUp(
        action_id=action.id, measured_date=dt.date.today() + dt.timedelta(days=days_after), measured_value=value,
    ))
    db_session.commit()


# ---- 1. Target achieved ----
def test_target_achieved(db_session):
    a = _action(db_session, baseline=6.4, target=7.8)
    _measure(db_session, a, 7.9)
    effect = analytics.action_effectiveness(a)
    assert effect["target_achieved"] is True
    assert effect["improvement"] == round(7.9 - 6.4, 2)


# ---- 2. Target not achieved (no improvement) ----
def test_target_not_achieved_no_improvement(db_session):
    a = _action(db_session, baseline=6.4, target=7.8)
    _measure(db_session, a, 6.4)
    effect = analytics.action_effectiveness(a)
    assert effect["target_achieved"] is False
    assert effect["improvement"] == 0.0


# ---- 3. Improved but target not achieved — must NOT be labeled success ----
def test_improved_but_target_not_achieved_is_not_success(db_session):
    a = _action(db_session, baseline=6.4, target=7.8)
    _measure(db_session, a, 6.7)
    effect = analytics.action_effectiveness(a)
    assert effect["improvement"] == round(6.7 - 6.4, 2)
    assert effect["improvement"] > 0
    assert effect["target_achieved"] is False  # the critical distinction


# ---- 4. No improvement (flat) ----
def test_no_improvement_flat(db_session):
    a = _action(db_session, baseline=5.0, target=6.0)
    _measure(db_session, a, 5.0)
    effect = analytics.action_effectiveness(a)
    assert effect["improvement"] == 0.0
    assert effect["target_achieved"] is False


# ---- 5. Regression (got worse) ----
def test_regression_negative_improvement(db_session):
    a = _action(db_session, baseline=6.0, target=7.5)
    _measure(db_session, a, 4.5)
    effect = analytics.action_effectiveness(a)
    assert effect["improvement"] == -1.5
    assert effect["target_achieved"] is False


def test_effectiveness_with_no_measurements_yet_reports_none(db_session):
    a = _action(db_session, baseline=6.0, target=7.5)
    effect = analytics.action_effectiveness(a)
    assert effect["latest"] is None
    assert effect["improvement"] is None
    assert effect["target_achieved"] is None  # not False — genuinely unknown, not "failed"


def test_effectiveness_uses_the_most_recent_measurement_not_the_first(db_session):
    a = _action(db_session, baseline=6.0, target=7.5)
    _measure(db_session, a, 6.5, days_after=5)
    _measure(db_session, a, 7.9, days_after=20)
    effect = analytics.action_effectiveness(a)
    assert effect["latest"] == 7.9
    assert effect["target_achieved"] is True


# ---- Suggestion generation: every numeric claim traces to real DB data ----
def test_suggestions_only_use_real_computed_numbers(db_session, dealership):
    c1 = make_customer(db_session, phone="09144440001")
    c2 = make_customer(db_session, phone="09144440002")
    make_survey(db_session, c1, dealership, answers={"Q4": 3, "Q1": 5})
    make_survey(db_session, c2, dealership, answers={"Q4": 5, "Q1": 5})

    suggestions = generate_suggestions(db_session, top_n=5)
    assert suggestions  # something was generated from the low Q4 score

    avgs = analytics.question_averages(db_session)
    for s in suggestions:
        code = s["related_question_code"]
        # baseline_value in the suggestion must exactly equal the real DB average
        assert s["baseline_value"] == avgs[code]["avg"]
        # the evidence sentence must actually contain that same number
        assert str(avgs[code]["avg"]) in s["evidence"]


def test_suggestions_hedge_root_cause_when_no_corroborating_followup_data(db_session, dealership):
    c1 = make_customer(db_session, phone="09144440003")
    make_survey(db_session, c1, dealership, answers={"Q4": 2})
    # No InternalFollowUp rows exist at all — nothing corroborates the Q4->reason link.
    suggestions = generate_suggestions(db_session, top_n=3)
    q4_suggestion = next(s for s in suggestions if s["related_question_code"] == "Q4")
    assert "هنوز پیگیری داخلی ثبت‌شده‌ای این ارتباط را تأیید نکرده" in q4_suggestion["root_cause"]


def test_suggestions_do_not_claim_unqualified_causation_language(db_session, dealership):
    c1 = make_customer(db_session, phone="09144440004")
    make_survey(db_session, c1, dealership, answers={"Q4": 2})
    suggestions = generate_suggestions(db_session, top_n=3)
    banned_phrases = ["علت قطعی", "ثابت شده که", "قطعاً باعث"]
    for s in suggestions:
        for field in ("problem", "evidence", "root_cause"):
            for phrase in banned_phrases:
                assert phrase not in s[field]


def test_suggestions_never_fire_for_questions_nobody_answered(db_session, dealership):
    # Empty database: no surveys at all.
    suggestions = generate_suggestions(db_session, top_n=5)
    assert suggestions == []
