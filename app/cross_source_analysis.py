"""Cross-source customer-satisfaction / KPI analysis (Phase 4).

Deterministic, read-only, evidence-grounded — no LLM step, exactly like
app/analytics.py and app/corrective_actions.py. This module never writes to
the database and never creates a CorrectiveAction; it only reads existing
data (QuarterlyCompanyKPI/Item, Survey/SurveyAnswer, InternalFollowUp,
AltAdmission/ContactRecord, CorrectiveAction) and produces:

  1. Descriptive quarter-over-quarter KPI comparisons (raw values only —
     see header_history_comparison / category_history_comparison).
  2. Evidence-grounded "issues": a topic is only ever reported as an issue
     when a REAL recorded customer complaint exists for it this period, in
     either the official survey's internal-follow-up trail
     (source="direct_call") or the Contact Center's
     (source="daily_contact") — never from a KPI value alone, since this
     project has no documented scale/threshold for KPI scores (see the
     Phase 3 Data Semantics Audit). The Quarterly KPI value is always
     attached as additional, clearly-labeled evidence once an issue is
     already identified this way — it is evidence, never the trigger.
  3. A transparent, explainable sort order (never a single opaque "AI
     score") based only on: number of independently confirming sources,
     recurrence across other real quarters, total affected-record count,
     and whether an existing CorrectiveAction for the same topic is still
     open.
  4. Suggestion dicts in the exact shape app.corrective_actions.
     generate_suggestions() already produces, so they flow through the
     existing, unmodified /actions/new review-and-confirm workflow — this
     module never creates a CorrectiveAction itself.

TOPIC_MAP links a Quarterly KPI category to an official survey question and
a DISSATISFACTION_REASONS category *by shared real-world topic only* (e.g.
"admission_process" / Q3 / "پذیرش" are all, in plain language, about the
vehicle admission process). This is evidence association, not a numeric
equivalence: KPI score, survey score (0-10), and complaint counts are never
averaged, normalized onto a shared scale, or converted to percentages
anywhere in this module. Four KPI categories (time_spent, responsiveness,
cost_and_service_quality, efficiency) have no confidently identifiable
single-topic survey/reason counterpart and are deliberately left unmapped
rather than guessed — see UNMAPPED_CATEGORIES.

CURRENT DESIGN LIMITATION — issue-trigger semantics (documented, not just
implemented): because this project has no documented scale, ceiling, or
direction for `score`/`average_index` on any Quarterly KPI category (see
the Phase 3 Data Semantics Audit), a KPI value can never by itself
establish that something is wrong. In the current implementation, an issue
is therefore only ever raised when Survey OR Contact-Center shows a real
recorded complaint (an InternalFollowUp row) for the topic in the period.
The Quarterly KPI value is always attached afterwards as SUPPORTING
evidence, never as the trigger. See KPI_TRIGGER_LIMITATION_NOTE below —
this exact sentence is also shown in the UI wherever issues are listed, so
this is a stated, visible limitation of the current version, not a silent
business rule. If a documented KPI threshold/direction is ever supplied,
this rule should be revisited rather than assumed.

SOURCE INDEPENDENCE (deliberately verified, not assumed): each issue counts
at most three evidence sources, tracked separately and never blended:
  - "kpi"            -> QuarterlyCompanyKPI/Item: the company's own
                         imported quarterly aggregate (app.
                         quarterly_kpi_importer / Phase 1-2).
  - "survey"          -> Survey/SurveyAnswer/InternalFollowUp rows tagged
                         source="direct_call": the dealership's official
                         outbound Q1-Q18 survey process.
  - "contact_center"  -> Survey/SurveyAnswer/InternalFollowUp rows tagged
                         source="daily_contact", together with the
                         AltAdmission/ContactRecord pair that spawned them.
IMPORTANT: an AltAdmission and its ContactRecord are a single underlying
record in this schema (models.AltAdmission.contact_record is a 1:1
relationship — one ALT import row always creates exactly one ContactRecord,
see app/routers/contact_center_router.py). "ALT" and "Contact Center" are
therefore never counted as two separate sources here — there is exactly
one "contact_center" key in `sources_present`, not two. The three sources
above are genuinely independent data-collection mechanisms (three separate
real-world processes: the company's own quarterly report, the dealership's
outbound survey calls, and the dealership's proactive post-service contact
calls) — never the same underlying database row counted twice.
"""

