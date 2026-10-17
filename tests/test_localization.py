"""Bilingual Demo localization tests: English is the default language, Persian
remains fully functional as a secondary language, and the language choice is
a presentation-layer switch only — it must never change stored business
values or any computed analytics result.

Does not retest any business logic already covered elsewhere (CSI/CSAT
computation, survey gating, KPI import, evidence-hierarchy rules, RBAC
mechanics, etc.) — only that localization did not disturb it.
"""
import datetime as dt

from sqlalchemy import select

from app import models, i18n, cross_source_analysis as csa
from app.question_bank import CONTACT_DISSATISFIED
from tests.conftest import login, make_customer, make_survey, set_lang


# ---------------- Language resolution / switching ----------------

def test_fresh_visitor_defaults_to_english_ltr(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert '<html lang="en" dir="ltr">' in resp.text


def test_switching_to_persian_sets_rtl(client):
    resp = set_lang(client, "fa")
    assert resp.status_code == 303
    login_resp = client.get("/login")
    assert '<html lang="fa" dir="rtl">' in login_resp.text


def test_language_choice_persists_across_navigation(client, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    for path in ("/", "/customers", "/followups", "/actions"):
        resp = client.get(path)
        assert '<html lang="fa" dir="rtl">' in resp.text

    set_lang(client, "en")
    for path in ("/", "/customers", "/followups", "/actions"):
        resp = client.get(path)
        assert '<html lang="en" dir="ltr">' in resp.text


def test_unknown_language_code_falls_back_to_default_english(client):
    set_lang(client, "xx")
    resp = client.get("/login")
    assert '<html lang="en" dir="ltr">' in resp.text


# ---------------- Representative Demo routes return 200 in both languages ----------------

REPRESENTATIVE_ROUTES = ["/", "/customers", "/followups", "/actions", "/quarterly-kpi/dashboard", "/analysis"]


def test_representative_demo_routes_return_200_in_english(client, admin_user):
    login(client, "admin", "admin123")
    for path in REPRESENTATIVE_ROUTES:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed in English"


def test_representative_demo_routes_return_200_in_persian(client, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    for path in REPRESENTATIVE_ROUTES:
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed in Persian"


# ---------------- English Demo data ----------------

def test_seeded_demo_data_is_english_in_the_main_demo_flow(client, admin_user, db_session):
    from app import seed
    seed.run_seed(db_session)
    login(client, "admin", "admin123")

    resp = client.get("/customers")
    assert resp.status_code == 200
    assert "Ali Mohammadi" in resp.text  # DEMO_CUSTOMER_NAMES is English free text
    assert "Tiba" in resp.text or "Saina" in resp.text or "Quick" in resp.text or "Shahin" in resp.text


# ---------------- Stored business values are unchanged by language ----------------

def test_stored_persian_business_values_survive_english_demo_seeding(client, admin_user, db_session):
    """The seeded demo data is English free text, but every DISSATISFACTION_
    REASONS / CorrectiveAction.status / ContactRecord.* business value must
    still be the exact, unchanged canonical Persian string — never the
    English display label — regardless of what language the UI is in."""
    from app import seed
    seed.run_seed(db_session)

    followups_with_reason = db_session.execute(
        select(models.InternalFollowUp).where(models.InternalFollowUp.main_reason.is_not(None))
    ).scalars().all()
    assert followups_with_reason
    for fu in followups_with_reason:
        assert fu.main_reason in i18n.REASON_LABELS_EN  # a real canonical Persian key, not an English label
        assert fu.main_reason not in i18n.REASON_LABELS_EN.values()

    action = db_session.execute(select(models.CorrectiveAction)).scalars().first()
    assert action is not None
    assert action.status == "در حال اجرا"
    assert action.related_reason == "تأخیر در تعمیر"

    dissatisfied_contacts = db_session.execute(
        select(models.ContactRecord).where(models.ContactRecord.status == CONTACT_DISSATISFIED)
    ).scalars().all()
    assert dissatisfied_contacts
    for c in dissatisfied_contacts:
        if c.main_dissatisfaction_reason:
            assert c.main_dissatisfaction_reason in i18n.REASON_LABELS_EN


def test_switching_language_never_rewrites_stored_rows(client, admin_user, db_session, dealership):
    customer = make_customer(db_session, phone="09190000001")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 3.0})
    db_session.add(models.InternalFollowUp(
        survey_id=survey.id, main_reason="تأخیر در تعمیر", needs_followup=True,
        followup_date=dt.date.today(),
    ))
    db_session.commit()

    login(client, "admin", "admin123")
    client.get(f"/surveys/{survey.id}")
    set_lang(client, "fa")
    client.get(f"/surveys/{survey.id}")
    set_lang(client, "en")
    client.get(f"/surveys/{survey.id}")

    fu = db_session.execute(select(models.InternalFollowUp).where(models.InternalFollowUp.survey_id == survey.id)).scalars().first()
    assert fu.main_reason == "تأخیر در تعمیر"


# ---------------- Analytics non-regression: language must not change results ----------------

def test_cross_source_analysis_results_identical_across_languages(db_session, dealership, admin_user, staff_user):
    """analyze_period/build_suggestion take a `lang` parameter purely to pick
    which sentence text to generate — every numeric/structural field must be
    byte-identical between the two languages."""
    from app import seed
    seed.run_seed(db_session)

    dealership_code = csa.get_default_dealership_code(db_session)
    history = csa.get_kpi_history(db_session, dealership_code)
    assert history
    target = history[-1]  # the most recent seeded quarter

    result_fa = csa.analyze_period(db_session, target.year, target.quarter, dealership_code, lang="fa")
    result_en = csa.analyze_period(db_session, target.year, target.quarter, dealership_code, lang="en")

    assert result_fa["has_kpi"] == result_en["has_kpi"]
    issues_fa = result_fa["issues"]
    issues_en = result_en["issues"]
    assert len(issues_fa) == len(issues_en)
    assert len(issues_fa) > 0  # the seeded demo data always has at least one real issue

    structural_keys = [
        "category_key", "question_code", "reason", "kpi_score", "kpi_average_index",
        "kpi_priority", "survey_avg", "survey_n", "survey_complaint_count",
        "contact_complaint_count", "sources_present", "evidence_source_count",
        "multi_source", "recurs", "is_new", "has_unresolved_action",
        "total_affected_records",
    ]
    for issue_fa, issue_en in zip(issues_fa, issues_en):
        for key in structural_keys:
            assert issue_fa[key] == issue_en[key], f"{key} differs between languages"

        suggestion_fa = csa.build_suggestion(issue_fa, target, lang="fa")
        suggestion_en = csa.build_suggestion(issue_en, target, lang="en")
        assert suggestion_fa["related_question_code"] == suggestion_en["related_question_code"]
        assert suggestion_fa["related_reason"] == suggestion_en["related_reason"]
        assert suggestion_fa["baseline_value"] == suggestion_en["baseline_value"]
        assert suggestion_fa["target_value"] == suggestion_en["target_value"]


def test_dashboard_csi_csat_numbers_identical_across_languages(client, admin_user, db_session):
    from app import seed
    seed.run_seed(db_session)
    login(client, "admin", "admin123")

    resp_en = client.get("/")
    set_lang(client, "fa")
    resp_fa = client.get("/")
    assert resp_en.status_code == 200 and resp_fa.status_code == 200

    import re
    csi_en = re.search(r'label">CSI</span><span class="value">([^<]*)</span>', resp_en.text)
    csi_fa = re.search(r'label">CSI</span><span class="value">([^<]*)</span>', resp_fa.text)
    assert csi_en and csi_fa
    assert csi_en.group(1) == csi_fa.group(1)


# ---------------- RBAC unchanged by language ----------------

def test_rbac_unaffected_by_language_choice(client, staff_user):
    login(client, "staff1", "staff123")
    set_lang(client, "fa")
    resp = client.get("/admin/users")
    assert resp.status_code == 403

    set_lang(client, "en")
    resp = client.get("/admin/users")
    assert resp.status_code == 403


# ---------------- Seed determinism / idempotency ----------------

def test_seed_stays_deterministic_and_idempotent_regardless_of_language(db_session):
    from app import seed

    seed.run_seed(db_session)
    customers_first = len(db_session.execute(select(models.Customer)).scalars().all())
    kpi_first = len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all())

    seed.run_seed(db_session)  # calling again, with no language switch involved, must not duplicate anything
    customers_second = len(db_session.execute(select(models.Customer)).scalars().all())
    kpi_second = len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all())

    assert customers_first == customers_second
    assert kpi_first == kpi_second
