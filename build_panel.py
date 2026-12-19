"""Combine rent, jobs, permits and macro data into one metro-by-month table."""

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
CROSSWALK_PATH = PROJECT_ROOT / "reference" / "metro_crosswalk.csv"
OUTPUT_PATH = DATA_DIR / "panel.csv"

KEYS = ["cbsa_code", "month"]
PERMIT_LAG_MONTHS = 24
PERMITS = "permits_per_1000_jobs"
PERMITS_LAGGED = f"{PERMITS}_lag{PERMIT_LAG_MONTHS}"


# --- Load each source, with a CBSA code and month on every row ---------------


def read_source(name):
    """Read a file from data/ and replace its date column with a month."""
    path = DATA_DIR / name
    if not path.exists():
        sys.exit(f"Error: {path} not found. See DATA_NOTES.md for how to create it.")
    df = pd.read_csv(path, dtype={"cbsa_code": str})
    # 2026-11-30 (Zillow) and 2026-11-01 (the others) both become 2026-11.
    df["month"] = pd.to_datetime(df["date"]).dt.to_period("M")
    return df.drop(columns="date")


def load_rent():
    """Load ZORI and add CBSA codes. Rows without a code are reported and dropped."""
    rent = read_source("zori_long.csv").rename(columns={"yoy_pct": "rent_yoy_pct"})
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str)
    matched = crosswalk.loc[crosswalk["status"] == "matched", ["metro", "cbsa_code"]]
    coded = rent.merge(matched, on="metro", how="left", validate="many_to_one")

    no_code = coded["cbsa_code"].isna()
    print("Rent: add CBSA codes")
    print(f"  rows before: {len(rent):,}, after: {(~no_code).sum():,}")
    for metro, count in coded.loc[no_code, "metro"].value_counts().items():
        print(f"  DROPPED {count:,} rows: {metro} (no CBSA code)")
    return coded[~no_code]


def load_jobs():
    jobs = read_source("bls_jobs_long.csv").rename(columns={"yoy_pct": "jobs_yoy_pct"})
    return jobs[KEYS + ["jobs_thousands", "jobs_yoy_pct"]]


def load_permits():
    permits = read_source("permits_long.csv")
    permits = permits.rename(columns={"old_boundaries": "permits_old_boundaries"})
    return permits[KEYS + [PERMITS, "permits_old_boundaries"]]


def lag_permits(permits):
    """Move each permits figure forward, so it lands on the month it leads to."""
    # Shifting the month, not the rows, stays correct if a month is missing. It
    # also gives lagged values for months newer than the latest permits.
    lagged = permits.assign(month=permits["month"] + PERMIT_LAG_MONTHS)
    return lagged.rename(
        columns={
            PERMITS: PERMITS_LAGGED,
            "permits_old_boundaries": "permits_lagged_old_boundaries",
        }
    )


def load_macro():
    macro = read_source("fred_macro.csv").set_index("month").sort_index()
    # A row for every month means 12 rows back is always 12 months back.
    macro = macro.reindex(pd.period_range(macro.index.min(), macro.index.max(), freq="M"))
    cpi_yoy = macro["CPIAUCSL"].pct_change(12, fill_method=None) * 100
    macro = macro.assign(cpi_yoy_pct=cpi_yoy).rename(
        columns={"DGS10": "treasury_10y_pct", "UNRATE": "us_unemployment_pct"}
    )
    macro = macro[["treasury_10y_pct", "us_unemployment_pct", "cpi_yoy_pct"]]
    return macro.rename_axis("month").reset_index()


# --- Join --------------------------------------------------------------------


def describe_rows(df):
    """Short description of which months, and how many metros, some rows cover."""
    text = f"{df['month'].min()} to {df['month'].max()}"
    if "cbsa_code" in df:
        text += f", {df['cbsa_code'].nunique()} metros"
    return text


def join(panel, other, name, keys):
    """Left-join other onto panel and report rows that don't match on each side.

    A left join never drops panel rows: unmatched ones are kept with blanks.
    validate stops the join if duplicate keys would multiply rows.
    """
    joined = panel.merge(
        other, on=keys, how="left", validate="many_to_one", indicator=True
    )
    unmatched = joined[joined["_merge"] == "left_only"]
    unused = other.merge(panel[keys].drop_duplicates(), on=keys, how="left", indicator=True)
    unused = unused[unused["_merge"] == "left_only"]

    print(f"\nJoin {name} on {' + '.join(keys)}")
    print(f"  rows before: {len(panel):,}, after: {len(joined):,}")
    if len(unmatched):
        print(f"  KEPT WITH BLANKS {len(unmatched):,} rows: {describe_rows(unmatched)}")
    if len(unused):
        print(f"  NOT USED {len(unused):,} {name} rows: {describe_rows(unused)}")
    if unmatched.empty and unused.empty:
        print("  every row matched on both sides")
    if len(joined) != len(panel):
        sys.exit(f"Error: joining {name} changed the number of rows.")
    return joined.drop(columns="_merge")


def main():
    rent = load_rent()
    permits = load_permits()

    panel = join(rent, load_jobs(), "jobs", KEYS)
    panel = join(panel, permits, "permits", KEYS)
    panel = join(panel, lag_permits(permits), "lagged permits", KEYS)
    panel = join(panel, load_macro(), "macro", ["month"])

    columns = [
        "cbsa_code", "metro", "state", "month",
        "rent", "rent_yoy_pct", "jobs_thousands", "jobs_yoy_pct",
        PERMITS, PERMITS_LAGGED,
        "treasury_10y_pct", "us_unemployment_pct", "cpi_yoy_pct",
        "permits_old_boundaries", "permits_lagged_old_boundaries",
    ]  # fmt: skip
    panel = panel[columns].sort_values(["metro", "month"], ignore_index=True)

    print("\nBlank values in the panel")
    for column, count in panel.isna().sum().items():
        if count:
            months = panel.loc[panel[column].isna(), "month"]
            print(f"  {column}: {count:,} ({months.nunique()} months, "
                  f"{months.min()} to {months.max()})")  # fmt: skip

    panel.to_csv(OUTPUT_PATH, index=False)
    print(
        f"\nSaved {len(panel):,} rows to {OUTPUT_PATH}: {panel['cbsa_code'].nunique()} "
        f"metros, {panel['month'].min()} to {panel['month'].max()}"
    )
    complete = panel.drop(columns=["state"]).dropna()
    print(f"Rows with every value present: {len(complete):,} ({describe_rows(complete)})")


if __name__ == "__main__":
    main()
