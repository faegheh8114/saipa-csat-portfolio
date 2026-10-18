"""The Satisfaction & KPI Analysis page must not describe its data as "real".

In the code, a KPI period is "real" when imported rows exist for it (as
opposed to a placeholder), but a reader takes "real data" to mean real
business data - which the demo, seeded with synthetic data, is not. These
tests pin the neutral wording ("imported" / "recorded") in both languages,
and guard EN/FA key parity for the i18n dictionaries.

Wording changes only; no analysis logic or survey workflow is involved.
"""
import re

import app.jalali as jalali_mod
from app.i18n import UI
from tests.conftest import login, set_lang
from tests.test_cross_source_analysis import _make_kpi, _make_survey_complaint

CHANGED_KEYS = [
    "analysis.based_on_data",
    "analysis.compared_to",
    "analysis.issues_hint",
    "analysis.no_data",
]

OLD_PHRASES_EN = [
    "Based on real data",
    "real past quarter",
    "other real quarter",
    "previous real quarters",
    "latest available real period",
    "at least one real recorded complaint",
    "with real evidence",
]
OLD_PHRASES_FA = [
    "بر اساس داده‌های واقعی",
    "فصل واقعی گذشته",
    "فصل واقعی دیگر",
    "فصل‌های واقعی پیشین",
    "دوره واقعی",
    "شکایت واقعی",
    "شواهد واقعی",
]


def _seed_two_quarters_with_recurring_complaint(db_session, dealership):
    """Two imported KPI quarters and the same complaint in both, so the page
    renders the label, the previous-period comparison and the recurrence
    reason."""
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم",
              items={"repair_duration": {"score": 650.0}})
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
              items={"repair_duration": {"score": 600.0}})
    for q in (2, 3):
        start, end = jalali_mod.jalali_quarter_gregorian_range(1403, q)
        _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر",
                               survey_date=start + (end - start) // 2, question_code="Q4", score=2.0)


def _analysis_page(client, lang):
    login(client, "admin", "admin123")
    set_lang(client, lang)
    resp = client.get("/analysis", params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200
    return resp.text


def test_analysis_page_english_uses_imported_wording(client, admin_user, db_session, dealership):
    _seed_two_quarters_with_recurring_complaint(db_session, dealership)
    html = _analysis_page(client, "en")
    assert "Based on the records imported for" in html
    assert "Compared with the latest available imported period" in html
    assert "other previously imported quarter(s)" in html
    for phrase in OLD_PHRASES_EN:
        assert phrase not in html, phrase


def test_analysis_page_persian_uses_imported_wording(client, admin_user, db_session, dealership):
    _seed_two_quarters_with_recurring_complaint(db_session, dealership)
    html = _analysis_page(client, "fa")
    assert "بر اساس رکوردهای واردشده برای" in html
    assert "مقایسه با آخرین دوره واردشده موجود" in html
    assert "فصل واردشده گذشته" in html
    for phrase in OLD_PHRASES_FA:
        assert phrase not in html, phrase


def test_changed_keys_exist_in_both_languages_with_same_placeholders():
    for key in CHANGED_KEYS:
        assert key in UI["en"] and key in UI["fa"], key
        en_fields = set(re.findall(r"{(\w+)}", UI["en"][key]))
        fa_fields = set(re.findall(r"{(\w+)}", UI["fa"][key]))
        assert en_fields == fa_fields, key


def test_changed_keys_contain_no_real_data_claim():
    for key in CHANGED_KEYS:
        assert "real" not in UI["en"][key].lower(), key
        assert "واقعی" not in UI["fa"][key], key


def test_english_and_persian_dictionaries_have_the_same_keys():
    assert set(UI["en"]) == set(UI["fa"])
