from __future__ import annotations

import pandas as pd

from src.config import Thresholds
from src.metrics import (
    build_health_table,
    build_weekly_country_policy_events_table,
    build_weekly_policy_events_table,
    compute_catchup_status,
    compute_latest_period_completion_warnings,
    compute_latest_week_completion_warnings,
    compute_wow_metrics,
    select_last_complete_months,
    select_last_complete_weeks,
)


def sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 1, "rider_count": 100},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 1, "rider_count": 140},
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 2, "rider_count": 70},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 2, "rider_count": 112},
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 3, "rider_count": 60},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 3, "rider_count": 61},
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 4, "rider_count": 40},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 4, "rider_count": 41},
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 5, "rider_count": 10},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 5, "rider_count": 9},
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 6, "rider_count": 8},
            {"week_start": "2026-03-09", "country": "UK", "policy_display": "Slow Service", "event_number": 6, "rider_count": 7},
        ]
    ).assign(week_start=lambda d: pd.to_datetime(d["week_start"]).dt.date)


def test_significance_respects_pct_and_volume_gate():
    df = sample_df()
    thresholds = Thresholds(wow_significance_pct=20.0, min_previous_volume=30, ratio_delta_stable_band=2.0)
    out = compute_wow_metrics(df, thresholds)
    event1_latest = out[(out["event_number"] == 1) & (out["week_start"] == pd.to_datetime("2026-03-09").date())].iloc[0]
    assert bool(event1_latest["is_significant"]) is True
    assert event1_latest["signal"] == "UP_SIG"

    event5_latest = out[(out["event_number"] == 5) & (out["week_start"] == pd.to_datetime("2026-03-09").date())].iloc[0]
    assert bool(event5_latest["is_significant"]) is False


def test_catchup_status_detects_improvement():
    df = sample_df()
    thresholds = Thresholds(ratio_delta_stable_band=2.0)
    out = compute_catchup_status(df, thresholds)
    notif_latest = out[(out["event_category"] == "Notifications") & (out["week_start"] == pd.to_datetime("2026-03-09").date())].iloc[0]
    assert notif_latest["catchup_status"] == "catching_up"


def test_build_health_table_contains_required_columns():
    df = sample_df()
    out = build_health_table(df, Thresholds())
    assert {"wow_pct", "signal", "completion_ratio_pct", "catchup_status"}.issubset(set(out.columns))


def test_select_last_complete_weeks_excludes_current_week():
    today = pd.Timestamp.today().normalize()
    monday_this_week = today - pd.to_timedelta(today.weekday(), unit="D")
    weeks = [monday_this_week - pd.to_timedelta(7 * i, unit="D") for i in [5, 4, 3, 2, 1, 0]]

    df = pd.DataFrame(
        [
            {
                "week_start": w.date(),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 1,
                "rider_count": 10,
            }
            for w in weeks
        ]
    )
    out = select_last_complete_weeks(df, n_weeks=4)
    selected = sorted(pd.to_datetime(out["week_start"]).dt.normalize().unique())
    assert len(selected) == 4
    assert monday_this_week not in selected


def test_build_weekly_policy_events_table_aggregates():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 1, "rider_count": 10},
            {"week_start": "2026-03-02", "country": "FR", "policy_display": "Slow Service", "event_number": 1, "rider_count": 15},
        ]
    )
    out = build_weekly_policy_events_table(df)
    row = out.iloc[0]
    assert row["rider_count"] == 25
    assert row["event_label"] == "Notification Flag"


def test_build_weekly_country_policy_events_table_keeps_country_split():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-02", "country": "UK", "policy_display": "Slow Service", "event_number": 1, "rider_count": 10},
            {"week_start": "2026-03-02", "country": "FR", "policy_display": "Slow Service", "event_number": 1, "rider_count": 15},
        ]
    )
    out = build_weekly_country_policy_events_table(df)
    assert len(out) == 2
    assert set(out["country"]) == {"UK", "FR"}


