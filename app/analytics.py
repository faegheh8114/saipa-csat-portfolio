"""
Deterministic analytics engine.

No LLM / generative step here: every number is computed directly from stored
survey answers, internal follow-ups and corrective-action records. This module
is the single place that defines the CSI/CSAT formulas so they are applied
consistently everywhere in the app.

FORMULA NOTE (documented assumption, since the company did not supply an
exact published formula): CSI is the mean of all applicable official 0-10
satisfaction questions marked `include_in_csi` in question_bank.py (Q8/Q10
only counted for respondents to whom they apply). CSAT is expressed on the
same 0-100 scale as CSI*10 (this matches the example given in the product
spec: CSI 8.1 <-> CSAT 81%). Both are recomputed the same way for dealership
direct-call data and for official company data, so comparisons are apples to
apples.
"""
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import warnings

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats
from scipy.stats import ConstantInputWarning
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, i18n
from .question_bank import (
    CSI_QUESTION_CODES, SCORE_QUESTION_CODES, QUESTION_BY_CODE, QUESTION_TO_REASON,
    LOW_SCORE_THRESHOLD,
)


def compute_csi_csat(answers: dict[str, float]) -> tuple[float | None, float | None]:
    """answers: {question_code: numeric value} for whichever score questions were answered
    (conditional questions like Q8/Q10 should simply be omitted when not applicable)."""
    values = [answers[c] for c in CSI_QUESTION_CODES if c in answers and answers[c] is not None]
    if not values:
        return None, None
    csi = round(sum(values) / len(values), 2)
    csat = round(csi * 10, 1)
    return csi, csat


def survey_answers_dict(survey: models.Survey) -> dict[str, dict]:
    out = {}
    for a in survey.answers:
        out[a.question_code] = {
            "numeric": a.value_numeric,
            "text": a.value_text,
            "bool": a.value_bool,
            "datetime": a.value_datetime,
        }
    return out


def survey_score_map(survey: models.Survey) -> dict[str, float]:
    return {
        a.question_code: a.value_numeric
        for a in survey.answers
        if a.question_code in SCORE_QUESTION_CODES and a.value_numeric is not None
    }


def question_averages(db: Session, dealership_id: int | None = None, source: str = "direct_call",
                       date_from: dt.date | None = None, date_to: dt.date | None = None) -> dict[str, dict]:
    """Average dealership score per official score-question, with respondent counts."""
    q = select(models.SurveyAnswer, models.Survey).join(models.Survey)
    q = q.where(models.Survey.source == source)
    if dealership_id:
        q = q.where(models.Survey.dealership_id == dealership_id)
    if date_from:
        q = q.where(models.Survey.survey_date >= date_from)
    if date_to:
        q = q.where(models.Survey.survey_date <= date_to)
    rows = db.execute(q).all()

    buckets: dict[str, list[float]] = defaultdict(list)
    for ans, survey in rows:
        if ans.question_code in SCORE_QUESTION_CODES and ans.value_numeric is not None:
            buckets[ans.question_code].append(ans.value_numeric)

    result = {}
    for code in SCORE_QUESTION_CODES:
        vals = buckets.get(code, [])
        result[code] = {
            "label": QUESTION_BY_CODE[code].short_label,
            "avg": round(sum(vals) / len(vals), 2) if vals else None,
            "n": len(vals),
        }
    return result


