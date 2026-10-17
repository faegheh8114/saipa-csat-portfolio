"""Idempotent startup seed: dealership, official question bank mirror, demo
users, and enough sample data so the dashboard/analytics are not empty on
first run. Safe to call on every startup — it only inserts what's missing."""
import datetime as dt
import random

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, jalali, i18n
from .auth import hash_password
from .analytics import compute_csi_csat
from .config import DEMO_MODE, DEMO_ADMIN_PASSWORD, DEMO_STAFF_PASSWORD
from .question_bank import OFFICIAL_QUESTIONS, CSI_QUESTION_CODES, DISSATISFACTION_REASONS, \
    CORRECTIVE_ACTION_TYPES, FOLLOWUP_RESULT_STATUSES, QUESTION_TO_REASON
from .quarterly_kpi_importer import CATEGORY_KEYS, CATEGORY_KEY_LABELS, QUARTER_LABEL_MAP

DEMO_CUSTOMER_NAMES = [
    "Ali Mohammadi", "Zahra Ahmadi", "Hossein Rezaei", "Fatemeh Karimi", "Mohammad Hosseini",
    "Maryam Sadeghi", "Reza Mousavi", "Sara Nouri", "Amir Jafari", "Negar Ghasemi",
    "Kazem Sharifi", "Leila Rostami", "Hamid Taheri", "Elham Yazdani", "Behrouz Farhadi",
    "Mina Asadi", "Peyman Kazemi", "Shirin Mahmoudi", "Davoud Maleki", "Azadeh Rahimi",
    "Farhad Amini", "Nasrin Ghorbani", "Yousef Salehi", "Parisa Najafi", "Kamran Dehghani",
]
VEHICLE_MODELS = ["Tiba", "Saina", "Quick", "Shahin", "Pride 131"]


def _rand_score(mean: float, spread: float = 1.5) -> float:
    val = random.gauss(mean, spread)
    return round(max(0, min(10, val)) * 2) / 2  # nearest 0.5


