# Deployment Guide: PostgreSQL + Local Network (LAN)

This document covers running the application beyond local development: a
PostgreSQL production database, and a single server PC serving several
client PCs over a local network. For local development with SQLite, see
the [README](../README.md#local-installation-and-development).

> **Verification status.** The PostgreSQL steps were executed end-to-end
> against a real PostgreSQL 16 instance on Linux (table creation, login,
> dashboard, Contact Center call flows, a process restart to confirm data
> persistence, and a PostgreSQL restart to confirm `pool_pre_ping`
> recovery — all succeeded with no manual intervention). The
> Windows-specific commands (PowerShell syntax, `New-NetFirewallRule`,
> Task Scheduler) are standard and documented, but have **not** been
> executed against a real Windows server or a second physical client PC
> in this environment. Treat the first on-site run as the actual first
> test of the Windows/LAN-specific steps, and the Multi-PC verification
> checklist below as a to-do list, not a report of completed checks.

## PostgreSQL production setup (Windows-oriented walkthrough)

The app runs on SQLite by default and switches to PostgreSQL purely by
setting `DATABASE_URL` — no code changes needed. `psycopg2-binary` (the
PostgreSQL driver) is already in `requirements.txt`. This walkthrough
assumes no prior PostgreSQL administration experience.

**1. Install PostgreSQL on the server PC.** Download the Windows installer
from [postgresql.org/download/windows](https://www.postgresql.org/download/windows/)
and run it. Keep the default port (`5432`) and remember the password you
set for the `postgres` superuser during setup — you won't use that account
for the app itself, but you'll need it once, next.

**2. Create a database and a dedicated login role for the app.** Open
"SQL Shell (psql)" from the Start menu (it will prompt for the server,
database, port, username — accept the defaults, then enter the `postgres`
password from step 1), and run:

```sql
CREATE ROLE saipa_user WITH LOGIN PASSWORD 'CHANGE_ME_TO_A_REAL_PASSWORD';
CREATE DATABASE saipa_csat OWNER saipa_user;
GRANT ALL PRIVILEGES ON DATABASE saipa_csat TO saipa_user;
```

Don't reuse the `postgres` superuser for the running application — a
dedicated, lower-privilege role limits the blast radius of any bug or
compromise to this one database.

**3. Test the connection** (optional, but confirms steps 1–2 worked before
touching the app):

```powershell
psql -h localhost -U saipa_user -d saipa_csat
# enter the password from step 2 when prompted; \q to quit
```

**4. Set `DATABASE_URL`.** Copy `.env.example` to `.env` in the project
folder and set:

```
DATABASE_URL=postgresql+psycopg2://saipa_user:CHANGE_ME_TO_A_REAL_PASSWORD@localhost:5432/saipa_csat
SECRET_KEY=<a long random value — see below>
```

Generate the secret key with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

**5. Start the app once.** There is no migration tool (no Alembic) in this
project, so this must be against a **fresh, empty** PostgreSQL database —
startup calls `Base.metadata.create_all()`, which creates every table from
`app/models.py` that doesn't already exist (it never alters or drops an
existing table, and won't detect a column-type mismatch — see the
README's Known limitations), and then runs `seed.run_seed()` (safe to run
on every startup; it only inserts demo data when the relevant tables are
empty, so restarting the app never re-seeds or duplicates data).

**6. Change the seeded admin/staff demo passwords immediately** — they are
publicly documented in the README and must never be used as-is once real
customer data is entered.

## Running on a Local Network (Multi-User LAN Deployment)

The intended deployment is one server PC running both PostgreSQL and the
FastAPI application, with other PCs on the same network reaching it through
a plain web browser — no Python, PostgreSQL, or a copy of this repository
needed on those other machines:

```
                ┌─────────────────────┐
                │     PostgreSQL      │
                │   Shared Database   │
                └──────────┬──────────┘
                           │
                ┌──────────▼──────────┐
                │    FastAPI Server   │
                │    0.0.0.0:8811     │
                └──────────┬──────────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
       Computer 1       Computer 2       Computer 3
       (browser)        (browser)        (browser)
```

Request flow: `Browser → FastAPI → SQLAlchemy → PostgreSQL`. Every browser
request is independently authenticated (session cookie) and gets its own
database session (see Multi-user database sessions below) — this is the
same request-handling code whether one person or several are using it at
once; nothing here is deployment-specific application logic.

**Server PC** needs: Python, PostgreSQL, this repository, `.env` configured
as above.
**Client PCs** need: only a web browser and network access to the server —
nothing else is installed on them.

### Setup steps (Windows PowerShell commands where relevant)

0. **Install Git** (from [git-scm.com](https://git-scm.com/download/win)) only
   if you plan to `git clone` the repository. If you instead receive the
   project as a folder/zip, copying it onto the server PC works exactly the
   same way — Git itself is not a runtime dependency of the application.
1. **Install Python** on the server PC — **3.11 or newer** (this project is
   tested against 3.11 in CI; all pinned dependencies in `requirements.txt`
   support 3.11–3.12). Get it from
   [python.org](https://www.python.org/downloads/windows/) and check "Add
   python.exe to PATH" during install.
2. **Clone (or copy) the repository** onto the server PC, into a permanent
   location such as `C:\Apps\saipa-csat` — avoid a temporary/Downloads
   folder, USB drive, or network share, since the app and its SQLite/upload
   files (if used) need a stable path that survives reboots.
3. **Create a virtual environment** (run these from inside the project
   folder — `cd` there first):
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
4. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
5. **Install and configure PostgreSQL** — see the walkthrough above.
6. **Create the database** — see the walkthrough above.
7. **Create `.env`** — copy `.env.example` to `.env` and fill in
   `DATABASE_URL`/`SECRET_KEY` as above.
8. **Run the server bound to the network interface, not just localhost**
   (from inside the project folder, with the virtual environment active):
   ```powershell
   uvicorn app.main:app --host 0.0.0.0 --port 8811
   ```
   Do **not** add `--reload` for this — it's a development convenience
   (auto-restarts the process on every file save) that has no place in a
   deployment other people are actively using.
9. **Find the server PC's local IPv4 address:**
   ```powershell
   ipconfig
   ```
   Look for "IPv4 Address" under the active network adapter (e.g.
   `192.168.1.100`).
10. **Allow the port through Windows Firewall**, if the other PCs can't
    reach it (run as Administrator). This rule is scoped to TCP port 8811
    only, and to the "Private" network profile (a typical home/office LAN
    is Private, not Public) — not a blanket allow rule:
    ```powershell
    New-NetFirewallRule -DisplayName "Saipa CSAT (8811)" -Direction Inbound -Protocol TCP -LocalPort 8811 -Profile Private -Action Allow
    ```
11. **From another computer on the same network**, open a browser to:
    ```
    http://SERVER_IP:8811
    ```
    e.g. `http://192.168.1.100:8811` — using the IP address found in step 9.

**This is a LAN-only setup.** The server is not exposed to the public
internet in this phase — `0.0.0.0` here means "reachable from other
machines on this local network," not "reachable from anywhere." Exposing
it beyond the LAN (port forwarding, a public IP, a reverse proxy on the
internet) is a separate decision with its own security requirements (HTTPS,
a non-default `SECRET_KEY`, hardened firewall rules) not addressed here.

### 127.0.0.1 vs. localhost vs. 0.0.0.0 vs. a LAN IP address (for beginners)

These four addresses look similar but mean different things, and mixing
them up is the single most common reason "it works on the server but not
from another PC":

- **`127.0.0.1`** and **`localhost`** both mean "this same computer, talking
  to itself." A browser open on the server PC can reach the app at
  `http://localhost:8811`, but a browser on any *other* PC cannot — from
  their point of view, `localhost` means *them*, not the server.
- **`0.0.0.0`** is not an address you ever put in a browser. It's only
  meaningful as the `--host` value passed to `uvicorn`, and it means "accept
  connections on every network interface this machine has," not just the
  loopback one. This is what makes the server reachable from other PCs at
  all — running with `--host 127.0.0.1` (uvicorn's default) would refuse
  connections from anywhere but the server itself, which is correct for
  local development but wrong for this deployment.
- **The LAN IP address** (e.g. `192.168.1.100`, found via `ipconfig`) is
  the actual address other PCs use to reach the server — this is the one
  you type into a browser on a *client* PC:
  `http://192.168.1.100:8811`.

### Multi-PC verification checklist

Run through this on-site, on the real network, before trusting the
deployment. The Contact Center/RBAC/session behavior itself is already
covered by the automated test suite (see the README's Testing section) —
this checklist is about the parts only a real second physical
browser/machine can prove: that two independent people, on two independent
computers, sharing one server and one PostgreSQL database, don't interfere
with each other. As noted above, this checklist has not yet been run
against a real Windows/LAN environment — treat every box as unchecked
until it has.

**Server PC**
- [ ] PostgreSQL is running (`pg_isready`, or `pg_lsclusters` shows `online`).
- [ ] FastAPI is running (`uvicorn app.main:app --host 0.0.0.0 --port 8811`,
      no `--reload`).
- [ ] The server is reachable from itself at `http://SERVER_IP:8811` (not
      just `http://localhost:8811`) — confirms the network binding, not
      just the process.

**Client PC #1**
- [ ] Open a browser, go to `http://SERVER_IP:8811`.
- [ ] Log in (e.g. as the admin account).
- [ ] Open the Dashboard — loads without error.
- [ ] Open the Contact Center queue — loads without error.

**Client PC #2** (a genuinely different computer, at the same time as #1)
- [ ] Log in with a different account (e.g. the staff account).
- [ ] Open the Dashboard.
- [ ] Open the Contact Center queue.

**Then, with both clients still logged in:**
1. [ ] Both clients remain logged in — one client's activity does not log
       out the other (each has its own session cookie).
2. [ ] Client #2 submits a Contact Center call result; client #1's own
       session/page is unaffected until it explicitly reloads.
3. [ ] After client #1 refreshes the Contact Center queue, it sees the
       update client #2 just made — confirms both clients share one
       PostgreSQL database, not two separate ones.
4. [ ] Both clients can work at the same time without one blocking the
       other or throwing an error.
5. [ ] RBAC still holds under this setup: the staff-account client cannot
       reach `/contact-center/import` or `/admin/users` (403), the admin
       account can.
6. [ ] Confirm PostgreSQL is genuinely the active database, not a leftover
       local SQLite file — e.g. check the server's `.env`/environment for
       `DATABASE_URL`, or query the table directly on the server:
       `psql -d saipa_csat -c "SELECT count(*) FROM users;"` and confirm
       the count matches what you expect from the app, not from an old
       `saipa_csat.db` SQLite file.

### Operational reliability (restarts and recovery)

- **PostgreSQL restarts while FastAPI keeps running**: already handled —
  `app/database.py` sets `pool_pre_ping=True`, so the next request after
  PostgreSQL comes back automatically discards the stale pooled connection
  and opens a fresh one. This was verified by executing it: a running
  instance of this app was pointed at a real PostgreSQL 16 database, the
  PostgreSQL service was restarted out from under it without touching the
  FastAPI process at all, and the very next request (dashboard, then
  Contact Center) succeeded normally with no manual intervention.
- **FastAPI restarts**: on startup it always re-runs
  `Base.metadata.create_all()` (adds any missing table, never touches an
  existing one) and `seed.run_seed()` (only inserts demo data into empty
  tables) — restarting is safe and does not duplicate or reset data. A
  client's browser will show a connection error for the few seconds the
  process is down, then work normally again once it's back — no other
  recovery step is needed.
- **A user closes their browser, or loses network connectivity**: nothing
  server-side needs attention. The session cookie simply stops being sent;
  when they come back, they'll be prompted to log in again if the session
  expired, or resume normally if it hasn't. No manual cleanup is required
  on the server for this.
- **The server PC restarts** (planned maintenance, power loss, Windows
  Update): PostgreSQL is installed as a Windows service and starts on boot
  automatically. FastAPI, run manually via `uvicorn` in a terminal window,
  does **not** restart itself — the operator needs to reopen a terminal in
  the project folder, reactivate the virtual environment, and re-run the
  `uvicorn` command from step 8 above. (Setting FastAPI up as its own
  Windows service via NSSM or Task Scheduler for fully automatic restart is
  a reasonable next step, but is a real infrastructure addition outside
  this phase's scope — not implemented here.)
- **Manually restarting each piece**, for the operator:
  1. **PostgreSQL** — Windows Services app → find "postgresql-x64-16" (or
     similar) → Restart. Or from an Administrator PowerShell:
     `Restart-Service postgresql-x64-16`.
  2. **FastAPI** — in the terminal window it's running in, press `Ctrl+C`
     to stop it, then run the `uvicorn app.main:app --host 0.0.0.0 --port
     8811` command again.

Only the server PC needs any of this. Client PCs never install or restart
anything — closing and reopening a browser tab is the entire "client-side
recovery procedure."

### Backup procedure

This is a simple, manual procedure, not a full backup system — once real
customer data is entered, back it up.

**What to back up**: the `saipa_csat` PostgreSQL database — every table in
the application's documented data model. Uploaded Excel files in
`uploads/` are temporary staging data (already imported into the database
once committed) and are not required for a restore.

**Command** (run on the server PC, in PowerShell):
```powershell
pg_dump -h localhost -U saipa_user -d saipa_csat -F c -f "C:\Backups\saipa_csat_$(Get-Date -Format yyyy-MM-dd).backup"
```
This prompts for the `saipa_user` password (the same one from `.env`) and
writes a single compressed backup file. To restore it onto a fresh
database:
```powershell
pg_restore -h localhost -U saipa_user -d saipa_csat -c "C:\Backups\saipa_csat_2026-01-15.backup"
```

**Where to store it**: **not only** on the server PC's own disk — if that
disk fails, the backup fails with it. Copy the `.backup` file to at least
one other location (a USB drive, an external disk, a network share, or a
cloud storage folder synced from that PC) on a regular basis.

**How often**: daily is a reasonable default for an actively-used system —
e.g. a scheduled Windows Task Scheduler job running the `pg_dump` command
above once a day, or simply a habit of running it manually at the end of
each day until an automated schedule is set up. Keep more than just the
latest one (e.g. the last 7–30 days) so a mistake noticed a few days late
is still recoverable.

`pg_dump` was confirmed to be part of the same PostgreSQL installation used
elsewhere in this walkthrough (so the command above is real and will run),
but the exact PowerShell invocation, a Task Scheduler job, and a full
restore drill have not been executed end-to-end in this environment.

### Multi-user database sessions

Every request gets its own SQLAlchemy `Session` from `app/database.py`'s
`get_db()` FastAPI dependency, closed in a `finally` block when the request
ends — this is the standard request-scoped-session pattern for FastAPI +
SQLAlchemy, and it's how this app already works in local development;
nothing about it is SQLite-specific or needs to change for PostgreSQL. Two
concurrent users (e.g. a call center employee submitting a call result and
a manager loading the dashboard at the same moment) each get their own
independent session bound to the same shared database connection pool —
one session's failed transaction and rollback (e.g. the duplicate-survey
`IntegrityError` handling in `survey_router.py`, or the ALT-import dedup
check in `alt_importer.py`) never touches another session's pending or
committed work. This is verified directly in
`tests/test_concurrent_sessions.py`.

### Security notes for this deployment

- **No `--reload`, ever, outside development.** It re-executes application
  code on every file change and is not meant for a process other people
  are actively using.
- **HTTP, not HTTPS, on this LAN.** The session cookie is not marked
  `Secure`/HTTPS-only, matching a plain-HTTP LAN deployment with no
  certificate — appropriate here because the traffic never leaves the
  local network, but it means anyone who can already reach the LAN can see
  the traffic. Do not forward this port to the public internet without
  first adding HTTPS (e.g. a reverse proxy) and revisiting this setting.
- **`SECRET_KEY` must not be the default.** The app logs a warning at
  startup if it is; a known secret lets anyone forge a valid session
  cookie and log in as any user without a password.
- **Seeded admin/staff passwords are demo/development credentials only**,
  published in the README — change both before real customer data is
  entered.
- **Not addressed in this phase, and out of scope for a LAN-only
  deployment:** public-internet exposure, rate limiting, and HTTPS/TLS
  termination. None of these are needed for the stated
  server-plus-LAN-clients deployment model, but all would be required
  before exposing this application beyond the local network.
- **SQL injection**: every database query in this app goes through
  SQLAlchemy's query builder (`select(...)`, ORM attribute access) with
  bound parameters — there is exactly one raw SQL string in the whole
  codebase (`_apply_lightweight_migrations()` in `app/main.py`, an
  `ALTER TABLE ... ADD COLUMN` statement with no user input in it at all,
  used only once per missing column at startup). No route ever builds a
  SQL string by concatenating request data.
- **File upload paths**: uploaded Excel files are written to `uploads/`
  under a name derived from a freshly generated UUID
  (`uuid.uuid4().hex`), never from the browser-supplied filename — so a
  malicious filename can't influence where the file is written, and two
  concurrent uploads (by the same or different users) can't collide on the
  same path. Both `app/importer.py` and `app/alt_importer.py` resolve
  `UPLOAD_DIR` from `Path(__file__)`, so it's always the project's own
  `uploads/` folder regardless of the process's working directory.
- **Authorization/RBAC**: enforced at the route level via `require_user`/
  `require_admin` FastAPI dependencies (not just hidden in the UI) —
  covered by an explicit test matrix in `tests/test_rbac.py`, including
  direct-URL access attempts by an unprivileged user.
- **Password handling**: hashed with `bcrypt` via `passlib`
  (`app/auth.py`); plaintext passwords are never stored, logged, or
  returned by any route.
- **This is not a claim of absolute production security.** It is a
  reasonable security posture for a single trusted LAN with a small,
  known set of staff — not an internet-facing multi-tenant system. No
  penetration test, dependency vulnerability scan, or formal security
  audit has been performed. Realistic limitations for this deployment: no
  rate limiting on the login endpoint, no audit log of who viewed what
  (only who created/edited certain records, via the existing
  `created_by`/`updated_by` columns), and no automatic session expiry
  shorter than the browser's own cookie lifetime.
