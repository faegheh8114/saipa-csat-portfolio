"""Read-only cross-source KPI/CSAT/Contact-Center analysis (Phase 4). Only
ever reads data via app.cross_source_analysis — never writes to the
database. Reuses the existing /actions/new review-and-confirm workflow for
turning a detected issue into a tracked CorrectiveAction (see
quarterly_kpi_dashboard_router.py for the identical year/quarter-selection
pattern this mirrors)."""
from fastapi import APIRouter, Request, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..auth import require_user
from .. import cross_source_analysis as csa
from ..templates_env import templates
from .. import i18n

router = APIRouter(prefix="/analysis")


@router.get("")
def cross_source_analysis_page(
    request: Request,
    year: int | None = None,
    quarter: int | None = None,
    db: Session = Depends(get_db),
    user=Depends(require_user),
):
    lang = i18n.resolve_language(getattr(request.state, "lang", None))
    dealership_code = csa.get_default_dealership_code(db)
    history = csa.get_kpi_history(db, dealership_code) if dealership_code else []

    available_years = sorted({h.year for h in history})
    quarter_label_by_number = {h.quarter: h.quarter_label for h in history}
    available_quarters = sorted(quarter_label_by_number.items())

    # First-visit convenience: when no period was explicitly requested, show
    # the most recent REAL quarter on file (history is chronological, so
    # history[-1] is it) rather than an empty selection form. Never applies
    # when the visitor already specified a year/quarter (even a partial,
    # not-yet-matching one) - manual selection always wins.
    if year is None and quarter is None and history:
        latest = history[-1]
        year, quarter = latest.year, latest.quarter

    selection_made = year is not None and quarter is not None
    result = csa.analyze_period(db, year, quarter, dealership_code, lang=lang) if selection_made else None
    if result is not None and result["has_kpi"]:
        # Built once here (not in the template — this is business logic) so
        # the "تبدیل به اقدام اصلاحی" button can reuse the existing
        # actions_list.html JS pattern unchanged: a hidden dict rendered via
        # |tojson, turned into a /actions/new querystring client-side.
        for issue in result["issues"]:
            issue["suggestion"] = csa.build_suggestion(issue, result["kpi"], lang=lang)

    return templates.TemplateResponse(
        "cross_source_analysis.html",
        {
            "request": request, "user": user,
            "has_any_data": len(history) > 0,
            "available_years": available_years,
            "available_quarters": available_quarters,
            "selected_year": year, "selected_quarter": quarter,
            "selection_made": selection_made,
            "result": result,
            "kpi_trigger_limitation_note": csa.kpi_trigger_limitation_note(lang),
        },
    )
