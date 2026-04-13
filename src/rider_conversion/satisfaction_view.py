"""Emitted vs satisfied pivots from pair-level output (Detailed Weekly–style layout)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from src.config import EVENT_MAPPINGS, PARENT_NOTIFICATION_PROXY_DAYS

from src.rider_conversion.pairing import pair_flags_to_completions
from src.rider_conversion.periods import (
    AnalysisWindow,
    cohort_window_for_month_starts,
    cohort_window_for_week_starts,
    last_n_complete_month_starts,
    last_n_complete_week_starts,
)
from src.rider_conversion.scoping import scope_rider_policy_events
from src.rider_conversion.data import load_rider_policy_event_rows

from src.metrics import compute_latest_period_completion_warnings

# Same policy ordering as Detailed Weekly Events in app.py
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

LOOKER_RIDER_ABUSE_POLICY_EVENTS_URL = (
    "https://deliveroo.looker.com/explore/consumer_product/abuse_rider_abuse_policy_events"
    "?qid=ZywFxvmTydYTfQEKnpncAu&toggle=fil"
)


def _pairing_to_warning_events_df(
    pairs_df: pd.DataFrame,
    period_col: str,
    latest_period: date,
) -> pd.DataFrame:
    """
    Latest flag-cohort period only: synthetic event rows so metrics.compute_latest_period_completion_warnings
    can run. Emitted → event 1/3/5; satisfied (converted) → 2/4/6 — same ratio as the satisfaction pivot.
    """
    sub = pairs_df[pairs_df[period_col] == latest_period].copy()
    if sub.empty:
        return pd.DataFrame(columns=[period_col, "country", "event_number", "rider_count"])
    rows: list[dict] = []
    ts = pd.Timestamp(latest_period)
    for country in sub["country"].dropna().unique():
        sc = sub[sub["country"] == country]
        for flag_e, comp_e in ((1, 2), (3, 4), (5, 6)):
            pf = sc[sc["flag_event_number"] == flag_e]
            emitted = len(pf)
            satisfied = int((pf["status"] == "converted").sum())
            rows.append(
                {period_col: ts, "country": country, "event_number": flag_e, "rider_count": emitted}
            )
            rows.append(
                {period_col: ts, "country": country, "event_number": comp_e, "rider_count": satisfied}
            )
    return pd.DataFrame(rows)


def _render_completion_warnings(
    warnings: list[dict],
    include_countries: bool = True,
    *,
    bold_event_name: bool = False,
    period_unit: str = "week",
) -> None:
    """Same completion warning lines as Detailed Weekly (app.render_completion_warnings)."""
    if not warnings:
        st.caption(f"No completion warnings for latest {period_unit} (all shown pairs are >=90%).")
        return
    for item in warnings:
        pct = item.get("compliance_pct")
        pct_str = "-" if pct is None else f"{pct:.0f}%"
        event = item["event_name"]
        event_part = f"**{event}**" if bold_event_name else event
        text = f"{item['emoji']} {event_part}: {pct_str} compliance"
        top_countries = item.get("top_countries", [])
        if include_countries and top_countries:
            text += f" | Top impact countries: {', '.join(top_countries)}"
        st.markdown(text)



FLAG_EVENTS = (1, 3, 5)

# Main per-policy satisfaction table only: compact viewport (~5 rows); per-country tables use full height.
_DATAFRAME_SCROLL_HEIGHT_PX = 240

_MISSED_EXPORT_COLS = [
    "Rider ID",
    "Policy",
    "Country",
    "Event",
    "Flag date",
    "Parent Rider ID",
    "Parent rider received Notification sent?",
]


def _parent_received_notification_sent(
    scoped_events: pd.DataFrame,
    *,
    parent_rider_id: object,
    policy_display: object,
    country: object,
    sub_flag_date: date,
) -> bool:
    """True if parent has event 2 for same policy/country with flag_date in [sub_flag, sub_flag + proxy days]."""
    if parent_rider_id is None or pd.isna(parent_rider_id):
        return False
    pid = int(parent_rider_id)
    se = scoped_events
    rid = pd.to_numeric(se["rider_id"], errors="coerce").astype("Int64")
    comps = se[(rid == pid) & (se["event_number"] == 2) & (se["policy_display"] == policy_display) & (se["country"] == country)]
    if comps.empty:
        return False
    end_d = sub_flag_date + timedelta(days=PARENT_NOTIFICATION_PROXY_DAYS)
    dts = pd.to_datetime(comps["flag_date"]).dt.date
    return bool(((dts >= sub_flag_date) & (dts <= end_d)).any())


def _missed_flags_table(
    pairs_sub: pd.DataFrame,
    scoped_events: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Pending flag rows: rider, policy, country, event, flag date; parent id + parent notification (export)."""
    missed = pairs_sub[pairs_sub["status"] == "pending"].copy()
    if missed.empty:
        return pd.DataFrame(columns=_MISSED_EXPORT_COLS)

    def _ev_name(n: object) -> str:
        return EVENT_MAPPINGS[int(n)]["name"]

    has_parent_col = "parent_rider_id" in missed.columns
    parent_id_cells: list[object] = []
    parent_notif_cells: list[str] = []
    for _, row in missed.iterrows():
        pr = row["parent_rider_id"] if has_parent_col else pd.NA
        if not has_parent_col or pd.isna(pr):
            parent_id_cells.append("")
        else:
            parent_id_cells.append(int(pr))
        fe = int(row["flag_event_number"])
        if fe != 1:
            parent_notif_cells.append("N/A")
        elif not has_parent_col or pd.isna(pr):
            parent_notif_cells.append("N/A")
        elif scoped_events is None or scoped_events.empty:
            parent_notif_cells.append("N/A")
        elif _parent_received_notification_sent(
            scoped_events,
            parent_rider_id=pr,
            policy_display=row["policy_display"],
            country=row["country"],
            sub_flag_date=pd.to_datetime(row["flag_date"]).date(),
        ):
            parent_notif_cells.append("Yes")
        else:
            parent_notif_cells.append("No")

    out = pd.DataFrame(
        {
            "Rider ID": missed["rider_id"],
            "Policy": missed["policy_display"],
            "Country": missed["country"],
            "Event": missed["flag_event_number"].map(_ev_name),
            "Flag date": missed["flag_date"],
            "Parent Rider ID": parent_id_cells,
            "Parent rider received Notification sent?": parent_notif_cells,
        }
    )
    return out.sort_values(["Flag date", "Rider ID"], ascending=[False, True])


