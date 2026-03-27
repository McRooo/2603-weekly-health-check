from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from src.rider_conversion import (
    AnalysisWindow,
    analysis_window_from_lookback_weeks,
    analysis_window_from_ui_mode,
    last_complete_calendar_month,
    last_complete_calendar_week,
    pair_flags_to_completions,
    scope_rider_policy_events,
    summarize_by_flag_week,
    summarize_cohort_totals,
)


def test_analysis_window_rejects_inverted_range():
    with pytest.raises(ValueError):
        AnalysisWindow(date(2026, 2, 1), date(2026, 1, 1))


def test_last_complete_calendar_week_matches_metrics_logic():
    w = last_complete_calendar_week(today=date(2026, 3, 27))
    assert w.start_date == date(2026, 3, 16)
    assert w.end_date == date(2026, 3, 22)


def test_last_complete_calendar_month():
    m = last_complete_calendar_month(today=date(2026, 3, 27))
    assert m.start_date == date(2026, 2, 1)
    assert m.end_date == date(2026, 2, 28)


def test_analysis_window_from_lookback_weeks():
    w = analysis_window_from_lookback_weeks(2, end=date(2026, 1, 20))
    assert w.end_date == date(2026, 1, 20)
    assert w.start_date == date(2026, 1, 6)




def test_analysis_window_from_ui_mode_custom():
    w = analysis_window_from_ui_mode(
        "custom",
        anchor=date(2026, 1, 15),
        custom_start=date(2026, 1, 10),
        custom_end=date(2026, 1, 20),
    )
    assert w.start_date == date(2026, 1, 10)
    assert w.end_date == date(2026, 1, 20)


def test_analysis_window_from_ui_mode_last_week_uses_anchor():
    w = analysis_window_from_ui_mode(
        "last_complete_week",
        anchor=date(2026, 3, 27),
        custom_start=date(2000, 1, 1),
        custom_end=date(2000, 1, 2),
    )
    assert w.start_date == date(2026, 3, 16)
    assert w.end_date == date(2026, 3, 22)


def test_pair_single_flag_converted():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 5), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 7), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    assert out.iloc[0]["status"] == "converted"
    assert int(out.iloc[0]["days_to_complete"]) == 2
    assert out.iloc[0]["flag_cohort_week"] == date(2026, 1, 5)
    assert out.iloc[0]["flag_cohort_month"] == date(2026, 1, 1)


def test_pair_fifo_two_flags_one_completion():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 1), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 2), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 10), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 2
    conv = out[out["status"] == "converted"]
    pend = out[out["status"] == "pending"]
    assert len(conv) == 1
    assert len(pend) == 1
    assert conv.iloc[0]["flag_date"] == date(2026, 1, 1)


def test_completion_before_flag_skipped_for_later_flag():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 3), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
            {"rider_id": 1, "flag_date": date(2026, 1, 5), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 8), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["flag_date"] == date(2026, 1, 5)
    assert row["completed_date"] == date(2026, 1, 8)
    assert row["status"] == "converted"


def test_cohort_window_filters_flags():
    cohort = AnalysisWindow(date(2026, 2, 1), date(2026, 2, 28))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 10), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 12), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
            {"rider_id": 1, "flag_date": date(2026, 2, 5), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 2, 6), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    assert out.iloc[0]["flag_date"] == date(2026, 2, 5)


def test_scope_excludes_country_per_policy():
    raw = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 1), "country": "Italy", "policy": "BAU OMDNR", "event_number": 1},
            {"rider_id": 2, "flag_date": date(2026, 1, 1), "country": "UK", "policy": "BAU OMDNR", "event_number": 1},
        ]
    )
    scoped = scope_rider_policy_events(raw)
    assert set(scoped["country"]) == {"UK"}
    assert scoped.iloc[0]["policy_display"] == "OMDNR"


def test_summarize_by_flag_week():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 5), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 1, 6), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
            {"rider_id": 2, "flag_date": date(2026, 1, 12), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
        ]
    )
    pairs = pair_flags_to_completions(events, cohort)
    summ = summarize_by_flag_week(pairs)
    assert not summ.empty
    assert summ["n_flags"].sum() == 2
    tot = summarize_cohort_totals(pairs)
    assert tot["n_flags"].iloc[0] == 2
