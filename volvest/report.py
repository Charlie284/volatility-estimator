from __future__ import annotations

from pathlib import Path

from .events import EventComparison
from .models import PriceSeries
from .metrics import TRADING_DAYS_PER_YEAR, VolatilityRow


def write_markdown_report(
    series: PriceSeries,
    rows: list[VolatilityRow],
    comparisons: list[EventComparison],
    skipped_events: list[str],
    path: str | Path,
    *,
    decay: float,
    window: int,
    annualization: int = TRADING_DAYS_PER_YEAR,
) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    latest = rows[-1]
    valid_20 = next((row.rolling_20 for row in reversed(rows) if row.rolling_20 is not None), None)
    valid_ewma = next((row.ewma_retrospective for row in reversed(rows) if row.ewma_retrospective is not None), None)
    label = "SYNTHETIC FIXTURE" if series.synthetic else "real historical data"
    lines = [
        f"# Volatility report: {series.symbol}",
        "",
        f"Data label: **{label}**.",
        f"Source: {series.source} — {series.source_url}",
        f"Retrieved: {series.retrieved_at}",
        f"Observations: {len(series.bars)} from {series.bars[0].day.isoformat()} through {series.bars[-1].day.isoformat()}.",
        f"Rows skipped because the source marked values missing: {series.skipped_missing_rows}.",
        "",
        "## Method",
        "",
        "- Same-asset close-to-close log returns: `r_t = ln(P_t / P_{t-1})`.",
        f"- Annualization uses `{annualization}` observed trading days per year: daily variance is multiplied by `{annualization}`.",
        "- Rolling 20/60/120 values are trailing sample standard deviations. Each value uses returns ending on its own date only; warm-up rows are blank.",
        f"- EWMA decay is `{decay}`. It is explicitly initialized with variance equal to the first observed squared return. The forecast column is the prior end-of-day variance before that day's return is incorporated; the retrospective column is end-of-day updated variance.",
        "- Missing source rows are omitted. No prices or returns are forward-filled, and calendar gaps do not create artificial zero returns.",
        "- Daily closes are a proxy for daily volatility. They are not intraday realized volatility and cannot separate announcement-minute price movement from the rest of the trading day.",
        "",
        "## Latest values",
        "",
        f"- Date: {latest.day}; close: {latest.close:.4f}",
        f"- Rolling 20-day annualized volatility: {format_percent(valid_20)}",
        f"- EWMA retrospective annualized volatility: {format_percent(valid_ewma)}",
        "",
        f"## Event comparisons ({window} observed trading-day returns on each side)",
        "",
        "| Event | Category | Pre window | Post window | Pre vol | Post vol | Post/pre |",
        "|---|---|---|---|---:|---:|---:|",
    ]
    for item in comparisons:
        lines.append(
            "| {name} | {category} | {pre_start}–{pre_end} | {post_start}–{post_end} | {pre:.2%} | {post:.2%} | {ratio:.2f}× |".format(
                name=item.event_name,
                category=item.category,
                pre_start=item.pre_start,
                pre_end=item.pre_end,
                post_start=item.post_start,
                post_end=item.post_end,
                pre=item.pre_volatility,
                post=item.post_volatility,
                ratio=item.volatility_ratio,
            )
        )
    if skipped_events:
        lines.extend(["", "### Skipped events", ""])
        lines.extend(f"- {message}" for message in skipped_events)
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            "These figures are historical research diagnostics, not investment advice or a trading system. Close-to-close volatility is sensitive to the chosen sample and annualization convention. Event windows are close-to-close and use the first observed trading day on or after the event as the start of the post-event window.",
            "",
        ]
    )
    output.write_text("\n".join(lines), encoding="utf-8")


def format_percent(value: float | None) -> str:
    return "not yet available (warm-up)" if value is None else f"{value:.2%}"
