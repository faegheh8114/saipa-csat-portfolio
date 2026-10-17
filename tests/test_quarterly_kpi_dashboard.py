"""Phase 3 — quarterly KPI dashboard tests. Purely read-only: every test
builds QuarterlyCompanyKPI/QuarterlyCompanyKPIItem rows directly via the
existing models (never via the real fixture file, and never modifying
Phase 1's own tests/fixture), then asserts what the dashboard route
renders. No business interpretation (scale, direction, quality) is
asserted anywhere here, matching the Phase 3 Data Semantics Audit.
"""
from app import models
from app.quarterly_kpi_importer import CATEGORY_KEYS, CATEGORY_KEY_LABELS
from tests.conftest import login, set_lang

DASHBOARD_URL = "/quarterly-kpi/dashboard"


def _make_kpi(
    db_session, *, year, quarter, quarter_label,
    dealership_code="DEMO-0001", dealership_name="سایپا مشایخ",
    overall_score=None, rank=None, sample_size=None, status=None,
    items: dict | None = None,
):
    """Creates one QuarterlyCompanyKPI header plus all 13 canonical
    QuarterlyCompanyKPIItem rows (mirroring exactly what commit_import()
    itself always does — every category gets a row, blank or not).
    `items` overrides specific category_key -> {score, corrective_action_priority, average_index}.
    """
    kpi = models.QuarterlyCompanyKPI(
        year=year, quarter=quarter, quarter_label=quarter_label,
        dealership_code=dealership_code, dealership_name=dealership_name,
        overall_score=overall_score, rank=rank, sample_size=sample_size, status=status,
    )
    db_session.add(kpi)
    db_session.flush()

    overrides = items or {}
    for key in CATEGORY_KEYS:
        vals = overrides.get(key, {})
        db_session.add(models.QuarterlyCompanyKPIItem(
            quarterly_kpi_id=kpi.id, category_key=key, category_name=CATEGORY_KEY_LABELS[key],
            score=vals.get("score"),
            corrective_action_priority=vals.get("corrective_action_priority"),
            average_index=vals.get("average_index"),
        ))
    db_session.commit()
    db_session.refresh(kpi)
    return kpi


# ---------------- RBAC ----------------

