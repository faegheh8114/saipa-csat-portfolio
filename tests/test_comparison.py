"""Section 9/10: company-vs-dealership comparison and month-boundary correctness."""
import datetime as dt

from app import analytics, models
from tests.conftest import make_customer, make_survey


def test_negative_gap_means_dealership_worse_not_a_strength(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330001")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q1": 6})
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code=None, csi=8.1, csat=81.0))
    db_session.commit()

    data = analytics.company_vs_dealership(db_session, "2026-08")
    overall = next(r for r in data["rows"] if r["code"] is None)
    assert overall["company"] == 8.1
    assert overall["dealership"] == 6.0
    assert overall["diff"] == -2.1
    assert overall in data["largest_negative_gaps"]
    # A negative gap must never be reported among the "dealership is better" rows
    assert all(r["diff"] > 0 for r in data["largest_positive_gaps"])


def test_positive_gap_means_dealership_better(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330002")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q1": 9.5})
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code=None, csi=8.1, csat=81.0))
    db_session.commit()

    data = analytics.company_vs_dealership(db_session, "2026-08")
    overall = next(r for r in data["rows"] if r["code"] is None)
    assert overall["diff"] > 0
    assert overall in data["largest_positive_gaps"]
    assert overall not in data["largest_negative_gaps"]


def test_missing_company_data_produces_no_overall_row_not_fabricated(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330003")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q1": 7})
    # No MonthlyCompanyResult row inserted at all for this month.
    data = analytics.company_vs_dealership(db_session, "2026-08")
    overall_rows = [r for r in data["rows"] if r["code"] is None]
    assert overall_rows == []  # must not invent a company number to compare against


def test_per_question_gap_only_computed_when_both_sides_have_data(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330004")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q13": 8})
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code="Q13", score=8.5))
    # Q14: company provided a score, dealership has none this month.
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code="Q14", score=7.9))
    db_session.commit()

    data = analytics.company_vs_dealership(db_session, "2026-08")
    q13 = next(r for r in data["rows"] if r["code"] == "Q13")
    q14 = next(r for r in data["rows"] if r["code"] == "Q14")
    assert q13["diff"] == round(8.0 - 8.5, 2)
    assert q14["dealership"] is None
    assert q14["diff"] is None  # never fabricate a gap when one side has no data


def test_month_boundary_july_report_excludes_august_survey(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330005")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 7, 31), answers={"Q1": 5})
    c2 = make_customer(db_session, phone="09133330006")
    make_survey(db_session, c2, dealership, survey_date=dt.date(2026, 8, 1), answers={"Q1": 9})
    db_session.add(models.MonthlyCompanyResult(year_month="2026-07", question_code=None, csi=8.0, csat=80.0))
    db_session.commit()

    data = analytics.company_vs_dealership(db_session, "2026-07")
    overall = next(r for r in data["rows"] if r["code"] is None)
    assert overall["dealership"] == 5.0  # only the July 31 survey, not the Aug 1 one


def test_month_boundary_handles_february_and_leap_year(db_session, dealership):
    c1 = make_customer(db_session, phone="09133330007")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2024, 2, 29), answers={"Q1": 7})  # leap day
    c2 = make_customer(db_session, phone="09133330008")
    make_survey(db_session, c2, dealership, survey_date=dt.date(2024, 3, 1), answers={"Q1": 1})
    db_session.add(models.MonthlyCompanyResult(year_month="2024-02", question_code=None, csi=8.0, csat=80.0))
    db_session.commit()

    data = analytics.company_vs_dealership(db_session, "2024-02")
    overall = next(r for r in data["rows"] if r["code"] is None)
    assert overall["dealership"] == 7.0  # Feb 29 included, March 1 excluded
