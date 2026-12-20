# Rent Conviction Dashboard

**[Open the live dashboard →](https://rent-conviction.streamlit.app)**

[![Market Conviction page, ranking US metros by forecast rent growth with an overweight, neutral or underweight label](docs/market_conviction.png)](https://rent-conviction.streamlit.app)

This project asks what drives rent growth in the 50 largest US metros. It combines monthly rents, jobs, building permits and national economic data into one table, then tests whether job growth or new apartment supply helps explain where rents rise faster or slower. A Streamlit dashboard shows the results, including 12-month rent growth forecasts for each metro.

## Key findings so far

Based on data through November 2026. These are correlations, not proof of cause and effect.

- **Supply: not proven either way.** Metros that permit more apartments tend to have slower rent growth, but much of that seems to reflect lasting differences between metros. When each metro is compared with its own history, the main test finds no significant effect 12 to 30 months after permits rise. Some other setups suggest a modest slowdown, but the result depends on the method.
- **Job growth: matters within a metro, but doesn't explain differences between metros.** When a metro's job growth is 1 percentage point higher than usual, its rent growth is about 0.7 points higher in the same month. Across metros, though, the link in November 2026 is weak and slightly negative: Austin, Dallas, Las Vegas, Orlando and Salt Lake City are in the top 10 for job growth but the bottom 10 for rent growth.
- **Reverse causality: permits seem to follow rents.** As a placebo test, we checked whether rent growth is linked to permits issued 12 and 24 months *later*, which can't have added supply yet. It is, strongly and positively: rent growth is about 1.2 points higher when later permits are double the metro's normal. The likely reason is that developers build where rents are already rising, which makes any effect of supply on rents harder to isolate.

The full tests are in [`02_permits_lag.ipynb`](notebooks/02_permits_lag.ipynb) and [`03_supply_within_metro.ipynb`](notebooks/03_supply_within_metro.ipynb).

## Modeling results

We forecast each metro's rent growth 12 months ahead and tested three models on forecasts made in 2019 to 2025. Each model learned only from outcomes already published before the test year began.

| Model | Rank correlation (higher is better) | Average error, in points (lower is better) | Average error without 2022 |
|---|---|---|---|
| **Naive:** today's rent growth continues | **0.49** | 3.85 | **3.23** |
| **Ridge regression** | 0.18 | 4.81 | 4.26 |
| **Gradient boosting** | 0.43 | **3.17** | 3.24 |

**Why the labels use naive:** they depend on putting metros in the right order, and naive does that best. Its overall lead over gradient boosting is small, but it was much better in 2024 and 2025 (0.80 and 0.85, against 0.41 and 0.62). Gradient boosting's lower error comes entirely from 2022.

**Main weakness:** every model missed big national turns, such as the 2021 boom. With only seven test years, treat the results as a guide, not a guarantee.

Details are in [`04_model.ipynb`](notebooks/04_model.ipynb).

## What I'd do next

- **Add building completions by metro.** Permits only show what might be built. Completions show when new homes actually arrive, which would allow a stronger test of supply.
- **Find rent data from before 2015.** Zillow's index starts in 2015, so the models have seen only one boom and slowdown. A longer history would add more turning points to learn from.
- **Use real-time data vintages.** The backtest uses today's revised figures. Using the numbers as first published would show how the forecasts would really have performed.

## Data sources

| Source | What we use | Starts |
|---|---|---|
| [FRED](https://fred.stlouisfed.org/) | 10-year Treasury yield, US unemployment rate, CPI | 2015 |
| [Zillow ZORI](https://www.zillow.com/research/data/) | Typical monthly rent by metro | 2015 |
| [BLS](https://www.bls.gov/sae/) | Total nonfarm jobs by metro | 2008 |
| [Census Building Permits Survey](https://www.census.gov/construction/bps/) | New housing units permitted by metro, mainly buildings with 5+ units | 2008 |

See [DATA_NOTES.md](DATA_NOTES.md) for column definitions, data quirks and limitations.

## Run the dashboard

You need [uv](https://docs.astral.sh/uv/). The dashboard reads the files in `app_data/`, which are committed to git, so it needs no API keys or data downloads.

```bash
uv run streamlit run app.py
```

It opens at http://localhost:8501. Press Ctrl+C in the terminal to stop it.

## Deploy to Streamlit Community Cloud

1. Push the repo to GitHub.
2. At [share.streamlit.io](https://share.streamlit.io), create an app from the repo and set the main file path to `deploy/streamlit_app.py`.
3. Under **Advanced settings**, choose Python 3.12. No secrets are needed.

`deploy/streamlit_app.py` only runs `app.py`. It exists because Community Cloud picks `uv.lock` over `requirements.txt` in the same folder, which would also install the notebook libraries. If you upgrade Streamlit, pandas or Altair, update `deploy/requirements.txt` to match `uv.lock`.

## Run the pipeline

You only need this to update the data.

You need two free API keys, from [FRED](https://fred.stlouisfed.org/docs/api/api_key.html) and [BLS](https://data.bls.gov/registrationEngine/).

1. Create a `.env` file in the project root:

   ```
   FRED_API_KEY=your_key
   BLS_API_KEY=your_key
   ```

2. Download the metro rent file (`Metro_zori_uc_sfrcondomfr_sm_month.csv`) from [Zillow Research](https://www.zillow.com/research/data/) and save it as `data/zori_metro.csv`. Create the `data/` folder if it doesn't exist.

3. Run the scripts in this order, since later ones use earlier output:

   ```bash
   uv run python fred_pull.py
   uv run python zillow_pull.py
   uv run python bls_pull.py
   uv run python permits_pull.py
   uv run python build_panel.py
   uv run python build_app_data.py
   ```

`build_panel.py` creates `data/panel.csv`, with one row per metro per month, which the notebooks in `notebooks/` use. `build_app_data.py` then creates the small files in `app_data/` for the dashboard. Restart the dashboard to see new data, and commit `app_data/` so a deployed copy gets it too. Files in `data/` are not committed.

## Data attribution

Rent data is from [Zillow](https://www.zillow.com/research/data/) (Zillow Observed Rent Index, ZORI). Jobs data is from the [U.S. Bureau of Labor Statistics](https://www.bls.gov/sae/), and building permits are from the [U.S. Census Bureau](https://www.census.gov/construction/bps/). The Treasury yield, unemployment rate and CPI come from [FRED](https://fred.stlouisfed.org/), Federal Reserve Bank of St. Louis. Growth rates, forecasts and labels are this project's own calculations.

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.
