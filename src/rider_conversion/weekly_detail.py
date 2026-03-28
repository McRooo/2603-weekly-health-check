"""FIFO pair rollups for Detailed Weekly Events (FIFO) — six-row pivot tables."""

from __future__ import annotations

from datetime import date
from itertools import product

import pandas as pd

from src.config import EVENT_MAPPINGS

# display_row_id 1–6 for styling (pairs 1–2, 3–4, 5–6); labels match plan wording.
FIFO_DISPLAY_LABELS: dict[int, str] = {
    1: "Notification flag",
    2: "Notification converted",
    3: "Review flag",
    4: "Review converted",
    5: "Offboarding/termination flag",
    6: "Offboarding/termination converted",
}

_FLAG_EVENTS = (1, 3, 5)


def _normalize_week(w) -> date:
    if isinstance(w, date) and not isinstance(w, pd.Timestamp):
        return w
    return pd.to_datetime(w).date()


def _expand_six_rows(
    agg: pd.DataFrame,
    *,
    period_col: str,
    include_country: bool,
) -> pd.DataFrame:
    """From grouped n_flags / n_converted per flag_event_number → six logical rows."""
    rows: list[dict] = []
    for _, r in agg.iterrows():
        fe = int(r["flag_event_number"])
        if fe not in _FLAG_EVENTS:
            continue
        pair_conv = fe + 1
        ws = _normalize_week(r[period_col])
        base = {
            period_col: ws,
            "policy_display": r["policy_display"],
            "event_category": "",
            "event_type": "",
        }
        if include_country:
            base["country"] = r["country"]

        n_flags = int(r["n_flags"])
        n_conv = int(r["n_converted"])

        for display_id, count in ((fe, n_flags), (pair_conv, n_conv)):
            em = EVENT_MAPPINGS[display_id]
            row = {
                **base,
                "event_number": display_id,
                "event_label": FIFO_DISPLAY_LABELS[display_id],
                "event_category": em["category"],
                "event_type": em["type"],
                "rider_count": count,
            }
            rows.append(row)

    if not rows:
        cols = [
            period_col,
            "policy_display",
            "event_number",
            "event_label",
            "event_category",
            "event_type",
            "rider_count",
        ]
        if include_country:
            cols.insert(2, "country")
        return pd.DataFrame(columns=cols)

    out = pd.DataFrame(rows)
    order = [1, 2, 3, 4, 5, 6]
    out["event_number"] = pd.Categorical(out["event_number"], categories=order, ordered=True)
    out = out.sort_values([period_col, "policy_display"] + (["country"] if include_country else []) + ["event_number"])
    out["event_number"] = out["event_number"].astype(int)
    return out


def _densify_policy(
    df: pd.DataFrame,
    week_starts: list[date],
    *,
    period_col: str,
) -> pd.DataFrame:
    """Ensure each policy × week × event_number 1–6 has a row (zeros where missing)."""
    if df.empty:
        return df
    policies = sorted(df["policy_display"].unique())
    keys: list[tuple] = []
    for pol, ws, eid in product(policies, week_starts, range(1, 7)):
        keys.append((ws, pol, eid))
    tpl = pd.DataFrame(keys, columns=[period_col, "policy_display", "event_number"])
    for eid in range(1, 7):
        m = EVENT_MAPPINGS[eid]
        mask = tpl["event_number"] == eid
        tpl.loc[mask, "event_label"] = FIFO_DISPLAY_LABELS[eid]
        tpl.loc[mask, "event_category"] = m["category"]
        tpl.loc[mask, "event_type"] = m["type"]
    counts = df[[period_col, "policy_display", "event_number", "rider_count"]].copy()
    merged = tpl.merge(counts, on=[period_col, "policy_display", "event_number"], how="left")
    merged["rider_count"] = pd.to_numeric(merged["rider_count"], errors="coerce").fillna(0).astype(int)
    return merged.sort_values([period_col, "policy_display", "event_number"])


