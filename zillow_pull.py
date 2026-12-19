"""Reshape Zillow's metro rent index (ZORI) to long format and add YoY growth."""

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent
INPUT_PATH = PROJECT_ROOT / "data" / "zori_metro.csv"
OUTPUT_PATH = PROJECT_ROOT / "data" / "zori_long.csv"

TOP_N_METROS = 50
ID_COLUMNS = ["RegionID", "SizeRank", "RegionName", "RegionType", "StateName"]


def select_regions(wide):
    """Keep the US total plus the largest metros by SizeRank."""
    us = wide[wide["RegionType"] == "country"]
    # Take the N lowest ranks rather than SizeRank <= N: Zillow's ranks have
    # gaps (33 is missing, for example), so a cutoff would return too few metros.
    metros = wide[wide["RegionType"] == "msa"].nsmallest(TOP_N_METROS, "SizeRank")
    return pd.concat([us, metros])


def reshape_to_long(wide):
    """Turn one column per month into one row per metro per month."""
    long = wide.drop(columns=["RegionID", "SizeRank", "RegionType"]).melt(
        id_vars=["RegionName", "StateName"], var_name="date", value_name="rent"
    )
    long = long.rename(columns={"RegionName": "metro", "StateName": "state"})
    long["date"] = pd.to_datetime(long["date"])
    return long.sort_values(["metro", "date"], ignore_index=True)


def add_yoy_growth(long):
    """Add yoy_pct: percent change in rent from the same month a year earlier."""
    # Looking back 12 rows only equals 12 months if no month is missing.
    months = pd.PeriodIndex(long["date"].unique(), freq="M")
    if len(months) != len(pd.period_range(months.min(), months.max(), freq="M")):
        sys.exit("Error: the input file is missing one or more month columns.")

    # groupby stops one metro's first year being compared with another metro.
    growth = long.groupby("metro")["rent"].pct_change(12, fill_method=None)
    long["yoy_pct"] = growth * 100
    return long


def print_summary(long):
    latest_date = long["date"].max()
    latest = long[long["date"] == latest_date].set_index("metro")
    us_yoy = latest.loc["United States", "yoy_pct"]
    metros = latest.drop(index="United States").reset_index()

    def table(df):
        return df[["metro", "rent", "yoy_pct"]].to_string(
            index=False, formatters={"rent": "${:,.0f}".format, "yoy_pct": "{:+.1f}%".format}
        )

    print(f"Metros: {len(metros)} (plus the US total)")
    print(f"Date range: {long['date'].min():%Y-%m} to {latest_date:%Y-%m}")
    print(f"US YoY rent growth, {latest_date:%Y-%m}: {us_yoy:+.1f}%")
    print(f"\n10 highest YoY\n{table(metros.nlargest(10, 'yoy_pct'))}")
    print(f"\n10 lowest YoY\n{table(metros.nsmallest(10, 'yoy_pct'))}")


def main():
    try:
        wide = pd.read_csv(INPUT_PATH)
    except FileNotFoundError:
        sys.exit(f"Error: {INPUT_PATH} not found. Download the ZORI metro file first.")

    missing = [column for column in ID_COLUMNS if column not in wide.columns]
    if missing:
        sys.exit(f"Error: {INPUT_PATH.name} is missing columns: {', '.join(missing)}")

    long = add_yoy_growth(reshape_to_long(select_regions(wide)))
    print_summary(long)

    long.to_csv(OUTPUT_PATH, index=False, date_format="%Y-%m-%d")
    print(f"\nSaved {len(long):,} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
