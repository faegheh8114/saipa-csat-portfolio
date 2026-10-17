"""Section 3: question-by-question analytics must respect conditional
applicability — Q8 only among Q7=Yes respondents, Q10 only among Q9=Yes payers."""
from app import analytics
from tests.conftest import make_customer, make_survey


def test_q8_average_only_counts_respondents_who_needed_parts(db_session, dealership):
    c1 = make_customer(db_session, phone="09122220001")
    c2 = make_customer(db_session, phone="09122220002")
    c3 = make_customer(db_session, phone="09122220003")

    # Needed parts, rated the parts-follow-up question
    make_survey(db_session, c1, dealership, answers={"Q1": 8, "Q7": True, "Q8": 4})
    make_survey(db_session, c2, dealership, answers={"Q1": 8, "Q7": True, "Q8": 8})
    # Did NOT need parts — Q8 must never be stored/counted for this respondent
    make_survey(db_session, c3, dealership, answers={"Q1": 8, "Q7": False})

    avgs = analytics.question_averages(db_session)
    assert avgs["Q8"]["n"] == 2
    assert avgs["Q8"]["avg"] == 6.0  # (4 + 8) / 2, never diluted by the non-applicable respondent


def test_q10_average_only_counts_customers_who_paid(db_session, dealership):
    c1 = make_customer(db_session, phone="09122220004")
    c2 = make_customer(db_session, phone="09122220005")

    make_survey(db_session, c1, dealership, answers={"Q1": 8, "Q9": True, "Q10": 3})
    make_survey(db_session, c2, dealership, answers={"Q1": 8, "Q9": False})

    avgs = analytics.question_averages(db_session)
    assert avgs["Q10"]["n"] == 1
    assert avgs["Q10"]["avg"] == 3.0


def test_question_averages_report_count_min_style_stats(db_session, dealership):
    c1 = make_customer(db_session, phone="09122220006")
    c2 = make_customer(db_session, phone="09122220007")
    c3 = make_customer(db_session, phone="09122220008")
    make_survey(db_session, c1, dealership, answers={"Q13": 2})
    make_survey(db_session, c2, dealership, answers={"Q13": 5})
    make_survey(db_session, c3, dealership, answers={"Q13": 9})

    avgs = analytics.question_averages(db_session)
    assert avgs["Q13"]["n"] == 3
    assert avgs["Q13"]["avg"] == round((2 + 5 + 9) / 3, 2)


def test_unanswered_question_has_none_average_not_zero(db_session, dealership):
    c1 = make_customer(db_session, phone="09122220009")
    make_survey(db_session, c1, dealership, answers={"Q1": 8})  # Q14 never answered by anyone
    avgs = analytics.question_averages(db_session)
    assert avgs["Q14"]["n"] == 0
    assert avgs["Q14"]["avg"] is None


def test_lowest_scoring_questions_excludes_unanswered(db_session, dealership):
    c1 = make_customer(db_session, phone="09122220010")
    make_survey(db_session, c1, dealership, answers={"Q1": 3})
    lowest = analytics.lowest_scoring_questions(db_session, top_n=20)
    codes = [item["code"] for item in lowest]
    assert "Q1" in codes
    assert "Q14" not in codes  # never answered, must not appear as a fabricated "0"


def test_dissatisfaction_reasons_date_filtering_excludes_other_months(db_session, dealership):
    import datetime as dt
    from app import models
    c1 = make_customer(db_session, phone="09122220011")
    july_survey = make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 7, 15), answers={"Q1": 2})
    db_session.add(models.InternalFollowUp(survey_id=july_survey.id, main_reason="هزینه"))

    c2 = make_customer(db_session, phone="09122220012")
    aug_survey = make_survey(db_session, c2, dealership, survey_date=dt.date(2026, 8, 15), answers={"Q1": 2})
    db_session.add(models.InternalFollowUp(survey_id=aug_survey.id, main_reason="کیفیت خدمات"))
    db_session.commit()

    july_reasons = analytics.dissatisfaction_reasons(db_session, date_from=dt.date(2026, 7, 1), date_to=dt.date(2026, 7, 31))
    assert [r["reason"] for r in july_reasons] == ["هزینه"]

    aug_reasons = analytics.dissatisfaction_reasons(db_session, date_from=dt.date(2026, 8, 1), date_to=dt.date(2026, 8, 31))
    assert [r["reason"] for r in aug_reasons] == ["کیفیت خدمات"]

    all_time_reasons = {r["reason"] for r in analytics.dissatisfaction_reasons(db_session)}
    assert all_time_reasons == {"هزینه", "کیفیت خدمات"}
