"""Pull macro series from FRED and save them as one monthly table."""

import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_PATH = PROJECT_ROOT / "data" / "fred_macro.csv"

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
START_DATE = "2015-01-01"
SERIES_IDS = ["DGS10", "UNRATE", "CPIAUCSL"]


class FredError(Exception):
    """Raised when a series can't be retrieved from FRED."""


def fetch_series(series_id, api_key):
    """Return one FRED series as a monthly pandas Series."""
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "observation_start": START_DATE,
        "observation_end": date.today().isoformat(),
    }

    # Don't include the raw exception text in these messages: requests puts the
    # full URL in it, and the URL contains the API key.
    try:
        response = requests.get(FRED_URL, params=params, timeout=30)
    except requests.RequestException as exc:
        raise FredError(
            f"{series_id}: could not reach FRED ({type(exc).__name__})"
        ) from None

    if not response.ok:
        try:
            detail = response.json()["error_message"]
        except (ValueError, KeyError, TypeError):
            detail = response.reason
        raise FredError(f"{series_id}: HTTP {response.status_code}: {detail}")

    try:
        observations = response.json()["observations"]
    except (ValueError, KeyError, TypeError):
        raise FredError(f"{series_id}: unexpected response format") from None
    if not observations:
        raise FredError(f"{series_id}: no observations returned")

    df = pd.DataFrame(observations)
    # FRED marks missing values with ".", which errors="coerce" turns into NaN.
    values = pd.to_numeric(df["value"], errors="coerce")
    values.index = pd.to_datetime(df["date"])

    # Average within each month. This converts daily DGS10 to monthly and leaves
    # the already-monthly series unchanged. "MS" labels months by their first day.
    return values.resample("MS").mean().rename(series_id)


def main():
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("FRED_API_KEY")
    if not api_key:
        sys.exit("Error: FRED_API_KEY is not set. Add it to your .env file.")

    try:
        series = [fetch_series(series_id, api_key) for series_id in SERIES_IDS]
    except FredError as exc:
        sys.exit(f"Error: {exc}")

    macro = pd.concat(series, axis=1)
    macro.index.name = "date"

    print(macro.tail(12))

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    macro.to_csv(OUTPUT_PATH)
    print(f"\nSaved {len(macro)} rows to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
