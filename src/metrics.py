"""Metric calculations for weekly health dashboard."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import CATCHUP_PAIRS, EVENT_MAPPINGS, Thresholds


def _safe_wow_pct(current: float, previous: float) -> float | None:
    if pd.isna(current) or pd.isna(previous):
        return None
    if previous == 0:
        return None
    return ((current - previous) / previous) * 100.0


def compute_wow_metrics(df: pd.DataFrame, thresholds: Thresholds) -> pd.DataFrame:
    """Compute WoW metrics at country/policy/event grain."""
    if df.empty:
        return df.copy()

    out = df.copy()
    out = out.sort_values(["country", "policy_display", "event_number", "week_start"])

    group_cols = ["country", "policy_display", "event_number"]
    out["prev_week_count"] = out.groupby(group_cols)["rider_count"].shift(1)
    out["wow_delta"] = out["rider_count"] - out["prev_week_count"]
    out["wow_pct"] = np.vectorize(_safe_wow_pct, otypes=[float])(out["rider_count"], out["prev_week_count"])
    out["wow_pct"] = pd.to_numeric(out["wow_pct"], errors="coerce")

    out["is_significant"] = (
        out["prev_week_count"].ge(thresholds.min_previous_volume)
        & out["wow_pct"].abs().ge(thresholds.wow_significance_pct)
    )

    out["signal"] = np.where(
        out["is_significant"] & out["wow_delta"].gt(0),
        "UP_SIG",
        np.where(out["is_significant"] & out["wow_delta"].lt(0), "DOWN_SIG", "NORMAL"),
    )

    out["event_label"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["name"])
    out["event_category"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["category"])
    out["event_type"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["type"])

    return out


def _catchup_label(delta_pp: float | None, stable_band: float) -> str:
    if delta_pp is None or pd.isna(delta_pp):
        return "n/a"
    if delta_pp > stable_band:
        return "catching_up"
    if delta_pp < -stable_band:
        return "falling_behind"
    return "stable"


def compute_catchup_status(df: pd.DataFrame, thresholds: Thresholds) -> pd.DataFrame:
    """Compute completion ratio + catch-up status per category."""
    if df.empty:
        return df.copy()

    rows = []
    base_cols = ["week_start", "country", "policy_display"]
    for flag_event, completed_event in CATCHUP_PAIRS:
        flag_df = (
            df[df["event_number"] == flag_event][base_cols + ["rider_count"]]
            .rename(columns={"rider_count": "flag_count"})
            .copy()
        )
        comp_df = (
            df[df["event_number"] == completed_event][base_cols + ["rider_count"]]
            .rename(columns={"rider_count": "completed_count"})
            .copy()
        )
        merged = flag_df.merge(comp_df, on=base_cols, how="outer").fillna(0)
        merged["completion_ratio_pct"] = np.where(
            merged["flag_count"] > 0,
            (merged["completed_count"] / merged["flag_count"]) * 100.0,
            np.nan,
        )
        merged = merged.sort_values(base_cols)
        merged["prev_completion_ratio_pct"] = merged.groupby(["country", "policy_display"])[
            "completion_ratio_pct"
        ].shift(1)
        merged["ratio_delta_pp"] = merged["completion_ratio_pct"] - merged["prev_completion_ratio_pct"]
        merged["catchup_status"] = merged["ratio_delta_pp"].map(
            lambda x: _catchup_label(x, thresholds.ratio_delta_stable_band)
        )
        merged["event_category"] = EVENT_MAPPINGS[flag_event]["category"]
        rows.append(
            merged[
                base_cols
                + [
                    "event_category",
                    "completion_ratio_pct",
                    "prev_completion_ratio_pct",
                    "ratio_delta_pp",
                    "catchup_status",
                ]
            ]
        )

    return pd.concat(rows, ignore_index=True)


def build_health_table(df: pd.DataFrame, thresholds: Thresholds) -> pd.DataFrame:
    """Build final dashboard table by joining WoW and catch-up views."""
    wow = compute_wow_metrics(df, thresholds)
    catchup = compute_catchup_status(df, thresholds)

    if wow.empty:
        return wow

    joined = wow.merge(
        catchup,
        on=["week_start", "country", "policy_display", "event_category"],
        how="left",
    )
    return joined.sort_values(["week_start", "policy_display", "country", "event_number"])


def select_last_complete_weeks(df: pd.DataFrame, n_weeks: int = 4) -> pd.DataFrame:
    """Return rows belonging to the last N complete weeks, excluding current week."""
    if df.empty:
        return df.copy()

    current_week_start = pd.Timestamp.today().normalize() - pd.to_timedelta(pd.Timestamp.today().weekday(), unit="D")
    weeks = sorted(pd.to_datetime(df["week_start"]).dt.normalize().unique())
    complete_weeks = [w for w in weeks if w < current_week_start]
    selected = complete_weeks[-n_weeks:]
    if not selected:
        return df.iloc[0:0].copy()
    mask = pd.to_datetime(df["week_start"]).dt.normalize().isin(selected)
    return df[mask].copy()


def select_last_complete_months(df: pd.DataFrame, n_months: int, period_col: str = "month_start") -> pd.DataFrame:
    """Return rows belonging to the last N complete calendar months, excluding the current partial month."""
    if df.empty:
        return df.copy()

    today = pd.Timestamp.today().normalize()
    current_month_start = today.replace(day=1)
    months = sorted(pd.to_datetime(df[period_col]).dt.normalize().unique())
    complete_months = [m for m in months if m < current_month_start]
    selected = complete_months[-n_months:]
    if not selected:
        return df.iloc[0:0].copy()
    mask = pd.to_datetime(df[period_col]).dt.normalize().isin(selected)
    return df[mask].copy()


def build_period_policy_events_table(df: pd.DataFrame, period_col: str) -> pd.DataFrame:
    """Aggregate totals by policy and event for each period (week or month)."""
    if df.empty:
        return pd.DataFrame(
            columns=[period_col, "policy_display", "event_number", "event_label", "event_category", "event_type", "rider_count"]
        )

    out = (
        df.groupby([period_col, "policy_display", "event_number"], as_index=False)["rider_count"]
        .sum()
        .sort_values([period_col, "policy_display", "event_number"])
    )
    out["event_label"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["name"])
    out["event_category"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["category"])
    out["event_type"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["type"])
    return out


def build_period_country_policy_events_table(df: pd.DataFrame, period_col: str) -> pd.DataFrame:
    """Aggregate totals by country, policy and event for each period."""
    if df.empty:
        return pd.DataFrame(
            columns=[
                period_col,
                "country",
                "policy_display",
                "event_number",
                "event_label",
                "event_category",
                "event_type",
                "rider_count",
            ]
        )

    out = (
        df.groupby([period_col, "country", "policy_display", "event_number"], as_index=False)["rider_count"]
        .sum()
        .sort_values([period_col, "country", "policy_display", "event_number"])
    )
    out["event_label"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["name"])
    out["event_category"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["category"])
    out["event_type"] = out["event_number"].map(lambda x: EVENT_MAPPINGS[int(x)]["type"])
    return out


def build_weekly_policy_events_table(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate weekly totals by policy and event."""
    return build_period_policy_events_table(df, period_col="week_start")


