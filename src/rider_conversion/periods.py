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