def run_seed(db: Session) -> None:
    # Fail fast, before any database operation: DEMO_MODE must never fall
    # back to the hardcoded admin123/staff123 passwords below. Raising here
    # (rather than silently skipping account creation) avoids a confusing
    # crash deeper in this function, where dozens of demo-data rows below
    # assume admin_user/staff_user are real, non-None rows.
    if DEMO_MODE and (not DEMO_ADMIN_PASSWORD or not DEMO_STAFF_PASSWORD):
        raise RuntimeError(
            "DEMO_MODE is enabled but DEMO_ADMIN_PASSWORD and/or DEMO_STAFF_PASSWORD "
            "are not set. Refusing to start with an insecure default demo account — "
            "set both environment variables before enabling DEMO_MODE."
        )
    admin_password = DEMO_ADMIN_PASSWORD if DEMO_MODE else "admin123"
    staff_password = DEMO_STAFF_PASSWORD if DEMO_MODE else "staff123"

    dealership = db.execute(select(models.Dealership)).scalars().first()
    if not dealership:
        dealership = models.Dealership(name="Saipa Mashayekh DEMO-0001", code="DEMO-0001")
        db.add(dealership)
        db.flush()

    for q in OFFICIAL_QUESTIONS:
        if not db.get(models.OfficialQuestion, q.code):
            db.add(models.OfficialQuestion(
                code=q.code, order=q.order, text=q.text, qtype=q.qtype, short_label=q.short_label,
            ))

    admin = db.execute(select(models.User).where(models.User.username == "admin")).scalars().first()
    if not admin:
        db.add(models.User(
            username="admin", full_name="Dealership Manager", role="admin",
            password_hash=hash_password(admin_password),
        ))
    staff = db.execute(select(models.User).where(models.User.username == "staff1")).scalars().first()
    if not staff:
        db.add(models.User(
            username="staff1", full_name="Contact Specialist", role="staff",
            password_hash=hash_password(staff_password),
        ))
    db.commit()

    existing_customers = db.execute(select(models.Customer)).scalars().first()
    if existing_customers:
        return  # demo survey/company data already seeded

    staff_user = db.execute(select(models.User).where(models.User.username == "staff1")).scalars().first()
    admin_user = db.execute(select(models.User).where(models.User.username == "admin")).scalars().first()
    dealership = db.execute(select(models.Dealership)).scalars().first()

    random.seed(42)
    today = dt.date.today()

    for i, name in enumerate(DEMO_CUSTOMER_NAMES):
        customer = models.Customer(
            full_name=name,
            phone=f"0912{1000000 + i * 37:07d}",
            vehicle_model=random.choice(VEHICLE_MODELS),
            gender=random.choice(["مرد", "زن"]),
            age=random.randint(22, 60),
            education=random.choice(["دیپلم", "کاردانی", "کارشناسی", "کارشناسی ارشد و بالاتر"]),
            job=random.choice(["Employee", "Self-employed", "Homemaker", "Retired"]),
        )
        db.add(customer)
        db.flush()

        n_visits = random.choice([1, 1, 2])
        for v in range(n_visits):
            survey_date = today - dt.timedelta(days=random.randint(1, 110))
            is_bad = random.random() < 0.28
            mean = 4.6 if is_bad else 8.1

            survey = models.Survey(
                customer_id=customer.id, dealership_id=dealership.id, staff_id=staff_user.id,
                survey_date=survey_date, source="direct_call",
                created_by=staff_user.id, updated_by=staff_user.id,
            )
            db.add(survey)
            db.flush()

            score_values = {}
            for code in CSI_QUESTION_CODES:
                if code in ("Q8", "Q10"):
                    continue  # conditional questions, added below only when applicable
                val = _rand_score(mean)
                score_values[code] = val
                db.add(models.SurveyAnswer(survey_id=survey.id, question_code=code, value_numeric=val))

            needed_parts = random.random() < 0.6
            db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q7", value_bool=needed_parts))
            if needed_parts:
                parts_score = _rand_score(mean - 0.5 if is_bad else mean)
                score_values["Q8"] = parts_score
                db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q8", value_numeric=parts_score))

            paid = random.random() < 0.7
            db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q9", value_bool=paid))
            if paid:
                db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q9b", value_text=random.choice(["قطعه", "اجرت", "قطعه و اجرت"])))
                cost_score = _rand_score(mean)
                score_values["Q10"] = cost_score
                db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q10", value_numeric=cost_score))

            db.add(models.SurveyAnswer(
                survey_id=survey.id, question_code="Q2",
                value_text=random.choice(["سرویس دوره‌ای", "ایراد فنی", "صافکاری و نقاشی"]),
            ))
            db.add(models.SurveyAnswer(
                survey_id=survey.id, question_code="Q5",
                value_datetime=dt.datetime.combine(survey_date, dt.time(hour=random.randint(13, 18))),
            ))
            if is_bad and random.random() < 0.5:
                db.add(models.SurveyAnswer(
                    survey_id=survey.id, question_code="Q18",
                    value_text=random.choice([
                        "The vehicle took longer to be delivered than promised.",
                        "The required part was supplied late.",
                        "Not enough explanation was given about the work performed.",
                    ]),
                ))

            csi, csat = compute_csi_csat(score_values)
            survey.csi = csi
            survey.csat = csat
            survey.is_low_score = any(val < 6 for val in score_values.values())

            if survey.is_low_score:
                worst_code = min(score_values, key=score_values.get)
                reason = QUESTION_TO_REASON.get(worst_code, "سایر")
                result_status = random.choice(FOLLOWUP_RESULT_STATUSES)
                fu_date = survey_date + dt.timedelta(days=random.randint(1, 5))
                db.add(models.InternalFollowUp(
                    survey_id=survey.id,
                    main_reason=reason,
                    customer_explanation=f"The customer expressed dissatisfaction regarding {i18n.reason_label(reason, 'en')}.",
                    is_actionable=True,
                    action_taken_type=random.choice(CORRECTIVE_ACTION_TYPES),
                    action_description="Follow-up was handled by the contact specialist.",
                    needs_followup=True,
                    followup_date=fu_date,
                    followup_result=result_status if fu_date < today else None,
                    followup_score=_rand_score(7.0) if result_status == "حل شد" and fu_date < today else None,
                    created_by=staff_user.id, updated_by=staff_user.id,
                ))

    # Company official monthly results for the last 3 months
    for m_back in range(3):
        month_date = today.replace(day=1)
        for _ in range(m_back):
            month_date = (month_date - dt.timedelta(days=1)).replace(day=1)
        ym = month_date.strftime("%Y-%m")
        db.add(models.MonthlyCompanyResult(year_month=ym, question_code=None, csi=8.1, csat=81.0, created_by=admin_user.id))
        company_question_scores = {
            "Q1": 8.1, "Q3": 8.3, "Q4": 7.8, "Q6": 8.0, "Q11": 7.9, "Q12": 8.0,
            "Q13": 8.5, "Q14": 7.6, "Q15": 8.2, "Q16": 8.4, "Q17": 8.0,
        }
        for code, score in company_question_scores.items():
            db.add(models.MonthlyCompanyResult(year_month=ym, question_code=code, score=score, created_by=admin_user.id))

    db.commit()

    # One example corrective action with a measurement history
    lowest_survey = db.execute(select(models.Survey).where(models.Survey.is_low_score.is_(True))).scalars().first()
    if lowest_survey:
        action = models.CorrectiveAction(
            title="Improve Repair-Time Satisfaction",
            problem="Average satisfaction with repair turnaround time is below the target level.",
            evidence="A significant share of dissatisfaction calls were related to repair delays.",
            root_cause=i18n.reason_label("تأخیر در تعمیر", "en"),
            action="Revise admission scheduling and prioritize jobs with a committed delivery time",
            owner="Technical / Service Scheduling Department",
            deadline=today + dt.timedelta(days=10),
            related_question_code="Q4", related_reason="تأخیر در تعمیر",
            kpi_name="Average Repair-Time Satisfaction Score (Q4)",
            baseline_value=6.2, target_value=7.8, status="در حال اجرا",
            created_by=admin_user.id, updated_by=admin_user.id,
        )
        db.add(action)
        db.flush()
        db.add(models.ActionFollowUp(action_id=action.id, measured_date=today - dt.timedelta(days=20), measured_value=6.2, note="Baseline value", created_by=admin_user.id))
        db.add(models.ActionFollowUp(action_id=action.id, measured_date=today - dt.timedelta(days=5), measured_value=7.1, note="Interim measurement", created_by=admin_user.id))
        db.commit()

    _seed_contact_center_demo(db, dealership, admin_user, staff_user, today)
    _seed_quarterly_kpi_demo(db, dealership, admin_user, staff_user, today)


