"""Policy/country eligibility for rider-level rows (mirrors apply_policy_country_exclusions)."""

from __future__ import annotations

import pandas as pd

from src.config import CORE_POLICIES, get_included_countries, input_policy_for_display


def scope_rider_policy_events(df: pd.DataFrame) -> pd.DataFrame:
    """
    Keep core policies and allowed countries; add policy_display.

    Rules match src.data_access.apply_policy_country_exclusions (duplicate loop by design
    until a shared helper exists).
    """
    if df.empty:
        return pd.DataFrame(columns=list(df.columns) + ["policy_display"])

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
