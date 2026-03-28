# MAR Health Check Dashboard

Streamlit dashboard for weekly monitoring of MAR metrics at:

- country x week x policy x event type
- significant WoW changes (percent threshold + previous-volume gate)
- catch-up status between flag and completed event pairs

Includes these pages:
- `Health Check`: compact signal view with WoW and catch-up
- `Detailed Weekly Events`: raw detailed tables for the last 4 complete weeks
- `Detailed Weekly Events (FIFO)`: same layout as Detailed Weekly Events, but cells use **batch-paired** (28-day lookback) flag and converted counts (not raw Snowflake event volumes). Cohort is the same last 4 complete weeks; use the sidebar **As-of date** and **History padding** to load completions through the as-of date.
- `Detailed Monthly Events`: same layout as the weekly detail view, but aggregated by **completed calendar months**; use the sidebar **Complete months to show** slider (3–24, default 4) to choose how many complete months appear (the current partial month is always excluded). Month columns are labeled like **Feb 2025**.
- `Rider conversion`: rider-level batch flag→completion (see **Rider conversion** below); period presets, custom cohort dates, as-of date, summaries, and optional pair sample.
- `Flag satisfaction`: same pairing output as Rider conversion in a **Detailed Weekly–style** layout — columns are complete **weeks or months** of flag emission; rows show **Emitted** and **Satisfied** (integer counts) per notification / review / termination flag type, with **Satisfied** cells coloured by satisfied÷emitted (same thresholds as Detailed Weekly), plus per-policy and per-country tables.

## Data source

Snowflake table:

- `production.abuse.tfm__rider_policy_events`

Core launch scope mirrors the 2602 sister project:

- policies: `OMDNR`, `Slow Service`, `Delayed Collection`, `Rejection Theft`, `Missing Items`, `Spilled Items`, `Withheld GPS`, `Large orders`
- exclusions per policy/country copied from sister config
- `Inactive Riders` excluded globally

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Environment variables

If not set, defaults from the sister project are used.

- `SNOWFLAKE_ACCOUNT`
- `SNOWFLAKE_WAREHOUSE`
- `SNOWFLAKE_USER`
- `SNOWFLAKE_DATABASE`
- `SNOWFLAKE_SCHEMA`
- `SNOWFLAKE_AUTHENTICATOR` (default `externalbrowser`)

## Run app

```bash
streamlit run app.py
```

Use sidebar controls to tune:

- lookback weeks
- significance threshold (WoW %)
- minimum previous-week volume
- catch-up stable band (percentage points)

On **Rider conversion**, use the sidebar for cohort period, as-of date, history padding, summary mode, and filters.

For **Detailed Weekly Events**:
- weeks are fixed to the last 4 complete weeks (current in-progress week excluded)
- exclusions are the same as the main dashboard
- first table shows all policy events by week
- second table shows policy events split by country

For **Detailed Weekly Events (FIFO)**:
- same week window and per-policy / per-country layout as Detailed Weekly Events
- each table has six rows (notification, review, offboarding flag and converted) from the batch pairing pipeline; counts differ from the aggregate weekly page

For **Detailed Monthly Events**:
- the Snowflake query loads enough history (`max(24, selected months + 2)` months) so the chosen window is available
- the same exclusions and styling as the weekly detail view apply
- pivot column headers use short month and year (e.g. Feb 2025)

## Tests

```bash
python3 -m pytest tests -v
```

## Rider conversion (library)

The package `src.rider_conversion` supports **rider-level** flag→completion analysis, separate from the aggregate Streamlit metrics:

- **`AnalysisWindow`**: inclusive `[start_date, end_date]` defines the **flag cohort** (which flags you report on).
- **Load range**: `load_rider_policy_event_rows` pulls `FLAG_DATE` from `window.start_date - history_padding_days` through `as_of_date` (or Snowflake `CURRENT_DATE()`), so completions **after** the cohort end can still pair.
- **Batch lookback pairing** per `rider_id` × `policy_display` × `country` using `CATCHUP_PAIRS` from config (`BATCH_LOOKBACK_DAYS`, default 28): each completion assigns all still-unassigned flags of that pair type with flag date in `[completion_date − N days, completion_date]`; completions processed in date order. Each table row is one occurrence.
- **Termination rider sweep** (after batch pairing): any **Termination Completed** (event 6) on date `C` for a rider clears every **still-pending** flag row for that rider (types 1/3/5, **any** policy/country) with `flag_date` in `[C − N, C]`. Output column `pairing_source` is `batch` or `termination_sweep`.
- **Latency** is in **whole days** from `FLAG_DATE` (DATE column in Snowflake).
- Preset windows: `last_complete_calendar_week`, `last_complete_calendar_month`, or custom dates.
- Helpers: `summarize_by_flag_week`, `summarize_by_flag_month`, `summarize_cohort_totals` (no SLA thresholds yet).

The **Rider conversion** page in the app calls this pipeline end-to-end (SLA thresholds can be layered on later).

```python
from datetime import date
from src.rider_conversion import (
    AnalysisWindow,
    load_rider_policy_event_rows,
    pair_flags_to_completions,
    scope_rider_policy_events,
    summarize_by_flag_week,
)

window = AnalysisWindow(date(2026, 1, 1), date(2026, 1, 31))
raw = load_rider_policy_event_rows(window, as_of_date=date(2026, 2, 15))
scoped = scope_rider_policy_events(raw)
pairs = pair_flags_to_completions(scoped, window)
summary = summarize_by_flag_week(pairs)
```
