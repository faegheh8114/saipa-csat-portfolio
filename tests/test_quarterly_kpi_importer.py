"""Tests for app/quarterly_kpi_importer.py — the dedicated importer for the
company's official quarterly dealership-level KPI scorecard. Structurally
independent of the customer-level importer (app/importer.py) and the ALT
importer (app/alt_importer.py); none of those modules or their tests are
touched by this file.

The fixture row below (_SAMPLE_ROW_BY_HEADER) mirrors the exact 41-column
Persian header layout of the company's real quarterly KPI export (see
tests/fixtures/quarterly_kpi_q3_1403.xlsx), but every value in both the
bundled fixture file and this in-memory copy is synthetic test data —
no real dealership identity or real KPI figures are used anywhere in
this file.
"""
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import select

from app import models
from app.quarterly_kpi_importer import (
    ALL_MAPPED_HEADERS,
    CATEGORY_KEYS,
    commit_import,
    load_dataframe,
    map_row,
    validate,
    _parse_quarter,
    _parse_required_int,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "quarterly_kpi_q3_1403.xlsx"

# The exact 41 Persian headers, in the company's real file order, paired
# with a fully synthetic single data row (see module docstring above).
HEADERS = [
    "سال", "دوره", "کد گارانتی", "کد تابلو", "نام نمایندگی", "سايت توليد خودرو",
    "رتبه", "تعداد نمونه",
    "فرایند پذیرش خودرو", "اولويت اقدام اصلاحي فرایند پذیرش خودرو", "میانگین شاخص فرایند پذیرش خودرو",
    "مدت زمان تعمیر خودرو", "اولويت اقدام اصلاحي مدت زمان تعمير خودرو", "میانگین شاخص مدت زمان تعمير خودرو",
    "تامین به موقع قطعات", "اولویت اقدام اصلاحی تامین به موقع قطعات", "میانگین شاخص تامین به موقع قطعات",
    "کیفیت خدمات ارائه شده", "اولویت اقدام اصلاحی کیفیت خدمات ارائه شده", "میانگین شاخص کیفیت خدمات ارائه شده",
    "هزینه پرداختی", "اولویت اقدام اصلاحی هزینه پرداختی", "میانگین شاخص هزینه پرداختی",
    "پیگیری نمایندگی", "اولویت اقدام اصلاحی پیگیری نمایندگی", "میانگین شاخص پیگیری نمایندگی",
    "امکانات رفاهی", "اولویت اقدام اصلاحی امکانات رفاهی", "میانگین شاخص امکانات رفاهی",
    "تشریح تعمیرات", "اولویت اقدام اصلاحی تشریح تعمیرات", "میانگین شاخص تشریح تعمیرات",
    "رفتار و برخورد نمایندگی", "اولویت اقدام اصلاحی رفتار و برخورد نمایندگی", "میانگین شاخص رفتار و برخورد نمایندگی",
    "زمان صرف شده", "برخورد و پاسخگویی", "هزینه پرداختی و کیفیت خدمات", "رضایت کل", "کارایی", "وضعیت",
]
SAMPLE_VALUES = [
    1403, "سه ماهه سوم", "DEMO-FIX01", "DEMO-0001", "سایپا مشایخ", "سایت تولید نمونه", "410", "250",
    None, None, None,
    "680", "2", "675",
    "705", "3", "710",
    "740", "2", "735",
    "630", "3", "615",
    None, None, None,
    None, None, None,
    "715", "2", "720",
    "760", "3", "770",
    "695", "725", "710", "715", None, "فعال",
]
_SAMPLE_ROW_BY_HEADER = dict(zip(HEADERS, SAMPLE_VALUES))


def _row(**overrides) -> dict:
    row = dict(_SAMPLE_ROW_BY_HEADER)
    row.update(overrides)
    return row


def _df(*rows) -> pd.DataFrame:
    return pd.DataFrame(list(rows))


# ---------------- 1. successful import of the bundled sample fixture ----------------

def test_successful_import_of_the_bundled_sample_fixture(db_session):
    df = load_dataframe(FIXTURE_PATH)
    result = commit_import(db_session, df)

    assert result["committed"] is True
    assert result["created"] == 1
    assert result["replaced"] == 0

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    assert header.year == 1403
    assert header.quarter == 3
    assert header.quarter_label == "سه ماهه سوم"
    assert header.dealership_code == "DEMO-0001"
    assert header.dealership_name == "سایپا مشایخ"
    assert header.warranty_code == "DEMO-FIX01"
    assert header.status == "فعال"
    assert header.overall_score == 715.0

    items = db_session.execute(
        select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == header.id)
    ).scalars().all()
    assert len(items) == len(CATEGORY_KEYS) == 13


