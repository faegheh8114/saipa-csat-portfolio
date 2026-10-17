"""Excel importer for the company's official quarterly dealership-level KPI
scorecard — a data source structurally separate from the per-customer
company import (app/importer.py) and the daily ALT admissions import
(app/alt_importer.py). See docs/architecture (Quarterly Company KPI design
notes) for the full rationale; the short version:

- The company publishes one row per dealership per quarter, already
  aggregated, on a scale this project has no documented conversion for.
- Values are stored exactly as provided — no scale conversion, no
  percentage conversion, no derivation from customer-level survey data.
- This module never touches Survey/SurveyAnswer, MonthlyCompanyResult, or
  the official Q1-Q18 question bank.

Column mapping is centralized in this module (HEADER_FIELDS,
TRIPLE_CATEGORY_COLUMNS, SINGLE_VALUE_CATEGORY_COLUMNS below) so a future
change to the company's Excel template only ever needs a change here.
Header matching is against the actual Persian headers observed in the
company's real export — not English aliases — with a small normalization
step (see _normalize_header) to absorb the Arabic/Persian letter-form
inconsistencies already present within that same real file (e.g.
"اولويت ... اصلاحي" next to "اولویت ... اصلاحی").

Header validation is strict: every column in ALL_MAPPED_HEADERS must be
present (under its real header, letter-form variants aside), and no column
outside that set is tolerated. A company template change that renames,
drops, or adds a column fails the whole import loudly instead of silently
producing an incomplete or misread KPI record that still reports success.
"""
import datetime as dt
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models

# ---------------------------------------------------------------------------
# Centralized Excel -> internal mapping
# ---------------------------------------------------------------------------

# Header-level fields (go on QuarterlyCompanyKPI). "quarter_label" is the
# raw company wording; the numeric quarter (1-4) is derived from it in
# _parse_quarter(), never typed directly by a column.
HEADER_FIELDS = {
    "سال": "year",
    "دوره": "quarter_label",
    "کد گارانتی": "warranty_code",
    "کد تابلو": "dealership_code",
    "نام نمایندگی": "dealership_name",
    "سايت توليد خودرو": "production_site",
    "رتبه": "rank",
    "تعداد نمونه": "sample_size",
    "رضایت کل": "overall_score",  # composite/summary figure -> header row, never a KPI item
    "وضعیت": "status",
}

# Identity fields whose per-row VALUE (not just column presence) must be
# non-empty — a blank cell here is a row issue even if the column exists.
REQUIRED_VALUE_HEADERS = ["سال", "دوره", "کد تابلو"]

# The 9 KPI categories that carry all three concepts (score / corrective-
# action priority / average index) as three separate Excel columns each.
TRIPLE_CATEGORY_COLUMNS = {
    "admission_process": (
        "فرایند پذیرش خودرو",
        "اولويت اقدام اصلاحي فرایند پذیرش خودرو",
        "میانگین شاخص فرایند پذیرش خودرو",
    ),
    "repair_duration": (
        "مدت زمان تعمیر خودرو",
        "اولويت اقدام اصلاحي مدت زمان تعمير خودرو",
        "میانگین شاخص مدت زمان تعمير خودرو",
    ),
    "parts_on_time_supply": (
        "تامین به موقع قطعات",
        "اولویت اقدام اصلاحی تامین به موقع قطعات",
        "میانگین شاخص تامین به موقع قطعات",
    ),
    "service_quality": (
        "کیفیت خدمات ارائه شده",
        "اولویت اقدام اصلاحی کیفیت خدمات ارائه شده",
        "میانگین شاخص کیفیت خدمات ارائه شده",
    ),
    "cost_paid": (
        "هزینه پرداختی",
        "اولویت اقدام اصلاحی هزینه پرداختی",
        "میانگین شاخص هزینه پرداختی",
    ),
    "dealership_followup": (
        "پیگیری نمایندگی",
        "اولویت اقدام اصلاحی پیگیری نمایندگی",
        "میانگین شاخص پیگیری نمایندگی",
    ),
    "facilities": (
        "امکانات رفاهی",
        "اولویت اقدام اصلاحی امکانات رفاهی",
        "میانگین شاخص امکانات رفاهی",
    ),
    "repair_explanation": (
        "تشریح تعمیرات",
        "اولویت اقدام اصلاحی تشریح تعمیرات",
        "میانگین شاخص تشریح تعمیرات",
    ),
    "dealership_behavior": (
        "رفتار و برخورد نمایندگی",
        "اولویت اقدام اصلاحی رفتار و برخورد نمایندگی",
        "میانگین شاخص رفتار و برخورد نمایندگی",
    ),
}

