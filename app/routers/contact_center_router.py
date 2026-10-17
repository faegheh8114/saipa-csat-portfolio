"""Customer Satisfaction Contact Center — proactive daily-contact queue built
from the company's ALT admission report, distinct from the reactive
complaint/follow-up center (/followups). See app/alt_importer.py and the
ContactRecord/AltAdmission models for the architecture notes."""
import datetime as dt

from fastapi import APIRouter, Request, Depends, UploadFile, File, Form
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import select

from ..database import get_db
from .. import models
from ..auth import require_user, require_admin
from .. import alt_importer
from ..question_bank import (
    DISSATISFACTION_REASONS,
    CONTACT_SATISFIED, CONTACT_DISSATISFIED, CONTACT_NEEDS_FOLLOWUP, CONTACT_NO_ANSWER,
    CONTACT_COMPLETED, CONTACT_STATUSES,
    OFFICIAL_QUESTIONS, SCORE_0_10, CHOICE, YES_NO, DATETIME, LOW_SCORE_THRESHOLD,
)
from ..templates_env import templates

router = APIRouter(prefix="/contact-center")

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15MB, matches the official Excel import limit

# The agent picks one explicit outcome per call — no score threshold infers
# it for them. Values map onto the existing CONTACT_STATUSES constants
# rather than introducing a parallel enum.
CALL_RESULT_STATUS = {
    "satisfied": CONTACT_SATISFIED,
    "problem_solved": CONTACT_COMPLETED,
    "needs_followup": CONTACT_NEEDS_FOLLOWUP,
    "dissatisfied": CONTACT_DISSATISFIED,
    "no_answer": CONTACT_NO_ANSWER,
}


# ---------------- ALT import (admin only) ----------------

