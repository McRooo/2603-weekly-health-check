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


def test_pair_batch_two_flags_one_completion_both_convert():
    """One completion in the 28d window satisfies all outstanding notification flags."""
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
    assert (out["status"] == "converted").all()
    assert set(out["flag_date"].tolist()) == {date(2026, 1, 1), date(2026, 1, 2)}
    assert out["completed_date"].iloc[0] == date(2026, 1, 10)
    assert out["completed_date"].iloc[1] == date(2026, 1, 10)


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

def test_pair_batch_flag_left_of_window_stays_pending():
    """Flag earlier than (C − 28) is not matched by completion C; may remain pending if no other completion applies."""
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 3, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 1, 1), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 2, 1), "country": "UK", "policy_display": "Slow Service", "event_number": 2},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["flag_date"] == date(2026, 1, 1)
    # Feb 1 window is [Jan 4, Feb 1]; Jan 1 is before Jan 4
    assert pd.isna(row["completed_date"])
    assert row["status"] == "pending"


def test_termination_sweep_cross_policy_satisfies_pending_notification():
    """Event 6 on one policy clears pending notification flag on another policy for same rider."""
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 3, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 1, "flag_date": date(2026, 2, 10), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 1, "flag_date": date(2026, 2, 15), "country": "UK", "policy_display": "Missing Items", "event_number": 6},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["status"] == "converted"
    assert row["completed_date"] == date(2026, 2, 15)
    assert int(row["completed_event_number"]) == 6
    assert row["pairing_source"] == "termination_sweep"


