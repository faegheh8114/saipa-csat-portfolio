"""Phase 3 / Blocker 2: Jalali presentation layer — conversion correctness,
month-boundary handling, leap years, and integration with the comparison
module via a Jalali month selection."""
import datetime as dt

import pytest

from app import jalali, analytics, models
from tests.conftest import login, make_customer, make_survey, set_lang


# ---- Jalali month -> Gregorian month conversion ----
def test_jalali_month_to_gregorian_matches_known_example():
    # The example given in the spec: 1405/05 (Mordad) resolves into 2026-08.
    assert jalali.jalali_month_to_gregorian_year_month(1405, 5) == "2026-08"


def test_jalali_month_to_gregorian_covers_all_twelve_months_consistently():
    seen = set()
    for jm in range(1, 13):
        ym = jalali.jalali_month_to_gregorian_year_month(1405, jm)
        seen.add(ym)
    assert len(seen) == 12  # each Jalali month maps to a distinct Gregorian month


# ---- Gregorian -> Jalali display ----
def test_gregorian_to_jalali_label_round_trips_with_month_resolution():
    for jm in range(1, 13):
        ym = jalali.jalali_month_to_gregorian_year_month(1405, jm)
        back_jy, back_jm = jalali.gregorian_year_month_to_jalali_year_month(ym)
        assert (back_jy, back_jm) == (1405, jm)


def test_to_jalali_str_and_label_are_none_safe():
    assert jalali.to_jalali_str(None) is None
    assert jalali.to_jalali_label(None) is None


def test_to_jalali_str_uses_persian_digits_by_default():
    s = jalali.to_jalali_str(dt.date(2026, 8, 1))
    assert all(c in "۰۱۲۳۴۵۶۷۸۹/" for c in s)


def test_to_jalali_str_can_use_latin_digits():
    s = jalali.to_jalali_str(dt.date(2026, 8, 1), persian_digits=False)
    assert s == "1405/05/10"


def test_to_jalali_str_accepts_datetime_not_just_date():
    s = jalali.to_jalali_str(dt.datetime(2026, 8, 1, 14, 30), persian_digits=False)
    assert s == "1405/05/10"


# ---- Month boundaries ----
def test_jalali_month_boundaries_span_two_gregorian_months():
    start, end = jalali.jalali_month_gregorian_range(1405, 5)  # Mordad
    assert start == dt.date(2026, 7, 23)
    assert end == dt.date(2026, 8, 22)
    assert start.month != end.month  # genuinely straddles a Gregorian month boundary


def test_gregorian_year_month_label_anchors_correctly_for_short_february():
    # February (28/29 days) must not crash the "anchor at day 16" rule.
    label = jalali.gregorian_year_month_to_jalali_label("2026-02")
    assert label  # just must not raise, and must produce something


# ---- Leap year behavior ----
def test_jalali_leap_year_esfand_has_30_days():
    # 1403 is a Jalali leap year, so day 30 of Esfand (month 12) is a real date
    # and must convert cleanly through our API.
    import jdatetime
    assert jdatetime.date(1403, 1, 1).isleap()
    day30 = jdatetime.date(1403, 12, 30).togregorian()
    assert day30 is not None
    g = jalali.jalali_month_to_gregorian_year_month(1403, 12)
    assert g  # must not raise for a leap-year month


def test_gregorian_leap_day_converts_to_jalali_without_error():
    label = jalali.to_jalali_str(dt.date(2024, 2, 29))  # Gregorian leap day
    assert label is not None


# ---- Invalid Jalali date handling ----
def test_invalid_jalali_month_number_rejected():
    with pytest.raises(ValueError):
        jalali.jalali_month_to_gregorian_year_month(1405, 13)
    with pytest.raises(ValueError):
        jalali.jalali_month_to_gregorian_year_month(1405, 0)


def test_invalid_jalali_year_rejected():
    with pytest.raises(ValueError):
        jalali.jalali_month_to_gregorian_year_month(50, 5)  # absurd year


def test_parse_jalali_year_month_accepts_multiple_formats():
    assert jalali.parse_jalali_year_month("1405/05") == (1405, 5)
    assert jalali.parse_jalali_year_month("1405-05") == (1405, 5)
    assert jalali.parse_jalali_year_month("۱۴۰۵/۰۵") == (1405, 5)  # Persian digits


