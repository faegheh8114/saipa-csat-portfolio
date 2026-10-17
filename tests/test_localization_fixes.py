"""Regression tests for the four confirmed English-demo localization defects
found by the Final Demo Readiness Audit (F1-F4):

  F1 - REASON_OWNER_MAP department names were emitted raw into the English UI.
  F2 - analytics.correlation_insights() was hardcoded Persian with no `lang`.
  F3 - /actions never resolved/passed the active language to generate_suggestions().
  F4 - cross_source_analysis.html joined translated lists with Persian
       punctuation ('،' / '؛') regardless of language.

Each fix is presentation-only: the underlying business values, lookups and
calculations are asserted identical regardless of language.
"""
import re
from html.parser import HTMLParser

from app import i18n, analytics, seed, jalali, models
from app.question_bank import REASON_OWNER_MAP
from app.corrective_actions import generate_suggestions
from tests.conftest import login, set_lang


class _TextExtractor(HTMLParser):
    """Extracts only visible text nodes, excluding tag attributes and
    <script>/<style> bodies - so canonical values correctly embedded in
    hidden form fields are not mistaken for visible UI leakage."""
    def __init__(self):
        super().__init__()
        self._skip = False
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            self.chunks.append(data)


def visible_text(html: str) -> str:
    p = _TextExtractor()
    p.feed(html)
    return "".join(p.chunks)


def _current_quarter():
    jy, jm = jalali.current_jalali_year_month()
    return jy, (jm - 1) // 3 + 1


# =============================================================================
# F1 - Owner localization
# =============================================================================

def test_owner_label_translates_every_canonical_owner_to_natural_english():
    for owner in set(REASON_OWNER_MAP.values()):
        en = i18n.owner_label(owner, "en")
        assert en != owner, f"{owner!r} was not translated"


def test_owner_label_persian_display_is_unchanged():
    for owner in set(REASON_OWNER_MAP.values()):
        assert i18n.owner_label(owner, "fa") == owner


def test_owner_label_falls_back_safely_for_an_unmapped_custom_owner():
    # Free-text owners an admin typed by hand (not from REASON_OWNER_MAP)
    # must pass through unchanged in both languages - never crash, never
    # invent a translation for text the map doesn't know about.
    assert i18n.owner_label("سرپرست خدمات", "en") == "سرپرست خدمات"
    assert i18n.owner_label("سرپرست خدمات", "fa") == "سرپرست خدمات"
    assert i18n.owner_label(None, "en") is None


def test_generate_suggestions_owner_lookup_is_identical_across_languages(db_session, admin_user):
    seed.run_seed(db_session)
    fa_suggestions = generate_suggestions(db_session, top_n=3, lang="fa")
    en_suggestions = generate_suggestions(db_session, top_n=3, lang="en")
    assert len(fa_suggestions) == len(en_suggestions) > 0
    for fa_s, en_s in zip(fa_suggestions, en_suggestions):
        # The canonical owner VALUE returned by generate_suggestions() must
        # be byte-identical regardless of `lang` - only a later, separate
        # display step (owner_label()) may translate it for rendering.
        assert fa_s["owner"] == en_s["owner"]
        assert fa_s["owner"] in REASON_OWNER_MAP.values() or fa_s["owner"] == "مدیریت نمایندگی"
        assert fa_s["related_reason"] == en_s["related_reason"]
        assert fa_s["related_question_code"] == en_s["related_question_code"]
        assert fa_s["baseline_value"] == en_s["baseline_value"]
        assert fa_s["target_value"] == en_s["target_value"]
        assert fa_s["deadline"] == en_s["deadline"]


def test_creating_an_action_in_english_mode_stores_the_canonical_owner_unchanged(client, db_session, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "en")  # explicit, though English is already the default
    canonical_owner = "واحد فنی"  # a real REASON_OWNER_MAP value
    resp = client.post("/actions/new", data={
        "title": "Test action", "problem": "p", "evidence": "e", "root_cause": "r",
        "action": "a", "owner": canonical_owner, "kpi_name": "k",
    }, follow_redirects=False)
    assert resp.status_code == 303
    action = db_session.query(models.CorrectiveAction).order_by(models.CorrectiveAction.id.desc()).first()
    assert action.owner == canonical_owner  # never silently replaced with its English display label
    assert action.owner != i18n.owner_label(canonical_owner, "en")


