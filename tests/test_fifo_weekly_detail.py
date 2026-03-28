"""Tests for FIFO weekly detail rollups and calendar helpers."""

from __future__ import annotations

from datetime import date

import pandas as pd

from src.rider_conversion.periods import cohort_window_for_week_starts, last_n_complete_week_starts
from src.rider_conversion.weekly_detail import (
    FIFO_DISPLAY_LABELS,
    build_fifo_period_country_table,
    build_fifo_period_policy_table,
)


def test_last_n_complete_week_starts_four_mondays_before_current_week():
    ws = last_n_complete_week_starts(4, today=date(2026, 3, 28))
    assert len(ws) == 4
    assert all(d.weekday() == 0 for d in ws)
    assert ws == sorted(ws)


def test_cohort_window_for_week_starts_covers_monday_to_sunday():
    ws = [date(2026, 3, 2), date(2026, 3, 9)]
    w = cohort_window_for_week_starts(ws)
    assert w.start_date == date(2026, 3, 2)
    assert w.end_date == date(2026, 3, 15)


def test_fifo_display_labels_six_rows():
    assert len(FIFO_DISPLAY_LABELS) == 6
    assert FIFO_DISPLAY_LABELS[1].startswith("Notification")


def test_build_fifo_period_policy_table_counts_and_densifies():
    pairs = pd.DataFrame(
        [
            {
                "flag_cohort_week": date(2026, 3, 2),
                "policy_display": "OMDNR",
                "flag_event_number": 1,
                "country": "UK",
                "status": "converted",
            },
            {
                "flag_cohort_week": date(2026, 3, 2),
                "policy_display": "OMDNR",
                "flag_event_number": 1,
                "country": "UK",
                "status": "pending",
            },
        ]
    )
    week_starts = [date(2026, 3, 2)]
    out = build_fifo_period_policy_table(pairs, week_starts, period_col="week_start")
    assert len(out) == 6
    sub = out[out["week_start"] == date(2026, 3, 2)]
    assert int(sub.loc[sub["event_number"] == 1, "rider_count"].iloc[0]) == 2
    assert int(sub.loc[sub["event_number"] == 2, "rider_count"].iloc[0]) == 1
    assert int(sub.loc[sub["event_number"] == 3, "rider_count"].iloc[0]) == 0


def test_build_fifo_period_country_table_grain():
    pairs = pd.DataFrame(
        [
            {
                "flag_cohort_week": date(2026, 3, 2),
                "policy_display": "OMDNR",
                "flag_event_number": 3,
                "country": "UK",
                "status": "converted",
            },
            {
                "flag_cohort_week": date(2026, 3, 2),
                "policy_display": "OMDNR",
                "flag_event_number": 3,
                "country": "France",
                "status": "pending",
            },
        ]
    )
    week_starts = [date(2026, 3, 2)]
    out = build_fifo_period_country_table(pairs, week_starts, period_col="week_start")
    uk = out[(out["country"] == "UK") & (out["event_number"].isin([3, 4]))]
    fr = out[(out["country"] == "France") & (out["event_number"].isin([3, 4]))]
    assert int(uk.loc[uk["event_number"] == 3, "rider_count"].iloc[0]) == 1
    assert int(uk.loc[uk["event_number"] == 4, "rider_count"].iloc[0]) == 1
    assert int(fr.loc[fr["event_number"] == 3, "rider_count"].iloc[0]) == 1
    assert int(fr.loc[fr["event_number"] == 4, "rider_count"].iloc[0]) == 0
