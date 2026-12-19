"""Pull monthly metro employment from BLS for the metros in zori_long.csv."""

import io
import os
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
ZORI_PATH = PROJECT_ROOT / "data" / "zori_long.csv"
CROSSWALK_PATH = PROJECT_ROOT / "reference" / "metro_crosswalk.csv"
OUTPUT_PATH = PROJECT_ROOT / "data" / "bls_jobs_long.csv"

BLS_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
CENSUS_URL = (
    "https://www2.census.gov/programs-surveys/metro-micro/geographies/"
    "reference-files/2023/delineation-files/list1_2023.xlsx"
)
START_YEAR = 2015
# API v2 allows 50 series and 20 years per request, and 500 requests per day.
MAX_SERIES_PER_REQUEST = 50

# BLS series IDs use numeric state codes (FIPS) rather than postal abbreviations.
STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08",
    "CT": "09", "DE": "10", "DC": "11", "FL": "12", "GA": "13", "HI": "15",
    "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21",
    "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27",
    "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33",
    "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39",
    "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46",
    "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53",
    "WV": "54", "WI": "55", "WY": "56",
}


class DataError(Exception):
    """Raised when a source can't be retrieved or used."""


# --- Crosswalk: Zillow metro name -> CBSA code -------------------------------


def names_match(metro, cbsa_title):
    """True if the metro's exact city and state both appear in a CBSA title.

    "Dallas, TX" matches "Dallas-Fort Worth-Arlington, TX". Whole names are
    compared, so "Charlotte" does not match "Charlottesville".
    """
    city, state = metro.rsplit(", ", 1)
    title_cities, title_states = cbsa_title.rsplit(", ", 1)
    return city in re.split(r"[-/]", title_cities) and state in title_states.split("-")


def fetch_cbsa_list():
    """Return the official metropolitan areas as (code, title) rows."""
    try:
        response = requests.get(CENSUS_URL, timeout=60)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DataError(f"could not download the Census CBSA list: {exc}") from None

    cbsas = pd.read_excel(io.BytesIO(response.content), header=2, dtype=str)
    is_metro = (
        cbsas["Metropolitan/Micropolitan Statistical Area"]
        == "Metropolitan Statistical Area"
    )
    # The file has one row per county, so reduce it to one row per CBSA.
    return cbsas.loc[is_metro, ["CBSA Code", "CBSA Title"]].drop_duplicates()


def build_crosswalk(metros):
    """Match each metro by name. Anything but exactly one match is flagged."""
    cbsas = fetch_cbsa_list()
    rows = []
    for metro in metros:
        hits = cbsas[[names_match(metro, title) for title in cbsas["CBSA Title"]]]
        row = {"metro": metro, "cbsa_code": None, "cbsa_title": None, "note": None}
        if len(hits) == 1:
            row["cbsa_code"], row["cbsa_title"] = hits.iloc[0]
            row["status"] = "matched"
        elif hits.empty:
            row["status"] = "no_match"
        else:
            row["status"] = "ambiguous"
            row["note"] = "; ".join(hits["CBSA Code"] + " " + hits["CBSA Title"])
        rows.append(row)
    columns = ["metro", "cbsa_code", "cbsa_title", "status", "note"]
    return pd.DataFrame(rows, columns=columns)


def load_crosswalk(metros):
    """Read the saved crosswalk, or build it the first time.

    An existing file is never overwritten, so manual corrections are kept.
    """
    if not CROSSWALK_PATH.exists():
        CROSSWALK_PATH.parent.mkdir(exist_ok=True)
        build_crosswalk(metros).to_csv(CROSSWALK_PATH, index=False)
        print(f"Built {CROSSWALK_PATH}")

    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str)
    absent = sorted(set(metros) - set(crosswalk["metro"]))
    if absent:
        raise DataError(
            f"{CROSSWALK_PATH.name} has no row for: {'; '.join(absent)}. "
            "Add them, or delete the file to rebuild it."
        )
    return crosswalk[crosswalk["metro"].isin(metros)]


# --- BLS employment ----------------------------------------------------------


def series_id(metro, cbsa_code, adjusted):
    """Build a BLS State and Metro Area employment series ID.

    SM + S/U (seasonally adjusted or not) + state + CBSA
    + 00000000 (total nonfarm) + 01 (all employees, in thousands)
    """
    state = STATE_FIPS[metro.rsplit(", ", 1)[1]]
    return f"SM{'S' if adjusted else 'U'}{state}{cbsa_code}0000000001"