def test_actions_page_suggestion_owner_display_is_english_by_default(client, db_session, admin_user):
    seed.run_seed(db_session)
    fa_suggestions = generate_suggestions(db_session, top_n=3, lang="fa")
    login(client, "admin", "admin123")
    resp = client.get("/actions")
    assert resp.status_code == 200
    text = visible_text(resp.text)
    for s in fa_suggestions:
        owner = s["owner"]
        if owner in i18n.OWNER_LABELS_EN:
            assert i18n.OWNER_LABELS_EN[owner] in text
            assert owner not in text  # the raw Persian department name must not be VISIBLE text
            # (it is still correctly present in a hidden <input value="..."> /
            # data-suggestion JSON attribute so the create-action flow keeps
            # working - that's asserted separately above, and attributes are
            # excluded from `text` by visible_text()'s HTML parsing.)


def test_actions_page_suggestion_owner_display_remains_persian_when_selected(client, db_session, admin_user):
    seed.run_seed(db_session)
    fa_suggestions = generate_suggestions(db_session, top_n=3, lang="fa")
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get("/actions")
    text = visible_text(resp.text)
    for s in fa_suggestions:
        assert s["owner"] in text


# =============================================================================
# F2 - Correlation insights localization
# =============================================================================

def test_correlation_insights_default_language_is_still_persian(db_session, admin_user):
    seed.run_seed(db_session)
    insights = analytics.correlation_insights(db_session)  # no lang passed - must behave exactly as before
    scored = [i for i in insights if i["r"] is not None]
    assert scored
    assert all("علّی" in i["note"] for i in scored)


def test_correlation_insights_english_mode_is_natural_english(db_session, admin_user):
    seed.run_seed(db_session)
    insights = analytics.correlation_insights(db_session, lang="en")
    scored = [i for i in insights if i["r"] is not None]
    assert scored
    for i in scored:
        assert "علّی" not in i["note"]
        assert "همبستگی" not in i["note"]
        assert "causal" in i["note"]
        assert not re.search(r"[؀-ۿ]", i["description"])


def test_correlation_insights_numeric_results_identical_across_languages(db_session, admin_user):
    seed.run_seed(db_session)
    fa = analytics.correlation_insights(db_session, lang="fa")
    en = analytics.correlation_insights(db_session, lang="en")
    assert len(fa) == len(en) > 0
    for f, e in zip(fa, en):
        assert f["n"] == e["n"]
        assert f["r"] == e["r"]


def test_correlation_description_label_matches_expected_english_text():
    assert i18n.correlation_description_label("تأخیر در تعمیر → رضایت کلی", "en") == "Repair Delay → Overall Satisfaction"
    assert i18n.correlation_description_label("تأخیر در تعمیر → رضایت کلی", "fa") == "تأخیر در تعمیر → رضایت کلی"


