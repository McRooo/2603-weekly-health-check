"""Validation helpers for data quality guardrails."""

from __future__ import annotations

import pandas as pd

from src.config import ALL_COUNTRIES, CORE_POLICIES, EVENT_MAPPINGS, POLICY_EXCLUSIONS


BASE_REQUIRED_COLUMNS = {"country", "policy", "event_number", "rider_count"}
TIME_COLUMN_ALTERNATIVES = ("week_start", "month_start")
VALID_EVENT_NUMBERS = set(EVENT_MAPPINGS.keys())


def validate_required_columns(df: pd.DataFrame) -> None:
    missing = BASE_REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    if not any(c in df.columns for c in TIME_COLUMN_ALTERNATIVES):
        raise ValueError(f"Missing time column: need one of {TIME_COLUMN_ALTERNATIVES}")


def validate_event_numbers(df: pd.DataFrame) -> None:
    invalid = sorted(set(df["event_number"].dropna().astype(int).unique()) - VALID_EVENT_NUMBERS)
    if invalid:
        raise ValueError(f"Unexpected event numbers: {invalid}")


def validate_policy_country_config() -> None:
    for policy in CORE_POLICIES:
        if policy not in POLICY_EXCLUSIONS:
            raise ValueError(f"Missing exclusion rule for core policy: {policy}")

    unknown_country_refs = []
    allowed = set(ALL_COUNTRIES)
    for policy, countries in POLICY_EXCLUSIONS.items():
        for country in countries:
            if country not in allowed:
                unknown_country_refs.append((policy, country))
    if unknown_country_refs:
        raise ValueError(f"Unknown countries in exclusions: {unknown_country_refs}")
