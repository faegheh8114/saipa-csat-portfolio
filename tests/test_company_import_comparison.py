"""Phase 3 / Blocker 1: Excel import must populate MonthlyCompanyResult
(the single source the Comparison module and monthly report read from),
using the exact same CSI/CSAT formula as the dealership side, without ever
fabricating data or silently overwriting an existing month."""
import datetime as dt
import io

import pandas as pd

from app import analytics, importer, models
from tests.conftest import login, make_customer, make_survey

MAPPING_BASE = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date"}


def _import(client, admin_user, rows, extra_mapping=None):
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)
    login(client, "admin", "admin123")
    up = client.post("/import", files={"file": ("company.xlsx", buf.read(),
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, follow_redirects=False)
    assert up.status_code == 303
    import_id = up.headers["location"].split("/")[-1]

    mapping = dict(MAPPING_BASE)
    mapping.update(extra_mapping or {code: code for code in rows[0] if code.startswith("Q")})
    form_data = {f"map_{i}": mapping.get(col, "") for i, col in enumerate(df.columns)}
    resp = client.post(f"/import/commit/{import_id}", data=form_data, follow_redirects=False)
    assert resp.status_code == 200
    return resp


# ---- 1. Import valid company Excel ----
def test_import_valid_company_excel_creates_survey_rows(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000001", "تاریخ مراجعه": "2026-08-05", "Q1": 8},
        {"نام مشتری": "ب", "شماره تماس": "0920000002", "تاریخ مراجعه": "2026-08-10", "Q1": 6},
    ])
    assert db_session.query(models.Survey).filter_by(source="company_import").count() == 2


# ---- 2. Company result appears in Comparison ----
def test_company_result_appears_in_comparison_after_import(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000003", "تاریخ مراجعه": "2026-08-05", "Q1": 8},
        {"نام مشتری": "ب", "شماره تماس": "0920000004", "تاریخ مراجعه": "2026-08-10", "Q1": 6},
    ])
    row = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row.csi == 7.0  # mean of 8.0 and 6.0

    data = analytics.company_vs_dealership(db_session, "2026-08")
    overall = next(r for r in data["rows"] if r["code"] is None)
    assert overall["company"] == 7.0


# ---- 3. Company CSI equals value independently calculated from imported answers ----
def test_company_csi_matches_independent_calculation(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000005", "تاریخ مراجعه": "2026-08-01", "Q1": 9, "Q3": 7},
        {"نام مشتری": "ب", "شماره تماس": "0920000006", "تاریخ مراجعه": "2026-08-02", "Q1": 5, "Q3": 3},
    ])
    # Independently recompute from the raw imported SurveyAnswer rows.
    surveys = db_session.query(models.Survey).filter_by(source="company_import").all()
    expected_csi = round(sum(s.csi for s in surveys) / len(surveys), 2)

    stored = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert stored.csi == expected_csi


# ---- 4. Company CSAT equals CSI x 10 ----
def test_company_csat_equals_csi_times_ten(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000007", "تاریخ مراجعه": "2026-08-01", "Q1": 7},
    ])
    stored = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert stored.csat == round(stored.csi * 10, 1)


# ---- 5. Conditional Q8/Q10 logic respected in the resulting company result ----
def test_conditional_q8_excluded_from_company_aggregate(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000008", "تاریخ مراجعه": "2026-08-01", "Q1": 8, "Q7": "خیر", "Q8": 2},
    ], extra_mapping={"Q1": "Q1", "Q7": "Q7", "Q8": "Q8"})
    q8_row = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code="Q8").first()
    assert q8_row is None  # Q7 wasn't "yes" -> Q8 must never enter the company aggregate


# ---- 6. Re-importing the same month does not create duplicate company results ----
def test_reimport_same_month_does_not_duplicate_company_result(client, db_session, dealership, admin_user):
    rows = [{"نام مشتری": "الف", "شماره تماس": "0920000009", "تاریخ مراجعه": "2026-08-01", "Q1": 8}]
    _import(client, admin_user, rows)
    _import(client, admin_user, rows)  # identical file, re-uploaded
    count = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).count()
    assert count == 1


# ---- 7. Existing company result is not silently overwritten ----
def test_existing_company_result_is_not_silently_overwritten_by_import(client, db_session, dealership, admin_user):
    db_session.add(models.MonthlyCompanyResult(year_month="2026-08", question_code=None, csi=8.1, csat=81.0))
    db_session.commit()

    resp = _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000010", "تاریخ مراجعه": "2026-08-01", "Q1": 2},
    ])
    # Existing value must be untouched right after commit — no auto-overwrite.
    row = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row.csi == 8.1
    assert "پیش‌تر یک نتیجه رسمی شرکت ثبت شده است" in resp.text

    # Explicit "cancel" must leave it untouched.
    cancel_resp = client.post("/import/apply-company-result", data={"year_month": "2026-08", "action": "cancel"})
    assert cancel_resp.status_code == 200
    row2 = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row2.csi == 8.1

    # Explicit "replace" must apply the new computed value.
    replace_resp = client.post("/import/apply-company-result", data={"year_month": "2026-08", "action": "replace"})
    assert replace_resp.status_code == 200
    row3 = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row3.csi == 2.0


# ---- 8. Invalid rows do not contaminate the company result ----
def test_invalid_rows_do_not_contaminate_company_result(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000011", "تاریخ مراجعه": "2026-08-01", "Q1": 9},
        {"نام مشتری": "ب", "شماره تماس": "0920000012", "تاریخ مراجعه": "2026-08-02", "Q1": 15},  # invalid, must be skipped
    ])
    row = db_session.query(models.MonthlyCompanyResult).filter_by(year_month="2026-08", question_code=None).one()
    assert row.csi == 9.0  # only the valid row counted, 15 never entered the average


# ---- 9. Missing company data produces no fabricated comparison ----
def test_no_company_data_means_no_fabricated_comparison(db_session, dealership):
    c1 = make_customer(db_session, phone="09200000013")
    make_survey(db_session, c1, dealership, survey_date=dt.date(2026, 8, 1), answers={"Q1": 7})
    data = analytics.company_vs_dealership(db_session, "2026-08")
    overall_rows = [r for r in data["rows"] if r["code"] is None]
    assert overall_rows == []


# ---- 10. Dashboard and monthly report see the same company result ----
def test_dashboard_and_report_see_same_company_result(client, db_session, dealership, admin_user):
    _import(client, admin_user, [
        {"نام مشتری": "الف", "شماره تماس": "0920000014", "تاریخ مراجعه": "2026-08-01", "Q1": 6.5},
    ])
    login(client, "admin", "admin123")
    dash = client.get("/")
    report = client.get("/reports?year_month=2026-08")
    assert dash.status_code == 200 and report.status_code == 200
    # Both must reflect the same stored MonthlyCompanyResult value, not two computations.
    assert "6.5" in dash.text
    assert "6.5" in report.text
