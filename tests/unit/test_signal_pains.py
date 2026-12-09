from datetime import datetime, timedelta, timezone

from api.routers.signals import (
    PainSort,
    pain_signals,
    rising_signals,
    signal_growth,
    trending_topics,
)
from db.models import SignalRecord, SignalSnapshot

NOW = datetime.now(timezone.utc)
TODAY = NOW.date()


def _add(db, sid, source="github_issues", topic="python", thumbs=10, total=None, comments=0,
         collected_at=NOW, tags=None, signal_type="pain", themes=None):
    issues = source == "github_issues"
    db.add(
        SignalRecord(
            id=sid, source=source, signal_type=signal_type, title=f"s{sid}",
            url=f"https://github.com/o/r{sid}/issues/{sid}", tags=tags or [topic],
            themes=themes or [topic],
            metric=thumbs, metric_label="thumbs_up",
            reactions_total=(thumbs if total is None else total) if issues else None,
            comments_count=comments if issues else None,
            published_at=NOW - timedelta(days=1), collected_at=collected_at,
        )
    )
    db.add(SignalSnapshot(id=sid, signal_id=sid, topic=topic, snapshot_date=TODAY, metric=thumbs))
    db.commit()


def _pains(db, sort=PainSort.THUMBS_UP, language=None, min_reactions=None, limit=50, offset=0):
    return pain_signals(
        sort=sort, language=language, min_reactions=min_reactions,
        limit=limit, offset=offset, db=db,
    )


def _titles(out):
    return [p.title for p in out.data]


def test_empty_database(db_session):
    out = _pains(db_session)
    assert out.data == [] and out.meta.total == 0 and out.meta.last_collected_at is None


def test_both_orders(db_session):
    _add(db_session, 1, thumbs=50)
    _add(db_session, 2, thumbs=10, comments=300)
    _add(db_session, 3, thumbs=30, total=35)
    assert _titles(_pains(db_session)) == ["s1", "s3", "s2"]
    assert _titles(_pains(db_session, sort=PainSort.ENGAGEMENT)) == ["s2", "s1", "s3"]  # 310, 50, 35
    first = _pains(db_session).data[0]
    assert first.repository == "o/r1" and first.thumbs_up == 50


def test_reaction_floor_counts_every_reaction(db_session):
    _add(db_session, 1, thumbs=0, total=8)
    _add(db_session, 2, thumbs=2, total=2, comments=900)
    assert _titles(_pains(db_session, sort=PainSort.ENGAGEMENT)) == ["s1"]
    assert _titles(_pains(db_session, min_reactions=0)) == ["s2", "s1"]
    assert _pains(db_session, min_reactions=9).data == []


def test_language_matches_the_searched_topic_not_a_label(db_session):
    _add(db_session, 1, topic="go")
    _add(db_session, 2, topic="python", tags=["python", "go"])
    assert _titles(_pains(db_session, language="Go")) == ["s1"]


def test_issues_that_stopped_coming_back_are_hidden(db_session):
    _add(db_session, 1, collected_at=NOW)
    _add(db_session, 2, collected_at=NOW - timedelta(hours=12))
    _add(db_session, 3, collected_at=NOW - timedelta(days=3))
    assert sorted(_titles(_pains(db_session))) == ["s1", "s2"]


def test_a_stopped_collector_does_not_empty_the_list(db_session):
    _add(db_session, 1, collected_at=NOW - timedelta(days=30))
    assert _titles(_pains(db_session)) == ["s1"]


def test_only_issues_are_listed_and_pages_work(db_session):
    _add(db_session, 1, thumbs=30)
    _add(db_session, 2, thumbs=20)
    _add(db_session, 3, source="reddit", thumbs=999)
    out = _pains(db_session, limit=1, offset=1)
    assert _titles(out) == ["s2"] and out.meta.total == 2


def test_issues_stay_out_of_trending_growth_and_rising(db_session):
    for i in range(1, 6):
        _add(db_session, i, source="reddit", thumbs=i)

    def trending():
        out = trending_topics(
            window_days=7, limit=20, trending_only=False, signal_type=None, language=None, category=None, db=db_session
        )
        return out.sources_scored, [(t.theme, t.signal_score) for t in out.data]

    before = trending()
    for i in range(10, 16):
        _add(db_session, i, thumbs=i)

    assert trending() == before and before[0] == ["reddit"]
    growth = signal_growth(topic="python", source=None, signal_type=None, weeks=2, db=db_session)
    assert [s.source for s in growth.series] == ["reddit"]
    rising = rising_signals(topic=None, window_days=7, limit=20, db=db_session)
    assert rising.data == [] and rising.awaiting_history == 0
