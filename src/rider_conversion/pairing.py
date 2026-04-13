"""
Batch lookback pairing: each completion (2/4/6) can satisfy every outstanding flag (1/3/5)
of that pair type whose flag date lies in [completion_date − BATCH_LOOKBACK_DAYS, completion_date],
per rider × policy_display × country. Completions are processed in date order.

After batch pairing, a rider-level **termination sweep** applies: any Termination Completed (6)
on date C clears still-pending flags (1/3/5) for that rider on any policy with flag_date in
[C − BATCH_LOOKBACK_DAYS, C].

Pending notification flags (1) with a distinct parent rider may then be satisfied by a
**parent notification proxy**: event 2 on the parent's rider_id for the same policy and country
with FLAG_DATE in [sub_flag_date, sub_flag_date + PARENT_NOTIFICATION_PROXY_DAYS].

Each source row is one occurrence; duplicate (rider, day, event) rows are distinct.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from src.config import (
    BATCH_LOOKBACK_DAYS,
    CATCHUP_PAIRS,
    EVENT_MAPPINGS,
    PARENT_NOTIFICATION_PROXY_DAYS,
)

from src.rider_conversion.periods import AnalysisWindow


def _week_start_monday(d: date) -> date:
    ts = pd.Timestamp(d)
    monday = ts - pd.Timedelta(days=int(ts.weekday()))
    return monday.date()


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _pair_batch_lookback(
    flag_dates: list[date],
    comp_dates: list[date],
    *,
    lookback_days: int,
) -> list[tuple[date, date | None]]:
    """
    For each flag index, return (flag_date, completion_date or None).

    Process each completion occurrence in chronological order; each completion C assigns
    all still-unassigned flags with flag_date in [C - lookback_days, C] (inclusive).
    """
    n = len(flag_dates)
    if n == 0:
        return []

    unassigned = set(range(n))
    completed_at: dict[int, date | None] = {i: None for i in range(n)}

    comp_indices = sorted(range(len(comp_dates)), key=lambda j: (comp_dates[j], j))
    for j in comp_indices:
        C = comp_dates[j]
        window_start = C - timedelta(days=lookback_days)
        to_assign = sorted(
            i for i in unassigned if window_start <= flag_dates[i] <= C
        )
        for i in to_assign:
            completed_at[i] = C
            unassigned.discard(i)

    return [(flag_dates[i], completed_at[i]) for i in range(n)]


def _flag_row_parent_id(flag_rows: pd.DataFrame, idx: int) -> object:
    if "parent_rider_id" not in flag_rows.columns:
        return pd.NA
    v = flag_rows["parent_rider_id"].iloc[idx]
    return v if pd.notna(v) else pd.NA


def pair_flags_to_completions(events_df: pd.DataFrame, cohort_window: AnalysisWindow) -> pd.DataFrame:
    """
    Run batch lookback pairing on all rows in events_df; return one row per flag occurrence
    in cohort_window.

    Expects scoped columns: rider_id, flag_date, country, policy_display, event_number.
    Optional: parent_rider_id (for notification flags on sub-accounts).
    """
    cols = [
        "rider_id",
        "country",
        "policy_display",
        "flag_event_number",
        "completed_event_number",
        "flag_date",
        "completed_date",
        "days_to_complete",
        "status",
        "flag_cohort_week",
        "flag_cohort_month",
        "event_category",
        "pairing_source",
        "parent_rider_id",
    ]
    if events_df.empty:
        return pd.DataFrame(columns=cols)

    required = {"rider_id", "flag_date", "country", "policy_display", "event_number"}
    missing = required - set(events_df.columns)
    if missing:
        raise ValueError(f"pair_flags_to_completions: missing columns {sorted(missing)}")

    work = events_df.copy()
    work["flag_date"] = pd.to_datetime(work["flag_date"]).dt.date
    work["event_number"] = work["event_number"].astype(int)
    if "parent_rider_id" not in work.columns:
        work["parent_rider_id"] = pd.NA
    else:
        work["parent_rider_id"] = pd.to_numeric(work["parent_rider_id"], errors="coerce").astype("Int64")

    rows_out: list[dict] = []

    group_cols = ["rider_id", "policy_display", "country"]
    for key, g in work.groupby(group_cols, sort=False):
        g_sorted = g.sort_values(["flag_date", "event_number"], kind="mergesort")
        rider_id, policy_display, country = key

        for flag_e, comp_e in CATCHUP_PAIRS:
            sub = g_sorted[g_sorted["event_number"].isin((flag_e, comp_e))]
            flag_rows = sub[sub["event_number"] == flag_e]
            comp_rows = sub[sub["event_number"] == comp_e]
            flag_dates = flag_rows["flag_date"].tolist()
            comp_dates = comp_rows["flag_date"].tolist()
            paired = _pair_batch_lookback(
                flag_dates,
                comp_dates,
                lookback_days=BATCH_LOOKBACK_DAYS,
            )

            for idx, (fd, cd) in enumerate(paired):
                if fd < cohort_window.start_date or fd > cohort_window.end_date:
                    continue
                if cd is not None:
                    days = (cd - fd).days
                    status = "converted"
                else:
                    days = pd.NA
                    status = "pending"
                cat = EVENT_MAPPINGS[flag_e]["category"]
                parent_rid = _flag_row_parent_id(flag_rows, idx) if flag_e == 1 else pd.NA
                rows_out.append(
                    {
                        "rider_id": rider_id,
                        "country": country,
                        "policy_display": policy_display,
                        "flag_event_number": flag_e,
                        "completed_event_number": comp_e,
                        "flag_date": fd,
                        "completed_date": cd,
                        "days_to_complete": days,
                        "status": status,
                        "flag_cohort_week": _week_start_monday(fd),
                        "flag_cohort_month": _month_start(fd),
                        "event_category": cat,
                        "pairing_source": "batch",
                        "parent_rider_id": parent_rid,
                    }
                )

    if not rows_out:
        return pd.DataFrame(columns=cols)

    _apply_termination_rider_sweep(rows_out, work, lookback_days=BATCH_LOOKBACK_DAYS)
    _apply_parent_notification_proxy(rows_out, work, proxy_days=PARENT_NOTIFICATION_PROXY_DAYS)

    out = pd.DataFrame(rows_out)
    return out[cols]


def _apply_termination_rider_sweep(
    rows_out: list[dict],
    events_df: pd.DataFrame,
    *,
    lookback_days: int,
) -> None:
    """
    After batch pairing: any Termination Completed (event 6) on date C for rider_id satisfies every
    still-pending flag row (types 1/3/5, any policy/country) with flag_date in [C − lookback_days, C].
    Mutates rows_out in place.
    """
    term = events_df[events_df["event_number"] == 6]
    if term.empty:
        return
    t = term.copy()
    t["flag_date"] = pd.to_datetime(t["flag_date"]).dt.date
    sweep_keys = t[["rider_id", "flag_date"]].drop_duplicates().sort_values("flag_date")
    for _, sk in sweep_keys.iterrows():
        rid = sk["rider_id"]
        c_date = sk["flag_date"]
        window_start = c_date - timedelta(days=lookback_days)
        for row in rows_out:
            if row.get("status") != "pending":
                continue
            if row["rider_id"] != rid:
                continue
            fe = int(row["flag_event_number"])
            if fe not in (1, 3, 5):
                continue
            fd = row["flag_date"]
            if not (window_start <= fd <= c_date):
                continue
            row["status"] = "converted"
            row["completed_date"] = c_date
            row["completed_event_number"] = 6
            row["days_to_complete"] = (c_date - fd).days
            row["pairing_source"] = "termination_sweep"


def _apply_parent_notification_proxy(
    rows_out: list[dict],
    events_df: pd.DataFrame,
    *,
    proxy_days: int,
) -> None:
    """
    Sub notification flag still pending: satisfy if parent's event 2 exists for same policy/country
    with flag_date in [sub_flag, sub_flag + proxy_days]. Mutates rows_out in place.
    """
    comps = events_df[events_df["event_number"] == 2].copy()
    if comps.empty:
        return
    comps["flag_date"] = pd.to_datetime(comps["flag_date"]).dt.date
    comps["rider_id"] = pd.to_numeric(comps["rider_id"], errors="coerce").astype("Int64")

    for row in rows_out:
        if row.get("status") != "pending":
            continue
        if int(row["flag_event_number"]) != 1:
            continue
        pr = row.get("parent_rider_id")
        if pr is None or pd.isna(pr):
            continue
        pr_int = int(pr)
        rid = row["rider_id"]
        if pd.notna(rid) and pr_int == int(rid):
            continue
        fd = row["flag_date"]
        window_end = fd + timedelta(days=proxy_days)
        pol = row["policy_display"]
        ctry = row["country"]
        cand = comps[
            (comps["rider_id"] == pr_int)
            & (comps["policy_display"] == pol)
            & (comps["country"] == ctry)
            & (comps["flag_date"] >= fd)
            & (comps["flag_date"] <= window_end)
        ]
        if cand.empty:
            continue
        cd = cand["flag_date"].min()
        row["status"] = "converted"
        row["completed_date"] = cd
        row["completed_event_number"] = 2
        row["days_to_complete"] = (cd - fd).days
        row["pairing_source"] = "parent_account_proxy"
