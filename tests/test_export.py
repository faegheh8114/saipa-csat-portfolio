"""Excel export must round-trip real data unchanged, and must be gated by
auth like every other page (it was previously untested and untouched by
the RBAC parametrizations)."""
import io
import datetime as dt

import pandas as pd

from app import models
from tests.conftest import login, make_customer, make_survey


def test_export_surveys_unauthenticated_is_redirected_to_login(client):
    resp = client.get("/export/surveys", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_export_surveys_contains_only_direct_call_data_with_correct_scores(
    client, db_session, dealership, admin_user
):
    direct = make_customer(db_session, name="مشتری مستقیم", phone="09190000001")
    make_survey(db_session, direct, dealership, answers={"Q1": 8, "Q3": 7})

    imported = make_customer(db_session, name="مشتری وارداتی", phone="09190000002")
    make_survey(db_session, imported, dealership, source="company_import", answers={"Q1": 9})

    login(client, "admin", "admin123")
    resp = client.get("/export/surveys")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    df = pd.read_excel(io.BytesIO(resp.content))
    # Only the direct_call survey must appear — company_import rows are a
    # separate data source and must never leak into this export.
    assert len(df) == 1
    assert df.iloc[0]["customer"] == "مشتری مستقیم"
    assert df.iloc[0]["Q1"] == 8.0
    assert df.iloc[0]["Q3"] == 7.0
    assert "مشتری وارداتی" not in df["customer"].values


def test_export_followups_contains_internal_data_not_official_answers(
    client, db_session, dealership, admin_user
):
    customer = make_customer(db_session, phone="09190000003")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 2})
    fu = models.InternalFollowUp(
        survey_id=survey.id, main_reason="تأخیر در تعمیر",
        followup_result="حل شد", followup_score=8.0,
    )
    db_session.add(fu)
    db_session.commit()

    login(client, "admin", "admin123")
    resp = client.get("/export/followups")
    assert resp.status_code == 200

    df = pd.read_excel(io.BytesIO(resp.content))
    assert len(df) == 1
    assert df.iloc[0]["علت اصلی"] == "تأخیر در تعمیر"
    assert df.iloc[0]["نتیجه"] == "حل شد"
    # The official Q1 score must not appear as a column in the internal export.
    assert "Q1" not in df.columns


def test_export_actions_contains_kpi_and_status(client, db_session, admin_user):
    ca = models.CorrectiveAction(
        title="بهبود رضایت از زمان تعمیر", problem="p", evidence="e", root_cause="r",
        action="a", owner="واحد فنی", kpi_name="میانگین Q4", baseline_value=6.0,
        target_value=8.0, status="در حال اجرا",
    )
    db_session.add(ca)
    db_session.commit()

    login(client, "admin", "admin123")
    resp = client.get("/export/actions")
    assert resp.status_code == 200

    df = pd.read_excel(io.BytesIO(resp.content))
    assert len(df) == 1
    assert df.iloc[0]["عنوان"] == "بهبود رضایت از زمان تعمیر"
    assert df.iloc[0]["پایه"] == 6.0
    assert df.iloc[0]["هدف"] == 8.0
    assert df.iloc[0]["وضعیت"] == "در حال اجرا"


def test_export_surveys_with_no_data_returns_empty_but_valid_workbook(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/export/surveys")
    assert resp.status_code == 200
    df = pd.read_excel(io.BytesIO(resp.content))
    assert len(df) == 0  # no fabricated rows when there is nothing to export
