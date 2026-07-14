from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

# Engine Definition
engine = create_engine(settings.database_url, connect_args=connect_args)

# Session Factory that produces sessions on demand  
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

# Use Alchemys DB base class across DB class entities
# Wrap our own base to add stuff if required
class Base(DeclarativeBase):
    pass

# Create a new session via yield for 1 request. then close after 
# sess = get_session()
# first next(sess) <- try and yield session
# second next(sess) <- close session
def get_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()