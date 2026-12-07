from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from volvest.data import DataValidationError, load_cached_series, load_events, load_user_csv
from volvest.demo import make_demo
from volvest.events import compare_events
from volvest.metrics import compute_volatility

st.set_page_config(page_title="Volatility Estimator", layout="wide")
st.title("Volatility Estimator")
st.caption("Local research dashboard. Historical close-to-close diagnostics only; not investment advice.")

with st.sidebar:
    st.header("Data")
    source_mode = st.radio("Source", ["Synthetic demo", "Cached series", "Upload CSV"], help="The demo runs offline. Upload schema: date,close. Cached mode uses an existing download.")
    decay = st.slider("EWMA decay λ", min_value=0.80, max_value=0.99, value=0.94, step=0.01)
    metric = st.selectbox(
        "Metric",
        ["rolling_20", "rolling_60", "rolling_120", "ewma_retrospective", "ewma_forecast"],
        format_func=lambda name: {
            "rolling_20": "Rolling 20 (retrospective trailing)",
            "rolling_60": "Rolling 60 (retrospective trailing)",
            "rolling_120": "Rolling 120 (retrospective trailing)",
            "ewma_retrospective": "EWMA retrospective end-of-day",
            "ewma_forecast": "EWMA one-day-ahead forecast",
        }[name],
    )
    event_window = st.slider("Event window (trading-day returns each side)", 5, 30, 10)

series = None
error = None
demo_events = []
if source_mode == "Synthetic demo":
    series, demo_events = make_demo()
elif source_mode == "Cached series":
    cache_dir = ROOT / "data" / "cache"
    cached = sorted(path.stem for path in cache_dir.glob("*.csv")) if cache_dir.exists() else []
    if not cached:
        error = "No cached series files. Run a fetch command such as `python -m volvest fetch-binance --symbol BTCUSDT` while online."
    else:
        selected = st.sidebar.selectbox("Series", cached, index=cached.index("SP500") if "SP500" in cached else 0)
        try:
            series = load_cached_series(selected, cache_dir)
        except Exception as exc:
            error = str(exc)
else:
    uploaded = st.sidebar.file_uploader("CSV with date,close columns", type=["csv"])
    if uploaded is not None:
        try:
            with tempfile.NamedTemporaryFile(suffix=".csv") as handle:
                handle.write(uploaded.getvalue())
                handle.flush()
                series = load_user_csv(handle.name, symbol=Path(uploaded.name).stem.upper())
        except DataValidationError as exc:
            error = str(exc)
    else:
        error = "Upload a CSV to begin."

if error:
    st.warning(error)
    st.stop()

assert series is not None
default_annualization = 365 if "Binance" in series.source else 252
annualization = st.sidebar.number_input("Annualization days", min_value=1, max_value=366, value=default_annualization, help="Use 365 for always-open crypto markets or 252 for conventional equity trading days.")
rows = compute_volatility(series, decay=decay, annualization=annualization)
events_path = ROOT / "data" / "events.csv"
events = demo_events if series.synthetic else (load_events(events_path) if events_path.exists() else [])
comparisons, skipped = compare_events(series, events, window=event_window, annualization=annualization)

if series.synthetic:
    st.warning("Synthetic demo: prices and event are invented. This is not historical market data.")

left, middle, right = st.columns(3)
left.metric("Observations", len(series.bars))
middle.metric("First date", series.bars[0].day.isoformat())
right.metric("Last date", series.bars[-1].day.isoformat())
st.caption(f"Source: {series.source} — {series.source_url}. Retrieved: {series.retrieved_at}. Missing rows skipped: {series.skipped_missing_rows}. No prices or returns are forward-filled.")

x = [row.day for row in rows]
y = [getattr(row, metric) for row in rows]
fig = go.Figure()
fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name=metric.replace("_", " ")))
for event in events:
    if series.bars[0].day <= event.day <= series.bars[-1].day:
        fig.add_vline(x=event.day.isoformat(), line_width=1, line_dash="dot", line_color="gray")
fig.update_layout(
    title=f"Annualized close-to-close volatility ({annualization}-day convention)",
    xaxis_title="Date",
    yaxis_title="Annualized volatility",
    hovermode="x unified",
    height=460,
)
st.plotly_chart(fig, width="stretch")
if metric == "ewma_forecast":
    st.info("EWMA forecast is the prior end-of-day variance before that day's return is incorporated; it does not use the return being forecast.")
else:
    st.info("The selected measure is retrospective: it uses returns through the displayed date only, never future returns.")

price_fig = go.Figure(go.Scatter(x=[bar.day.isoformat() for bar in series.bars], y=[bar.close for bar in series.bars], mode="lines", name="close"))
price_fig.update_layout(title="Validated close series", xaxis_title="Date", yaxis_title="Close", height=300)
st.plotly_chart(price_fig, width="stretch")

st.subheader("Equal pre/post event windows")
if comparisons:
    table = [
        {
            "event": item.event_name,
            "category": item.category,
            "date": item.event_date,
            "pre window": f"{item.pre_start} → {item.pre_end}",
            "post window": f"{item.post_start} → {item.post_end}",
            "pre vol": item.pre_volatility,
            "post vol": item.post_volatility,
            "post/pre": item.volatility_ratio,
        }
        for item in comparisons
    ]
    st.dataframe(table, width="stretch", hide_index=True)
else:
    st.info("No events have enough price history in the selected series.")
if skipped:
    with st.expander("Skipped events"):
        st.write(skipped)

csv_header = "date,close,log_return,rolling_20_annualized,rolling_60_annualized,rolling_120_annualized,ewma_retrospective_annualized,ewma_forecast_annualized\n"
csv_lines = [csv_header]
for row in rows:
    csv_lines.append(
        ",".join(
            [
                row.day,
                f"{row.close:.10g}",
                "" if row.log_return is None else f"{row.log_return:.12g}",
                "" if row.rolling_20 is None else f"{row.rolling_20:.12g}",
                "" if row.rolling_60 is None else f"{row.rolling_60:.12g}",
                "" if row.rolling_120 is None else f"{row.rolling_120:.12g}",
                "" if row.ewma_retrospective is None else f"{row.ewma_retrospective:.12g}",
                "" if row.ewma_forecast is None else f"{row.ewma_forecast:.12g}",
            ]
        )
        + "\n"
    )
st.download_button("Export volatility metrics CSV", "".join(csv_lines), file_name=f"{series.symbol.lower()}_volatility_metrics.csv", mime="text/csv")

st.caption("Daily closes are proxies for daily volatility, not intraday realized volatility. Event windows are close-to-close comparisons and cannot isolate intraday announcement timing.")
