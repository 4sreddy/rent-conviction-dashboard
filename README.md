# Rent Conviction Dashboard

This project asks what drives rent growth in the 50 largest US metros. It combines monthly rents, jobs, building permits and national economic data into one table, then tests whether job growth or new apartment supply helps explain where rents rise faster or slower. A Streamlit dashboard shows the results, including 12-month rent growth forecasts for each metro.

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

## Key findings so far

Based on data through November 2026. These are correlations, not proof of cause and effect.

- **Supply: not proven either way.** Metros that permit more apartments tend to have slower rent growth, but much of that seems to reflect lasting differences between metros. When each metro is compared with its own history, the main test finds no significant effect 12 to 30 months after permits rise. Some other setups suggest a modest slowdown, but the result depends on the method.
- **Job growth: matters within a metro, but doesn't explain differences between metros.** When a metro's job growth is 1 percentage point higher than usual, its rent growth is about 0.7 points higher in the same month. Across metros, though, the link in November 2026 is weak and slightly negative: Austin, Dallas, Las Vegas, Orlando and Salt Lake City are in the top 10 for job growth but the bottom 10 for rent growth.
- **Reverse causality: permits seem to follow rents.** As a placebo test, we checked whether rent growth is linked to permits issued 12 and 24 months *later*, which can't have added supply yet. It is, strongly and positively: rent growth is about 1.2 points higher when later permits are double the metro's normal. The likely reason is that developers build where rents are already rising, which makes any effect of supply on rents harder to isolate.

The full tests are in [`02_permits_lag.ipynb`](notebooks/02_permits_lag.ipynb) and [`03_supply_within_metro.ipynb`](notebooks/03_supply_within_metro.ipynb).

## Data attribution

Rent data is from [Zillow](https://www.zillow.com/research/data/) (Zillow Observed Rent Index, ZORI). Jobs data is from the [U.S. Bureau of Labor Statistics](https://www.bls.gov/sae/), and building permits are from the [U.S. Census Bureau](https://www.census.gov/construction/bps/). The Treasury yield, unemployment rate and CPI come from [FRED](https://fred.stlouisfed.org/), Federal Reserve Bank of St. Louis. Growth rates, forecasts and labels are this project's own calculations.

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.
