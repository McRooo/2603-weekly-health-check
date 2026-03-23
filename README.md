# Weekly MAR Health Check Dashboard

Streamlit dashboard for weekly monitoring of MAR metrics at:

- country x week x policy x event type
- significant WoW changes (percent threshold + previous-volume gate)
- catch-up status between flag and completed event pairs

Includes two views:
- `Health Check`: compact signal view with WoW and catch-up
- `Detailed Weekly Events`: raw detailed tables for the last 4 complete weeks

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

For the detailed view:
- weeks are fixed to the last 4 complete weeks (current in-progress week excluded)
- exclusions are the same as the main dashboard
- first table shows all policy events by week
- second table shows policy events split by country

## Tests

```bash
python3 -m pytest tests -v
```
