# Customer Satisfaction & Contact Center Platform

A bilingual (English-default, Persian/RTL-secondary) backend application
for automotive after-sales customer satisfaction management: official
CSI/CSAT survey scoring, statistical correlation analysis, cross-source
evidence detection, and corrective-action tracking.

This is a portfolio project. It models a realistic operational problem for
a dealership's service department — tracking customer satisfaction,
comparing it against a manufacturer's own figures, and following through
on dissatisfaction — rather than documenting an actual production
deployment. The UI defaults to English for an international/academic
audience, with Persian/RTL available as a secondary language via a
session-level switch (`app/i18n.py`).

## Demo

A hosted demo instance exists; its address and sign-in details are available
from the author on request. They are not published here because neither
account in this system (`admin`, `staff`) is a read-only role — both can
create or modify records (see `app/routers/customers.py`, `survey_router.py`,
`contact_center_router.py`).

**All data in the demo is synthetic** — seeded automatically on startup
(`app/seed.py`). This describes what the application seeds and how it
behaves; it is not a claim about the hosted instance's exact database
contents at any given moment.

To explore the application independently, follow the
[Local installation and development](#local-installation-and-development)
instructions below, which include the seeded local-development
credentials. These credentials are not valid against the hosted demo.

Suggested exploration path once signed in: **Dashboard** → **Satisfaction &
KPI Analysis** → **Corrective Actions** → switch to **Persian** (language
switcher, top of the sidebar) to see the same screens in RTL.

Any signed-in account can browse the Dashboard, Company Comparison,
Monthly Report, Quarterly KPI Dashboard, Satisfaction & KPI Analysis,
Follow-up Center, and Corrective Actions (viewing). Excel/ALT/Quarterly-KPI
import, user management, and creating or editing corrective actions
require the admin role.

## Screenshots

Captured from a locally-run instance with synthetic seed data (English UI, admin role):

| Dashboard | Satisfaction & KPI Analysis | Corrective Actions |
|---|---|---|
| [![Dashboard](docs/screenshots/dashboard.png)](docs/screenshots/dashboard.png) | [![Satisfaction & KPI Analysis](docs/screenshots/analysis.png)](docs/screenshots/analysis.png) | [![Corrective Actions](docs/screenshots/corrective_actions.png)](docs/screenshots/corrective_actions.png) |

## Problem and solution

Dealerships that perform warranty/service work typically need to track
customer satisfaction against a manufacturer's official survey, compare
their own numbers against company-wide figures, and act on dissatisfaction
before it becomes a lost customer. Left to spreadsheets and phone
notebooks, this produces numbers that can't be trusted and complaints that
fall through the cracks.

This project addresses that with one system that:

- Runs the official 18-question satisfaction survey over the phone,
  computes CSI/CSAT from the answers, and compares them against the
  manufacturer's own published monthly figures.
- Turns every dissatisfied, low-scoring survey into a tracked internal
  follow-up and, where appropriate, a corrective action with a
  before/after measurement — so "we fixed it" is a verifiable, computed
  outcome, not a status label.
- Adds a proactive layer: a daily import of completed service admissions
  builds a call queue so every customer who just had their car serviced
  gets a short satisfaction check-in call, with a dissatisfied answer
  feeding into the same follow-up/corrective-action pipeline rather than a
  second, disconnected one.

## Key features

**Official CSI/CSAT survey & reporting**
- Guided call-entry wizard through the 18-question survey, with correct
  conditional branching (e.g. a "no parts needed" answer skips the
  parts-cost question).
- CSI/CSAT computed with one documented formula, applied identically to
  the dealership's own calls and to imported company data.
- Company-vs-dealership comparison by month, gap analysis, per-question
  root-cause breakdown, and an 11-section monthly management report.
- Excel import for the company's monthly figures (reject-not-clamp
  validation — invalid rows are reported and skipped, never silently
  coerced) and Excel export of surveys/follow-ups/actions.

**Corrective action & follow-up workflow**
- Any survey below the satisfaction threshold automatically opens an
  internal follow-up case, kept in its own table, never mixed into
  official survey data.