def _style_missed_flags_table(df: pd.DataFrame) -> object:
    """Orange header row so the missed table is easy to spot in expanders."""
    if df.empty:
        return df
    return df.style.set_table_styles(
        [
            {
                "selector": "thead th",
                "props": [
                    ("background-color", "#ea580c"),
                    ("color", "#ffffff"),
                    ("font-weight", "700"),
                ],
            },
        ],
        overwrite=False,
    )


def build_satisfaction_pivot_for_policy(
    pairs_df: pd.DataFrame,
    policy: str,
    *,
    period_col: str,
    period_keys: list[date],
    format_period_column: Callable[[date], str],
) -> pd.DataFrame:
    """Wide table: rows = Emitted / Satisfied per flag type; columns = periods (integer counts)."""
    sub = pairs_df[pairs_df["policy_display"] == policy].copy()
    metric_col = f"{policy} Metric"
    rows: list[dict] = []
    for fe in FLAG_EVENTS:
        name = EVENT_MAPPINGS[fe]["name"]
        row_e: dict = {"#": fe, metric_col: f"{name} — Emitted"}
        row_s: dict = {"#": fe, metric_col: f"{name} — Satisfied"}
        for pk in period_keys:
            col = format_period_column(pk)
            g = sub[(sub[period_col] == pk) & (sub["flag_event_number"] == fe)]
            em = len(g)
            sat = int((g["status"] == "converted").sum())
            row_e[col] = int(em)
            row_s[col] = int(sat)
        rows.extend([row_e, row_s])
    return pd.DataFrame(rows)


def _completion_ratio_text_color(ratio: float) -> str:
    """Same bands as Detailed Weekly Events: satisfied ÷ emitted."""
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