# ---------------- 2. Persian header mapping ----------------

def test_persian_headers_map_to_the_correct_internal_fields():
    mapped = map_row(_row())
    hf = mapped["header_fields"]
    assert hf["year"] == 1403
    assert hf["quarter_label"] == "سه ماهه سوم"
    assert hf["dealership_code"] == "DEMO-0001"
    assert hf["dealership_name"] == "سایپا مشایخ"
    assert hf["warranty_code"] == "DEMO-FIX01"
    assert hf["overall_score"] == "715"
    assert hf["status"] == "فعال"
    # a KPI category value must not have been mistaken for a header field
    assert mapped["categories"]["repair_duration"]["score"] == "680"


def test_arabic_letter_variant_headers_are_normalized_and_mapped():
    """The real file itself mixes Arabic-style اصلاحي/توليد/سايت spellings
    with Persian-style اصلاحی spellings for different columns — both must
    map to the same internal fields."""
    mapped = map_row(_row())
    # "اولويت اقدام اصلاحي مدت زمان تعمير خودرو" (Arabic letters) -> repair_duration priority
    assert mapped["categories"]["repair_duration"]["corrective_action_priority"] == "2"
    # "سايت توليد خودرو" (Arabic letters) -> production_site
    assert mapped["header_fields"]["production_site"] == "سایت تولید نمونه"


# ---------------- 3. raw KPI values are preserved unchanged ----------------

def test_raw_kpi_values_600_to_800_are_stored_unchanged_no_scaling(db_session):
    df = _df(_row())
    result = commit_import(db_session, df)
    assert result["committed"] is True

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    items_by_key = {
        i.category_key: i
        for i in db_session.execute(
            select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == header.id)
        ).scalars().all()
    }
    assert items_by_key["repair_duration"].score == 680.0
    assert items_by_key["repair_duration"].average_index == 675.0
    assert items_by_key["dealership_behavior"].score == 760.0
    assert items_by_key["dealership_behavior"].average_index == 770.0
    assert header.overall_score == 715.0
    # explicitly not divided by 100, not clamped to 10, not treated as a percent
    assert items_by_key["repair_duration"].score not in (6.8, 68.0)


# ---------------- 4. empty categories still create NULL item rows ----------------

def test_empty_categories_create_item_rows_with_null_values(db_session):
    df = _df(_row())  # admission_process / dealership_followup / facilities are blank in the real row
    result = commit_import(db_session, df)
    assert result["committed"] is True

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    items_by_key = {
        i.category_key: i
        for i in db_session.execute(
            select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == header.id)
        ).scalars().all()
    }
    for key in ("admission_process", "dealership_followup", "facilities"):
        assert key in items_by_key, f"{key} item row was not created"
        assert items_by_key[key].score is None
        assert items_by_key[key].corrective_action_priority is None
        assert items_by_key[key].average_index is None
    # the full expected category set is always present, blank or not
    assert set(items_by_key) == set(CATEGORY_KEYS)


# ---------------- 5. رضایت کل is overall_score, never a KPI item ----------------

def test_overall_satisfaction_is_stored_on_header_not_as_a_kpi_item(db_session):
    df = _df(_row())
    commit_import(db_session, df)

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    assert header.overall_score == 715.0

    item_keys = {
        i.category_key
        for i in db_session.execute(
            select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == header.id)
        ).scalars().all()
    }
    assert len(item_keys) == 13  # not 14 - overall satisfaction never becomes a 14th item
    assert "overall_satisfaction" not in item_keys
    assert "رضایت کل" not in item_keys


# ---------------- 6. quarter label parsing ----------------

def test_quarter_label_parsing():
    assert _parse_quarter("سه ماهه اول") == 1
    assert _parse_quarter("سه ماهه دوم") == 2
    assert _parse_quarter("سه ماهه سوم") == 3
    assert _parse_quarter("سه ماهه چهارم") == 4
    assert _parse_quarter("  سه ماهه سوم  ") == 3  # tolerant of stray whitespace


# ---------------- 7. invalid/malformed quarter ----------------

def test_malformed_quarter_label_is_reported_not_guessed(db_session):
    df = _df(_row(**{"دوره": "فصل سوم سال جاری"}))
    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert len(result["row_issues"]) == 1
    assert any("دوره" in issue for issue in result["row_issues"][0]["issues"])


# ---------------- 8. missing required columns ----------------

def test_missing_required_identity_column_is_reported_as_file_level_error(db_session):
    row = _row()
    del row["کد تابلو"]  # drop the dealership_code column entirely
    df = pd.DataFrame([row])

    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert any("کد تابلو" in e for e in result["errors"])
    assert result["row_issues"] == []  # a missing column is a file-level error, not a row issue
    assert result["records"] == []


