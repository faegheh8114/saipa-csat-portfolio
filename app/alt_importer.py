"""ALT daily report import — the company's daily Excel export of completed
service admissions (closed repair/service cases, vehicle already delivered).

Mirrors the validate -> preview -> commit shape of importer.py, but the
dedup key is the company's own admission_number (a completed admission can
legitimately reappear in a later day's file, so admission_number — not
date-based matching — is what prevents duplicates), and every successfully
imported row automatically creates one ContactRecord (status=CONTACT_PENDING)
so it enters the proactive contact queue. Never writes a SurveyAnswer or
touches CSI/CSAT: an ALT import is entirely separate data.
"""
import uuid
import datetime as dt
from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import select

from . import models
from . import jalali
from .question_bank import CONTACT_PENDING
from .importer import InvalidExcelFile  # reuse the same "not a valid xlsx" error type

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

REQUIRED_FIELDS = ["admission_number", "customer_full_name"]
DATE_FIELDS = ["invoice_datetime", "admission_date"]
MONEY_FIELDS = ["cash_payment", "noncash_payment", "deposit", "discount"]
MAPPABLE_FIELDS = [
    "admission_number", "invoice_number", "invoice_datetime", "admission_date",
    "vin", "national_code", "customer_full_name",
    "cash_payment", "noncash_payment", "deposit", "discount",
]

_LOOKUP = {
    # Date-bearing fields are checked before the plain number/id fields below
    # (dict order = match order) — "تاریخ پذیرش" and "تاریخ فاکتور" would
    # otherwise be caught by admission_number's/invoice_number's broader
    # "پذیرش"/"فاکتور" keywords first, mismapping a date column as a number.
    "invoice_datetime": ["تاریخ فاکتور", "تاریخ و ساعت فاکتور", "invoice date"],
    "admission_date": ["تاریخ پذیرش", "admission date"],
    "admission_number": ["شماره پذیرش", "پذیرش", "admission"],
    "invoice_number": ["شماره فاکتور", "فاکتور", "invoice number", "invoice no"],
    "vin": ["شاسی", "vin", "شماره شاسی"],
    "national_code": ["کد ملی", "national id", "national code"],
    "customer_full_name": ["نام مشتری", "نام و نام خانوادگی", "customer", "name"],
    # "غیر نقدی"/"غیرنقدی" contain "نقدی" as a substring, so the more specific
    # non-cash keywords must be checked first (same ordering fix as above).
    "noncash_payment": ["غیر نقدی", "غیرنقدی", "non-cash", "noncash"],
    "cash_payment": ["نقدی", "cash"],
    "deposit": ["بیعانه", "پیش پرداخت", "deposit"],
    "discount": ["تخفیف", "discount"],
}


def save_upload(content: bytes) -> str:
    import_id = uuid.uuid4().hex
    (UPLOAD_DIR / f"alt_{import_id}.xlsx").write_bytes(content)
    return import_id


def load_dataframe(import_id: str) -> pd.DataFrame:
    path = UPLOAD_DIR / f"alt_{import_id}.xlsx"
    try:
        df = pd.read_excel(path, dtype=str)
    except Exception as exc:  # noqa: BLE001 - any parse failure means "not a valid xlsx"
        raise InvalidExcelFile(str(exc)) from exc
    if df.empty or len(df.columns) == 0:
        raise InvalidExcelFile("فایل خالی است یا هیچ ستونی ندارد.")
    return df


def suggest_mapping(df: pd.DataFrame) -> dict[str, str]:
    """Best-effort auto mapping, always shown to the admin for confirmation
    before anything is validated or committed."""
    mapping = {}
    for col in df.columns:
        col_norm = str(col).strip()
        matched = None
        for field, keywords in _LOOKUP.items():
            if any(k in col_norm for k in keywords):
                matched = field
                break
        mapping[col] = matched or ""
    return mapping


def _clean(val) -> str | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    s = str(val).strip()
    return s if s and s.lower() != "nan" else None


def _parse_date_value(val) -> dt.datetime:
    """Parses one date/datetime cell from the ALT report. The company's ALT
    export uses Jalali dates ('1403/06/01', sometimes with Persian digits or
    a '-' separator) — plain pd.to_datetime() has no notion of the Jalali
    calendar and raises OutOfBoundsDatetime on every one of them (year 1403
    read literally as Gregorian predates pandas' nanosecond Timestamp floor
    of ~1677), which is what made every real row "invalid" despite valid
    data. Jalali is tried first via app.jalali (the same parser the rest of
    the app uses for typed Jalali input); anything that isn't Jalali-shaped
    (or falls outside the Jalali year range) falls through to the existing
    pandas Gregorian parsing unchanged, so already-working Gregorian/Excel
    datetime values keep working exactly as before.
    """
    if isinstance(val, dt.datetime):
        return val
    if isinstance(val, dt.date):
        return dt.datetime.combine(val, dt.time())

    text = str(val).strip()
    date_part, _, time_part = text.partition(" ")
    try:
        gregorian_date = jalali.parse_jalali_date(date_part)
    except ValueError:
        return pd.to_datetime(text).to_pydatetime()

    time_of_day = pd.to_datetime(time_part).time() if time_part.strip() else dt.time()
    return dt.datetime.combine(gregorian_date, time_of_day)


