"""Section 12: duplicate handling must never corrupt analytics or crash."""
import datetime as dt

from app import models
from tests.conftest import login, make_customer, make_survey


def test_duplicate_survey_form_submit_redirects_to_existing_not_crash(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09177770001")
    data = {"customer_id": str(customer.id), "survey_date": "2026-08-01", "q_Q1": "8"}
    r1 = client.post("/surveys/new", data=data, follow_redirects=False)
    assert r1.status_code == 303
    first_id = int(r1.headers["location"].split("/")[-1])

    r2 = client.post("/surveys/new", data={**data, "q_Q1": "2"}, follow_redirects=False)
    assert r2.status_code == 303  # must never be a 500
    assert "duplicate=1" in r2.headers["location"]
    second_id = int(r2.headers["location"].split("?")[0].split("/")[-1])
    assert second_id == first_id  # no new row was created

    assert db_session.query(models.Survey).filter_by(customer_id=customer.id).count() == 1
    # the original data (Q1=8) must be untouched by the rejected duplicate attempt
    survey = db_session.get(models.Survey, first_id)
    q1 = [a for a in survey.answers if a.question_code == "Q1"][0]
    assert q1.value_numeric == 8.0


def test_same_customer_different_dates_are_both_kept(db_session, dealership):
    customer = make_customer(db_session, phone="09177770002")
    s1 = make_survey(db_session, customer, dealership, survey_date=dt.date(2026, 7, 1), answers={"Q1": 5})
    s2 = make_survey(db_session, customer, dealership, survey_date=dt.date(2026, 8, 1), answers={"Q1": 9})
    assert s1.id != s2.id
    assert db_session.query(models.Survey).filter_by(customer_id=customer.id).count() == 2


def test_duplicate_phone_in_excel_import_reuses_existing_customer_not_duplicating(db_session, dealership):
    import pandas as pd
    from app import importer

    c1 = make_customer(db_session, phone="09177770003", name="نام اول")
    df = pd.DataFrame([{"نام مشتری": "نام دوم (همان مشتری)", "شماره تماس": "09177770003",
                         "تاریخ مراجعه": "2026-08-15", "Q1": 7}])
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    importer.commit_import(db_session, df, mapping, dealership.id, user_id=None)

    customers = db_session.query(models.Customer).filter_by(phone="09177770003").all()
    assert len(customers) == 1  # matched by phone, no duplicate customer row created
    assert customers[0].id == c1.id


def test_internal_followup_is_strictly_one_per_survey(db_session, dealership):
    customer = make_customer(db_session, phone="09177770004")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 2})
    fu1 = models.InternalFollowUp(survey_id=survey.id, main_reason="هزینه")
    db_session.add(fu1)
    db_session.commit()

    from sqlalchemy.exc import IntegrityError
    import pytest
    fu2 = models.InternalFollowUp(survey_id=survey.id, main_reason="کیفیت خدمات")
    db_session.add(fu2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_duplicate_survey_answer_same_question_is_rejected_by_schema(db_session, dealership):
    customer = make_customer(db_session, phone="09177770005")
    survey = make_survey(db_session, customer, dealership, answers={"Q1": 5})
    from sqlalchemy.exc import IntegrityError
    import pytest
    db_session.add(models.SurveyAnswer(survey_id=survey.id, question_code="Q1", value_numeric=9))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_repeated_excel_import_across_two_files_same_row_not_duplicated(db_session, dealership):
    import pandas as pd
    from app import importer

    row = {"نام مشتری": "تکراری", "شماره تماس": "09177770006", "تاریخ مراجعه": "2026-08-20", "Q1": 6}
    mapping = {"نام مشتری": "customer_name", "شماره تماس": "phone", "تاریخ مراجعه": "survey_date", "Q1": "Q1"}
    r1 = importer.commit_import(db_session, pd.DataFrame([row]), mapping, dealership.id, user_id=None)
    r2 = importer.commit_import(db_session, pd.DataFrame([row]), mapping, dealership.id, user_id=None)
    assert r1["created"] == 1
    assert r2["created"] == 0
    assert db_session.query(models.Survey).filter_by(source="company_import").count() == 1