@router.get("/import")
def alt_import_page(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse("alt_import_upload.html", {"request": request, "user": user})


@router.post("/import")
async def alt_upload(request: Request, file: UploadFile = File(...), user=Depends(require_admin)):
    if not (file.filename or "").lower().endswith((".xlsx", ".xls")):
        return templates.TemplateResponse(
            "alt_import_upload.html",
            {"request": request, "user": user, "error": "فقط فایل اکسل (xlsx یا xls) قابل قبول است."},
            status_code=400,
        )
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        return templates.TemplateResponse(
            "alt_import_upload.html",
            {"request": request, "user": user, "error": "حجم فایل بیش از حد مجاز (۱۵ مگابایت) است."},
            status_code=400,
        )
    import_id = alt_importer.save_upload(content)
    try:
        alt_importer.load_dataframe(import_id)
    except alt_importer.InvalidExcelFile:
        return templates.TemplateResponse(
            "alt_import_upload.html",
            {"request": request, "user": user, "error": "فایل قابل خواندن نیست یا فرمت آن نامعتبر است. فایل اکسل معتبر بارگذاری کنید."},
            status_code=400,
        )
    return RedirectResponse(f"/contact-center/import/preview/{import_id}", status_code=303)


@router.get("/import/preview/{import_id}")
def alt_preview(import_id: str, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    df = alt_importer.load_dataframe(import_id)
    mapping = alt_importer.suggest_mapping(df)
    validation = alt_importer.validate(db, df, mapping)
    return templates.TemplateResponse(
        "alt_import_preview.html",
        {
            "request": request, "user": user, "import_id": import_id,
            "columns": list(df.columns), "mapping": mapping, "validation": validation,
            "preview_rows": df.head(10).to_dict("records"),
            "mappable_fields": alt_importer.MAPPABLE_FIELDS,
        },
    )


@router.post("/import/preview/{import_id}")
async def alt_revalidate(import_id: str, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    form = await request.form()
    df = alt_importer.load_dataframe(import_id)
    mapping = {col: form.get(f"map_{i}", "") for i, col in enumerate(df.columns)}
    validation = alt_importer.validate(db, df, mapping)
    return templates.TemplateResponse(
        "alt_import_preview.html",
        {
            "request": request, "user": user, "import_id": import_id,
            "columns": list(df.columns), "mapping": mapping, "validation": validation,
            "preview_rows": df.head(10).to_dict("records"),
            "mappable_fields": alt_importer.MAPPABLE_FIELDS,
        },
    )


@router.post("/import/commit/{import_id}")
async def alt_commit(import_id: str, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    form = await request.form()
    df = alt_importer.load_dataframe(import_id)
    mapping = {col: form.get(f"map_{i}", "") for i, col in enumerate(df.columns)}
    validation = alt_importer.validate(db, df, mapping)
    if not validation["can_commit"]:
        return RedirectResponse(f"/contact-center/import/preview/{import_id}", status_code=303)

    dealership = db.execute(select(models.Dealership)).scalars().first()
    result = alt_importer.commit_import(db, df, mapping, dealership.id, user.id)
    return templates.TemplateResponse("alt_import_result.html", {"request": request, "user": user, "result": result})


# ---------------- Contact queue ----------------

def _scope_to_role(query, user):
    """Admin sees every record; staff ('Call Center Employee') sees only
    records assigned to them or still unassigned (their pickup pool) —
    matches the spec's Admin='view all queues' vs staff='view assigned queue'."""
    if user.role != "admin":
        query = query.where(
            (models.ContactRecord.assigned_staff_id == user.id) | (models.ContactRecord.assigned_staff_id.is_(None))
        )
    return query


@router.get("")
def contact_queue(request: Request, status: str = "", db: Session = Depends(get_db), user=Depends(require_user)):
    query = (
        select(models.ContactRecord)
        .join(models.AltAdmission)
        .options(
            joinedload(models.ContactRecord.customer),
            joinedload(models.ContactRecord.admission),
            joinedload(models.ContactRecord.assigned_staff),
        )
        .order_by(models.ContactRecord.created_at.desc())
    )
    query = _scope_to_role(query, user)
    if status:
        query = query.where(models.ContactRecord.status == status)
    records = db.execute(query).unique().scalars().all()

    return templates.TemplateResponse(
        "contact_queue.html",
        {
            "request": request, "user": user, "records": records,
            "statuses": CONTACT_STATUSES, "status_filter": status,
        },
    )


def _get_scoped_record(db: Session, contact_id: int, user) -> models.ContactRecord | None:
    query = select(models.ContactRecord).where(models.ContactRecord.id == contact_id)
    query = _scope_to_role(query, user)
    return db.execute(query).scalars().first()


def _staff_options(db: Session):
    return db.execute(select(models.User).where(models.User.is_active.is_(True))).scalars().all()


# The Contact Center's daily-contact call asks exactly the company's official
# Q1-Q7 (question_bank.OFFICIAL_QUESTIONS[:7]) — never Q8 onward, and never a
# separate, invented question set. Wording/options/types come from there,
# not duplicated here.
DAILY_CONTACT_QUESTIONS = OFFICIAL_QUESTIONS[:7]


def _contact_detail_context(request: Request, db: Session, user, contact, error: str | None = None) -> dict:
    # Read back whatever was already answered, for both the pre-filled form
    # and a plain read-only summary — keyed by question_code, same pattern
    # survey_detail.html already uses for the official Q1-Q18 survey.
    saved_answers = {a.question_code: a for a in contact.linked_survey.answers} if contact.linked_survey_id else {}
    # linked_survey_id is now set for EVERY connecting call (it's where
    # Q1-Q7 are stored), not just the dissatisfied/needs_followup ones — so
    # it is no longer a valid proxy for "an InternalFollowUp exists here".
    # The "Internal Follow-up" section/actions must only show when one
    # actually does.
    has_internal_followup = contact.linked_survey_id is not None and db.execute(
        select(models.InternalFollowUp.id).where(models.InternalFollowUp.survey_id == contact.linked_survey_id)
    ).first() is not None
    return {
        "request": request, "user": user, "contact": contact,
        "reasons": DISSATISFACTION_REASONS, "statuses": CONTACT_STATUSES,
        "staff_options": _staff_options(db), "today": dt.date.today().isoformat(),
        "daily_questions": DAILY_CONTACT_QUESTIONS,
        "SCORE_0_10": SCORE_0_10, "CHOICE": CHOICE, "YES_NO": YES_NO, "DATETIME": DATETIME,
        "saved_answers": saved_answers, "has_internal_followup": has_internal_followup,
        "error": error,
    }


def _upsert_survey_answer(
    db: Session, survey_id: int, question_code: str, *,
    value_numeric: float | None = None, value_text: str | None = None,
    value_bool: bool | None = None, value_datetime: dt.datetime | None = None,
) -> "models.SurveyAnswer":
    """Get-or-create the (survey_id, question_code) answer row and set it to
    exactly the given values. Always sets all four value_* columns (clearing
    whichever don't apply to this answer) so re-submitting an edited answer
    never leaves a stale value from a previous answer behind, and the
    (survey_id, question_code) unique constraint guarantees at most one row
    per question per survey — no duplicates on repeated edits."""
    answer = db.execute(
        select(models.SurveyAnswer).where(
            models.SurveyAnswer.survey_id == survey_id,
            models.SurveyAnswer.question_code == question_code,
        )
    ).scalars().first()
    if answer is None:
        answer = models.SurveyAnswer(survey_id=survey_id, question_code=question_code)
        db.add(answer)
    answer.value_numeric = value_numeric
    answer.value_text = value_text
    answer.value_bool = value_bool
    answer.value_datetime = value_datetime
    return answer


def _reject(request: Request, db: Session, user, contact, error: str):
    """Re-render the call form with an error, applying nothing — the reject-
    not-guess convention already used for the official Excel import."""
    return templates.TemplateResponse(
        "contact_record_detail.html", _contact_detail_context(request, db, user, contact, error=error),
        status_code=400,
    )


@router.get("/{contact_id}")
def contact_detail(contact_id: int, request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    contact = _get_scoped_record(db, contact_id, user)
    if contact is None:
        return templates.TemplateResponse(
            "contact_forbidden.html", {"request": request, "user": user}, status_code=403,
        )
    return templates.TemplateResponse(
        "contact_record_detail.html", _contact_detail_context(request, db, user, contact),
    )


@router.post("/{contact_id}/assign")
def assign_contact(
    contact_id: int, assigned_staff_id: str = Form(""),
    db: Session = Depends(get_db), user=Depends(require_admin),
):
    contact = db.get(models.ContactRecord, contact_id)
    contact.assigned_staff_id = int(assigned_staff_id) if assigned_staff_id else None
    contact.updated_by = user.id
    db.commit()
    return RedirectResponse(f"/contact-center/{contact_id}", status_code=303)


@router.post("/{contact_id}/status")
def set_contact_status(
    contact_id: int, status: str = Form(...),
    db: Session = Depends(get_db), user=Depends(require_user),
):
    contact = _get_scoped_record(db, contact_id, user)
    if contact is None or status not in CONTACT_STATUSES:
        return RedirectResponse("/contact-center", status_code=303)
    contact.status = status
    contact.updated_by = user.id
    db.commit()
    return RedirectResponse(f"/contact-center/{contact_id}", status_code=303)


def _parse_official_answer(q, raw: str):
    """Parses one Q1-Q7 form value per its official qtype (question_bank.py),
    mirroring survey_router.create_survey's reject-not-clamp conventions
    exactly, so the daily-contact call and the official Q1-Q18 wizard treat
    the same qtypes identically. Returns kwargs for _upsert_survey_answer,
    or raises ValueError with a Persian message on anything invalid."""
    if q.qtype == SCORE_0_10:
        try:
            val = float(raw)
        except ValueError:
            raise ValueError(f"مقدار سؤال {q.code} نامعتبر است.")
        if not (0.0 <= val <= 10.0):
            raise ValueError(f"مقدار سؤال {q.code} باید بین ۰ تا ۱۰ باشد.")
        return {"value_numeric": val}
    if q.qtype == CHOICE:
        if raw not in q.options:
            raise ValueError(f"پاسخ سؤال {q.code} نامعتبر است.")
        return {"value_text": raw}
    if q.qtype == YES_NO:
        if raw not in ("yes", "no"):
            raise ValueError(f"پاسخ سؤال {q.code} نامعتبر است.")
        return {"value_bool": raw == "yes"}
    if q.qtype == DATETIME:
        try:
            return {"value_datetime": dt.datetime.fromisoformat(raw)}
        except ValueError:
            raise ValueError(f"تاریخ/ساعت سؤال {q.code} نامعتبر است.")
    raise ValueError(f"نوع سؤال {q.code} پشتیبانی نمی‌شود.")


@router.post("/{contact_id}/contact")
async def record_contact(contact_id: int, request: Request, db: Session = Depends(get_db), user=Depends(require_user)):
    contact = _get_scoped_record(db, contact_id, user)
    if contact is None:
        return templates.TemplateResponse(
            "contact_forbidden.html", {"request": request, "user": user}, status_code=403,
        )
    form = await request.form()

    call_result = form.get("call_result")
    if call_result not in CALL_RESULT_STATUS:
        return _reject(request, db, user, contact, "نتیجه تماس را انتخاب کنید.")

    is_no_answer = call_result == "no_answer"

    # The official Q1-Q7 (question_bank.OFFICIAL_QUESTIONS[:7]) are answered
    # for every call that actually connects — a "no answer" call skips them
    # entirely, matching the pre-existing no_answer shortcut. Required, same
    # as the official Q1-Q18 wizard requires every non-conditional question.
    parsed_answers: dict[str, dict] = {}
    if not is_no_answer:
        for q in DAILY_CONTACT_QUESTIONS:
            raw = form.get(f"q_{q.code}")
            if raw is None or raw == "":
                return _reject(request, db, user, contact, "لطفاً به تمام سوالات پاسخ دهید.")
            try:
                parsed_answers[q.code] = _parse_official_answer(q, raw)
            except ValueError as exc:
                return _reject(request, db, user, contact, str(exc))

    # "Does this call need follow-up?" — an operational flag, independent of
    # the official questionnaire (official Q7 asks about spare parts, not
    # follow-up). Persisted whenever answered "yes", regardless of
    # call_result; explicitly cleared when answered "no" so an earlier
    # explanation never survives as a stale value.
    followup_requested: bool | None = None
    followup_explanation: str | None = None
    if not is_no_answer:
        followup_raw = form.get("followup_needed")
        if followup_raw not in ("بله", "خیر"):
            return _reject(request, db, user, contact, "لطفاً مشخص کنید که آیا موضوعی نیاز به پیگیری دارد یا خیر.")
        followup_requested = followup_raw == "بله"
        followup_explanation = form.get("followup_explanation") or None if followup_requested else None
        if followup_requested and not followup_explanation:
            return _reject(request, db, user, contact, "در صورت نیاز به پیگیری، ذکر توضیح کوتاه الزامی است.")

    # "Dissatisfied" and "Needs follow-up" both escalate into the existing
    # InternalFollowUp/CorrectiveAction pipeline — reused, not duplicated.
    # Only "dissatisfied" asks for a categorized reason (question_bank.
    # DISSATISFACTION_REASONS); "needs_followup" has no such category in the
    # short form, so it relies on the follow-up flag's own explanation instead.
    reason: str | None = None
    explanation: str | None = None
    if call_result == "dissatisfied":
        reason = form.get("main_dissatisfaction_reason") or None
        explanation = form.get("dissatisfaction_explanation") or None
        if not reason or not explanation:
            return _reject(request, db, user, contact, "در صورت نارضایتی مشتری، انتخاب علت اصلی و ثبت توضیح الزامی است.")
    elif call_result == "needs_followup":
        explanation = followup_explanation
        if not explanation:
            return _reject(request, db, user, contact, "در صورت نیاز به پیگیری، ذکر توضیح کوتاه الزامی است.")

    contact.contact_attempts += 1
    contact.contact_date = dt.date.today()
    contact.contact_employee_id = user.id
    if contact.assigned_staff_id is None:
        contact.assigned_staff_id = user.id  # whoever makes the call owns the record from here
    contact.updated_by = user.id
    contact.status = CALL_RESULT_STATUS[call_result]
    contact.followup_requested = followup_requested
    contact.followup_explanation = followup_explanation

    contact_date = contact.contact_date  # captured now: a mid-transaction
    # rollback below would expire the ORM object and this attribute would
    # otherwise read back stale (its pre-request value) afterwards.

    survey = None
    if not is_no_answer:
        # Every connecting call stores the official Q1-Q7 in a real
        # Survey(source="daily_contact")/SurveyAnswer pair — not just the
        # dissatisfied/needs_followup outcomes. Check-before-insert (same
        # convention as survey_router.create_survey) rather than
        # insert-and-catch: a same-customer/same-day daily_contact Survey
        # can legitimately already exist (a re-call, or two admissions
        # closed the same day), and catching the IntegrityError here would
        # require a db.rollback() that discards every other field just set
        # on `contact` above in this same transaction.
        if contact.linked_survey_id is not None:
            survey = contact.linked_survey
        else:
            survey = db.execute(
                select(models.Survey).where(
                    models.Survey.customer_id == contact.customer_id,
                    models.Survey.survey_date == contact_date,
                    models.Survey.source == "daily_contact",
                )
            ).scalars().first()
        if survey is None:
            survey = models.Survey(
                customer_id=contact.customer_id, dealership_id=contact.dealership_id, staff_id=user.id,
                survey_date=contact_date, source="daily_contact",
                created_by=user.id, updated_by=user.id,
            )
            db.add(survey)
            db.flush()
        contact.linked_survey_id = survey.id

        # csi/csat are deliberately left None — every CSI/CSAT query in the
        # app filters on source="direct_call"/"company_import", so a
        # daily_contact Survey is invisible to official reporting by
        # construction; only is_low_score (used to trigger follow-up) is
        # computed, using the exact same rule as the official Q1-Q18 wizard
        # (survey_router.create_survey): any core score below the threshold.
        score_values: dict[str, float] = {}
        for q in DAILY_CONTACT_QUESTIONS:
            kwargs = parsed_answers[q.code]
            _upsert_survey_answer(db, survey.id, q.code, **kwargs)
            if q.qtype == SCORE_0_10:
                score_values[q.code] = kwargs["value_numeric"]
        survey.is_low_score = any(v < LOW_SCORE_THRESHOLD for v in score_values.values()) if score_values else False
        survey.updated_by = user.id

    escalate = call_result in ("dissatisfied", "needs_followup")
    if not escalate:
        contact.main_dissatisfaction_reason = None
        db.commit()
        return RedirectResponse(f"/contact-center/{contact_id}", status_code=303)

    contact.main_dissatisfaction_reason = reason
    db.commit()

    existing_fu = db.execute(
        select(models.InternalFollowUp).where(models.InternalFollowUp.survey_id == survey.id)
    ).scalars().first()
    if existing_fu is None:
        db.add(models.InternalFollowUp(
            survey_id=survey.id, main_reason=reason, customer_explanation=explanation,
            needs_followup=True, created_by=user.id, updated_by=user.id,
        ))
        db.commit()

    # Hands off to the existing, unmodified follow-up form so the employee
    # can review/complete is_actionable, action taken, and a follow-up date.
    return RedirectResponse(f"/surveys/{survey.id}/followup", status_code=303)