def test_missing_expected_kpi_column_is_reported_as_file_level_error(db_session):
    """A KPI column silently disappearing (e.g. a future company template
    drops it) must fail the whole import, not just leave that one KPI's
    value as None while everything else 'succeeds'."""
    row = _row()
    del row["مدت زمان تعمیر خودرو"]  # repair_duration's score column, entirely absent
    df = pd.DataFrame([row])

    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert any("مدت زمان تعمیر خودرو" in e for e in result["errors"])
    assert result["records"] == []


def test_renamed_unrecognized_kpi_header_is_reported_as_file_level_error(db_session):
    """A KPI column present under a header this importer doesn't recognize
    (e.g. the company renames it) must fail — never silently treated as
    'missing' data while the file otherwise reports success under the old
    name being absent AND the new name being ignored."""
    row = _row()
    row["مدت زمان انتظار تعمیر"] = row.pop("مدت زمان تعمیر خودرو")  # renamed, not in ALL_MAPPED_HEADERS
    df = pd.DataFrame([row])

    result = validate(df, db_session)
    assert result["can_commit"] is False
    # both symptoms of the same rename must be visible: the expected header is gone,
    # and an unrecognized header now exists in its place
    assert any("مدت زمان تعمیر خودرو" in e for e in result["errors"])
    assert any("مدت زمان انتظار تعمیر" in e for e in result["errors"])


def test_unexpected_extra_column_is_reported_explicitly(db_session):
    row = _row()
    row["یادداشت داخلی"] = "یک ستون اضافه که در نگاشت تعریف نشده"
    df = pd.DataFrame([row])

    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert any("یادداشت داخلی" in e for e in result["errors"])
    assert result["records"] == []


def test_harmless_arabic_persian_header_variant_still_succeeds(db_session):
    """Renaming a header to the OTHER real letter-form variant (Arabic <->
    Persian ي/ی, ك/ک) — the one kind of header difference this importer is
    explicitly meant to tolerate — must still import successfully."""
    row = _row()
    # "سايت توليد خودرو" (Arabic ي) -> fully Persian-ized "سایت تولید خودرو"
    row["سایت تولید خودرو"] = row.pop("سايت توليد خودرو")
    df = pd.DataFrame([row])

    result = commit_import(db_session, df)
    assert result["committed"] is True
    assert result["created"] == 1
    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    assert header.production_site == "سایت تولید نمونه"


# ---------------- 9. invalid numeric values ----------------

def test_invalid_numeric_kpi_value_is_reported_not_a_missing_column(db_session):
    df = _df(_row(**{"مدت زمان تعمیر خودرو": "نامشخص"}))
    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert result["errors"] == []  # the column IS present and mapped — this is a value problem, not a missing column
    assert len(result["row_issues"]) == 1
    assert any("مقدار عددی نامعتبر" in issue for issue in result["row_issues"][0]["issues"])


# ---------------- 10. duplicate (dealership_code, year, quarter) ----------------

def test_duplicate_quarter_is_rejected_without_explicit_replace(db_session):
    df = _df(_row())
    first = commit_import(db_session, df)
    assert first["committed"] is True and first["created"] == 1

    second = commit_import(db_session, df)  # same dealership/year/quarter again
    assert second["committed"] is False
    assert any("قبلاً ثبت شده" in issue for issue in second["validation"]["row_issues"][0]["issues"])

    # nothing was overwritten or duplicated
    headers = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(headers) == 1


def test_duplicate_quarter_is_applied_only_with_explicit_replace_existing(db_session):
    df = _df(_row())
    commit_import(db_session, df)

    changed = _df(_row(**{"رضایت کل": "800"}))
    result = commit_import(db_session, changed, replace_existing=True)
    assert result["committed"] is True
    assert result["created"] == 0
    assert result["replaced"] == 1

    headers = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(headers) == 1  # still one record, updated in place
    assert headers[0].overall_score == 800.0


# ---------------- 11. multiple rows in one file ----------------

def test_multiple_dealership_quarter_rows_in_one_file_are_all_imported(db_session):
    row_a = _row()
    row_b = _row(**{"کد تابلو": "4100", "نام نمایندگی": "نمایندگی دیگر"})
    df = _df(row_a, row_b)

    result = commit_import(db_session, df)
    assert result["committed"] is True
    assert result["created"] == 2

    headers = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert {h.dealership_code for h in headers} == {"DEMO-0001", "4100"}

    all_items = db_session.execute(select(models.QuarterlyCompanyKPIItem)).scalars().all()
    assert len(all_items) == 2 * len(CATEGORY_KEYS)


# ---------------- 12. a bad row blocks the whole file (no partial persistence) ----------------