- A follow-up can become a corrective action with an owner, a target KPI,
  and a baseline → measurement → target history.

**Customer Satisfaction Contact Center**
- Daily Excel ("ALT") import of just-completed service admissions, deduped
  by admission number, feeding a role-scoped contact queue.
- A quick call-logging form (agents may call 50+ customers a day) covering
  the call outcome and the first seven official survey questions, with
  additional fields — a follow-up flag and a dissatisfaction reason —
  shown only when relevant.
- A "dissatisfied" outcome opens an internal follow-up through the same
  pipeline as the official survey, with no effect on official CSI/CSAT
  numbers.
- A "Customer Contact Performance" report section (contacts completed,
  no-answer rate, satisfaction %, dissatisfaction reasons, follow-ups
  created).

**Quarterly Company KPI**
- Admin-only import of the company's quarterly KPI Excel report (13
  categories per dealership per quarter, plus an overall figure).
- A read-only dashboard showing imported values, quarterly history, and a
  quarter-over-quarter comparison — raw values only, no invented scale or
  interpretation.

**Cross-source analysis**
- A read-only page that checks whether the same complaint topic appears
  across the official survey, the Contact Center, and the Quarterly KPI
  data for a chosen quarter, reporting direct/supporting/historical
  evidence plus any already-tracked corrective action.

**Platform**
- Role-based access control (admin/staff), enforced at the route level and
  covered by an RBAC test matrix including direct-URL access attempts.
- Dates are stored in Gregorian and rendered in Jalali (Solar Hijri)
  wherever staff see them, with a documented rule for the one ambiguous
  case (a Jalali month spanning two Gregorian months).
- Environment-based configuration (SQLite for local dev/tests, PostgreSQL
  for production) switched by one environment variable.

## Architecture and technology stack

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

A deeper breakdown — request flow, authentication/RBAC, and the main
workflows — is in [`docs/architecture/overview.md`](docs/architecture/overview.md).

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
├── deployment.md              PostgreSQL + Windows/LAN deployment walkthrough
└── screenshots/               UI screenshots used above
```

## Important engineering decisions

- **Official survey is immutable data, not configuration.**
  `question_bank.py` defines Q1–Q18 exactly as specified. There is no admin
  UI to edit it.
- **Internal vs. official data are separate tables.** `SurveyAnswer` holds
  only official answers; `InternalFollowUp` is a distinct table, populated
  only when a survey triggers the low-score flow, and is never merged into
  official survey scoring.
- **CSI/CSAT formula is a documented assumption.** The manufacturer's exact
  published formula was not available, so CSI is defined as the mean of
  the applicable 0–10 questions marked `include_in_csi` in
  `question_bank.py`, and CSAT as `CSI × 10` as a percentage — applied
  identically to the dealership's own calls and to imported company data
  so the comparison stays apples-to-apples. Company-side CSI/CSAT figures
  are the company's own published numbers and are never recomputed by this
  formula.
- **Validation-before-commit on every import.** Excel imports (official
  monthly results, daily ALT admissions, quarterly KPI) go through a
  validate → preview → explicit commit pipeline; rows that fail validation
  are reported and skipped, never silently coerced.
- **Role-based access control at the route level.** `require_user`/
  `require_admin` FastAPI dependencies gate every route — not just hidden
  in the UI — and are covered by a direct-URL-access RBAC test matrix.
- **Cross-source evidence, not threshold alarms.** The cross-source
  analysis engine treats a Quarterly KPI value as supporting evidence
  only, never as the sole reason an issue is raised — an issue surfaces
  only when a real survey or Contact Center complaint exists for it,
  since the project has no documented threshold for what a given KPI
  value means on its own.

## Analytics methodology

Statistical analysis (Spearman rank correlation, bootstrap confidence
intervals, Bonferroni multiple-comparison correction) is documented in
full, including denominators, eligibility rules, and disclosed
limitations, in
[`docs/analytics_methodology.md`](docs/analytics_methodology.md).

## Independent statistical analysis (synthetic data)

A separate, self-contained exercise in [`analysis/`](analysis/) checks the
statistical methods above against **synthetic** data whose true structure
is known: four indicators that drive overall satisfaction, two that do not,
and a group shift for one vehicle model. It works at two levels:

- one generated dataset, analysed in full (correlation, regression,
  diagnostics, group comparison, trend);
- 5,000 independently generated datasets, to measure how often the methods
  report false effects, detect real ones, and cover the true value with
  their confidence intervals.

Main results on this generator: false-positive rates match their nominal
levels (about 5% per test uncorrected, about 1% with Bonferroni); the
correction lowers the chance of any false driver from 9.9% to 1.9% but also
lowers detection of the weakest true driver from 84% to 62%; 95% confidence
intervals contain the true coefficient in 94–95% of datasets.

None of these numbers is a finding about real customers or a real
dealership. Nothing in this repository trains or deploys a machine-learning
model; `analysis/` uses classical hypothesis tests and regression only. See
[`analysis/report.md`](analysis/report.md) for the write-up and
[`analysis/README.md`](analysis/README.md) to reproduce it.

## Testing

```bash
# Python 3.11 (the pinned versions do not install on 3.13)
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