KPI_TRIGGER_LIMITATION_NOTE_FA = (
    "در نسخه فعلی، شاخص KPI به دلیل نبود آستانه و جهت‌گیری مستند، به‌تنهایی "
    "باعث شناسایی مسئله نمی‌شود و به‌عنوان شاهد در کنار سایر منابع نمایش داده می‌شود."
)
KPI_TRIGGER_LIMITATION_NOTE_EN = (
    "In the current version, a KPI indicator alone never establishes an issue, "
    "due to the lack of a documented threshold and direction — it is shown as "
    "evidence alongside the other sources."
)
KPI_TRIGGER_LIMITATION_NOTE = KPI_TRIGGER_LIMITATION_NOTE_FA  # backward-compatible default (Persian, unchanged)

import datetime as dt

from sqlalchemy import select, or_, and_
from sqlalchemy.orm import Session, selectinload

from . import models, jalali, analytics, i18n
from .quarterly_kpi_importer import CATEGORY_KEYS, CATEGORY_KEY_LABELS
from .question_bank import QUESTION_BY_CODE
from .corrective_actions import action_template_for
from .question_bank import REASON_OWNER_MAP


_pick = i18n.pick


def kpi_trigger_limitation_note(lang: str = "fa") -> str:
    return _pick(lang, KPI_TRIGGER_LIMITATION_NOTE_FA, KPI_TRIGGER_LIMITATION_NOTE_EN)

RESOLVED_STATUSES = ("تکمیل شده", "لغو شده")

# ---------------------------------------------------------------------------
# Topic mapping — evidence association only, never a numeric equivalence.
# ---------------------------------------------------------------------------
TOPIC_MAP: dict[str, dict[str, str]] = {
    "admission_process": {"question_code": "Q3", "reason": "پذیرش"},
    "repair_duration": {"question_code": "Q4", "reason": "تأخیر در تعمیر"},
    "parts_on_time_supply": {"question_code": "Q8", "reason": "تأمین قطعه"},
    "service_quality": {"question_code": "Q6", "reason": "کیفیت خدمات"},
    "cost_paid": {"question_code": "Q10", "reason": "هزینه"},
    "dealership_followup": {"question_code": "Q14", "reason": "پیگیری پس از ترخیص"},
    "facilities": {"question_code": "Q11", "reason": "امکانات رفاهی"},
    "repair_explanation": {"question_code": "Q12", "reason": "توضیحات ناکافی"},
    "dealership_behavior": {"question_code": "Q13", "reason": "رفتار پرسنل"},
}

# The remaining 4 of the 13 KPI categories: no confidently identifiable
# single-topic survey/reason counterpart. Never force-mapped.
UNMAPPED_CATEGORIES: tuple[str, ...] = tuple(k for k in CATEGORY_KEYS if k not in TOPIC_MAP)


# ---------------------------------------------------------------------------
# Raw retrieval — read-only
# ---------------------------------------------------------------------------

def get_default_dealership_code(db: Session) -> str | None:
    """This app represents a single dealership (see Phase 3's own
    documented choice not to add a cross-dealership selector). Anchors on
    the existing Dealership singleton's code; falls back to whatever
    dealership_code already appears in QuarterlyCompanyKPI if no
    Dealership row exists yet (defensive only — seed.py always creates
    one in real use)."""
    dealership = db.execute(select(models.Dealership)).scalars().first()
    if dealership is not None:
        return dealership.code
    row = db.execute(select(models.QuarterlyCompanyKPI.dealership_code).limit(1)).scalar()
    return row


def get_kpi_history(db: Session, dealership_code: str) -> list[models.QuarterlyCompanyKPI]:
    """Every real QuarterlyCompanyKPI record for this dealership, chronological. Never fabricates a missing quarter."""
    return db.execute(
        select(models.QuarterlyCompanyKPI)
        .options(selectinload(models.QuarterlyCompanyKPI.items))
        .where(models.QuarterlyCompanyKPI.dealership_code == dealership_code)
        .order_by(models.QuarterlyCompanyKPI.year, models.QuarterlyCompanyKPI.quarter)
    ).scalars().all()


