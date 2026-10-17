"""Phase 2 — quarterly KPI import UI integration tests. Covers only the web
layer (route access, upload -> validate -> preview -> explicit confirm ->
persist, duplicate handling); all Excel parsing/validation/persistence
semantics are Phase 1's (app/quarterly_kpi_importer.py) and are not
retested here — see tests/test_quarterly_kpi_importer.py for those.
"""
import io
from pathlib import Path

import pandas as pd
from sqlalchemy import select

from app import models
from tests.conftest import login, set_lang

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "quarterly_kpi_q3_1403.xlsx"
FIXTURE_BYTES = FIXTURE_PATH.read_bytes()


def _upload(client, content: bytes, filename: str = "quarterly_kpi_q3_1403.xlsx"):
    return client.post(
        "/quarterly-kpi",
        files={"file": (filename, content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        follow_redirects=False,
    )


def _invalid_workbook_bytes() -> bytes:
    """Missing every expected quarterly-KPI header — must be rejected outright."""
    buf = io.BytesIO()
    pd.DataFrame([{"ستون نامرتبط": "x"}]).to_excel(buf, index=False)
    return buf.getvalue()


# ---------------- Access / RBAC ----------------

def test_unauthenticated_user_is_redirected_to_login(client):
    resp = client.get("/quarterly-kpi", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_staff_is_forbidden_from_the_import_page(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.get("/quarterly-kpi")
    assert resp.status_code == 403


def test_staff_cannot_upload_via_direct_post(client, staff_user):
    login(client, "staff1", "staff123")
    resp = _upload(client, FIXTURE_BYTES)
    assert resp.status_code == 403


def test_admin_can_access_the_import_page(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/quarterly-kpi")
    assert resp.status_code == 200


# ---------------- Upload / validation ----------------

def test_valid_workbook_reaches_preview_without_writing_to_database(client, admin_user, db_session):
    login(client, "admin", "admin123")
    resp = _upload(client, FIXTURE_BYTES)
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith("/quarterly-kpi/preview/")

    preview = client.get(location)
    assert preview.status_code == 200
    assert "قابل ثبت" in preview.text
    assert "715" in preview.text  # raw overall_score, unchanged

    # Uploading/validating alone must never create a database record.
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all() == []


def test_invalid_workbook_shows_validation_errors_and_creates_nothing(client, admin_user, db_session):
    login(client, "admin", "admin123")
    resp = _upload(client, _invalid_workbook_bytes())
    assert resp.status_code == 303
    preview = client.get(resp.headers["location"])
    assert preview.status_code == 200
    assert "ورود انجام نشد" in preview.text
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all() == []


def test_non_xlsx_extension_is_rejected_cleanly(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.post(
        "/quarterly-kpi",
        files={"file": ("not_an_excel.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400
    assert "فقط فایل اکسل" in resp.text


def test_corrupt_workbook_is_rejected_without_a_traceback(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.post(
        "/quarterly-kpi",
        files={"file": ("broken.xlsx", b"this is not a real xlsx file", "application/octet-stream")},
    )
    assert resp.status_code == 400
    assert "فایل قابل خواندن نیست" in resp.text


# ---------------- Explicit confirmation persists ----------------

def test_confirmation_persists_exactly_one_kpi_with_its_items(client, admin_user, db_session):
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian success message
    resp = _upload(client, FIXTURE_BYTES)
    import_id = resp.headers["location"].rsplit("/", 1)[-1]

    # Validating/previewing again must still not have written anything.
    client.get(f"/quarterly-kpi/preview/{import_id}")
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all() == []

    commit_resp = client.post(f"/quarterly-kpi/commit/{import_id}", data={"replace_existing": "0"})
    assert commit_resp.status_code == 200
    assert "با موفقیت ثبت شد" in commit_resp.text

    header = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    assert header.dealership_code == "DEMO-0001"
    assert header.year == 1403
    assert header.quarter == 3
    assert header.overall_score == 715.0  # exact raw value, no scale conversion

    items = db_session.execute(
        select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == header.id)
    ).scalars().all()
    assert len(items) == 13


# ---------------- Duplicate handling ----------------

def test_duplicate_import_is_rejected_by_default(client, admin_user, db_session):
    login(client, "admin", "admin123")

    first = _upload(client, FIXTURE_BYTES)
    first_import_id = first.headers["location"].rsplit("/", 1)[-1]
    client.post(f"/quarterly-kpi/commit/{first_import_id}", data={"replace_existing": "0"})
    assert len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()) == 1

    second = _upload(client, FIXTURE_BYTES)
    second_import_id = second.headers["location"].rsplit("/", 1)[-1]
    preview = client.get(f"/quarterly-kpi/preview/{second_import_id}")
    assert preview.status_code == 200
    assert "قبلاً ثبت شده است" in preview.text or "تکراری" in preview.text

    # A plain (non-replace) commit attempt must not overwrite the existing record.
    commit_resp = client.post(f"/quarterly-kpi/commit/{second_import_id}", data={"replace_existing": "0"})
    assert commit_resp.status_code in (200, 303)
    kpis = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(kpis) == 1


def test_explicit_replace_action_overwrites_the_existing_record(client, admin_user, db_session):
    login(client, "admin", "admin123")

    first = _upload(client, FIXTURE_BYTES)
    first_import_id = first.headers["location"].rsplit("/", 1)[-1]
    client.post(f"/quarterly-kpi/commit/{first_import_id}", data={"replace_existing": "0"})
    original = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().one()
    original_id = original.id

    second = _upload(client, FIXTURE_BYTES)
    second_import_id = second.headers["location"].rsplit("/", 1)[-1]

    # The preview must surface the replace option, never apply it implicitly.
    preview = client.get(f"/quarterly-kpi/preview/{second_import_id}")
    assert "بازنویسی" in preview.text

    replace_resp = client.post(f"/quarterly-kpi/commit/{second_import_id}", data={"replace_existing": "1"})
    assert replace_resp.status_code == 200

    kpis = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(kpis) == 1  # still exactly one record for this dealership/year/quarter
    assert kpis[0].id == original_id  # same row updated in place, not a duplicate insert


# ---------------- Regression: commit_import()'s committed=False must never look like success ----------------

def test_commit_returning_committed_false_never_shows_success_or_deletes_the_file(
    client, admin_user, db_session, monkeypatch,
):
    """Reproduces the exact gap found in audit: the router's own pre-check
    validate() can pass, and then, before commit_import()'s *internal*
    validate() call runs, a conflicting (dealership_code, year, quarter)
    record can land (e.g. another admin's concurrent commit). commit_import()
    handles this itself by returning {"committed": False, ...} without
    raising — this test proves the real, unmodified importer functions
    (validate/commit_import are never mocked) still hit that path, and that
    the router's own check on result["committed"] stops it from ever being
    shown as a success or from deleting the still-needed temp file.

    The conflicting row is inserted from inside a wrapper around the *real*
    quarterly_kpi_importer.validate() — the wrapper always delegates to the
    real function and only decides *when*, relative to the two validate()
    calls the commit route makes, the conflict appears. Nothing about
    validation or persistence itself is faked.
    """
    from app.routers import quarterly_kpi_router as qkr

    login(client, "admin", "admin123")
    resp = _upload(client, FIXTURE_BYTES)
    import_id = resp.headers["location"].rsplit("/", 1)[-1]

    preview = client.get(f"/quarterly-kpi/preview/{import_id}")
    assert "قابل ثبت" in preview.text  # genuinely valid before the race is introduced

    real_validate = qkr.quarterly_kpi_importer.validate
    call_count = {"n": 0}

    def racing_validate(df, db, replace_existing=False):
        call_count["n"] += 1
        result = real_validate(df, db, replace_existing=replace_existing)
        if call_count["n"] == 1:
            # Simulate a second admin's commit landing in the window between
            # this route's own pre-check (call #1) and commit_import()'s
            # internal re-validate (call #2) — inserted directly via the
            # same DB session the request itself uses.
            db.add(models.QuarterlyCompanyKPI(
                year=1403, quarter=3, quarter_label="سه ماهه سوم",
                dealership_code="DEMO-0001", dealership_name="ثبت‌شده توسط مدیر دیگر",
            ))
            db.commit()
        return result

    monkeypatch.setattr(qkr.quarterly_kpi_importer, "validate", racing_validate)

    commit_resp = client.post(
        f"/quarterly-kpi/commit/{import_id}", data={"replace_existing": "0"}, follow_redirects=False,
    )

    assert call_count["n"] >= 2  # both the route's own check and commit_import()'s internal one ran
    assert commit_resp.status_code == 303
    assert commit_resp.headers["location"] == f"/quarterly-kpi/preview/{import_id}?conflict=1"
    assert "با موفقیت" not in commit_resp.text

    # The false-success path must not have deleted the still-needed temp file.
    assert qkr._upload_path(import_id).exists()

    # The record inserted by the "other admin" is untouched — our rejected
    # commit attempt never overwrote or duplicated it.
    kpis = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(kpis) == 1
    assert kpis[0].dealership_name == "ثبت‌شده توسط مدیر دیگر"

    # Following the redirect must show the conflict banner, not a success page.
    conflict_page = client.get(commit_resp.headers["location"])
    assert conflict_page.status_code == 200
    assert "با موفقیت ثبت شد" not in conflict_page.text
    assert "مدیر دیگری" in conflict_page.text


# ---------------- Regression: explicit replacement leaves exactly 13 clean items ----------------

def test_explicit_replacement_leaves_exactly_thirteen_items_with_no_duplicate_categories(
    client, admin_user, db_session,
):
    login(client, "admin", "admin123")

    first = _upload(client, FIXTURE_BYTES)
    first_import_id = first.headers["location"].rsplit("/", 1)[-1]
    client.post(f"/quarterly-kpi/commit/{first_import_id}", data={"replace_existing": "0"})

    second = _upload(client, FIXTURE_BYTES)
    second_import_id = second.headers["location"].rsplit("/", 1)[-1]
    replace_resp = client.post(f"/quarterly-kpi/commit/{second_import_id}", data={"replace_existing": "1"})
    assert replace_resp.status_code == 200

    headers = db_session.execute(
        select(models.QuarterlyCompanyKPI).where(
            models.QuarterlyCompanyKPI.dealership_code == "DEMO-0001",
            models.QuarterlyCompanyKPI.year == 1403,
            models.QuarterlyCompanyKPI.quarter == 3,
        )
    ).scalars().all()
    assert len(headers) == 1

    items = db_session.execute(
        select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == headers[0].id)
    ).scalars().all()
    assert len(items) == 13

    category_keys = [i.category_key for i in items]
    assert len(category_keys) == len(set(category_keys))  # no duplicate categories survive a replace


# ---------------- RBAC for preview and commit ----------------

def test_staff_cannot_access_preview(client, admin_user, staff_user):
    login(client, "admin", "admin123")
    resp = _upload(client, FIXTURE_BYTES)
    import_id = resp.headers["location"].rsplit("/", 1)[-1]
    client.post("/logout")

    login(client, "staff1", "staff123")
    resp = client.get(f"/quarterly-kpi/preview/{import_id}")
    assert resp.status_code == 403


def test_staff_cannot_post_commit(client, admin_user, staff_user, db_session):
    login(client, "admin", "admin123")
    resp = _upload(client, FIXTURE_BYTES)
    import_id = resp.headers["location"].rsplit("/", 1)[-1]
    client.post("/logout")

    login(client, "staff1", "staff123")
    resp = client.post(f"/quarterly-kpi/commit/{import_id}", data={"replace_existing": "0"})
    assert resp.status_code == 403
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all() == []
