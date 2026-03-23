from __future__ import annotations

import pandas as pd

from src.config import get_included_countries
from src.data_access import apply_policy_country_exclusions


def test_spilled_items_excludes_italy_only():
    included = get_included_countries("Spilled Items")
    assert "Italy" not in included
    assert "Kuwait" in included


def test_large_orders_excludes_belgium_and_me():
    included = get_included_countries("Large orders")
    assert "Belgium" not in included
    assert "Qatar" not in included
    assert "UK" in included


def test_apply_policy_country_exclusions_filters_rows():
    df = pd.DataFrame(
        [
            {"week_start": "2026-03-02", "country": "Italy", "policy": "Slow Service", "event_number": 1, "rider_count": 100},
            {"week_start": "2026-03-02", "country": "UK", "policy": "Slow Service", "event_number": 1, "rider_count": 80},
        ]
    )
    out = apply_policy_country_exclusions(df)
    assert len(out) == 1
    assert out.iloc[0]["country"] == "UK"
    assert out.iloc[0]["policy_display"] == "Slow Service"