def fetch_bls(series_ids, api_key):
    """Return {series_id: series} for every series that has data."""
    found = {}
    for start in range(0, len(series_ids), MAX_SERIES_PER_REQUEST):
        payload = {
            "seriesid": series_ids[start : start + MAX_SERIES_PER_REQUEST],
            "startyear": str(START_YEAR),
            "endyear": str(date.today().year),
            "catalog": True,  # include each series' area name, used as a check
            "registrationkey": api_key,
        }
        try:
            response = requests.post(BLS_URL, json=payload, timeout=60)
            response.raise_for_status()
            body = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise DataError(f"BLS request failed: {exc}") from None

        # BLS reports problems such as a bad key or a used-up quota with HTTP 200.
        if body.get("status") != "REQUEST_SUCCEEDED":
            message = "; ".join(body.get("message", [])) or "no details given"
            # BLS can repeat the key in its message, so mask it.
            raise DataError(f"BLS: {message.replace(api_key, '[key hidden]')}")

        for series in body["Results"]["series"]:
            if series["data"]:
                found[series["seriesID"]] = series
    return found


def to_monthly(series):
    """Convert one BLS series to a pandas Series indexed by month start."""
    df = pd.DataFrame(series["data"])
    df = df[df["period"].between("M01", "M12")]  # M13 is an annual average
    values = pd.to_numeric(df["value"], errors="coerce")
    values.index = pd.to_datetime(df["year"] + "-" + df["period"].str[1:] + "-01")
    # asfreq adds a blank row for any missing month, so 12 rows is always 12 months.
    return values.sort_index().asfreq("MS")


def pull_jobs(crosswalk, api_key):
    """Return (long jobs table, {metro: reason it was left out})."""
    matched = crosswalk[crosswalk["status"] == "matched"]
    codes = dict(zip(matched["metro"], matched["cbsa_code"]))
    flagged = crosswalk[crosswalk["status"] != "matched"]
    problems = dict(zip(flagged["metro"], "crosswalk: " + flagged["status"]))

    # Ask for seasonally adjusted data first, then unadjusted only where needed.
    results = {}
    for adjusted in (True, False):
        wanted = {
            metro: series_id(metro, code, adjusted)
            for metro, code in codes.items()
            if metro not in results
        }
        found = fetch_bls(list(wanted.values()), api_key)
        for metro, sid in wanted.items():
            if sid in found:
                results[metro] = (found[sid], adjusted)

    frames = []
    for metro, code in codes.items():
        if metro not in results:
            problems[metro] = f"BLS has no series for CBSA {code}"
            continue
        series, adjusted = results[metro]
        area = (series.get("catalog") or {}).get("area")
        if not area or not names_match(metro, area):
            problems[metro] = f"BLS calls CBSA {code} {area!r}"
            continue
        jobs = to_monthly(series)
        frames.append(
            pd.DataFrame(
                {
                    "metro": metro,
                    "cbsa_code": code,
                    "date": jobs.index,
                    "jobs_thousands": jobs.to_numpy(),
                    "yoy_pct": jobs.pct_change(12, fill_method=None).to_numpy() * 100,
                    "seasonally_adjusted": adjusted,
                }
            )
        )
    if not frames:
        raise DataError("no employment data was returned for any metro")
    return pd.concat(frames, ignore_index=True), problems


# --- Output ------------------------------------------------------------------


def print_summary(jobs, problems):
    latest_date = jobs["date"].max()
    latest = jobs[jobs["date"] == latest_date].dropna(subset=["yoy_pct"])
    unadjusted = jobs.loc[~jobs["seasonally_adjusted"], "metro"].unique()

    def table(df):
        return df[["metro", "jobs_thousands", "yoy_pct"]].to_string(
            index=False,
            formatters={"jobs_thousands": "{:,.1f}".format, "yoy_pct": "{:+.2f}%".format},
        )

    print(f"Metros with data: {jobs['metro'].nunique()}")
    print(f"Not seasonally adjusted: {', '.join(unadjusted) or 'none'}")
    print(f"Date range: {jobs['date'].min():%Y-%m} to {latest_date:%Y-%m}")
    print(f"Metros left out: {len(problems) or 'none'}")
    for metro, reason in problems.items():
        print(f"  {metro}: {reason}")
    print(f"\n10 highest YoY job growth, {latest_date:%Y-%m}")
    print(table(latest.nlargest(10, "yoy_pct")))
    print(f"\n10 lowest YoY job growth, {latest_date:%Y-%m}")
    print(table(latest.nsmallest(10, "yoy_pct")))


def main():
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("BLS_API_KEY")
    if not api_key:
        sys.exit("Error: BLS_API_KEY is not set. Add it to your .env file.")
    if not ZORI_PATH.exists():
        sys.exit(f"Error: {ZORI_PATH} not found. Run zillow_pull.py first.")

    metros = pd.read_csv(ZORI_PATH, usecols=["metro"])["metro"].unique()
    metros = [metro for metro in metros if metro != "United States"]

    try:
        jobs, problems = pull_jobs(load_crosswalk(metros), api_key)
    except DataError as exc:
        sys.exit(f"Error: {exc}")

    print_summary(jobs, problems)
    jobs.to_csv(OUTPUT_PATH, index=False)
    print(f"\nSaved {len(jobs):,} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