def overview_metrics(db: Session, surveys: list[models.Survey]) -> dict:
    n = len(surveys)
    csis = [s.csi for s in surveys if s.csi is not None]
    csats = [s.csat for s in surveys if s.csat is not None]
    # Eligible population for the satisfaction/dissatisfaction rates: only
    # surveys with an actually computed CSI (i.e. at least one answered
    # CSI-contributing question). A survey with no computable CSI is missing
    # data, not a "dissatisfied" or "satisfied" observation, and must not
    # silently dilute the denominator — see Part 1A requirement that a
    # displayed percentage's denominator be the real eligible sample, not an
    # unrelated/total record count.
    n_scored = len(csis)
    low_count = sum(1 for s in surveys if s.is_low_score)
    from sqlalchemy import func
    unresolved_count = db.scalar(
        select(func.count(models.InternalFollowUp.id)).where(
            models.InternalFollowUp.followup_result.in_(["حل نشد", "نیازمند اقدام بیشتر", "مشتری پاسخ نداد"])
        )
    ) or 0
    due_count = db.scalar(
        select(func.count(models.InternalFollowUp.id)).where(
            models.InternalFollowUp.needs_followup == True,  # noqa: E712
            models.InternalFollowUp.followup_date.is_not(None),
            models.InternalFollowUp.followup_result.is_(None),
            models.InternalFollowUp.followup_date <= dt.date.today(),
        )
    ) or 0

    return {
        "n_customers": n,
        "n_scored": n_scored,
        "csi": round(sum(csis) / len(csis), 2) if csis else None,
        "csat": round(sum(csats) / len(csats), 1) if csats else None,
        # Explicit None checks — `s.csi or 0` would misfire for a legitimate
        # CSI of exactly 0.0 (falsy in Python), silently dropping a maximally
        # dissatisfied customer out of the dissatisfaction-% count. The
        # denominator is n_scored (surveys with a computed CSI), never the
        # total n_customers — a survey with no answered score question is
        # missing data, not evidence of satisfaction either way.
        "satisfaction_pct": round(100 * sum(1 for s in surveys if s.csi is not None and s.csi >= 7) / n_scored, 1) if n_scored else None,
        "dissatisfaction_pct": round(100 * sum(1 for s in surveys if s.csi is not None and s.csi < 6) / n_scored, 1) if n_scored else None,
        "avg_score": round(sum(csis) / len(csis), 2) if csis else None,
        "unresolved_complaints": unresolved_count,
        "followups_due": due_count,
        "low_score_surveys": low_count,
    }


def trend_over_time(surveys: list[models.Survey]) -> list[dict]:
    monthly: dict[str, list[models.Survey]] = defaultdict(list)
    for s in surveys:
        if s.survey_date:
            monthly[s.survey_date.strftime("%Y-%m")].append(s)
    out = []
    for month in sorted(monthly.keys()):
        group = monthly[month]
        csis = [s.csi for s in group if s.csi is not None]
        csats = [s.csat for s in group if s.csat is not None]
        out.append({
            "month": month,
            "csi": round(sum(csis) / len(csis), 2) if csis else None,
            "csat": round(sum(csats) / len(csats), 1) if csats else None,
            "n": len(group),
        })
    return out


def dissatisfaction_reasons(
    db: Session, date_from: dt.date | None = None, date_to: dt.date | None = None,
    source: str | None = None,
) -> list[dict]:
    """Reason frequency among internal follow-ups. Pass date_from/date_to to
    scope this to a reporting period (e.g. a monthly report) via the parent
    survey's date — omit both for the all-time view used on the dashboard.
    Pass source ("direct_call" / "daily_contact" / "company_import") to scope
    to one origin — every existing call site pins "direct_call" explicitly so
    daily-contact-driven follow-ups (a much higher-volume, different-shaped
    funnel) never silently blend into the official-survey dissatisfaction view."""
    from sqlalchemy import func
    q = (
        select(models.InternalFollowUp.main_reason, func.count(models.InternalFollowUp.id))
        .where(models.InternalFollowUp.main_reason.is_not(None))
    )
    if date_from is not None or date_to is not None or source is not None:
        q = q.join(models.Survey)
        if date_from is not None:
            q = q.where(models.Survey.survey_date >= date_from)
        if date_to is not None:
            q = q.where(models.Survey.survey_date <= date_to)
        if source is not None:
            q = q.where(models.Survey.source == source)
    q = q.group_by(models.InternalFollowUp.main_reason).order_by(func.count(models.InternalFollowUp.id).desc())
    rows = db.execute(q).all()
    total = sum(c for _, c in rows) or 1
    return [{"reason": r, "count": c, "pct": round(100 * c / total, 1)} for r, c in rows]


def lowest_scoring_questions(db: Session, top_n: int = 5, **filters) -> list[dict]:
    avgs = question_averages(db, **filters)
    items = [{"code": code, **data} for code, data in avgs.items() if data["avg"] is not None]
    items.sort(key=lambda x: x["avg"])
    return items[:top_n]


