# Rent Conviction Dashboard

This project asks what drives rent growth in the 50 largest US metros. It combines monthly rents, jobs, building permits and national economic data into one table, then tests whether job growth or new apartment supply helps explain where rents rise faster or slower. So far it contains the data pipeline and the analysis notebooks; the dashboard itself isn't built yet.

## Data sources

| Source | What we use | Starts |
|---|---|---|
| [FRED](https://fred.stlouisfed.org/) | 10-year Treasury yield, US unemployment rate, CPI | 2015 |
| [Zillow ZORI](https://www.zillow.com/research/data/) | Typical monthly rent by metro | 2015 |
| [BLS](https://www.bls.gov/sae/) | Total nonfarm jobs by metro | 2008 |
| [Census Building Permits Survey](https://www.census.gov/construction/bps/) | New housing units permitted by metro, mainly buildings with 5+ units | 2008 |

See [DATA_NOTES.md](DATA_NOTES.md) for column definitions, data quirks and limitations.

## Run the pipeline

You need [uv](https://docs.astral.sh/uv/) and two free API keys, from [FRED](https://fred.stlouisfed.org/docs/api/api_key.html) and [BLS](https://data.bls.gov/registrationEngine/).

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
   ```

The result is `data/panel.csv`, with one row per metro per month. The notebooks in `notebooks/` use it. Files in `data/` are not committed to git.

## Key findings so far

Based on data through November 2026. These are correlations, not proof of cause and effect.

- **Supply: not proven either way.** Metros that permit more apartments tend to have slower rent growth, but much of that seems to reflect lasting differences between metros. When each metro is compared with its own history, the main test finds no significant effect 12 to 30 months after permits rise. Some other setups suggest a modest slowdown, but the result depends on the method.
- **Job growth: matters within a metro, but doesn't explain differences between metros.** When a metro's job growth is 1 percentage point higher than usual, its rent growth is about 0.7 points higher in the same month. Across metros, though, the link in November 2026 is weak and slightly negative: Austin, Dallas, Las Vegas, Orlando and Salt Lake City are in the top 10 for job growth but the bottom 10 for rent growth.
- **Reverse causality: permits seem to follow rents.** As a placebo test, we checked whether rent growth is linked to permits issued 12 and 24 months *later*, which can't have added supply yet. It is, strongly and positively: rent growth is about 1.2 points higher when later permits are double the metro's normal. The likely reason is that developers build where rents are already rising, which makes any effect of supply on rents harder to isolate.

The full tests are in [`02_permits_lag.ipynb`](notebooks/02_permits_lag.ipynb) and [`03_supply_within_metro.ipynb`](notebooks/03_supply_within_metro.ipynb).
