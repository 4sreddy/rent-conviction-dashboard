"""Pull monthly metro building permits from the Census Building Permits Survey."""

import io
import sys
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_ROOT = Path(__file__).resolve().parent
CROSSWALK_PATH = PROJECT_ROOT / "reference" / "metro_crosswalk.csv"
CHANGES_PATH = PROJECT_ROOT / "reference" / "cbsa_boundary_changes.csv"
JOBS_PATH = PROJECT_ROOT / "data" / "bls_jobs_long.csv"
CACHE_DIR = PROJECT_ROOT / "data" / "permits_raw"
OUTPUT_PATH = PROJECT_ROOT / "data" / "permits_long.csv"

BASE_URL = "https://www2.census.gov/econ/bps/"
START_MONTH = "2008-01"
# Permits are normally published within two months. A longer gap suggests that
# Census has moved the files, so stop instead of silently using old data.
MAX_MONTHS_BEHIND = 4

# Column positions in the Census files, which have no usable header row.
# These are the estimates that include imputation for offices that didn't report.
DATE_COL, CBSA_COL, UNITS_5PLUS_COL = 0, 2, 15
UNIT_COLS = [6, 9, 12, 15]  # 1-unit, 2-unit, 3-4 unit and 5+ unit buildings
N_COLS = 29


class DataError(Exception):
    """Raised when a source can't be retrieved or used."""


# --- Download ----------------------------------------------------------------


def file_url(month, kind):
    """URL of one file. kind is "c" (current month) or "y" (year to date)."""
    stamp = month.strftime("%y%m")
    if month.year < 2024:
        return f"{BASE_URL}Metro%20(ending%202023)/ma{stamp}{kind}.txt"
    return f"{BASE_URL}CBSA%20(beginning%20Jan%202024)/cbsa{stamp}{kind}.txt"


