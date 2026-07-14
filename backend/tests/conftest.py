import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.storage.models  # noqa: F401  (registers tables on Base.metadata)
from app.storage.database import Base

# In memory DB for testing instead of actual DB 
# Every test function that has this in its params uses this instead of
# the normal local session
@pytest.fixture
def test_session_factory():
    """An in-memory SQLite DB shared across connections (StaticPool), so both
    the code under test and the test's own verification queries see the same
    data - a plain in-memory engine would give each connection a blank DB."""
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, autocommit=False)
    engine.dispose()
