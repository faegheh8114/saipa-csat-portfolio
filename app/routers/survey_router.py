import datetime as dt

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..database import get_db
from .. import models
from ..auth import require_user
from ..analytics import compute_csi_csat
from ..question_bank import (
    OFFICIAL_QUESTIONS, QUESTION_BY_CODE, SCORE_0_10, TEXT, CHOICE, YES_NO, DATETIME,
    LOW_SCORE_THRESHOLD, DISSATISFACTION_REASONS, CORRECTIVE_ACTION_TYPES, FOLLOWUP_RESULT_STATUSES,
    QUESTION_TO_REASON,
)
from ..templates_env import templates

router = APIRouter(prefix="/surveys")


@router.get("/new")
def new_survey(request: Request, customer_id: int, db: Session = Depends(get_db), user=Depends(require_user)):
    customer = db.get(models.Customer, customer_id)
    return templates.TemplateResponse(
        "survey_wizard.html",
        {
            "request": request, "customer": customer, "user": user,
            "questions": OFFICIAL_QUESTIONS,
            "SCORE_0_10": SCORE_0_10, "TEXT": TEXT, "CHOICE": CHOICE, "YES_NO": YES_NO, "DATETIME": DATETIME,
            "today": dt.date.today().isoformat(),
        },
    )


def _parse_bool(v: str | None) -> bool | None:
    if v is None or v == "":
        return None
    return v == "yes"


