# Architecture overview

This page goes into more detail than the [README](../../README.md). It covers
how a request moves through the app and the four main workflows: login and
roles, the customer survey, the contact center, and reporting.

## Layered request flow

```
Browser
  ↓
FastAPI Application
  ↓
SQLAlchemy ORM
  ↓
PostgreSQL Database
```

Locally and in the tests, the same stack runs on SQLite instead of
PostgreSQL. Switching is just the `DATABASE_URL` environment variable; there
is no separate code path. In more detail, a request looks like this:

```
Browser (bilingual EN-default/FA-secondary HTML forms, no client-side framework)
  ↓ HTTP request (session cookie attached)
FastAPI Application
  ├── SessionMiddleware            verifies/decodes the signed session cookie
  ├── Router                       one module per feature area (app/routers/)
  ├── RBAC dependency              require_user / require_admin (app/auth.py)
  ├── Route handler                reads form/query data, calls into:
  │     ├── analytics.py           CSI/CSAT, gaps, root-cause, correlations
  │     ├── corrective_actions.py  evidence-grounded recommendation generator
  │     ├── importer.py / alt_importer.py   validate-before-commit Excel import
  │     └── jalali.py              Gregorian ⇄ Jalali conversion at the boundary
  └── Jinja2 template               server-rendered HTML response
        ↓
SQLAlchemy ORM (app/models.py, typed Mapped/mapped_column models)
  ↓
Database (SQLite file in dev/test; PostgreSQL in production)
```

I tried to keep this simple. Every table has one model, every model has one
place in the code that writes to it (noted in the model or its router), and
only the ORM talks to the database. The only raw SQL is in the small schema
migration helper in `app/main.py`.

## Authentication and RBAC

- Sessions: Starlette's `SessionMiddleware` signs a cookie (`csat_session`)
  that holds the user's ID, using `SECRET_KEY` from `app/config.py`. There is
  no server-side session store. The cookie is the session, and it can't be
  forged without the secret.
- Passwords are hashed with `passlib`/`bcrypt` (`app/auth.py`) and are never
  stored or logged in plain text.
- There are two roles, `admin` and `staff`, and two FastAPI dependencies
  guard every route:
  - `require_user`: any logged-in, active user. Everyone else is sent to
    `/login`.
  - `require_admin`: the same, plus a 403 if the role is not `admin`.
- The check happens on the route, not in the template. If a staff user opens
  an admin URL directly, they get a 403. The RBAC tests cover this, including
  direct URL access and unauthorized POST requests.
- The contact center adds a filter per record on top of the same two roles
  (`_scope_to_role()` in `contact_center_router.py`). Admins see every
  contact record; staff only see records assigned to them or not assigned
  yet. It is not a third role, just a narrower view for `staff`.

## Customer / survey workflow

```
Staff logs in
  → picks or creates a Customer               (/customers, /customers/new)
  → starts a Survey                            (/surveys/new)
      → answers Q1–Q18 one at a time            (question_bank.py, conditional
                                                  skip logic for Q7→Q8, Q9→Q9b/Q10)
      → analytics.compute_csi_csat() computes CSI/CSAT from the answers
      → any core question below the low-score threshold
            → Survey.is_low_score = True
            → redirect into the Internal Follow-up form
                (InternalFollowUp: dissatisfaction reason, action taken,
                 follow-up outcome; separate table, never merged into
                 official survey scoring)
                → optionally escalated into a Corrective Action
                    (owner, target KPI, baseline → measurement → target,
                     tracked to a real "did it work" answer)
```

The company's official numbers take a separate path. An admin imports the
company's Excel report (`/import`). Each row is validated, and invalid rows
are reported and skipped rather than adjusted. Valid rows are stored as
`Survey`/`SurveyAnswer` rows with `source="company_import"`. Only one
function, `analytics.upsert_monthly_company_result()`, writes the
`MonthlyCompanyResult` table that `/comparison` and `/reports` read, so there
is only one way a month's official result can be set.

## Contact center workflow (driven by the daily ALT report)

