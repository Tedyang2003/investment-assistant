from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings

is_sqlite = settings.database_url.startswith("sqlite")
connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}

# SQLAlchemy's default pool (5 base + 10 overflow) caps concurrent connection
# *attempts*, which only makes sense for a networked DB server you want to protect.
# SQLite only ever allows one writer at a time regardless of that cap, so it's just
# an extra way to fail on top of SQLite's own locking - with 3 background jobs plus
# API polling, hitting that artificial ceiling isn't hard. NullPool removes it: every
# checkout opens a fresh connection (cheap for a local file) and closes it on return,
# leaving concurrency governed entirely by SQLite's own locking + WAL mode below.
engine = create_engine(settings.database_url, connect_args=connect_args, poolclass=NullPool if is_sqlite else None)

if is_sqlite:
    # Default SQLite journal mode takes an exclusive lock for every write and blocks
    # all readers until it commits - with 3 background jobs (ingest/discover/refresh)
    # each doing many sequential commits on their own thread, plus live API reads, that
    # serialization is what caused "database is locked" errors cascading into pool
    # exhaustion. WAL mode lets readers proceed during a write, only serializing
    # writers against each other. Runs once per new DBAPI connection.
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# Our own subclass of SQLAlchemy's DeclarativeBase, so all ORM models share
# one shared metadata/registry and there's a single place to extend it later.
class Base(DeclarativeBase):
    pass


# FastAPI dependency: yields a session for the request, then closes it once
# the request finishes (the code after `yield` runs on teardown).
def get_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