def _seed_contact_center_demo(db, dealership, admin_user, staff_user, today):
    """A handful of ALT admissions + contact records covering each queue
    status, so the new Contact Center pages are not empty on first run.
    Deliberately small and separate from run_seed()'s own idempotency
    check above (guarded here instead) since this can be added without
    touching the direct_call/company_import seed data at all."""
    if db.execute(select(models.AltAdmission)).scalars().first():
        return

    from .question_bank import CONTACT_PENDING, CONTACT_SATISFIED, CONTACT_DISSATISFIED, CONTACT_NO_ANSWER

    demo_rows = [
        # (name, national_code, phone, days_ago_imported, status)
        ("Ramin Karimi", "0011122233", "09121112233", 1, CONTACT_PENDING),
        ("Sepideh Rahmani", "0022233344", "09122223344", 2, CONTACT_SATISFIED),
        ("Vahid Abbasi", "0033344455", "", 3, CONTACT_DISSATISFIED),
        ("Mahsa Taheri", "0044455566", "09124445566", 4, CONTACT_NO_ANSWER),
    ]

    for i, (name, national_code, phone, days_ago, status) in enumerate(demo_rows):
        customer = models.Customer(full_name=name, phone=phone, national_code=national_code)
        db.add(customer)
        db.flush()

        imported_at = dt.datetime.combine(today - dt.timedelta(days=days_ago), dt.time(hour=8))
        admission = models.AltAdmission(
            admission_number=f"DEMO-ALT-{1000 + i}",
            invoice_number=f"DEMO-INV-{2000 + i}",
            invoice_datetime=imported_at - dt.timedelta(hours=2),
            admission_date=(today - dt.timedelta(days=days_ago + 2)),
            vin=f"VINDEMO{1000 + i}",
            national_code=national_code,
            customer_full_name=name,
            cash_payment=1_200_000.0, noncash_payment=0.0, deposit=0.0, discount=0.0,
            customer_id=customer.id, dealership_id=dealership.id,
            imported_at=imported_at, imported_by=admin_user.id,
        )
        db.add(admission)
        db.flush()

        contact = models.ContactRecord(
            admission_id=admission.id, customer_id=customer.id, dealership_id=dealership.id,
            status=status, created_by=admin_user.id, updated_by=admin_user.id,
        )

        if status != CONTACT_PENDING:
            contact.contact_attempts = 1
            contact.contact_date = today - dt.timedelta(days=max(days_ago - 1, 0))
            contact.contact_employee_id = staff_user.id
            contact.assigned_staff_id = staff_user.id

        if status == CONTACT_SATISFIED:
            contact.problem_resolved = True
            contact.quality_score = 9.0
            contact.delivery_time_acceptable = True
            contact.staff_behavior_score = 9.0
            contact.comments = "The customer was satisfied with the service quality."
        elif status == CONTACT_DISSATISFIED:
            contact.problem_resolved = False
            contact.quality_score = 3.0
            contact.delivery_time_acceptable = False
            contact.staff_behavior_score = 7.0
            contact.comments = "The customer was dissatisfied with the delay in vehicle delivery."
            contact.main_dissatisfaction_reason = "تأخیر در تعمیر"

            survey = models.Survey(
                customer_id=customer.id, dealership_id=dealership.id, staff_id=staff_user.id,
                survey_date=contact.contact_date, source="daily_contact", is_low_score=True,
                created_by=staff_user.id, updated_by=staff_user.id,
            )
            db.add(survey)
            db.flush()
            contact.linked_survey_id = survey.id
            db.add(models.InternalFollowUp(
                survey_id=survey.id, main_reason="تأخیر در تعمیر", customer_explanation=contact.comments,
                is_actionable=True, needs_followup=True, followup_date=today + dt.timedelta(days=3),
                created_by=staff_user.id, updated_by=staff_user.id,
            ))

        db.add(contact)

    db.commit()


