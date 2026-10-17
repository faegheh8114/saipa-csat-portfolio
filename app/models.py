import datetime as dt
from sqlalchemy import (
    String, Integer, Float, Boolean, DateTime, Date, ForeignKey, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def now():
    return dt.datetime.utcnow()


class Dealership(Base):
    __tablename__ = "dealerships"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="سایپا مشایخ کد DEMO-0001")
    code: Mapped[str] = mapped_column(String(50), default="DEMO-0001")

    surveys: Mapped[list["Survey"]] = relationship(back_populates="dealership")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(150))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="staff")  # admin | staff
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(30), index=True)
    national_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    vehicle_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vehicle_plate: Mapped[str | None] = mapped_column(String(30), nullable=True)

    gender: Mapped[str | None] = mapped_column(String(10), nullable=True)  # مرد/زن
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    education: Mapped[str | None] = mapped_column(String(50), nullable=True)
    job: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)

    surveys: Mapped[list["Survey"]] = relationship(back_populates="customer")


class OfficialQuestion(Base):
    """Mirrors app.question_bank.OFFICIAL_QUESTIONS for FK integrity / auditability."""
    __tablename__ = "official_questions"

    code: Mapped[str] = mapped_column(String(10), primary_key=True)
    order: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    qtype: Mapped[str] = mapped_column(String(20))
    short_label: Mapped[str] = mapped_column(String(100))


class Survey(Base):
    __tablename__ = "surveys"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    dealership_id: Mapped[int] = mapped_column(ForeignKey("dealerships.id"))
    staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    survey_date: Mapped[dt.date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20), default="direct_call")  # direct_call | company_import

    # INTERNAL operational data (not an official survey question): the delivery
    # time promised to the customer at vehicle acceptance. Q5 (SurveyAnswer,
    # question_code="Q5") holds the *actual* delivery time the customer reported
    # officially — this field exists only to enable delay/on-time-rate analysis
    # and is always optional; it is never inferred or backfilled for past surveys.
    promised_delivery_datetime: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    csi: Mapped[float | None] = mapped_column(Float, nullable=True)
    csat: Mapped[float | None] = mapped_column(Float, nullable=True)

    is_low_score: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    customer: Mapped["Customer"] = relationship(back_populates="surveys")
    dealership: Mapped["Dealership"] = relationship(back_populates="surveys")
    staff: Mapped["User | None"] = relationship(foreign_keys=[staff_id])
    answers: Mapped[list["SurveyAnswer"]] = relationship(back_populates="survey", cascade="all, delete-orphan")
    internal_followup: Mapped["InternalFollowUp | None"] = relationship(
        back_populates="survey", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("customer_id", "survey_date", "source", name="uq_survey_customer_date_source"),)


class SurveyAnswer(Base):
    __tablename__ = "survey_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id"))
    question_code: Mapped[str] = mapped_column(ForeignKey("official_questions.code"))

    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)   # 0-10 scores
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)         # choice / free text
    value_bool: Mapped[bool | None] = mapped_column(Boolean, nullable=True)     # yes/no
    value_datetime: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)  # Q5

    survey: Mapped["Survey"] = relationship(back_populates="answers")

    __table_args__ = (UniqueConstraint("survey_id", "question_code", name="uq_answer_survey_question"),)


class InternalFollowUp(Base):
    """Internal dealership data captured when a survey triggers a low-score flow.
    Kept strictly separate from official SurveyAnswer records."""
    __tablename__ = "internal_followups"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id"), unique=True)

    main_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    customer_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_actionable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    action_taken_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    action_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    needs_followup: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    followup_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    followup_result: Mapped[str | None] = mapped_column(String(30), nullable=True)
    followup_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    survey: Mapped["Survey"] = relationship(back_populates="internal_followup")


class CorrectiveAction(Base):
    __tablename__ = "corrective_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    problem: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    root_cause: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(String(150))
    deadline: Mapped[dt.date | None] = mapped_column(Date, nullable=True)

    related_question_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    related_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)

    kpi_name: Mapped[str] = mapped_column(String(150))
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[str] = mapped_column(String(20), default="در حال بررسی")
    # در حال بررسی | در حال اجرا | تکمیل شده | لغو شده

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    results: Mapped[list["ActionFollowUp"]] = relationship(back_populates="action", cascade="all, delete-orphan")


