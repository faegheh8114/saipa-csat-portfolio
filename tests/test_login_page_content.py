"""Regression coverage for the portfolio-demo login-page content added for
first-time (unauthenticated) university-reviewer visitors:

  - A concise project description and synthetic-data notice.
  - An honest "how to get access" message that names NO credentials -
    neither account in this system is genuinely read-only (admin has full
    access; staff can still create customers/surveys/follow-ups/contact
    records - see app/routers/customers.py, survey_router.py,
    contact_center_router.py), so neither is safe to publish on a public
    login page.
  - English remains the default; Persian/RTL remains correct.
"""
from tests.conftest import set_lang

DEMO_PASSWORDS = ["admin123", "staff123"]  # must never appear on the public login page


def test_english_login_page_has_project_description_and_no_credentials(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    text = resp.text
    assert "portfolio demonstration" in text
    assert "synthetic" in text.lower()
    assert "README" in text
    for secret in DEMO_PASSWORDS:
        assert secret not in text


def test_persian_login_page_has_project_description_and_no_credentials(client):
    set_lang(client, "fa")
    resp = client.get("/login")
    assert resp.status_code == 200
    text = resp.text
    assert resp.headers  # sanity: response actually returned
    assert "نمونه‌کار" in text  # "portfolio piece"
    assert "مصنوعی" in text  # "synthetic"
    assert "README" in text
    for secret in DEMO_PASSWORDS:
        assert secret not in text


def test_login_page_is_english_by_default(client):
    resp = client.get("/login")
    assert 'lang="en"' in resp.text
    assert 'dir="ltr"' in resp.text
    assert "Customer Satisfaction System" in resp.text


def test_login_page_persian_uses_rtl(client):
    set_lang(client, "fa")
    resp = client.get("/login")
    assert 'lang="fa"' in resp.text
    assert 'dir="rtl"' in resp.text