def parse_file(content, month, kind):
    """Return units by CBSA code, after checking the file is what we expect."""
    name = f"{month} {kind!r} permit file"
    try:
        df = pd.read_csv(
            io.BytesIO(content), header=None, skiprows=3, dtype=str, encoding="latin-1"
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise DataError(f"{name} could not be read: {exc}") from None

    if df.shape[1] != N_COLS or not content.endswith(b"\n"):
        raise DataError(f"{name} has an unexpected layout or is incomplete")
    if set(df[DATE_COL].str.strip()) != {month.strftime("%Y%m")}:
        raise DataError(f"{name} contains a different month")

    units = df[UNIT_COLS].apply(pd.to_numeric)
    return pd.DataFrame(
        {
            "file_code": df[CBSA_COL].str.strip(),
            "units_5plus": units[UNITS_5PLUS_COL],
            "total_units": units.sum(axis=1, skipna=False),
        }
    )


def get_file(session, month, kind):
    """Return one parsed file, or None if Census hasn't published it.

    Published monthly files are kept in data/permits_raw, so later runs only
    download new months.
    """
    path = CACHE_DIR / f"{month}{kind}.txt"
    if path.exists():
        return parse_file(path.read_bytes(), month, kind)
    try:
        response = session.get(file_url(month, kind), timeout=60)
        if response.status_code == 404:
            return None
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DataError(f"could not download {month} permits: {exc}") from None
    parsed = parse_file(response.content, month, kind)
    path.write_bytes(response.content)  # only save files that passed the checks
    return parsed


def download_permits():
    """Return every month's first-release and year-to-date units, all CBSAs."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    retry = Retry(total=4, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))

    this_month = pd.Timestamp.today().to_period("M")
    frames = []
    for month in pd.period_range(START_MONTH, this_month, freq="M"):
        current = get_file(session, month, "c")
        ytd = get_file(session, month, "y")
        if current is None or ytd is None:
            if (this_month - month).n > MAX_MONTHS_BEHIND:
                raise DataError(f"Census has no permit file for {month}; has it moved?")
            break
        merged = current.merge(ytd, on="file_code", suffixes=("", "_ytd"))
        frames.append(merged.assign(month=month))
        if month.month == 12:
            print(f"  loaded {month.year}")
    return pd.concat(frames, ignore_index=True)


# --- Matching by CBSA code ---------------------------------------------------


def match_metros(permits, crosswalk, changes):
    """Return (permits for our metros, {metro: problem}).

    A metro is matched on its crosswalk code. An older code is used only if
    cbsa_boundary_changes.csv lists it, and only for months before the change.
    """
    all_months = pd.PeriodIndex(permits["month"].unique())
    problems, frames = {}, []

    for row in crosswalk.itertuples():
        if row.status != "matched":
            problems[row.metro] = f"left out: crosswalk status is {row.status}"
            continue

        found = permits[permits["file_code"] == row.cbsa_code]
        recoded = changes[
            (changes["cbsa_code"] == row.cbsa_code) & changes["previous_code"].notna()
        ]
        for change in recoded.itertuples():
            old = permits["file_code"] == change.previous_code
            found = pd.concat([found, permits[old & (permits["month"] < change.effective)]])

        if found.empty:
            problems[row.metro] = f"left out: code {row.cbsa_code} not in permit files"
            continue
        if found["month"].duplicated().any():
            problems[row.metro] = f"left out: code {row.cbsa_code} has duplicate rows"
            continue

        missing = all_months.difference(pd.PeriodIndex(found["month"]))
        if len(missing):
            problems[row.metro] = (
                f"blank for {len(missing)} months ({missing.min()} to {missing.max()}): "
                f"code {row.cbsa_code} not in those files"
            )
        # Keep a blank row for missing months, so they can't be mistaken for zero.
        full = found.set_index("month").reindex(all_months).rename_axis("month")
        frames.append(full.reset_index().assign(metro=row.metro, cbsa_code=row.cbsa_code))

    if not frames:
        raise DataError("no metros matched the permit files")
    return pd.concat(frames, ignore_index=True), problems


# --- Calculations ------------------------------------------------------------


def add_trailing_sums(df):
    """Add trailing 12-month sums of 5+ unit permits (blank until 12 months exist)."""
    df = df.sort_values(["metro", "month"], ignore_index=True)
    units = df["units_5plus"]
    first_release = (
        units.groupby(df["metro"]).rolling(12).sum().reset_index(level=0, drop=True)
    )
    # Monthly files are never revised, but year-to-date files include late reports
    # and corrections. So swap this year's monthly figures for the corrected total.
    this_year = units.groupby([df["metro"], df["month"].dt.year]).cumsum()
    df["units_5plus_12m"] = first_release - this_year + df["units_5plus_ytd"]
    df["units_5plus_12m_first_release"] = first_release
    return df


def add_permits_per_1000_jobs(df, jobs):
    """Divide trailing permits by the same month's employment."""
    jobs = jobs.assign(month=pd.to_datetime(jobs["date"]).dt.to_period("M"))
    jobs = jobs[["cbsa_code", "month", "jobs_thousands"]]
    df = df.merge(jobs, on=["cbsa_code", "month"], how="left", validate="one_to_one")
    # Jobs are already in thousands, so this is permits per 1,000 jobs.
    df["permits_per_1000_jobs"] = df["units_5plus_12m"] / df["jobs_thousands"]
    return df


def flag_old_boundaries(df, changes):
    """Mark rows whose 12-month window includes months on older metro boundaries."""
    latest_change = changes.groupby("cbsa_code")["effective"].max()
    effective = pd.PeriodIndex(df["cbsa_code"].map(latest_change), freq="M")
    window_start = pd.PeriodIndex(df["month"], freq="M") - 11
    df["old_boundaries"] = window_start < effective  # False if there was no change
    return df


# --- Output ------------------------------------------------------------------


def print_summary(df, problems):
    latest_month = df["month"].max()
    latest = df[df["month"] == latest_month].dropna(subset=["permits_per_1000_jobs"])

    def table(rows):
        columns = ["metro", "units_5plus_12m", "permits_per_1000_jobs"]
        return rows[columns].to_string(
            index=False,
            formatters={
                "units_5plus_12m": "{:,.0f}".format,
                "permits_per_1000_jobs": "{:.2f}".format,
            },
        )

    print(f"\nMetros: {df['metro'].nunique()}, ranked: {len(latest)}")
    print(f"Date range: {df['month'].min()} to {latest_month}")
    print(f"Metros with problems: {len(problems) or 'none'}")
    for metro, problem in problems.items():
        print(f"  {metro}: {problem}")
    recoded = df[df["file_code"].notna() & (df["file_code"] != df["cbsa_code"])]
    for (metro, old, new), rows in recoded.groupby(["metro", "file_code", "cbsa_code"]):
        print(f"Code change: {metro} uses {old} through {rows['month'].max()}, then {new}")
    flagged = df.loc[df["old_boundaries"], "metro"].nunique()
    print(f"Metros with older boundaries in their history: {flagged}")
    print(f"\n10 highest: 5+ unit permits per 1,000 jobs, 12 months to {latest_month}")
    print(table(latest.nlargest(10, "permits_per_1000_jobs")))
    print(f"\n10 lowest: 5+ unit permits per 1,000 jobs, 12 months to {latest_month}")
    print(table(latest.nsmallest(10, "permits_per_1000_jobs")))


def main():
    for path in (CROSSWALK_PATH, CHANGES_PATH, JOBS_PATH):
        if not path.exists():
            sys.exit(f"Error: {path} not found. See DATA_NOTES.md.")
    crosswalk = pd.read_csv(CROSSWALK_PATH, dtype=str)
    changes = pd.read_csv(CHANGES_PATH, dtype=str)
    changes["effective"] = pd.PeriodIndex(changes["effective"], freq="M")
    jobs = pd.read_csv(JOBS_PATH, dtype={"cbsa_code": str})

    print("Loading permit files (the first run downloads about 450)...")
    try:
        permits, problems = match_metros(download_permits(), crosswalk, changes)
    except DataError as exc:
        sys.exit(f"Error: {exc}")

    permits = add_trailing_sums(permits)
    permits = add_permits_per_1000_jobs(permits, jobs)
    permits = flag_old_boundaries(permits, changes)
    for metro in permits["metro"].unique():
        if permits.loc[permits["metro"] == metro, "jobs_thousands"].isna().all():
            problems.setdefault(metro, "no jobs data, so no permits per 1,000 jobs")

    print_summary(permits, problems)

    permits["date"] = permits["month"].dt.to_timestamp()
    columns = [
        "metro", "cbsa_code", "date", "units_5plus", "total_units", "units_5plus_12m",
        "units_5plus_12m_first_release", "jobs_thousands", "permits_per_1000_jobs",
        "old_boundaries",
    ]  # fmt: skip
    permits[columns].to_csv(OUTPUT_PATH, index=False, date_format="%Y-%m-%d")
    print(f"\nSaved {len(permits):,} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