class ActionFollowUp(Base):
    __tablename__ = "action_followups"

    id: Mapped[int] = mapped_column(primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("corrective_actions.id"))
    measured_date: Mapped[dt.date] = mapped_column(Date, default=dt.date.today)
    measured_value: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)

    action: Mapped["CorrectiveAction"] = relationship(back_populates="results")


class MonthlyCompanyResult(Base):
    """Official company-provided monthly results, entered/imported by management."""
    __tablename__ = "monthly_company_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    year_month: Mapped[str] = mapped_column(String(7), index=True)  # "1404-05"
    csi: Mapped[float | None] = mapped_column(Float, nullable=True)
    csat: Mapped[float | None] = mapped_column(Float, nullable=True)
    question_code: Mapped[str | None] = mapped_column(String(10), nullable=True)  # null = overall row
    score: Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("year_month", "question_code", name="uq_company_result_month_question"),
    )


class AltAdmission(Base):
    """One row per completed service admission from the company's daily ALT
    Excel report. Purely a raw-import audit record — the operational queue
    lives in ContactRecord. admission_number is the company's own business
    identifier and is the sole dedup key (the same admission can legitimately
    reappear in a later day's ALT file)."""
    __tablename__ = "alt_admissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    admission_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    invoice_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    invoice_datetime: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    admission_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    vin: Mapped[str | None] = mapped_column(String(50), nullable=True)
    national_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    customer_full_name: Mapped[str] = mapped_column(String(150))
    cash_payment: Mapped[float | None] = mapped_column(Float, nullable=True)
    noncash_payment: Mapped[float | None] = mapped_column(Float, nullable=True)
    deposit: Mapped[float | None] = mapped_column(Float, nullable=True)
    discount: Mapped[float | None] = mapped_column(Float, nullable=True)

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    dealership_id: Mapped[int] = mapped_column(ForeignKey("dealerships.id"))

    imported_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    imported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    customer: Mapped["Customer"] = relationship()
    contact_record: Mapped["ContactRecord | None"] = relationship(
        back_populates="admission", uselist=False, cascade="all, delete-orphan"
    )


class ContactRecord(Base):
    """Operational proactive-contact queue entry — the 'Customer Satisfaction
    Contact Center', distinct from InternalFollowUp (which is the reactive
    complaint/follow-up center). One row per AltAdmission, created
    automatically at import time with status=CONTACT_PENDING. The short
    post-service call form fields live directly on this row; they are
    deliberately NOT SurveyAnswer rows, since they are not part of the
    official Q1-Q18 CSI/CSAT questionnaire. When the customer is
    dissatisfied, linked_survey_id points at a bare Survey(source=
    "daily_contact") used only to host the existing InternalFollowUp /
    CorrectiveAction pipeline — that Survey never gets SurveyAnswer rows
    and is excluded from every CSI/CSAT query (which all filter on
    source="direct_call" or "company_import")."""
    __tablename__ = "contact_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    admission_id: Mapped[int] = mapped_column(ForeignKey("alt_admissions.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    dealership_id: Mapped[int] = mapped_column(ForeignKey("dealerships.id"))

    status: Mapped[str] = mapped_column(String(30), default="در انتظار تماس")
    assigned_staff_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    contact_attempts: Mapped[int] = mapped_column(Integer, default=0)

    # Short post-service call form (see question_bank.py for none of this —
    # it is intentionally separate from the official survey).
    contact_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    contact_employee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    problem_resolved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # unused by the current form; kept for schema stability
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # unused by the current form; kept for schema stability
    delivery_time_acceptable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # unused by the current form; kept for schema stability
    staff_behavior_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # unused by the current form; kept for schema stability
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)  # unused by the current form; kept for schema stability

    # unused by the current form (Q1-Q7 answers now live in SurveyAnswer,
    # under linked_survey_id below); kept for schema stability.
    q1_part_satisfaction: Mapped[str | None] = mapped_column(String(30), nullable=True)
    q2_problem_resolved: Mapped[str | None] = mapped_column(String(20), nullable=True)
    q3_service_quality: Mapped[str | None] = mapped_column(String(20), nullable=True)
    q5_staff_behavior: Mapped[str | None] = mapped_column(String(20), nullable=True)
    q6_facilities: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # "Does this call need follow-up?" — an operational flag independent of
    # the official questionnaire (NOT related to official Q7, which asks
    # whether a spare part was needed). An employee may raise this alongside
    # any call_result, so it is not conflated with main_dissatisfaction_reason
    # or the InternalFollowUp explanation the "dissatisfied"/"needs_followup"
    # outcomes separately create.
    followup_requested: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    followup_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)

    main_dissatisfaction_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    linked_survey_id: Mapped[int | None] = mapped_column(ForeignKey("surveys.id"), nullable=True)

    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now, onupdate=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    admission: Mapped["AltAdmission"] = relationship(back_populates="contact_record")
    customer: Mapped["Customer"] = relationship()
    assigned_staff: Mapped["User | None"] = relationship(foreign_keys=[assigned_staff_id])
    contact_employee: Mapped["User | None"] = relationship(foreign_keys=[contact_employee_id])
    linked_survey: Mapped["Survey | None"] = relationship()


