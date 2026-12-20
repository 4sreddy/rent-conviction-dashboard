"""Precompute the small files that app.py reads, so the app needs no API keys.

The features, training cutoffs and model settings match notebooks/04_model.ipynb.
If you change one, change the other.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
APP_DIR = PROJECT_ROOT / "app_data"

HORIZON = 12  # months ahead
FIRST_TEST_YEAR = 2019
N_METROS = 50
N_LABELED = 17  # metros in the top third, and in the bottom third
US = "United States"
MODELS = ["Naive", "Ridge", "Gradient boosting"]


# --- Load --------------------------------------------------------------------


def read(name):
    path = DATA_DIR / name
    if not path.exists():
        sys.exit(f"Error: {path} not found. Run the pipeline first (see README.md).")
    df = pd.read_csv(path, dtype={"cbsa_code": str})
    dates = df["month"] if "month" in df else df["date"]
    df["month"] = pd.PeriodIndex(pd.to_datetime(dates), freq="M")
    return df


def by_metro(df, column):
    """One row per month, one column per metro."""
    return df.pivot(index="month", columns="metro", values=column)


# --- Forecasts ---------------------------------------------------------------


def build_features(panel, permits):
    """One row per metro and month, using only what was published at the time."""
    rent_yoy = by_metro(panel, "rent_yoy_pct")

    # Permits come out a month later than the rest, so use the previous month's.
    known_permits = permits.copy()
    known_permits.index = known_permits.index + 1

    tables = {
        "rent_yoy": rent_yoy,
        "rent_yoy_6m_ago": rent_yoy.shift(6),
        "rent_yoy_12m_ago": rent_yoy.shift(12),
        "jobs_yoy": by_metro(panel, "jobs_yoy_pct"),
        "permits": known_permits,
        "supply_surprise": known_permits / five_year_average(known_permits) - 1,
        "rent": by_metro(panel, "rent"),
        "treasury_10y": by_metro(panel, "treasury_10y_pct"),
        "cpi_yoy": by_metro(panel, "cpi_yoy_pct").ffill(),
    }
    data = pd.concat(
        {name: table.reindex(rent_yoy.index).stack() for name, table in tables.items()}, axis=1
    )
    data["actual"] = rent_yoy.shift(-HORIZON).stack()
    return data.reset_index().dropna(subset=list(tables)), list(tables)


def five_year_average(permits):
    """Average of five 12-month totals, which together cover 60 months."""
    return sum(permits.shift(12 * k) for k in range(5)) / 5


def make_models():
    return {
        "Ridge": make_pipeline(StandardScaler(), Ridge()),
        "Gradient boosting": HistGradientBoostingRegressor(random_state=0),
    }


def run_backtest(data, features):
    """Walk-forward error and rank correlation by test year, and overall."""
    known = data[data["actual"].notna()]
    results = []
    for year in range(FIRST_TEST_YEAR, known["month"].max().year + 1):
        # December's outcome is only published in January, so stop at November.
        train = known[known["month"] + HORIZON <= pd.Period(f"{year - 1}-11", freq="M")]
        test = known[known["month"].dt.year == year]
        test = test.assign(year=str(year), Naive=test["rent_yoy"])
        for name, model in make_models().items():
            test[name] = model.fit(train[features], train["actual"]).predict(test[features])
        results.append(test)
    results = pd.concat(results)

    errors = results[MODELS].sub(results["actual"], axis=0).abs()
    ranks = results.groupby(["year", "month"])[MODELS + ["actual"]].apply(
        lambda g: g[MODELS].corrwith(g["actual"], method="spearman")
    )
    boom = ["2020", "2021", "2022"]
    rows = []
    for metric, values, years in [
        ("MAE", errors, results["year"]),
        ("Rank correlation", ranks, ranks.index.get_level_values("year").to_series(index=ranks.index)),
    ]:
        table = values.groupby(years).mean()
        table.loc["Overall"] = values.mean()
        table.loc["Without 2022"] = values[years != "2022"].mean()
        table.loc["Without 2020-22"] = values[~years.isin(boom)].mean()
        rows.append(table.rename_axis("period").reset_index().assign(metric=metric))
    return pd.concat(rows)[["metric", "period"] + MODELS]


def build_forecasts(data, features, permits):
    """Latest forecast, label and context for every metro, ranked."""
    train = data[data["actual"].notna()]
    latest = data[data["month"] == data["month"].max()].set_index("metro")
    model = make_models()["Gradient boosting"].fit(train[features], train["actual"])

    recent = permits.iloc[-1]
    table = pd.DataFrame(
        {
            "rent": latest["rent"],
            "rent_yoy_pct": latest["rent_yoy"],
            "naive_forecast_pct": latest["rent_yoy"],
            "boosting_forecast_pct": model.predict(latest[features]),
            "jobs_yoy_pct": latest["jobs_yoy"],
            "permits_per_1000_jobs": recent,
            "permits_5y_average": five_year_average(permits).iloc[-1],
        }
    )
    table["label"] = thirds(table["naive_forecast_pct"])
    table["boosting_label"] = thirds(table["boosting_forecast_pct"])
    table = table.sort_values("naive_forecast_pct", ascending=False)
    table.insert(0, "rank", range(1, len(table) + 1))
    if len(table) != N_METROS or table.isna().any(axis=None):
        sys.exit(f"Error: expected {N_METROS} complete metros in the latest month.")
    return table.rename_axis("metro").reset_index()


def thirds(forecast):
    order = forecast.rank(method="first", ascending=False)
    return np.select(
        [order <= N_LABELED, order > len(order) - N_LABELED],
        ["Overweight", "Underweight"],
        "Neutral",
    )


# --- History and cross-metro correlation -------------------------------------


def build_history(zori, jobs, permits_file, permits):
    """Monthly series for the charts. The US rows have rent only."""
    average = five_year_average(permits).stack().rename("permits_5y_average").reset_index()
    history = (
        zori[["metro", "month", "rent", "yoy_pct"]]
        .rename(columns={"yoy_pct": "rent_yoy_pct"})
        .merge(
            jobs[["metro", "month", "yoy_pct"]].rename(columns={"yoy_pct": "jobs_yoy_pct"}),
            on=["metro", "month"], how="outer", validate="one_to_one",
        )
        .merge(
            permits_file[["metro", "month", "permits_per_1000_jobs", "old_boundaries"]],
            on=["metro", "month"], how="outer", validate="one_to_one",
        )
        .merge(average, on=["metro", "month"], how="left", validate="one_to_one")
    )  # fmt: skip
    return history.sort_values(["metro", "month"], ignore_index=True)


def cross_metro_correlations(panel):
    """Rank correlation with rent growth across metros, in the latest month."""
    latest = panel[panel["month"] == panel["month"].max()]
    return {
        column: round(latest["rent_yoy_pct"].corr(latest[column], method="spearman"), 2)
        for column in ["jobs_yoy_pct", "permits_per_1000_jobs_lag24"]
    }


def main():
    panel = read("panel.csv")
    zori = read("zori_long.csv")
    jobs = read("bls_jobs_long.csv")
    permits_file = read("permits_long.csv")
    permits = by_metro(permits_file, "permits_per_1000_jobs")

    data, features = build_features(panel, permits)
    if data["month"].max() != panel["month"].max():
        sys.exit("Error: the latest month is missing a feature, so it can't be forecast.")
    forecasts = build_forecasts(data, features, permits)
    backtest = run_backtest(data, features)
    history = build_history(zori, jobs, permits_file, permits)

    as_of = data["month"].max()
    us = zori[(zori["metro"] == US) & (zori["month"] == as_of)]
    info = {
        "as_of": str(as_of),
        "permits_as_of": str(permits.index.max()),
        "forecast_for": str(as_of + HORIZON),
        "us_rent_yoy_pct": round(us["yoy_pct"].item(), 3),
        "rank_correlation_with_rent_growth": cross_metro_correlations(panel),
    }

    APP_DIR.mkdir(exist_ok=True)
    for name, table in [("forecasts", forecasts), ("history", history), ("backtest", backtest)]:
        path = APP_DIR / f"{name}.csv"
        # Keep extra decimals in the tables the app rounds for display, so they aren't rounded twice.
        decimals = 3 if name == "history" else 8
        table.to_csv(path, index=False, float_format=f"%.{decimals}f")
        print(f"Saved {len(table):,} rows to {path} ({path.stat().st_size / 1024:,.0f} KB)")
    (APP_DIR / "info.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"Data through {as_of} (permits through {permits.index.max()})")


if __name__ == "__main__":
    main()