**454 application tests, all passing** (last verified locally; CI runs the
same suite on every push/PR to `main`). A separate CI job runs the 38 tests
in `analysis/` with that folder's own pinned requirements. The application
tests cover the CSI/CSAT formula's edge cases,
conditional-question analytics, company-vs-dealership comparison, Excel
import/export validation, the follow-up/corrective-action workflow, RBAC
(including direct-URL access), the Jalali conversion layer, the ALT
import/dedup pipeline, multi-user database session isolation, the
quarterly KPI importer/dashboard, the cross-source evidence engine,
`DEMO_MODE`'s fail-fast credential checks, and the statistics layer
(Spearman correlation against an independent `scipy.stats.spearmanr`
reference, bootstrap CI determinism, and the Bonferroni correction). See
[`docs/analytics_methodology.md`](docs/analytics_methodology.md) for the
full statistical methodology.

Each test uses its own throwaway SQLite database, never the dev database.

## Security & privacy

- **Role-based access control is enforced at the route level**
  (`require_user`/`require_admin` FastAPI dependencies), not just hidden in
  the UI, and covered by an RBAC test matrix that includes direct-URL
  access attempts by a lower-privileged role.
- **Passwords are hashed with `bcrypt`** (via `passlib`) — never stored or
  logged in plain text; `tests/test_demo_mode_seed.py` specifically asserts
  the demo passwords never appear in application log output.
- **Session cookies are signed** with `SECRET_KEY` (Starlette
  `SessionMiddleware`); the app logs a startup warning whenever it is still
  running on the default development secret, since a known secret lets
  anyone forge a session cookie.
- **No real customer data is checked into this repository.** The seeded
  demo data in `app/seed.py` (customer names, vehicle models, call
  outcomes) is synthetic, generated at startup, and never derived from a
  real dealership's records. Excel files imported through the UI are
  written to a local, git-ignored `uploads/` directory (`app/importer.py`,
  `app/alt_importer.py`) — never committed to version control.
- **`DEMO_MODE`** (see the environment-variable table above) exists
  specifically to harden a public-facing deployment: it refuses to start
  with a missing demo password instead of silently falling back to an
  insecure default, and it hides the OpenAPI docs so the full route/model
  schema isn't publicly browsable.
- All request-handling database queries go through SQLAlchemy's query
  builder (`select(...)`), never raw string-built SQL. The one exception
  is two fixed `ALTER TABLE` statements in `main.py`'s startup migration
  helper, which take no request or user input.

This is an appropriate posture for a small-scale, trusted-user demo
project, not a claim of audited, production-grade security — see **Known
limitations** below for what's explicitly out of scope.

## Known limitations

- **No Alembic migrations.** Only the specific additive columns introduced
  so far are handled via a lightweight in-code migration helper. A real
  schema-change history (renames, drops, non-nullable additions) would
  need proper migration tooling before this scales past a single
  deployment's database.
- **No default-credential enforcement outside `DEMO_MODE`.** The seeded
  `admin`/`staff1` accounts are created with well-known passwords whenever
  they don't already exist, by design, so a fresh install always has a
  working login. Creating a private admin and deactivating the defaults
  before go-live is an operational responsibility, not something the app
  enforces.
