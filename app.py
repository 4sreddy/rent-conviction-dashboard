"""Rent Conviction Dashboard. Run with: uv run streamlit run app.py

Reads only the files in app_data/, which build_app_data.py creates.
"""

import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

APP_DIR = Path(__file__).resolve().parent / "app_data"
US = "United States"

BLUE, RED, GRAY = "#257de0", "#ec4647", "#a3a3a3"
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
LABELS = {"Overweight": BLUE, "Neutral": GRAY, "Underweight": RED}
ICONS = {"Overweight": "▲", "Neutral": "●", "Underweight": "▼"}


# --- Data --------------------------------------------------------------------


@st.cache_data
def load():
    forecasts = pd.read_csv(APP_DIR / "forecasts.csv")
    history = pd.read_csv(APP_DIR / "history.csv", parse_dates=["month"])
    backtest = pd.read_csv(APP_DIR / "backtest.csv")
    info = json.loads((APP_DIR / "info.json").read_text())
    return forecasts, history, backtest, info


def month_name(month):
    return pd.Timestamp(month).strftime("%B %Y")


# --- Shared pieces -----------------------------------------------------------


def header(title, subtitle, info):
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.title(title)
    left.markdown(subtitle)
    with right.container(border=True):
        st.metric("Data as of", month_name(info["as_of"]))
        st.caption(f"Permits: {month_name(info['permits_as_of'])}")


def style(chart):
    return (
        chart.configure_view(strokeWidth=0)
        .configure_axis(
            gridColor=GRID, domainColor=AXIS, tickColor=AXIS, labelColor=MUTED,
            titleColor=MUTED, titleFontWeight="normal", labelFontSize=12, titleFontSize=12,
        )
        .configure_legend(labelColor=INK, labelFontSize=12, title=None, orient="top")
    )  # fmt: skip


def line_chart(data, colors, unit, value_format, zero_line=True):
    """Lines by month, with a crosshair and one tooltip listing every series.

    data has a month column and one column per series. colors maps series to color.
    """
    series = list(colors)
    data = data[["month"] + series].dropna(how="all", subset=series)
    long = data.melt("month", var_name="series", value_name="value").dropna()
    x = alt.X("month:T", title=None, axis=alt.Axis(grid=False, format="%Y", tickCount="year", labelOverlap=True))
    y = alt.Y("value:Q", title=unit, scale=alt.Scale(zero=zero_line))
    color = alt.Color(
        "series:N",
        scale=alt.Scale(domain=series, range=list(colors.values())),
        legend=alt.Legend(symbolType="stroke", symbolStrokeWidth=3) if len(series) > 1 else None,
    )
    lines = alt.Chart(long).mark_line(strokeWidth=2).encode(x=x, y=y, color=color)

    hover = alt.selection_point(
        fields=["month"], nearest=True, on="pointerover", clear="pointerout", empty=False
    )
    # Vega reads dots and brackets in field names as paths, so use plain names.
    plain = {name: f"s{i}" for i, name in enumerate(series)}
    tooltip = [alt.Tooltip("month:T", title="Month", format="%B %Y")] + [
        alt.Tooltip(f"{plain[name]}:Q", title=name, format=value_format) for name in series
    ]
    rule = (
        alt.Chart(data.rename(columns=plain))
        .mark_rule(color=MUTED, strokeWidth=1)
        .encode(x=x, opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=tooltip)
        .add_params(hover)
    )
    dots = lines.mark_circle(size=70, opacity=1).transform_filter(hover)
    layers = [lines, rule, dots]
    if zero_line:
        layers.insert(0, alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=AXIS).encode(y="y:Q"))
    st.altair_chart(style(alt.layer(*layers).properties(height=300)), width="stretch")


def footer():
    st.divider()
    st.caption(
        "**Data:** rents from [Zillow](https://www.zillow.com/research/data/) (Zillow Observed Rent Index, "
        "ZORI), jobs from the [U.S. Bureau of Labor Statistics](https://www.bls.gov/sae/), building permits "
        "from the [U.S. Census Bureau](https://www.census.gov/construction/bps/), and Treasury yields and "
        "inflation from [FRED](https://fred.stlouisfed.org/), Federal Reserve Bank of St. Louis. Growth "
        "rates, forecasts and labels are this project's own calculations. This product uses the FRED® API "
        "but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
    )


# --- Page 1: Market conviction -----------------------------------------------


