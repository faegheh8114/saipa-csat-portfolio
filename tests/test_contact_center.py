"""Customer Satisfaction Contact Center: ALT import (dedup/validation),
role-scoped contact queue, the short post-service call form, and its
handoff into the existing InternalFollowUp/CorrectiveAction pipeline —
verifying none of this touches official CSI/CSAT data."""
import datetime as dt
import io

import pandas as pd
import pytest

from app import models, alt_importer, analytics
from app.question_bank import (
    CONTACT_PENDING, CONTACT_SATISFIED, CONTACT_DISSATISFIED, CONTACT_NO_ANSWER,
    CONTACT_COMPLETED, CONTACT_NEEDS_FOLLOWUP,
)
from tests.conftest import login, make_customer, make_survey, make_alt_admission, set_lang


def _daily_answers(**overrides):
    """A fully-answered daily-contact questionnaire — the official Q1-Q7
    (question_bank.OFFICIAL_QUESTIONS[:7]), high/satisfied by default, plus
    the separate "does this need follow-up?" flag (unrelated to official
    Q7). This is the payload shape record_contact() requires for any
    call_result other than 'no_answer'. Tests override just the field(s)
    they care about."""
    answers = {
        "q_Q1": "9", "q_Q2": "سرویس دوره‌ای", "q_Q3": "9", "q_Q4": "9",
        "q_Q5": "2026-09-01T10:00", "q_Q6": "9", "q_Q7": "no",
        "followup_needed": "خیر",
    }
    answers.update(overrides)
    return answers


ALT_COLUMNS = {
    "شماره پذیرش": "admission_number", "شماره فاکتور": "invoice_number",
    "تاریخ فاکتور": "invoice_datetime", "تاریخ پذیرش": "admission_date",
    "شماره شاسی": "vin", "کد ملی": "national_code", "نام مشتری": "customer_full_name",
    "نقدی": "cash_payment", "غیر نقدی": "noncash_payment", "بیعانه": "deposit", "تخفیف": "discount",
}


def _alt_df(rows):
    return pd.DataFrame(rows)


def _alt_mapping(df):
    """Mirrors what the real app always sends: a mapping entry only for
    columns that actually exist in this dataframe."""
    return {col: ALT_COLUMNS[col] for col in df.columns if col in ALT_COLUMNS}


def _make_xlsx_bytes(rows):
    """A real .xlsx file (not just a DataFrame) — for tests that exercise
    the actual upload/preview/commit HTTP routes end-to-end, matching what
    a real browser upload sends."""
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False, engine="openpyxl")
    buf.seek(0)
    return buf.read()


