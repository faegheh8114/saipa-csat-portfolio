# Architecture Overview

This document expands on the condensed architecture section in the main
[README](../../README.md). It describes the request flow and the four
workflows that matter most: authentication/RBAC, the customer/survey
workflow, the Contact Center workflow, and the reporting pipeline.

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

In local development and in the test suite, the same stack runs against
SQLite instead of PostgreSQL — the switch is a single environment variable
(`DATABASE_URL`), not a code path. Expanded, a request looks like this:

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
SQLAlchemy ORM (app/models.py — typed Mapped/mapped_column models)
  ↓
Database (SQLite file in dev/test; PostgreSQL in production)
```

Nothing here is framework magic: every table has exactly one model, every
model has exactly one place that writes to it (documented inline in the
model or the relevant router), and the ORM layer is the only thing that
talks to the database — no raw SQL outside the one dialect-aware schema
migration helper in `app/main.py`.

## Authentication and RBAC

- **Session**: `starlette.middleware.sessions.SessionMiddleware` signs a
  cookie (`csat_session`) containing the logged-in user's ID, using
  `SECRET_KEY` from `app/config.py`. No server-side session store — the
  cookie itself is the session, cryptographically signed so it can't be
  forged without the secret.
- **Password storage**: `passlib`/`bcrypt` hashing (`app/auth.py`) — plain
  passwords are never stored or logged.
- **Two roles**: `admin` and `staff`. Two FastAPI dependencies gate every
  route:
  - `require_user` — any authenticated, active user; redirects to `/login`
    otherwise.
  - `require_admin` — `require_user`, plus a 403 if `role != "admin"`.
- **Route-level enforcement, not template-level hiding.** A staff user
  hitting an admin-only URL directly gets a 403, not a UI that merely
  hides the link — verified by a dedicated RBAC test matrix that includes
  direct-URL access attempts and unauthorized POSTs.
- **Contact Center scoping** is an additional, per-record filter layered on
  top of the same two roles (`_scope_to_role()` in
  `contact_center_router.py`): admins see every contact record, staff see
  only records assigned to them or still unassigned. This is authorization
  scoping, not a third role — the underlying role is still `staff`.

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
                 follow-up outcome — a distinct table, never merged into
                 official survey scoring)
                → optionally escalated into a Corrective Action
                    (owner, target KPI, baseline → measurement → target,
                     tracked to a real "did it work" answer)
```

The official company-side numbers follow a parallel but separate path: an
admin imports the company's Excel report (`/import`), which is validated
row-by-row (reject-not-clamp — invalid rows are reported and skipped) and
written as provenance `Survey`/`SurveyAnswer` rows tagged
`source="company_import"`. Exactly one function,
`analytics.upsert_monthly_company_result()`, ever writes the authoritative
`MonthlyCompanyResult` table that `/comparison` and `/reports` actually
read — so there is no second, divergent way a month's official result can
end up set.

## Contact Center workflow (proactive, ALT-report-driven)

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
    optional 0–10 score, free-text comment, and — only
    if "Dissatisfied" — a reason and an explanation)
      → satisfied / problem solved / needs follow-up / no answer
            → ContactRecord.status updated, nothing else happens
      → dissatisfied
            → reason + explanation are required (rejected otherwise)
            → a bare Survey row is created — no SurveyAnswer rows, csi/csat
              left None, source="daily_contact" — purely a host for the
              link into the existing follow-up pipeline
            → an InternalFollowUp is created automatically, using the
              *same* table and *same* /surveys/{id}/followup form the
              official survey path uses
            → completing that follow-up redirects back to the contact
              record, not into any official-survey page
```

The `source="daily_contact"` tag is what keeps this layer invisible to
official CSI/CSAT reporting: every CSI/CSAT-facing query filters explicitly
by survey source, so a daily-contact "survey" — which was never a survey,
just a hook — can never leak into an official number. This is enforced
structurally (verified by tests), not by convention.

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

Survey + ContactRecord +     →    cross_source_analysis.        → Cross-source analysis (/analysis) —
QuarterlyCompanyKPI +               analyze_period()                 evidence-grounded issue detection,
CorrectiveAction                                                     a KPI value alone never raises one
```

Every number on every page traces back to a specific query over stored
rows — there is no cached/precomputed aggregate table and no place where a
number is entered by hand into a report. The one deliberate exception is
`MonthlyCompanyResult`, which is *by design* the company's own published
number, entered or imported as-is and never recomputed by this app's
formula (see the README's Important engineering decisions section for why).

## Quarterly KPI and cross-source analysis

`QuarterlyCompanyKPI`/`QuarterlyCompanyKPIItem` (`app/quarterly_kpi_importer.py`,
imported via `/quarterly-kpi`) hold the company's own quarterly aggregate
scorecard per dealership — a header row plus 13 category rows per quarter —
following the same validate-before-commit import pattern as `importer.py`
and `alt_importer.py`. Like `MonthlyCompanyResult`, this table is never
recomputed by this app; `/quarterly-kpi/dashboard` displays it as raw
values only, since the project has no documented scale or direction for it.

`app/cross_source_analysis.py` (`/analysis`) reads this table alongside
`Survey`/`SurveyAnswer`/`InternalFollowUp` (both the official survey,
`source="direct_call"`, and the Contact Center, `source="daily_contact"`)
and `CorrectiveAction` to check whether the same complaint topic appears in
more than one of these independent sources for a given quarter. A Quarterly
KPI value is attached as supporting evidence once an issue already
qualifies this way — it is never the reason an issue is raised; that only
happens when a real recorded survey or Contact Center complaint exists for
the topic. An `AltAdmission` and its 1:1 `ContactRecord` are counted as a
single evidence source, not two.
