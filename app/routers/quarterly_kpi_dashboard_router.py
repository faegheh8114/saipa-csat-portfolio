"""Read-only quarterly company KPI dashboard.

Purely descriptive: it reads QuarterlyCompanyKPI/QuarterlyCompanyKPIItem
rows created by Phase 1 (app/quarterly_kpi_importer.py) and managed by
Phase 2 (app/routers/quarterly_kpi_router.py) and displays them as-is.
No value here is scaled, normalized, averaged across categories, or
labeled "good"/"bad" — the repository's Data Semantics Audit found no
documented scale, ceiling, or direction for these fields, so this module
never invents one. See that audit for the full reasoning.

Reuses Phase 1's own category order/labels (CATEGORY_KEYS,
CATEGORY_KEY_LABELS) rather than duplicating the 13-category mapping.

This app currently represents a single dealership's data (see the rest of
the project's existing "the one Dealership row" convention in
importer.py/alt_importer.py), so this dashboard does not add a
cross-dealership selector: it simply reads all QuarterlyCompanyKPI rows
that exist. If more than one dealership_code is ever present, that is a
future cross-dealership feature, explicitly out of this phase's scope.
"""
from sqlalchemy.orm import Session, selectinload
from fastapi import APIRouter, Request, Depends
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_user
from .. import quarterly_kpi_importer
from ..templates_env import templates

router = APIRouter(prefix="/quarterly-kpi")


@router.get("/dashboard")
def quarterly_kpi_dashboard(
    request: Request,
    year: int | None = None,
    quarter: int | None = None,
    category: str = "",
    db: Session = Depends(get_db),
    user=Depends(require_user),
):
    # Single query, items eager-loaded (selectinload) to avoid N+1 when
    # building the 13-category table/chart for every historical record.
    history = db.execute(
        select(models.QuarterlyCompanyKPI)
        .options(selectinload(models.QuarterlyCompanyKPI.items))
        .order_by(models.QuarterlyCompanyKPI.year, models.QuarterlyCompanyKPI.quarter)
    ).scalars().all()

    has_any_data = len(history) > 0
    has_multiple_quarters = len(history) >= 2

    # Filter options are exactly the (year, quarter) values actually present
    # — never fabricated. quarter_label is kept per-quarter for display
    # (e.g. "3 -> سه ماهه سوم") since the same quarter number always maps to
    # the same company wording (QUARTER_LABEL_MAP in quarterly_kpi_importer.py).
    available_years = sorted({h.year for h in history})
    quarter_label_by_number = {h.quarter: h.quarter_label for h in history}
    available_quarters = sorted(quarter_label_by_number.items())  # [(quarter, label), ...]

    # First-visit convenience: when no period was explicitly requested, show
    # the most recent REAL quarter on file (history is chronological, so
    # history[-1] is it) rather than an empty selection form. Never applies
    # when the visitor already specified a year/quarter (even a partial,
    # not-yet-matching one) - manual selection always wins.
    if year is None and quarter is None and history:
        latest = history[-1]
        year, quarter = latest.year, latest.quarter

    selection_made = year is not None and quarter is not None
    selected = None
    if selection_made:
        selected = next((h for h in history if h.year == year and h.quarter == quarter), None)

    category_keys = quarterly_kpi_importer.CATEGORY_KEYS
    category_labels = quarterly_kpi_importer.CATEGORY_KEY_LABELS

    # 13-category table rows for the selected quarter, in Phase 1's own
    # canonical order — never reordered by score/priority.
    kpi_rows = []
    score_chart_labels: list[str] = []
    score_chart_values: list[float] = []
    if selected is not None:
        items_by_key = {i.category_key: i for i in selected.items}
        for key in category_keys:
            item = items_by_key.get(key)
            kpi_rows.append({
                "key": key,
                "label": category_labels[key],
                "score": item.score if item else None,
                "average_index": item.average_index if item else None,
                "corrective_action_priority": item.corrective_action_priority if item else None,
            })
            # NULL scores are omitted from the chart entirely rather than
            # plotted as a 0-height bar (see module docstring / Phase 3 audit:
            # NULL must never be displayed as, or confused with, zero).
            if item is not None and item.score is not None:
                score_chart_labels.append(category_labels[key])
                score_chart_values.append(item.score)

    # Quarterly history table — every real record, chronological, never
    # fabricating a missing quarter in between.
    history_rows = [
        {
            "year": h.year, "quarter": h.quarter, "quarter_label": h.quarter_label,
            "overall_score": h.overall_score, "rank": h.rank, "sample_size": h.sample_size,
        }
        for h in history
    ]

    # Raw overall_score trend — only meaningful with >=2 real quarters, and
    # a quarter whose overall_score is itself NULL is omitted from the
    # trend line rather than turned into a 0-height point.
    overall_trend_labels: list[str] = []
    overall_trend_values: list[float] = []
    if has_multiple_quarters:
        for h in history:
            if h.overall_score is not None:
                overall_trend_labels.append(h.quarter_label)
                overall_trend_values.append(h.overall_score)

    # Selected-KPI raw score trend, same category across every quarter that
    # has a non-NULL score for it — never zero-filled, never normalized.
    selected_category = category if category in category_keys else ""
    category_trend_labels: list[str] = []
    category_trend_values: list[float] = []
    if has_multiple_quarters and selected_category:
        for h in history:
            item = next((i for i in h.items if i.category_key == selected_category), None)
            if item is not None and item.score is not None:
                category_trend_labels.append(h.quarter_label)
                category_trend_values.append(item.score)
    category_trend_insufficient = bool(
        has_multiple_quarters and selected_category and len(category_trend_values) < 2
    )

    return templates.TemplateResponse(
        "quarterly_kpi_dashboard.html",
        {
            "request": request, "user": user,
            "has_any_data": has_any_data,
            "has_multiple_quarters": has_multiple_quarters,
            "available_years": available_years,
            "available_quarters": available_quarters,
            "selected_year": year, "selected_quarter": quarter,
            "selection_made": selection_made,
            "selected": selected,
            "kpi_rows": kpi_rows,
            "score_chart_labels": score_chart_labels,
            "score_chart_values": score_chart_values,
            "history_rows": history_rows,
            "overall_trend_labels": overall_trend_labels,
            "overall_trend_values": overall_trend_values,
            "category_keys": category_keys,
            "category_labels": category_labels,
            "selected_category": selected_category,
            "category_trend_labels": category_trend_labels,
            "category_trend_values": category_trend_values,
            "category_trend_insufficient": category_trend_insufficient,
        },
    )
