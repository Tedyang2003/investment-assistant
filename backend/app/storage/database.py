from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args)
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
