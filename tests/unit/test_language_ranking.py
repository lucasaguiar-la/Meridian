from datetime import date

import pytest

from api.routers.languages import language_ranking
from db.models import Repository, RepositorySnapshot


@pytest.fixture
def ranked_db(db_session):
    repos = [
        # id, name, stars, engagement, delta 30d
        (1, "a/many-stars", 900, 2.0, 10),
        (2, "a/engaging", 500, 9.0, None),
        (3, "a/growing", 100, 1.0, 400),
    ]
    for repo_id, full_name, stars, engagement, delta in repos:
        db_session.add(
            Repository(id=repo_id, full_name=full_name, name=full_name.split("/")[1],
                       language="Python")
        )
        # An older snapshot that must be ignored in favour of the latest one.
        db_session.add(RepositorySnapshot(
            id=repo_id * 10, repository_id=repo_id, snapshot_date=date(2026, 1, 1),
            stars_count=1, engagement_score=0.0, stars_delta_30d=0,
        ))
        db_session.add(RepositorySnapshot(
            id=repo_id * 10 + 1, repository_id=repo_id, snapshot_date=date(2026, 2, 1),
            stars_count=stars, engagement_score=engagement, stars_delta_30d=delta,
        ))
    db_session.add(Repository(id=4, full_name="b/other", name="other", language="Go"))
    db_session.add(RepositorySnapshot(
        id=41, repository_id=4, snapshot_date=date(2026, 2, 1), stars_count=10_000,
    ))
    db_session.commit()
    return db_session


@pytest.mark.parametrize(
    "metric, expected",
    [
        ("stars", ["a/many-stars", "a/engaging", "a/growing"]),
        ("engagement", ["a/engaging", "a/many-stars", "a/growing"]),
        # A missing 30-day delta goes last.
        ("growth", ["a/growing", "a/many-stars", "a/engaging"]),
    ],
)
def test_ranking_orders_latest_snapshot_by_metric(ranked_db, metric, expected):
    result = language_ranking("python", metric=metric, limit=20, offset=0, db=ranked_db)

    assert [r.full_name for r in result.data] == expected
    assert result.meta.total == 3
    assert all(r.latest_snapshot.snapshot_date == date(2026, 2, 1) for r in result.data)


def test_ranking_pages(ranked_db):
    page = language_ranking("python", metric="stars", limit=2, offset=2, db=ranked_db)

    assert [r.full_name for r in page.data] == ["a/growing"]
    assert page.meta.total == 3