def _upload_and_get_import_id(client, rows, filename="alt.xlsx"):
    content = _make_xlsx_bytes(rows)
    resp = client.post(
        "/contact-center/import",
        files={"file": (filename, content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    return resp.headers["location"].rsplit("/", 1)[-1]


def _commit_via_http(client, import_id):
    df = alt_importer.load_dataframe(import_id)
    mapping = alt_importer.suggest_mapping(df)
    commit_data = {f"map_{i}": mapping.get(col, "") for i, col in enumerate(df.columns)}
    return client.post(f"/contact-center/import/commit/{import_id}", data=commit_data)


# ---------------- ALT import: mapping, validation, dedup ----------------

def test_suggest_mapping_does_not_confuse_date_columns_with_number_columns():
    """Regression: 'تاریخ پذیرش' (admission date) contains 'پذیرش', which is
    also a keyword for admission_number — the more specific date keyword
    must win, not the broader number keyword."""
    df = _alt_df([{"شماره پذیرش": "A1", "تاریخ پذیرش": "2026-08-01", "نام مشتری": "x"}])
    mapping = alt_importer.suggest_mapping(df)
    assert mapping["شماره پذیرش"] == "admission_number"
    assert mapping["تاریخ پذیرش"] == "admission_date"


def test_suggest_mapping_does_not_confuse_cash_with_noncash():
    """Regression: 'غیر نقدی' contains 'نقدی' (cash), which must not steal
    the noncash_payment column."""
    df = _alt_df([{"نقدی": "100", "غیر نقدی": "200"}])
    mapping = alt_importer.suggest_mapping(df)
    assert mapping["نقدی"] == "cash_payment"
    assert mapping["غیر نقدی"] == "noncash_payment"


def test_valid_alt_row_creates_admission_and_pending_contact_record(db_session, dealership, admin_user):
    df = _alt_df([{"شماره پذیرش": "ADM-1", "نام مشتری": "علی", "کد ملی": "0011111111", "شماره فاکتور": "INV-1"}])
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result == {"total": 1, "created": 1, "duplicates": 0, "invalid": 0}

    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-1").first()
    assert admission is not None
    assert admission.contact_record is not None
    assert admission.contact_record.status == CONTACT_PENDING


def test_missing_admission_number_is_rejected_not_imported(db_session, dealership, admin_user):
    df = _alt_df([{"شماره پذیرش": "", "نام مشتری": "بدون شماره"}])
    validation = alt_importer.validate(db_session, df, _alt_mapping(df))
    assert validation["n_invalid"] == 1
    assert validation["n_new"] == 0
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 0
    assert db_session.query(models.AltAdmission).count() == 0


def test_reimporting_same_file_does_not_duplicate_admissions(db_session, dealership, admin_user):
    df = _alt_df([{"شماره پذیرش": "ADM-DUP", "نام مشتری": "تکراری"}])
    r1 = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    r2 = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert r1["created"] == 1
    assert r2["created"] == 0
    assert r2["duplicates"] == 1
    assert db_session.query(models.AltAdmission).filter_by(admission_number="ADM-DUP").count() == 1


def test_alt_report_spanning_previous_days_all_import_as_new(db_session, dealership, admin_user):
    """The ALT report may contain several previous days' completed
    admissions in one file — none of them are 'duplicates' the first time
    they appear, regardless of their admission_date."""
    df = _alt_df([
        {"شماره پذیرش": "ADM-OLD-1", "نام مشتری": "روز اول", "تاریخ پذیرش": "2026-08-01"},
        {"شماره پذیرش": "ADM-OLD-2", "نام مشتری": "روز دوم", "تاریخ پذیرش": "2026-08-02"},
    ])
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 2
    assert result["duplicates"] == 0


def test_customer_matched_by_national_code_is_reused_not_duplicated(db_session, dealership, admin_user):
    existing = make_customer(db_session, name="مشتری قبلی", phone="09121111111", national_code="0099999999")
    df = _alt_df([{"شماره پذیرش": "ADM-NC", "نام مشتری": "نام کمی متفاوت", "کد ملی": "0099999999"}])
    alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)

    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-NC").first()
    assert admission.customer_id == existing.id
    assert db_session.query(models.Customer).filter_by(national_code="0099999999").count() == 1


def test_customer_without_national_code_created_with_blank_phone_not_fabricated(db_session, dealership, admin_user):
    df = _alt_df([{"شماره پذیرش": "ADM-NOPHONE", "نام مشتری": "بدون تلفن"}])
    alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-NOPHONE").first()
    assert admission.customer.phone == ""  # never fabricated, never None either (NOT NULL column)


def test_invalid_score_like_bad_date_does_not_block_the_whole_file(db_session, dealership, admin_user):
    df = _alt_df([
        {"شماره پذیرش": "ADM-GOOD", "نام مشتری": "خوب"},
        {"شماره پذیرش": "ADM-BAD", "نام مشتری": "بد", "تاریخ پذیرش": "not-a-date"},
    ])
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 1
    assert result["invalid"] == 1
    assert db_session.query(models.AltAdmission).filter_by(admission_number="ADM-GOOD").count() == 1
    assert db_session.query(models.AltAdmission).filter_by(admission_number="ADM-BAD").count() == 0


def test_alt_import_accepts_jalali_admission_date(db_session, dealership, admin_user):
    """Regression: the ALT report's real date format is Jalali ('1403/06/01'),
    which plain pd.to_datetime() rejects (OutOfBoundsDatetime — year 1403
    read as Gregorian predates its ~1677 floor), previously marking every
    real row invalid despite genuinely valid data."""
    df = _alt_df([{"شماره پذیرش": "ADM-JALALI", "نام مشتری": "شمسی", "تاریخ پذیرش": "1403/06/01"}])
    validation = alt_importer.validate(db_session, df, _alt_mapping(df))
    assert validation["row_results"] == [{"row": 2, "status": "new", "issues": []}]

    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 1
    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-JALALI").first()
    assert admission.admission_date == dt.date(2024, 8, 22)  # 1403/06/01 in Gregorian


def test_alt_import_accepts_persian_digits_and_dash_separator_in_date():
    result_persian = alt_importer._parse_date_value("۱۴۰۳-۰۶-۰۱")
    result_latin = alt_importer._parse_date_value("1403/06/01")
    assert result_persian == result_latin == dt.datetime(2024, 8, 22)


def test_alt_import_invoice_datetime_jalali_with_time_component(db_session, dealership, admin_user):
    df = _alt_df([{
        "شماره پذیرش": "ADM-TIME", "نام مشتری": "با ساعت", "تاریخ فاکتور": "1403/06/01 14:30:00",
    }])
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 1
    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-TIME").first()
    assert admission.invoice_datetime == dt.datetime(2024, 8, 22, 14, 30, 0)


def test_alt_import_still_accepts_gregorian_admission_date(db_session, dealership, admin_user):
    """The existing Gregorian/Excel-native datetime path (year >= 1500) must
    keep working exactly as before the Jalali fix — no regression."""
    df = _alt_df([{"شماره پذیرش": "ADM-GREG", "نام مشتری": "میلادی", "تاریخ پذیرش": "2026-08-01"}])
    result = alt_importer.commit_import(db_session, df, _alt_mapping(df), dealership.id, admin_user.id)
    assert result["created"] == 1
    admission = db_session.query(models.AltAdmission).filter_by(admission_number="ADM-GREG").first()
    assert admission.admission_date == dt.date(2026, 8, 1)


def test_alt_import_rejects_genuinely_invalid_date_after_jalali_fallback():
    """A value that is neither a valid Jalali date nor a value pandas can
    parse as Gregorian must still fail — the Jalali fix must not silently
    swallow real invalid input."""
    with pytest.raises(Exception):
        alt_importer._parse_date_value("not-a-date")
    with pytest.raises(Exception):
        alt_importer._parse_date_value("1403/13/01")  # invalid in both calendars


def test_invalid_excel_file_raises_clear_error():
    import_id = "not_a_real_file"
    (alt_importer.UPLOAD_DIR / f"alt_{import_id}.xlsx").write_bytes(b"this is not an excel file")
    with pytest.raises(alt_importer.InvalidExcelFile):
        alt_importer.load_dataframe(import_id)


# ---------------- Contact queue RBAC ----------------

def test_staff_cannot_access_alt_import(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.get("/contact-center/import")
    assert resp.status_code == 403


def test_admin_can_access_alt_import(client, admin_user):
    login(client, "admin", "admin123")
    resp = client.get("/contact-center/import")
    assert resp.status_code == 200


def test_staff_sees_unassigned_and_own_records_not_others(client, db_session, dealership, admin_user, staff_user):
    c1 = make_customer(db_session, name="مشتری بدون تخصیص", phone="09130000001")
    c2 = make_customer(db_session, name="مشتری تخصیص‌یافته به مدیر", phone="09130000002")
    unassigned = make_alt_admission(db_session, dealership, c1, admission_number="Q-UNASSIGNED")
    assigned_to_admin = make_alt_admission(db_session, dealership, c2, admission_number="Q-ADMIN")
    assigned_to_admin.assigned_staff_id = admin_user.id
    db_session.commit()

    login(client, "staff1", "staff123")
    resp = client.get("/contact-center")
    assert resp.status_code == 200
    assert c1.full_name in resp.text
    assert c2.full_name not in resp.text


def test_staff_forbidden_from_viewing_record_assigned_to_someone_else(client, db_session, dealership, admin_user, staff_user):
    c = make_customer(db_session, phone="09130000003")
    contact = make_alt_admission(db_session, dealership, c, admission_number="Q-FORBIDDEN")
    contact.assigned_staff_id = admin_user.id
    db_session.commit()

    login(client, "staff1", "staff123")
    resp = client.get(f"/contact-center/{contact.id}")
    assert resp.status_code == 403


def test_admin_sees_every_record_regardless_of_assignment(client, db_session, dealership, admin_user, staff_user):
    c = make_customer(db_session, phone="09130000004")
    contact = make_alt_admission(db_session, dealership, c, admission_number="Q-ADMINVIEW")
    contact.assigned_staff_id = staff_user.id
    db_session.commit()

    login(client, "admin", "admin123")
    resp = client.get(f"/contact-center/{contact.id}")
    assert resp.status_code == 200


# ---------------- Short call form: the agent-declared "نتیجه تماس" outcome ----------------
# The dealership's real process has the agent pick one explicit result per
# call rather than the system inferring satisfaction from a score threshold.

def test_missing_call_result_is_rejected_not_guessed(client, db_session, dealership, staff_user):
    c = make_customer(db_session, phone="09140000000")
    contact = make_alt_admission(db_session, dealership, c, admission_number="NORESULT-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={"comments": "بدون انتخاب نتیجه"})
    assert resp.status_code == 400

    db_session.refresh(contact)
    assert contact.status == CONTACT_PENDING  # nothing was applied
    assert contact.contact_attempts == 0


def test_no_answer_outcome_increments_attempts_and_needs_no_other_fields(client, db_session, dealership, staff_user):
    c = make_customer(db_session, phone="09140000001")
    contact = make_alt_admission(db_session, dealership, c, admission_number="NA-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={"call_result": "no_answer"}, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_NO_ANSWER
    assert contact.contact_attempts == 1
    assert contact.linked_survey_id is None


def test_satisfied_outcome_stores_official_q1_to_q7_as_daily_contact_survey(client, db_session, dealership, staff_user):
    """Every connecting call — not just dissatisfied/needs_followup — stores
    the official Q1-Q7 in a real Survey(source="daily_contact"), since that
    Survey is now the actual home for the questionnaire answers themselves,
    not just a bare host for escalation."""
    c = make_customer(db_session, phone="09140000002")
    contact = make_alt_admission(db_session, dealership, c, admission_number="SAT-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied", **_daily_answers(),
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_SATISFIED
    assert contact.followup_requested is False
    assert contact.linked_survey_id is not None

    survey = db_session.get(models.Survey, contact.linked_survey_id)
    assert survey.source == "daily_contact"
    assert survey.csi is None and survey.csat is None  # never touches official CSI/CSAT
    answers = {a.question_code: a for a in survey.answers}
    assert answers["Q1"].value_numeric == 9.0
    assert answers["Q2"].value_text == "سرویس دوره‌ای"
    assert answers["Q3"].value_numeric == 9.0
    assert answers["Q4"].value_numeric == 9.0
    assert answers["Q5"].value_datetime == dt.datetime(2026, 9, 1, 10, 0)
    assert answers["Q6"].value_numeric == 9.0
    assert answers["Q7"].value_bool is False
    assert survey.is_low_score is False  # all scores well above LOW_SCORE_THRESHOLD


def test_satisfied_outcome_does_not_show_internal_followup_section(client, db_session, dealership, staff_user):
    """Regression: linked_survey_id is now set for every connecting call
    (it's where Q1-Q7 live), so it can no longer be used as a proxy for
    'an InternalFollowUp exists' — a merely-satisfied call must not show the
    internal follow-up / corrective-action UI when no such record exists."""
    c = make_customer(db_session, phone="09140000015")
    contact = make_alt_admission(db_session, dealership, c, admission_number="SAT-NOFOLLOWUP")

    login(client, "staff1", "staff123")
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied", **_daily_answers(),
    }, follow_redirects=False)

    db_session.refresh(contact)
    assert contact.linked_survey_id is not None  # the daily_contact Survey does exist...
    assert db_session.query(models.InternalFollowUp).count() == 0  # ...but no follow-up was ever created

    detail_resp = client.get(f"/contact-center/{contact.id}")
    assert detail_resp.status_code == 200
    # "پرونده پیگیری داخلی" also appears as unrelated static hint text inside
    # the (CSS-hidden) dissatisfied-fields block, so check the actually-
    # conditional link itself, not that broader phrase.
    assert "مشاهده/ویرایش پیگیری داخلی" not in detail_resp.text
    assert f"/surveys/{contact.linked_survey_id}/followup" not in detail_resp.text


def test_daily_questionnaire_incomplete_is_rejected_not_guessed(client, db_session, dealership, staff_user):
    """Every one of Q1-Q7 is required for any call that actually connects —
    a missing answer must reject the whole submission, not silently proceed
    with a partial record."""
    c = make_customer(db_session, phone="09140000008")
    contact = make_alt_admission(db_session, dealership, c, admission_number="INCOMPLETE-1")

    login(client, "staff1", "staff123")
    incomplete = _daily_answers()
    del incomplete["q_Q3"]
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied", **incomplete,
    })
    assert resp.status_code == 400

    db_session.refresh(contact)
    assert contact.status == CONTACT_PENDING
    assert contact.contact_attempts == 0


def test_problem_solved_outcome_stores_official_q1_to_q7(client, db_session, dealership, staff_user):
    c = make_customer(db_session, phone="09140000005")
    contact = make_alt_admission(db_session, dealership, c, admission_number="SOLVED-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "problem_solved", **_daily_answers(),
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_COMPLETED
    assert contact.linked_survey_id is not None
    survey = db_session.get(models.Survey, contact.linked_survey_id)
    assert survey.source == "daily_contact"
    assert len(survey.answers) == 7


def test_needs_followup_without_explanation_is_rejected(client, db_session, dealership, staff_user):
    c = make_customer(db_session, phone="09140000006")
    contact = make_alt_admission(db_session, dealership, c, admission_number="FOLLOWUP-NOREASON")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "needs_followup", **_daily_answers(followup_needed="بله"),
    })
    assert resp.status_code == 400

    db_session.refresh(contact)
    assert contact.status == CONTACT_PENDING
    assert contact.linked_survey_id is None


def test_needs_followup_outcome_reuses_the_same_followup_pipeline_as_dissatisfied(
    client, db_session, dealership, staff_user
):
    """The separate "does this need follow-up?" flag (not official Q7 — that
    asks about spare parts) is what triggers the escalation for a
    'needs_followup' call — reusing the exact InternalFollowUp pipeline that
    'dissatisfied' uses, per spec, rather than a parallel one."""
    c = make_customer(db_session, phone="09140000009")
    contact = make_alt_admission(db_session, dealership, c, admission_number="FOLLOWUP-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "needs_followup",
        **_daily_answers(followup_needed="بله"),
        "followup_explanation": "مشتری درخواست بررسی مجدد صدای موتور را داشت.",
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_NEEDS_FOLLOWUP
    assert contact.followup_requested is True
    assert contact.followup_explanation == "مشتری درخواست بررسی مجدد صدای موتور را داشت."
    assert contact.linked_survey_id is not None
    assert contact.main_dissatisfaction_reason is None  # no reason category for this branch

    survey = db_session.get(models.Survey, contact.linked_survey_id)
    assert survey.source == "daily_contact"
    assert survey.csi is None and survey.csat is None

    fu = db_session.query(models.InternalFollowUp).filter_by(survey_id=survey.id).first()
    assert fu is not None
    assert fu.main_reason is None
    assert fu.customer_explanation == "مشتری درخواست بررسی مجدد صدای موتور را داشت."
    assert fu.needs_followup is True


def test_followup_explanation_is_persisted_regardless_of_call_result(client, db_session, dealership, staff_user):
    """The separate "needs follow-up?" flag is independent of call_result —
    a customer can be marked 'satisfied' overall and still flag something
    for follow-up. The explanation must be saved on the record itself in
    that case, not silently dropped just because call_result != 'needs_followup'."""
    c = make_customer(db_session, phone="09140000010")
    contact = make_alt_admission(db_session, dealership, c, admission_number="FOLLOWUP-SAT-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied",
        **_daily_answers(followup_needed="بله"),
        "followup_explanation": "مشتری صدای نامتعارفی از موتور شنیده و می‌خواهد بررسی شود.",
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_SATISFIED
    assert contact.followup_requested is True
    assert contact.followup_explanation == "مشتری صدای نامتعارفی از موتور شنیده و می‌خواهد بررسی شود."
    # call_result="satisfied" never escalates into InternalFollowUp, regardless
    # of the follow-up flag — that stays a separate, operational decision, not
    # conflated with either official Q7 or the dissatisfied/needs_followup
    # escalation. The daily_contact Survey still gets created, though, since
    # every connecting call stores its official Q1-Q7.
    assert contact.linked_survey_id is not None
    assert db_session.query(models.InternalFollowUp).count() == 0


def test_contact_detail_page_shows_previously_saved_daily_answers(client, db_session, dealership, staff_user):
    """Reopening an already-answered contact record must show the Q1-Q7
    answers (and the Q7 explanation, when given) that were previously
    recorded — not a blank form with no trace of the prior call."""
    c = make_customer(db_session, phone="09140000011")
    contact = make_alt_admission(db_session, dealership, c, admission_number="VIEWBACK-1")

    login(client, "staff1", "staff123")
    set_lang(client, "fa")  # this test asserts literal Persian labels/headings
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "problem_solved",
        **_daily_answers(q_Q1="4", q_Q3="4", followup_needed="بله"),
        "followup_explanation": "لازم است برای بررسی صدای موتور دوباره تماس گرفته شود.",
    }, follow_redirects=False)
    assert resp.status_code == 303

    detail_resp = client.get(f"/contact-center/{contact.id}")
    assert detail_resp.status_code == 200
    body = detail_resp.text
    assert "پاسخ‌های ثبت‌شده" in body
    assert "Q3. فرآیند پذیرش" in body and "4.0" in body  # Q3's saved answer visible in the read-back
    assert "لازم است برای بررسی صدای موتور دوباره تماس گرفته شود." in body  # follow-up explanation


def test_editing_daily_contact_answers_updates_in_place_no_stale_values_or_duplicates(
    client, db_session, dealership, staff_user
):
    """Re-recording a call for the same contact (a correction, or a second
    attempt the same day) must update the existing SurveyAnswer rows in
    place — never leave the old value behind, and never create a second row
    for the same question."""
    c = make_customer(db_session, phone="09140000012")
    contact = make_alt_admission(db_session, dealership, c, admission_number="EDIT-1")

    login(client, "staff1", "staff123")
    r1 = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied", **_daily_answers(q_Q1="9", q_Q2="سرویس دوره‌ای"),
    }, follow_redirects=False)
    assert r1.status_code == 303
    db_session.refresh(contact)
    survey_id = contact.linked_survey_id
    assert survey_id is not None

    r2 = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "problem_solved", **_daily_answers(q_Q1="3", q_Q2="ایراد فنی"),
    }, follow_redirects=False)
    assert r2.status_code == 303
    db_session.refresh(contact)

    # Same daily_contact Survey reused, not a second one created.
    assert contact.linked_survey_id == survey_id
    assert db_session.query(models.Survey).filter_by(customer_id=c.id, source="daily_contact").count() == 1

    survey = db_session.get(models.Survey, survey_id)
    q1_answers = [a for a in survey.answers if a.question_code == "Q1"]
    q2_answers = [a for a in survey.answers if a.question_code == "Q2"]
    assert len(q1_answers) == 1  # no duplicate row for the same question
    assert len(q2_answers) == 1
    assert q1_answers[0].value_numeric == 3.0  # updated, not stuck at the old 9
    assert q2_answers[0].value_text == "ایراد فنی"
    assert len(survey.answers) == 7  # still exactly one row per Q1-Q7, no leftovers


