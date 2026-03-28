"""Rider-level flag→completion (batch lookback pairing); isolated from aggregate weekly metrics."""

from src.rider_conversion.data import (
    load_rider_policy_event_rows,
    load_rider_policy_event_rows_from_lookback_weeks,
)
from src.rider_conversion.pairing import pair_flags_to_completions
from src.rider_conversion.periods import (
    AnalysisWindow,
    UiPeriodMode,
    analysis_window_from_lookback_weeks,
    analysis_window_from_ui_mode,
    cohort_window_for_month_starts,
    last_complete_calendar_month,
    last_complete_calendar_week,
    last_n_complete_month_starts,
)
from src.rider_conversion.scoping import scope_rider_policy_events
from src.rider_conversion.stats import (
    summarize_by_flag_month,
    summarize_by_flag_week,
    summarize_cohort_totals,
)

__all__ = [
    "AnalysisWindow",
    "UiPeriodMode",
    "analysis_window_from_lookback_weeks",
    "analysis_window_from_ui_mode",
    "cohort_window_for_month_starts",
    "last_complete_calendar_month",
    "last_complete_calendar_week",
    "last_n_complete_month_starts",
    "load_rider_policy_event_rows",
    "load_rider_policy_event_rows_from_lookback_weeks",
    "pair_flags_to_completions",
    "scope_rider_policy_events",
    "summarize_by_flag_month",
    "summarize_by_flag_week",
    "summarize_cohort_totals",
]
