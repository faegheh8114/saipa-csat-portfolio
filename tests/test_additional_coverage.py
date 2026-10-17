"""Coverage added after reconciling with a parallel snapshot of this same
repo: only the specific gaps confirmed missing from the existing 154 tests
(verified by grep across the whole suite before writing these), not a
re-statement of anything already covered elsewhere.

- Admin self-deactivation guard (app/routers/admin_router.py toggle_user)
- Excel column auto-mapping (app/importer.py suggest_mapping)
- User.username uniqueness constraint (app/models.py)
- overview_metrics() satisfaction/dissatisfaction boundary thresholds
  (compute_csi_csat's zero-score handling is already covered by
  test_csi_csat.py; this is the separate aggregate-level >=7 / <6 cutoff)
"""
import pandas as pd
import pytest
from sqlalchemy.exc import IntegrityError

from app import models
from app.analytics import overview_metrics
from app.auth import hash_password
from app.importer import suggest_mapping
from tests.conftest import login, make_customer, make_survey


# ------------------------------------------------------- admin self-deactivation

def test_admin_cannot_deactivate_own_account(client, db_session, admin_user):
    login(client, "admin", "admin123")
    client.post(f"/admin/users/{admin_user.id}/toggle", follow_redirects=False)

    db_session.refresh(admin_user)
    assert admin_user.is_active is True


def test_admin_can_deactivate_a_different_user(client, db_session, admin_user, staff_user):
    login(client, "admin", "admin123")
    client.post(f"/admin/users/{staff_user.id}/toggle", follow_redirects=False)

    db_session.refresh(staff_user)
    assert staff_user.is_active is False


# ------------------------------------------------------------- suggest_mapping

def test_suggest_mapping_matches_persian_column_keywords():
    df = pd.DataFrame(columns=["نام مشتری", "شماره تماس", "تاریخ مراجعه"])
    mapping = suggest_mapping(df)
    assert mapping["نام مشتری"] == "customer_name"
    assert mapping["شماره تماس"] == "phone"
    assert mapping["تاریخ مراجعه"] == "survey_date"


def test_suggest_mapping_matches_question_code_column_exactly():
    df = pd.DataFrame(columns=["Q1", "Q13"])
    mapping = suggest_mapping(df)
    assert mapping["Q1"] == "Q1"
    assert mapping["Q13"] == "Q13"


def test_suggest_mapping_matches_question_short_label():
    df = pd.DataFrame(columns=["رضایت کلی"])  # Q1's short_label
    mapping = suggest_mapping(df)
    assert mapping["رضایت کلی"] == "Q1"


def test_suggest_mapping_leaves_unrecognized_column_unmapped():
    # Must share no substring with any lookup keyword (e.g. "نام" is a
    # substring of many unrelated Persian words, including "unrelated" itself).
    df = pd.DataFrame(columns=["XYZ123"])
    mapping = suggest_mapping(df)
    assert mapping["XYZ123"] == ""


# --------------------------------------------------------------- username uniqueness

def test_username_must_be_unique(db_session):
    db_session.add(models.User(username="dup_user", full_name="A", password_hash=hash_password("x")))
    db_session.commit()

    db_session.add(models.User(username="dup_user", full_name="B", password_hash=hash_password("y")))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# -------------------------------------------------------- overview_metrics thresholds

def test_overview_satisfaction_pct_boundary_is_csi_gte_7(db_session, dealership):
    customers = [make_customer(db_session, phone=f"0910000010{i}") for i in range(2)]
    surveys = [
        make_survey(db_session, customers[0], dealership, answers={"Q1": 7.0}),   # exactly 7 -> counts
        make_survey(db_session, customers[1], dealership, answers={"Q1": 6.9}),   # just under -> does not
    ]
    metrics = overview_metrics(db_session, surveys)
    assert metrics["satisfaction_pct"] == 50.0


def test_overview_dissatisfaction_pct_boundary_is_csi_lt_6(db_session, dealership):
    customers = [make_customer(db_session, phone=f"0910000011{i}") for i in range(2)]
    surveys = [
        make_survey(db_session, customers[0], dealership, answers={"Q1": 5.9}),   # under 6 -> counts
        make_survey(db_session, customers[1], dealership, answers={"Q1": 6.0}),   # exactly 6 -> does not
    ]
    metrics = overview_metrics(db_session, surveys)
    assert metrics["dissatisfaction_pct"] == 50.0


def test_overview_metrics_empty_survey_list_returns_none_not_zero(db_session):
    metrics = overview_metrics(db_session, [])
    assert metrics["n_customers"] == 0
    assert metrics["csi"] is None
    assert metrics["satisfaction_pct"] is None
    assert metrics["dissatisfaction_pct"] is None