def company_monthly_aggregate_from_import(db: Session, year_month: str) -> dict:
    """Computes a company reporting month's CSI/CSAT/question-level averages
    from imported (source="company_import") survey rows, using the EXACT
    SAME formula as the dealership side (mean of per-survey CSI/CSAT, and
    question_averages() for per-question figures) — company and dealership
    numbers must never be calculated differently. Returns None fields when
    there is nothing to aggregate (never fabricates a result)."""
    year, month = (int(x) for x in year_month.split("-"))
    from calendar import monthrange
    date_from = dt.date(year, month, 1)
    date_to = dt.date(year, month, monthrange(year, month)[1])

    surveys = db.execute(
        select(models.Survey).where(
            models.Survey.source == "company_import",
            models.Survey.survey_date >= date_from,
            models.Survey.survey_date <= date_to,
        )
    ).scalars().all()

    csis = [s.csi for s in surveys if s.csi is not None]
    csats = [s.csat for s in surveys if s.csat is not None]
    csi = round(sum(csis) / len(csis), 2) if csis else None
    csat = round(sum(csats) / len(csats), 1) if csats else None

    per_question = question_averages(db, source="company_import", date_from=date_from, date_to=date_to)

    return {"year_month": year_month, "n": len(surveys), "csi": csi, "csat": csat, "per_question": per_question}


def existing_company_result_month(db: Session, year_month: str) -> bool:
    """True if MonthlyCompanyResult already holds ANY row (overall or
    per-question) for this month — used to decide whether writing an
    import-derived aggregate would silently overwrite something."""
    return db.execute(
        select(models.MonthlyCompanyResult.id).where(models.MonthlyCompanyResult.year_month == year_month)
    ).first() is not None


def upsert_monthly_company_result(
    db: Session, year_month: str, csi: float | None, csat: float | None,
    per_question: dict[str, float], created_by: int | None,
) -> None:
    """The single write path for MonthlyCompanyResult — used by both the
    admin's manual monthly-entry form and the Excel-import aggregate, so
    there is exactly one place that decides how a month's official company
    result gets persisted (no duplicate/divergent write logic)."""
    def _upsert_row(question_code, csi_=None, csat_=None, score=None):
        existing = db.execute(
            select(models.MonthlyCompanyResult).where(
                models.MonthlyCompanyResult.year_month == year_month,
                models.MonthlyCompanyResult.question_code == question_code,
            )
        ).scalars().first()
        if existing:
            if csi_ is not None:
                existing.csi = csi_
            if csat_ is not None:
                existing.csat = csat_
            if score is not None:
                existing.score = score
        else:
            db.add(models.MonthlyCompanyResult(
                year_month=year_month, question_code=question_code, csi=csi_, csat=csat_, score=score,
                created_by=created_by,
            ))

    if csi is not None or csat is not None:
        _upsert_row(None, csi_=csi, csat_=csat)
    for code, val in per_question.items():
        if val is not None:
            _upsert_row(code, score=val)
    db.commit()


def company_vs_dealership(db: Session, year_month: str, dealership_id: int | None = None) -> dict:
    """Question-by-question + overall gap table for a given company reporting month."""
    company_rows = db.execute(
        select(models.MonthlyCompanyResult).where(models.MonthlyCompanyResult.year_month == year_month)
    ).scalars().all()
    company_overall = next((r for r in company_rows if r.question_code is None), None)
    company_by_q = {r.question_code: r.score for r in company_rows if r.question_code is not None}

    year, month = (int(x) for x in year_month.split("-"))
    from calendar import monthrange
    date_from = dt.date(year, month, 1)
    date_to = dt.date(year, month, monthrange(year, month)[1])

    dealer_avgs = question_averages(db, dealership_id=dealership_id, date_from=date_from, date_to=date_to)
    dealer_surveys = db.execute(
        select(models.Survey).where(
            models.Survey.source == "direct_call",
            models.Survey.survey_date >= date_from,
            models.Survey.survey_date <= date_to,
        )
    ).scalars().all()
    dealer_overview = overview_metrics(db, dealer_surveys)

    rows = []
    if company_overall:
        d_csi = dealer_overview["csi"]
        diff = round((d_csi - company_overall.csi), 2) if (d_csi is not None and company_overall.csi is not None) else None
        rows.append({
            "label": "شاخص کلی (CSI)", "code": None,
            "company": company_overall.csi, "dealership": d_csi, "diff": diff,
        })

    for code in SCORE_QUESTION_CODES:
        company_val = company_by_q.get(code)
        dealer_val = dealer_avgs.get(code, {}).get("avg")
        diff = round(dealer_val - company_val, 2) if (company_val is not None and dealer_val is not None) else None
        rows.append({
            "label": QUESTION_BY_CODE[code].short_label, "code": code,
            "company": company_val, "dealership": dealer_val, "diff": diff,
        })

    # A negative diff means the dealership underperforms the company on that
    # question; a positive diff means it outperforms it. These two lists must
    # never mix signs — e.g. when fewer than 5 rows are actually positive,
    # "largest_positive_gaps" must come back short (or empty), never padded
    # out with negative rows re-labeled as strengths.
    scored_rows = [r for r in rows if r["diff"] is not None]
    largest_negative = sorted((r for r in scored_rows if r["diff"] < 0), key=lambda r: r["diff"])[:5]
    largest_positive = sorted((r for r in scored_rows if r["diff"] > 0), key=lambda r: -r["diff"])[:5]

    return {
        "year_month": year_month,
        "rows": rows,
        "largest_negative_gaps": largest_negative,
        "largest_positive_gaps": largest_positive,
        "company_csat": company_overall.csat if company_overall else None,
        "dealership_csat": dealer_overview["csat"],
    }


