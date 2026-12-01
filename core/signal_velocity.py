"""Growth speed of a signal, measured on our own snapshots.

GitHub's search can't sort by "stars gained per day", so the speed comes from
the history `signal_snapshots` keeps: (last count - first count) / days between
them, inside the window. It only makes sense for a *cumulative* metric such as
stars (see `SignalSource.cumulative_metric`); votes or points aren't comparable
this way.

Pure functions: no DB, no clock.
"""
from datetime import date
from typing import Iterable, Optional


def velocity_per_day(points: Iterable[tuple[date, int]], min_days: int = 1) -> Optional[dict]:
    """Speed from (snapshot_date, count) points of one signal, or None.

    None means "no speed measured yet": fewer than two snapshots, or the first
    and the last one are less than `min_days` apart. The value can be negative
    when the count went down.
    """
    ordered = sorted(points)
    if len(ordered) < 2:
        return None
    (first_date, first), (last_date, last) = ordered[0], ordered[-1]
    days = (last_date - first_date).days
    if days < max(min_days, 1):
        return None
    return {
        "per_day": round((last - first) / days, 3),
        "days_observed": days,
        "first_date": first_date,
        "last_date": last_date,
        "first_metric": first,
        "last_metric": last,
        "change": last - first,
    }
