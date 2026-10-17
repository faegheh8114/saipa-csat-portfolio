"""Phase 4 — cross-source KPI / CSAT / Contact-Center analysis tests.

Every test builds its data directly via the existing models (never via the
real quarterly-KPI fixture, never via seed.py's demo data unless a test is
specifically about seed.py) so each test is self-contained and traces its
own expected result. See app/cross_source_analysis.py for the exact,
documented rules being tested (issue detection requires a real recorded
complaint from survey or contact-center; KPI values are always evidence,
never the trigger; no thresholds/scales/directions are assumed anywhere).
"""
import datetime as dt

from sqlalchemy import select

from app import models, cross_source_analysis as csa
from app.quarterly_kpi_importer import CATEGORY_KEYS
from app.corrective_actions import generate_suggestions
from tests.conftest import make_customer, make_survey, login, set_lang

DEALERSHIP_CODE = "DEMO-0001"


def _make_kpi(db_session, *, year, quarter, quarter_label, dealership_code=DEALERSHIP_CODE,
              overall_score=None, rank=None, sample_size=None, items: dict | None = None):
    kpi = models.QuarterlyCompanyKPI(
        year=year, quarter=quarter, quarter_label=quarter_label, dealership_code=dealership_code,
        dealership_name="سایپا مشایخ", overall_score=overall_score, rank=rank, sample_size=sample_size,
        status="فعال",
    )
    db_session.add(kpi)
    db_session.flush()
    overrides = items or {}
    for key in CATEGORY_KEYS:
        vals = overrides.get(key, {})
        db_session.add(models.QuarterlyCompanyKPIItem(
            quarterly_kpi_id=kpi.id, category_key=key, category_name=key,
            score=vals.get("score"), corrective_action_priority=vals.get("corrective_action_priority"),
            average_index=vals.get("average_index"),
        ))
    db_session.commit()
    db_session.refresh(kpi)
    return kpi


def _make_survey_complaint(db_session, dealership, *, reason, survey_date, question_code, score, source="direct_call"):
    customer = make_customer(db_session, name=f"مشتری {reason} {survey_date}", phone=f"091100{abs(hash((reason, str(survey_date)))) % 100000:05d}")
    survey = make_survey(db_session, customer, dealership, survey_date=survey_date, source=source,
                          answers={question_code: score})
    db_session.add(models.InternalFollowUp(
        survey_id=survey.id, main_reason=reason, customer_explanation="test", is_actionable=True,
    ))
    db_session.commit()
    return survey


def _make_alt_dissatisfied(db_session, dealership, *, reason, imported_at):
    customer = make_customer(db_session, name=f"مشتری ALT {reason} {imported_at}", phone="", national_code=f"TESTNC{abs(hash((reason, str(imported_at)))) % 100000}")
    admission = models.AltAdmission(
        admission_number=f"TEST-{abs(hash((reason, str(imported_at)))) % 10_000_000}",
        customer_full_name=customer.full_name, customer_id=customer.id, dealership_id=dealership.id,
        imported_at=imported_at,
    )
    db_session.add(admission)
    db_session.flush()
    survey = models.Survey(
        customer_id=customer.id, dealership_id=dealership.id, survey_date=imported_at.date(),
        source="daily_contact", is_low_score=True,
    )
    db_session.add(survey)
    db_session.flush()
    contact = models.ContactRecord(
        admission_id=admission.id, customer_id=customer.id, dealership_id=dealership.id,
        status="مشتری ناراضی", main_dissatisfaction_reason=reason, linked_survey_id=survey.id,
    )
    db_session.add(contact)
    db_session.add(models.InternalFollowUp(survey_id=survey.id, main_reason=reason, customer_explanation="test", is_actionable=True))
    db_session.commit()
    return contact


# ---------------- 1. KPI retrieval ----------------

def test_get_kpi_period_returns_the_exact_matching_record(db_session):
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم")
    kpi = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    found = csa.get_kpi_period(db_session, DEALERSHIP_CODE, 1403, 3)
    assert found.id == kpi.id