CORRELATION_PAIRS = [
    ("Q4", "Q1", "زمان تعمیر", "رضایت کلی", "تأخیر در تعمیر → رضایت کلی"),
    ("Q8", "Q4", "تأمین قطعه", "رضایت از زمان تعمیر", "تأمین قطعه → رضایت از زمان تعمیر"),
    ("Q13", "Q16", "رفتار پرسنل", "تمایل به معرفی", "رفتار پرسنل → تمایل به معرفی"),
    ("Q17", "Q1", "سهولت فرآیند", "رضایت کلی", "سهولت فرآیند → رضایت کلی"),
]

# Methodology constants (documented, not arbitrary):
#
# CORRELATION_METHOD = Spearman rank correlation, not Pearson. The official
# questions are bounded 0-10 ordinal Likert-type ratings, not a continuous,
# interval-scaled measurement — Spearman only assumes a monotonic
# relationship between ranks and is the conventional, defensible choice for
# this data type. This project deliberately does not switch methods
# case-by-case; Spearman is used for every pair below for consistency.
#
# CORRELATION_ALPHA = the conventional 0.05 significance threshold, before
# any multiple-comparison correction.
#
# Because CORRELATION_PAIRS tests several relationships from the same
# dataset at once, a Bonferroni-corrected threshold (ALPHA / number of
# pairs tested) is also reported alongside the raw p-value, so a single
# "p<0.05" result is never presented as reliable evidence on its own when
# several hypotheses were tested simultaneously.
#
# Strength labels (weak/moderate/strong) follow the common Cohen-style
# rule-of-thumb thresholds (|r|<0.3 weak, 0.3-0.6 moderate, >=0.6 strong).
# This is a descriptive convention for communicating magnitude, not a
# statistical test, and is reported separately from statistical
# significance so the two are never conflated.
CORRELATION_METHOD = "spearman"
CORRELATION_ALPHA = 0.05
CORRELATION_MIN_N = 8  # below this, no inference is attempted at all
CORRELATION_SMALL_SAMPLE_N = 15  # below this (but >= MIN_N), flag as a small-sample caution
CORRELATION_CI_MIN_N = 10  # below this, even a bootstrap CI is not reliable enough to show


def _strength_label(r: float) -> str:
    return "قوی" if abs(r) >= 0.6 else "متوسط" if abs(r) >= 0.3 else "ضعیف"


CORRELATION_BOOTSTRAP_N = 2000
CORRELATION_BOOTSTRAP_SEED = 42  # fixed, not real randomness — see docstring below