def test_one_invalid_row_prevents_any_row_from_being_persisted(db_session):
    good_row = _row()
    bad_row = _row(**{"کد تابلو": "4100", "دوره": "نامعتبر"})
    df = _df(good_row, bad_row)

    result = commit_import(db_session, df)
    assert result["committed"] is False
    assert result["created"] == 0

    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().first() is None
    assert db_session.execute(select(models.QuarterlyCompanyKPIItem)).scalars().first() is None


# ---------------- 13. transaction / rollback safety on a persistence exception ----------------

def test_persistence_exception_rolls_back_and_is_not_swallowed(db_session, monkeypatch):
    """Simulates a real db.commit() failure (e.g. a lost connection, or a
    DB-level constraint validate() doesn't know about) by patching just this
    session's commit() to raise. Verifies three things: the exception is not
    swallowed, nothing from the failed attempt is left committed, and the
    session itself is still usable afterward (not stuck in SQLAlchemy's
    failed-transaction state, which would make ANY further use of this
    session raise PendingRollbackError instead of doing anything useful)."""
    df = _df(_row())

    def _boom():
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(db_session, "commit", _boom)

    with pytest.raises(RuntimeError, match="simulated database failure"):
        commit_import(db_session, df)

    # Nothing from the failed attempt survived - the flushed-but-uncommitted
    # header/item rows were rolled back, not left dangling in the transaction.
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().first() is None
    assert db_session.execute(select(models.QuarterlyCompanyKPIItem)).scalars().first() is None

    # The session must still be usable - this would raise PendingRollbackError
    # if commit_import() had failed to roll back after the exception.
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().first() is None

    # And a real import through the same session must still work normally.
    monkeypatch.undo()
    result = commit_import(db_session, df)
    assert result["committed"] is True
    assert result["created"] == 1


# ---------------- 14. strict integer parsing (no silent truncation) ----------------

def test_parse_required_int_accepts_plain_and_whole_float_strings():
    assert _parse_required_int("1403") == 1403
    assert _parse_required_int("1403.0") == 1403  # a real pandas dtype=str artifact, not a guess


def test_parse_required_int_rejects_fractional_and_non_numeric_values():
    assert _parse_required_int("1403.5") is None  # must not silently truncate to 1403
    assert _parse_required_int("abc") is None
    assert _parse_required_int("") is None
    assert _parse_required_int(None) is None


def test_fractional_year_value_is_rejected_not_silently_truncated(db_session):
    df = _df(_row(**{"سال": "1403.5"}))
    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert any("سال" in issue for issue in result["row_issues"][0]["issues"])


def test_whole_number_float_year_is_accepted_and_stored_as_int(db_session):
    df = _df(_row(**{"سال": "1403.0"}))
    result = commit_import(db_session, df)
    assert result["committed"] is True

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    assert header.year == 1403
    assert isinstance(header.year, int)


def test_fractional_rank_value_is_rejected_not_silently_truncated(db_session):
    """_parse_optional_int shares the same strict-whole-number rule as
    _parse_required_int - rank/sample_size/corrective_action_priority must
    not silently truncate a fractional value either."""
    df = _df(_row(**{"رتبه": "359.5"}))
    result = validate(df, db_session)
    assert result["can_commit"] is False
    assert any("مقدار عددی نامعتبر" in issue for issue in result["row_issues"][0]["issues"])


# ---------------- 15. header-only workbook (zero data rows) — pinning test ----------------

def test_header_only_workbook_is_currently_accepted_as_a_no_op_success(db_session, tmp_path):
    """PINNING TEST — documents current behavior, does not endorse it.

    A workbook containing exactly the 41 official headers and zero data
    rows is not rejected by load_dataframe() (unlike app/importer.py's
    customer-level importer, which explicitly raises InvalidExcelFile on
    df.empty) and is not rejected by validate() either (there is no
    n_rows == 0 check). This test pins that exact current behavior so any
    future change to it is a deliberate, visible decision rather than an
    accidental regression in either direction."""
    path = tmp_path / "header_only.xlsx"
    pd.DataFrame(columns=ALL_MAPPED_HEADERS).to_excel(path, index=False)

    df = load_dataframe(path)
    assert df.shape == (0, 41)

    validation = validate(df, db_session)
    assert validation["n_rows"] == 0
    assert validation["errors"] == []
    assert validation["row_issues"] == []
    assert validation["can_commit"] is True
    assert validation["records"] == []

    result = commit_import(db_session, df)
    assert result["committed"] is True
    assert result["created"] == 0
    assert result["replaced"] == 0

    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().first() is None
    assert db_session.execute(select(models.QuarterlyCompanyKPIItem)).scalars().first() is None
