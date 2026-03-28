"""Analysis windows: custom ranges and presets (last complete week / month)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

import pandas as pd

UiPeriodMode = Literal["last_complete_week", "last_complete_month", "custom"]


@dataclass(frozen=True)
class AnalysisWindow:
    """Inclusive flag cohort: flags with flag_date in [start_date, end_date]."""

    start_date: date
    end_date: date

    def __post_init__(self) -> None:
        if self.end_date < self.start_date:
            raise ValueError(f"end_date {self.end_date} before start_date {self.start_date}")


def last_complete_calendar_week(*, today: date | None = None) -> AnalysisWindow:
    """Monday–Sunday week immediately before the current ISO week (matches metrics.py weekday logic)."""
    t = pd.Timestamp(today or date.today()).normalize()
    current_week_start = t - pd.Timedelta(days=int(t.weekday()))
    week_start = (current_week_start - pd.Timedelta(days=7)).date()
    week_end = (current_week_start - pd.Timedelta(days=1)).date()
    return AnalysisWindow(week_start, week_end)


def last_complete_calendar_month(*, today: date | None = None) -> AnalysisWindow:
    """Last full calendar month relative to `today` (current partial month excluded)."""
    t = today or date.today()
    first_this_month = t.replace(day=1)
    last_day_prev = first_this_month - timedelta(days=1)
    first_prev = last_day_prev.replace(day=1)
    return AnalysisWindow(first_prev, last_day_prev)


def last_n_complete_week_starts(n: int, *, today: date | None = None) -> list[date]:
    """
    Return the Monday of each of the last `n` **complete** ISO weeks (strictly before
    the current week's Monday). Oldest first — same notion as `select_last_complete_weeks`
    in `src.metrics` when the dataframe contains those weeks.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    t = pd.Timestamp(today or date.today()).normalize()
    current_week_start = t - pd.Timedelta(days=int(t.weekday()))
    mondays: list[date] = []
    for k in range(1, n + 1):
        monday = current_week_start - pd.Timedelta(days=7 * k)
        mondays.append(monday.date())
    mondays.reverse()
    return mondays


def cohort_window_for_week_starts(weeks: list[date]) -> AnalysisWindow:
    """Inclusive flag-date bounds: Monday of the earliest week through Sunday of the latest."""
    if not weeks:
        raise ValueError("weeks must be non-empty")
    start = min(weeks)
    end = max(weeks) + timedelta(days=6)
    return AnalysisWindow(start_date=start, end_date=end)


def analysis_window_from_lookback_weeks(weeks: int, *, end: date | None = None) -> AnalysisWindow:
    """Approximate [end - 7*weeks, end] inclusive; for tests and ad-hoc scripts only."""
    if weeks < 1:
        raise ValueError("weeks must be >= 1")
    e = end or date.today()
    s = e - timedelta(weeks=weeks)
    return AnalysisWindow(s, e)


def analysis_window_from_ui_mode(
    mode: UiPeriodMode,
    *,
    anchor: date,
    custom_start: date,
    custom_end: date,
) -> AnalysisWindow:
    """Map Streamlit period mode + anchor/custom bounds to an AnalysisWindow."""
    if mode == "last_complete_week":
        return last_complete_calendar_week(today=anchor)
    if mode == "last_complete_month":
        return last_complete_calendar_month(today=anchor)
    if mode == "custom":
        return AnalysisWindow(custom_start, custom_end)
    raise ValueError(f"Unknown mode {mode!r}")

def last_n_complete_month_starts(n: int, *, today: date | None = None) -> list[date]:
    """
    First calendar day of each of the last `n` complete months (current partial month excluded),
    oldest first — aligns with `flag_cohort_month` on pairing output.
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    t = today or date.today()
    first_this = t.replace(day=1)
    last_day_prev = first_this - timedelta(days=1)
    d = last_day_prev.replace(day=1)
    months_newest_first: list[date] = []
    for _ in range(n):
        months_newest_first.append(d)
        d = (d.replace(day=1) - timedelta(days=1)).replace(day=1)
    return list(reversed(months_newest_first))


def cohort_window_for_month_starts(month_starts: list[date]) -> AnalysisWindow:
    """Inclusive flag-date bounds covering the listed calendar months."""
    if not month_starts:
        raise ValueError("month_starts must be non-empty")
    start = min(month_starts)
    mx = max(month_starts)
    if mx.month == 12:
        end = date(mx.year, 12, 31)
    else:
        end = date(mx.year, mx.month + 1, 1) - timedelta(days=1)
    return AnalysisWindow(start_date=start, end_date=end)

