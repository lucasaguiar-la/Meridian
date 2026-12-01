from datetime import date

import pytest

from collector.signals.registry import cumulative_sources
from core.signal_scoring import ScoringConfig, SignalPoint, score_topics
from core.signal_velocity import velocity_per_day
from datetime import datetime, timezone

D = date(2026, 11, 20)


def test_speed_is_the_total_gained_divided_by_the_days_between_snapshots():
    result = velocity_per_day([(date(2026, 11, 20), 100), (date(2026, 11, 24), 140)])
    assert result["per_day"] == 10.0 and result["days_observed"] == 4
    assert result["change"] == 40 and result["first_metric"] == 100 and result["last_metric"] == 140
    assert result["first_date"] == date(2026, 11, 20) and result["last_date"] == date(2026, 11, 24)


def test_only_the_first_and_last_snapshots_matter_and_order_is_irrelevant():
    points = [(date(2026, 11, 24), 140), (date(2026, 11, 22), 5000), (date(2026, 11, 20), 100)]
    assert velocity_per_day(points)["per_day"] == 10.0


def test_fractional_and_negative_speeds():
    assert velocity_per_day([(D, 10), (date(2026, 11, 23), 11)])["per_day"] == 0.333
    assert velocity_per_day([(D, 100), (date(2026, 11, 22), 90)])["per_day"] == -5.0
    assert velocity_per_day([(D, 100), (date(2026, 11, 22), 100)])["per_day"] == 0.0


@pytest.mark.parametrize(
    "points",
    [[], [(D, 10)], [(D, 10), (D, 20)]],  # none, one, or two on the same day
)
def test_no_speed_without_two_snapshots_on_different_days(points):
    assert velocity_per_day(points) is None


def test_minimum_days_between_snapshots():
    points = [(D, 10), (date(2026, 11, 22), 30)]
    assert velocity_per_day(points, min_days=2)["per_day"] == 10.0
    assert velocity_per_day(points, min_days=3) is None


def test_only_github_is_a_cumulative_source():
    assert cumulative_sources() == ["github"]


def test_percentiles_rank_the_speed_when_a_rank_value_is_given():
    now = datetime(2026, 11, 25, tzinfo=timezone.utc)

    def point(i, total, speed):
        return SignalPoint(
            signal_id=i, source="github", signal_type="trend", topic="python", title=f"r{i}",
            url=f"https://x/{i}", metric=total, metric_label="stars", published_at=now,
            rank_value=speed,
        )

    # The most-starred repository is the slowest one.
    points = [point(1, 900, 0.5), point(2, 500, 3.0), point(3, 300, 6.0),
              point(4, 200, 9.0), point(5, 100, 12.0)]
    result = score_topics(points, now, ScoringConfig(top_n=1, min_sample=5))
    top = result["topics"][0]["sources"][0]
    assert top["basis"] == "velocity"
    assert top["top_signal"]["title"] == "r5"  # the fastest, not the biggest
    assert top["top_signal"]["velocity_per_day"] == 12.0 and top["top_signal"]["metric"] == 100
