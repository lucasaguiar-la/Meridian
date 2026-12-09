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


@pytest.fixture(autouse=True)
def no_search_pacing(monkeypatch):
    """Tests call the search API back to back; don't make them wait between calls."""
    from collector import github_client
    from config.settings import settings

    monkeypatch.setattr(settings, "github_search_min_interval_seconds", 0.0)
    monkeypatch.setattr(github_client, "_last_search_finished", 0.0)


@pytest.fixture(autouse=True)
def no_hackernews_vocabulary_query(monkeypatch):
    """The Hacker News source reads its theme vocabulary from the database; tests inject it."""
    from collector.signals.sources import hackernews

    monkeypatch.setattr(hackernews, "_load_vocabulary", lambda min_signals: set())
