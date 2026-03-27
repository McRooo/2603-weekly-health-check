"""
FIFO pairing: each flag event (1,3,5) matches the earliest unused completion (2,4,6)
on or after that flag's date, per rider × policy_display × country.

Each source row is one occurrence; duplicate (rider, day, event) rows are distinct.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from src.config import CATCHUP_PAIRS, EVENT_MAPPINGS

from src.rider_conversion.periods import AnalysisWindow


def _week_start_monday(d: date) -> date:
    ts = pd.Timestamp(d)
    monday = ts - pd.Timedelta(days=int(ts.weekday()))
    return monday.date()


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _pair_fifo_one_pair(flag_dates: list[date], comp_dates: list[date]) -> list[tuple[date, date | None]]:
    """For each flag in order, take earliest unused completion with date >= flag."""
    ci = 0
    n = len(comp_dates)
    out: list[tuple[date, date | None]] = []
    for f in flag_dates:
        while ci < n and comp_dates[ci] < f:
            ci += 1
        if ci < n:
            out.append((f, comp_dates[ci]))
            ci += 1
        else:
            out.append((f, None))
    return out


def pair_flags_to_completions(events_df: pd.DataFrame, cohort_window: AnalysisWindow) -> pd.DataFrame:
    """
    Run FIFO on all rows in events_df; return one row per flag occurrence in cohort_window.

    Expects scoped columns: rider_id, flag_date, country, policy_display, event_number.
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
            paired = _pair_fifo_one_pair(flag_dates, comp_dates)

            for fd, cd in paired:
                if fd < cohort_window.start_date or fd > cohort_window.end_date:
                    continue
                if cd is not None:
                    days = (cd - fd).days
                    status = "converted"
                else:
                    days = pd.NA
                    status = "pending"
                cat = EVENT_MAPPINGS[flag_e]["category"]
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
                    }
                )

    if not rows_out:
        return pd.DataFrame(columns=cols)

    out = pd.DataFrame(rows_out)
    return out[cols]