# The 4 additional KPI categories that only ever appear as a single score
# column (no paired priority/average columns in the file).
SINGLE_VALUE_CATEGORY_COLUMNS = {
    "time_spent": "زمان صرف شده",
    "responsiveness": "برخورد و پاسخگویی",
    "cost_and_service_quality": "هزینه پرداختی و کیفیت خدمات",
    "efficiency": "کارایی",
}

CATEGORY_KEYS = tuple(TRIPLE_CATEGORY_COLUMNS) + tuple(SINGLE_VALUE_CATEGORY_COLUMNS)  # 13, per the approved design

CATEGORY_KEY_LABELS = {
    **{key: cols[0] for key, cols in TRIPLE_CATEGORY_COLUMNS.items()},
    **SINGLE_VALUE_CATEGORY_COLUMNS,
}

# Every column this importer knows how to read — the complete set of the
# company's real headers (10 header-level fields + 27 triple-category
# columns + 4 single-value category columns = 41). A file missing any of
# these, or carrying any column outside this set, fails validation outright
# (see validate()) — a renamed/missing/extra column must never result in an
# import that "succeeds" while silently missing (or misreading) a KPI.
ALL_MAPPED_HEADERS: list[str] = list(HEADER_FIELDS)
for _cols in TRIPLE_CATEGORY_COLUMNS.values():
    ALL_MAPPED_HEADERS.extend(_cols)
ALL_MAPPED_HEADERS.extend(SINGLE_VALUE_CATEGORY_COLUMNS.values())

# "دوره" wording -> quarter number. Only the four canonical company phrases
# are recognized; anything else is reported as an invalid/unrecognized
# quarter rather than guessed.
QUARTER_LABEL_MAP = {
    "سه ماهه اول": 1,
    "سه ماهه دوم": 2,
    "سه ماهه سوم": 3,
    "سه ماهه چهارم": 4,
}


# ---------------------------------------------------------------------------
# Header/value normalization
# ---------------------------------------------------------------------------

_ARABIC_YEH, _PERSIAN_YEH = "ي", "ی"
_ARABIC_KAF, _PERSIAN_KAF = "ك", "ک"
_ZERO_WIDTH_CHARS = ("‌", "​", "﻿")  # ZWNJ, ZWSP, BOM


def _normalize_header(raw) -> str:
    """Absorb the Arabic/Persian letter-form inconsistencies actually
    present in the company's own file (e.g. "اصلاحي" next to "اصلاحی"),
    plus stray zero-width characters and irregular whitespace — never a
    substitute for the real Persian headers, just tolerance for how the
    same real file spells them inconsistently."""
    s = str(raw)
    for zw in _ZERO_WIDTH_CHARS:
        s = s.replace(zw, "")
    s = s.replace(_ARABIC_YEH, _PERSIAN_YEH).replace(_ARABIC_KAF, _PERSIAN_KAF)
    return " ".join(s.split())


_NORMALIZED_HEADER_FIELDS = {_normalize_header(k): v for k, v in HEADER_FIELDS.items()}
_NORMALIZED_QUARTER_LABEL_MAP = {_normalize_header(k): v for k, v in QUARTER_LABEL_MAP.items()}

# normalized header -> original (canonical) header text, for error messages
# and for detecting missing/unexpected columns regardless of harmless
# Arabic/Persian letter-form variants.
_NORMALIZED_TO_CANONICAL_HEADER = {_normalize_header(h): h for h in ALL_MAPPED_HEADERS}

_NORMALIZED_CATEGORY_COLUMN_ROLE: dict[str, tuple[str, str]] = {}
for _key, (_score_h, _prio_h, _avg_h) in TRIPLE_CATEGORY_COLUMNS.items():
    _NORMALIZED_CATEGORY_COLUMN_ROLE[_normalize_header(_score_h)] = (_key, "score")
    _NORMALIZED_CATEGORY_COLUMN_ROLE[_normalize_header(_prio_h)] = (_key, "corrective_action_priority")
    _NORMALIZED_CATEGORY_COLUMN_ROLE[_normalize_header(_avg_h)] = (_key, "average_index")
