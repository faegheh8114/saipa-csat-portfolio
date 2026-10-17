import datetime as dt

from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_user, require_admin
from .. import analytics
from .. import jalali
from ..question_bank import SCORE_QUESTION_CODES, QUESTION_BY_CODE
from ..templates_env import templates
from .. import i18n

router = APIRouter()


def _month_options():
    """(value, label) pairs for the Jalali month <select>."""
    return [(i + 1, name) for i, name in enumerate(jalali.PERSIAN_MONTH_NAMES)]


def _year_options():
    current_jy, _ = jalali.current_jalali_year_month()
    return list(range(current_jy - 3, current_jy + 2))


@router.get("/comparison")
def comparison_page(request: Request, year_month: str = "", db: Session = Depends(get_db), user=Depends(require_user)):
    lang = i18n.resolve_language(getattr(request.state, "lang", None))
    months = [r[0] for r in db.execute(
        select(models.MonthlyCompanyResult.year_month).distinct().order_by(models.MonthlyCompanyResult.year_month.desc())
    ).all()]
    if not year_month:
        year_month = months[0] if months else dt.date.today().strftime("%Y-%m")

    data = analytics.company_vs_dealership(db, year_month) if year_month in months else None

    trend_rows = []
    for ym in sorted(months):
        d = analytics.company_vs_dealership(db, ym)
        trend_rows.append({
            "month": ym,
            "jalali_label": i18n.display_year_month_label(ym, lang),
            "company_csi": next((r["company"] for r in d["rows"] if r["code"] is None), None),
            "dealership_csi": next((r["dealership"] for r in d["rows"] if r["code"] is None), None),
        })

    month_choices = [{"value": m, "jalali_label": i18n.display_year_month_label(m, lang)} for m in months]

    return templates.TemplateResponse(
        "comparison.html",
        {
            "request": request, "user": user, "months": months, "month_choices": month_choices,
            "year_month": year_month,
            "year_month_jalali_label": i18n.display_year_month_label(year_month, lang) if year_month in months else None,
            "data": data, "trend_rows": trend_rows,
        },
    )


@router.get("/comparison/company-result/new")
def new_company_result_form(request: Request, user=Depends(require_admin)):
    current_jy, current_jm = jalali.current_jalali_year_month()
    return templates.TemplateResponse(
        "company_result_form.html",
        {
            "request": request, "user": user, "questions": SCORE_QUESTION_CODES, "QUESTION_BY_CODE": QUESTION_BY_CODE,
            "month_options": _month_options(), "year_options": _year_options(),
            "default_jalali_year": current_jy, "default_jalali_month": current_jm,
        },
    )


@router.post("/comparison/company-result/new")
async def create_company_result(request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    form = await request.form()

    def _rerender(error: str):
        current_jy, current_jm = jalali.current_jalali_year_month()
        return templates.TemplateResponse(
            "company_result_form.html",
            {
                "request": request, "user": user, "questions": SCORE_QUESTION_CODES, "QUESTION_BY_CODE": QUESTION_BY_CODE,
                "month_options": _month_options(), "year_options": _year_options(),
                "default_jalali_year": current_jy, "default_jalali_month": current_jm,
                "error": error,
            },
            status_code=400,
        )

    try:
        jalali_year = int(form["jalali_year"])
        jalali_month = int(form["jalali_month"])
        year_month = jalali.jalali_month_to_gregorian_year_month(jalali_year, jalali_month)
    except (KeyError, ValueError) as exc:
        return _rerender(str(exc) or "ماه شمسی نامعتبر است.")

    csi = form.get("csi")
    csat = form.get("csat")
    per_question = {
        code: float(form.get(f"score_{code}"))
        for code in SCORE_QUESTION_CODES if form.get(f"score_{code}")
    }
    analytics.upsert_monthly_company_result(
        db, year_month,
        float(csi) if csi else None, float(csat) if csat else None,
        per_question, user.id,
    )
    return RedirectResponse(f"/comparison?year_month={year_month}", status_code=303)
