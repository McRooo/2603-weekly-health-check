"""Aggregations on pair-level output (no SLA thresholds in Phase 1)."""

from __future__ import annotations

import pandas as pd


def _quantile(series: pd.Series, q: float) -> float:
    s = series.dropna()
    if s.empty:
        return float("nan")
    return float(s.quantile(q))


def _agg_block(g: pd.DataFrame) -> dict:
    conv = g[g["status"] == "converted"]
    days = pd.to_numeric(conv["days_to_complete"], errors="coerce")
    return {
        "n_flags": len(g),
        "n_converted": int((g["status"] == "converted").sum()),
        "n_pending": int((g["status"] == "pending").sum()),
        "median_days": _quantile(days, 0.5),
        "p90_days": _quantile(days, 0.90),
        "p95_days": _quantile(days, 0.95),
    }


def _grouped_summaries(pairs_df: pd.DataFrame, gcols: list[str]) -> pd.DataFrame:
    value_cols = ["n_flags", "n_converted", "n_pending", "median_days", "p90_days", "p95_days"]
    if pairs_df.empty:
        return pd.DataFrame(columns=gcols + value_cols)

    rows = []
    for keys, g in pairs_df.groupby(gcols, sort=False):
        if not isinstance(keys, tuple):
            keys = (keys,)
        row = dict(zip(gcols, keys))
        row.update(_agg_block(g))
        rows.append(row)
    return pd.DataFrame(rows)


def summarize_by_flag_week(
    pairs_df: pd.DataFrame,
    *,
    group_country: bool = False,
) -> pd.DataFrame:
    """Counts and latency quantiles by flag_cohort_week (and policy; optional country)."""
    gcols = ["flag_cohort_week", "policy_display"]
    if group_country:
        gcols.append("country")
    return _grouped_summaries(pairs_df, gcols)


def summarize_by_flag_month(
    pairs_df: pd.DataFrame,
    *,
    group_country: bool = False,
) -> pd.DataFrame:
    """Same as summarize_by_flag_week but keyed by flag_cohort_month."""
    gcols = ["flag_cohort_month", "policy_display"]
    if group_country:
        gcols.append("country")
    return _grouped_summaries(pairs_df, gcols)


def summarize_cohort_totals(
    pairs_df: pd.DataFrame,
    *,
    group_country: bool = False,
) -> pd.DataFrame:
    """Single-layer rollup over the whole pairs table (custom date windows)."""
    gcols = ["policy_display"]
    if group_country:
        gcols.append("country")
    return _grouped_summaries(pairs_df, gcols)