def conviction_page():
    forecasts, _, _, info = load()
    header(
        "Market conviction",
        f"The 50 largest US metros, ranked by expected rent growth for the year to "
        f"**{month_name(info['forecast_for'])}**.",
        info,
    )

    agree = (forecasts["label"] == forecasts["boosting_label"]).sum()
    tiles = st.columns(4)
    tiles[0].metric("US rent growth, YoY", f"{info['us_rent_yoy_pct']:.1f}%")
    tiles[1].metric("Median metro", f"{forecasts['rent_yoy_pct'].median():.1f}%")
    tiles[2].metric("Top-ranked metro", forecasts.iloc[0]["metro"])
    tiles[3].metric("Both models give the same label", f"{agree} of {len(forecasts)}")

    st.info(
        "Labels are relative: **overweight** is the top third for expected rent growth and "
        "**underweight** is the bottom third. They use the naive forecast, which assumes today's "
        "rent growth continues, because it ranked metros best in the backtest. They don't "
        "consider prices, yields or risk, and they aren't investment advice."
    )

    chosen = st.pills(
        "Show", list(LABELS), selection_mode="multi", default=list(LABELS),
        format_func=lambda label: f"{ICONS[label]} {label}",
    )  # fmt: skip
    shown = forecasts[forecasts["label"].isin(chosen)]
    if shown.empty:
        st.write("Choose at least one label to see metros.")
        return

    st.subheader("Ranked metros")
    conviction_table(shown)
    st.caption(
        "The naive forecast equals current rent growth by design. Rent and job growth are "
        "year over year. Permits are units in buildings with 5 or more units over the past 12 "
        "months, per 1,000 jobs. The latest jobs figures are preliminary."
    )

    st.subheader("Naive 12-month rent growth forecast")
    conviction_chart(shown)


def conviction_table(shown):
    table = shown[
        ["rank", "metro", "label", "rent_yoy_pct", "naive_forecast_pct", "boosting_forecast_pct",
         "boosting_label", "jobs_yoy_pct", "permits_per_1000_jobs"]
    ].copy()  # fmt: skip
    for column in ["label", "boosting_label"]:
        table[column] = table[column].map(lambda label: f"{ICONS[label]} {label}")

    def label_color(text):
        color = {"Overweight": "#1b64be", "Underweight": "#b92f30"}.get(text.split()[-1], MUTED)
        return f"color: {color}; font-weight: 600"

    percent = st.column_config.NumberColumn
    st.dataframe(
        table.style.map(label_color, subset=["label", "boosting_label"]),
        hide_index=True,
        width="stretch",
        height=560,
        column_config={
            "rank": st.column_config.NumberColumn("Rank", width="small", pinned=True),
            "metro": st.column_config.TextColumn("Metro", pinned=True),
            "label": "Label",
            "rent_yoy_pct": percent("Rent YoY", format="%.1f%%"),
            "naive_forecast_pct": percent("Naive forecast", format="%.1f%%"),
            "boosting_forecast_pct": percent("Boosting forecast", format="%.1f%%"),
            "boosting_label": st.column_config.TextColumn(
                "Boosting label", help="The label if metros were ranked by gradient boosting instead."
            ),
            "jobs_yoy_pct": percent("Job growth", format="%.1f%%"),
            "permits_per_1000_jobs": percent("Permits / 1,000 jobs", format="%.1f"),
        },
    )


def conviction_chart(shown):
    bars = (
        alt.Chart(shown)
        .mark_bar(cornerRadiusEnd=4, height=12)
        .encode(
            x=alt.X("naive_forecast_pct:Q", title="Forecast rent growth (%)",
                    axis=alt.Axis(orient="top", tickCount=7)),
            y=alt.Y("metro:N", sort=None, title=None,
                    axis=alt.Axis(labelLimit=200, labelOverlap=False, ticks=False, labelColor=INK)),
            color=alt.Color("label:N", scale=alt.Scale(domain=list(LABELS), range=list(LABELS.values()))),
            tooltip=[
                alt.Tooltip("metro:N", title="Metro"),
                alt.Tooltip("label:N", title="Label"),
                alt.Tooltip("naive_forecast_pct:Q", title="Naive forecast (%)", format=".1f"),
                alt.Tooltip("boosting_forecast_pct:Q", title="Boosting forecast (%)", format=".1f"),
            ],
        )
        .properties(height=alt.Step(20))
    )  # fmt: skip
    st.altair_chart(style(bars), width="stretch")


# --- Page 2: Metro deep dive -------------------------------------------------


