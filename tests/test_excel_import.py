"""Section 11: Excel import validation and commit — invalid rows must be
skipped, never silently coerced (15 must never become 10, -1 must never
become 0), and conditional Q8/Q10 must respect Q7/Q9 during import too."""
import io

import pandas as pd
import pytest

from app import importer, models


def _xlsx_bytes(rows):
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
    return buf.getvalue()


def test_score_above_10_is_rejected_not_clamped(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "الف", "شماره تماس": "0910000001", "تاریخ مراجعه": "2026-08-01", "Q1": 15}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 1

    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 0
    assert result["skipped"] == 1
    surveys = db_session.query(models.Survey).all()
    assert surveys == []  # nothing was written — 15 must never appear as 10


def test_score_below_0_is_rejected_not_clamped(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ب", "شماره تماس": "0910000002", "تاریخ مراجعه": "2026-08-01", "Q1": -1}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 1
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 0


def test_missing_phone_is_rejected(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ج", "شماره تماس": "", "تاریخ مراجعه": "2026-08-01", "Q1": 8}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 1
    assert any("شماره تماس" in issue for ri in validation["row_issues"] for issue in ri["issues"])


def test_duplicate_phone_and_date_flagged(db_session, dealership):
    df = pd.DataFrame([
        {"نام مشتری": "د", "شماره تماس": "0910000004", "تاریخ مراجعه": "2026-08-01", "Q1": 8},
        {"نام مشتری": "د", "شماره تماس": "0910000004", "تاریخ مراجعه": "2026-08-01", "Q1": 9},
    ])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 1  # second occurrence flagged as duplicate


def test_malformed_date_rejected(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ه", "شماره تماس": "0910000005", "تاریخ مراجعه": "not-a-date", "Q1": 8}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 1


def test_missing_required_column_blocks_commit_entirely(db_session, dealership):
    df = pd.DataFrame([{"Q1": 8}])  # no phone/date columns mapped at all
    mapping = {"Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["can_commit"] is False
    assert len(validation["errors"]) >= 1


def test_valid_row_is_imported_completely_unchanged(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "و", "شماره تماس": "0910000006", "تاریخ مراجعه": "2026-08-01", "Q1": 7.5}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 1
    survey = db_session.query(models.Survey).one()
    q1_answer = [a for a in survey.answers if a.question_code == "Q1"][0]
    assert q1_answer.value_numeric == 7.5  # exact value, untouched


def test_conditional_q8_ignored_when_q7_not_yes(db_session, dealership):
    # Company export has a Q8 score even though Q7 says "no parts needed" —
    # must be excluded from CSI/storage, mirroring the direct-call wizard.
    df = pd.DataFrame([{
        "نام مشتری": "ز", "شماره تماس": "0910000007", "تاریخ مراجعه": "2026-08-01",
        "Q1": 8, "Q7": "خیر", "Q8": 2,
    }])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date",
               "Q1": "Q1", "Q7": "Q7", "Q8": "Q8"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 1
    survey = db_session.query(models.Survey).one()
    codes = {a.question_code for a in survey.answers}
    assert "Q8" not in codes  # never stored — Q7 wasn't "yes"
    assert survey.csi == 8.0  # not dragged down by the ignored Q8=2


# ---------------- is_low_score must be set using the same threshold/logic as the direct-call path ----------------

def test_low_score_import_sets_is_low_score_flag(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ح", "شماره تماس": "0910000008", "تاریخ مراجعه": "2026-08-01", "Q1": 2}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 1
    survey = db_session.query(models.Survey).filter_by(source="company_import").one()
    assert survey.is_low_score is True

    from app.analytics import overview_metrics
    assert overview_metrics(db_session, [survey])["low_score_surveys"] == 1


def test_normal_score_import_leaves_is_low_score_false(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ط", "شماره تماس": "0910000009", "تاریخ مراجعه": "2026-08-01", "Q1": 9}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 1
    survey = db_session.query(models.Survey).filter_by(source="company_import").one()
    assert survey.is_low_score is False


def test_conditional_q10_ignored_when_q9_not_yes(db_session, dealership):
    df = pd.DataFrame([{
        "نام مشتری": "ح", "شماره تماس": "0910000008", "تاریخ مراجعه": "2026-08-01",
        "Q1": 9, "Q9": "خیر", "Q10": 1,
    }])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date",
               "Q1": "Q1", "Q9": "Q9", "Q10": "Q10"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    survey = db_session.query(models.Survey).one()
    codes = {a.question_code for a in survey.answers}
    assert "Q10" not in codes
    assert survey.csi == 9.0


def test_invalid_file_raises_clear_error_not_a_crash(db_session):
    import_id = importer.save_upload(b"this is not an excel file at all")
    with pytest.raises(importer.InvalidExcelFile):
        importer.load_dataframe(import_id)


def test_large_file_many_rows_all_valid_imports_correctly(db_session, dealership):
    rows = [{"نام مشتری": f"مشتری {i}", "شماره تماس": f"091{i:07d}", "تاریخ مراجعه": "2026-08-01", "Q1": 7}
            for i in range(300)]
    df = pd.DataFrame(rows)
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    validation = importer.validate(df, mapping)
    assert validation["n_invalid_rows"] == 0
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 300


def test_repeated_import_of_same_file_does_not_duplicate_surveys(db_session, dealership):
    df = pd.DataFrame([{"نام مشتری": "ط", "شماره تماس": "0910000009", "تاریخ مراجعه": "2026-08-01", "Q1": 6}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    r1 = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    r2 = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert r1["created"] == 1
    assert r2["created"] == 0
    assert r2["skipped"] == 1
    assert db_session.query(models.Survey).count() == 1


def test_imported_and_direct_call_surveys_never_collide_on_same_date(db_session, dealership):
    from tests.conftest import make_customer, make_survey
    customer = make_customer(db_session, phone="0910000010")
    make_survey(db_session, customer, dealership, answers={"Q1": 9})  # direct_call, today

    import datetime as dt
    df = pd.DataFrame([{"نام مشتری": "ی", "شماره تماس": "0910000010", "تاریخ مراجعه": dt.date.today().isoformat(), "Q1": 3}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    result = importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)
    assert result["created"] == 1  # company_import row is independent of the direct_call one
    surveys = db_session.query(models.Survey).filter_by(customer_id=customer.id).all()
    assert {s.source for s in surveys} == {"direct_call", "company_import"}
    assert len(surveys) == 2