# ---------------------------------------------------------------------------
# Phase 4 demo data: multi-quarter QuarterlyCompanyKPI + deterministic
# (never randomised) cross-source complaint records, so the cross-source
# analysis page has real, reliable evidence to demonstrate on first run.
# Extends this same idempotent seed mechanism — no separate demo-data system.
# ---------------------------------------------------------------------------

_QUARTER_NUMBER_TO_LABEL = {v: k for k, v in QUARTER_LABEL_MAP.items()}


def _prev_jalali_quarter(jalali_year: int, quarter: int) -> tuple[int, int]:
    if quarter == 1:
        return jalali_year - 1, 4
    return jalali_year, quarter - 1


def _demo_kpi_items(overrides: dict) -> dict:
    """category_key -> {"score", "corrective_action_priority", "average_index"},
    defaulting every one of the 13 categories to None — mirrors Phase 1's
    own "always create all 13 item rows, blank or not" convention rather
    than inventing values for categories this demo doesn't set."""
    items = {key: {"score": None, "corrective_action_priority": None, "average_index": None} for key in CATEGORY_KEYS}
    for key, vals in overrides.items():
        items[key].update(vals)
    return items


def _add_demo_quarterly_kpi(db, dealership, admin_user, year, quarter, *, overall_score, rank, sample_size, items):
    kpi = models.QuarterlyCompanyKPI(
        year=year, quarter=quarter, quarter_label=_QUARTER_NUMBER_TO_LABEL[quarter],
        dealership_code=dealership.code, dealership_name=dealership.name,
        warranty_code="DEMO-0000", production_site="Sample Production Site (Synthetic Demo Data)",
        rank=rank, sample_size=sample_size, status="Active",
        overall_score=overall_score, created_by=admin_user.id,
    )
    db.add(kpi)
    db.flush()
    for key in CATEGORY_KEYS:
        vals = items[key]
        db.add(models.QuarterlyCompanyKPIItem(
            quarterly_kpi_id=kpi.id, category_key=key, category_name=CATEGORY_KEY_LABELS[key],
            score=vals["score"], corrective_action_priority=vals["corrective_action_priority"],
            average_index=vals["average_index"],
        ))
    return kpi