def test_get_kpi_period_returns_none_when_absent(db_session):
    assert csa.get_kpi_period(db_session, DEALERSHIP_CODE, 1403, 1) is None


def test_get_kpi_history_is_chronological(db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    _make_kpi(db_session, year=1402, quarter=4, quarter_label="سه ماهه چهارم")
    history = csa.get_kpi_history(db_session, DEALERSHIP_CODE)
    assert [(h.year, h.quarter) for h in history] == [(1402, 4), (1403, 1), (1403, 3)]


# ---------------- 2. Previous-real-quarter lookup ----------------

def test_previous_quarter_is_the_immediately_preceding_real_record(db_session):
    _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم")
    current = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    previous = csa.get_previous_kpi_period(db_session, current)
    assert (previous.year, previous.quarter) == (1403, 2)


def test_previous_quarter_skips_a_gap_rather_than_fabricating_it(db_session):
    _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    current = _make_kpi(db_session, year=1403, quarter=4, quarter_label="سه ماهه چهارم")  # Q2/Q3 never imported
    previous = csa.get_previous_kpi_period(db_session, current)
    assert (previous.year, previous.quarter) == (1403, 1)  # the real one, not a fabricated Q3


def test_no_previous_quarter_when_this_is_the_first_real_record(db_session):
    current = _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    assert csa.get_previous_kpi_period(db_session, current) is None


# ---------------- 3/4. Same-quarter Survey / ALT evidence, via analyze_period ----------------

def test_survey_evidence_is_scoped_to_the_kpi_quarters_own_date_range(db_session, dealership):
    import app.jalali as jalali_mod
    kpi = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
                     items={"repair_duration": {"score": 700.0}})
    date_from, date_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    inside = date_from + (date_to - date_from) // 2
    outside = date_from - dt.timedelta(days=30)

    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=inside, question_code="Q4", score=2.0)
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=outside, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["survey_complaint_count"] == 1  # only the in-range one counted


def test_contact_center_evidence_counted_separately_from_survey(db_session, dealership):
    import app.jalali as jalali_mod
    date_from, date_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    inside = dt.datetime.combine(date_from + (date_to - date_from) // 2, dt.time(10))
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 700.0}})
    _make_alt_dissatisfied(db_session, dealership, reason="تأخیر در تعمیر", imported_at=inside)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["contact_complaint_count"] == 1
    assert issue["survey_complaint_count"] == 0  # never blended into the same count


# ---------------- 5. Topic mapping ----------------

def test_topic_map_contains_exactly_the_nine_approved_mappings():
    expected = {
        "admission_process": ("Q3", "پذیرش"),
        "repair_duration": ("Q4", "تأخیر در تعمیر"),
        "parts_on_time_supply": ("Q8", "تأمین قطعه"),
        "service_quality": ("Q6", "کیفیت خدمات"),
        "cost_paid": ("Q10", "هزینه"),
        "dealership_followup": ("Q14", "پیگیری پس از ترخیص"),
        "facilities": ("Q11", "امکانات رفاهی"),
        "repair_explanation": ("Q12", "توضیحات ناکافی"),
        "dealership_behavior": ("Q13", "رفتار پرسنل"),
    }
    assert len(csa.TOPIC_MAP) == 9
    for key, (code, reason) in expected.items():
        assert csa.TOPIC_MAP[key] == {"question_code": code, "reason": reason}


def test_unmapped_categories_are_exactly_the_remaining_four():
    assert set(csa.UNMAPPED_CATEGORIES) == {"time_spent", "responsiveness", "cost_and_service_quality", "efficiency"}
    assert set(csa.UNMAPPED_CATEGORIES) | set(csa.TOPIC_MAP) == set(CATEGORY_KEYS)


# ---------------- 6. Missing data ----------------