def metro_page():
    forecasts, history, _, info = load()
    header("Metro deep dive", "One metro's rents, jobs and permits over time.", info)

    metro = st.selectbox("Metro", sorted(forecasts["metro"]))
    now = forecasts.set_index("metro").loc[metro]
    data = history[history["metro"] == metro]
    us = history.loc[history["metro"] == US, ["month", "rent_yoy_pct"]]

    tiles = st.columns(5)
    tiles[0].metric("Label", f"{ICONS[now['label']]} {now['label']}")
    tiles[0].caption(f"Rank {now['rank']} of {len(forecasts)}")
    tiles[1].metric("Typical rent", f"${now['rent']:,.0f}")
    tiles[2].metric("Rent growth, YoY", f"{now['rent_yoy_pct']:.1f}%")
    tiles[2].caption(f"{now['rent_yoy_pct'] - info['us_rent_yoy_pct']:+.1f} points vs. US")
    tiles[3].metric("Boosting forecast", f"{now['boosting_forecast_pct']:.1f}%")
    tiles[3].caption(f"Year to {month_name(info['forecast_for'])}")
    tiles[4].metric("Job growth, YoY", f"{now['jobs_yoy_pct']:.1f}%")

    st.subheader("Rent growth vs. the US")
    rent = data[["month", "rent_yoy_pct"]].merge(us, on="month", suffixes=("", "_us"))
    rent = rent.rename(columns={"rent_yoy_pct": metro, "rent_yoy_pct_us": US})
    line_chart(rent, {metro: BLUE, US: GRAY}, "Rent growth, YoY (%)", ".1f")

    st.subheader("Job growth")
    jobs = data.rename(columns={"jobs_yoy_pct": "Job growth (%)"})
    line_chart(jobs, {"Job growth (%)": BLUE}, "Job growth, YoY (%)", ".1f")

    st.subheader("Apartment permits vs. the metro's own history")
    st.markdown(permits_sentence(metro, now, info))
    permits = data.rename(
        columns={"permits_per_1000_jobs": "Permits per 1,000 jobs", "permits_5y_average": "5-year average"}
    )
    line_chart(
        permits, {"Permits per 1,000 jobs": BLUE, "5-year average": GRAY},
        "Units per 1,000 jobs, past 12 months", ".2f",
    )  # fmt: skip
    note = "Units in buildings with 5 or more units. The 5-year average needs five years of permits, so it starts in December 2012."
    if data["old_boundaries"].eq(True).any():
        note += " This metro's boundaries changed during the period, so earlier figures are approximate."
    st.caption(note)


def permits_sentence(metro, now, info):
    current, average = now["permits_per_1000_jobs"], now["permits_5y_average"]
    gap = current / average - 1
    if abs(gap) < 0.05:
        comparison = "about the same as"
    else:
        comparison = f"{abs(gap):.0%} {'above' if gap > 0 else 'below'}"
    return (
        f"In the 12 months to {month_name(info['permits_as_of'])}, {metro} permitted **{current:.1f} "
        f"units per 1,000 jobs**, {comparison} its 5-year average of {average:.1f}."
    )


# --- Page 3: Methodology and findings ----------------------------------------