def test_termination_sweep_does_not_clear_flag_before_window():
    """Flag before [C−28, C] stays pending when only a later termination completes."""
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 3, 31))
    events = pd.DataFrame(
        [
            {"rider_id": 2, "flag_date": date(2026, 1, 1), "country": "UK", "policy_display": "Slow Service", "event_number": 1},
            {"rider_id": 2, "flag_date": date(2026, 2, 1), "country": "UK", "policy_display": "Missing Items", "event_number": 6},
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["flag_date"] == date(2026, 1, 1)
    # Feb 1 window is [Jan 4, Feb 1]; Jan 1 is before Jan 4
    assert row["status"] == "pending"
    assert row["pairing_source"] == "batch"


def test_last_n_complete_month_starts_oldest_first():
    from src.rider_conversion.periods import last_n_complete_month_starts

    ms = last_n_complete_month_starts(3, today=date(2026, 3, 28))
    assert len(ms) == 3
    assert ms[0] < ms[-1]
    assert all(d.day == 1 for d in ms)


def test_build_satisfaction_pivot_emitted_satisfied():
    from src.rider_conversion.satisfaction_view import build_satisfaction_pivot_for_policy

    pairs = pd.DataFrame(
        [
            {
                "policy_display": "Slow Service",
                "country": "UK",
                "flag_event_number": 1,
                "flag_cohort_week": date(2026, 3, 2),
                "status": "converted",
            },
            {
                "policy_display": "Slow Service",
                "country": "UK",
                "flag_event_number": 1,
                "flag_cohort_week": date(2026, 3, 2),
                "status": "pending",
            },
        ]
    )
    out = build_satisfaction_pivot_for_policy(
        pairs,
        "Slow Service",
        period_col="flag_cohort_week",
        period_keys=[date(2026, 3, 2)],
        format_period_column=lambda d: d.isoformat(),
    )
    assert not out.empty
    em = out[out["Slow Service Metric"].str.endswith("Emitted")].iloc[0]
    sat = out[out["Slow Service Metric"].str.endswith("Satisfied")].iloc[0]
    assert int(em["2026-03-02"]) == 2
    assert int(sat["2026-03-02"]) == 1


def test_missed_flags_table_pending_only():
    from src.rider_conversion.satisfaction_view import _missed_flags_table

    pairs = pd.DataFrame(
        [
            {
                "rider_id": 10,
                "policy_display": "Slow Service",
                "country": "UK",
                "flag_event_number": 1,
                "flag_date": date(2026, 3, 1),
                "status": "pending",
            },
            {
                "rider_id": 20,
                "policy_display": "Slow Service",
                "country": "UK",
                "flag_event_number": 3,
                "flag_date": date(2026, 3, 10),
                "status": "converted",
            },
        ]
    )
    out = _missed_flags_table(pairs)
    assert len(out) == 1
    assert int(out["Rider ID"].iloc[0]) == 10
    assert out["Policy"].iloc[0] == "Slow Service"
    assert out["Country"].iloc[0] == "UK"
    assert "Notification" in out["Event"].iloc[0]
    assert out["Parent Rider ID"].iloc[0] == ""
    assert out["Parent rider received Notification sent?"].iloc[0] == "N/A"


def test_missed_flags_table_parent_columns_with_scoped_events():
    from src.rider_conversion.satisfaction_view import _missed_flags_table

    pairs = pd.DataFrame(
        [
            {
                "rider_id": 10,
                "policy_display": "Slow Service",
                "country": "UK",
                "flag_event_number": 1,
                "flag_date": date(2026, 3, 1),
                "status": "pending",
                "parent_rider_id": 999,
            },
        ]
    )
    scoped = pd.DataFrame(
        [
            {
                "rider_id": 999,
                "policy_display": "Slow Service",
                "country": "UK",
                "event_number": 2,
                "flag_date": date(2026, 3, 3),
            },
        ]
    )
    out = _missed_flags_table(pairs, scoped_events=scoped)
    assert out["Parent Rider ID"].iloc[0] == 999
    assert out["Parent rider received Notification sent?"].iloc[0] == "Yes"

    scoped_no = pd.DataFrame(
        [
            {
                "rider_id": 999,
                "policy_display": "Slow Service",
                "country": "UK",
                "event_number": 2,
                "flag_date": date(2026, 3, 20),
            },
        ]
    )
    out2 = _missed_flags_table(pairs, scoped_events=scoped_no)
    assert out2["Parent rider received Notification sent?"].iloc[0] == "No"


def test_parent_notification_proxy_sub_pending_parent_notified_within_7_days():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    sub_id, parent_id = 100, 200
    events = pd.DataFrame(
        [
            {
                "rider_id": sub_id,
                "parent_rider_id": parent_id,
                "flag_date": date(2026, 1, 5),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 1,
            },
            {
                "rider_id": parent_id,
                "flag_date": date(2026, 1, 8),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 2,
            },
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["status"] == "converted"
    assert row["pairing_source"] == "parent_account_proxy"
    assert row["completed_date"] == date(2026, 1, 8)
    assert int(row["completed_event_number"]) == 2


def test_parent_notification_proxy_no_match_beyond_7_day_window():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 3, 31))
    sub_id, parent_id = 101, 201
    events = pd.DataFrame(
        [
            {
                "rider_id": sub_id,
                "parent_rider_id": parent_id,
                "flag_date": date(2026, 1, 5),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 1,
            },
            {
                "rider_id": parent_id,
                "flag_date": date(2026, 1, 13),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 2,
            },
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["status"] == "pending"
    assert row["pairing_source"] == "batch"


def test_sub_own_notification_uses_batch_not_parent_proxy():
    cohort = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
    sub_id, parent_id = 102, 202
    events = pd.DataFrame(
        [
            {
                "rider_id": sub_id,
                "parent_rider_id": parent_id,
                "flag_date": date(2026, 1, 5),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 1,
            },
            {
                "rider_id": sub_id,
                "flag_date": date(2026, 1, 7),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 2,
            },
        ]
    )
    out = pair_flags_to_completions(events, cohort)
    assert len(out) == 1
    row = out.iloc[0]
    assert row["status"] == "converted"
    assert row["pairing_source"] == "batch"

