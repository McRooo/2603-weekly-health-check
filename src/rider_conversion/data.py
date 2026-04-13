"""Snowflake rider-grain loads for flag→completion pairing."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from snowflake.snowpark import Session

from src.config import CORE_POLICIES, POLICY_EVENTS_TABLE, input_policy_for_display

from src.data_access import _excluded_policy_sql, get_session
from src.validators import validate_event_numbers

from src.rider_conversion.periods import AnalysisWindow


def _sql_date(d: date) -> str:
    return d.isoformat()


def load_rider_policy_event_rows(
    window: AnalysisWindow,
    *,
    as_of_date: date | None = None,
    history_padding_days: int = 0,
    session: Session | None = None,
) -> pd.DataFrame:
    """
    Load one row per event occurrence for FIFO pairing.

    Loads FLAG_DATE in [load_from, load_to] where:
      load_from = window.start_date - history_padding_days
      load_to   = as_of_date or CURRENT_DATE() in Snowflake
    """
    if history_padding_days < 0:
        raise ValueError("history_padding_days must be >= 0")

    load_from = window.start_date - timedelta(days=history_padding_days)
    own_session = False
    if session is None:
        own_session = True
        session = get_session()

    core_raw_policies = [input_policy_for_display(p) for p in CORE_POLICIES]
    core_raw_policies = [p for p in core_raw_policies if p]
    escaped_core = "', '".join(p.replace("'", "''") for p in core_raw_policies)

    load_from_lit = _sql_date(load_from)
    if as_of_date is not None:
        upper = f"'{_sql_date(as_of_date)}'::DATE"
    else:
        upper = "CURRENT_DATE()"

    query = f"""
        SELECT
            RIDER_ID AS RIDER_ID,
            PARENT_RIDER_ID AS PARENT_RIDER_ID,
            FLAG_DATE::DATE AS FLAG_DATE,
            COUNTRY_NAME AS COUNTRY,
            POLICY_NAME AS POLICY,
            EVENT_NUMBER
        FROM {POLICY_EVENTS_TABLE}
        WHERE FLAG_DATE >= '{load_from_lit}'::DATE
          AND FLAG_DATE <= {upper}
          AND COUNTRY_NAME IS NOT NULL
          AND POLICY_NAME IN ('{escaped_core}')
          AND EVENT_NUMBER IN (1, 2, 3, 4, 5, 6)
          {_excluded_policy_sql()}
        ORDER BY RIDER_ID, POLICY_NAME, COUNTRY_NAME, FLAG_DATE, EVENT_NUMBER
    """

    rows = session.sql(query).collect()
    if own_session:
        session.close()

    df = pd.DataFrame([r.as_dict() for r in rows])
    if df.empty:
        return pd.DataFrame(
            columns=["rider_id", "parent_rider_id", "flag_date", "country", "policy", "event_number"]
        )

    df.columns = [c.lower() for c in df.columns]
    df["flag_date"] = pd.to_datetime(df["flag_date"]).dt.date
    df["event_number"] = df["event_number"].astype(int)
    df["rider_id"] = pd.to_numeric(df["rider_id"], errors="coerce").astype("Int64")
    df["parent_rider_id"] = pd.to_numeric(df["parent_rider_id"], errors="coerce").astype("Int64")

    validate_event_numbers(df)
    return df


def load_rider_policy_event_rows_from_lookback_weeks(
    lookback_weeks: int,
    *,
    as_of_date: date | None = None,
    history_padding_days: int = 0,
    session: Session | None = None,
) -> pd.DataFrame:
    """Convenience: build an AnalysisWindow from approximate week lookback then load."""
    from src.rider_conversion.periods import analysis_window_from_lookback_weeks

    w = analysis_window_from_lookback_weeks(lookback_weeks, end=as_of_date)
    return load_rider_policy_event_rows(
        w, as_of_date=as_of_date, history_padding_days=history_padding_days, session=session
    )