def test_followup_needed_no_clears_a_previously_saved_explanation(client, db_session, dealership, staff_user):
    """If an employee sets follow-up=Yes with an explanation, then later
    corrects the call to follow-up=No, the old explanation must not survive
    as a stale value — even if the (JS-hidden) textarea still submitted it."""
    c = make_customer(db_session, phone="09140000013")
    contact = make_alt_admission(db_session, dealership, c, admission_number="EDIT-2")

    login(client, "staff1", "staff123")
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied",
        **_daily_answers(followup_needed="بله"),
        "followup_explanation": "یک توضیح قدیمی که باید پاک شود.",
    }, follow_redirects=False)
    db_session.refresh(contact)
    assert contact.followup_requested is True
    assert contact.followup_explanation == "یک توضیح قدیمی که باید پاک شود."

    # Corrected: follow-up is actually not needed — but the browser still
    # submits the old textarea value since it was only CSS-hidden, not cleared.
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied",
        **_daily_answers(followup_needed="خیر"),
        "followup_explanation": "یک توضیح قدیمی که باید پاک شود.",
    }, follow_redirects=False)
    db_session.refresh(contact)
    assert contact.followup_requested is False
    assert contact.followup_explanation is None  # never left stale


def test_official_q7_spare_part_answer_never_triggers_followup_escalation(
    client, db_session, dealership, staff_user
):
    """Official Q7 ('was a spare part needed?') is a completely different
    question from the separate "needs follow-up" flag — answering Q7 'yes'
    must never, by itself, create an InternalFollowUp or change call_result
    handling."""
    c = make_customer(db_session, phone="09140000014")
    contact = make_alt_admission(db_session, dealership, c, admission_number="Q7-SPAREPART-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "satisfied", **_daily_answers(q_Q7="yes", followup_needed="خیر"),
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_SATISFIED
    assert contact.followup_requested is False
    assert contact.linked_survey_id is not None
    survey = db_session.get(models.Survey, contact.linked_survey_id)
    answers = {a.question_code: a for a in survey.answers}
    assert answers["Q7"].value_bool is True  # a spare part was needed...
    assert db_session.query(models.InternalFollowUp).count() == 0  # ...but that never escalates anything


def test_dissatisfied_without_reason_or_explanation_is_rejected(client, db_session, dealership, staff_user):
    c = make_customer(db_session, phone="09140000007")
    contact = make_alt_admission(db_session, dealership, c, admission_number="DISS-NOREASON")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "dissatisfied", **_daily_answers(),
    })
    assert resp.status_code == 400

    db_session.refresh(contact)
    assert contact.status == CONTACT_PENDING  # rejected, not partially applied
    assert contact.linked_survey_id is None