- **Windows/LAN deployment is procedurally documented but not fully
  verified.** The PostgreSQL steps were executed end-to-end on Linux; the
  Windows-specific commands and multi-PC behavior have not been run
  against a real Windows server or a second physical client machine. See
  [`docs/deployment.md`](docs/deployment.md) for exact verification status.
- **Contact agent permissions share the `staff` role** rather than a
  dedicated third role, since staff already can't import ALT files or
  touch official CSI/CSAT data — but staff also retain the broader
  dashboard/report access the original system already granted them.
- **Not penetration-tested or audited.** See **Security & privacy** above
  for what is implemented; specifically missing: rate limiting on login, a
  per-view audit log, and a session expiry shorter than the browser's own
  cookie lifetime.

## Possible next steps

Grounded in the gaps above, not a roadmap of invented features:

- Replace the in-code migration helper with Alembic once the schema needs
  its first non-additive change (a rename or a drop).
- Give Contact Center agents their own role instead of sharing `staff`,
  now that the permission boundary between the two is clear from running
  the system rather than just designed on paper.
- Run the documented Windows/LAN deployment steps against an actual
  Windows server and a second physical client, closing the one deployment
  path that's written down but not yet verified end-to-end.
- Extend the independent validation in [`analysis/`](analysis/) — currently
  one generator with independent, linear drivers — with generators whose
  drivers are correlated with each other or act non-linearly, to see where
  the same methods stop recovering the known structure.

## Local installation and development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8811
```

No environment variables are required for local development — with
nothing set, the app falls back to a local SQLite file
(`saipa_csat.db`) and a development session secret. First run auto-creates
the database and seeds demo data:

- Admin: `admin` / `admin123`
- Staff: `staff1` / `staff123`
- ~25 demo customers with call history, some flagged low-score with
  follow-ups, demo company results, an example corrective action with a
  measurement history, and demo ALT admissions/contact records covering
  each contact-queue status.

These are local-development seed credentials only — they are not valid
against the hosted demo (see **Demo** above), and should be
changed before any real deployment.

Configuration is centralized in `app/config.py`, which loads an optional
`.env` file:

| Variable       | Purpose                       | Default (if unset)                   |
|----------------|--------------------------------|----------------------------------------|
| `DATABASE_URL` | SQLAlchemy connection string  | `sqlite:///./saipa_csat.db`            |
| `SECRET_KEY`   | Session cookie signing key    | `dev-secret-change-me-in-production`   |
| `DEMO_MODE`    | Public-demo hardening (see below) | off |
| `DEMO_ADMIN_PASSWORD` / `DEMO_STAFF_PASSWORD` | Required only if `DEMO_MODE` is on | unset |
| `DISABLE_API_DOCS` | Hide `/docs`, `/redoc`, `/openapi.json` | off (forced on whenever `DEMO_MODE` is on) |

A real environment variable always wins over `.env`; `.env` is entirely
optional. A bare `postgres://` URL is automatically rewritten to
`postgresql://`, which SQLAlchemy 2.x requires.

`DEMO_MODE` only matters for a publicly-reachable instance: with it on,
`app/seed.py` refuses to start unless `DEMO_ADMIN_PASSWORD` and
`DEMO_STAFF_PASSWORD` are both set — it will not silently fall back to the
hardcoded `admin123`/`staff123` local-dev passwords — and the app hides its
OpenAPI docs. Locally, none of this applies: leave it unset.

## Further documentation

- [`docs/architecture/overview.md`](docs/architecture/overview.md) — request flow, RBAC, and the main workflows in detail.
- [`docs/analytics_methodology.md`](docs/analytics_methodology.md) — statistical methodology and disclosed limitations.
- [`docs/deployment.md`](docs/deployment.md) — PostgreSQL setup, Windows/LAN multi-user deployment, backup/restore, and operational recovery.
- [`analysis/report.md`](analysis/report.md) — independent statistical methodology validation on synthetic data ([`analysis/README.md`](analysis/README.md) to reproduce).
