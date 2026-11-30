import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.models import Base


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def isolated_run_tracker(monkeypatch):
    """Send run tracking to a throwaway SQLite DB so tests never touch Postgres."""
    from sqlalchemy.pool import StaticPool

    from collector import run_tracker

    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(run_tracker, "SessionLocal", factory)
    yield factory
    engine.dispose()