def test_dissatisfied_outcome_creates_daily_contact_survey_and_redirects_to_existing_followup_form(
    client, db_session, dealership, staff_user
):
    c = make_customer(db_session, phone="09140000003")
    contact = make_alt_admission(db_session, dealership, c, admission_number="DISS-1")

    login(client, "staff1", "staff123")
    resp = client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "dissatisfied",
        **_daily_answers(q_Q1="2", q_Q3="2", q_Q4="2", q_Q6="2"),  # genuinely low scores
        "main_dissatisfaction_reason": "تأخیر در تعمیر", "dissatisfaction_explanation": "تحویل ۵ روز دیرتر از موعد بود.",
    }, follow_redirects=False)
    assert resp.status_code == 303

    db_session.refresh(contact)
    assert contact.status == CONTACT_DISSATISFIED
    assert contact.main_dissatisfaction_reason == "تأخیر در تعمیر"
    assert contact.linked_survey_id is not None

    survey = db_session.get(models.Survey, contact.linked_survey_id)
    assert survey.source == "daily_contact"
    # is_low_score is computed from the real Q1/Q3/Q4/Q6 scores just
    # submitted (LOW_SCORE_THRESHOLD=6, "any core score below it" — the
    # exact rule survey_router.create_survey uses for the official wizard),
    # not hardcoded.
    assert survey.is_low_score is True
    assert survey.csi is None and survey.csat is None  # never touches CSI/CSAT
    assert len(survey.answers) == 7  # the official Q1-Q7 answers themselves

    assert resp.headers["location"] == f"/surveys/{survey.id}/followup"

    fu = db_session.query(models.InternalFollowUp).filter_by(survey_id=survey.id).first()
    assert fu is not None
    assert fu.main_reason == "تأخیر در تعمیر"
    assert fu.customer_explanation == "تحویل ۵ روز دیرتر از موعد بود."
    assert fu.needs_followup is True


