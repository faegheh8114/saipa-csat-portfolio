import datetime as dt
from calendar import monthrange

from fastapi import APIRouter, Request, Depends
from sqlalchemy.orm import Session
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_user
from .. import analytics
from .. import jalali
from ..corrective_actions import generate_suggestions
from ..templates_env import templates
from .. import i18n

router = APIRouter(prefix="/reports")

UNRESOLVED = ["حل نشد", "نیازمند اقدام بیشتر", "مشتری پاسخ نداد"]


@router.get("")
def monthly_report(
    request: Request, year_month: str = "", jalali_year: str = "", jalali_month: str = "",
    db: Session = Depends(get_db), user=Depends(require_user),
):
    lang = i18n.resolve_language(getattr(request.state, "lang", None))
    error = None
    if jalali_year and jalali_month:
        try:
            year_month = jalali.jalali_month_to_gregorian_year_month(int(jalali_year), int(jalali_month))
        except (ValueError, TypeError) as exc:
            error = str(exc)
            year_month = year_month or dt.date.today().strftime("%Y-%m")
    if not year_month:
        year_month = dt.date.today().strftime("%Y-%m")
    try:
        year, month = (int(x) for x in year_month.split("-"))
        date_from = dt.date(year, month, 1)
        date_to = dt.date(year, month, monthrange(year, month)[1])
    except (ValueError, IndexError):
        error = error or f"ماه نامعتبر است: «{year_month}»."
        year_month = dt.date.today().strftime("%Y-%m")
        year, month = dt.date.today().year, dt.date.today().month
        date_from = dt.date(year, month, 1)
        date_to = dt.date(year, month, monthrange(year, month)[1])

    surveys = db.execute(
        select(models.Survey).where(
            models.Survey.source == "direct_call",
            models.Survey.survey_date >= date_from,
            models.Survey.survey_date <= date_to,
        )
    ).scalars().all()

    overview = analytics.overview_metrics(db, surveys)
    reasons = analytics.dissatisfaction_reasons(db, date_from=date_from, date_to=date_to, source="direct_call")
    lowest = analytics.lowest_scoring_questions(db, top_n=5, date_from=date_from, date_to=date_to)

    company_months = [r[0] for r in db.execute(select(models.MonthlyCompanyResult.year_month).distinct()).all()]
    comparison = analytics.company_vs_dealership(db, year_month) if year_month in company_months else None

    open_actions = db.execute(
        select(models.CorrectiveAction).where(models.CorrectiveAction.status.in_(["در حال بررسی", "در حال اجرا"]))
    ).scalars().all()
    completed_actions = db.execute(
        select(models.CorrectiveAction).where(models.CorrectiveAction.status == "تکمیل شده")
    ).scalars().all()
    action_results = [{"action": a, "effect": analytics.action_effectiveness(a)} for a in completed_actions]

    unresolved = db.execute(
        select(models.InternalFollowUp).where(models.InternalFollowUp.followup_result.in_(UNRESOLVED))
    ).scalars().all()

    recommendations = generate_suggestions(db, top_n=3, lang=lang)
    contact_performance = analytics.contact_center_performance(db, date_from=date_from, date_to=date_to)

    current_jy, current_jm = jalali.current_jalali_year_month()
    selected_jy, selected_jm = jalali.gregorian_year_month_to_jalali_year_month(year_month)
    return templates.TemplateResponse(
        "monthly_report.html",
        {
            "request": request, "user": user, "year_month": year_month,
            "year_month_jalali_label": i18n.display_year_month_label(year_month, lang),
            "month_options": [(i + 1, name) for i, name in enumerate(jalali.PERSIAN_MONTH_NAMES)],
            "year_options": list(range(current_jy - 3, current_jy + 2)),
            "selected_jalali_year": selected_jy, "selected_jalali_month": selected_jm,
            "error": error,
            "overview": overview, "reasons": reasons, "lowest": lowest, "comparison": comparison,
            "open_actions": open_actions, "action_results": action_results, "unresolved": unresolved,
            "recommendations": recommendations, "contact_performance": contact_performance,
        },
    )