def test_no_kpi_record_for_period_returns_explicit_not_available_state(db_session, dealership):
    _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    result = csa.analyze_period(db_session, 1403, 4, DEALERSHIP_CODE)
    assert result["has_kpi"] is False
    assert "یافت نشد" in result["message"]


def test_no_data_at_all_returns_explicit_state_not_a_crash(db_session):
    result = csa.analyze_period(db_session, 1403, 1, DEALERSHIP_CODE)
    assert result["has_kpi"] is False


def test_missing_kpi_category_value_is_never_converted_to_zero(db_session, dealership):
    kpi = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={})  # every category blank
    _make_survey_complaint(db_session, dealership, reason="پذیرش", survey_date=dt.date(2024, 10, 1), question_code="Q3", score=2.0)
    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    # If this survey date happens to fall inside/outside the quarter, either
    # way the KPI score itself must be None, never 0, in the comparison table.
    for row in result["category_comparison"].values():
        assert row["score"]["current"] is None or isinstance(row["score"]["current"], float)
    assert result["category_comparison"]["admission_process"]["score"]["current"] is None


def test_no_previous_quarter_gives_explicit_unavailable_history_message(db_session):
    _make_kpi(db_session, year=1403, quarter=1, quarter_label="سه ماهه اول")
    result = csa.analyze_period(db_session, 1403, 1, DEALERSHIP_CODE)
    assert result["header_comparison"]["available"] is False
    assert "داده کافی برای مقایسه تاریخی وجود ندارد" == result["header_comparison"]["message"]


# ---------------- 7. Historical comparison — raw values only ----------------

def test_header_comparison_shows_raw_previous_current_and_delta_never_a_percentage(db_session):
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم", overall_score=700.0, rank=400, sample_size=300)
    current = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", overall_score=748.0, rank=359, sample_size=396)
    previous = csa.get_previous_kpi_period(db_session, current)
    cmp = csa.header_history_comparison(current, previous)
    assert cmp["overall_score"] == {"previous": 700.0, "current": 748.0, "delta": 48.0}
    assert cmp["rank"] == {"previous": 400, "current": 359, "delta": -41}
    assert cmp["sample_size"] == {"previous": 300, "current": 396, "delta": 96}


def test_category_comparison_keeps_score_and_average_index_strictly_separate(db_session):
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم",
              items={"repair_duration": {"score": 660.0, "average_index": 650.0}})
    current = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
                         items={"repair_duration": {"score": 615.0, "average_index": 605.0}})
    previous = csa.get_previous_kpi_period(db_session, current)
    cmp = csa.category_history_comparison(current, previous)
    row = cmp["repair_duration"]
    assert row["score"] == {"previous": 660.0, "current": 615.0, "delta": -45.0}
    assert row["average_index"] == {"previous": 650.0, "current": 605.0, "delta": -45.0}
    assert row["score"] != row["average_index"]  # never merged into one metric


# ---------------- 8. Recurring issue detection ----------------

def test_recurrence_detected_when_same_reason_appears_in_a_prior_real_quarter(db_session, dealership):
    import app.jalali as jalali_mod
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم", items={"repair_duration": {"score": 650.0}})
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})

    prev_from, prev_to = jalali_mod.jalali_quarter_gregorian_range(1403, 2)
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=prev_from + (prev_to - prev_from) // 2, question_code="Q4", score=2.0)
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["recurs"] is True
    assert issue["is_new"] is False
    assert len(issue["recurrence_quarters"]) == 1


def test_issue_is_new_when_no_prior_quarter_shows_the_same_reason(db_session, dealership):
    import app.jalali as jalali_mod
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم")
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["is_new"] is True
    assert issue["recurrence_quarters"] == []


# ---------------- 9/10. Single-source vs multi-source ----------------

def test_single_source_issue_when_only_survey_signal_and_no_kpi_value(db_session, dealership):
    import app.jalali as jalali_mod
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={})  # repair_duration left blank
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["evidence_source_count"] == 1
    assert issue["multi_source"] is False
    assert issue["sources_present"] == {"kpi": False, "survey": True, "contact_center": False}


