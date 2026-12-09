from datetime import date, datetime, timedelta, timezone

import pytest

from api.routers.languages import list_languages
from api.routers.market import market_demand
from api.routers.signals import trending_topics
from core.market_demand import MarketConfig, MarketReading, compute_demand
from db.models import JobMarketSnapshot, Repository, SignalRecord, SignalSnapshot

CFG = MarketConfig(min_stacks=5, min_total_postings=30, min_stack_postings=3)
LANGS = ["python", "javascript", "java", "go", "rust"]


def _readings(source, counts):
    return [MarketReading(lang, source, n) for lang, n in zip(LANGS, counts)]


def _scores(readings, cfg=CFG):
    stacks = compute_demand(readings, cfg)["stacks"]
    return {lang: info["demand_score"] for lang, info in stacks.items()}


# --- equivalence of scales ----------------------------------------------------

def test_scales_are_equivalent_after_normalisation():
    """Adzuna counts thousands, RemoteOK dozens: same ranking, same demand."""
    adzuna = _readings("adzuna", [12000, 9000, 6000, 1500, 500])
    remoteok = _readings("remoteok", [40, 30, 20, 8, 4])
    assert _scores(adzuna) == _scores(remoteok)

    stacks = compute_demand(adzuna + remoteok, CFG)["stacks"]
    for lang, info in stacks.items():
        percentiles = {s["source"]: s["percentile"] for s in info["sources"]}
        assert percentiles["adzuna"] == percentiles["remoteok"]
    # Agreeing sources: the combined score equals each one alone.
    assert _scores(adzuna + remoteok) == _scores(adzuna)


def test_multiplying_every_count_by_a_constant_changes_nothing():
    base = _readings("adzuna", [120, 90, 60, 15, 5])
    scaled = _readings("adzuna", [120_000, 90_000, 60_000, 15_000, 5_000])
    assert _scores(base) == _scores(scaled)


def test_more_postings_means_higher_demand():
    scores = _scores(_readings("adzuna", [500, 100, 5000, 20, 1000]))
    ranked = sorted(scores, key=scores.get, reverse=True)
    assert ranked == ["java", "rust", "python", "javascript", "go"]


def test_tied_counts_get_the_same_demand():
    scores = _scores(_readings("adzuna", [100, 100, 100, 100, 100]))
    assert set(scores.values()) == {0.5}


# --- small samples ------------------------------------------------------------

def test_source_with_too_few_postings_is_not_used():
    result = compute_demand(_readings("remoteok", [10, 8, 6, 4, 2]), CFG)  # total 30: enough
    assert result["sources"][0]["used"] is True
    result = compute_demand(_readings("remoteok", [9, 8, 6, 4, 2]), CFG)  # total 29
    source = result["sources"][0]
    assert source["used"] is False and "too few postings" in source["reason"]
    assert all(info["demand_score"] is None for info in result["stacks"].values())


def test_source_with_too_few_stacks_is_not_used():
    readings = [MarketReading(lang, "adzuna", 1000) for lang in LANGS[:4]]
    result = compute_demand(readings, CFG)
    assert result["sources"][0]["used"] is False
    assert "too few stacks" in result["sources"][0]["reason"]


def test_small_sample_source_drops_stacks_below_the_minimum_but_adzuna_does_not():
    remoteok = _readings("remoteok", [40, 30, 20, 1, 0])  # go and rust below 3
    adzuna = _readings("adzuna", [12000, 9000, 6000, 0, 0])  # zero is real information
    stacks = compute_demand(remoteok + adzuna, CFG)["stacks"]

    go = {s["source"]: s for s in stacks["go"]["sources"]}
    assert go["remoteok"]["used"] is False
    assert go["remoteok"]["reason"] == "below minimum postings for this stack"
    assert go["adzuna"]["used"] is True  # 0 postings in Adzuna still counts
    # So the score for "go" comes only from Adzuna.
    assert stacks["go"]["demand_score"] == pytest.approx(go["adzuna"]["percentile"] / 100, abs=1e-4)


def test_stack_without_any_usable_source_has_no_score_instead_of_zero():
    remoteok = _readings("remoteok", [40, 30, 20, 1, 0])
    stacks = compute_demand(remoteok, CFG)["stacks"]
    assert stacks["rust"]["demand_score"] is None
    assert stacks["python"]["demand_score"] is not None


# --- weights ------------------------------------------------------------------

