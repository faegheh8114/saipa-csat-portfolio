"""Regression coverage for the dashboard UX reorganization pass:

  1. Navigation keeps all 13 existing destinations, admin-only visibility,
     and gains 3 grouping headings (Workflow / Analysis / Admin) that must
     never themselves grant or hide a destination.
  2. The dashboard's tiered reorganization preserves every chart canvas ID
     the existing <script> block binds to, the methodology/sample-size
     captions from the prior statistics-correctness pass, and the teaser
     links to each full-detail page it now summarizes instead of repeating.
  3. Every new EN/FA translation key introduced by this pass has both
     halves present (general EN/FA key-parity check).
"""
from app import i18n, seed
from tests.conftest import login, set_lang


# --------------------------------------------------------------------------
# i18n key parity
# --------------------------------------------------------------------------

def test_every_ui_key_has_both_english_and_persian_text():
    en_keys = set(i18n.UI["en"].keys())
    fa_keys = set(i18n.UI["fa"].keys())
    assert en_keys == fa_keys, f"EN-only: {en_keys - fa_keys}; FA-only: {fa_keys - en_keys}"


# --------------------------------------------------------------------------
# Navigation: all 13 destinations, grouping headings, admin-only gating
# --------------------------------------------------------------------------

ALL_NAV_HREFS = [
    "/", "/customers", "/followups", "/contact-center", "/actions",
    "/comparison", "/reports", "/quarterly-kpi/dashboard", "/analysis",
    "/import", "/contact-center/import", "/quarterly-kpi", "/admin/users",
]
ADMIN_ONLY_HREFS = ["/import", "/contact-center/import", "/quarterly-kpi", "/admin/users"]


def test_admin_sees_all_13_nav_destinations_and_3_group_headings(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/")
    for href in ALL_NAV_HREFS:
        assert f'href="{href}"' in resp.text, f"missing nav destination {href}"
    for heading in ["Workflow", "Analysis", "Admin"]:
        assert heading in resp.text, f"missing nav group heading {heading}"


def test_staff_sees_only_9_destinations_and_no_admin_group_heading(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.get("/")
    for href in ADMIN_ONLY_HREFS:
        assert f'href="{href}"' not in resp.text, f"admin-only destination leaked to staff: {href}"
    assert "Admin" not in resp.text  # the group heading itself must be admin-gated, not just its links
    for href in [h for h in ALL_NAV_HREFS if h not in ADMIN_ONLY_HREFS]:
        assert f'href="{href}"' in resp.text, f"missing staff-visible destination {href}"


def test_admin_only_destinations_remain_403_for_staff_via_direct_url(client, staff_user):
    """Grouping headings are presentation only - the actual route-level
    authorization (require_admin) must be completely unaffected by the
    nav markup change."""
    login(client, "staff1", "staff123")
    for href in ADMIN_ONLY_HREFS:
        resp = client.get(href)
        assert resp.status_code == 403, f"{href} should still be admin-only (got {resp.status_code})"


# --------------------------------------------------------------------------
# Dashboard: chart canvases, tier structure, teaser links, analytical content
# --------------------------------------------------------------------------

def test_dashboard_preserves_all_three_chart_canvas_ids(client, admin_user, db_session):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/")
    for canvas_id in ["questionChart", "reasonChart", "trendChart"]:
        assert f'id="{canvas_id}"' in resp.text


def test_dashboard_has_teaser_links_to_every_full_detail_page(client, admin_user, db_session):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/")
    for href in ["/comparison", "/actions", "/followups", "/analysis"]:
        assert f'href="{href}"' in resp.text, f"missing teaser link to {href}"


def test_dashboard_still_shows_sample_size_captions_and_methodology_hint(client, admin_user, db_session):
    """These came from the prior statistics-correctness pass - the UX
    reorganization must not have dropped them while moving sections
    around."""
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/")
    assert "survey(s) with a computed score" in resp.text
    assert "Spearman rank correlation" in resp.text  # the methodology hint
    assert "not necessarily a causal relationship" in resp.text  # at least one correlation note


def test_dashboard_tier_labels_present_in_english_and_persian(client, admin_user, db_session):
    seed.run_seed(db_session)
    login(client, "admin", "admin123")
    resp = client.get("/")
    assert "Overview" in resp.text and "Trends" in resp.text and "Evidence" in resp.text

    set_lang(client, "fa")
    resp = client.get("/")
    assert "نمای کلی" in resp.text and "روندها" in resp.text and "شواهد" in resp.text


def test_insight_card_accent_uses_logical_border_property():
    """Regression guard for the RTL/LTR audit finding: the accent border
    must be direction-aware (border-inline-start), not the previous
    physical border-right, which rendered on the wrong leading edge in
    the English-default (LTR) layout."""
    css = open("app/static/css/style.css", encoding="utf-8").read()
    assert "border-inline-start: 4px solid var(--primary);" in css
    assert "border-right: 4px solid var(--primary);" not in css
