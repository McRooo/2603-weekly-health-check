"""Snowflake data access and exclusion application."""

from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd
from snowflake.snowpark import Session

from src.config import (
    CORE_POLICIES,
    POLICY_EVENTS_TABLE,
    POLICIES_EXCLUDED_FROM_METRICS,
    get_included_countries,
    input_policy_for_display,
)
from src.validators import validate_event_numbers, validate_required_columns


@dataclass(frozen=True)
class SnowflakeConfig:
    account: str = os.getenv("SNOWFLAKE_ACCOUNT", "YW26239-DELIVEROO")
    warehouse: str = os.getenv("SNOWFLAKE_WAREHOUSE", "bi_development")
    user: str = os.getenv("SNOWFLAKE_USER", "marco.conticini@deliveroo.co.uk")
    database: str = os.getenv("SNOWFLAKE_DATABASE", "production")
    schema: str = os.getenv("SNOWFLAKE_SCHEMA", "core")
    authenticator: str = os.getenv("SNOWFLAKE_AUTHENTICATOR", "externalbrowser")


def get_session(cfg: SnowflakeConfig | None = None) -> Session:
    cfg = cfg or SnowflakeConfig()
    session = Session.builder.configs(
        {
            "account": cfg.account,
            "warehouse": cfg.warehouse,
            "user": cfg.user,
            "database": cfg.database,
            "schema": cfg.schema,
            "authenticator": cfg.authenticator,
            "client_request_mfa_token": False,
            "client_store_temporary_credential": True,
        }
    ).create()
    session.sql(f"USE WAREHOUSE {cfg.warehouse.upper()}").collect()
    return session


def _excluded_policy_sql() -> str:
    if not POLICIES_EXCLUDED_FROM_METRICS:
        return ""
    escaped = "', '".join(p.replace("'", "''") for p in POLICIES_EXCLUDED_FROM_METRICS)
    return f"AND POLICY_NAME NOT IN ('{escaped}')"


def load_weekly_policy_events(lookback_weeks: int, session: Session | None = None) -> pd.DataFrame:
    """Load weekly rider counts at country-policy-event grain."""
    own_session = False
    if session is None:
        own_session = True
        session = get_session()

    core_raw_policies = [input_policy_for_display(p) for p in CORE_POLICIES]
    core_raw_policies = [p for p in core_raw_policies if p]
    escaped_core = "', '".join(p.replace("'", "''") for p in core_raw_policies)

    query = f"""
        SELECT
            DATE_TRUNC('WEEK', FLAG_DATE)::DATE AS WEEK_START,
            COUNTRY_NAME AS COUNTRY,
            POLICY_NAME AS POLICY,
            EVENT_NUMBER,
            COUNT(DISTINCT RIDER_ID) AS RIDER_COUNT
        FROM {POLICY_EVENTS_TABLE}
        WHERE FLAG_DATE >= DATEADD(WEEK, -{int(lookback_weeks)}, CURRENT_DATE())
          AND COUNTRY_NAME IS NOT NULL
          AND POLICY_NAME IN ('{escaped_core}')
          {_excluded_policy_sql()}
        GROUP BY 1,2,3,4
        ORDER BY 1,2,3,4
    """

    rows = session.sql(query).collect()
    if own_session:
        session.close()

    df = pd.DataFrame([r.as_dict() for r in rows])
    if df.empty:
        return pd.DataFrame(columns=["week_start", "country", "policy", "event_number", "rider_count"])

    df.columns = [c.lower() for c in df.columns]
    df["week_start"] = pd.to_datetime(df["week_start"]).dt.date
    df["event_number"] = df["event_number"].astype(int)
    df["rider_count"] = df["rider_count"].astype(int)

    validate_required_columns(df)
    validate_event_numbers(df)
    return df


def load_monthly_policy_events(lookback_months: int, session: Session | None = None) -> pd.DataFrame:
    """Load monthly rider counts at country-policy-event grain (calendar month start)."""
    own_session = False
    if session is None:
        own_session = True
        session = get_session()

    core_raw_policies = [input_policy_for_display(p) for p in CORE_POLICIES]
    core_raw_policies = [p for p in core_raw_policies if p]
    escaped_core = "', '".join(p.replace("'", "''") for p in core_raw_policies)

    query = f"""
        SELECT
            DATE_TRUNC('MONTH', FLAG_DATE)::DATE AS MONTH_START,
            COUNTRY_NAME AS COUNTRY,
            POLICY_NAME AS POLICY,
            EVENT_NUMBER,
            COUNT(DISTINCT RIDER_ID) AS RIDER_COUNT
        FROM {POLICY_EVENTS_TABLE}
        WHERE FLAG_DATE >= DATEADD(MONTH, -{int(lookback_months)}, CURRENT_DATE())
          AND COUNTRY_NAME IS NOT NULL
          AND POLICY_NAME IN ('{escaped_core}')
          {_excluded_policy_sql()}
        GROUP BY 1,2,3,4
        ORDER BY 1,2,3,4
    """

    rows = session.sql(query).collect()
    if own_session:
        session.close()

    df = pd.DataFrame([r.as_dict() for r in rows])
    if df.empty:
        return pd.DataFrame(columns=["month_start", "country", "policy", "event_number", "rider_count"])

    df.columns = [c.lower() for c in df.columns]
    df["month_start"] = pd.to_datetime(df["month_start"]).dt.date
    df["event_number"] = df["event_number"].astype(int)
    df["rider_count"] = df["rider_count"].astype(int)

    validate_required_columns(df)
    validate_event_numbers(df)
    return df


def apply_policy_country_exclusions(df: pd.DataFrame) -> pd.DataFrame:
    """Apply per-policy market eligibility from config."""
    if df.empty:
        return df.copy()

    keep_frames = []
    for display_policy in CORE_POLICIES:
        raw_policy = input_policy_for_display(display_policy)
        if not raw_policy:
            continue
        subset = df[df["policy"] == raw_policy].copy()
        if subset.empty:
            continue
        allowed = set(get_included_countries(display_policy))
        subset = subset[subset["country"].isin(allowed)]
        subset["policy_display"] = display_policy
        keep_frames.append(subset)

    if not keep_frames:
        return pd.DataFrame(columns=list(df.columns) + ["policy_display"])

    return pd.concat(keep_frames, ignore_index=True)