def test_completing_followup_for_daily_contact_survey_redirects_back_to_contact_record(
    client, db_session, dealership, staff_user
):
    c = make_customer(db_session, phone="09140000004")
    contact = make_alt_admission(db_session, dealership, c, admission_number="DISS-2")

    login(client, "staff1", "staff123")
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "dissatisfied", **_daily_answers(), "main_dissatisfaction_reason": "هزینه",
        "dissatisfaction_explanation": "هزینه تعمیر بیشتر از انتظار مشتری بود.",
    }, follow_redirects=False)
    db_session.refresh(contact)
    survey_id = contact.linked_survey_id

    resp = client.post(f"/surveys/{survey_id}/followup", data={
        "main_reason": "هزینه", "is_actionable": "yes", "needs_followup": "yes",
        "followup_date": (dt.date.today() + dt.timedelta(days=2)).isoformat(),
    }, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/contact-center/{contact.id}"


def test_dissatisfied_daily_contact_never_appears_in_direct_call_csi_overview(
    client, db_session, dealership, staff_user
):
    """The whole point of source="daily_contact": it must be invisible to
    every CSI/CSAT-facing query that filters on source="direct_call"."""
    real_customer = make_customer(db_session, phone="09150000001")
    make_survey(db_session, real_customer, dealership, answers={"Q1": 9})

    contact_customer = make_customer(db_session, phone="09150000002")
    contact = make_alt_admission(db_session, dealership, contact_customer, admission_number="DISS-CSI")

    login(client, "staff1", "staff123")
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "dissatisfied", **_daily_answers(),
        "main_dissatisfaction_reason": "کیفیت خدمات", "dissatisfaction_explanation": "کیفیت تعمیر پایین بود.",
    }, follow_redirects=False)

    direct_call_surveys = db_session.query(models.Survey).filter_by(source="direct_call").all()
    overview = analytics.overview_metrics(db_session, direct_call_surveys)
    assert overview["n_customers"] == 1  # only the real direct_call survey, not the daily_contact one