def _densify_country(
    df: pd.DataFrame,
    week_starts: list[date],
    *,
    period_col: str,
) -> pd.DataFrame:
    """Ensure each country × policy × week × event_number 1–6 has a row."""
    if df.empty:
        return df
    triples = df[["country", "policy_display"]].drop_duplicates()
    keys: list[tuple] = []
    for _, tr in triples.iterrows():
        co, pol = tr["country"], tr["policy_display"]
        for ws, eid in product(week_starts, range(1, 7)):
            keys.append((ws, co, pol, eid))
    tpl = pd.DataFrame(keys, columns=[period_col, "country", "policy_display", "event_number"])
    for eid in range(1, 7):
        m = EVENT_MAPPINGS[eid]
        mask = tpl["event_number"] == eid
        tpl.loc[mask, "event_label"] = FIFO_DISPLAY_LABELS[eid]
        tpl.loc[mask, "event_category"] = m["category"]
        tpl.loc[mask, "event_type"] = m["type"]
    counts = df[[period_col, "country", "policy_display", "event_number", "rider_count"]].copy()
    merged = tpl.merge(counts, on=[period_col, "country", "policy_display", "event_number"], how="left")
    merged["rider_count"] = pd.to_numeric(merged["rider_count"], errors="coerce").fillna(0).astype(int)
    return merged.sort_values([period_col, "policy_display", "country", "event_number"])


def build_fifo_period_policy_table(
    pairs_df: pd.DataFrame,
    week_starts: list[date],
    *,
    period_col: str = "week_start",
    policy_subset: list[str] | None = None,
) -> pd.DataFrame:
    """
    Long-form table: one row per period × policy × display row (1–6), values = FIFO counts.

    `pairs_df` is output of `pair_flags_to_completions` (scoped). Weeks are filtered to
    `week_starts` (Monday dates).
    """
    if pairs_df.empty:
        return pd.DataFrame(
            columns=[
                period_col,
                "policy_display",
                "event_number",
                "event_label",
                "event_category",
                "event_type",
                "rider_count",
            ]
        )

    ws_set = {_normalize_week(w) for w in week_starts}
    work = pairs_df.copy()
    work["_ws"] = work["flag_cohort_week"].map(_normalize_week)
    work = work[work["_ws"].isin(ws_set)]
    if policy_subset is not None:
        work = work[work["policy_display"].isin(policy_subset)]
    if work.empty:
        return pd.DataFrame(
            columns=[
                period_col,
                "policy_display",
                "event_number",
                "event_label",
                "event_category",
                "event_type",
                "rider_count",
            ]
        )

    work = work.rename(columns={"_ws": period_col})

    agg = (
        work.groupby([period_col, "policy_display", "flag_event_number"], as_index=False)
        .agg(
            n_flags=("status", "count"),
            n_converted=("status", lambda s: int((s == "converted").sum())),
        )
    )
    agg = agg[agg["flag_event_number"].isin(_FLAG_EVENTS)]

    out = _expand_six_rows(agg, period_col=period_col, include_country=False)
    if out.empty:
        return out
    return _densify_policy(out, week_starts, period_col=period_col)


def build_fifo_period_country_table(
    pairs_df: pd.DataFrame,
    week_starts: list[date],
    *,
    period_col: str = "week_start",
    policy_subset: list[str] | None = None,
    country_subset: list[str] | None = None,
) -> pd.DataFrame:
    """Country × policy × six rows × period (for per-country expanders)."""
    if pairs_df.empty:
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

    ws_set = {_normalize_week(w) for w in week_starts}
    work = pairs_df.copy()
    work["_ws"] = work["flag_cohort_week"].map(_normalize_week)
    work = work[work["_ws"].isin(ws_set)]
    if policy_subset is not None:
        work = work[work["policy_display"].isin(policy_subset)]
    if country_subset is not None:
        work = work[work["country"].isin(country_subset)]
    if work.empty:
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

    work = work.rename(columns={"_ws": period_col})

    agg = (
        work.groupby([period_col, "country", "policy_display", "flag_event_number"], as_index=False)
        .agg(
            n_flags=("status", "count"),
            n_converted=("status", lambda s: int((s == "converted").sum())),
        )
    )
    agg = agg[agg["flag_event_number"].isin(_FLAG_EVENTS)]

    out = _expand_six_rows(agg, period_col=period_col, include_country=True)
    if out.empty:
        return out
    return _densify_country(out, week_starts, period_col=period_col)
