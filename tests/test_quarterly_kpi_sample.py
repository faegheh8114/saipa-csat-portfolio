"""Public-demo "Download Sample KPI Excel" feature.

Covers the new /quarterly-kpi/sample download route and its template entry
point, and proves the downloaded workbook is not a fake/static demo: it is
fed through the real, unmodified importer pipeline exactly as a real
company file would be (validate -> upload -> preview -> explicit confirm ->
persist -> visible on the dashboard). No importer/validation/persistence
logic is touched or duplicated by these tests or by the feature itself.
"""
import io
import re

import pandas as pd
from sqlalchemy import select

from app import models, quarterly_kpi_importer as qki, quarterly_kpi_sample as sample_mod
from tests.conftest import login, set_lang

SAMPLE_URL = "/quarterly-kpi/sample"


def _download_sample(client) -> bytes:
    resp = client.get(SAMPLE_URL)
    assert resp.status_code == 200
    return resp.content


# ---------------- Route reachability, headers, access control ----------------

def test_sample_download_reachable_for_admin(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get(SAMPLE_URL)
    assert resp.status_code == 200


def test_sample_download_content_type_and_filename(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get(SAMPLE_URL)
    assert resp.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    content_disposition = resp.headers["content-disposition"]
    assert "attachment" in content_disposition
    assert sample_mod.SAMPLE_FILENAME in content_disposition
    assert "sample" in sample_mod.SAMPLE_FILENAME.lower()


def test_sample_download_requires_admin(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.get(SAMPLE_URL)
    assert resp.status_code == 403


def test_sample_download_requires_authentication(client):
    resp = client.get(SAMPLE_URL, follow_redirects=False)
    assert resp.status_code in (302, 303)


def test_existing_quarterly_kpi_routes_access_control_unaffected(client, staff_user, admin_user):
    """Regression guard: adding /sample must not loosen or change access
    control on the existing upload/preview/commit/dashboard routes."""
    login(client, "staff1", "staff123")
    assert client.get("/quarterly-kpi").status_code == 403
    assert client.get("/quarterly-kpi/dashboard").status_code == 200  # dashboard is require_user, not admin-only

    login(client, "admin", "admin123")
    assert client.get("/quarterly-kpi").status_code == 200


# ---------------- Workbook structure and real-importer compatibility ----------------

def test_sample_workbook_has_the_exact_expected_columns(client, admin_user):
    login(client, "admin", "admin123")
    content = _download_sample(client)
    df = pd.read_excel(io.BytesIO(content), dtype=str)
    assert set(df.columns) == set(qki.ALL_MAPPED_HEADERS)
    assert len(df) == 1


def test_sample_workbook_passes_real_validation_cleanly(client, admin_user, db_session):
    login(client, "admin", "admin123")
    content = _download_sample(client)
    df = pd.read_excel(io.BytesIO(content), dtype=str)
    validation = qki.validate(df, db_session, replace_existing=False)
    assert validation["errors"] == []
    assert validation["row_issues"] == []
    assert validation["can_commit"] is True
    assert len(validation["records"]) == 1


def test_sample_workbook_is_independently_generated_not_copied_from_the_test_fixture(client, admin_user):
    """The public sample (app/quarterly_kpi_sample.py) and the importer test
    fixture (tests/fixtures/quarterly_kpi_q3_1403.xlsx) are both synthetic,
    but they must remain two independently-generated datasets, not one
    silently reused as the other — otherwise a change to the test fixture
    could accidentally change what the public demo route serves, or vice
    versa. This is checked via two fields deliberately kept different
    between the two (warranty code, production-site wording)."""
    login(client, "admin", "admin123")
    content = _download_sample(client)
    df = pd.read_excel(io.BytesIO(content), dtype=str)
    row = df.iloc[0]
    assert row["کد گارانتی"] == "DEMO-0000"
    assert row["نام نمایندگی"] == "سایپا مشایخ"
    assert "مصنوعی" in row["سايت توليد خودرو"] or "نمونه" in row["سايت توليد خودرو"]
    # Must not match the (also synthetic) test-fixture file's own distinct values.
    assert row["کد گارانتی"] != "DEMO-FIX01"
    assert row["سايت توليد خودرو"] != "سایت تولید نمونه"


# ---------------- Full real pipeline: download -> upload -> preview -> confirm -> persist -> dashboard ----------------

def test_sample_workbook_full_import_pipeline_and_dashboard_visibility(client, admin_user, db_session):
    login(client, "admin", "admin123")
    content = _download_sample(client)

    before = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(before) == 0

    upload_resp = client.post(
        "/quarterly-kpi",
        files={"file": (sample_mod.SAMPLE_FILENAME, content,
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        follow_redirects=False,
    )
    assert upload_resp.status_code == 303
    import_id = upload_resp.headers["location"].rsplit("/", 1)[-1]

    # Preview must show a clean, committable validation - nothing written yet.
    preview_resp = client.get(f"/quarterly-kpi/preview/{import_id}")
    assert preview_resp.status_code == 200
    assert db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all() == []

    # Explicit confirmation is required before anything is persisted.
    commit_resp = client.post(f"/quarterly-kpi/commit/{import_id}", data={"replace_existing": "0"})
    assert commit_resp.status_code == 200

    persisted = db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()
    assert len(persisted) == 1
    kpi = persisted[0]
    assert kpi.dealership_code == "DEMO-0001"
    assert kpi.year == 1401
    assert kpi.quarter == 1
    assert kpi.overall_score == 735.0

    items = db_session.execute(
        select(models.QuarterlyCompanyKPIItem).where(models.QuarterlyCompanyKPIItem.quarterly_kpi_id == kpi.id)
    ).scalars().all()
    assert len(items) == len(qki.CATEGORY_KEYS)  # all 13 categories always created, blank or not

    # The imported data must now be visible through the existing, unmodified dashboard.
    dashboard_resp = client.get("/quarterly-kpi/dashboard", params={"year": 1401, "quarter": 1})
    assert dashboard_resp.status_code == 200
    assert "735" in dashboard_resp.text  # overall_score
    assert "250" in dashboard_resp.text  # rank
    assert "180" in dashboard_resp.text  # sample_size


# ---------------- Localization ----------------

def test_english_kpi_upload_page_shows_the_sample_download_action(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/quarterly-kpi")
    assert resp.status_code == 200
    assert "Download Sample KPI Excel" in resp.text
    assert 'href="/quarterly-kpi/sample"' in resp.text
    hint = re.search(r'class="hint" style="margin-top:0;">(.*?)</p>', resp.text, re.S)
    assert hint is not None
    assert not re.search(r"[؀-ۿ]", hint.group(1))  # no raw Persian in the English hint


def test_persian_kpi_upload_page_shows_the_localized_sample_download_action(client, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get("/quarterly-kpi")
    assert resp.status_code == 200
    assert "دانلود نمونه فایل اکسل KPI" in resp.text
    assert 'href="/quarterly-kpi/sample"' in resp.text