def test_two_dissatisfied_admissions_same_customer_same_day_reuse_one_survey_not_crash(
    client, db_session, dealership, staff_user
):
    c = make_customer(db_session, phone="09150000003")
    contact1 = make_alt_admission(db_session, dealership, c, admission_number="TWICE-1")
    contact2 = make_alt_admission(db_session, dealership, c, admission_number="TWICE-2")

    login(client, "staff1", "staff123")
    payload = {
        "call_result": "dissatisfied", **_daily_answers(),
        "main_dissatisfaction_reason": "کیفیت خدمات", "dissatisfaction_explanation": "کیفیت خدمات پایین بود.",
    }
    r1 = client.post(f"/contact-center/{contact1.id}/contact", data=payload, follow_redirects=False)
    r2 = client.post(f"/contact-center/{contact2.id}/contact", data=payload, follow_redirects=False)
    assert r1.status_code == 303 and r2.status_code == 303  # neither ever crashes with a raw 500

    db_session.refresh(contact1)
    db_session.refresh(contact2)
    assert contact1.linked_survey_id is not None
    assert contact2.linked_survey_id is not None
    assert db_session.query(models.Survey).filter_by(customer_id=c.id, source="daily_contact").count() == 1


# ---------------- Analytics ----------------

def test_dissatisfaction_reasons_source_filter_isolates_daily_contact_from_direct_call(db_session, dealership):
    c1 = make_customer(db_session, phone="09160000001")
    s1 = make_survey(db_session, c1, dealership, source="direct_call", answers={"Q1": 2})
    db_session.add(models.InternalFollowUp(survey_id=s1.id, main_reason="هزینه"))

    c2 = make_customer(db_session, phone="09160000002")
    s2 = models.Survey(customer_id=c2.id, dealership_id=dealership.id, survey_date=dt.date.today(), source="daily_contact", is_low_score=True)
    db_session.add(s2)
    db_session.flush()
    db_session.add(models.InternalFollowUp(survey_id=s2.id, main_reason="تأخیر در تعمیر"))
    db_session.commit()

    direct_only = analytics.dissatisfaction_reasons(db_session, source="direct_call")
    contact_only = analytics.dissatisfaction_reasons(db_session, source="daily_contact")

    assert [r["reason"] for r in direct_only] == ["هزینه"]
    assert [r["reason"] for r in contact_only] == ["تأخیر در تعمیر"]


def _make_daily_contact_survey(db_session, dealership, customer, *, q1, q3, q4, q6, q7, is_low_score):
    """Builds a real Survey(source="daily_contact") with official Q1/Q3/Q4/Q6/Q7
    SurveyAnswer rows — the actual storage shape record_contact() now uses,
    rather than the old dead ContactRecord.q1_part_satisfaction-style columns."""
    survey = models.Survey(
        customer_id=customer.id, dealership_id=dealership.id, survey_date=dt.date.today(),
        source="daily_contact", is_low_score=is_low_score,
    )
    db_session.add(survey)
    db_session.flush()
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q1", value_numeric=q1))
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q3", value_numeric=q3))
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q4", value_numeric=q4))
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q6", value_numeric=q6))
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q7", value_bool=q7))
    db_session.commit()
    return survey


def test_contact_center_performance_counts_are_correct(db_session, dealership, admin_user, staff_user):
    cust0 = make_customer(db_session, phone="09170000000")
    make_alt_admission(db_session, dealership, cust0, admission_number="PERF-0")  # stays CONTACT_PENDING

    cust1 = make_customer(db_session, phone="09170000001")
    contact1 = make_alt_admission(db_session, dealership, cust1, admission_number="PERF-1")
    contact1.status = CONTACT_SATISFIED
    contact1.followup_requested = False
    survey1 = _make_daily_contact_survey(db_session, dealership, cust1, q1=9, q3=8, q4=7, q6=9, q7=False, is_low_score=False)
    contact1.linked_survey_id = survey1.id

    cust2 = make_customer(db_session, phone="09170000002")
    contact2 = make_alt_admission(db_session, dealership, cust2, admission_number="PERF-2")
    contact2.status = CONTACT_SATISFIED
    contact2.followup_requested = True
    survey2 = _make_daily_contact_survey(db_session, dealership, cust2, q1=7, q3=6, q4=5, q6=7, q7=True, is_low_score=False)
    contact2.linked_survey_id = survey2.id

    cust3 = make_customer(db_session, phone="09170000003")
    contact3 = make_alt_admission(db_session, dealership, cust3, admission_number="PERF-3")
    contact3.status = CONTACT_DISSATISFIED
    contact3.main_dissatisfaction_reason = "کیفیت خدمات"
    contact3.followup_requested = False
    survey3 = _make_daily_contact_survey(db_session, dealership, cust3, q1=2, q3=3, q4=2, q6=2, q7=True, is_low_score=True)
    contact3.linked_survey_id = survey3.id
    db_session.add(models.InternalFollowUp(survey_id=survey3.id, main_reason="کیفیت خدمات"))

    cust4 = make_customer(db_session, phone="09170000004")
    contact4 = make_alt_admission(db_session, dealership, cust4, admission_number="PERF-4")
    contact4.status = CONTACT_NO_ANSWER  # no daily_contact Survey at all — call never connected
    db_session.commit()

    perf = analytics.contact_center_performance(db_session)
    assert perf["total_imported"] == 5
    assert perf["total_completed"] == 4  # everything except CONTACT_PENDING
    assert perf["no_answer_count"] == 1
    assert perf["dissatisfied_count"] == 1
    assert perf["satisfaction_pct"] == pytest.approx(66.7, abs=0.1)  # 2 satisfied / 3 answered
    assert perf["followups_created"] == 3  # every connected call now has a linked daily_contact Survey
    assert perf["top_reasons"][0]["reason"] == "کیفیت خدمات"
    assert "avg_satisfaction_score" not in perf  # the old 0-10-derived metric is gone, not just None

    # Official Q1/Q3/Q4/Q6/Q7 aggregates, computed from real SurveyAnswer rows
    assert perf["q1_overall_avg"] == pytest.approx((9 + 7 + 2) / 3, abs=0.01)
    assert perf["q3_admission_avg"] == pytest.approx((8 + 6 + 3) / 3, abs=0.01)
    assert perf["q4_repair_time_avg"] == pytest.approx((7 + 5 + 2) / 3, abs=0.01)
    assert perf["q6_service_quality_avg"] == pytest.approx((9 + 7 + 2) / 3, abs=0.01)
    assert perf["q7_spare_part_needed_pct"] == pytest.approx(66.7, abs=0.1)  # 2 True of 3
    assert perf["followup_requested_pct"] == pytest.approx(33.3, abs=0.1)  # 1 True of 3
    assert perf["result_distribution"][CONTACT_SATISFIED] == 2
    assert perf["result_distribution"][CONTACT_DISSATISFIED] == 1
    assert perf["result_distribution"][CONTACT_NO_ANSWER] == 1
    assert CONTACT_PENDING not in perf["result_distribution"]