class QuarterlyCompanyKPI(Base):
    """One dealership's quarterly KPI scorecard, exactly as published by the
    company (see app/quarterly_kpi_importer.py). Structurally separate from
    Survey/SurveyAnswer (individual customer responses) and from
    MonthlyCompanyResult (a monthly, 0-10/0-100-scale aggregate this app
    computes itself from source="company_import" Survey rows) — this table
    holds the company's own pre-aggregated, already-calculated quarterly
    figures on whatever raw scale the company itself uses. Nothing here is
    read from, or written into, either of those other two paths."""
    __tablename__ = "quarterly_company_kpis"

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer)
    quarter: Mapped[int] = mapped_column(Integer)  # 1-4, parsed from quarter_label
    quarter_label: Mapped[str] = mapped_column(String(50))  # original company wording, e.g. "سه ماهه سوم"

    dealership_code: Mapped[str] = mapped_column(String(50))
    dealership_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    warranty_code: Mapped[str | None] = mapped_column(String(50), nullable=True)
    production_site: Mapped[str | None] = mapped_column(String(100), nullable=True)

    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sample_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # "رضایت کل" (overall satisfaction) — the file's one composite/summary
    # figure, kept on the header row rather than as a KPI item, mirroring
    # how MonthlyCompanyResult already keeps its own overall row
    # (question_code=None) separate from its per-question rows.
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    imported_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    items: Mapped[list["QuarterlyCompanyKPIItem"]] = relationship(
        back_populates="kpi", cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("dealership_code", "year", "quarter", name="uq_quarterly_kpi_dealership_year_quarter"),
    )


class QuarterlyCompanyKPIItem(Base):
    """One KPI category's figures for one QuarterlyCompanyKPI record. A row
    is always created for every known category_key (see CATEGORY_KEYS in
    app/quarterly_kpi_importer.py), even when the source file leaves a
    category entirely blank — score/corrective_action_priority/average_index
    are then simply NULL, which preserves the fact that the company reported
    no figure for that category in that quarter, rather than silently
    dropping the category altogether."""
    __tablename__ = "quarterly_company_kpi_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    quarterly_kpi_id: Mapped[int] = mapped_column(ForeignKey("quarterly_company_kpis.id"))
    category_key: Mapped[str] = mapped_column(String(50))
    category_name: Mapped[str] = mapped_column(String(200))  # original Persian label, kept for traceability

    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    corrective_action_priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    average_index: Mapped[float | None] = mapped_column(Float, nullable=True)

    kpi: Mapped["QuarterlyCompanyKPI"] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("quarterly_kpi_id", "category_key", name="uq_quarterly_kpi_item_category"),
    )