def test_remoteok_moves_the_score_less_than_adzuna_when_they_disagree():
    adzuna = _readings("adzuna", [5000, 4000, 3000, 2000, 1000])  # python highest
    remoteok = _readings("remoteok", [4, 8, 12, 16, 40])  # python lowest
    stacks = compute_demand(adzuna + remoteok, CFG)["stacks"]
    adzuna_only = _scores(adzuna)["python"]
    remoteok_only = _scores(remoteok)["python"]
    mixed = stacks["python"]["demand_score"]
    assert remoteok_only < mixed < adzuna_only
    assert abs(mixed - adzuna_only) < abs(mixed - remoteok_only)


def test_weights_are_renormalised_when_a_source_is_missing():
    one = _scores(_readings("remoteok", [40, 30, 20, 8, 4]))
    assert one["python"] == 0.9  # alone, its low weight does not shrink the score


# --- endpoints ----------------------------------------------------------------

def _seed_market(db):
    counts = {
        "adzuna": [12000, 9000, 6000, 1500, 500],
        "remoteok": [40, 30, 20, 8, 4],
    }
    i = 0
    for source, values in counts.items():
        for lang, n in zip(LANGS, values):
            i += 1
            db.add(JobMarketSnapshot(
                id=i, language=lang, source=source, snapshot_date=date(2026, 11, 20),
                open_positions_count=n,
            ))
    # An older snapshot must be ignored in favour of the latest one.
    db.add(JobMarketSnapshot(id=99, language="python", source="adzuna",
                             snapshot_date=date(2026, 11, 1), open_positions_count=1))
    db.commit()


def test_market_demand_endpoint(db_session):
    _seed_market(db_session)
    out = market_demand(db=db_session)
    assert [s.source for s in out.sources] == ["adzuna", "remoteok"]
    assert all(s.used for s in out.sources)
    assert [d.language for d in out.data][:2] == ["python", "javascript"]
    assert out.data[0].demand_score > out.data[-1].demand_score
    assert {s.source for s in out.data[0].sources} == {"adzuna", "remoteok"}


def test_market_demand_endpoint_without_data(db_session):
    out = market_demand(db=db_session)
    assert out.sources == [] and out.data == []


def test_languages_endpoint_includes_demand_score(db_session):
    _seed_market(db_session)
    db_session.add(Repository(id=1, full_name="a/b", name="b", language="Python",
                              owner_login="a", html_url="https://github.com/a/b"))
    db_session.add(Repository(id=2, full_name="a/c", name="c", language="Zig",
                              owner_login="a", html_url="https://github.com/a/c"))
    db_session.commit()
    rows = {r["language"]: r for r in list_languages(db=db_session)["data"]}
    assert rows["Python"]["demand_score"] is not None
    assert rows["Python"]["open_positions_count"] == 12040  # raw sum, kept for compatibility
    assert rows["Zig"]["demand_score"] is None


def test_trending_returns_the_stack_demand_as_context_only(db_session):
    _seed_market(db_session)
    now = datetime.now(timezone.utc)
    today = now.date()
    next_id = 1
    for source in ("github", "devto"):
        for lang in ("python", "rust"):
            for rank in range(5):
                db_session.add(SignalRecord(
                    id=next_id, source=source, signal_type="trend", title=f"t{next_id}",
                    url=f"https://{source}/{lang}/{rank}", tags=[lang], themes=["llm"],
                    metric=100 + rank, metric_label="m", published_at=now - timedelta(days=1)))
                db_session.add(SignalSnapshot(
                    id=next_id, signal_id=next_id, topic=lang, snapshot_date=today,
                    metric=100 + rank))
                # GitHub is ranked by growth speed: give it an earlier snapshot too.
                db_session.add(SignalSnapshot(
                    id=10_000 + next_id, signal_id=next_id, topic=lang,
                    snapshot_date=today - timedelta(days=2), metric=90 + rank))
                next_id += 1
    db_session.commit()

    def trending(language):
        return trending_topics(
            window_days=7, limit=20, trending_only=False, signal_type=None,
            language=language, category=None, db=db_session,
        )

    everything, python, rust, zig = trending(None), trending("python"), trending("rust"), trending("zig")
    assert everything.stack_demand is None  # no language, no stack
    assert python.stack_demand.language == "python" and python.stack_demand.demand_score > 0.5
    assert rust.stack_demand.demand_score is not None
    assert python.stack_demand.demand_score > rust.stack_demand.demand_score
    assert zig.stack_demand.demand_score is None  # unknown stack: null, never 0
    # Same signals in both languages: demand does not touch the score.
    assert python.data[0].score == rust.data[0].score
    assert not hasattr(python.data[0], "demand_score") and not hasattr(python, "demand_weight")
