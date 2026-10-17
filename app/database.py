from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

DB_URL = DATABASE_URL

connect_args = {"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
# pool_pre_ping: cheap SELECT 1 before handing out a pooled connection, so a
# connection PostgreSQL (or a network hop) silently dropped while idle is
# replaced instead of surfacing as a mid-request error. A no-op for SQLite's
# single local file connection.
engine = create_engine(DB_URL, connect_args=connect_args, pool_pre_ping=True, future=True)

if DB_URL.startswith("sqlite"):
    # SQLite does not enforce FOREIGN KEY constraints unless explicitly told
    # to, per connection — without this, every ForeignKey() in models.py is
    # purely documentation and orphaned/invalid references can be inserted
    # silently. This must be set before any other pragma/DDL runs.
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
