# Data notes

Files in `data/` are not committed to git. Use the steps below to recreate them. Files in `reference/` are committed.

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

## BLS metro employment

Total nonfarm jobs by metro, from the BLS State and Metro Area Employment survey. All 50 metros use seasonally adjusted series.

- **Get it:** put `BLS_API_KEY` in `.env` ([request a free key](https://data.bls.gov/registrationEngine/)), then run `uv run python bls_pull.py`. It needs `data/zori_long.csv`, so run `zillow_pull.py` first.
- **Output:** `data/bls_jobs_long.csv`, one row per metro per month from January 2015.
- **Units:** `jobs_thousands` is in thousands (`4389.4` means 4,389,400 jobs). `yoy_pct` is a percentage.
- **Dates:** month start, like FRED.
- **Crosswalk:** `reference/metro_crosswalk.csv` maps Zillow metro names to the CBSA codes BLS uses. The script builds it only if it is missing, so manual fixes are kept.

Quirks:

- **The latest month is preliminary.** BLS revises it later, so don't read much into small differences in recent growth. The CSV does not mark preliminary values.
- **Metro boundaries changed in 2023.** The crosswalk and BLS use the July 2023 definitions. Compared with the 2020 definitions, 16 of our 50 metros gained or lost counties. For example, New Orleans lost St. Tammany Parish, and Cleveland gained Ashtabula County and a new code (17460 became 17410). We have not confirmed which definitions Zillow uses, so rent and jobs may cover slightly different areas.
- **`yoy_pct` is blank for each metro's first 12 months**, as with ZORI.

## Census building permits

New housing units authorized each month, by metro, from the [Building Permits Survey](https://www.census.gov/construction/bps/). We focus on buildings with 5+ units (multifamily) and also keep total units.

- **Get it:** run `uv run python permits_pull.py` (no key needed). It needs `data/bls_jobs_long.csv`, so run `bls_pull.py` first. Raw files are kept in `data/permits_raw/`, so later runs download only new months.
- **Output:** `data/permits_long.csv`, one row per metro per month from January 2015.
- **Dates:** month start, like FRED and BLS. Permits can run a month behind jobs data.
- **Matching:** by CBSA code from `reference/metro_crosswalk.csv`. Metros or months that don't match are reported and left out or blank, never filled.

| Column | Meaning |
|---|---|
| `units_5plus`, `total_units` | Units permitted that month, as first released |
| `units_5plus_12m` | Trailing 12-month 5+ units, with corrections (see below) |
| `units_5plus_12m_first_release` | Plain 12-month sum of `units_5plus` |
| `permits_per_1000_jobs` | `units_5plus_12m` divided by that month's jobs, in thousands |
| `old_boundaries` | True if the 12-month window includes months before the metro's latest boundary change |

Quirks:

- **Monthly files are never revised, but year-to-date files are.** `units_5plus_12m` uses the corrected year-to-date count for the current year and first-release counts for the rest of the window. It won't equal the sum of `units_5plus`. The gap is usually small but can be large: Oklahoma City's October 2026 total is 34% lower after corrections.
- **Cleveland's code changed from 17460 to 17410 in January 2024.** The script joins the two because `reference/cbsa_boundary_changes.csv` lists the change. Unlisted code changes are flagged.
- **Boundaries changed in January 2019 and January 2024.** 20 of our 50 metros were affected; the same reference file lists the counties, taken from Census delineation files. Permits before a change cover the old area, while BLS jobs use the 2023 area throughout, so treat rows with `old_boundaries` = True as approximate. Windows from December 2024 on are unaffected.
- **Monthly multifamily permits are lumpy.** One large project can dominate a month, so use the 12-month figures.
- **Trailing columns are blank for each metro's first 11 months.**
- **Some units are estimated.** Census fills in figures for permit offices that don't report.

**Reading permits as a leading indicator:** a permit comes before construction, so it signals supply that may arrive later. In 2025, US buildings with 20+ units took on average 2.6 months from permit to start and 19.1 months from start to completion, or [about 22 months in total](https://www.census.gov/construction/nrc/data/time.html). Lease-up adds more time, some permitted projects are never built, and timing varies by region.

## Finding: job growth and rent growth don't line up

As of November 2026 (preliminary jobs data), comparing YoY growth across the 50 metros:

- **Five of the top 10 metros for job growth are in the bottom 10 for rent growth:** Austin, Dallas, Las Vegas, Orlando and Salt Lake City.
- **Two are in the top 10 for both:** San Jose and Birmingham.
- **Buffalo is the reverse:** bottom 10 for jobs (-0.3%), top 10 for rent (+4.9%).
- **Overall, the link is weak and slightly negative** (rank correlation about -0.3).

This is one month of data and doesn't show why. New housing supply is one possible explanation. Permits are consistent with it: metros with more 5+ unit permits per 1,000 jobs in the 12 months to October 2024 tend to have slower rent growth now (rank correlation about -0.6). That is a correlation at one point in time, not proof, and it doesn't fit every metro: Las Vegas has slow rent growth but ranked 29th for permits.

## Joining the sources

FRED, BLS and permit dates are month start and Zillow dates are month end, so joining Zillow to any of them on `date` matches nothing. Join on month instead (for BLS and permits, join on `metro` and `month`):

```python
fred["month"] = pd.to_datetime(fred["date"]).dt.to_period("M")
zori["month"] = pd.to_datetime(zori["date"]).dt.to_period("M")
merged = zori.merge(fred.drop(columns="date"), on="month", how="left")
```