def test_contact_center_performance_with_no_admissions_reports_none_not_zero_division(db_session):
    perf = analytics.contact_center_performance(db_session)
    assert perf["total_imported"] == 0
    assert perf["satisfaction_pct"] is None
    assert perf["q1_overall_avg"] is None
    assert perf["q3_admission_avg"] is None
    assert perf["q4_repair_time_avg"] is None
    assert perf["q6_service_quality_avg"] is None
    assert perf["q7_spare_part_needed_pct"] is None
    assert perf["followup_requested_pct"] is None


# ---------------- Regression: full Excel-upload-to-queue HTTP round trip ----------------
# Reported bug: "21 rows in the Excel file become only 11 in the contact
# queue after commit." Root-caused to correct duplicate detection (10 of
# the 21 admission numbers already existed in the DB) rather than a defect
# — these tests lock in the real end-to-end behavior through the actual
# HTTP routes (not just alt_importer function calls) so it can't silently
# regress: preview counts survive, commit actually persists to the DB, the
# queue shows every committed record, the daily-contact detail page opens,
# and the 7-question form stays intact.

def test_full_alt_import_http_flow_21_new_rows_all_reach_the_queue(client, db_session, dealership, admin_user):
    rows = [{"شماره پذیرش": f"ADM-E2E-{i}", "نام مشتری": f"مشتری تست {i}"} for i in range(21)]

    login(client, "admin", "admin123")
    import_id = _upload_and_get_import_id(client, rows)

    preview_resp = client.get(f"/contact-center/import/preview/{import_id}")
    assert preview_resp.status_code == 200
    assert db_session.query(models.AltAdmission).count() == 0  # preview never writes to the DB

    df = alt_importer.load_dataframe(import_id)
    mapping = alt_importer.suggest_mapping(df)
    validation = alt_importer.validate(db_session, df, mapping)
    assert validation["n_rows"] == 21
    assert validation["n_new"] == 21
    assert validation["n_duplicate"] == 0

    commit_resp = _commit_via_http(client, import_id)
    assert commit_resp.status_code == 200

    assert db_session.query(models.AltAdmission).count() == 21
    assert db_session.query(models.ContactRecord).count() == 21

    queue_resp = client.get("/contact-center")
    assert queue_resp.status_code == 200
    for i in range(21):
        assert f"ADM-E2E-{i}" in queue_resp.text

    one_contact = (
        db_session.query(models.ContactRecord)
        .join(models.AltAdmission)
        .filter(models.AltAdmission.admission_number == "ADM-E2E-0")
        .first()
    )
    detail_resp = client.get(f"/contact-center/{one_contact.id}")
    assert detail_resp.status_code == 200
    # the official Q1-Q7 form must still be intact
    assert 'name="call_result"' in detail_resp.text
    for code in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7"):
        assert f'name="q_{code}"' in detail_resp.text
    assert 'name="followup_needed"' in detail_resp.text


def test_full_alt_import_http_flow_matches_reported_21_to_11_scenario(client, db_session, dealership, admin_user):
    """The exact reported numbers: a 21-row file where 10 admission numbers
    were already imported the day before. Only the 11 new ones get created,
    the 10 pre-existing ones are never duplicated, and — contrary to the bug
    report — all 21 (10 old + 11 new) are visible in the queue afterward."""
    login(client, "admin", "admin123")

    day1_rows = [{"شماره پذیرش": f"ADM-DAY1-{i}", "نام مشتری": f"مشتری {i}"} for i in range(10)]
    import_id_1 = _upload_and_get_import_id(client, day1_rows, filename="day1.xlsx")
    assert _commit_via_http(client, import_id_1).status_code == 200
    assert db_session.query(models.AltAdmission).count() == 10

    day2_rows = day1_rows + [{"شماره پذیرش": f"ADM-DAY2-{i}", "نام مشتری": f"مشتری روز دوم {i}"} for i in range(11)]
    import_id_2 = _upload_and_get_import_id(client, day2_rows, filename="day2.xlsx")

    preview_resp = client.get(f"/contact-center/import/preview/{import_id_2}")
    assert preview_resp.status_code == 200

    df2 = alt_importer.load_dataframe(import_id_2)
    mapping2 = alt_importer.suggest_mapping(df2)
    validation2 = alt_importer.validate(db_session, df2, mapping2)
    assert validation2["n_rows"] == 21
    assert validation2["n_new"] == 11
    assert validation2["n_duplicate"] == 10

    commit_resp = _commit_via_http(client, import_id_2)
    assert commit_resp.status_code == 200
    assert "۱۱" in commit_resp.text or "11" in commit_resp.text  # the new-count is shown, not silently 11-of-21

    assert db_session.query(models.AltAdmission).count() == 21  # 10 old + 11 new, nothing duplicated
    assert db_session.query(models.ContactRecord).count() == 21

    queue_resp = client.get("/contact-center")
    assert queue_resp.status_code == 200
    for i in range(10):
        assert f"ADM-DAY1-{i}" in queue_resp.text
    for i in range(11):
        assert f"ADM-DAY2-{i}" in queue_resp.text

    # Re-importing the identical day-2 file again must not create any more rows
    import_id_3 = _upload_and_get_import_id(client, day2_rows, filename="day2_again.xlsx")
    resp3 = _commit_via_http(client, import_id_3)
    assert resp3.status_code == 200
    assert db_session.query(models.AltAdmission).count() == 21
    assert db_session.query(models.ContactRecord).count() == 21