def validate(db: Session, df: pd.DataFrame, mapping: dict[str, str]) -> dict:
    """Classifies every row as new / duplicate (admission_number already in
    the database, from this or an earlier import) / invalid. Never modifies
    the row's values — only decides whether commit_import will write it."""
    errors: list[str] = []
    mapped_targets = [v for v in mapping.values() if v]
    for req in REQUIRED_FIELDS:
        if req not in mapped_targets:
            errors.append(f"ستون الزامی نگاشت نشده است: {req}")

    row_results: list[dict] = []
    seen_in_file: set[str] = set()

    for idx, row in df.iterrows():
        rec = {target: row[col] for col, target in mapping.items() if target}
        issues: list[str] = []

        admission_number = _clean(rec.get("admission_number"))
        name = _clean(rec.get("customer_full_name"))
        if not admission_number:
            issues.append("شماره پذیرش خالی است")
        if not name:
            issues.append("نام مشتری خالی است")

        for field in DATE_FIELDS:
            val = _clean(rec.get(field))
            if val is not None:
                try:
                    _parse_date_value(val)
                except Exception:
                    issues.append(f"تاریخ نامعتبر ({field}): {val}")

        for field in MONEY_FIELDS:
            val = _clean(rec.get(field))
            if val is not None:
                try:
                    float(val)
                except ValueError:
                    issues.append(f"مقدار عددی نامعتبر ({field}): {val}")

        if admission_number:
            if admission_number in seen_in_file:
                issues.append("شماره پذیرش تکراری در همین فایل")
            seen_in_file.add(admission_number)

        if issues:
            row_results.append({"row": int(idx) + 2, "status": "invalid", "issues": issues})
            continue

        already_exists = db.execute(
            select(models.AltAdmission.id).where(models.AltAdmission.admission_number == admission_number)
        ).first() is not None
        if already_exists:
            row_results.append({
                "row": int(idx) + 2, "status": "duplicate",
                "issues": [f"شماره پذیرش «{admission_number}» قبلاً وارد شده است"],
            })
        else:
            row_results.append({"row": int(idx) + 2, "status": "new", "issues": []})

    return {
        "n_rows": len(df),
        "n_new": sum(1 for r in row_results if r["status"] == "new"),
        "n_duplicate": sum(1 for r in row_results if r["status"] == "duplicate"),
        "n_invalid": sum(1 for r in row_results if r["status"] == "invalid"),
        "errors": errors,
        "row_results": row_results,
        "row_results_preview": row_results[:200],
        "can_commit": not errors,
    }


def commit_import(db: Session, df: pd.DataFrame, mapping: dict[str, str], dealership_id: int, user_id: int | None) -> dict:
    """Only rows validate() classified as "new" are written. "duplicate" rows
    are skipped (never re-imported, never overwritten); "invalid" rows are
    skipped with their reason already visible in the preview — no value is
    ever coerced to force a row through."""
    validation = validate(db, df, mapping)
    new_rows = {r["row"] for r in validation["row_results"] if r["status"] == "new"}

    created = 0
    for idx, row in df.iterrows():
        if (int(idx) + 2) not in new_rows:
            continue
        rec = {target: row[col] for col, target in mapping.items() if target}

        admission_number = _clean(rec.get("admission_number"))
        name = _clean(rec.get("customer_full_name"))
        national_code = _clean(rec.get("national_code"))

        customer = None
        if national_code:
            customer = db.execute(
                select(models.Customer).where(models.Customer.national_code == national_code)
            ).scalars().first()
        if not customer:
            # ALT does not include a phone number — left blank rather than
            # fabricated; the contact queue clearly shows "نامشخص" for it.
            customer = models.Customer(full_name=name, phone="", national_code=national_code)
            db.add(customer)
            db.flush()

        def _to_date(v):
            v = _clean(v)
            if v is None:
                return None
            try:
                return _parse_date_value(v).date()
            except Exception:
                return None

        def _to_datetime(v):
            v = _clean(v)
            if v is None:
                return None
            try:
                return _parse_date_value(v)
            except Exception:
                return None

        def _to_float(v):
            v = _clean(v)
            if v is None:
                return None
            try:
                return float(v)
            except ValueError:
                return None

        admission = models.AltAdmission(
            admission_number=admission_number,
            invoice_number=_clean(rec.get("invoice_number")),
            invoice_datetime=_to_datetime(rec.get("invoice_datetime")),
            admission_date=_to_date(rec.get("admission_date")),
            vin=_clean(rec.get("vin")),
            national_code=national_code,
            customer_full_name=name,
            cash_payment=_to_float(rec.get("cash_payment")),
            noncash_payment=_to_float(rec.get("noncash_payment")),
            deposit=_to_float(rec.get("deposit")),
            discount=_to_float(rec.get("discount")),
            customer_id=customer.id,
            dealership_id=dealership_id,
            imported_by=user_id,
        )
        db.add(admission)
        db.flush()

        db.add(models.ContactRecord(
            admission_id=admission.id, customer_id=customer.id, dealership_id=dealership_id,
            status=CONTACT_PENDING, created_by=user_id, updated_by=user_id,
        ))
        created += 1

    db.commit()
    return {
        "total": validation["n_rows"], "created": created,
        "duplicates": validation["n_duplicate"], "invalid": validation["n_invalid"],
    }
