"""Streamlit UI for rider-level flag→completion (Phase 2 entry point)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from src.config import EVENT_MAPPINGS

from src.rider_conversion.data import load_rider_policy_event_rows
from src.rider_conversion.pairing import pair_flags_to_completions
from src.rider_conversion.periods import AnalysisWindow, analysis_window_from_ui_mode
from src.rider_conversion.scoping import scope_rider_policy_events
from src.rider_conversion.stats import (
    summarize_by_flag_month,
    summarize_by_flag_week,
    summarize_cohort_totals,
)

_SUMMARY_MODES = ("By flag week", "By flag month", "Cohort totals only")

# Stable order: notification → review → offboarding (matches EVENT_MAPPINGS / pairing output).
_EVENT_CATEGORY_ORDER: tuple[str, ...] = tuple(
    dict.fromkeys(EVENT_MAPPINGS[k]["category"] for k in sorted(EVENT_MAPPINGS))
)

_EVENT_CATEGORY_HELP = {
    "Notifications": "Notification flag → notification sent",
    "Manual reviews": "Review flag → review completed",
    "Offboarding": "Termination flag → termination completed",
}


@st.cache_data(ttl=300, show_spinner="Loading rider policy events…")
def _cached_rider_pipeline(
    start_iso: str,
    end_iso: str,
    as_of_iso: str,
    history_padding_days: int,
) -> tuple[int, int, pd.DataFrame]:
    window = AnalysisWindow(date.fromisoformat(start_iso), date.fromisoformat(end_iso))
    as_of = date.fromisoformat(as_of_iso)
    raw = load_rider_policy_event_rows(
        window,
        as_of_date=as_of,
        history_padding_days=int(history_padding_days),
    )
    scoped = scope_rider_policy_events(raw)
    pairs = pair_flags_to_completions(scoped, window)
    return len(raw), len(scoped), pairs


def render_rider_conversion_page() -> None:
    st.title("Rider conversion")
    st.caption(
        "Rider-level batch pairing (28-day lookback) plus termination rider sweep (event 6 can clear pending 1/3/5 on any policy). "
        "Latency is whole days from FLAG_DATE. Distinct from aggregate WoW / catch-up on the other pages."
    )

    st.sidebar.subheader("Rider conversion — period")
    period_mode = st.sidebar.radio(
        "Cohort period",
        options=["last_complete_week", "last_complete_month", "custom"],
        format_func=lambda x: {
            "last_complete_week": "Last complete week",
            "last_complete_month": "Last complete month",
            "custom": "Custom date range",
        }[x],
        index=0,
    )

    anchor = st.sidebar.date_input(
        "Reference date (for presets)",
        value=date.today(),
        help="Last complete week/month are computed as of this calendar date.",
    )

    if period_mode == "custom":
        c1, c2 = st.sidebar.columns(2)
        with c1:
            custom_start = st.date_input("Cohort start (inclusive)", value=anchor.replace(day=1))
        with c2:
            custom_end = st.date_input("Cohort end (inclusive)", value=anchor)
    else:
        custom_start = custom_end = anchor

    try:
        window = analysis_window_from_ui_mode(
            period_mode,
            anchor=anchor,
            custom_start=custom_start,
            custom_end=custom_end,
        )
    except ValueError as e:
        st.error(str(e))
        return

    st.sidebar.caption(
        f"Flag cohort: **{window.start_date}** → **{window.end_date}** (inclusive)."
    )

    as_of = st.sidebar.date_input(
        "As-of date (load completions through)",
        value=date.today(),
        help="Rows loaded with FLAG_DATE through this date (Snowflake side). Use for right-censoring / reproducible runs.",
    )
    if as_of < window.end_date:
        st.sidebar.warning("As-of is before cohort end — recent flags may show as pending.")

    history_padding = st.sidebar.number_input(
        "History padding (days before cohort start)",
        min_value=0,
        max_value=365,
        value=0,
        help="Extra event history for FIFO at the cohort boundary.",
    )

    summary_mode = st.sidebar.selectbox("Summary breakdown", options=list(_SUMMARY_MODES), index=0)

    if st.sidebar.button("Clear rider cache", help="Invalidate cached Snowflake loads for this page."):
        _cached_rider_pipeline.clear()
        st.rerun()

    try:
        n_raw, n_scoped, pairs = _cached_rider_pipeline(
            window.start_date.isoformat(),
            window.end_date.isoformat(),
            as_of.isoformat(),
            history_padding,
        )
    except Exception as e:
        st.error(f"Failed to load or process data: {e}")
        return

    st.metric("Snowflake event rows (scoped)", f"{n_scoped:,}")
    st.caption(f"{n_raw:,} rows before policy/country exclusions.")
    if pairs.empty:
        st.warning("No paired flag rows in this cohort (check period, as-of, or data availability).")
        return

    pol_opts = sorted(pairs["policy_display"].dropna().unique())
    co_opts = sorted(pairs["country"].dropna().unique())
    cat_present = pairs["event_category"].dropna().unique()
    cat_opts = [c for c in _EVENT_CATEGORY_ORDER if c in set(cat_present)]
    cat_opts += sorted(set(cat_present) - set(cat_opts))

    def _format_event_category(cat: str) -> str:
        base = _EVENT_CATEGORY_HELP.get(cat, cat)
        return f"{cat} — {base}"

    with st.expander("Filters", expanded=False):
        sel_cat = st.multiselect(
            "Event category (flag pipeline)",
            options=cat_opts,
            default=cat_opts,
            format_func=_format_event_category,
            help="Notifications, manual reviews, or offboarding/termination — same buckets as flag event types in config.",
        )
        sel_pol = st.multiselect("Policies", options=pol_opts, default=pol_opts)
        sel_co = st.multiselect("Countries", options=co_opts, default=co_opts)

    if not sel_cat:
        st.info("Select at least one event category.")
        return

    filt = pairs[
        pairs["event_category"].isin(sel_cat)
        & pairs["policy_display"].isin(sel_pol)
        & pairs["country"].isin(sel_co)
    ].copy()
    if filt.empty:
        st.info("No rows after filters.")
        return

    n_conv = int((filt["status"] == "converted").sum())
    n_pend = int((filt["status"] == "pending").sum())
    n_tot = len(filt)
    pct = 100.0 * n_conv / n_tot if n_tot else 0.0
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Flags in cohort (filtered)", f"{n_tot:,}")
    m2.metric("Converted", f"{n_conv:,}")
    m3.metric("Pending", f"{n_pend:,}")
    m4.metric("Converted %", f"{pct:.1f}%")

    if summary_mode == "By flag week":
        summ = summarize_by_flag_week(filt)
    elif summary_mode == "By flag month":
        summ = summarize_by_flag_month(filt)
    else:
        summ = summarize_cohort_totals(filt)

    st.subheader("Summary")
    if not summ.empty:
        disp = summ.copy()
        for col in ("median_days", "p90_days", "p95_days"):
            if col in disp.columns:
                disp[col] = disp[col].map(lambda x: f"{x:.1f}" if pd.notna(x) and x == x else "—")
        st.dataframe(disp, use_container_width=True, hide_index=True)
    else:
        st.caption("No summary rows.")

    with st.expander("Pair-level sample (up to 500 rows)"):
        show_rider = st.checkbox("Include rider_id", value=False, key="pair_sample_show_rider")
        sample = filt.head(500).copy()
        cols = [c for c in sample.columns if c != "rider_id" or show_rider]
        st.dataframe(sample[cols], use_container_width=True, hide_index=True)

    _render_pending_ground_truth_table(filt, key_prefix="")


def _render_pending_ground_truth_table(filt: pd.DataFrame, *, key_prefix: str = "") -> None:
    """Full pending rows for comparing pairing output to Snowflake / ops ground truth."""
    pending_base = filt[filt["status"] == "pending"].copy()
    st.subheader("Pending flags (ground truth check)")
    st.caption(
        "These rows have **status = pending** after batch pairing (28-day lookback) and **termination sweep**: "
        "typically no matching completion in the loaded data within the window ending on or before As-of, "
        "or the flag date is outside every completion's lookback window (and no rider-level termination "
        "in [C−28, C] cleared them). Use filters to narrow the list."
    )
    if pending_base.empty:
        st.info("No pending flags for the current filters.")
        return

    pol_opts = sorted(pending_base["policy_display"].dropna().unique())
    co_opts = sorted(pending_base["country"].dropna().unique())
    cat_opts = sorted(pending_base["event_category"].dropna().unique())

    with st.expander("Filters for pending table", expanded=True):
        fp = st.multiselect(
            "Policies", options=pol_opts, default=pol_opts, key=f"{key_prefix}gt_pending_policies"
        )
        fc = st.multiselect(
            "Countries", options=co_opts, default=co_opts, key=f"{key_prefix}gt_pending_countries"
        )
        fcat = st.multiselect(
            "Event category", options=cat_opts, default=cat_opts, key=f"{key_prefix}gt_pending_categories"
        )

    sub = pending_base[
        pending_base["policy_display"].isin(fp)
        & pending_base["country"].isin(fc)
        & pending_base["event_category"].isin(fcat)
    ]
    if sub.empty:
        st.warning("No rows match the pending-table filters.")
        return

    def _ev_name(n: object) -> str:
        return EVENT_MAPPINGS[int(n)]["name"]

    disp = pd.DataFrame(
        {
            "Rider ID": sub["rider_id"],
            "Policy": sub["policy_display"],
            "Flag event": sub["flag_event_number"].map(_ev_name),
            "Expected completion event": sub["completed_event_number"].map(_ev_name),
            "Flag date": sub["flag_date"],
            "Completion date": sub["completed_date"].apply(lambda x: "—" if pd.isna(x) or x is None else x),
            "Country": sub["country"],
        }
    )
    disp = disp.sort_values(["Flag date", "Rider ID", "Policy"], ascending=[False, True, True])
    st.dataframe(disp, use_container_width=True, hide_index=True)
    st.caption(f"**{len(disp):,}** pending row(s) shown (all matching filters).")
    csv = disp.to_csv(index=False).encode("utf-8")
    dl_name = "fifo_weekly_pending_flags.csv" if key_prefix else "rider_conversion_pending_flags.csv"
    st.download_button(
        label="Download pending rows as CSV",
        data=csv,
        file_name=dl_name,
        mime="text/csv",
        key=f"{key_prefix}gt_pending_download",
    )