@router.post("/new")
async def create_survey(request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    form = await request.form()
    customer_id = int(form["customer_id"])
    survey_date_raw = form.get("survey_date") or dt.date.today().isoformat()
    survey_date = dt.date.fromisoformat(survey_date_raw)

    dealership = db.execute(select(models.Dealership)).scalars().first()

    # Check-before-insert rather than relying on the DB unique constraint to
    # raise at flush time: a double form submit (slow network, double-click)
    # must send the staff member to the existing record, never a raw 500.
    existing = db.execute(
        select(models.Survey).where(
            models.Survey.customer_id == customer_id,
            models.Survey.survey_date == survey_date,
            models.Survey.source == "direct_call",
        )
    ).scalars().first()
    if existing:
        return RedirectResponse(f"/surveys/{existing.id}?duplicate=1", status_code=303)

    survey = models.Survey(
        customer_id=customer_id,
        dealership_id=dealership.id,
        staff_id=user.id,
        survey_date=survey_date,
        source="direct_call",
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(survey)
    db.flush()

    score_values: dict[str, float] = {}

    for q in OFFICIAL_QUESTIONS:
        field = f"q_{q.code}"
        raw = form.get(field)

        if q.conditional_on:
            parent_raw = form.get(f"q_{q.conditional_on}")
            parent_val = _parse_bool(parent_raw)
            if parent_val is not True:
                continue  # skip storing conditional answers when not applicable

        if raw is None or raw == "":
            continue

        answer = models.SurveyAnswer(survey_id=survey.id, question_code=q.code)
        if q.qtype == SCORE_0_10:
            try:
                val = float(raw)
            except ValueError:
                continue
            if not (0.0 <= val <= 10.0):
                # Reject rather than clamp: an out-of-range score (only reachable
                # via a raw POST, since the wizard UI only offers 0-10) must never
                # be silently coerced into a valid-looking value.
                continue
            answer.value_numeric = val
            score_values[q.code] = val
        elif q.qtype == YES_NO:
            answer.value_bool = _parse_bool(raw)
        elif q.qtype == CHOICE:
            answer.value_text = raw
        elif q.qtype == DATETIME:
            try:
                answer.value_datetime = dt.datetime.fromisoformat(raw)
            except ValueError:
                continue
        elif q.qtype == TEXT:
            answer.value_text = raw
        db.add(answer)

    csi, csat = compute_csi_csat(score_values)
    survey.csi = csi
    survey.csat = csat
    survey.is_low_score = any(v < LOW_SCORE_THRESHOLD for v in score_values.values())

    promised_delivery_raw = form.get("promised_delivery")
    if promised_delivery_raw:
        try:
            survey.promised_delivery_datetime = dt.datetime.fromisoformat(promised_delivery_raw)
        except ValueError:
            pass

    # Optional demographic updates captured during the call
    customer = db.get(models.Customer, customer_id)
    for field, attr in (("gender", "gender"), ("age", "age"), ("education", "education"), ("job", "job")):
        val = form.get(field)
        if val:
            setattr(customer, attr, int(val) if attr == "age" and val.isdigit() else val)

    try:
        db.commit()
    except IntegrityError:
        # A survey for this customer/date/source already exists (double
        # submit, or two calls logged the same day) — never crash with a
        # raw 500; send the staff member to the existing record instead.
        db.rollback()
        existing = db.execute(
            select(models.Survey).where(
                models.Survey.customer_id == customer_id,
                models.Survey.survey_date == survey_date,
                models.Survey.source == "direct_call",
            )
        ).scalars().first()
        if existing:
            return RedirectResponse(f"/surveys/{existing.id}?duplicate=1", status_code=303)
        raise
    db.refresh(survey)

    if survey.is_low_score:
        return RedirectResponse(f"/surveys/{survey.id}/followup", status_code=303)
    return RedirectResponse(f"/surveys/{survey.id}", status_code=303)


@router.get("/{survey_id}")
def survey_detail(survey_id: int, request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    survey = db.get(models.Survey, survey_id)
    if survey is None:
        raise HTTPException(status_code=404, detail="نظرسنجی یافت نشد")
    answers = {a.question_code: a for a in survey.answers}
    return templates.TemplateResponse(
        "survey_detail.html",
        {
            "request": request, "survey": survey, "answers": answers, "user": user,
            "questions": OFFICIAL_QUESTIONS, "QUESTION_BY_CODE": QUESTION_BY_CODE,
        },
    )


@router.get("/{survey_id}/followup")
def followup_form(survey_id: int, request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    survey = db.get(models.Survey, survey_id)
    if survey is None:
        raise HTTPException(status_code=404, detail="نظرسنجی یافت نشد")
    scores = {a.question_code: a.value_numeric for a in survey.answers if a.value_numeric is not None}
    low_questions = [
        {"code": c, "label": QUESTION_BY_CODE[c].short_label, "value": v}
        for c, v in scores.items() if v < LOW_SCORE_THRESHOLD
    ]
    # A daily-contact-originated survey (see contact_center_router.py) has no
    # official answers at all, so low_questions is always empty for it — the
    # InternalFollowUp row already created for it (with a real main_reason)
    # is the only source of a sensible default, hence the "existing" prefill
    # below rather than relying solely on the low-score suggestion.
    suggested_reason = None
    if low_questions:
        worst = min(low_questions, key=lambda x: x["value"])
        suggested_reason = QUESTION_TO_REASON.get(worst["code"])

    existing = survey.internal_followup

    return templates.TemplateResponse(
        "internal_followup_form.html",
        {
            "request": request, "survey": survey, "low_questions": low_questions, "user": user,
            "reasons": DISSATISFACTION_REASONS, "action_types": CORRECTIVE_ACTION_TYPES,
            "result_statuses": FOLLOWUP_RESULT_STATUSES,
            "suggested_reason": existing.main_reason if existing else suggested_reason,
            "existing": existing,
            "today": dt.date.today().isoformat(),
        },
    )


@router.post("/{survey_id}/followup")
async def save_followup(survey_id: int, request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    form = await request.form()
    existing = db.execute(
        select(models.InternalFollowUp).where(models.InternalFollowUp.survey_id == survey_id)
    ).scalars().first()
    fu = existing or models.InternalFollowUp(survey_id=survey_id, created_by=user.id)

    fu.main_reason = form.get("main_reason") or None
    fu.customer_explanation = form.get("customer_explanation") or None
    fu.is_actionable = _parse_bool(form.get("is_actionable"))
    fu.action_taken_type = form.get("action_taken_type") or None
    fu.action_description = form.get("action_description") or None
    fu.needs_followup = _parse_bool(form.get("needs_followup"))
    followup_date = form.get("followup_date")
    fu.followup_date = dt.date.fromisoformat(followup_date) if followup_date else None
    fu.followup_result = form.get("followup_result") or None
    followup_score = form.get("followup_score")
    fu.followup_score = float(followup_score) if followup_score else None
    fu.updated_by = user.id

    if not existing:
        db.add(fu)
    db.commit()

    # A daily-contact-originated survey (see contact_center_router.py) has no
    # official Q1-Q18 answers to show on /surveys/{id} — send the user back
    # to the contact record that spawned this follow-up instead. Every other
    # source (direct_call, company_import) keeps its existing behavior.
    survey = db.get(models.Survey, survey_id)
    if survey.source == "daily_contact":
        contact = db.execute(
            select(models.ContactRecord).where(models.ContactRecord.linked_survey_id == survey_id)
        ).scalars().first()
        if contact:
            return RedirectResponse(f"/contact-center/{contact.id}", status_code=303)
    return RedirectResponse(f"/surveys/{survey_id}", status_code=303)