def _bootstrap_rho_ci_95(
    x_values, y_values, n_boot: int = CORRELATION_BOOTSTRAP_N, seed: int = CORRELATION_BOOTSTRAP_SEED,
) -> tuple[float, float] | None:
    """Percentile bootstrap 95% confidence interval for Spearman's rho.

    AUDIT NOTE (replaces an earlier Fisher z-transformation CI): the
    textbook Fisher-z formula (se = 1/sqrt(n-3)) is derived for Pearson's r
    under bivariate normality. Applied to Spearman's rho it understates the
    true standard error — the commonly-cited correction is a ~1.06 factor
    (Fieller, Hartley & Pearson 1957) — and it additionally assumes
    untied, continuous ranks, which 0-10 integer/half-integer Likert
    ratings on a moderate sample routinely violate. Neither limitation was
    adequately accounted for, so that approximation was not defensible for
    this data and has been replaced with a percentile bootstrap, which
    makes no normality assumption and tolerates ties the same way
    scipy.stats.spearmanr itself does (average ranks).

    Deterministic and reproducible by construction: resampling uses a
    FIXED seed, not real randomness, so the same input data always
    produces the same interval — this project's existing convention for
    "random-looking but deterministic" generation (see seed.py's own
    `random.seed(42)`) and a requirement for this to stay independently
    testable rather than flaking between runs.

    Pairs, not variables, are resampled: a single shared index array
    `idx` is drawn and applied to BOTH x and y (`x[idx]`, `y[idx]`), so
    each resample is still made of genuine (x_i, y_i) pairs from the
    original data — never two independently-shuffled columns, which
    would destroy the very relationship being estimated and bias the
    interval toward zero regardless of the real rho.

    Still an approximation, not an exact interval, and not a guarantee of
    reliability at small sample sizes: percentile bootstrap CIs are known
    to be too narrow / overconfident for small n (a survey subgroup of,
    say, n=20 is still "small" by bootstrap standards — stabilizing
    behavior is generally expected only well above that), can be biased
    for a coefficient near +/-1, and are not specifically validated here
    for heavily-tied ordinal data (ties are handled the same way
    scipy.stats.spearmanr itself handles them — average ranks — but tie
    structure is known to add additional variance this method does not
    separately correct for). This is disclosed in the generated note
    text (see the small-sample caution appended there), never presented
    as exact or as reliable at any sample size.

    Returns None if fewer than half of the resamples produce a defined
    rho (possible only when a resample happens to draw a constant x or y
    in a small/degenerate sample) — a CI is never fabricated from mostly
    undefined resamples.

    PERFORMANCE NOTE: all `n_boot` resamples are computed in one
    vectorized pass (draw all resample index rows at once, rank each row
    with scipy.stats.rankdata's own `axis` support, then take the
    Pearson correlation of ranks per row — the textbook identity for
    Spearman's rho, including its average-rank tie handling, so this is
    an exact reformulation, not a new approximation). An earlier version
    called scipy.stats.spearmanr once per resample in a Python loop; on
    real demo data (4 pairs, n up to 36) that cost ~7 seconds on every
    dashboard page load — confirmed by direct timing, not estimated —
    which is a correctness-adjacent production defect in its own right
    (an interval nobody can afford to compute is not a usable safeguard).
    This vectorized version produces the identical statistic per resample
    and is covered by the same regression tests."""
    x = np.asarray(x_values, dtype=float)
    y = np.asarray(y_values, dtype=float)
    n = len(x)
    rng = np.random.RandomState(seed)
    idx = rng.randint(0, n, size=(n_boot, n))  # one row per resample; same row indexes both x and y (paired)
    xs, ys = x[idx], y[idx]

    rx = scipy_stats.rankdata(xs, method="average", axis=1)
    ry = scipy_stats.rankdata(ys, method="average", axis=1)
    rx_c = rx - rx.mean(axis=1, keepdims=True)
    ry_c = ry - ry.mean(axis=1, keepdims=True)
    denom = np.sqrt((rx_c ** 2).sum(axis=1) * (ry_c ** 2).sum(axis=1))
    numerator = (rx_c * ry_c).sum(axis=1)
    # denom == 0 exactly when a resample's x or y is constant (zero rank
    # variance) — mirrors scipy.stats.spearmanr's own ConstantInputWarning
    # case; such a resample's rho is undefined, so it is excluded, never
    # treated as 0.
    rho = np.full(n_boot, np.nan)
    valid_resample = denom > 0
    rho[valid_resample] = numerator[valid_resample] / denom[valid_resample]

    boot_rhos = rho[~np.isnan(rho)]
    if len(boot_rhos) < n_boot // 2:
        return None
    lo, hi = np.percentile(boot_rhos, [2.5, 97.5])
    return round(float(lo), 2), round(float(hi), 2)


def _format_p_value(p: float) -> str:
    return "<0.001" if p < 0.001 else f"={round(p, 3)}"