def methodology_page():
    _, _, backtest, info = load()
    header("Methodology & findings", "Where the numbers come from, and how far to trust them.", info)
    st.caption(
        "The written findings describe data through November 2026. The backtest table updates with the data."
    )

    st.header("Data sources")
    st.markdown(
        """
| Source | What we use | Starts |
|---|---|---|
| [Zillow ZORI](https://www.zillow.com/research/data/) | Typical monthly rent by metro | 2015 |
| [BLS](https://www.bls.gov/sae/) | Total nonfarm jobs by metro | 2008 |
| [Census Building Permits Survey](https://www.census.gov/construction/bps/) | New units permitted in buildings with 5+ units | 2008 |
| [FRED](https://fred.stlouisfed.org/) | 10-year Treasury yield and inflation (CPI) | 2015 |
"""
    )

    st.header("Can rent growth be forecast?")
    st.markdown(
        """
We compared three ways to forecast each metro's rent growth 12 months ahead:

- **Naive:** today's rent growth continues.
- **Ridge regression:** a simple linear model.
- **Gradient boosting:** a more flexible model built from many small decision trees.

The two trained models use rent growth now and 6 and 12 months ago, job growth, permits (also compared
with the metro's own 5-year average), rent level, the Treasury yield and inflation. For each test year, they learned only from forecasts whose outcome was
already published before that year began.
"""
    )
    backtest_tables(backtest)
    st.markdown(
        """
- **Naive ranks metros best overall,** so the labels use it. Its lead over gradient boosting is small overall but large in 2024 and 2025.
- **Gradient boosting has the smallest average error, but only because of 2022.** Without that year, it ties with naive.
- **Every model missed the big national turns.** All three forecast too little growth in 2020 and 2021, and naive and ridge missed the 2022 slowdown.
- **Two other ideas didn't rank metros better:** forecasting growth relative to the US, and averaging naive with gradient boosting.
"""
    )

    st.header("Does new supply slow rents?")
    st.markdown("**Not proven either way.** We looked at it three ways.")
    supply = info["rank_correlation_with_rent_growth"]["permits_per_1000_jobs_lag24"]
    columns = st.columns(3)
    with columns[0].container(border=True, height="stretch"):
        st.metric("Across metros", f"{supply:+.2f}")
        st.caption("Rank correlation between permits 24 months earlier and rent growth now")
        st.markdown(
            "Metros that build more have slower rent growth. But much of this reflects lasting "
            "differences between metros, and the link has been consistently negative only since 2023."
        )
    with columns[1].container(border=True, height="stretch"):
        st.metric("Within a metro", "-0.2 points")
        st.caption("Rent growth 18 months after permits reach double normal (95% range -0.7 to +0.2)")
        st.markdown(
            "Compared with its own history, a metro shows no significant slowdown 12 to 30 months after "
            "permits rise. Some other setups suggest a modest one, but it depends on the method."
        )
    with columns[2].container(border=True, height="stretch"):
        st.metric("Placebo: future permits", "+1.2 points")
        st.caption("Rent growth when permits 12 and 24 months later are double normal (p < 0.001)")
        st.markdown(
            "Future permits can't affect today's rents, yet the two are strongly linked. Developers "
            "seem to build where rents are already rising, which makes a supply effect hard to isolate."
        )

    st.header("What about jobs?")
    jobs = info["rank_correlation_with_rent_growth"]["jobs_yoy_pct"]
    st.markdown(
        f"When a metro's job growth is 1 point higher than usual, its rent growth is about 0.7 points "
        f"higher in the same month. But across metros, the link is weak and slightly negative (rank "
        f"correlation {jobs:+.2f}), and job growth added almost nothing to the 12-month forecasts."
    )

    st.header("Limitations")
    st.markdown(
        """
- **These are correlations, not proof of cause and effect.**
- **The forecasts work best in calm markets** and fail at turning points, when a forecast matters most.
- **The sample is small:** seven test years, and the pandemic dominates three of them.
- **The backtest uses today's revised data,** not the figures published at the time. Real-time results would probably have been a little worse.
- **Permits aren't completed buildings.** Some are never built, and construction times vary.
- **Metro boundaries changed over time,** so some older permit figures cover a slightly different area, and rent and jobs may too.
- **Labels cover rent growth only,** not prices, yields, costs or risk.
"""
    )


def backtest_tables(backtest):
    models = ["Naive", "Ridge", "Gradient boosting"]
    left, right = st.columns(2)
    for column, metric, title, best in [
        (left, "Rank correlation", "Rank correlation (higher is better)", "max"),
        (right, "MAE", "Average error, in points (lower is better)", "min"),
    ]:
        table = backtest[backtest["metric"] == metric].set_index("period")[models]
        table.index.name = "Forecasts made in"
        styled = table.style.format("{:.2f}")
        # Compare the rounded values, so a tie is shown as a tie.
        rounded = table.round(2)
        winner = rounded.eq(rounded.agg(best, axis=1), axis=0)
        styled = styled.apply(
            lambda _, w=winner: w.replace({True: "font-weight: 700; background-color: #e5f0fc", False: ""}),
            axis=None,
        )
        column.markdown(f"**{title}**")
        column.table(styled)
    st.caption(
        "Best in each row is shaded. Rank correlation measures how well a model ordered the metros: "
        "1 is perfect and 0 is no better than chance."
    )


# --- App ---------------------------------------------------------------------

st.set_page_config(page_title="Rent Conviction Dashboard", page_icon="🏙️", layout="wide")

if not (APP_DIR / "info.json").exists():
    st.error("app_data/ is missing. Run `uv run python build_app_data.py` first.")
    st.stop()

st.navigation(
    [
        st.Page(conviction_page, title="Market conviction", url_path="conviction", default=True),
        st.Page(metro_page, title="Metro deep dive", url_path="metro"),
        st.Page(methodology_page, title="Methodology & findings", url_path="methodology"),
    ],
    position="top",
).run()

footer()
