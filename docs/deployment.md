# Deployment guide: PostgreSQL and a local network (LAN)

This page is about running the app beyond local development: with a
PostgreSQL database, on one server PC that several other PCs on the same
network can use. For local development with SQLite, see the
[README](../README.md#local-installation-and-development).

> What has been tested: I ran the PostgreSQL steps end to end against a real
> PostgreSQL 16 server on Linux. That covered creating the tables, logging
> in, the dashboard, contact center calls, restarting the app to check the
> data was still there, and restarting PostgreSQL to check that
> `pool_pre_ping` reconnects. All of it worked without manual steps. The
> Windows-specific commands (PowerShell, `New-NetFirewallRule`, Task
> Scheduler) are standard, but I have not run them on a real Windows server
> or with a second physical PC. The first run on site will be the real test
> of the Windows/LAN steps, and the multi-PC checklist below is a to-do
> list, not a record of checks already done.

## Setting up PostgreSQL (Windows)

The app uses SQLite by default and switches to PostgreSQL when you set
`DATABASE_URL`. No code changes are needed, and the driver
(`psycopg2-binary`) is already in `requirements.txt`. These steps assume you
haven't administered PostgreSQL before.

### 1. Install PostgreSQL on the server PC

Download the Windows installer from
[postgresql.org/download/windows](https://www.postgresql.org/download/windows/)
and run it. Keep the default port (`5432`) and remember the password you set
for the `postgres` superuser. The app won't use that account, but you need it
once in the next step.

### 2. Create a database and a login for the app

Open "SQL Shell (psql)" from the Start menu. Accept the defaults it asks for
(server, database, port, username), enter the `postgres` password, and run:

```sql
CREATE ROLE saipa_user WITH LOGIN PASSWORD 'CHANGE_ME_TO_A_REAL_PASSWORD';
CREATE DATABASE saipa_csat OWNER saipa_user;
GRANT ALL PRIVILEGES ON DATABASE saipa_csat TO saipa_user;
```

Don't run the app as the `postgres` superuser. A separate account with fewer
rights means a bug or a break-in can only affect this one database.

### 3. Test the connection (optional)

This checks steps 1 and 2 before you touch the app:

```powershell
psql -h localhost -U saipa_user -d saipa_csat
# enter the password from step 2 when prompted; \q to quit
```

### 4. Set `DATABASE_URL`

Copy `.env.example` to `.env` in the project folder and set:

```
DATABASE_URL=postgresql+psycopg2://saipa_user:CHANGE_ME_TO_A_REAL_PASSWORD@localhost:5432/saipa_csat
SECRET_KEY=<a long random value, see below>
```

Generate the secret key with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### 5. Start the app once

There is no migration tool (no Alembic) yet, so the first start has to be on
a new, empty database. On startup the app calls `Base.metadata.create_all()`,
which creates every table from `app/models.py` that doesn't exist yet. It
never changes or drops an existing table, and it won't notice a column type
mismatch (see Known limitations in the README). Then it runs
`seed.run_seed()`, which only adds demo data when the tables are empty, so
restarting the app never duplicates data.

### 6. Change the demo passwords right away

The default admin and staff passwords are in `app/seed.py` and are public.
Change them before any real customer data goes in.

## Running on a local network

The plan is one server PC that runs PostgreSQL and the FastAPI app. Other
PCs on the same network just open it in a browser. They don't need Python,
PostgreSQL or a copy of the code:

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

A request goes `Browser → FastAPI → SQLAlchemy → PostgreSQL`. Each browser
request is authenticated with its own session cookie and gets its own
database session (see "Database sessions for several users" below). The
code that handles requests is the same whether one person or ten are using
it.

The server PC needs Python, PostgreSQL, this repository and the `.env` file
from above. The client PCs only need a browser and network access to the
server.

### Setup steps

0. Install Git from [git-scm.com](https://git-scm.com/download/win), but
   only if you want to `git clone` the repository. Copying the project
   folder or a zip onto the server works just as well; the app doesn't need
   Git to run.
1. Install Python 3.11 or newer on the server PC. CI tests on 3.11, and the
   pinned packages in `requirements.txt` support 3.11 and 3.12. Get it from
   [python.org](https://www.python.org/downloads/windows/) and tick "Add
   python.exe to PATH" during the install.
2. Clone or copy the repository to a permanent folder such as
   `C:\Apps\saipa-csat`. Avoid Downloads, a USB stick or a network share,
   because the app's files need a path that stays the same after a reboot.
3. Create a virtual environment from inside the project folder:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```
4. Install the dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
5. Install and configure PostgreSQL (see above).
6. Create the database (see above).
7. Create `.env` by copying `.env.example` and filling in `DATABASE_URL` and
   `SECRET_KEY`.
8. Start the server on the network interface, not only on localhost (from
   the project folder, with the virtual environment active):
   ```powershell
   uvicorn app.main:app --host 0.0.0.0 --port 8811
   ```
   Don't add `--reload` here. It restarts the process every time a file is
   saved, which is handy while developing but wrong for something other
   people are using.
9. Find the server's local IPv4 address:
   ```powershell
   ipconfig
   ```
   Look for "IPv4 Address" under the active network adapter (for example
   `192.168.1.100`).
10. If the other PCs can't reach it, open the port in Windows Firewall (as
    Administrator). This rule only allows TCP port 8811 on the "Private"
    network profile, which is what a normal home or office network uses:
    ```powershell
    New-NetFirewallRule -DisplayName "Saipa CSAT (8811)" -Direction Inbound -Protocol TCP -LocalPort 8811 -Profile Private -Action Allow
    ```
11. On another computer on the same network, open:
    ```
    http://SERVER_IP:8811
    ```
    For example `http://192.168.1.100:8811`, using the address from step 9.

This setup is for the local network only. Here `0.0.0.0` means "reachable
from other machines on this network", not "reachable from the internet".
Putting it on the internet (port forwarding, a public IP, a reverse proxy)
would need HTTPS, a proper `SECRET_KEY` and stricter firewall rules, which
this guide doesn't cover.

### 127.0.0.1, localhost, 0.0.0.0 and the LAN address

These look similar but mean different things, and mixing them up is the
most common reason it "works on the server but not from another PC":

- `127.0.0.1` and `localhost` both mean "this computer". A browser on the
  server can open `http://localhost:8811`, but on any other PC `localhost`
  means that PC, not the server.
- `0.0.0.0` is never typed into a browser. It's only used as the `--host`
  value for `uvicorn` and means "accept connections on every network
  interface". That is what makes the server reachable from other PCs.
  uvicorn's default, `127.0.0.1`, only accepts connections from the server
  itself, which is right for development but not for this.
- The LAN address (for example `192.168.1.100`, from `ipconfig`) is what the
  client PCs type into the browser: `http://192.168.1.100:8811`.

### Checklist with several PCs

Go through this on site, on the real network, before relying on it. The
automated tests already cover the contact center, roles and sessions. This
list is for what only real separate computers can show: that two people on
two PCs, sharing one server and one database, don't get in each other's way.
As mentioned at the top, none of this has been checked on a real
Windows/LAN setup yet.

Server PC:
- [ ] PostgreSQL is running (`pg_isready`, or `pg_lsclusters` shows `online`).
- [ ] FastAPI is running (`uvicorn app.main:app --host 0.0.0.0 --port 8811`,
      no `--reload`).
- [ ] The server can open itself at `http://SERVER_IP:8811`, not only at
      `http://localhost:8811`. This checks the network binding.

Client PC 1:
- [ ] Open a browser and go to `http://SERVER_IP:8811`.
- [ ] Log in (for example as admin).
- [ ] Open the Dashboard without errors.
- [ ] Open the Contact Center queue without errors.

Client PC 2 (a different computer, at the same time):
- [ ] Log in with another account (for example staff).
- [ ] Open the Dashboard.
- [ ] Open the Contact Center queue.

Then, with both still logged in:
1. [ ] Neither client gets logged out by the other's activity (each has its
       own session cookie).
2. [ ] Client 2 submits a call result; client 1's page doesn't change until
       it reloads.
3. [ ] After client 1 refreshes the queue, it shows client 2's change. That
       confirms both use the same PostgreSQL database.
4. [ ] Both can work at the same time without errors or waiting on each
       other.
5. [ ] Roles still work: the staff client gets a 403 on
       `/contact-center/import` and `/admin/users`, and the admin can open
       them.
6. [ ] PostgreSQL is really the database in use, not an old SQLite file.
       Check `DATABASE_URL` in the server's `.env`, or run
       `psql -d saipa_csat -c "SELECT count(*) FROM users;"` on the server
       and compare the count with what the app shows.

### Restarts and recovery

- PostgreSQL restarts while the app keeps running: `app/database.py` sets
  `pool_pre_ping=True`, so the next request drops the dead connection and
  opens a new one. I tested this by restarting a real PostgreSQL 16 server
  under a running instance of the app. The next requests (dashboard, then
  contact center) worked normally.
- The app restarts: it runs `Base.metadata.create_all()` (adds missing
  tables, leaves existing ones alone) and `seed.run_seed()` (only fills empty
  tables) again, so a restart doesn't duplicate or reset anything. Browsers
  show a connection error for the few seconds it's down and then work again.
- A user closes the browser or loses the network: nothing to do on the
  server. When they come back, they either continue or log in again if the
  session ended.
- The server PC restarts (maintenance, power cut, Windows Update):
  PostgreSQL is a Windows service and starts by itself. The app, started by
  hand with `uvicorn`, does not. Someone has to open a terminal in the
  project folder, activate the virtual environment and run the command from
  step 8 again. Running the app as a Windows service (with NSSM or Task
  Scheduler) would fix that, but it isn't set up yet.
- To restart each part by hand:
  1. PostgreSQL: open the Windows Services app, find "postgresql-x64-16" (or
     similar) and click Restart, or run
     `Restart-Service postgresql-x64-16` in an Administrator PowerShell.
  2. FastAPI: press `Ctrl+C` in its terminal window, then run
     `uvicorn app.main:app --host 0.0.0.0 --port 8811` again.

Only the server needs any of this. On client PCs, recovering means closing
and reopening the browser tab.

### Backups

This is a simple manual process, not a full backup system, but once real
customer data is in the database it should be backed up.

What to back up: the `saipa_csat` PostgreSQL database. The Excel files in
`uploads/` are only staging copies (their data is in the database once
imported), so they aren't needed for a restore.

The command (on the server, in PowerShell):
```powershell
pg_dump -h localhost -U saipa_user -d saipa_csat -F c -f "C:\Backups\saipa_csat_$(Get-Date -Format yyyy-MM-dd).backup"
```
It asks for the `saipa_user` password (the one in `.env`) and writes one
compressed file. To restore it into a fresh database:
```powershell
pg_restore -h localhost -U saipa_user -d saipa_csat -c "C:\Backups\saipa_csat_2026-01-15.backup"
```

Where to keep it: not only on the server's own disk, because if that disk
dies the backup goes with it. Copy the file regularly to at least one other
place, such as a USB drive, an external disk, a network share or a synced
cloud folder.

How often: daily is a sensible default for a system in use, either with a
Task Scheduler job that runs `pg_dump` once a day or by running it by hand
at the end of each day until that's set up. Keep more than the latest file
(say the last 7 to 30 days), so a mistake you notice a few days later can
still be undone.

I confirmed that `pg_dump` comes with the same PostgreSQL install used here,
so the command is real. But I haven't run the exact PowerShell command, a
Task Scheduler job or a full restore end to end.

### Database sessions for several users

Each request gets its own SQLAlchemy `Session` from the `get_db()`
dependency in `app/database.py`, and it is closed in a `finally` block when
the request ends. This is the usual pattern for FastAPI with SQLAlchemy, it's
already how the app works locally, and nothing about it changes for
PostgreSQL. If two people act at the same moment (say an agent submits a
call result while a manager loads the dashboard), each gets a separate
session from the same connection pool. A failed transaction and rollback in
one session, such as the duplicate-survey `IntegrityError` handling in
`survey_router.py` or the ALT import duplicate check in `alt_importer.py`,
never affects another session's work. `tests/test_concurrent_sessions.py`
tests this.

### Security notes

- Never use `--reload` outside development. It re-runs the code on every
  file change and isn't meant for a process other people depend on.
- The LAN setup uses HTTP, not HTTPS. The session cookie isn't marked
  `Secure`, which matches plain HTTP without a certificate. That's
  acceptable because the traffic stays inside the local network, but anyone
  already on the network could see it. Add HTTPS (for example through a
  reverse proxy) and revisit this before opening the port to the internet.
- `SECRET_KEY` must not be the default. The app logs a warning at startup if
  it is, because anyone who knows the secret can forge a session cookie and
  log in as any user.
- The seeded admin and staff passwords are development defaults and are
  public in `app/seed.py`. Change both before real customer data goes in.
- Internet exposure, login rate limiting and HTTPS are not covered here.
  The LAN setup doesn't need them, but all three would be required before
  putting the app online.
- SQL injection: every query goes through SQLAlchemy's query builder
  (`select(...)` and ORM attributes) with bound parameters. The only raw SQL
  is in `_apply_lightweight_migrations()` in `app/main.py`, an
  `ALTER TABLE ... ADD COLUMN` statement with no user input, which runs once
  per missing column at startup. No route builds SQL from request data.
- Uploaded files: Excel uploads are saved in `uploads/` under a new random
  name (`uuid.uuid4().hex`), never under the filename the browser sent. So a
  malicious filename can't change where the file goes, and two uploads at
  the same time can't overwrite each other. `app/importer.py` and
  `app/alt_importer.py` both build `UPLOAD_DIR` from `Path(__file__)`, so it
  is always the project's own `uploads/` folder.
- Roles are checked on every route with the `require_user` and
  `require_admin` dependencies, not just hidden in the UI.
  `tests/test_rbac.py` covers this, including a normal user trying admin
  URLs directly.
- Passwords are hashed with `bcrypt` through `passlib` (`app/auth.py`) and
  are never stored, logged or returned in plain text.
- This isn't a claim of full production security. It is reasonable for one
  trusted local network with a small, known group of staff, not for an
  internet-facing system. There has been no penetration test, dependency
  scan or security audit. Known gaps: no rate limit on login, no log of who
  viewed what (only who created or edited some records, through the
  `created_by` and `updated_by` columns), and no session timeout shorter
  than the browser's cookie lifetime.
