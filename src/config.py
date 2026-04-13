"""Configuration for weekly MAR health dashboard."""

from __future__ import annotations

from dataclasses import dataclass

# Snowflake source
POLICY_EVENTS_TABLE = "production.abuse.tfm__rider_policy_events"

# Event metadata
EVENT_MAPPINGS = {
    1: {"category": "Notifications", "type": "Flags", "name": "Notification Flag"},
    2: {"category": "Notifications", "type": "Completed", "name": "Notification Sent"},
    3: {"category": "Manual reviews", "type": "Flags", "name": "Review Flag"},
    4: {"category": "Manual reviews", "type": "Completed", "name": "Review Completed"},
    5: {"category": "Offboarding", "type": "Flags", "name": "Termination Flag"},
    6: {"category": "Offboarding", "type": "Completed", "name": "Termination Completed"},
}

CATCHUP_PAIRS = [(1, 2), (3, 4), (5, 6)]

# Flag→completion pairing: one completion assigns all unassigned flags in [C−N, C] (inclusive).
BATCH_LOOKBACK_DAYS = 28

# Sub-account flags: parent notification sent (event 2) within this many days after the sub's flag satisfies event 1.
PARENT_NOTIFICATION_PROXY_DAYS = 7

# Scope + mappings copied from sister project
POLICY_NAME_MAPPINGS = {
    "BAU OMDNR": "OMDNR",
    "Missing Items": "Missing Items",
    "Spilled Items": "Spilled Items",
    "Withheld GPS": "Withheld GPS",
    "Large Orders": "Large orders",
    "Slow Service": "Slow Service",
    "Rejection Theft": "Rejection Theft",
    "Delayed Collection": "Delayed Collection",
    "Cancelled Cash On Delivery": "CCOD",
    "P2P Unassignments": "P2P Unassignments",
    "Auto Suspension": "Auto Suspension",
    "Positive Handover": "Positive Handover",
}

CORE_POLICIES = [
    "OMDNR",
    "Slow Service",
    "Delayed Collection",
    "Rejection Theft",
    "Missing Items",
    "Spilled Items",
    "Withheld GPS",
    "Large orders",
]

POLICIES_EXCLUDED_FROM_METRICS = ["Inactive Riders"]

ALL_COUNTRIES = [
    "Belgium",
    "France",
    "Ireland",
    "Italy",
    "Kuwait",
    "Qatar",
    "Singapore",
    "UK",
    "United Arab Emirates",
]

ME_COUNTRIES = ["United Arab Emirates", "Qatar", "Kuwait"]

POLICY_EXCLUSIONS = {
    "GLOBAL": ["Italy"] + ME_COUNTRIES,
    "OMDNR": ["Italy"] + ME_COUNTRIES,
    "Missing Items": ["Italy"] + ME_COUNTRIES,
    "Large orders": ["Belgium"] + ME_COUNTRIES,
    "Spilled Items": ["Italy"],
    "Withheld GPS": ["Italy"] + ME_COUNTRIES,
    "Slow Service": ["Italy"],
    "Delayed Collection": ["Italy"],
    "Rejection Theft": [],
}

# Defaults for first release
DEFAULT_LOOKBACK_WEEKS = 12
MIN_PREVIOUS_VOLUME = 30
WOW_SIGNIFICANCE_PCT = 20.0
RATIO_DELTA_STABLE_BAND = 2.0


@dataclass(frozen=True)
class Thresholds:
    wow_significance_pct: float = WOW_SIGNIFICANCE_PCT
    min_previous_volume: int = MIN_PREVIOUS_VOLUME
    ratio_delta_stable_band: float = RATIO_DELTA_STABLE_BAND


def get_excluded_countries(policy_display_name: str) -> list[str]:
    """Return countries excluded for a policy display name."""
    return POLICY_EXCLUSIONS.get(policy_display_name, POLICY_EXCLUSIONS.get("GLOBAL", []))


def get_included_countries(policy_display_name: str) -> list[str]:
    excluded = set(get_excluded_countries(policy_display_name))
    return [country for country in ALL_COUNTRIES if country not in excluded]


def input_policy_for_display(display_policy: str) -> str | None:
    """Map display policy back to raw source policy name."""
    for raw_name, display_name in POLICY_NAME_MAPPINGS.items():
        if display_name == display_policy:
            return raw_name
    return None