def test_multi_source_confirmed_requires_at_least_two_independent_sources(db_session, dealership):
    import app.jalali as jalali_mod
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=mid, question_code="Q4", score=2.0)
    _make_alt_dissatisfied(db_session, dealership, reason="تأخیر در تعمیر", imported_at=dt.datetime.combine(mid, dt.time(10)))

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["evidence_source_count"] == 3
    assert issue["multi_source"] is True


def test_kpi_value_alone_never_creates_an_issue_without_a_recorded_complaint(db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 200.0}})
    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    assert result["issues"] == []  # a KPI value alone, with no complaint anywhere, is never "an issue"


# ---------------- 11/12. Evidence/interpretation separation + hedged language ----------------

def test_suggestion_separates_evidence_root_cause_and_never_claims_proven_causation(db_session, dealership):
    import app.jalali as jalali_mod
    kpi = _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"cost_paid": {"score": 600.0}})
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_survey_complaint(db_session, dealership, reason="هزینه", survey_date=now_from + (now_to - now_from) // 2, question_code="Q10", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "هزینه")
    suggestion = csa.build_suggestion(issue, result["kpi"])

    assert suggestion["evidence"] != suggestion["root_cause"]
    assert "ممکن است" in suggestion["root_cause"]
    assert "به‌تنهایی علت قطعی را اثبات نمی‌کنند" in suggestion["root_cause"]
    for banned in ("علت قطعی است", "ثابت شده که", "قطعاً باعث"):
        assert banned not in suggestion["evidence"]
        assert banned not in suggestion["root_cause"]


# ---------------- 13. Suggestion generation shape/traceability ----------------

def test_suggestion_shape_matches_corrective_action_fields_and_is_traceable(db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"cost_paid": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="هزینه", survey_date=now_from + (now_to - now_from) // 2, question_code="Q10", score=3.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "هزینه")
    suggestion = csa.build_suggestion(issue, result["kpi"])

    for field in ("title", "problem", "evidence", "root_cause", "action", "owner", "deadline",
                  "related_question_code", "related_reason", "kpi_name", "baseline_value", "target_value"):
        assert field in suggestion
    assert suggestion["related_question_code"] == "Q10"
    assert suggestion["related_reason"] == "هزینه"
    assert suggestion["baseline_value"] == issue["survey_avg"]  # traceable to the real computed average
    assert str(issue["kpi_score"]) in suggestion["evidence"]  # the real raw KPI value appears verbatim


# ---------------- 14. Existing corrective-action detection ----------------

def test_existing_unresolved_action_is_detected_for_the_same_reason(db_session, dealership):
    import app.jalali as jalali_mod
    action = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o",
        kpi_name="k", related_reason="تأخیر در تعمیر", status="در حال اجرا",
    )
    db_session.add(action)
    db_session.commit()

    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["has_unresolved_action"] is True
    assert issue["existing_actions"][0].id == action.id


def test_resolved_action_is_not_counted_as_unresolved(db_session, dealership):
    import app.jalali as jalali_mod
    action = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o",
        kpi_name="k", related_reason="تأخیر در تعمیر", status="تکمیل شده",
    )
    db_session.add(action)
    db_session.commit()

    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert issue["has_unresolved_action"] is False
    assert len(issue["existing_actions"]) == 1  # still shown as history, just not "unresolved"


# ---------------- 15. Explainable prioritization ----------------