def test_latest_week_completion_warnings_flags_and_ranks_countries():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-02", "country": "UK", "event_number": 1, "rider_count": 100},
            {"week_start": "2026-03-02", "country": "UK", "event_number": 2, "rider_count": 90},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 1, "rider_count": 100},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 2, "rider_count": 60},
            {"week_start": "2026-03-09", "country": "FR", "event_number": 1, "rider_count": 80},
            {"week_start": "2026-03-09", "country": "FR", "event_number": 2, "rider_count": 70},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 3, "rider_count": 90},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 4, "rider_count": 30},
        ]
    )
    warnings = compute_latest_week_completion_warnings(df, include_country_ranking=True, top_n_countries=3)
    assert len(warnings) >= 1
    notif = [w for w in warnings if w["event_name"] == "Notification Sent"][0]
    assert notif["severity"] == "orange"
    assert notif["emoji"] == "🟠"
    assert notif["top_countries"][0] == "UK"


def test_latest_week_completion_warnings_includes_termination_pair():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-09", "country": "UK", "event_number": 5, "rider_count": 100},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 6, "rider_count": 40},
        ]
    )
    warnings = compute_latest_week_completion_warnings(df, include_country_ranking=False)
    term = [w for w in warnings if w["event_name"] == "Termination Completed"]
    assert len(term) == 1
    assert term[0]["severity"] == "red"


def test_latest_week_completion_warnings_excludes_healthy_rows():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-09", "country": "UK", "event_number": 1, "rider_count": 100},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 2, "rider_count": 95},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 3, "rider_count": 50},
            {"week_start": "2026-03-09", "country": "UK", "event_number": 4, "rider_count": 49},
        ]
    )
    warnings = compute_latest_week_completion_warnings(df, include_country_ranking=False)
    assert warnings == []


def test_select_last_complete_months_excludes_current_month():
    today = pd.Timestamp.today().normalize()
    current_month_start = today.replace(day=1)
    months = [current_month_start - pd.DateOffset(months=i) for i in range(6, 0, -1)]

    df = pd.DataFrame(
        [
            {
                "month_start": m.date(),
                "country": "UK",
                "policy_display": "Slow Service",
                "event_number": 1,
                "rider_count": 10,
            }
            for m in months
        ]
    )
    out = select_last_complete_months(df, n_months=4, period_col="month_start")
    selected = sorted(pd.to_datetime(out["month_start"]).dt.normalize().unique())
    assert len(selected) == 4
    assert current_month_start.normalize() not in selected


def test_latest_period_completion_warnings_with_month_start():
    df = pd.DataFrame(
        [
            {"month_start": "2026-01-01", "country": "UK", "event_number": 1, "rider_count": 100},
            {"month_start": "2026-01-01", "country": "UK", "event_number": 2, "rider_count": 90},
            {"month_start": "2026-02-01", "country": "UK", "event_number": 1, "rider_count": 100},
            {"month_start": "2026-02-01", "country": "UK", "event_number": 2, "rider_count": 60},
            {"month_start": "2026-02-01", "country": "FR", "event_number": 1, "rider_count": 80},
            {"month_start": "2026-02-01", "country": "FR", "event_number": 2, "rider_count": 70},
            {"month_start": "2026-02-01", "country": "UK", "event_number": 3, "rider_count": 90},
            {"month_start": "2026-02-01", "country": "UK", "event_number": 4, "rider_count": 30},
        ]
    )
    warnings = compute_latest_period_completion_warnings(
        df,
        period_col="month_start",
        include_country_ranking=True,
        top_n_countries=3,
    )
    assert len(warnings) >= 1
    notif = [w for w in warnings if w["event_name"] == "Notification Sent"][0]
    assert notif["severity"] == "orange"
    assert notif["latest_period"] == pd.Timestamp("2026-02-01").date()
    assert notif["latest_week"] == notif["latest_period"]