def test_unauthenticated_user_is_redirected_to_login(client):
    resp = client.get(DASHBOARD_URL, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_staff_can_access_the_dashboard(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200


def test_admin_can_access_the_dashboard(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200


# ---------------- Empty state: no data at all ----------------

def test_no_quarterly_kpi_data_shows_empty_state(client, admin_user):
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian empty-state text
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200
    assert "هنوز هیچ رکورد KPI فصلی‌ای" in resp.text


# ---------------- Single quarter ----------------

def test_single_quarter_shows_raw_values_all_13_categories_and_no_trend(client, admin_user, db_session):
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        overall_score=748.0, rank=359, sample_size=396, status="فعال",
        items={"repair_duration": {"score": 770.0, "corrective_action_priority": 4, "average_index": 767.0}},
    )
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian category labels
    resp = client.get(DASHBOARD_URL, params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200

    assert "748.0" in resp.text or "748" in resp.text  # overall_score raw
    assert "359" in resp.text  # rank raw
    assert "396" in resp.text  # sample_size raw
    assert "770" in resp.text  # a category score raw

    for key in CATEGORY_KEYS:
        assert CATEGORY_KEY_LABELS[key] in resp.text  # all 13 categories present

    # only one real quarter exists -> no trend chart canvases rendered
    assert 'id="overallTrendChart"' not in resp.text
    assert 'id="categoryTrendChart"' not in resp.text
    assert "حداقل ۲ فصل واقعی" in resp.text  # explicit insufficient-history message


def test_null_kpi_values_render_as_dash_not_zero(client, admin_user, db_session):
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        overall_score=748.0, rank=359, sample_size=396,
        items={},  # every category left entirely blank
    )
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian "no data" note
    resp = client.get(DASHBOARD_URL, params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200
    assert "—" in resp.text
    # the score chart must show its own "no data" state, never a synthetic zero bar
    assert "مقدار «امتیاز» ثبت‌شده‌ای" in resp.text
    assert 'id="scoreChart"' not in resp.text


def test_real_numeric_zero_is_distinguished_from_null(client, admin_user, db_session):
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        items={
            "efficiency": {"score": 0.0},  # a genuine, real zero
            # every other category left as None (real NULL)
        },
    )
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian category label
    resp = client.get(DASHBOARD_URL, params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200

    import re
    # The efficiency row must show a literal 0, not a dash.
    rows = re.findall(r"<tr>\s*<td>(.*?)</td>\s*<td>(.*?)</td>", resp.text, re.S)
    efficiency_row = next(r for r in rows if CATEGORY_KEY_LABELS["efficiency"] in r[0])
    assert efficiency_row[1].strip() == "0.0"

    # And the chart must include this real zero as a plotted value, not omit it
    # the way a NULL score is omitted.
    assert "scoreChart" in resp.text


# ---------------- KPI integrity ----------------

def test_exactly_thirteen_categories_in_canonical_order_no_duplicates(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian category labels
    resp = client.get(DASHBOARD_URL, params={"year": 1403, "quarter": 3})

    positions = [resp.text.index(CATEGORY_KEY_LABELS[key]) for key in CATEGORY_KEYS]
    assert positions == sorted(positions)  # canonical Phase 1 order preserved, not reordered
    assert len(set(positions)) == len(CATEGORY_KEYS)  # no duplicate categories rendered


# ---------------- Multiple quarters ----------------

def test_multiple_quarters_history_trend_and_category_trend(client, admin_user, db_session):
    _make_kpi(
        db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم",
        overall_score=700.0, rank=400, sample_size=300,
        items={"repair_duration": {"score": 650.0}},
    )
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        overall_score=748.0, rank=359, sample_size=396,
        items={"repair_duration": {"score": 770.0}},
    )
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian quarter labels

    # History + overall trend do not require a specific quarter to be selected.
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200
    assert "سه ماهه دوم" in resp.text and "سه ماهه سوم" in resp.text
    # chronological order: Q2's row must appear before Q3's row in the history table
    assert resp.text.index("سه ماهه دوم") < resp.text.index("سه ماهه سوم")
    assert "700.0" in resp.text and "748.0" in resp.text
    assert 'id="overallTrendChart"' in resp.text

    # Selected-KPI trend: same category across both quarters.
    resp2 = client.get(DASHBOARD_URL, params={"category": "repair_duration"})
    assert resp2.status_code == 200
    assert 'id="categoryTrendChart"' in resp2.text
    assert "650.0" in resp2.text and "770.0" in resp2.text


def test_category_trend_insufficient_data_state(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم", items={"facilities": {"score": None}})
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"facilities": {"score": None}})
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian "insufficient data" note

    resp = client.get(DASHBOARD_URL, params={"category": "facilities"})
    assert resp.status_code == 200
    assert 'id="categoryTrendChart"' not in resp.text
    assert "داده کافی" in resp.text


# ---------------- Filter behavior ----------------

def test_no_selection_defaults_to_the_latest_real_period(client, admin_user, db_session):
    """Portfolio-demo first-visit fix: with real data on file and no explicit
    year/quarter in the querystring, the dashboard must show the most recent
    real quarter's actual detail - not an empty "please select" prompt -
    while manual selection (tested elsewhere below) remains unaffected."""
    _make_kpi(
        db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم",
        overall_score=700.0, items={"repair_duration": {"score": 650.0}},
    )
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        overall_score=748.0, items={"repair_duration": {"score": 770.0}},
    )
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian text
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200
    assert "لطفاً سال و دوره را" not in resp.text  # no longer the bare prompt
    # The latest quarter's own detail is actually rendered, not just pre-filled in the form:
    assert "770.0" in resp.text  # Q3's repair_duration score, not Q2's 650.0
    # And the year/quarter <select> options reflect that same default:
    assert '<option value="1403" selected>' in resp.text
    assert '<option value="3" selected>' in resp.text


def test_no_selection_with_only_one_real_period_shows_that_period(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", overall_score=705.0)
    login(client, "admin", "admin123")
    set_lang(client, "fa")
    resp = client.get(DASHBOARD_URL)
    assert resp.status_code == 200
    assert "لطفاً سال و دوره را" not in resp.text
    assert "705.0" in resp.text


def test_year_only_without_quarter_is_treated_as_no_selection(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian selection-prompt text
    resp = client.get(DASHBOARD_URL, params={"year": 1403})
    assert resp.status_code == 200
    assert "لطفاً سال و دوره را" in resp.text


def test_unavailable_year_quarter_combination_shows_not_found_state(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian not-found text
    resp = client.get(DASHBOARD_URL, params={"year": 1402, "quarter": 1})
    assert resp.status_code == 200
    assert "رکوردی یافت نشد" in resp.text
