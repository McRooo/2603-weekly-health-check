"""Streamlit weekly health dashboard for MAR metrics."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import (
    CORE_POLICIES,
    DEFAULT_LOOKBACK_WEEKS,
    Thresholds,
    get_excluded_countries,
    get_included_countries,
)
from src.data_access import apply_policy_country_exclusions, load_weekly_policy_events
from src.metrics import (
    build_health_table,
    build_weekly_country_policy_events_table,
    build_weekly_policy_events_table,
    compute_latest_week_completion_warnings,
    select_last_complete_weeks,
)

st.set_page_config(page_title="Weekly MAR Health Check", layout="wide")


@st.cache_data(ttl=900, show_spinner=False)
def load_dashboard_data(lookback_weeks: int) -> pd.DataFrame:
    raw = load_weekly_policy_events(lookback_weeks=lookback_weeks)
    scoped = apply_policy_country_exclusions(raw)
    return scoped


def fmt_pct(val: float | None) -> str:
    if pd.isna(val):
        return "-"
    return f"{val:.1f}%"


def fmt_count(val: float | None) -> str:
    if pd.isna(val):
        return "-"
    return f"{int(val)}"


def style_dataframe_zebra(df: pd.DataFrame):
    """Very light alternate row shading (odd rows) for readability."""
    if df.empty:
        return df
    d = df.reset_index(drop=True)

    def row_style(row: pd.Series) -> list[str]:
        pos = int(row.name)
        if pos % 2 == 1:
            return ["background-color: rgba(0, 0, 0, 0.055)"] * len(row)
        return [""] * len(row)

    return d.style.apply(row_style, axis=1)


def _completion_ratio_text_color(ratio: float) -> str:
    """Text color CSS for completed vs flag ratio (completed / flag)."""
    if pd.isna(ratio):
        return ""
    if ratio >= 0.90:
        return ""
    if ratio >= 0.75:
        return "color: #a16207; font-weight: 700"
    if ratio >= 0.50:
        return "color: #c2410c; font-weight: 700"
    return "color: #b91c1c; font-weight: 700"


def _merge_css(*parts: str) -> str:
    return "; ".join(p.strip() for p in parts if p and p.strip())


def style_detail_pivot_table(df: pd.DataFrame):
    """Zebra striping + Notification / Review completion text colors on Sent & Completed rows."""
    if df.empty:
        return df
    d = df.reset_index(drop=True)
    if "#" not in d.columns:
        return style_dataframe_zebra(d)

    id_col = "#"
    meta_cols = {id_col, "Event"}
    week_cols = [c for c in d.columns if c not in meta_cols]

    def combined_styles(_data: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame("", index=_data.index, columns=_data.columns)
        n, m = len(_data), len(_data.columns)
        for i in range(n):
            zebra = "background-color: rgba(0, 0, 0, 0.055)" if i % 2 == 1 else ""
            for j in range(m):
                out.iat[i, j] = zebra

        ev_to_i: dict[int, int] = {}
        for i in range(n):
            try:
                ev_to_i[int(_data.iat[i, _data.columns.get_loc(id_col)])] = i
            except (ValueError, TypeError, KeyError):
                continue

        for flag_e, comp_e in ((1, 2), (3, 4)):
            if flag_e not in ev_to_i or comp_e not in ev_to_i:
                continue
            ri, ci = ev_to_i[flag_e], ev_to_i[comp_e]
            for wcol in week_cols:
                if wcol not in _data.columns:
                    continue
                j = int(_data.columns.get_loc(wcol))
                try:
                    fv = float(_data.iat[ri, j])
                    cv = float(_data.iat[ci, j])
                except (TypeError, ValueError):
                    continue
                if fv <= 0:
                    continue
                ratio = cv / fv
                color_css = _completion_ratio_text_color(ratio)
                if not color_css:
                    continue
                out.iat[ci, j] = _merge_css(out.iat[ci, j], color_css)
        return out

    return d.style.apply(combined_styles, axis=None)


def render_completion_warnings(
    warnings: list[dict],
    include_countries: bool = True,
    *,
    bold_event_name: bool = False,
) -> None:
    """Render issue labels for latest-week compliance warnings."""
    if not warnings:
        st.caption("No completion warnings for latest week (all shown pairs are >=90%).")
        return
    for item in warnings:
        pct = item.get("compliance_pct")
        pct_str = "-" if pct is None else f"{pct:.0f}%"
        event = item["event_name"]
        if bold_event_name:
            event_part = f"**{event}**"
        else:
            event_part = event
        text = f"{item['emoji']} {event_part}: {pct_str} compliance"
        top_countries = item.get("top_countries", [])
        if include_countries and top_countries:
            text += f" | Top impact countries: {', '.join(top_countries)}"
        st.markdown(text)


st.title("Weekly MAR Health Check")
st.caption("Compact weekly monitoring by country x policy x event type.")

view = st.sidebar.radio("Page", options=["Health Check", "Detailed Weekly Events"])
lookback_weeks = st.sidebar.slider("Lookback weeks", min_value=6, max_value=26, value=DEFAULT_LOOKBACK_WEEKS)
wow_threshold = st.sidebar.slider("Significance threshold (WoW %)", min_value=5, max_value=80, value=20)
min_prev_volume = st.sidebar.slider("Min previous-week volume", min_value=5, max_value=200, value=30)
stable_band = st.sidebar.slider("Catch-up stable band (pp)", min_value=1, max_value=10, value=2)

DETAIL_POLICY_ORDER = [
    "OMDNR",
    "Rejection Theft",
    "Missing Items",
    "Slow Service",
    "Delayed Collection",
    "Spilled Items",
    "CCOD",
    "Withheld GPS",
]

thresholds = Thresholds(
    wow_significance_pct=float(wow_threshold),
    min_previous_volume=int(min_prev_volume),
    ratio_delta_stable_band=float(stable_band),
)

base_df = load_dashboard_data(lookback_weeks)
if base_df.empty:
    st.warning("No data returned for selected lookback or exclusions.")
    st.stop()

health_df = build_health_table(base_df, thresholds)
if health_df.empty:
    st.warning("No health metrics available after processing.")
    st.stop()

if view == "Health Check":
    week_options = sorted(health_df["week_start"].dropna().unique())
    selected_week = st.selectbox("Week", options=week_options, index=len(week_options) - 1)

    country_options = sorted(health_df["country"].dropna().unique())
    selected_countries = st.multiselect("Countries", options=country_options, default=country_options)

    policy_options = [p for p in CORE_POLICIES if p in set(health_df["policy_display"].unique())]
    selected_policies = st.multiselect("Policies", options=policy_options, default=policy_options)

    event_type_options = sorted(health_df["event_type"].dropna().unique())
    selected_event_types = st.multiselect("Event type", options=event_type_options, default=event_type_options)

    filtered = health_df[
        (health_df["week_start"] == selected_week)
        & (health_df["country"].isin(selected_countries))
        & (health_df["policy_display"].isin(selected_policies))
        & (health_df["event_type"].isin(selected_event_types))
    ].copy()

    if filtered.empty:
        st.info("No rows match current filters.")
        st.stop()

    filtered["current_week"] = filtered["rider_count"].map(fmt_count)
    filtered["previous_week"] = filtered["prev_week_count"].map(fmt_count)
    filtered["wow_pct_fmt"] = filtered["wow_pct"].map(fmt_pct)
    filtered["completion_ratio"] = filtered["completion_ratio_pct"].map(fmt_pct)
    filtered["ratio_delta_pp_fmt"] = filtered["ratio_delta_pp"].map(lambda x: "-" if pd.isna(x) else f"{x:+.1f}pp")

    show_cols = [
        "policy_display",
        "country",
        "event_label",
        "event_type",
        "current_week",
        "previous_week",
        "wow_pct_fmt",
        "signal",
        "completion_ratio",
        "ratio_delta_pp_fmt",
        "catchup_status",
    ]
    display_df = filtered[show_cols].rename(
        columns={
            "policy_display": "Policy",
            "country": "Country",
            "event_label": "Event",
            "event_type": "Type",
            "current_week": "Current",
            "previous_week": "Previous",
            "wow_pct_fmt": "WoW %",
            "signal": "Significance",
            "completion_ratio": "Completion ratio",
            "ratio_delta_pp_fmt": "Ratio delta",
            "catchup_status": "Catch-up",
        }
    )

    st.dataframe(style_dataframe_zebra(display_df), use_container_width=True, hide_index=True)

    sig_count = (filtered["signal"] != "NORMAL").sum()
    catching_up_count = (filtered["catchup_status"] == "catching_up").sum()
    falling_behind_count = (filtered["catchup_status"] == "falling_behind").sum()

    metric_cols = st.columns(3)
    metric_cols[0].metric("Significant signals", int(sig_count))
    metric_cols[1].metric("Catching up", int(catching_up_count))
    metric_cols[2].metric("Falling behind", int(falling_behind_count))
else:
    st.subheader("Detailed Policy Events (Last 4 Complete Weeks)")

    # Defensive re-application: filters can only reduce this dataset, never bypass exclusions.
    complete_df = apply_policy_country_exclusions(select_last_complete_weeks(base_df, n_weeks=4))
    if complete_df.empty:
        st.info("No complete-week data available yet.")
        st.stop()

    policy_event_table = build_weekly_policy_events_table(complete_df)
    country_event_table = build_weekly_country_policy_events_table(complete_df)

    policy_filter_options = sorted(policy_event_table["policy_display"].unique())
    event_filter_options = sorted(policy_event_table["event_label"].unique())
    country_filter_options = sorted(country_event_table["country"].unique())

    selected_policies = st.multiselect("Policies", options=policy_filter_options, default=policy_filter_options)
    selected_events = st.multiselect("Events", options=event_filter_options, default=event_filter_options)
    selected_countries = st.multiselect("Countries (for country table)", options=country_filter_options, default=country_filter_options)

    table_1 = policy_event_table[
        policy_event_table["policy_display"].isin(selected_policies)
        & policy_event_table["event_label"].isin(selected_events)
    ].copy()
    table_2 = country_event_table[
        country_event_table["policy_display"].isin(selected_policies)
        & country_event_table["event_label"].isin(selected_events)
        & country_event_table["country"].isin(selected_countries)
    ].copy()

    def _week_col_label(week_val) -> str:
        return pd.to_datetime(week_val).strftime("%Y-%m-%d")

    if not table_1.empty:
        _present = set(table_1["policy_display"].unique())
        _ordered_summary = [p for p in DETAIL_POLICY_ORDER if p in _present]
        _ordered_summary += sorted([p for p in _present if p not in DETAIL_POLICY_ORDER])
        with st.expander("Latest-week completion warnings (summary by policy)", expanded=False):
            st.caption(
                "Latest complete week only — same labels as above each policy table "
                "(Notification Sent & Review Completed vs flags)."
            )
            _any_summary = False
            for _policy in _ordered_summary:
                _sub = table_2[table_2["policy_display"] == _policy].copy()
                _w = compute_latest_week_completion_warnings(
                    _sub,
                    include_country_ranking=True,
                    top_n_countries=3,
                )
                if not _w:
                    continue
                _any_summary = True
                st.markdown(f"## {_policy}")
                render_completion_warnings(_w, include_countries=True, bold_event_name=True)
            if not _any_summary:
                st.caption("No completion warnings for latest week (all shown pairs are ≥90%).")

    st.markdown("**All policy events per week** (one table per policy; columns are weeks)")
    st.caption(
        "Notification Sent & Review Completed cells are colored by share of the matching flag row "
        "(Sent÷Notification Flag, Completed÷Review Flag): "
        "≥90% default, 75–90% yellow, 50–75% orange, &lt;50% red."
    )
    if table_1.empty:
        st.info("No rows for the selected policy/event filters.")
    else:
        present = set(table_1["policy_display"].unique())
        ordered_policies = [p for p in DETAIL_POLICY_ORDER if p in present]
        ordered_policies += sorted([p for p in present if p not in DETAIL_POLICY_ORDER])
        for policy_name in ordered_policies:
            sub = table_1[table_1["policy_display"] == policy_name].copy()
            piv = sub.pivot_table(
                index=["event_number", "event_label", "event_category", "event_type"],
                columns="week_start",
                values="rider_count",
                aggfunc="sum",
            )
            if piv.empty:
                continue
            piv = piv.fillna(0).astype(int)
            week_order = sorted(piv.columns, key=lambda c: pd.to_datetime(c))
            piv = piv.reindex(columns=week_order)
            piv.columns = [_week_col_label(c) for c in piv.columns]
            display_piv = piv.reset_index().rename(
                columns={
                    "event_number": "#",
                    "event_label": "Event",
                }
            )
            display_piv = display_piv.drop(columns=["event_category", "event_type"], errors="ignore")
            st.markdown(f"# {policy_name}")
            included = ", ".join(get_included_countries(policy_name))
            excluded = ", ".join(get_excluded_countries(policy_name))
            st.caption(f"Included: {included} | Excluded: {excluded if excluded else 'None'}")
            policy_country_sub = table_2[table_2["policy_display"] == policy_name].copy()
            policy_warnings = compute_latest_week_completion_warnings(
                policy_country_sub,
                include_country_ranking=True,
                top_n_countries=3,
            )
            render_completion_warnings(policy_warnings, include_countries=True)
            st.dataframe(style_detail_pivot_table(display_piv), use_container_width=True, hide_index=True)
            with st.expander(f"Per-country breakdown for {policy_name}", expanded=False):
                if policy_country_sub.empty:
                    st.info("No per-country rows for this policy with current filters.")
                else:
                    st.caption(
                        "Countries ordered by total Notification Flag (event 1) across these weeks, highest first."
                    )
                    # Order countries by total Notification Flag (event #1) across these weeks (desc).
                    _notif_flag_event = 1
                    _notif_by_country = (
                        policy_country_sub[policy_country_sub["event_number"] == _notif_flag_event]
                        .groupby("country", as_index=False)["rider_count"]
                        .sum()
                    )
                    _totals = dict(zip(_notif_by_country["country"], _notif_by_country["rider_count"]))
                    _countries = policy_country_sub["country"].unique()
                    _ordered_countries = sorted(
                        _countries,
                        key=lambda c: (-int(_totals.get(c, 0)), str(c)),
                    )
                    for country_name in _ordered_countries:
                        country_sub = policy_country_sub[policy_country_sub["country"] == country_name].copy()
                        piv_country = country_sub.pivot_table(
                            index=["event_number", "event_label"],
                            columns="week_start",
                            values="rider_count",
                            aggfunc="sum",
                        )
                        if piv_country.empty:
                            continue
                        piv_country = piv_country.fillna(0).astype(int)
                        week_order_country = sorted(piv_country.columns, key=lambda c: pd.to_datetime(c))
                        piv_country = piv_country.reindex(columns=week_order_country)
                        piv_country.columns = [_week_col_label(c) for c in piv_country.columns]
                        display_country = piv_country.reset_index().rename(
                            columns={
                                "event_number": "#",
                                "event_label": "Event",
                            }
                        )
                        st.markdown(f"**{country_name}**")
                        country_warnings = compute_latest_week_completion_warnings(
                            country_sub,
                            include_country_ranking=False,
                        )
                        render_completion_warnings(country_warnings, include_countries=False)
                        st.dataframe(style_detail_pivot_table(display_country), use_container_width=True, hide_index=True)