def correlation_insights(db: Session, min_n: int = CORRELATION_MIN_N, lang: str = "fa", **filters) -> list[dict]:
    """`lang` only selects which language the `description`/`note` text uses
    for display — CORRELATION_PAIRS (pair selection/order), the correlation
    coefficient, sample size, p-value, confidence interval, and the
    strength/direction/significance determinations are computed identically
    regardless of `lang` (see CORRELATION_METHOD doc-comment above for the
    Spearman-vs-Pearson and multiple-comparison methodology)."""
    q = select(models.SurveyAnswer, models.Survey).join(models.Survey).where(models.Survey.source == "direct_call")
    rows = db.execute(q).all()
    by_survey: dict[int, dict] = defaultdict(dict)
    for ans, survey in rows:
        by_survey[survey.id][ans.question_code] = ans.value_numeric

    df = pd.DataFrame.from_dict(by_survey, orient="index")
    bonferroni_alpha = CORRELATION_ALPHA / len(CORRELATION_PAIRS)

    insights = []
    for code_x, code_y, label_x, label_y, description in CORRELATION_PAIRS:
        if code_x not in df.columns or code_y not in df.columns:
            continue
        description_disp = i18n.correlation_description_label(description, lang)
        sub = df[[code_x, code_y]].dropna()
        n = len(sub)
        if n < min_n:
            insights.append({
                "description": description_disp, "n": n, "r": None, "p_value": None,
                "ci_low": None, "ci_high": None, "method": CORRELATION_METHOD,
                "significant": None, "significant_after_correction": None,
                "note": i18n.pick(
                    lang,
                    f"داده کافی برای تحلیل همبستگی وجود ندارد (حداقل {min_n} نمونه لازم است؛ در حال حاضر n={n}).",
                    f"Not enough data for a correlation analysis (a minimum of {min_n} paired observations is "
                    f"required; currently n={n}).",
                ),
            })
            continue

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=ConstantInputWarning)
            r_raw, p_raw = scipy_stats.spearmanr(sub[code_x], sub[code_y])
        # scipy returns (nan, nan) when one of the two columns has zero
        # variance in the eligible sample (e.g. every respondent happened to
        # give the same rating) — the coefficient is mathematically
        # undefined, not "no relationship found". This must be labeled
        # explicitly inconclusive, never silently rounded/compared as if it
        # were a real (and, via NaN-comparison, falsely "not significant")
        # result.
        if np.isnan(r_raw) or np.isnan(p_raw):
            insights.append({
                "description": description_disp, "n": n, "r": None, "p_value": None,
                "ci_low": None, "ci_high": None, "method": CORRELATION_METHOD,
                "significant": None, "significant_after_correction": None,
                "note": i18n.pick(
                    lang,
                    f"این رابطه قابل برآورد نیست: یکی از دو متغیر در این {n} مشاهده واریانس صفر دارد "
                    "(همه پاسخ‌ها یکسان بوده‌اند)، بنابراین ضریب همبستگی تعریف‌نشده است.",
                    f"This relationship cannot be estimated: one of the two variables has zero variance across "
                    f"these {n} observations (every respondent gave the same rating), so the correlation "
                    "coefficient is undefined.",
                ),
            })
            continue

        r = round(float(r_raw), 2)
        p_value = float(p_raw)
        ci = _bootstrap_rho_ci_95(sub[code_x], sub[code_y]) if n >= CORRELATION_CI_MIN_N else None
        significant = p_value < CORRELATION_ALPHA
        significant_after_correction = p_value < bonferroni_alpha

        strength = _strength_label(r)
        direction = "مثبت" if r >= 0 else "منفی"
        strength_disp = i18n.pick(lang, strength, {"قوی": "strong", "متوسط": "moderate", "ضعیف": "weak"}[strength])
        direction_disp = i18n.pick(lang, direction, {"مثبت": "positive", "منفی": "negative"}[direction])

        p_disp = _format_p_value(p_value)
        ci_text_fa = f"، فاصله اطمینان ۹۵٪ تقریبی (بوت‌استرپ): [{ci[0]}، {ci[1]}]" if ci else ""
        ci_text_en = f", approximate 95% CI (bootstrap): [{ci[0]}, {ci[1]}]" if ci else ""

        if significant_after_correction:
            sig_text_fa = (
                f"این رابطه حتی پس از تصحیح برای آزمون هم‌زمان {len(CORRELATION_PAIRS)} رابطه "
                f"(آستانه تصحیح‌شده α={round(bonferroni_alpha, 4)}) از نظر آماری معنادار باقی می‌ماند."
            )
            sig_text_en = (
                f"This relationship remains statistically significant even after correcting for testing "
                f"{len(CORRELATION_PAIRS)} relationships at once (corrected threshold α={round(bonferroni_alpha, 4)})."
            )
        elif significant:
            sig_text_fa = (
                f"این رابطه در آستانه معمول p<۰.۰۵ معنادار است، اما پس از تصحیح برای آزمون هم‌زمان "
                f"{len(CORRELATION_PAIRS)} رابطه (آستانه تصحیح‌شده α={round(bonferroni_alpha, 4)}) دیگر معنادار نیست؛ "
                "به‌عنوان یک یافته قطعی تلقی نشود."
            )
            sig_text_en = (
                f"This relationship is significant at the conventional p<0.05 threshold, but not after correcting "
                f"for testing {len(CORRELATION_PAIRS)} relationships at once (corrected threshold "
                f"α={round(bonferroni_alpha, 4)}); it should not be treated as a confirmed finding on its own."
            )
        else:
            sig_text_fa = "این رابطه از نظر آماری معنادار نیست و باید با احتیاط تفسیر شود."
            sig_text_en = "This relationship is not statistically significant and should be interpreted with caution."

        small_sample_fa = (
            f" حجم نمونه نسبتاً کم است (n={n})؛ این برآورد را مقدماتی در نظر بگیرید."
            if n < CORRELATION_SMALL_SAMPLE_N else ""
        )
        small_sample_en = (
            f" The sample size is relatively small (n={n}); treat this estimate as tentative."
            if n < CORRELATION_SMALL_SAMPLE_N else ""
        )

        note = i18n.pick(
            lang,
            f"همبستگی اسپیرمن {direction} با شدت {strength} (r={r}, n={n}, p{p_disp}{ci_text_fa}). "
            f"این یک رابطه همبستگی است، نه لزوماً علّی. {sig_text_fa}{small_sample_fa}",
            f"{direction_disp.capitalize()} Spearman correlation with {strength_disp} strength "
            f"(r={r}, n={n}, p{p_disp}{ci_text_en}). "
            f"This is a correlation, not necessarily a causal relationship. {sig_text_en}{small_sample_en}",
        )
        insights.append({
            "description": description_disp, "n": n, "r": r, "p_value": round(p_value, 4),
            "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None, "method": CORRELATION_METHOD,
            "significant": significant, "significant_after_correction": significant_after_correction,
            "note": note,
        })
    return insights