def get_kpi_period(db: Session, dealership_code: str, year: int, quarter: int) -> models.QuarterlyCompanyKPI | None:
    return db.execute(
        select(models.QuarterlyCompanyKPI)
        .options(selectinload(models.QuarterlyCompanyKPI.items))
        .where(
            models.QuarterlyCompanyKPI.dealership_code == dealership_code,
            models.QuarterlyCompanyKPI.year == year,
            models.QuarterlyCompanyKPI.quarter == quarter,
        )
    ).scalars().first()


def get_previous_kpi_period(db: Session, kpi: models.QuarterlyCompanyKPI) -> models.QuarterlyCompanyKPI | None:
    """The most recent REAL QuarterlyCompanyKPI record strictly before this
    one for the same dealership — never a fabricated/assumed prior quarter
    (a gap in real imports is simply skipped, not interpolated)."""
    return db.execute(
        select(models.QuarterlyCompanyKPI)
        .options(selectinload(models.QuarterlyCompanyKPI.items))
        .where(models.QuarterlyCompanyKPI.dealership_code == kpi.dealership_code)
        .where(
            or_(
                models.QuarterlyCompanyKPI.year < kpi.year,
                and_(models.QuarterlyCompanyKPI.year == kpi.year, models.QuarterlyCompanyKPI.quarter < kpi.quarter),
            )
        )
        .order_by(models.QuarterlyCompanyKPI.year.desc(), models.QuarterlyCompanyKPI.quarter.desc())
    ).scalars().first()


def find_existing_actions(db: Session, reason: str) -> list[models.CorrectiveAction]:
    """Every existing CorrectiveAction already tagged with this dissatisfaction
    reason (via the existing related_reason field) — read-only, reuses the
    existing model/field, never a second corrective-action mechanism."""
    return db.execute(
        select(models.CorrectiveAction)
        .where(models.CorrectiveAction.related_reason == reason)
        .order_by(models.CorrectiveAction.created_at.desc())
    ).scalars().all()


# ---------------------------------------------------------------------------
# Descriptive KPI history comparison — raw values only, never a percentage.
# ---------------------------------------------------------------------------

def _raw_delta(previous, current):
    if previous is None or current is None:
        return None
    return round(current - previous, 2)


def header_history_comparison(
    kpi: models.QuarterlyCompanyKPI, previous: models.QuarterlyCompanyKPI | None, lang: str = "fa",
) -> dict:
    if previous is None:
        return {"available": False, "message": _pick(
            lang, "داده کافی برای مقایسه تاریخی وجود ندارد", "Not enough data for a historical comparison",
        )}
    return {
        "available": True,
        "previous_year": previous.year, "previous_quarter_label": previous.quarter_label,
        "overall_score": {
            "previous": previous.overall_score, "current": kpi.overall_score,
            "delta": _raw_delta(previous.overall_score, kpi.overall_score),
        },
        "rank": {
            "previous": previous.rank, "current": kpi.rank,
            "delta": _raw_delta(previous.rank, kpi.rank),
        },
        "sample_size": {
            "previous": previous.sample_size, "current": kpi.sample_size,
            "delta": _raw_delta(previous.sample_size, kpi.sample_size),
        },
    }


