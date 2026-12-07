# Volatility Estimator

Downloaded market-data snapshots and generated reports stay in the local checkout and are not included in Git. Fetch the sources yourself or use your own authorized CSVs; the data-source terms below still apply.

A local-only Python research app for same-asset historical volatility of close-to-close log returns. It provides:

- a CLI that downloads/caches documented public data, validates CSV input, computes rolling and EWMA volatility, exports CSV files, and writes a Markdown report;
- a local Streamlit/Plotly dashboard with metric selection, event overlays, equal pre/post event-window comparison, CSV upload, and CSV export;
- unit tests and an end-to-end real-data smoke check.

This is historical research software only. It has no trading, brokerage, live-order, credential, cloud, or paid-API functionality and does not provide investment advice.

## Try it from a fresh clone

From the checkout, use Python 3.11 or later:

```bash
python3 -m volvest demo
python3 -m unittest discover -s tests -v
```

The CLI demo uses only the Python standard library. It needs neither a market-data download nor a network connection. It writes `reports/synthetic-demo/REPORT.md` and CSVs for 180 invented weekdays plus an invented volatility-shift event. Nothing in that report describes an actual asset or event.

For the dashboard, install the dependencies under [Install](#install), then run `streamlit run dashboard/app.py`. **Synthetic demo** opens by default and needs no credentials, network request, or cache after installation. **Cached series** and **Upload CSV** let you switch to real data.

## Verified data source and terms

The optional real-data walkthrough uses **BTCUSDT spot daily closes**, downloaded from Binance's documented public market-data archive:

- Dataset index: <https://data.binance.vision/>
- Public-data documentation: <https://github.com/binance/binance-public-data>
- Dataset terms: <https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md>
- Monthly file pattern: `https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-YYYY-MM.zip`

Access check performed in this project on 2026-12-07 UTC: the dataset index, documentation, and terms URLs returned HTTP 200; monthly BTCUSDT archives for 2022-01 through 2024-12 downloaded successfully. The terms should be reviewed before redistribution or commercial use. This project uses the data only for local, non-production research.

Downloading the example creates `data/cache/BTCUSDT.csv` and its `BTCUSDT.meta.json` provenance file. It contains 1,096 real daily observations from 2022-01-01 through 2024-12-31 and was retrieved at 2026-12-07T04:40:03Z. The close is the UTC daily close from column 5 of the public spot kline files.

A FRED graph-CSV loader is also included (`python -m volvest fetch --series SP500`) because FRED documents that public CSV endpoint. In this run, direct FRED downloads from the local network did not complete, so FRED is not the verified example and no FRED measurement is claimed.

## Event sources

Curated events live in [data/events.csv](data/events.csv):

- 2022-06-15 FOMC 75 bp increase: <https://www.federalreserve.gov/newsevents/pressreleases/monetary20220615a.htm>
- 2024-06-12 May 2024 CPI release: <https://www.bls.gov/news.release/archives/cpi_06122024.htm>
- 2024-09-18 FOMC 50 bp decrease: <https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm>
- 2024-12-11 November 2024 CPI release: <https://www.bls.gov/news.release/archives/cpi_12112024.htm>

The Federal Reserve links returned HTTP 200 in an access check. BLS archive links are cited rather than programmatically downloaded; direct automated curl access from this machine returned BLS bot-protection HTTP 403, while the dated pages were confirmed through public search results. Event dates and links are curated metadata, not fetched event data.

## Method and conventions

For observed closes `P_t`, the return is:

```text
r_t = ln(P_t / P_{t-1})
```

- Rolling 20/60/120 volatility is the sample standard deviation of exactly the trailing 20/60/120 observed returns ending at date `t`, annualized by multiplying daily variance by the selected number of observed trading days per year and taking the square root.
- The BTCUSDT example uses **365** because this crypto market trades every calendar day. For conventional equity-index data use **252**. The CLI and dashboard expose the convention rather than hiding it.
- Rolling measures are retrospective trailing measures. A value at date `t` uses returns through `t` only, never future returns.
- EWMA variance uses decay λ, default `0.94`, and is explicitly initialized as the square of the first observed return. At each subsequent date, the prior end-of-day variance is first recorded as the one-day-ahead forecast, then the current return is incorporated into the retrospective end-of-day update.
- Rows missing from the input remain absent. Source rows explicitly marked missing are omitted. No price or return is forward-filled, and calendar gaps do not create artificial zero returns.
- Duplicate dates, nonpositive closes, nonnumeric closes, bad dates, and incorrect user-CSV schema are validation errors.
- Daily closes are only a proxy for daily volatility. They are **not intraday realized volatility** and cannot isolate announcement-minute reactions.
- Event comparison uses equal windows of observed trading-day returns. The pre window ends on the last observed trading day before the event; the post window starts on the first observed trading day on or after the event. For always-open crypto markets these are UTC calendar days. For macro events this is a close-to-close approximation, not an intraday event study.

## Install

Python 3.11+ is required. The verified local environment used Python 3.13 with `uv`:

```bash
cd volatility-estimator
uv venv --python 3.13 .venv
. .venv/bin/activate
uv pip install -e .
```

Direct dependencies declared in [pyproject.toml](pyproject.toml):

- `streamlit>=1.68,<2` — local dashboard
- `plotly>=5.24,<6` — charts

The core volatility, CSV-validation, CLI, data-download, reporting, and test code otherwise uses the Python standard library.

## Run the CLI

Fetch and cache the verified real-data example (network needed only for this step):

```bash
python -m volvest fetch-binance --symbol BTCUSDT --start 2022-01 --end 2024-12 --cache-dir data/cache
```

Generate CSV exports and a Markdown report offline from the cache:

```bash
python -m volvest report \
  --input data/cache/BTCUSDT.csv \
  --series BTCUSDT \
  --annualization 365 \
  --events data/events.csv \
  --window 10 \
  --decay 0.94 \
  --outdir reports/example
```

Outputs:

- [reports/example/REPORT.md](reports/example/REPORT.md)
- [reports/example/volatility_metrics.csv](reports/example/volatility_metrics.csv)
- [reports/example/event_comparison.csv](reports/example/event_comparison.csv)
- [reports/example/validated_prices.csv](reports/example/validated_prices.csv)
- [reports/test-results.txt](reports/test-results.txt) — saved verification output
- `reports/dashboard-screenshot.png` in the original local checkout — rendered dashboard inspection capture

Optional FRED command, if the endpoint is reachable from your network:

```bash
python -m volvest fetch --series SP500 --cache-dir data/cache
python -m volvest report --input data/cache/SP500.csv --series SP500 --annualization 252 --outdir reports/sp500
```

## Run the dashboard

```bash
streamlit run dashboard/app.py
```

Open the local URL printed by Streamlit, normally `http://localhost:8501`. [`.streamlit/config.toml`](.streamlit/config.toml) uses Streamlit viewer mode so the local dashboard does not show developer deploy controls. The built-in synthetic demo works offline without a cache. For real prices, select **Cached series** after fetching. You can also upload a CSV with this exact schema:

```csv
date,close
2024-01-02,100.0
2024-01-03,101.5
```

Header names are case-insensitive. Rows are sorted by date after validation; duplicates are rejected rather than merged.

## Tests and smoke check

Unit tests:

```bash
python -m unittest discover -s tests -v
```

End-to-end real-data smoke check:

```bash
python scripts/smoke_real_data.py
```

The smoke check loads the cached real BTCUSDT data (or fetches it if absent), validates it, computes metrics, compares curated events, writes the example report, and verifies that nonempty output files exist.

## Actual verification results from this run

Commands actually run in this workspace:

```text
python -m unittest discover -s tests -v
Ran 16 tests in 0.002s
OK

python scripts/smoke_real_data.py
wrote reports/example/REPORT.md
wrote reports/example/volatility_metrics.csv
wrote reports/example/event_comparison.csv
smoke: PASS using Binance Vision public spot klines, 1096 observations through 2024-12-31
```

Dashboard verification actually performed:

- `streamlit run dashboard/app.py --server.headless true --server.address 127.0.0.1 --server.port 8931` started successfully and `http://127.0.0.1:8931/` returned the Streamlit shell with HTTP 200.
- Streamlit `AppTest` executed the dashboard with zero exceptions, three summary metrics, one event table containing four rows, a working metric selection change, and the forecast-versus-retrospective label.
- A headless Firefox/Selenium browser session loaded the same local URL, reported title `Volatility Estimator`, confirmed the deploy control was hidden, and rendered the cached 1,096-observation dashboard; the resulting capture is saved at `reports/dashboard-screenshot.png` in the original local checkout.

Latest values in the generated example report:

- BTCUSDT close on 2024-12-31: 93,576.00
- rolling 20-day annualized volatility: 42.75% (365-day convention)
- EWMA retrospective annualized volatility: 44.08% (λ = 0.94)

These are measured outputs from the generated report, not external benchmarks.

## Offline behavior and synthetic labels

- The built-in report and dashboard demo work offline from a fresh checkout. Real-data analysis works offline after a cache download or CSV import.
- If no cache exists, the fetch/smoke path reports the network failure instead of fabricating data.
- In-memory unit-test price series are explicitly marked `synthetic=True`. Reports label data as either `real historical data` or `SYNTHETIC FIXTURE` based on that flag. The optional real-data example uses BTCUSDT, while the default demo uses invented prices and a fictional event.
- No secrets, API keys, paid APIs, remote compute, deployment, publication, or trading integration are used.

## License

The code and built-in synthetic fixture are available under the [MIT License](LICENSE). External market data is not included or licensed by this repository; consult each provider’s terms.