def _add_demo_survey_complaint(db, dealership, staff_user, *, name, phone, survey_date, low_question_code, low_score, reason):
    """One synthetic Survey(source='direct_call') + InternalFollowUp with a
    deliberately low score on `low_question_code` — deterministic, never
    randomised, so the cross-source analysis reliably finds a real
    complaint for `reason` in the given period on every run."""
    customer = models.Customer(full_name=name, phone=phone)
    db.add(customer)
    db.flush()

    survey = models.Survey(
        customer_id=customer.id, dealership_id=dealership.id, staff_id=staff_user.id,
        survey_date=survey_date, source="direct_call",
        created_by=staff_user.id, updated_by=staff_user.id,
    )
    db.add(survey)
    db.flush()

    score_values = {}
    for code in CSI_QUESTION_CODES:
        if code in ("Q8", "Q10"):
            continue
        val = low_score if code == low_question_code else 8.0
        score_values[code] = val
        db.add(models.SurveyAnswer(survey_id=survey.id, question_code=code, value_numeric=val))

    db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q7", value_bool=False))
    if low_question_code == "Q10":
        db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q9", value_bool=True))
        db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q9b", value_text="قطعه و اجرت"))
        score_values["Q10"] = low_score
        db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q10", value_numeric=low_score))
    else:
        db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q9", value_bool=False))

    db.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q2", value_text="ایراد فنی"))
    db.add(models.SurveyAnswer(
        survey_id=survey.id, question_code="Q5",
        value_datetime=dt.datetime.combine(survey_date, dt.time(hour=16)),
    ))

    csi, csat = compute_csi_csat(score_values)
    survey.csi = csi
    survey.csat = csat
    survey.is_low_score = True

    db.add(models.InternalFollowUp(
        survey_id=survey.id, main_reason=reason,
        customer_explanation=f"The customer (synthetic demo data) expressed dissatisfaction regarding “{i18n.reason_label(reason, 'en')}”.",
        is_actionable=True, needs_followup=True, followup_date=survey_date + dt.timedelta(days=3),
        created_by=staff_user.id, updated_by=staff_user.id,
    ))


def _add_demo_alt_complaint(db, dealership, admin_user, staff_user, *, name, national_code, imported_at, reason):
    """One synthetic dissatisfied ALT admission + ContactRecord — same shape
    as _seed_contact_center_demo's own dissatisfied row above, just
    parameterised by period/reason so the analysis has a real, dated
    Contact Center complaint to find."""
    from .question_bank import CONTACT_DISSATISFIED

    customer = models.Customer(full_name=name, phone="", national_code=national_code)
    db.add(customer)
    db.flush()

    admission = models.AltAdmission(
        admission_number=f"DEMO-KPI-{national_code}",
        customer_full_name=name, national_code=national_code,
        cash_payment=0.0, noncash_payment=0.0, deposit=0.0, discount=0.0,
        customer_id=customer.id, dealership_id=dealership.id,
        imported_at=imported_at, imported_by=admin_user.id,
    )
    db.add(admission)
    db.flush()

    contact_date = imported_at.date()
    survey = models.Survey(
        customer_id=customer.id, dealership_id=dealership.id, staff_id=staff_user.id,
        survey_date=contact_date, source="daily_contact", is_low_score=True,
        created_by=staff_user.id, updated_by=staff_user.id,
    )
    db.add(survey)
    db.flush()

    comments = f"The customer (synthetic demo data) was dissatisfied regarding “{i18n.reason_label(reason, 'en')}”."
    contact = models.ContactRecord(
        admission_id=admission.id, customer_id=customer.id, dealership_id=dealership.id,
        status=CONTACT_DISSATISFIED, contact_attempts=1, contact_date=contact_date,
        contact_employee_id=staff_user.id, assigned_staff_id=staff_user.id,
        main_dissatisfaction_reason=reason, linked_survey_id=survey.id, comments=comments,
        created_by=admin_user.id, updated_by=admin_user.id,
    )
    db.add(contact)

    db.add(models.InternalFollowUp(
        survey_id=survey.id, main_reason=reason, customer_explanation=comments,
        is_actionable=True, needs_followup=True, followup_date=contact_date + dt.timedelta(days=3),
        created_by=staff_user.id, updated_by=staff_user.id,
    ))


