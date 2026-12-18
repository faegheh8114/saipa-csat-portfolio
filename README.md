# Customer satisfaction and contact center platform

A web application for tracking customer satisfaction in a car dealership's
after-sales service. It scores the manufacturer's official CSI/CSAT survey,
compares the dealership with company-wide figures, runs correlation analysis,
and follows unhappy customers through to a corrective action. The UI is in
English, with Persian (RTL) as a second language.

## Why I built this

Most of the work at the dealership where I work is customer-facing, so we
need structured feedback on how customers experienced each step of the
service. We collect it by phone: after a visit we call the customer, go
through the manufacturer's questionnaire, and enter the answers into this
system. Because the answers are stored in one place and scored with the same
formula as the manufacturer's figures, the dealership can see satisfaction
per question and per month, compare itself with the company average, and
follow up on low scores instead of losing them in spreadsheets.

This repository is the public version. It runs on synthetic data and contains
no real customer information.

## Demo

There is no hosted demo at the moment. The repository can be deployed to
Render with its Blueprint (see [docs/configuration.md](docs/configuration.md#deployment-render)).
If I set one up, I will share the address and sign-in details on request,
because both demo accounts can create and edit records.

To run it yourself, follow
[Local installation and development](#local-installation-and-development)
below. Once signed in, try the Dashboard, then Satisfaction & KPI Analysis,
then Corrective Actions, and then switch to Persian from the top of the
sidebar.

## Screenshots

Taken from a local instance with synthetic seed data (English UI, admin role):

| Dashboard | Satisfaction & KPI Analysis | Corrective Actions |
|---|---|---|
| [![Dashboard](docs/screenshots/dashboard.png)](docs/screenshots/dashboard.png) | [![Satisfaction & KPI Analysis](docs/screenshots/analysis.png)](docs/screenshots/analysis.png) | [![Corrective Actions](docs/screenshots/corrective_actions.png)](docs/screenshots/corrective_actions.png) |

## The problem

A dealership that does warranty and service work has to track satisfaction
against the manufacturer's official survey, compare its numbers with the
company's, and deal with complaints before customers leave. When this lives
in spreadsheets and phone notebooks, the numbers are hard to trust and
complaints get lost.

So I wanted one place for all of it. The app does three things:

- Runs the official 18-question survey by phone, computes CSI/CSAT, and
  compares it with the manufacturer's published monthly figures.
- Turns every low-scoring survey into a follow-up and, if needed, a
  corrective action with a before and after measurement, so you can see
  whether the fix worked.
- Imports the day's completed service visits every morning and builds a call
  list, so every customer gets a short check-in call. Complaints from these
  calls go into the same follow-up process.

## Features

- Survey and reports: A call entry form for the 18 questions with
  conditional branching, one documented CSI/CSAT formula, monthly comparison
  with company figures, a per-question root-cause breakdown, and an
  11-section monthly management report. Excel import and export.
- Follow-ups and corrective actions: Low scores open a follow-up
  automatically. A follow-up can become a corrective action with an owner, a
  target KPI, and a measurement history.
- Contact center: Daily Excel ("ALT") import of service visits,
  deduplicated by admission number, a short call form for agents who make
  50+ calls a day, and a contact performance report.
- Quarterly KPI: Admin-only import of the company's quarterly KPI report
  (13 categories per dealership) and a read-only dashboard with history and
  quarter-over-quarter comparison.
- Cross-source analysis: For a chosen quarter, checks whether the same
  complaint shows up in the survey, the contact center, and the KPI data.
- Platform: Admin and staff roles checked on every route, Jalali dates on
  screen with Gregorian storage, and SQLite or PostgreSQL chosen by one
  environment variable.

## Technology

```
Browser
  ↓
FastAPI Application   (routers, RBAC dependencies, Jinja2 templates)
  ↓
SQLAlchemy ORM         (typed models, one source of truth per table)
  ↓
PostgreSQL Database    (SQLite in local dev/tests)
```

| Layer | Technology |
|---|---|
| API framework | FastAPI (Python 3.11) |
| ORM / database | SQLAlchemy 2.0 (typed `Mapped`/`mapped_column` models), SQLite (dev/test) or PostgreSQL (production) |
| Templates / UI | Jinja2, server-rendered, Persian/RTL, vendored Chart.js (no CDN dependency) |
| Auth | Cookie-based sessions (Starlette `SessionMiddleware`), `passlib`/`bcrypt` password hashing |
| Data import/export | pandas + openpyxl (Excel), custom validate-before-commit pipeline |
| Calendar | `jdatetime` (Jalali/Solar Hijri presentation layer) |
| Testing | pytest, `TestClient` (httpx), isolated per-test SQLite databases |
| CI | GitHub Actions, running the full suite on every push/PR to `main` |

### Repository layout

```
app/
├── main.py                FastAPI app, middleware, router registration, startup seed
├── config.py               Environment config (.env, DATABASE_URL/SECRET_KEY)
├── database.py              SQLAlchemy engine/session (SQLite dev, PostgreSQL via DATABASE_URL)
├── models.py                ORM models
├── question_bank.py         Official Q1-Q18 question bank — source of truth, never edited via UI
├── auth.py                  Password hashing + cookie-session auth + RBAC dependencies
├── analytics.py              Deterministic analytics: CSI/CSAT, gaps, root-cause, correlations
├── corrective_actions.py     Data-grounded corrective-action suggestion generator
├── cross_source_analysis.py  Evidence-grounded cross-source issue detection
├── importer.py               Official company-data Excel import (validate/preview/commit) + export
├── alt_importer.py           Daily ALT admissions Excel import (dedup by admission number)
├── quarterly_kpi_importer.py Quarterly company KPI Excel import (validate/preview/commit)
├── jalali.py                 Jalali (Solar Hijri) display/input conversion layer
├── seed.py                   Idempotent demo data
├── routers/                  One router per feature area
├── templates/                 Jinja2, Persian/RTL
└── static/                    CSS + vendored Chart.js
tests/                        pytest suite
docs/
├── architecture/overview.md  Deeper architecture + workflow diagrams
├── analytics_methodology.md  Statistical methodology and its limitations
├── configuration.md          Environment variables, demo mode, Render deployment
├── deployment.md              PostgreSQL + Windows/LAN deployment walkthrough
└── screenshots/               UI screenshots used above
```

## Design decisions

A few choices I made on purpose:

- The official survey questions are fixed in `question_bank.py` and cannot
  be edited from the UI.
- Official survey answers and internal follow-ups are in separate tables, so
  follow-ups never affect official scores.
- The manufacturer's exact CSI formula was not available, so I defined CSI as
  the mean of the 0–10 questions marked `include_in_csi`, and CSAT as
  `CSI × 10` as a percentage. The same formula is used for the dealership's
  calls and for imported company data. The company's own published figures
  are never recalculated.
- Every Excel import goes through validate, preview, and commit. Bad rows are
  reported and skipped.
- The cross-source analysis only raises an issue when there is a real survey
  or contact center complaint. A KPI value alone is not enough, because there
  is no documented threshold for what a KPI value means by itself.

## Statistics

The analytics use Spearman rank correlation, bootstrap confidence intervals,
and Bonferroni correction. Details, including denominators and limitations,
are in [`docs/analytics_methodology.md`](docs/analytics_methodology.md).

To check that these methods behave as expected, [`analysis/`](analysis/)
runs them on synthetic data where the true answer is known, once in detail
and then over 5,000 generated datasets. False-positive rates matched the
expected levels (about 5% per test, about 1% with Bonferroni). Bonferroni
lowered the chance of any false driver from 9.9% to 1.9%, but also lowered
detection of the weakest real driver from 84% to 62%. The 95% confidence
intervals contained the true value in 94–95% of datasets. These results are
about the methods, not about real customers. See
[`analysis/report.md`](analysis/report.md).

## Testing

```bash
# Python 3.11 (the pinned versions do not install on 3.13)
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

479 application tests pass (last checked locally), and CI runs them on every
push or PR to `main`. A separate CI job runs the 38 tests in `analysis/`.
The tests cover the CSI/CSAT formula, imports, the follow-up workflow, role
checks including direct URL access, Jalali dates, the cross-source engine,
and the statistics (Spearman results are checked against
`scipy.stats.spearmanr`). Each test uses its own temporary SQLite database.

## Security

- Every route checks the user's role on the server, not only in the UI.
- Passwords are hashed with bcrypt, and a test checks that demo passwords
  never appear in the logs.
- Session cookies are signed with `SECRET_KEY`. On Render the app refuses to
  start with a missing or default key.
- All data in the repository is synthetic. Uploaded Excel files go to a
  git-ignored `uploads/` folder.
- Database queries use SQLAlchemy's query builder, except two fixed
  `ALTER TABLE` statements at startup that take no user input.

That is enough for a small demo with people I trust. Nobody has audited it. There is no login rate limiting, no audit log of who viewed what,
and sessions last as long as the browser cookie.

## Known limitations

- No Alembic migrations yet; a small helper only handles added columns.
- Outside demo mode, the seeded `admin` and `staff1` accounts use well-known
  passwords. Whoever deploys it has to replace them.
- The Windows/LAN deployment steps are written down but have only been run
  on Linux so far (see [`docs/deployment.md`](docs/deployment.md)).
- Contact center agents use the `staff` role instead of a role of their own.

If I keep working on it, the next things would be Alembic, a separate role
for agents, a real Windows test, and harder synthetic data in `analysis/`
(drivers that are correlated or non-linear).

## Local installation and development

Python 3.11 is required; the pinned dependencies do not install on 3.13.

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8811
```

No environment variables are needed. The first run creates a local SQLite
database (`saipa_csat.db`) and seeds two accounts, `admin` and `staff1`,
about 25 demo customers with call history, company results, a corrective
action, and contact center records.

This README does not list passwords. To set your own, create a `.env` file
in the repository root (it is git-ignored) with `DEMO_MODE=true`,
`DEMO_ADMIN_PASSWORD`, `DEMO_STAFF_PASSWORD` and your own `SECRET_KEY`, and
start from a fresh database. Without `DEMO_MODE`, the accounts get the
development defaults from `app/seed.py`, which are public (they are in the
code and in older versions of this README), so never use them on a server
other people can reach.

All environment variables, demo mode, and the Render setup are described in
[`docs/configuration.md`](docs/configuration.md).

## Further documentation

- [`docs/architecture/overview.md`](docs/architecture/overview.md): request flow, roles, and the main workflows.
- [`docs/analytics_methodology.md`](docs/analytics_methodology.md): statistical methods and their limitations.
- [`docs/configuration.md`](docs/configuration.md): environment variables, demo mode, and Render deployment.
- [`docs/deployment.md`](docs/deployment.md): PostgreSQL, Windows/LAN deployment, backup and restore.
- [`analysis/report.md`](analysis/report.md): validation of the statistical methods on synthetic data.