def test_parse_jalali_year_month_rejects_garbage():
    for bad in ["", "not a date", "1405", "1405/05/01", "1405/13"]:
        with pytest.raises(ValueError):
            jalali.parse_jalali_year_month(bad)


# ---- Persian month filtering / company comparison using a Jalali month ----
def test_company_result_form_accepts_jalali_month_and_resolves_correct_gregorian_month(
    client, db_session, dealership, admin_user,
):
    login(client, "admin", "admin123")
    # Mordad 1405 -> 2026-08 per the documented anchor rule.
    resp = client.post("/comparison/company-result/new", data={
        "jalali_year": "1405", "jalali_month": "5", "csi": "8.1", "csat": "81",
    }, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/comparison?year_month=2026-08"
    row = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row.csi == 8.1


def test_comparison_finds_dealership_surveys_for_jalali_selected_month(
    client, db_session, dealership, admin_user,
):
    # Dealership surveys logged in Gregorian August 2026 (= Mordad 1405 per the anchor rule).
    c1 = make_customer(db_session, phone="09211110001")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q1": 6})
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code=None, csi=8.1, csat=81.0))
    db_session.commit()

    login(client, "admin", "admin123")
    # An admin picking Mordad 1405 in the company-result form must land on
    # a comparison page that actually contains this dealership survey.
    resolved_ym = jalali.jalali_month_to_gregorian_year_month(1405, 5)
    resp = client.get(f"/comparison?year_month={resolved_ym}")
    assert resp.status_code == 200
    assert "6.0" in resp.text  # dealership CSI for that month
    assert "8.1" in resp.text  # company CSI for that month


def test_invalid_jalali_month_in_company_result_form_shows_error_not_crash(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    resp = client.post("/comparison/company-result/new", data={
        "jalali_year": "1405", "jalali_month": "13", "csi": "8.1",
    })
    assert resp.status_code == 400
    assert "نامعتبر" in resp.text


def test_monthly_report_accepts_jalali_month_selection(client, db_session, dealership, admin_user):
    c1 = make_customer(db_session, phone="09211110002")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 5), answers={"Q1": 7})
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian month name
    resp = client.get("/reports?jalali_year=1405&jalali_month=5")
    assert resp.status_code == 200
    assert "مرداد" in resp.text


def test_monthly_report_invalid_jalali_month_falls_back_gracefully(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/reports?jalali_year=1405&jalali_month=99")
    assert resp.status_code == 200  # never a 500 — falls back to current month with an error banner
    assert "نامعتبر" in resp.text


# ---- parse_jalali_date: full Y/M/D input parsing (used by the ALT importer) ----

def test_parse_jalali_date_matches_known_example():
    # 1405/05/12 (Mordad) is within the Mordad 1405 -> 2026-08 window used
    # elsewhere in this file; the exact Gregorian date is a fixed calendar fact.
    assert jalali.parse_jalali_date("1405/05/12") == dt.date(2026, 8, 3)


def test_parse_jalali_date_accepts_dash_separator():
    assert jalali.parse_jalali_date("1405-05-12") == jalali.parse_jalali_date("1405/05/12")


def test_parse_jalali_date_accepts_persian_digits():
    assert jalali.parse_jalali_date("۱۴۰۵/۰۵/۱۲") == jalali.parse_jalali_date("1405/05/12")


def test_parse_jalali_date_rejects_empty_string():
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("")


def test_parse_jalali_date_rejects_wrong_segment_count():
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("1405/05")  # missing day


def test_parse_jalali_date_rejects_out_of_range_month():
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("1405/13/01")


def test_parse_jalali_date_rejects_day_that_does_not_exist_in_that_month():
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("1405/07/31")  # Mehr (month 7) has only 30 days
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("1405/12/30")  # Esfand: 1405 is not a leap year, so no 30th day


def test_parse_jalali_date_rejects_year_outside_plausible_range():
    with pytest.raises(ValueError):
        jalali.parse_jalali_date("2026/08/03")  # a Gregorian-looking year, not a Jalali one