for _key, _score_h in SINGLE_VALUE_CATEGORY_COLUMNS.items():
    _NORMALIZED_CATEGORY_COLUMN_ROLE[_normalize_header(_score_h)] = (_key, "score")


# ---------------------------------------------------------------------------
# File loading
# ---------------------------------------------------------------------------

class InvalidExcelFile(Exception):
    """Raised when a file cannot be parsed as an Excel workbook — mirrors
    the same exception name/contract used by app/importer.py and
    app/alt_importer.py for consistency, not a shared implementation."""


def load_dataframe(path: str | Path) -> pd.DataFrame:
    try:
        return pd.read_excel(path, dtype=str)
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a valid xlsx"
        raise InvalidExcelFile(str(exc)) from exc


# ---------------------------------------------------------------------------
# Value parsing helpers
# ---------------------------------------------------------------------------

def _clean_str(val) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if s == "" or s.lower() == "nan":
        return None
    return s


def _parse_whole_number(s: str) -> int | None:
    """Parses a string as an integer, accepting an exact-whole-number float
    representation (e.g. "1403.0") but rejecting any genuinely fractional
    value (e.g. "1403.5") rather than silently truncating it. The "1403.0"
    case is a real, observed possibility here: load_dataframe() reads with
    dtype=str, but pandas decides a column's *pre-cast* dtype from the whole
    column first — if any other row in that same column is blank/NaN,
    pandas holds the column as float64 (int64 can't represent NaN) before
    the str cast, which turns an otherwise-clean integer like 1403 into the
    string "1403.0". Only a value with a non-zero fractional part is
    rejected as invalid."""
    try:
        f = float(s)
    except (ValueError, TypeError):
        return None
    if not f.is_integer():
        return None
    return int(f)


def _parse_required_int(val) -> int | None:
    s = _clean_str(val)
    if s is None:
        return None
    return _parse_whole_number(s)


def _parse_optional_int(val, issues: list[str], label: str) -> int | None:
    s = _clean_str(val)
    if s is None:
        return None
    result = _parse_whole_number(s)
    if result is None:
        issues.append(f"مقدار عددی نامعتبر برای {label}: {val!r}")
    return result


def _parse_optional_float(val, issues: list[str], label: str) -> float | None:
    s = _clean_str(val)
    if s is None:
        return None
    try:
        return float(s)
    except (ValueError, TypeError):
        issues.append(f"مقدار عددی نامعتبر برای {label}: {val!r}")
        return None


def _parse_quarter(raw) -> int | None:
    s = _clean_str(raw)
    if s is None:
        return None
    return _NORMALIZED_QUARTER_LABEL_MAP.get(_normalize_header(s))