def category_history_comparison(kpi: models.QuarterlyCompanyKPI, previous: models.QuarterlyCompanyKPI | None) -> dict:
    """Per-category raw comparison, kept strictly separate per concept
    (score / average_index / corrective_action_priority) — never mixed into
    one metric, per the Phase 3 audit's explicit constraint."""
    current_by_key = {i.category_key: i for i in kpi.items}
    previous_by_key = {i.category_key: i for i in previous.items} if previous is not None else {}
    out = {}
    for key in CATEGORY_KEYS:
        c = current_by_key.get(key)
        p = previous_by_key.get(key)
        c_score, p_score = (c.score if c else None), (p.score if p else None)
        c_avg, p_avg = (c.average_index if c else None), (p.average_index if p else None)
        c_prio, p_prio = (c.corrective_action_priority if c else None), (p.corrective_action_priority if p else None)
        out[key] = {
            "label": CATEGORY_KEY_LABELS[key],
            "score": {"previous": p_score, "current": c_score, "delta": _raw_delta(p_score, c_score)},
            "average_index": {"previous": p_avg, "current": c_avg, "delta": _raw_delta(p_avg, c_avg)},
            "corrective_action_priority": {"previous": p_prio, "current": c_prio, "delta": _raw_delta(p_prio, c_prio)},
        }
    return out


# ---------------------------------------------------------------------------
# Per-topic, per-period evidence (Survey + Contact Center) — read-only.
# ---------------------------------------------------------------------------

def _topic_period_evidence(db: Session, question_code: str, reason: str, date_from: dt.date, date_to: dt.date) -> dict:
    survey_avgs = analytics.question_averages(db, source="direct_call", date_from=date_from, date_to=date_to)
    survey_q = survey_avgs.get(question_code, {"avg": None, "n": 0})

    survey_reasons = analytics.dissatisfaction_reasons(db, date_from=date_from, date_to=date_to, source="direct_call")
    survey_reason = next((r for r in survey_reasons if r["reason"] == reason), None)

    contact_reasons = analytics.dissatisfaction_reasons(db, date_from=date_from, date_to=date_to, source="daily_contact")
    contact_reason = next((r for r in contact_reasons if r["reason"] == reason), None)

    return {
        "survey_avg": survey_q["avg"], "survey_n": survey_q["n"],
        "survey_complaint_count": survey_reason["count"] if survey_reason else 0,
        "contact_complaint_count": contact_reason["count"] if contact_reason else 0,
    }


# ---------------------------------------------------------------------------
# Issue detection + explainable prioritization
# ---------------------------------------------------------------------------

def _finalize_priority(issues: list[dict], lang: str = "fa") -> None:
    """Sorts in place by an explicit, fully explainable tuple of observable
    evidence criteria — never a single blended/opaque score. Attaches a
    plain-language 'why this was surfaced' list to each issue. The sort key
    (and therefore the resulting order) never depends on `lang` — only the
    explanatory sentences attached afterward do."""
    issues.sort(key=lambda i: (-i["evidence_source_count"], -len(i["recurrence_quarters"]), -i["total_affected_records"]))
    for idx, issue in enumerate(issues, start=1):
        reasons_shown = []
        if issue["multi_source"]:
            reasons_shown.append(_pick(
                lang,
                f"شواهد از {issue['evidence_source_count']} منبع مستقل موجود است",
                f"Evidence is available from {issue['evidence_source_count']} independent sources",
            ))
        else:
            reasons_shown.append(_pick(lang, "شواهد فقط از یک منبع موجود است", "Evidence is available from only one source"))
        if issue["recurrence_quarters"]:
            n = len(issue["recurrence_quarters"])
            reasons_shown.append(_pick(
                lang,
                f"این موضوع در {n} فصل واردشده گذشته نیز ثبت شده است (تکرارشونده)",
                f"This topic was also recorded in {n} other previously imported quarter(s) (recurring)",
            ))
        if issue["total_affected_records"]:
            n = issue["total_affected_records"]
            reasons_shown.append(_pick(
                lang,
                f"مجموعاً {n} مورد ثبت‌شده مرتبط با این موضوع در این بازه وجود دارد",
                f"A total of {n} recorded case(s) related to this topic exist in this period",
            ))
        if issue["has_unresolved_action"]:
            reasons_shown.append(_pick(
                lang,
                "یک اقدام اصلاحی مرتبط با این موضوع پیش‌تر ثبت شده و هنوز باز است",
                "A related corrective action was previously recorded for this topic and is still open",
            ))
        issue["display_order"] = idx
        issue["priority_reasons"] = reasons_shown