# ---------------- Regression: Jalali dates in the ALT report (additional
# scenarios, complementing the parse_date_value-focused tests above) ---------
# Root cause of a real production failure: the ALT report's own date columns
# ("تاریخ پذیرش", "تاریخ و ساعت فاکتور") are written in the Jalali (Solar
# Hijri) calendar (e.g. "1405/06/17"), but validate()/commit_import() used
# to call raw pandas.to_datetime() on them, which has no concept of Jalali —
# it reads "1405" as a literal Gregorian year, outside the ~1677-2262 range
# pandas' Timestamp can represent, raising OutOfBoundsDatetime and rejecting
# every single row as "invalid date". Fixed via alt_importer._parse_date_value(),
# used identically by validate() and commit_import() (see app/alt_importer.py).

def test_real_alt_row_with_jalali_dates_passes_validation_and_commits_correct_gregorian_values(
    db_session, dealership, admin_user
):
    """A row shaped exactly like the real ALT report that originally
    triggered this bug — Jalali admission_date/invoice_datetime alongside
    a normal admission number — must validate as new, not invalid."""
    df = _alt_df([{
        "شماره پذیرش": "405001680", "شماره فاکتور": "1405001440",
        "تاریخ فاکتور": "1405/06/17 09:36", "تاریخ پذیرش": "1405/06/11",
        "نام مشتری": "امين قنبري", "کد ملی": "5100020989",
    }])
    mapping = _alt_mapping(df)
    validation = alt_importer.validate(db_session, df, mapping)
    assert validation["n_invalid"] == 0
    assert validation["n_new"] == 1

    result = alt_importer.commit_import(db_session, df, mapping, dealership.id, admin_user.id)
    assert result == {"total": 1, "created": 1, "duplicates": 0, "invalid": 0}

    admission = db_session.query(models.AltAdmission).filter_by(admission_number="405001680").first()
    assert admission is not None
    assert admission.admission_date == dt.date(2026, 9, 2)
    assert admission.invoice_datetime == dt.datetime(2026, 9, 8, 9, 36)
    assert admission.contact_record is not None
    assert admission.contact_record.status == CONTACT_PENDING


def test_alt_totals_row_with_empty_admission_number_remains_invalid(db_session, dealership, admin_user):
    """The real ALT report's trailing 'جمع کل' (grand total) row — no
    admission number, no dates, just summed money columns — must stay
    rejected regardless of the Jalali date fix; it is not a real admission."""
    df = _alt_df([
        {"شماره پذیرش": "405001680", "نام مشتری": "امين قنبري", "تاریخ پذیرش": "1405/06/11"},
        {"شماره پذیرش": None, "نام مشتری": "جمع کل", "نقدی": "405606402", "تخفیف": "13490000"},
    ])
    mapping = _alt_mapping(df)
    validation = alt_importer.validate(db_session, df, mapping)
    assert validation["n_new"] == 1
    assert validation["n_invalid"] == 1
    totals_row = validation["row_results"][1]
    assert totals_row["status"] == "invalid"
    assert "شماره پذیرش خالی است" in totals_row["issues"]

    result = alt_importer.commit_import(db_session, df, mapping, dealership.id, admin_user.id)
    assert result["created"] == 1
    assert result["invalid"] == 1
    assert db_session.query(models.AltAdmission).count() == 1  # the totals row never becomes an admission


def test_jalali_dates_do_not_interfere_with_duplicate_detection(db_session, dealership, admin_user):
    """Duplicate detection (by admission_number) must be unaffected by the
    Jalali date fix — re-importing the same Jalali-dated row is still
    correctly classified as a duplicate, not invalid and not a second row."""
    df = _alt_df([{"شماره پذیرش": "405001680", "نام مشتری": "امين قنبري", "تاریخ پذیرش": "1405/06/11"}])
    mapping = _alt_mapping(df)
    r1 = alt_importer.commit_import(db_session, df, mapping, dealership.id, admin_user.id)
    r2 = alt_importer.commit_import(db_session, df, mapping, dealership.id, admin_user.id)
    assert r1 == {"total": 1, "created": 1, "duplicates": 0, "invalid": 0}
    assert r2 == {"total": 1, "created": 0, "duplicates": 1, "invalid": 0}
    assert db_session.query(models.AltAdmission).filter_by(admission_number="405001680").count() == 1


def test_contact_record_create_action_link_supplies_all_required_fields(
    client, db_session, dealership, staff_user, admin_user
):
    """Regression test: the "ایجاد اقدام اصلاحی" link on the contact-record
    detail page previously omitted 3 of /actions/new's required fields
    (action, owner, kpi_name), so the button never actually supplied the
    full field set the route's prefill contract supports."""
    c = make_customer(db_session, phone="09140000099")
    contact = make_alt_admission(db_session, dealership, c, admission_number="ACT-LINK-1")

    login(client, "staff1", "staff123")
    client.post(f"/contact-center/{contact.id}/contact", data={
        "call_result": "dissatisfied", **_daily_answers(),
        "main_dissatisfaction_reason": "هزینه", "dissatisfaction_explanation": "هزینه بالا بود.",
    }, follow_redirects=False)

    login(client, "admin", "admin123")
    detail = client.get(f"/contact-center/{contact.id}")
    assert detail.status_code == 200
    for field in ("title", "problem", "evidence", "root_cause", "action", "owner", "kpi_name", "related_reason"):
        assert f'name="{field}"' in detail.text
