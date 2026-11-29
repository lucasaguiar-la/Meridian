from datetime import date, timedelta
from typing import Iterable, Optional


def week_start(day: date) -> date:
    """Monday of the ISO week that contains `day`."""
    return day - timedelta(days=day.weekday())


def _change_pct(current: int, previous: Optional[int]) -> Optional[float]:
    if not previous:
        return None
    return round((current - previous) / previous * 100, 1)


def weekly_growth(
    rows: Iterable[tuple[int, date, int]], weeks: int, today: date
) -> list[dict]:
    """Weekly series for one topic and one source.

    `rows` are (signal_id, snapshot_date, metric). Each signal counts once per
    ISO week, with the value of its last snapshot in that week. Weeks without
    data are kept as zeros so the series is continuous, and the current week is
    flagged `partial`. The first week of the window has no change percentage.
    """
    current_week = week_start(today)
    starts = [current_week - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    wanted = set(starts)

    latest: dict[tuple[int, date], tuple[date, int]] = {}
    for signal_id, snapshot_date, metric in rows:
        start = week_start(snapshot_date)
        if start not in wanted:
            continue
        key = (signal_id, start)
        if key not in latest or snapshot_date >= latest[key][0]:
            latest[key] = (snapshot_date, metric)

    count: dict[date, int] = {s: 0 for s in starts}
    total: dict[date, int] = {s: 0 for s in starts}
    for (_, start), (_, metric) in latest.items():
        count[start] += 1
        total[start] += metric

    points: list[dict] = []
    for start in starts:
        previous = points[-1] if points else None
        points.append(
            {
                "week_start": start,
                "partial": start == current_week,
                "signal_count": count[start],
                "metric_total": total[start],
                "signal_count_change_pct": _change_pct(
                    count[start], previous["signal_count"] if previous else None
                ),
                "metric_total_change_pct": _change_pct(
                    total[start], previous["metric_total"] if previous else None
                ),
            }
        )
    return points
