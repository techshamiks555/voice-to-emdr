"""Work days for 5-day report deadlines.

21 CFR 803.3(y) defines a work day as Monday through Friday except Federal holidays. The
holidays are the eleven set by 5 U.S.C. 6103 as listed by OPM, moved to the preceding
Friday when they fall on a Saturday and to the following Monday when they fall on a
Sunday. Inauguration Day, a holiday only for employees in the Washington DC area, is not
counted.
"""

from __future__ import annotations

import datetime as dt
from functools import cache


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    d = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _observed(d: dt.date) -> dt.date:
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


MON, THU = 0, 3


@cache
def federal_holidays(year: int) -> frozenset[dt.date]:
    """Observed Federal holidays falling in ``year``."""
    fixed = [
        dt.date(y, m, d)
        for y in (year, year + 1)
        for m, d in ((1, 1), (6, 19), (7, 4), (11, 11), (12, 25))
    ]
    floating = [
        _nth_weekday(year, 1, MON, 3),  # Birthday of Martin Luther King, Jr.
        _nth_weekday(year, 2, MON, 3),  # Washington's Birthday
        _last_weekday(year, 5, MON),  # Memorial Day
        _nth_weekday(year, 9, MON, 1),  # Labor Day
        _nth_weekday(year, 10, MON, 2),  # Columbus Day
        _nth_weekday(year, 11, THU, 4),  # Thanksgiving Day
    ]
    # Fixed holidays of the next year can be observed on 31 December of this year.
    days = {_observed(d) for d in fixed} | set(floating)
    return frozenset(d for d in days if d.year == year)


def is_work_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in federal_holidays(d.year)


def add_work_days(start: dt.date, n: int) -> dt.date:
    """The n-th work day after ``start`` (the day of awareness itself is not counted)."""
    d = start
    count = 0
    while count < n:
        d += dt.timedelta(days=1)
        if is_work_day(d):
            count += 1
    return d