def _build_issues(db: Session, kpi: models.QuarterlyCompanyKPI, history: list[models.QuarterlyCompanyKPI],
                   date_from: dt.date, date_to: dt.date, lang: str = "fa") -> list[dict]:
    current_items = {i.category_key: i for i in kpi.items}
    issues = []

    for key, topic in TOPIC_MAP.items():
        item = current_items.get(key)
        ev = _topic_period_evidence(db, topic["question_code"], topic["reason"], date_from, date_to)
        reason_disp = i18n.reason_label(topic["reason"], lang)
        category_disp = i18n.kpi_category_label(key, lang)
        question_disp = i18n.question_short_label(topic["question_code"], lang)

        # An issue is only ever raised on a REAL recorded complaint from a
        # customer-facing channel (survey or contact-center follow-up) —
        # never from a KPI value alone (no documented threshold exists for
        # it). The KPI value is still attached below as evidence once the
        # issue already qualifies this way.
        if ev["survey_complaint_count"] == 0 and ev["contact_complaint_count"] == 0:
            continue

        kpi_score = item.score if item else None
        sources_present = {
            "kpi": kpi_score is not None,
            "survey": ev["survey_complaint_count"] > 0,
            "contact_center": ev["contact_complaint_count"] > 0,
        }
        evidence_source_count = sum(sources_present.values())

        existing_actions = find_existing_actions(db, topic["reason"])
        unresolved_actions = [a for a in existing_actions if a.status not in RESOLVED_STATUSES]

        recurrence_quarters = []
        for h in history:
            if h.id == kpi.id:
                continue
            h_from, h_to = jalali.jalali_quarter_gregorian_range(h.year, h.quarter)
            h_ev = _topic_period_evidence(db, topic["question_code"], topic["reason"], h_from, h_to)
            if h_ev["survey_complaint_count"] > 0 or h_ev["contact_complaint_count"] > 0:
                recurrence_quarters.append({"year": h.year, "quarter": h.quarter, "quarter_label": h.quarter_label})

        # --- Evidence hierarchy: fact (direct/supporting/historical) is kept
        # strictly separate from interpretation (hypothesis/limitation) and
        # from the recommended action, so nothing here silently turns an
        # interpretation into a stated fact.

        direct_evidence = []
        if ev["survey_complaint_count"] > 0:
            direct_evidence.append(_pick(
                lang,
                f"شاهد نظرسنجی مستقیم (Survey، source=direct_call): {ev['survey_complaint_count']} مورد نارضایتی "
                f"با علت «{topic['reason']}» در این بازه ثبت شده است.",
                f"Direct survey evidence (Survey, source=direct_call): {ev['survey_complaint_count']} dissatisfaction "
                f"case(s) with reason \"{reason_disp}\" were recorded in this period.",
            ))
        if ev["contact_complaint_count"] > 0:
            direct_evidence.append(_pick(
                lang,
                f"شاهد مرکز تماس رضایت‌سنجی (ALT/ContactRecord — یک منبع واحد، نه دو منبع جدا): "
                f"{ev['contact_complaint_count']} مورد نارضایتی با علت «{topic['reason']}» در این بازه ثبت شده است.",
                f"Contact Center evidence (ALT/ContactRecord — a single source, not two separate ones): "
                f"{ev['contact_complaint_count']} dissatisfaction case(s) with reason \"{reason_disp}\" were recorded in this period.",
            ))

        supporting_evidence = []
        if kpi_score is not None:
            supporting_evidence.append(_pick(
                lang,
                f"شاخص KPI فصلی «{CATEGORY_KEY_LABELS[key]}»: مقدار خام {kpi_score} (بدون تبدیل مقیاس؛ صرفاً شاهد "
                "همراه، نه معیار شناسایی مسئله — " + KPI_TRIGGER_LIMITATION_NOTE_FA + ").",
                f"Quarterly KPI indicator \"{category_disp}\": raw value {kpi_score} (no scale conversion; "
                "supporting evidence only, never the basis for identifying the issue — "
                + KPI_TRIGGER_LIMITATION_NOTE_EN + ").",
            ))
        else:
            supporting_evidence.append(_pick(
                lang,
                f"شاخص KPI فصلی «{CATEGORY_KEY_LABELS[key]}» برای این دوره ثبت نشده است.",
                f"The Quarterly KPI indicator \"{category_disp}\" was not recorded for this period.",
            ))
        if ev["survey_avg"] is not None:
            supporting_evidence.append(_pick(
                lang,
                f"میانگین پاسخ نظرسنجی به سؤال «{QUESTION_BY_CODE[topic['question_code']].short_label}» "
                f"({topic['question_code']}) در این بازه: {ev['survey_avg']} از ۱۰ ({ev['survey_n']} پاسخ).",
                f"Average survey response to question \"{question_disp}\" "
                f"({topic['question_code']}) in this period: {ev['survey_avg']} out of 10 ({ev['survey_n']} responses).",
            ))

        historical_evidence = []
        if recurrence_quarters:
            historical_evidence.append(_pick(
                lang,
                f"این موضوع پیش‌تر در {len(recurrence_quarters)} فصل واردشده دیگر نیز با شکایت ثبت‌شده مشاهده شده است: "
                + "، ".join(q["quarter_label"] for q in recurrence_quarters) + ".",
                f"This topic was also previously observed with a recorded complaint in {len(recurrence_quarters)} other imported quarter(s): "
                + ", ".join(i18n.quarter_label(q["quarter_label"], lang) for q in recurrence_quarters) + ".",
            ))
        else:
            historical_evidence.append(_pick(
                lang,
                "این موضوع در فصل‌های واردشده پیشین (در صورت وجود) برای همین علت ثبت نشده بود.",
                "This topic was not recorded for this same reason in previously imported quarters (if any exist).",
            ))
        if existing_actions and not unresolved_actions:
            historical_evidence.append(_pick(
                lang,
                "این موضوع علی‌رغم وجود اقدام اصلاحی قبلی با وضعیت «تکمیل‌شده/لغو‌شده»، "
                "مجدداً در این دوره در شواهد ثبت‌شده مشاهده شده است.",
                "Despite a previous corrective action with status \"Completed/Cancelled\", "
                "this topic appears again in this period's recorded evidence.",
            ))

        hypothesis = _pick(
            lang,
            f"ممکن است موضوع «{topic['reason']}» یک مسئله عملیاتی واقعی و در حال تکرار در فرآیندهای نمایندگی باشد که نیازمند بررسی است.",
            f"The topic \"{reason_disp}\" may be a real, recurring operational issue in the dealership's processes that warrants investigation.",
        )
        limitation = _pick(
            lang,
            "این داده‌ها به‌تنهایی علت قطعی را اثبات نمی‌کنند؛ صرفاً هم‌زمانی/تکرار شواهد را از منابع مستقل نشان می‌دهند.",
            "This data alone does not prove a definitive cause; it only shows the co-occurrence/recurrence of evidence from independent sources.",
        )

        if unresolved_actions:
            existing_action_note = _pick(
                lang,
                "اقدام اصلاحی مرتبط موجود است (باز) — این بدان معنا نیست که مسئله برطرف شده است؛ وضعیت اجرا را در بخش پیگیری بررسی کنید.",
                "A related corrective action exists (open) — this does not mean the issue has been resolved; check its progress in the tracking section.",
            )
        elif existing_actions:
            existing_action_note = _pick(
                lang,
                "اقدام اصلاحی مرتبط قبلی موجود است (تکمیل‌شده/لغو‌شده) — موضوع با این حال مجدداً در این دوره ثبت شده است.",
                "A previous related corrective action exists (Completed/Cancelled) — the topic has nevertheless been recorded again in this period.",
            )
        else:
            existing_action_note = _pick(
                lang,
                "تاکنون اقدام اصلاحی مرتبطی برای این موضوع ثبت نشده است.",
                "No related corrective action has been recorded for this topic yet.",
            )

        issues.append({
            "category_key": key, "label": CATEGORY_KEY_LABELS[key],
            "question_code": topic["question_code"], "question_label": QUESTION_BY_CODE[topic["question_code"]].short_label,
            "reason": topic["reason"],
            "kpi_score": kpi_score,
            "kpi_average_index": item.average_index if item else None,
            "kpi_priority": item.corrective_action_priority if item else None,
            "survey_avg": ev["survey_avg"], "survey_n": ev["survey_n"],
            "survey_complaint_count": ev["survey_complaint_count"],
            "contact_complaint_count": ev["contact_complaint_count"],
            "sources_present": sources_present,
            "evidence_source_count": evidence_source_count,
            "multi_source": evidence_source_count >= 2,
            "recurrence_quarters": recurrence_quarters,
            "recurs": len(recurrence_quarters) > 0,
            "is_new": len(recurrence_quarters) == 0,
            "existing_actions": existing_actions,
            "unresolved_actions": unresolved_actions,
            "has_unresolved_action": len(unresolved_actions) > 0,
            "existing_action_note": existing_action_note,
            "total_affected_records": ev["survey_complaint_count"] + ev["contact_complaint_count"],
            # Evidence hierarchy — fact vs. interpretation, kept explicitly separate:
            "direct_evidence": direct_evidence,
            "supporting_evidence": supporting_evidence,
            "historical_evidence": historical_evidence,
            "hypothesis": hypothesis,
            "limitation": limitation,
        })

    _finalize_priority(issues, lang)
    return issues