def map_row(row: dict) -> dict:
    """Maps one raw {excel_column: value} row to {"header_fields": {...},
    "categories": {category_key: {"score":.., "corrective_action_priority":..,
    "average_index":..}}}. Every entry in CATEGORY_KEYS is always present in
    "categories" (defaulting to all-None), so a category the file leaves
    entirely blank is still represented, never silently omitted. Any column
    that doesn't match a known header (after normalization) is simply not
    copied into the result here — but by the time a row reaches this
    function, validate() has already rejected the whole file if the columns
    don't exactly match ALL_MAPPED_HEADERS, so in practice this function
    only ever sees a fully recognized column set."""
    header_fields: dict[str, object] = {}
    categories = {
        key: {"score": None, "corrective_action_priority": None, "average_index": None}
        for key in CATEGORY_KEYS
    }
    for raw_col, value in row.items():
        norm = _normalize_header(raw_col)
        if norm in _NORMALIZED_HEADER_FIELDS:
            header_fields[_NORMALIZED_HEADER_FIELDS[norm]] = value
        elif norm in _NORMALIZED_CATEGORY_COLUMN_ROLE:
            cat_key, role = _NORMALIZED_CATEGORY_COLUMN_ROLE[norm]
            categories[cat_key][role] = value
    return {"header_fields": header_fields, "categories": categories}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def validate(df: pd.DataFrame, db: Session, replace_existing: bool = False) -> dict:
    """Validate-before-commit, mirroring the reject-not-clamp convention
    already used by app/importer.py and app/alt_importer.py, with two
    deliberate differences:

    1. Header validation is strict and exhaustive, not just "the 3 identity
       columns exist". EVERY column this importer knows about
       (ALL_MAPPED_HEADERS) must be present in the file under its real
       header (letter-form variants like ي/ی, ك/ک are still tolerated via
       _normalize_header — that is the one form of leniency kept). Any
       expected column that is missing, renamed, or misspelled beyond that
       tolerance is a file-level error. Any column in the file that isn't
       one of ALL_MAPPED_HEADERS is *also* a file-level error. This is
       deliberate: a future company template change (a KPI column renamed
       or dropped) must make the import fail loudly, never silently import
       an incomplete KPI record while reporting success.
    2. ANY row issue (not just a missing/unexpected column) makes
       can_commit False for the WHOLE file — this is authoritative,
       company-published data, so a partially-bad file is rejected outright
       rather than silently committing the rows that happened to be clean.
       A detected duplicate (dealership_code, year, quarter) against an
       existing database record is itself a row issue unless the caller
       explicitly passes replace_existing=True.
    """
    errors: list[str] = []

    normalized_columns = {_normalize_header(c) for c in df.columns}

    missing = [
        canonical for norm, canonical in _NORMALIZED_TO_CANONICAL_HEADER.items()
        if norm not in normalized_columns
    ]
    if missing:
        errors.extend(f"ستون مورد انتظار در فایل یافت نشد: {h}" for h in missing)

    unexpected = [c for c in df.columns if _normalize_header(c) not in _NORMALIZED_TO_CANONICAL_HEADER]
    if unexpected:
        errors.extend(f"ستون ناشناخته/غیرمنتظره در فایل: {c}" for c in unexpected)

    if errors:
        return {"n_rows": len(df), "errors": errors, "row_issues": [], "can_commit": False, "records": []}

    row_issues: list[dict] = []
    records: list[dict] = []
    seen_in_file: set[tuple] = set()

    for idx, raw_row in df.iterrows():
        row_num = int(idx) + 2  # +2: 1-based, plus the header row
        issues: list[str] = []
        mapped = map_row(raw_row.to_dict())
        hf = mapped["header_fields"]

        year = _parse_required_int(hf.get("year"))
        if year is None:
            issues.append("سال (year) نامعتبر یا خالی است")

        quarter_label = _clean_str(hf.get("quarter_label"))
        quarter = _parse_quarter(quarter_label)
        if quarter is None:
            issues.append(f"دوره (quarter) نامعتبر یا ناشناخته است: {hf.get('quarter_label')!r}")

        dealership_code = _clean_str(hf.get("dealership_code"))
        if not dealership_code:
            issues.append("کد تابلو (dealership_code) خالی است")

        rank = _parse_optional_int(hf.get("rank"), issues, "رتبه")
        sample_size = _parse_optional_int(hf.get("sample_size"), issues, "تعداد نمونه")
        overall_score = _parse_optional_float(hf.get("overall_score"), issues, "رضایت کل")

        category_records: dict[str, dict] = {}
        for cat_key, vals in mapped["categories"].items():
            category_records[cat_key] = {
                "score": _parse_optional_float(vals["score"], issues, f"{cat_key}.score"),
                "corrective_action_priority": _parse_optional_int(
                    vals["corrective_action_priority"], issues, f"{cat_key}.corrective_action_priority",
                ),
                "average_index": _parse_optional_float(vals["average_index"], issues, f"{cat_key}.average_index"),
            }

        if dealership_code and year is not None and quarter is not None:
            key = (dealership_code, year, quarter)
            if key in seen_in_file:
                issues.append(f"رکورد تکراری در همین فایل برای (کد تابلو={dealership_code}, سال={year}, دوره={quarter})")
            seen_in_file.add(key)

            existing = db.execute(
                select(models.QuarterlyCompanyKPI).where(
                    models.QuarterlyCompanyKPI.dealership_code == dealership_code,
                    models.QuarterlyCompanyKPI.year == year,
                    models.QuarterlyCompanyKPI.quarter == quarter,
                )
            ).scalars().first()
            if existing is not None and not replace_existing:
                issues.append(
                    f"این فصل قبلاً ثبت شده است (کد تابلو={dealership_code}, سال={year}, دوره={quarter}) — "
                    "برای بازنویسی باید صریحاً replace_existing تأیید شود"
                )

        if issues:
            row_issues.append({"row": row_num, "issues": issues})
        else:
            records.append({
                "row": row_num, "year": year, "quarter": quarter, "quarter_label": quarter_label,
                "dealership_code": dealership_code,
                "dealership_name": _clean_str(hf.get("dealership_name")),
                "warranty_code": _clean_str(hf.get("warranty_code")),
                "production_site": _clean_str(hf.get("production_site")),
                "rank": rank, "sample_size": sample_size,
                "status": _clean_str(hf.get("status")),
                "overall_score": overall_score,
                "categories": category_records,
            })

    return {
        "n_rows": len(df),
        "errors": errors,
        "row_issues": row_issues,
        "can_commit": not errors and not row_issues,
        "records": records,
    }


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _upsert_item(db: Session, kpi_id: int, category_key: str, *, score, priority, average_index) -> None:
    existing = db.execute(
        select(models.QuarterlyCompanyKPIItem).where(
            models.QuarterlyCompanyKPIItem.quarterly_kpi_id == kpi_id,
            models.QuarterlyCompanyKPIItem.category_key == category_key,
        )
    ).scalars().first()
    if existing is None:
        existing = models.QuarterlyCompanyKPIItem(quarterly_kpi_id=kpi_id, category_key=category_key)
        db.add(existing)
    existing.category_name = CATEGORY_KEY_LABELS[category_key]
    existing.score = score
    existing.corrective_action_priority = priority
    existing.average_index = average_index