def style_satisfaction_pivot_table(df: pd.DataFrame, *, metric_col: str) -> object:
    """Zebra striping + Satisfied row text color by satisfied/emitted ratio (per flag block)."""
    if df.empty:
        return df
    d = df.reset_index(drop=True)
    meta_cols = {"#", metric_col}
    period_cols = [c for c in d.columns if c not in meta_cols]
    if not period_cols:
        return d

    def combined_styles(_data: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame("", index=_data.index, columns=_data.columns)
        n = len(_data)
        for i in range(n):
            zebra = "background-color: rgba(0, 0, 0, 0.055)" if i % 2 == 1 else ""
            for j in range(len(_data.columns)):
                out.iat[i, j] = zebra

        # Rows are [Emitted, Satisfied] × three flag types (six rows).
        for block in range(3):
            ri_em = 2 * block
            ri_sat = 2 * block + 1
            if ri_sat >= n:
                break
            for wcol in period_cols:
                if wcol not in _data.columns:
                    continue
                j = int(_data.columns.get_loc(wcol))
                try:
                    fv = float(_data.iat[ri_em, j])
                    cv = float(_data.iat[ri_sat, j])
                except (TypeError, ValueError):
                    continue
                if fv <= 0:
                    continue
                ratio = cv / fv
                color_css = _completion_ratio_text_color(ratio)
                if not color_css:
                    continue
                out.iat[ri_sat, j] = _merge_css(out.iat[ri_sat, j], color_css)
        return out

    return d.style.apply(combined_styles, axis=None)


@st.cache_data(ttl=300, show_spinner="Loading rider policy events…")
def _cached_pairs_for_window(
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
    return len(raw), len(scoped), pairs, scoped


def render_flag_satisfaction_page() -> None:
    st.sidebar.subheader("Flag satisfaction — cohort")
    anchor = st.sidebar.date_input(
        "Reference date",
        value=date.today(),
        help="Last N complete weeks/months are computed relative to this date.",
    )
    pivot = st.sidebar.radio("Pivot", options=["Week", "Month"], horizontal=True)
    if pivot == "Week":
        n_periods = st.sidebar.slider("Complete weeks", min_value=4, max_value=12, value=4)
        week_starts = last_n_complete_week_starts(n_periods, today=anchor)
        window = cohort_window_for_week_starts(week_starts)
        period_col = "flag_cohort_week"
        period_keys = week_starts

        def fmt_period(d: date) -> str:
            return pd.Timestamp(d).strftime("%Y-%m-%d")

    else:
        n_periods = st.sidebar.slider("Complete months", min_value=3, max_value=12, value=4)
        month_starts = last_n_complete_month_starts(n_periods, today=anchor)
        window = cohort_window_for_month_starts(month_starts)
        period_col = "flag_cohort_month"
        period_keys = month_starts

        def fmt_period(d: date) -> str:
            return pd.Timestamp(d).strftime("%b %Y")

    as_of = st.sidebar.date_input(
        "As-of date (load completions through)",
        value=date.today(),
    )
    history_padding = st.sidebar.number_input(
        "History padding (days before cohort start)",
        min_value=0,
        max_value=365,
        value=0,
    )

    if as_of < window.end_date:
        st.sidebar.warning("As-of is before cohort end — recent flags may show as pending.")

    if st.sidebar.button("Clear cache", key="sat_clear"):
        _cached_pairs_for_window.clear()
        st.rerun()

    st.sidebar.caption(
        f"Flag cohort window: **{window.start_date}** → **{window.end_date}** (inclusive)."
    )

    try:
        n_raw, n_scoped, pairs, scoped = _cached_pairs_for_window(
            window.start_date.isoformat(),
            window.end_date.isoformat(),
            as_of.isoformat(),
            history_padding,
        )
    except Exception as e:
        st.error(f"Failed to load or process data: {e}")
        return

    if pairs.empty:
        st.title("Flag satisfaction (pairing)")
        st.metric("Scoped event rows", f"{n_scoped:,}")
        st.caption(f"{n_raw:,} rows before policy/country exclusions.")
        st.warning("No paired flag rows in this cohort.")
        return

    pol_opts = sorted(pairs["policy_display"].dropna().unique())
    co_opts = sorted(pairs["country"].dropna().unique())
    with st.expander("Filters", expanded=False):
        sel_pol = st.multiselect("Policies", options=pol_opts, default=pol_opts, key="sat_pol")
        sel_co = st.multiselect("Countries", options=co_opts, default=co_opts, key="sat_co")

    filt = pairs[pairs["policy_display"].isin(sel_pol) & pairs["country"].isin(sel_co)].copy()
    if filt.empty:
        st.title("Flag satisfaction (pairing)")
        _fe, _fl = st.columns([4, 1])
        with _fl:
            st.link_button(
                "Open Looker",
                LOOKER_RIDER_ABUSE_POLICY_EVENTS_URL,
                use_container_width=True,
            )
        st.metric("Scoped event rows", f"{n_scoped:,}")
        st.caption(f"{n_raw:,} rows before policy/country exclusions.")
        st.info("No rows after filters.")
        return

    missed_export_all = _missed_flags_table(filt, scoped_events=scoped)
    head_l, head_m, head_r = st.columns([3, 1, 1])
    with head_l:
        st.title("Flag satisfaction (pairing)")
    with head_m:
        st.link_button(
            "Open Looker",
            LOOKER_RIDER_ABUSE_POLICY_EVENTS_URL,
            use_container_width=True,
        )
    with head_r:
        st.download_button(
            "Export missed (pending) flags",
            data=missed_export_all.to_csv(index=False).encode("utf-8"),
            file_name="flag_satisfaction_missed_pending.csv",
            mime="text/csv",
            key="sat_export_missed_all",
            use_container_width=True,
        )
    st.caption(
        "Individual flag occurrences emitted in each week or month vs how many are satisfied so far "
        "(batch pairing + termination sweep). Same As-of and load rules as Rider conversion. "
        f"CSV export: all pending rows matching filters ({len(missed_export_all):,} row(s)); includes Parent Rider ID and parent Notification sent (7-day window)."
    )

    st.metric("Scoped event rows", f"{n_scoped:,}")
    st.caption(f"{n_raw:,} rows before policy/country exclusions.")

    unit = "week" if pivot == "Week" else "month"
    st.subheader(f"Emitted vs satisfied by {unit} of flag date")
    st.caption(
        "Columns are **flag cohort** periods (week starting Monday or calendar month). "
        "**Satisfied** = status converted after pairing (including termination sweep). "
        "**As-of** limits which completions exist in Snowflake. "
        "**Satisfied** counts use the same colour scale as Detailed Weekly (satisfied ÷ emitted): "
        "≥90% default, 75–90% yellow, 50–75% orange, &lt;50% red. "
        "**Completion warnings** under each heading use the same latest-period emoji labels as Detailed Weekly / Monthly (pairing-based counts)."
    )

    present = set(filt["policy_display"].unique())
    ordered = [p for p in DETAIL_POLICY_ORDER if p in present]
    ordered += sorted([p for p in present if p not in DETAIL_POLICY_ORDER])

    for policy_name in ordered:
        display = build_satisfaction_pivot_for_policy(
            filt,
            policy_name,
            period_col=period_col,
            period_keys=period_keys,
            format_period_column=fmt_period,
        )
        st.markdown(f"## {policy_name}")
        policy_pairs = filt[filt["policy_display"] == policy_name]
        _warn_df = _pairing_to_warning_events_df(policy_pairs, period_col, period_keys[-1])
        _policy_warnings = compute_latest_period_completion_warnings(
            _warn_df,
            period_col=period_col,
            include_country_ranking=True,
            top_n_countries=3,
        )
        _render_completion_warnings(_policy_warnings, include_countries=True, period_unit=unit)
        st.dataframe(
            style_satisfaction_pivot_table(display, metric_col=f"{policy_name} Metric"),
            use_container_width=True,
            hide_index=True,
            height=_DATAFRAME_SCROLL_HEIGHT_PX,
        )

        country_present = sorted(
            filt[filt["policy_display"] == policy_name]["country"].dropna().unique(),
            key=lambda c: (-len(filt[(filt["policy_display"] == policy_name) & (filt["country"] == c)]), c),
        )
        with st.expander(f"Per-country breakdown — {policy_name}", expanded=False):
            for ctry in country_present:
                sub = filt[(filt["policy_display"] == policy_name) & (filt["country"] == ctry)]
                d = build_satisfaction_pivot_for_policy(
                    sub,
                    policy_name,
                    period_col=period_col,
                    period_keys=period_keys,
                    format_period_column=fmt_period,
                )
                st.markdown(f"**{ctry}**")
                _warn_c = _pairing_to_warning_events_df(sub, period_col, period_keys[-1])
                _country_warnings = compute_latest_period_completion_warnings(
                    _warn_c,
                    period_col=period_col,
                    include_country_ranking=False,
                )
                _render_completion_warnings(_country_warnings, include_countries=False, period_unit=unit)
                st.dataframe(
                    style_satisfaction_pivot_table(d, metric_col=f"{policy_name} Metric"),
                    use_container_width=True,
                    hide_index=True,
                )
                missed_df = _missed_flags_table(sub, scoped_events=scoped)
                with st.expander(
                    "Missed (pending) flags",
                    expanded=False,
                    key=f"sat_missed_{policy_name}_{ctry}",
                ):
                    st.caption(
                        "Still pending — rider ID, policy, country, event, flag date, parent rider ID, "
                        "and whether the parent had Notification sent (event 2) in the 7-day proxy window "
                        "(same filters as tables above)."
                    )
                    if missed_df.empty:
                        st.info("No missed flags for this country in the cohort window.")
                    else:
                        st.dataframe(
                            _style_missed_flags_table(missed_df),
                            use_container_width=True,
                            hide_index=True,
                        )