def test_issues_are_sorted_by_explainable_evidence_criteria_not_a_hidden_score(db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
              items={"repair_duration": {"score": 600.0}, "cost_paid": {"score": 600.0}})
    # "تأخیر در تعمیر": 3 sources (kpi+survey+alt). "هزینه": 1 source (survey only).
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=mid, question_code="Q4", score=2.0)
    _make_alt_dissatisfied(db_session, dealership, reason="تأخیر در تعمیر", imported_at=dt.datetime.combine(mid, dt.time(10)))
    _make_survey_complaint(db_session, dealership, reason="هزینه", survey_date=mid, question_code="Q10", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    assert [i["reason"] for i in result["issues"]] == ["تأخیر در تعمیر", "هزینه"]  # more evidence sources first
    assert result["issues"][0]["display_order"] == 1
    assert result["issues"][1]["display_order"] == 2
    assert result["issues"][0]["priority_reasons"]  # a plain-language reason list, not a number
    assert not any("score" in r.lower() and r.replace(" ", "").isdigit() for r in result["issues"][0]["priority_reasons"])


# ---------------- 16. RBAC ----------------

def test_unauthenticated_user_is_redirected_to_login(client):
    resp = client.get("/analysis", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_staff_can_view_the_analysis_page(client, staff_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "staff1", "staff123")
    resp = client.get("/analysis")
    assert resp.status_code == 200


def test_admin_can_view_the_analysis_page(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "admin", "admin123")
    resp = client.get("/analysis")
    assert resp.status_code == 200


def test_no_selection_defaults_to_the_latest_real_quarter(client, admin_user, db_session):
    """Portfolio-demo first-visit fix: with real KPI history on file and no
    explicit year/quarter in the querystring, the page must actually render
    the most recent real quarter's analysis - not just the bare "select a
    period" prompt - while still never fabricating a period that has no
    QuarterlyCompanyKPI record."""
    _make_kpi(db_session, year=1403, quarter=2, quarter_label="سه ماهه دوم", overall_score=700.0)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", overall_score=748.0)
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts literal Persian prompt text
    resp = client.get("/analysis")
    assert resp.status_code == 200
    assert "لطفاً سال و دوره را" not in resp.text  # no longer the bare prompt
    assert '<option value="1403" selected>' in resp.text
    assert '<option value="3" selected>' in resp.text  # the later of the two real quarters

    # Explicit manual selection of the OTHER real quarter must still work exactly as before.
    resp2 = client.get("/analysis", params={"year": 1403, "quarter": 2})
    assert resp2.status_code == 200
    assert '<option value="2" selected>' in resp2.text


def test_staff_does_not_see_the_convert_to_action_button(client, staff_user, db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)
    login(client, "staff1", "staff123")
    resp = client.get("/analysis", params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200
    # The page script always references the ".use-suggestion" CSS selector;
    # only an actually-rendered button carries this exact class attribute.
    assert 'btn-sm use-suggestion" data-suggestion=' not in resp.text


def test_admin_sees_the_convert_to_action_button(client, admin_user, db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)
    login(client, "admin", "admin123")
    resp = client.get("/analysis", params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200
    assert 'btn-sm use-suggestion" data-suggestion=' in resp.text


# ---------------- 17. Read-only behavior ----------------

def test_analyze_period_never_writes_to_the_database(client, admin_user, db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    counts_before = {
        "kpi": len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()),
        "survey": len(db_session.execute(select(models.Survey)).scalars().all()),
        "followup": len(db_session.execute(select(models.InternalFollowUp)).scalars().all()),
        "action": len(db_session.execute(select(models.CorrectiveAction)).scalars().all()),
        "alt": len(db_session.execute(select(models.AltAdmission)).scalars().all()),
    }

    csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    login(client, "admin", "admin123")
    client.get("/analysis", params={"year": 1403, "quarter": 3})

    counts_after = {
        "kpi": len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all()),
        "survey": len(db_session.execute(select(models.Survey)).scalars().all()),
        "followup": len(db_session.execute(select(models.InternalFollowUp)).scalars().all()),
        "action": len(db_session.execute(select(models.CorrectiveAction)).scalars().all()),
        "alt": len(db_session.execute(select(models.AltAdmission)).scalars().all()),
    }
    assert counts_before == counts_after


# ---------------- 18. Demo-data isolation (seed.py extension) ----------------

def test_demo_seed_is_synthetic_and_idempotent(db_session):
    # db_session (tests/conftest.py) already seeds OfficialQuestion rows for
    # every test, matching what run_seed() itself would otherwise do first.
    from app import seed

    seed.run_seed(db_session)
    kpi_count_first = len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all())
    assert kpi_count_first >= 3  # the multi-quarter demo dataset

    for kpi in db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all():
        assert "DEMO" in (kpi.warranty_code or "") or "نمونه" in (kpi.production_site or "")

    # Every customer this seed creates is clearly synthetic (demo names), never real PII.
    demo_customers = db_session.execute(select(models.Customer)).scalars().all()
    assert demo_customers  # something was seeded
    for c in demo_customers:
        assert c.national_code is None or not c.national_code.isdigit() or c.national_code.startswith(("00", "99", "TESTNC"))

    seed.run_seed(db_session)  # calling again must not duplicate anything
    kpi_count_second = len(db_session.execute(select(models.QuarterlyCompanyKPI)).scalars().all())
    assert kpi_count_second == kpi_count_first


# ---------------- 19. No duplicate CorrectiveAction records from this module ----------------

def test_cross_source_module_never_creates_a_corrective_action(db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    before = len(db_session.execute(select(models.CorrectiveAction)).scalars().all())
    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    for issue in result["issues"]:
        csa.build_suggestion(issue, result["kpi"])  # building a suggestion dict must never persist anything
    after = len(db_session.execute(select(models.CorrectiveAction)).scalars().all())
    assert before == after == 0


# ---------------- 20. Regression protection for the existing engine ----------------

def test_existing_generate_suggestions_is_unaffected_by_phase_4(db_session, dealership):
    c1 = make_customer(db_session, phone="09188880001")
    make_survey(db_session, c1, dealership, answers={"Q4": 2, "Q1": 5})
    suggestions = generate_suggestions(db_session, top_n=3)
    assert suggestions  # still generates from the existing, untouched logic
    assert "related_question_code" in suggestions[0]


# ---------------- 21. Issue-trigger semantics: documented, not silent ----------------

def test_kpi_trigger_limitation_note_is_the_exact_required_sentence():
    assert csa.KPI_TRIGGER_LIMITATION_NOTE == (
        "در نسخه فعلی، شاخص KPI به دلیل نبود آستانه و جهت‌گیری مستند، به‌تنهایی "
        "باعث شناسایی مسئله نمی‌شود و به‌عنوان شاهد در کنار سایر منابع نمایش داده می‌شود."
    )


def test_limitation_note_is_rendered_on_the_analysis_page(client, admin_user, db_session):
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    login(client, "admin", "admin123")
    set_lang(client, "fa")  # this test asserts the literal Persian limitation note
    resp = client.get("/analysis", params={"year": 1403, "quarter": 3})
    assert csa.KPI_TRIGGER_LIMITATION_NOTE in resp.text


def test_kpi_value_is_labeled_supporting_evidence_never_direct_evidence(db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    kpi_mentioned_in_direct = any("KPI" in line for line in issue["direct_evidence"])
    kpi_mentioned_in_supporting = any("KPI" in line for line in issue["supporting_evidence"])
    assert kpi_mentioned_in_direct is False
    assert kpi_mentioned_in_supporting is True


# ---------------- 22. Source independence: ALT + ContactRecord are ONE source, never two ----------------

def test_alt_and_contact_record_are_counted_as_a_single_source(db_session, dealership):
    """An AltAdmission and its ContactRecord are a 1:1 pair in this schema
    (see models.AltAdmission.contact_record). Even though creating one
    dissatisfied contact-center complaint touches both tables, it must
    contribute exactly one entry ('contact_center') to sources_present —
    never two."""
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=mid, question_code="Q4", score=2.0)
    _make_alt_dissatisfied(db_session, dealership, reason="تأخیر در تعمیر", imported_at=dt.datetime.combine(mid, dt.time(10)))

    # Confirm the test fixture really did create both an AltAdmission row
    # and a ContactRecord row (i.e. this is a genuine two-table write, not
    # a no-op), so the assertion below is meaningful.
    assert len(db_session.execute(select(models.AltAdmission)).scalars().all()) == 1
    assert len(db_session.execute(select(models.ContactRecord)).scalars().all()) == 1

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    assert set(issue["sources_present"].keys()) == {"kpi", "survey", "contact_center"}  # exactly 3 possible keys, never "alt" separately
    assert issue["evidence_source_count"] == 3  # kpi + survey + contact_center — never 4
    assert issue["evidence_source_count"] <= 3  # structurally impossible to exceed 3 regardless of data


def test_multi_source_survey_and_contact_center_are_genuinely_different_underlying_tables(db_session, dealership):
    """Survey(source=direct_call) and Survey(source=daily_contact) are
    different rows created by different operational processes (the
    official outbound wizard vs. the ALT-triggered proactive queue) — not
    the same customer visit's record read twice."""
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم")
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=mid, question_code="Q4", score=2.0)
    _make_alt_dissatisfied(db_session, dealership, reason="تأخیر در تعمیر", imported_at=dt.datetime.combine(mid, dt.time(10)))

    surveys = db_session.execute(select(models.Survey)).scalars().all()
    sources = {s.source for s in surveys}
    assert sources == {"direct_call", "daily_contact"}  # two genuinely distinct rows/processes
    assert len(surveys) == 2  # not the same row counted twice


# ---------------- 23. Evidence hierarchy ----------------

def test_issue_exposes_the_full_evidence_hierarchy_as_separate_fields(db_session, dealership):
    import app.jalali as jalali_mod
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=mid, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")

    for field in ("direct_evidence", "supporting_evidence", "historical_evidence", "hypothesis", "limitation", "existing_action_note"):
        assert field in issue
    assert isinstance(issue["direct_evidence"], list) and issue["direct_evidence"]
    assert isinstance(issue["supporting_evidence"], list) and issue["supporting_evidence"]
    assert isinstance(issue["historical_evidence"], list) and issue["historical_evidence"]
    assert isinstance(issue["hypothesis"], str) and "ممکن است" in issue["hypothesis"]
    # Fact and interpretation must never be the same string.
    assert issue["hypothesis"] not in issue["direct_evidence"]
    assert issue["hypothesis"] not in issue["supporting_evidence"]


# ---------------- 24. Existing corrective-action matching never suppresses a new suggestion ----------------

def test_existing_unresolved_action_does_not_suppress_the_new_suggestion(db_session, dealership):
    import app.jalali as jalali_mod
    action = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o",
        kpi_name="k", related_reason="تأخیر در تعمیر", status="در حال اجرا",
    )
    db_session.add(action)
    db_session.commit()

    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    # The issue is still surfaced, and a suggestion can still be built —
    # an existing (even unresolved) action never suppresses either.
    suggestion = csa.build_suggestion(issue, result["kpi"])
    assert suggestion["related_reason"] == "تأخیر در تعمیر"
    # The note must never claim the issue is resolved.
    assert "برطرف شده است" not in issue["existing_action_note"] or "نیست" in issue["existing_action_note"]
    assert "حل شد" not in issue["existing_action_note"]


def test_existing_action_note_wording_does_not_claim_resolution(db_session, dealership):
    import app.jalali as jalali_mod
    action = models.CorrectiveAction(
        title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o",
        kpi_name="k", related_reason="تأخیر در تعمیر", status="در حال اجرا",
    )
    db_session.add(action)
    db_session.commit()
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    _make_kpi(db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم", items={"repair_duration": {"score": 600.0}})
    _make_survey_complaint(db_session, dealership, reason="تأخیر در تعمیر", survey_date=now_from + (now_to - now_from) // 2, question_code="Q4", score=2.0)

    result = csa.analyze_period(db_session, 1403, 3, DEALERSHIP_CODE)
    issue = next(i for i in result["issues"] if i["reason"] == "تأخیر در تعمیر")
    note = issue["existing_action_note"]
    assert "اقدام اصلاحی مرتبط موجود است" in note
    # "برطرف شده" only appears here inside an explicit negation ("این بدان
    # معنا نیست که ... برطرف شده است") — never as a bare, unqualified claim
    # that the issue has been resolved.
    if "برطرف شده" in note:
        assert "معنا نیست" in note


# ---------------- Cross-page consistency (Dashboard vs. Analysis) ----------------

def test_dashboard_and_cross_source_analysis_report_the_same_raw_kpi_score(
    client, admin_user, db_session, dealership, monkeypatch,
):
    """For the same year/quarter/category, /quarterly-kpi/dashboard and
    /analysis both ultimately read the same QuarterlyCompanyKPIItem.score —
    the Dashboard displays it directly, the Analysis page attaches it as
    supporting evidence on an issue (see _build_issues' `kpi_score` field).
    This asserts they actually agree, by reading each page's own computed
    Python value rather than searching the rendered HTML for a substring.

    For the Dashboard side, `quarterly_kpi_dashboard()` builds kpi_rows and
    hands them to Jinja2Templates.TemplateResponse(name, context) inline
    (see app/routers/quarterly_kpi_dashboard_router.py) — that construction
    immediately renders the full page (base.html included), which needs a
    real ASGI request/session, so the route is exercised the normal way via
    `client`. `context` itself is captured via a monkeypatched wrapper around
    the shared `templates.TemplateResponse`, giving direct access to the
    real `kpi_rows` list the route computed, with no HTML parsing involved.

    For the Analysis side, `cross_source_analysis.analyze_period()` is a
    pure function with no template/HTTP involvement at all, so it is called
    directly, exactly like every other test in this file.
    """
    import app.jalali as jalali_mod
    import app.templates_env as templates_env_module

    base_score = 7.07
    _make_kpi(
        db_session, year=1403, quarter=3, quarter_label="سه ماهه سوم",
        dealership_code=dealership.code,
        items={"repair_duration": {"score": base_score}},
    )

    # A real recorded complaint for the same topic/period is required for
    # the Analysis page to surface this category as an issue at all — a KPI
    # value alone never does (see TOPIC_MAP / _build_issues elsewhere in
    # this file and in app/cross_source_analysis.py).
    now_from, now_to = jalali_mod.jalali_quarter_gregorian_range(1403, 3)
    mid = now_from + (now_to - now_from) // 2
    _make_survey_complaint(
        db_session, dealership, reason="تأخیر در تعمیر",
        survey_date=mid, question_code="Q4", score=6.0,
    )

    # --- Dashboard side: capture the real context dict handed to the
    # template, instead of parsing HTML.
    captured_contexts = []
    original_template_response = templates_env_module.templates.TemplateResponse

    def _capturing_template_response(name, context, *args, **kwargs):
        captured_contexts.append(context)
        return original_template_response(name, context, *args, **kwargs)

    monkeypatch.setattr(templates_env_module.templates, "TemplateResponse", _capturing_template_response)

    login(client, "admin", "admin123")
    resp = client.get("/quarterly-kpi/dashboard", params={"year": 1403, "quarter": 3})
    assert resp.status_code == 200
    assert len(captured_contexts) == 1
    dashboard_kpi_rows = captured_contexts[0]["kpi_rows"]
    dashboard_score = next(row["score"] for row in dashboard_kpi_rows if row["key"] == "repair_duration")

    # --- Analysis side: a pure function, no HTTP/HTML at all.
    result = csa.analyze_period(db_session, 1403, 3, dealership.code)
    issue = next(i for i in result["issues"] if i["category_key"] == "repair_duration")
    analysis_kpi_score = issue["kpi_score"]

    assert dashboard_score == base_score
    assert analysis_kpi_score == base_score
    assert dashboard_score == analysis_kpi_score