def build_suggestion(issue: dict, kpi: models.QuarterlyCompanyKPI, lang: str = "fa") -> dict:
    """Suggestion dict in the exact shape app.corrective_actions.
    generate_suggestions() already produces — flows through the existing,
    unmodified /actions/new review-and-confirm workflow. Never creates a
    CorrectiveAction itself. Built directly from the same categorized
    direct/supporting/historical evidence lists the analysis page itself
    shows (see _build_issues) — no separate evidence text is invented here.
    `related_question_code`/`related_reason` are always the unchanged
    canonical (Persian) business keys regardless of `lang` — only the
    free-text title/problem/evidence/root_cause/kpi_name are translated,
    since nothing compares those fields anywhere."""
    reason_disp = i18n.reason_label(issue["reason"], lang)
    label_disp = i18n.kpi_category_label(issue["category_key"], lang)
    question_label_disp = i18n.question_short_label(issue["question_code"], lang)
    active_sources = [n for n, present in (
        (_pick(lang, "KPI فصلی", "Quarterly KPI"), issue["sources_present"]["kpi"]),
        (_pick(lang, "نظرسنجی", "Survey"), issue["sources_present"]["survey"]),
        (_pick(lang, "مرکز تماس", "Contact Center"), issue["sources_present"]["contact_center"]),
    ) if present]
    sep = _pick(lang, "، ", ", ")
    if issue["multi_source"]:
        interpretation = _pick(
            lang,
            f"شواهد از {issue['evidence_source_count']} منبع مستقل ({sep.join(active_sources)}) درباره موضوع «{issue['reason']}» در این بازه هم‌زمان گزارش شده است.",
            f"Evidence from {issue['evidence_source_count']} independent sources ({sep.join(active_sources)}) about the topic \"{reason_disp}\" was reported simultaneously in this period.",
        )
    else:
        fallback = _pick(lang, "نامشخص", "unknown")
        interpretation = _pick(
            lang,
            f"شواهد فقط از یک منبع ({active_sources[0] if active_sources else fallback}) برای موضوع «{issue['reason']}» در این بازه موجود است.",
            f"Evidence is available from only one source ({active_sources[0] if active_sources else fallback}) for the topic \"{reason_disp}\" in this period.",
        )

    problem = _pick(
        lang,
        f"در بازه {kpi.quarter_label} {kpi.year}، موضوع «{issue['reason']}» "
        + (f"در {issue['evidence_source_count']} منبع مستقل" if issue["multi_source"] else "در یک منبع")
        + " ثبت شده است.",
        f"In {i18n.quarter_label(kpi.quarter_label, lang)} {kpi.year}, the topic \"{reason_disp}\" was recorded "
        + (f"in {issue['evidence_source_count']} independent sources" if issue["multi_source"] else "in one source")
        + ".",
    )

    target_value = round(min(10.0, issue["survey_avg"] + 1.5), 1) if issue["survey_avg"] is not None else None

    evidence_text = " ".join(issue["direct_evidence"] + issue["supporting_evidence"]) + " " + interpretation
    root_cause_text = issue["hypothesis"] + " " + issue["limitation"]

    return {
        "title": _pick(lang, f"بررسی موضوع «{issue['reason']}»", f"Review topic \"{reason_disp}\""),
        "problem": problem,
        "evidence": evidence_text,
        "root_cause": root_cause_text,
        "action": action_template_for(issue["reason"], lang),
        "owner": REASON_OWNER_MAP.get(issue["reason"], "مدیریت نمایندگی"),
        "deadline": (dt.date.today() + dt.timedelta(days=14)).isoformat(),
        "related_question_code": issue["question_code"],
        "related_reason": issue["reason"],
        "kpi_name": _pick(
            lang,
            f"«{issue['label']}» (KPI فصلی) / «{issue['question_label']}» (نظرسنجی)",
            f"\"{label_disp}\" (Quarterly KPI) / \"{question_label_disp}\" (Survey)",
        ),
        "baseline_value": issue["survey_avg"],
        "target_value": target_value,
    }


