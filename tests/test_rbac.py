"""Section 14: authentication / authorization matrix — unauthenticated,
staff, and admin, including direct URL access and unauthorized POSTs."""
import pytest

from tests.conftest import login, make_customer

ADMIN_ONLY_GET = ["/admin/users", "/import", "/actions/new", "/comparison/company-result/new"]
SHARED_GET = ["/", "/customers", "/followups", "/actions", "/comparison", "/reports"]


@pytest.mark.parametrize("path", SHARED_GET + ADMIN_ONLY_GET)
def test_unauthenticated_user_is_redirected_to_login(client, path):
    resp = client.get(path, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


def test_unauthenticated_post_is_also_blocked(client):
    resp = client.post("/admin/users", data={"username": "x", "full_name": "x", "password": "x"}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/login"


@pytest.mark.parametrize("path", SHARED_GET)
def test_staff_can_access_shared_pages(client, staff_user, path):
    login(client, "staff1", "staff123")
    resp = client.get(path)
    assert resp.status_code == 200


@pytest.mark.parametrize("path", ADMIN_ONLY_GET)
def test_staff_is_forbidden_from_admin_only_pages_even_by_direct_url(client, staff_user, path):
    login(client, "staff1", "staff123")
    resp = client.get(path)
    assert resp.status_code == 403


def test_staff_cannot_create_corrective_action_via_direct_post(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.post("/actions/new", data={
        "title": "x", "problem": "x", "evidence": "x", "root_cause": "x",
        "action": "x", "owner": "x", "kpi_name": "x",
    })
    assert resp.status_code == 403


def test_staff_cannot_change_action_status_or_measure(client, staff_user, db_session):
    from app import models
    a = models.CorrectiveAction(title="t", problem="p", evidence="e", root_cause="r", action="a", owner="o", kpi_name="k")
    db_session.add(a)
    db_session.commit()
    db_session.refresh(a)

    login(client, "staff1", "staff123")
    resp1 = client.post(f"/actions/{a.id}/status", data={"status": "تکمیل شده"})
    assert resp1.status_code == 403
    resp2 = client.post(f"/actions/{a.id}/measure", data={"measured_date": "2026-08-01", "measured_value": "5"})
    assert resp2.status_code == 403


def test_staff_cannot_create_admin_user(client, staff_user):
    login(client, "staff1", "staff123")
    resp = client.post("/admin/users", data={"username": "newadmin", "full_name": "x", "password": "x", "role": "admin"})
    assert resp.status_code == 403


@pytest.mark.parametrize("path", SHARED_GET + ADMIN_ONLY_GET)
def test_admin_can_access_everything(client, admin_user, path):
    login(client, "admin", "admin123")
    resp = client.get(path)
    assert resp.status_code == 200


def test_wrong_password_is_rejected(client, admin_user):
    resp = login(client, "admin", "wrong-password")
    assert resp.status_code == 400


def test_inactive_user_cannot_log_in(client, db_session):
    from app import models
    from app.auth import hash_password
    u = models.User(username="disabled", full_name="x", role="staff", password_hash=hash_password("pw"), is_active=False)
    db_session.add(u)
    db_session.commit()
    resp = login(client, "disabled", "pw")
    assert resp.status_code == 400
    # and even if somehow logged in via session tampering, get_current_user must reject inactive users
    r2 = client.get("/", follow_redirects=False)
    assert r2.status_code == 303


def test_deactivated_admin_loses_access_immediately(client, admin_user, db_session):
    login(client, "admin", "admin123")
    assert client.get("/").status_code == 200
    admin_user.is_active = False
    db_session.commit()
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 303  # session cookie still valid, but the account is now inactive


def test_password_is_never_stored_in_plaintext(db_session, admin_user):
    assert admin_user.password_hash != "admin123"
    assert "admin123" not in admin_user.password_hash
    assert admin_user.password_hash.startswith("$2b$")  # bcrypt


def test_free_text_survey_field_is_html_escaped_not_executed(client, db_session, dealership, admin_user):
    login(client, "admin", "admin123")
    customer = make_customer(db_session, phone="09155550001")
    payload = "<script>alert(1)</script>"
    resp = client.post("/surveys/new", data={
        "customer_id": str(customer.id), "survey_date": "2026-08-01",
        "q_Q18": payload,
    }, follow_redirects=False)
    survey_id = int(resp.headers["location"].split("/")[-1])
    detail = client.get(f"/surveys/{survey_id}")
    assert "<script>alert(1)</script>" not in detail.text
    assert "&lt;script&gt;" in detail.text
