"""Market demand per stack, comparable across job sources.

Adzuna counts every open posting (thousands per stack) while RemoteOK only
exposes a batch of ~100, so their raw counts can't be added. Each source's
counts are turned into a percentile *among stacks inside that source*; only the
relative position survives, so a 100x bigger scale changes nothing. Sources
are then averaged with weights, and small-sample sources are both down-weighted
and guarded by minimum sample sizes.

Pure functions over `MarketReading`s: no DB, no clock.
"""
from dataclasses import dataclass, field
from typing import Iterable, Optional

from core.signal_scoring import percentile_ranks


@dataclass(frozen=True)
class MarketReading:
    """Open postings of one stack in one source (its latest snapshot)."""

    language: str
    source: str
    open_positions: int


@dataclass(frozen=True)
class MarketConfig:
    weights: dict[str, float] = field(
        default_factory=lambda: {"adzuna": 1.0, "remoteok": 0.4}
    )
    default_weight: float = 0.4  # for a source that isn't listed above
    # Sources that count every posting. Any other source is treated as a small
    # sample: stacks with very few postings there are dropped as noise.
    full_count_sources: frozenset = frozenset({"adzuna"})
    min_stacks: int = 5
    min_total_postings: int = 30
    min_stack_postings: int = 3


def market_config_from_settings(cfg) -> MarketConfig:
    return MarketConfig(
        weights={"adzuna": cfg.market_weight_adzuna, "remoteok": cfg.market_weight_remoteok},
        min_stacks=cfg.market_min_stacks,
        min_total_postings=cfg.market_min_total_postings,
        min_stack_postings=cfg.market_min_stack_postings,
    )


def compute_demand(
    readings: Iterable[MarketReading], cfg: Optional[MarketConfig] = None
) -> dict:
    """Returns {"sources": [...], "stacks": {language: {...}}}.

    A stack's `demand_score` (0-1) is the weighted mean of its percentiles over
    the sources that could be used for it, or None when none could (it is never
    0 in that case, so missing data doesn't read as low demand).
    """
    cfg = cfg or MarketConfig()
    by_source: dict[str, dict[str, int]] = {}
    for r in readings:
        stacks = by_source.setdefault(r.source, {})
        stacks[r.language] = max(r.open_positions, stacks.get(r.language, 0))

    sources: list[dict] = []
    entries: dict[str, list[dict]] = {}

    for source, counts in sorted(by_source.items()):
        weight = cfg.weights.get(source, cfg.default_weight)
        total = sum(counts.values())
        reason = None
        if len(counts) < cfg.min_stacks:
            reason = "insufficient sample: too few stacks"
        elif total < cfg.min_total_postings:
            reason = "insufficient sample: too few postings"
        sources.append(
            {
                "source": source,
                "weight": weight,
                "stacks": len(counts),
                "total_postings": total,
                "used": reason is None,
                "reason": reason,
            }
        )

        languages = sorted(counts)
        percentiles = dict(
            zip(languages, percentile_ranks([counts[lang] for lang in languages]))
        )
        small_sample = source not in cfg.full_count_sources
        for lang in languages:
            entry_reason = reason
            if entry_reason is None and small_sample and counts[lang] < cfg.min_stack_postings:
                entry_reason = "below minimum postings for this stack"
            entries.setdefault(lang, []).append(
                {
                    "source": source,
                    "open_positions": counts[lang],
                    "percentile": round(percentiles[lang], 1),
                    "weight": weight,
                    "used": entry_reason is None,
                    "reason": entry_reason,
                }
            )

    stacks: dict[str, dict] = {}
    for lang, items in entries.items():
        used = [i for i in items if i["used"] and i["weight"] > 0]
        total_weight = sum(i["weight"] for i in used)
        score = (
            round(sum(i["weight"] * i["percentile"] / 100 for i in used) / total_weight, 4)
            if total_weight
            else None
        )
        stacks[lang] = {"demand_score": score, "sources": items}
    return {"sources": sources, "stacks": stacks}
