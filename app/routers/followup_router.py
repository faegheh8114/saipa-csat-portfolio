import datetime as dt

from fastapi import APIRouter, Request, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_user
from ..templates_env import templates

router = APIRouter(prefix="/followups")

UNRESOLVED = ["حل نشد", "نیازمند اقدام بیشتر", "مشتری پاسخ نداد"]
RESOLVED = "حل شد"


def _rows(db: Session):
    return db.execute(
        select(models.InternalFollowUp)
        .join(models.Survey)
        .options(
            joinedload(models.InternalFollowUp.survey).joinedload(models.Survey.customer),
            joinedload(models.InternalFollowUp.survey).joinedload(models.Survey.staff),
        )
        .order_by(models.InternalFollowUp.followup_date.asc().nulls_last())
    ).unique().scalars().all()


def _untriaged_low_score_surveys(db: Session):
    """Low-score surveys where staff haven't filled in internal follow-up
    data yet — these are exactly the highest-priority "recently dissatisfied"
    cases, so they must show up here even though no InternalFollowUp row
    exists for them (a plain query rooted at InternalFollowUp would miss
    them entirely). Returned as unsaved InternalFollowUp instances purely so
    the existing follow-up-center table template can render them the same
    way — nothing here is added to the session or persisted."""
    surveys = db.execute(
        select(models.Survey)
        .where(models.Survey.is_low_score.is_(True), models.Survey.internal_followup == None)  # noqa: E711 - relationship comparator, not a scalar column
        .options(joinedload(models.Survey.customer), joinedload(models.Survey.staff))
    ).unique().scalars().all()
    placeholders = []
    for s in surveys:
        fu = models.InternalFollowUp(survey_id=s.id)
        fu.survey = s
        placeholders.append(fu)
    return placeholders


@router.get("")
def followup_center(request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    today = dt.date.today()
    all_rows = _rows(db)

    # Only a "حل شد" (resolved) result takes a record off the actionable
    # due/overdue lists — every other status (including "نیازمند اقدام بیشتر",
    # which literally means "needs more action") still means the issue is open,
    # so a passed follow-up date on it must still surface as overdue.
    due_today = [f for f in all_rows if f.needs_followup and f.followup_date == today and f.followup_result != RESOLVED]
    overdue = [f for f in all_rows if f.needs_followup and f.followup_date and f.followup_date < today and f.followup_result != RESOLVED]
    dissatisfied_candidates = [f for f in all_rows if f.survey and f.survey.is_low_score] + _untriaged_low_score_surveys(db)
    recently_dissatisfied = sorted(
        dissatisfied_candidates, key=lambda f: f.survey.survey_date, reverse=True,
    )[:15]
    resolved = [f for f in all_rows if f.followup_result == "حل شد"]
    unresolved = [f for f in all_rows if f.followup_result in UNRESOLVED]

    return templates.TemplateResponse(
        "followup_center.html",
        {
            "request": request, "user": user,
            "due_today": due_today, "overdue": overdue, "recently_dissatisfied": recently_dissatisfied,
            "resolved": resolved, "unresolved": unresolved,
        },
    )