def delivery_time_stats(db: Session, source: str = "direct_call") -> dict:
    """Delay / on-time delivery analysis. Only counts surveys where BOTH the
    promised delivery time (internal field) and the actual delivery time
    (official Q5 answer) are present — never inferred or assumed for the rest.
    Returns None fields when there isn't at least one such pair, so this is
    never fabricated as "0% on-time" when the underlying data simply doesn't
    exist."""
    rows = db.execute(
        select(models.Survey, models.SurveyAnswer)
        .join(models.SurveyAnswer, models.SurveyAnswer.survey_id == models.Survey.id)
        .where(
            models.Survey.source == source,
            models.Survey.promised_delivery_datetime.is_not(None),
            models.SurveyAnswer.question_code == "Q5",
            models.SurveyAnswer.value_datetime.is_not(None),
        )
    ).all()

    delays_hours = []
    for survey, answer in rows:
        delta = answer.value_datetime - survey.promised_delivery_datetime
        delays_hours.append(delta.total_seconds() / 3600)

    if not delays_hours:
        return {"n": 0, "avg_delay_hours": None, "on_time_pct": None}

    on_time = sum(1 for d in delays_hours if d <= 0)
    return {
        "n": len(delays_hours),
        "avg_delay_hours": round(sum(delays_hours) / len(delays_hours), 1),
        "on_time_pct": round(100 * on_time / len(delays_hours), 1),
    }


def action_effectiveness(action: models.CorrectiveAction) -> dict:
    results = sorted(action.results, key=lambda r: r.measured_date)
    latest = results[-1] if results else None
    baseline = action.baseline_value
    target = action.target_value

    improvement = None
    achieved = None
    if latest and baseline is not None:
        improvement = round(latest.measured_value - baseline, 2)
    if latest and target is not None:
        achieved = latest.measured_value >= target

    return {
        "baseline": baseline,
        "target": target,
        "latest": latest.measured_value if latest else None,
        "latest_date": latest.measured_date if latest else None,
        "improvement": improvement,
        "target_achieved": achieved,
        "history": [{"date": r.measured_date, "value": r.measured_value, "note": r.note} for r in results],
    }


def _pct_yes(values: list, yes_value) -> float | None:
    """% of `values` equal to `yes_value` — `values` should already exclude
    unanswered/not-applicable entries, so the denominator is only real
    answers. None (not 0) when there is nothing to compute from, matching
    the rest of this module's zero-division-safe convention."""
    if not values:
        return None
    return round(100 * sum(1 for v in values if v == yes_value) / len(values), 1)