def build_management_summary(issues: list[dict], lang: str = "fa") -> dict:
    if not issues:
        return {"has_findings": False, "text": _pick(
            lang, "اطلاعات کافی برای نتیجه‌گیری وجود ندارد.", "Not enough information to draw a conclusion.",
        )}
    multi = [i for i in issues if i["multi_source"]]
    return {
        "has_findings": True,
        "main_issues": [i["reason"] for i in issues],
        "multi_source_reasons": [i["reason"] for i in multi],
        "investigation_targets": [i["reason"] for i in issues if not i["has_unresolved_action"]],
        "already_tracked": [
            {"reason": i["reason"], "owner": i["unresolved_actions"][0].owner} for i in issues if i["unresolved_actions"]
        ],
        "suggested_owners": {i["reason"]: REASON_OWNER_MAP.get(i["reason"], "مدیریت نمایندگی") for i in issues},
    }


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def analyze_period(db: Session, year: int, quarter: int, dealership_code: str | None = None, lang: str = "fa") -> dict:
    """Read-only. Never writes to the database. Returns an explicit
    not-available state (never a fabricated result) when there is no real
    QuarterlyCompanyKPI record for the requested period. `lang` only
    selects which language the generated explanatory sentences/labels use —
    every evidence/threshold/sorting computation is identical regardless of
    `lang` (verified by tests asserting identical counts/results across
    both languages)."""
    dealership_code = dealership_code or get_default_dealership_code(db)
    if dealership_code is None:
        return {"has_kpi": False, "message": _pick(
            lang, "هیچ نمایندگی یا داده KPI فصلی در سامانه ثبت نشده است.",
            "No dealership or Quarterly KPI data has been recorded in the system.",
        )}

    kpi = get_kpi_period(db, dealership_code, year, quarter)
    if kpi is None:
        return {
            "has_kpi": False,
            "dealership_code": dealership_code,
            "message": _pick(
                lang, "برای سال و دوره انتخاب‌شده رکورد KPI فصلی یافت نشد.",
                "No Quarterly KPI record was found for the selected year and period.",
            ),
        }

    history = get_kpi_history(db, dealership_code)
    previous = get_previous_kpi_period(db, kpi)
    date_from, date_to = jalali.jalali_quarter_gregorian_range(kpi.year, kpi.quarter)

    issues = _build_issues(db, kpi, history, date_from, date_to, lang)

    return {
        "has_kpi": True,
        "dealership_code": dealership_code,
        "kpi": kpi, "previous": previous, "history": history,
        "date_from": date_from, "date_to": date_to,
        "header_comparison": header_history_comparison(kpi, previous, lang),
        "category_comparison": category_history_comparison(kpi, previous),
        "issues": issues,
        "unmapped_categories": [{"key": k, "label": CATEGORY_KEY_LABELS[k]} for k in UNMAPPED_CATEGORIES],
        "summary": build_management_summary(issues, lang),
        "contact_center_performance": analytics.contact_center_performance(db, date_from, date_to),
    }