```
Admin imports the daily ALT admissions report      (/contact-center/import)
  → alt_importer.validate()                          same validate-before-commit
                                                       pattern as the official import
  → alt_importer.commit_import()
      → dedup by admission_number (a re-imported or multi-day file
        never creates duplicate queue entries)
      → each new AltAdmission auto-creates a ContactRecord
        (status = "Pending Contact")

Call center staff work the queue                    (/contact-center)
  → open a ContactRecord                              (/contact-center/{id})
  → submit the short call form (5 fields: call result,
    optional 0–10 score, free-text comment, and, only
    if "Dissatisfied", a reason and an explanation)
      → satisfied / problem solved / needs follow-up / no answer
            → ContactRecord.status updated, nothing else happens
      → dissatisfied
            → reason + explanation are required (rejected otherwise)
            → a bare Survey row is created: no SurveyAnswer rows, csi/csat
              left None, source="daily_contact", only a host for the
              link into the existing follow-up pipeline
            → an InternalFollowUp is created automatically, using the
              *same* table and *same* /surveys/{id}/followup form the
              official survey path uses
            → completing that follow-up redirects back to the contact
              record, not into any official-survey page
```

The `source="daily_contact"` tag keeps this out of official CSI/CSAT
reporting. Every query behind a CSI/CSAT number filters by survey source, so
a daily-contact "survey" (which is really just a hook for the follow-up) can
never end up in an official figure. Tests check this.

## Reporting pipeline

```
Raw data                          Aggregation                     Presentation
─────────                         ────────────                    ────────────
Survey + SurveyAnswer        →    analytics.compute_csi_csat()  → Dashboard (/)
  (source=direct_call)             analytics.overview_metrics()    per-question breakdown,
                                    analytics.question_averages()   root-cause views, trend chart

Survey + SurveyAnswer        →    analytics.company_monthly_    → Comparison (/comparison)
  (source=company_import)          aggregate_from_import()          company vs. dealership,
                                                                     gap direction, largest gaps

MonthlyCompanyResult         →    read directly, never              Monthly report (/reports)
                                    recomputed                       11 management sections

InternalFollowUp +           →    analytics.dissatisfaction_    → Follow-up center (/followups)
CorrectiveAction                   reasons(), corrective_actions.*   due/overdue/resolved buckets,
                                                                     corrective-action board

AltAdmission + ContactRecord →    analytics.contact_center_     → Monthly report's "Customer
                                    performance()                    Contact Performance" section
                                                                     + the live queue (/contact-center)

QuarterlyCompanyKPI +        →    read directly, never           → Quarterly KPI dashboard
QuarterlyCompanyKPIItem            recomputed                        (/quarterly-kpi/dashboard)

Survey + ContactRecord +     →    cross_source_analysis.        → Cross-source analysis (/analysis):
QuarterlyCompanyKPI +               analyze_period()                 evidence-grounded issue detection,
CorrectiveAction                                                     a KPI value alone never raises one
```

Every number on every page comes from a query over stored rows. There is no
precomputed summary table, and nobody types a number into a report by hand.
The one exception is `MonthlyCompanyResult`, which holds the company's own
published figure. It is imported as it is and never recalculated with this
app's formula (the README's Design decisions section explains why).

## Quarterly KPI and cross-source analysis

`QuarterlyCompanyKPI` and `QuarterlyCompanyKPIItem`
(`app/quarterly_kpi_importer.py`, imported at `/quarterly-kpi`) hold the
company's quarterly scorecard for each dealership: one header row and 13
category rows per quarter. The import works the same way as `importer.py`
and `alt_importer.py` (validate, then commit). Like `MonthlyCompanyResult`,
the app never recalculates these values. `/quarterly-kpi/dashboard` shows
them as raw numbers, because I don't have a documented scale or direction
for them.

`app/cross_source_analysis.py` (`/analysis`) reads this table together with
`Survey`, `SurveyAnswer` and `InternalFollowUp` (from both the official
survey, `source="direct_call"`, and the contact center,
`source="daily_contact"`) and `CorrectiveAction`. For a given quarter, it
checks whether the same complaint topic shows up in more than one of these
sources. A KPI value is only added as supporting evidence once an issue has
already been found this way. It is never the reason an issue is raised; that
needs an actual survey or contact center complaint about the topic. An
`AltAdmission` and its matching `ContactRecord` count as one source, not
two.