def contact_center_performance(db: Session, date_from: dt.date | None = None, date_to: dt.date | None = None) -> dict:
    """Metrics for the proactive daily-contact queue (Customer Satisfaction
    Contact Center) — entirely separate from CSI/CSAT: nothing here reads
    Survey.csi/csat or any official question answer. Scoped by the date the
    admission was imported (AltAdmission.imported_at), so the report reflects
    "of the admissions that entered the queue this period, how did their
    contact outcomes turn out" as one coherent cohort, regardless of exactly
    when each call happened to occur.

    The per-question figures below (q1_overall_avg, q3_admission_avg,
    q4_repair_time_avg, q6_service_quality_avg, q7_spare_part_needed_pct)
    read the real official Q1/Q3/Q4/Q6/Q7 SurveyAnswer rows recorded by the
    daily-contact call (Survey(source="daily_contact") — the same official
    question set as the Q1-Q18 wizard, just a separate source, so this is
    still entirely invisible to CSI/CSAT reporting by construction). A
    record contributes only once its call actually connected and a
    daily_contact Survey exists for it (linked_survey_id is not None).
    """
    from sqlalchemy import func
    from .question_bank import (
        CONTACT_PENDING, CONTACT_SATISFIED, CONTACT_DISSATISFIED, CONTACT_NO_ANSWER,
        CONTACT_STATUSES,
    )

    q = select(models.ContactRecord).join(models.AltAdmission)
    if date_from is not None:
        q = q.where(func.date(models.AltAdmission.imported_at) >= date_from)
    if date_to is not None:
        q = q.where(func.date(models.AltAdmission.imported_at) <= date_to)
    records = db.execute(q).scalars().all()

    total_imported = len(records)
    completed = [r for r in records if r.status != CONTACT_PENDING]
    no_answer = [r for r in records if r.status == CONTACT_NO_ANSWER]
    satisfied = [r for r in records if r.status == CONTACT_SATISFIED]
    dissatisfied = [r for r in records if r.status == CONTACT_DISSATISFIED]
    answered = [r for r in records if r.status in (CONTACT_SATISFIED, CONTACT_DISSATISFIED)]
    followups_created = [r for r in records if r.linked_survey_id is not None]

    survey_ids = [r.linked_survey_id for r in records if r.linked_survey_id is not None]
    q1_scores: list[float] = []
    q3_scores: list[float] = []
    q4_scores: list[float] = []
    q6_scores: list[float] = []
    q7_yes = q7_total = 0
    if survey_ids:
        answer_rows = db.execute(
            select(models.SurveyAnswer).where(
                models.SurveyAnswer.survey_id.in_(survey_ids),
                models.SurveyAnswer.question_code.in_(("Q1", "Q3", "Q4", "Q6", "Q7")),
            )
        ).scalars().all()
        for a in answer_rows:
            if a.question_code == "Q1" and a.value_numeric is not None:
                q1_scores.append(a.value_numeric)
            elif a.question_code == "Q3" and a.value_numeric is not None:
                q3_scores.append(a.value_numeric)
            elif a.question_code == "Q4" and a.value_numeric is not None:
                q4_scores.append(a.value_numeric)
            elif a.question_code == "Q6" and a.value_numeric is not None:
                q6_scores.append(a.value_numeric)
            elif a.question_code == "Q7" and a.value_bool is not None:
                q7_total += 1
                if a.value_bool:
                    q7_yes += 1

    followup_answers = [r.followup_requested for r in records if r.followup_requested is not None]

    return {
        "total_imported": total_imported,
        "total_completed": len(completed),
        "no_answer_count": len(no_answer),
        "satisfaction_pct": round(100 * len(satisfied) / len(answered), 1) if answered else None,
        "dissatisfied_count": len(dissatisfied),
        "top_reasons": dissatisfaction_reasons(db, date_from=date_from, date_to=date_to, source="daily_contact"),
        "followups_created": len(followups_created),
        "q1_overall_avg": round(sum(q1_scores) / len(q1_scores), 2) if q1_scores else None,
        "q3_admission_avg": round(sum(q3_scores) / len(q3_scores), 2) if q3_scores else None,
        "q4_repair_time_avg": round(sum(q4_scores) / len(q4_scores), 2) if q4_scores else None,
        "q6_service_quality_avg": round(sum(q6_scores) / len(q6_scores), 2) if q6_scores else None,
        "q7_spare_part_needed_pct": round(100 * q7_yes / q7_total, 1) if q7_total else None,
        "followup_requested_pct": _pct_yes(followup_answers, True),
        "result_distribution": {status: sum(1 for r in completed if r.status == status) for status in CONTACT_STATUSES if status != CONTACT_PENDING},
    }