def commit_import(
    db: Session, df: pd.DataFrame, created_by: int | None = None, replace_existing: bool = False,
) -> dict:
    """Only ever writes to the database if EVERY row in the file validates
    cleanly — see validate()'s docstring. No partial writes on a failed
    validation: if can_commit is False, this function returns immediately
    without a single db.add()/db.flush()/db.commit() call.

    If persistence itself fails partway through (a db.flush() or the final
    db.commit() raises — e.g. a constraint SQLAlchemy enforces but this
    module's own validate() doesn't know about, or a lost connection), the
    whole transaction is rolled back before the exception is re-raised —
    mirroring the one existing db.commit()/db.rollback() precedent in this
    project (app/routers/survey_router.py's IntegrityError handling).
    Without this, a raised exception leaves the SQLAlchemy session in a
    failed-transaction state where every subsequent operation on that same
    session raises PendingRollbackError instead of the caller's own error,
    and never actually undoes the flushed-but-uncommitted rows already
    written to the transaction. The exception itself is never swallowed —
    it always propagates to the caller after rollback."""
    validation = validate(df, db, replace_existing=replace_existing)
    if not validation["can_commit"]:
        return {"created": 0, "replaced": 0, "committed": False, "validation": validation}

    created = replaced = 0
    try:
        for rec in validation["records"]:
            existing = db.execute(
                select(models.QuarterlyCompanyKPI).where(
                    models.QuarterlyCompanyKPI.dealership_code == rec["dealership_code"],
                    models.QuarterlyCompanyKPI.year == rec["year"],
                    models.QuarterlyCompanyKPI.quarter == rec["quarter"],
                )
            ).scalars().first()

            if existing is not None:
                header = existing
                header.quarter_label = rec["quarter_label"]
                header.dealership_name = rec["dealership_name"]
                header.warranty_code = rec["warranty_code"]
                header.production_site = rec["production_site"]
                header.rank = rec["rank"]
                header.sample_size = rec["sample_size"]
                header.status = rec["status"]
                header.overall_score = rec["overall_score"]
                replaced += 1
            else:
                header = models.QuarterlyCompanyKPI(
                    year=rec["year"], quarter=rec["quarter"], quarter_label=rec["quarter_label"],
                    dealership_code=rec["dealership_code"], dealership_name=rec["dealership_name"],
                    warranty_code=rec["warranty_code"], production_site=rec["production_site"],
                    rank=rec["rank"], sample_size=rec["sample_size"], status=rec["status"],
                    overall_score=rec["overall_score"], created_by=created_by,
                )
                db.add(header)
                created += 1
            db.flush()

            for cat_key, vals in rec["categories"].items():
                _upsert_item(
                    db, header.id, cat_key,
                    score=vals["score"], priority=vals["corrective_action_priority"],
                    average_index=vals["average_index"],
                )

        db.commit()
    except Exception:
        db.rollback()
        raise

    return {"created": created, "replaced": replaced, "committed": True, "validation": validation}