def _seed_quarterly_kpi_demo(db, dealership, admin_user, staff_user, today):
    """Adds a small, clearly synthetic, multi-quarter QuarterlyCompanyKPI
    dataset plus a handful of deterministic Survey/ALT complaint records, so
    the Phase 4 cross-source analysis page has real evidence on first run:

      - a recurring, 3-source-confirmed issue ("تأخیر در تعمیر": KPI +
        direct-call survey + ALT contact center, across two real quarters)
      - a recurring, 2-source issue ("هزینه": KPI + survey only — no ALT
        complaint added on purpose, for variety)
      - several other mapped categories get a real KPI value but no
        complaint anywhere -> correctly never listed as an "issue" (KPI
        alone is never treated as evidence of a problem — see
        cross_source_analysis.py)
      - "امکانات رفاهی" (facilities) is left blank in every quarter -> a
        genuine, persistent "no KPI value" data-quality gap, never invented.

    Guarded/idempotent exactly like _seed_contact_center_demo above.
    """
    if db.execute(select(models.QuarterlyCompanyKPI)).scalars().first():
        return

    jy_now, jm_now = jalali.current_jalali_year_month()
    q_now = (jm_now - 1) // 3 + 1
    jy_prev, q_prev = _prev_jalali_quarter(jy_now, q_now)
    jy_prev2, q_prev2 = _prev_jalali_quarter(jy_prev, q_prev)

    _add_demo_quarterly_kpi(
        db, dealership, admin_user, jy_prev2, q_prev2,
        overall_score=760.0, rank=340, sample_size=210,
        items=_demo_kpi_items({
            "repair_duration": {"score": 705.0, "corrective_action_priority": 1, "average_index": 700.0},
            "cost_paid": {"score": 690.0, "corrective_action_priority": 1, "average_index": 685.0},
            "service_quality": {"score": 780.0, "corrective_action_priority": 4, "average_index": 775.0},
            "dealership_behavior": {"score": 800.0, "corrective_action_priority": 4, "average_index": 795.0},
        }),
    )
    _add_demo_quarterly_kpi(
        db, dealership, admin_user, jy_prev, q_prev,
        overall_score=730.0, rank=365, sample_size=250,
        items=_demo_kpi_items({
            "admission_process": {"score": 760.0, "corrective_action_priority": 4, "average_index": 755.0},
            "repair_duration": {"score": 660.0, "corrective_action_priority": 1, "average_index": 650.0},
            "cost_paid": {"score": 705.0, "corrective_action_priority": 1, "average_index": 700.0},
            "service_quality": {"score": 775.0, "corrective_action_priority": 4, "average_index": 770.0},
            "dealership_behavior": {"score": 805.0, "corrective_action_priority": 4, "average_index": 800.0},
        }),
    )
    _add_demo_quarterly_kpi(
        db, dealership, admin_user, jy_now, q_now,
        overall_score=705.0, rank=380, sample_size=270,
        items=_demo_kpi_items({
            "admission_process": {"score": 755.0, "corrective_action_priority": 4, "average_index": 750.0},
            "repair_duration": {"score": 615.0, "corrective_action_priority": 1, "average_index": 605.0},
            "cost_paid": {"score": 640.0, "corrective_action_priority": 1, "average_index": 635.0},
            "service_quality": {"score": 770.0, "corrective_action_priority": 4, "average_index": 765.0},
            "dealership_behavior": {"score": 810.0, "corrective_action_priority": 4, "average_index": 805.0},
        }),
    )
    db.commit()

    now_from, now_to = jalali.jalali_quarter_gregorian_range(jy_now, q_now)
    prev_from, prev_to = jalali.jalali_quarter_gregorian_range(jy_prev, q_prev)

    def _mid(date_from, date_to):
        return date_from + (date_to - date_from) // 2

    # تأخیر در تعمیر (Repair Delay): recurring, 3-source (KPI + survey + ALT).
    _add_demo_survey_complaint(
        db, dealership, staff_user,
        name="Demo Customer One (Synthetic)", phone="09130000001",
        survey_date=_mid(now_from, now_to), low_question_code="Q4", low_score=2.5, reason="تأخیر در تعمیر",
    )
    _add_demo_alt_complaint(
        db, dealership, admin_user, staff_user,
        name="Demo Customer Two (Synthetic)", national_code="9990000002",
        imported_at=dt.datetime.combine(_mid(now_from, now_to), dt.time(hour=10)), reason="تأخیر در تعمیر",
    )
    _add_demo_survey_complaint(
        db, dealership, staff_user,
        name="Demo Customer Three (Synthetic)", phone="09130000003",
        survey_date=_mid(prev_from, prev_to), low_question_code="Q4", low_score=3.0, reason="تأخیر در تعمیر",
    )

    # هزینه (Cost): recurring, 2-source (KPI + survey only).
    _add_demo_survey_complaint(
        db, dealership, staff_user,
        name="Demo Customer Four (Synthetic)", phone="09130000004",
        survey_date=_mid(now_from, now_to), low_question_code="Q10", low_score=2.0, reason="هزینه",
    )
    _add_demo_survey_complaint(
        db, dealership, staff_user,
        name="Demo Customer Five (Synthetic)", phone="09130000005",
        survey_date=_mid(prev_from, prev_to), low_question_code="Q10", low_score=3.5, reason="هزینه",
    )

    db.commit()