def test_dashboard_correlation_section_is_english_by_default(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/")
    assert resp.status_code == 200
    assert "علّی" not in resp.text


def test_dashboard_correlation_section_remains_persian_when_selected(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get("/")
    assert "علّی" in resp.text


# =============================================================================
# F3 - /actions language wiring
# =============================================================================

def test_actions_route_suggestions_are_english_by_default(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/actions")
    assert resp.status_code == 200
    assert "out of 10" in resp.text
    assert "از ۱۰ است" not in resp.text


def test_actions_route_suggestions_remain_persian_when_selected(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get("/actions")
    assert resp.status_code == 200
    assert "از ۱۰ است" in resp.text


def test_actions_route_suggestion_structure_unchanged_by_language(db_session, admin_user):
    seed.run_seed(db_session)
    fa = generate_suggestions(db_session, top_n=3, lang="fa")
    en = generate_suggestions(db_session, top_n=3, lang="en")
    assert len(fa) == len(en) > 0
    for f, e in zip(fa, en):
        assert f["related_question_code"] == e["related_question_code"]
        assert f["related_reason"] == e["related_reason"]
        assert f["baseline_value"] == e["baseline_value"]
        assert f["target_value"] == e["target_value"]
        assert f["owner"] == e["owner"]
        assert f["deadline"] == e["deadline"]


# =============================================================================
# F4 - Cross-source analysis list separators
# =============================================================================

def test_cross_source_analysis_english_uses_english_punctuation(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    jy, q = _current_quarter()
    resp = client.get(f"/analysis?year={jy}&quarter={q}")
    assert resp.status_code == 200
    text = visible_text(resp.text)
    issues_line = re.search(r"Issues identified:?([^\n<]*)", text)
    assert issues_line is not None
    # The current seeded quarter has multiple real issues (Repair Delay,
    # Cost, ...), so the join separator is actually exercised here, not
    # just a vacuously-true 1-item list.
    assert issues_line.group(1).count(",") >= 1
    assert "،" not in text  # Persian comma must not appear in visible English text
    assert "؛" not in text  # Persian semicolon must not appear in visible English text


def test_cross_source_analysis_persian_still_uses_persian_punctuation(client, db_session, admin_user):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    jy, q = _current_quarter()
    resp = client.get(f"/analysis?year={jy}&quarter={q}")
    assert resp.status_code == 200
    text = visible_text(resp.text)
    assert "،" in text or "؛" in text


# =============================================================================
# Business-logic invariance (cross-cutting, covers all four fixes together)
# =============================================================================

def test_full_analysis_result_business_fields_identical_across_languages(db_session, admin_user):
    """End-to-end invariance check across the exact fields the audit flagged:
    issue detection, source counts, multi-source flag, priority ordering,
    evidence selection, owner lookup key - comparing a full analyze_period()
    call in both languages against the same seeded data."""
    from app import cross_source_analysis as csa

    seed.run_seed(db_session)
    dealership_code = csa.get_default_dealership_code(db_session)
    history = csa.get_kpi_history(db_session, dealership_code)
    target = history[-1]

    fa = csa.analyze_period(db_session, target.year, target.quarter, dealership_code, lang="fa")
    en = csa.analyze_period(db_session, target.year, target.quarter, dealership_code, lang="en")

    assert fa["has_kpi"] == en["has_kpi"] is True
    assert len(fa["issues"]) == len(en["issues"]) > 0
    for f_issue, e_issue in zip(fa["issues"], en["issues"]):
        assert f_issue["category_key"] == e_issue["category_key"]
        assert f_issue["reason"] == e_issue["reason"]
        assert f_issue["kpi_score"] == e_issue["kpi_score"]
        assert f_issue["survey_complaint_count"] == e_issue["survey_complaint_count"]
        assert f_issue["contact_complaint_count"] == e_issue["contact_complaint_count"]
        assert f_issue["sources_present"] == e_issue["sources_present"]
        assert f_issue["evidence_source_count"] == e_issue["evidence_source_count"]
        assert f_issue["multi_source"] == e_issue["multi_source"]
        assert f_issue["display_order"] == e_issue["display_order"]

        f_sugg = csa.build_suggestion(f_issue, target, lang="fa")
        e_sugg = csa.build_suggestion(e_issue, target, lang="en")
        assert f_sugg["owner"] == e_sugg["owner"]  # canonical owner lookup unaffected by F1's display fix
        assert f_sugg["related_reason"] == e_sugg["related_reason"]
        assert f_sugg["baseline_value"] == e_sugg["baseline_value"]
        assert f_sugg["target_value"] == e_sugg["target_value"]


# =============================================================================
# Reports page month label - English mode must show the Gregorian month/year
# (derived from the existing Jalali->Gregorian resolution), never a bare
# "Jalali Month N (<Persian name>)" placeholder. Persian mode, filtering
# semantics, and any unrelated caller of jalali_month_name() are unchanged.
# =============================================================================

def test_jalali_month_name_english_resolves_to_the_correct_gregorian_month():
    # Known example also used by test_jalali.py: Jalali 1405/05 -> 2026-08.
    assert i18n.jalali_month_name(5, "en", 1405) == "August 2026"


def test_jalali_month_name_english_without_a_year_keeps_the_old_placeholder():
    # Unrelated callers (e.g. company_result_form.html) that don't pass a
    # year must see exactly the previous behavior, unchanged.
    assert i18n.jalali_month_name(8, "en") == "Jalali Month 8 (آبان)"


def test_jalali_month_name_persian_is_unaffected_by_the_year_argument():
    assert i18n.jalali_month_name(8, "fa", 1405) == "آبان"
    assert i18n.jalali_month_name(8, "fa") == "آبان"


def test_reports_page_english_month_selector_has_no_persian_month_name(client, db_session, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/reports")
    assert resp.status_code == 200
    month_select = re.search(r'<select name="jalali_month">.*?</select>', resp.text, re.S)
    assert month_select is not None
    month_select_html = month_select.group(0)
    # Scoped to the month <select> itself - full_name values elsewhere on the
    # page (e.g. a user's own Persian display name) are unrelated free text
    # and may legitimately contain a 2-letter month-name substring (e.g. "دی").
    assert not any(name in month_select_html for name in jalali.PERSIAN_MONTH_NAMES)
    assert "Jalali Month" not in month_select_html


def test_reports_page_english_month_selector_shows_gregorian_labels(client, db_session, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/reports?jalali_year=1405&jalali_month=5")
    assert resp.status_code == 200
    assert "August 2026" in resp.text


def test_reports_page_persian_month_selector_still_shows_jalali_names(client, db_session, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get("/reports?jalali_year=1405&jalali_month=5")
    assert resp.status_code == 200
    assert "مرداد" in resp.text


def test_reports_page_filtering_still_resolves_the_same_gregorian_month(client, db_session, admin_user):
    """Regression guard: the month-label display fix must not touch which
    Gregorian month the report actually filters on."""
    login(client, "admin", "admin123")
    resp = client.get("/reports?jalali_year=1405&jalali_month=5")
    assert resp.status_code == 200
    assert jalali.jalali_month_to_gregorian_year_month(1405, 5) == "2026-08"
    assert "August 2026" in resp.text  # the report's own title uses the same resolved month


def test_company_result_form_month_selector_is_unaffected(client, db_session, admin_user):
    """Unrelated page sharing the same jalali_month_name() helper must keep
    its exact previous English output."""
    login(client, "admin", "admin123")
    resp = client.get("/comparison/company-result/new")
    assert resp.status_code == 200
    assert "Jalali Month 8" in resp.text


# =============================================================================
# G1-G3 - Upload-form body text (label / button / hint) on the three
# admin-only import upload pages. English mode must contain no raw Persian
# form text; Persian mode must be exactly unchanged. The deep validation
# tables on the preview/result pages (G4-style content) remain out of scope
# and untouched.
# =============================================================================

def _form_block(html: str) -> str:
    # Scoped to the upload form specifically (enctype="multipart/form-data")
    # - the page also has base.html's own logout <form>, which legitimately
    # contains the logged-in user's own (unrelated) Persian display name.
    m = re.search(r'<form[^>]*enctype="multipart/form-data".*?</form>', html, re.S)
    assert m is not None, "expected the file-upload <form> on this page"
    return m.group(0)


def _hint_block(html: str) -> str:
    m = re.search(r'<p class="hint">.*?</p>', html, re.S)
    assert m is not None, "expected a <p class=\"hint\"> on this upload page"
    return m.group(0)


UPLOAD_PAGES = {
    "alt": "/contact-center/import",
    "kpi": "/quarterly-kpi",
    "excel": "/import",
}


def test_upload_forms_are_english_by_default(client, db_session, admin_user):
    login(client, "admin", "admin123")
    for name, path in UPLOAD_PAGES.items():
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} did not return 200"
        form_html = _form_block(resp.text)
        hint_html = _hint_block(resp.text)
        assert not re.search(r"[؀-ۿ]", form_html), f"{path}: raw Persian text in <form> (label/button)"
        assert not re.search(r"[؀-ۿ]", hint_html), f"{path}: raw Persian text in hint"


def test_upload_forms_show_the_expected_english_wording(client, db_session, admin_user):
    login(client, "admin", "admin123")

    resp = client.get("/contact-center/import")
    assert "ALT Excel File (xlsx)" in resp.text
    assert "Upload &amp; Preview" in resp.text or "Upload & Preview" in resp.text

    resp = client.get("/quarterly-kpi")
    assert "Quarterly KPI Excel File (xlsx)" in resp.text
    assert "Upload &amp; Validate" in resp.text or "Upload & Validate" in resp.text

    resp = client.get("/import")
    assert "Excel File (xlsx)" in resp.text
    assert "Upload &amp; Preview" in resp.text or "Upload & Preview" in resp.text


def test_upload_forms_remain_persian_when_selected(client, db_session, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")

    resp = client.get("/contact-center/import")
    assert "فایل اکسل ALT (xlsx)" in resp.text
    assert "بارگذاری و پیش‌نمایش" in resp.text
    assert "شماره پذیرش" in resp.text

    resp = client.get("/quarterly-kpi")
    assert "فایل اکسل KPI فصلی (xlsx)" in resp.text
    assert "بارگذاری و اعتبارسنجی" in resp.text
    assert "این ورود اطلاعات کاملاً مجزا" in resp.text

    resp = client.get("/import")
    assert "فایل اکسل (xlsx)" in resp.text
    assert "بارگذاری و پیش‌نمایش" in resp.text
    assert "داده وارد شده با برچسب" in resp.text


def test_upload_pages_access_control_is_unchanged(client, staff_user, admin_user):
    login(client, "staff1", "staff123")
    for path in UPLOAD_PAGES.values():
        resp = client.get(path)
        assert resp.status_code == 403, f"{path} should still be admin-only"

    login(client, "admin", "admin123")
    for path in UPLOAD_PAGES.values():
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} should be reachable by admin"
