# Data notes

Files in `data/` are not committed to git. Use the steps below to recreate them.

## FRED macro series

| Series | What it is | Published |
|---|---|---|
| [DGS10](https://fred.stlouisfed.org/series/DGS10) | 10-year Treasury yield, % | Daily |
| [UNRATE](https://fred.stlouisfed.org/series/UNRATE) | US unemployment rate, %, seasonally adjusted | Monthly |
| [CPIAUCSL](https://fred.stlouisfed.org/series/CPIAUCSL) | CPI, all urban consumers, index (1982-84 = 100), seasonally adjusted | Monthly |

- **Get it:** put `FRED_API_KEY` in `.env` ([request a free key](https://fred.stlouisfed.org/docs/api/api_key.html)), then run `uv run python fred_pull.py`.
- **Output:** `data/fred_macro.csv`, one row per month from January 2015.
- **Dates:** month start (`2026-11-01` means November 2026).

Quirks:

- **October 2025 is blank for UNRATE and CPIAUCSL.** The government shutdown stopped data collection. The gap is left unfilled.
- **DGS10 is a monthly average** of daily values, calculated in `fred_pull.py`.
- **The latest month is usually incomplete.** DGS10 covers only the days so far, and UNRATE and CPIAUCSL are blank until released.
- **CPIAUCSL is an index level**, not an inflation rate.

## Zillow Observed Rent Index (ZORI)

Typical monthly rent in dollars, by metro. We use the smoothed series covering single-family, condo and multifamily homes.

- **Get it:** download the metro ZORI file from [Zillow Research](https://www.zillow.com/research/data/) (`Metro_zori_uc_sfrcondomfr_sm_month.csv`), save it as `data/zori_metro.csv`, then run `uv run python zillow_pull.py`.
- **Output:** `data/zori_long.csv`, one row per metro per month from January 2015, for the 50 largest metros plus the US total.
- **Dates:** month end (`2026-11-30` means November 2026).

Quirks:

- **SizeRank has no 33.** `SizeRank <= 50` returns only 49 metros, so the script takes the 50 lowest ranks. The last one is Birmingham, AL (rank 51).
- **Washington, DC has `state` = VA.** This is Zillow's label. Watch for it when grouping by state.
- **`state` is blank for the United States row.**
- **`yoy_pct` is blank for each metro's first 12 months** (all of 2015), because there is no earlier year to compare with.

## Joining the two

FRED dates are month start and Zillow dates are month end, so joining on `date` matches nothing. Join on month instead:

```python
fred["month"] = pd.to_datetime(fred["date"]).dt.to_period("M")
zori["month"] = pd.to_datetime(zori["date"]).dt.to_period("M")
merged = zori.merge(fred.drop(columns="date"), on="month", how="left")
```
