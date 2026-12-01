"""Cross-source scoring of topics.

Raw metrics (GitHub stars, Stack Overflow votes, Reddit upvotes, HN points)
live on different scales and can't be added up. So each signal is first turned
into a percentile *inside its own source and time window*, then weighted by an
age decay, and only then combined into a topic score. A topic is "trending"
only when at least `min_sources` independent sources back it.

Everything here is a pure function over `SignalPoint`s: no DB, no clock.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional, Sequence

# A signal older than this decay weight no longer counts as corroboration
# (0.25 = two half-lives).
MIN_CORROBORATION_WEIGHT = 0.25


@dataclass(frozen=True)
class SignalPoint:
    """One signal seen under one topic inside the window (its latest snapshot)."""

    signal_id: int
    source: str
    signal_type: str
    topic: str
    title: str
    url: str
    metric: int
    metric_label: str
    published_at: datetime
    # What the percentile is computed on when it isn't `metric`: the growth
    # speed (units per day) of a cumulative metric. None = use `metric`.
    rank_value: Optional[float] = None

    @property
    def value(self) -> float:
        return self.metric if self.rank_value is None else self.rank_value


@dataclass(frozen=True)
class ScoringConfig:
    half_life_days: float = 7.0
    min_sources: int = 2
    min_percentile: float = 50.0
    top_n: int = 5
    min_sample: int = 5


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def percentile_ranks(values: Sequence[float]) -> list[float]:
    """Mid-rank percentile (0-100) of each value among `values`.

    `(below + 0.5 * equal) / n * 100`: ties share the same percentile and a
    list of identical values lands at 50 instead of favouring any of them.
    """
    n = len(values)
    if n == 0:
        return []
    ordered = sorted(values)
    ranks = []
    for value in values:
        below = bisect_left(ordered, value)
        up_to = bisect_right(ordered, value)
        ranks.append((below + 0.5 * (up_to - below)) / n * 100)
    return ranks


def decay_weight(published_at: datetime, now: datetime, half_life_days: float) -> float:
    """1.0 for a brand new signal, 0.5 after one half-life, and so on."""
    age_days = max((_aware(now) - _aware(published_at)).total_seconds() / 86400, 0.0)
    if half_life_days <= 0:
        return 1.0 if age_days == 0 else 0.0
    return 0.5 ** (age_days / half_life_days)


def _score_source_topic(items: list[dict], top_n: int) -> float:
    contributions = sorted((i["contribution"] for i in items), reverse=True)[:top_n]
    return sum(contributions) / top_n


def score_topics(
    points: Iterable[SignalPoint], now: datetime, cfg: Optional[ScoringConfig] = None
) -> dict:
    """Rank topics. Returns {"sources_scored", "sources_skipped", "topics"}.

    Per source: the percentile is computed over its distinct signals in the
    window (all topics together, so topics stay comparable). A source with
    fewer than `min_sample` signals is skipped: percentiles of a handful of
    items mean nothing.
    Per (source, topic): score = mean of the `top_n` best `percentile * decay`
    contributions (missing ones count as 0), so it stays within [0, 1].
    Per topic: score = mean over every scored source (absent = 0), which rewards
    being backed by several sources.
    """
    cfg = cfg or ScoringConfig()
    by_source: dict[str, list[SignalPoint]] = {}
    for point in points:
        by_source.setdefault(point.source, []).append(point)

    scored: list[str] = []
    skipped: list[dict] = []
    # (source, topic) -> {"signal_type", "items": [...]}
    cells: dict[tuple[str, str], dict] = {}

    for source, source_points in sorted(by_source.items()):
        metric_by_signal: dict[int, float] = {}
        for p in source_points:
            metric_by_signal[p.signal_id] = max(p.value, metric_by_signal.get(p.signal_id, p.value))
        if len(metric_by_signal) < cfg.min_sample:
            skipped.append(
                {
                    "source": source,
                    "reason": "insufficient data",
                    "signal_count": len(metric_by_signal),
                    "min_sample": cfg.min_sample,
                }
            )
            continue
        scored.append(source)

        ids = list(metric_by_signal)
        percentile_by_signal = dict(
            zip(ids, percentile_ranks([metric_by_signal[i] for i in ids]))
        )
        for p in source_points:
            percentile = percentile_by_signal[p.signal_id]
            weight = decay_weight(p.published_at, now, cfg.half_life_days)
            cell = cells.setdefault(
                (source, p.topic), {"signal_type": p.signal_type, "items": []}
            )
            cell["items"].append(
                {
                    "point": p,
                    "percentile": percentile,
                    "weight": weight,
                    "contribution": percentile / 100 * weight,
                }
            )

    topics: dict[str, list[dict]] = {}
    for (source, topic), cell in cells.items():
        items = cell["items"]
        best = max(items, key=lambda i: i["contribution"])
        topics.setdefault(topic, []).append(
            {
                "source": source,
                "type": cell["signal_type"],
                "score": round(_score_source_topic(items, cfg.top_n), 4),
                "signal_count": len(items),
                "corroborates": any(
                    i["percentile"] >= cfg.min_percentile
                    and i["weight"] >= MIN_CORROBORATION_WEIGHT
                    for i in items
                ),
                # "velocity" when the percentile ranks growth per day, else the raw metric.
                "basis": "velocity" if best["point"].rank_value is not None else "metric",
                "top_signal": {
                    "title": best["point"].title,
                    "url": best["point"].url,
                    "percentile": round(best["percentile"], 1),
                    "decay_weight": round(best["weight"], 3),
                    "metric": best["point"].metric,
                    "metric_label": best["point"].metric_label,
                    "velocity_per_day": best["point"].rank_value,
                },
            }
        )

    ranked = []
    for topic, source_scores in topics.items():
        total = sum(s["score"] for s in source_scores)
        backing = sum(1 for s in source_scores if s["corroborates"])
        ranked.append(
            {
                "topic": topic,
                "score": round(total / len(scored), 4),
                "trending": backing >= cfg.min_sources,
                "source_count": backing,
                "sources": sorted(source_scores, key=lambda s: s["source"]),
            }
        )
    ranked.sort(key=lambda t: (-t["score"], t["topic"]))
    return {"sources_scored": scored, "sources_skipped": skipped, "topics": ranked}


def blend_demand(
    topics: list[dict], demand_by_topic: dict[str, Optional[float]], weight: float
) -> list[dict]:
    """Mix market demand into each topic's score and re-rank.

    `score = (1 - weight) * signal_score + weight * demand_score`. A topic
    without a demand score keeps its signal score untouched (missing data is
    not penalised), and `trending` is never changed: demand only reorders.
    """
    blended = []
    for topic in topics:
        demand = demand_by_topic.get(topic["topic"])
        signal_score = topic["score"]
        if demand is None or weight <= 0:
            score = signal_score
        else:
            score = round((1 - weight) * signal_score + weight * demand, 4)
        blended.append(
            {**topic, "signal_score": signal_score, "demand_score": demand, "score": score}
        )
    blended.sort(key=lambda t: (-t["score"], t["topic"]))
    return blended