def build_weekly_country_policy_events_table(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate weekly totals by country, policy and event."""
    return build_period_country_policy_events_table(df, period_col="week_start")


def _warning_severity_from_ratio(ratio: float | None) -> str | None:
    """Map completion ratio to warning severity. Returns None for healthy/non-computable."""
    if ratio is None or pd.isna(ratio):
        return None
    if ratio >= 0.90:
        return None
    if ratio >= 0.75:
        return "yellow"
    if ratio >= 0.50:
        return "orange"
    return "red"


def _warning_emoji(severity: str) -> str:
    return {"yellow": "🟡", "orange": "🟠", "red": "🔴"}.get(severity, "⚪")


DEFAULT_COMPLETION_PAIR_DEFS: list[tuple[int, int, str]] = [
    (1, 2, "Notification Sent"),
    (3, 4, "Review Completed"),
    (5, 6, "Termination Completed"),
]


def compute_latest_period_completion_warnings(
    df: pd.DataFrame,
    period_col: str,
    include_country_ranking: bool = True,
    top_n_countries: int = 3,
    *,
    pair_defs: list[tuple[int, int, str]] | None = None,
) -> list[dict]:
    """
    Compute warning rows for latest period only (week or month), for completion pairs:
    completed ÷ flag ratios below thresholds (default: notification, review, termination rows).
    """
    if df.empty:
        return []

    required = {period_col, "event_number", "rider_count"}
    if not required.issubset(df.columns):
        return []

    ps = pd.to_datetime(df[period_col])
    latest_ts = ps.max()
    if pd.isna(latest_ts):
        return []
    period_df = df[ps == latest_ts].copy()
    if period_df.empty:
        return []

    defs = pair_defs if pair_defs is not None else DEFAULT_COMPLETION_PAIR_DEFS
    warnings = []

    for flag_event, completed_event, event_name in defs:
        flag_total = float(period_df.loc[period_df["event_number"] == flag_event, "rider_count"].sum())
        completed_total = float(period_df.loc[period_df["event_number"] == completed_event, "rider_count"].sum())
        ratio = None if flag_total <= 0 else (completed_total / flag_total)
        severity = _warning_severity_from_ratio(ratio)
        if severity is None:
            continue

        period_date = pd.Timestamp(latest_ts).date()
        warning_row = {
            "emoji": _warning_emoji(severity),
            "severity": severity,
            "event_name": event_name,
            "compliance_pct": ratio * 100.0 if ratio is not None else None,
            "latest_period": period_date,
            "latest_week": period_date,
            "top_countries": [],
        }

        if include_country_ranking and "country" in period_df.columns:
            flag_by_country = (
                period_df[period_df["event_number"] == flag_event]
                .groupby("country", as_index=False)["rider_count"]
                .sum()
                .rename(columns={"rider_count": "flag_count"})
            )
            comp_by_country = (
                period_df[period_df["event_number"] == completed_event]
                .groupby("country", as_index=False)["rider_count"]
                .sum()
                .rename(columns={"rider_count": "completed_count"})
            )
            merged = flag_by_country.merge(comp_by_country, on="country", how="outer").fillna(0)
            merged["gap"] = (merged["flag_count"] - merged["completed_count"]).clip(lower=0)
            merged = merged.sort_values(["gap", "flag_count", "country"], ascending=[False, False, True])
            top = merged[merged["gap"] > 0].head(top_n_countries)
            warning_row["top_countries"] = top["country"].astype(str).tolist()

        warnings.append(warning_row)

    severity_order = {"red": 0, "orange": 1, "yellow": 2}
    warnings.sort(key=lambda x: (severity_order.get(x["severity"], 9), x["event_name"]))
    return warnings


def compute_latest_week_completion_warnings(
    df: pd.DataFrame,
    include_country_ranking: bool = True,
    top_n_countries: int = 3,
) -> list[dict]:
    """Backward-compatible wrapper for latest complete week."""
    return compute_latest_period_completion_warnings(
        df,
        period_col="week_start",
        include_country_ranking=include_country_ranking,
        top_n_countries=top_n_countries,
    )
