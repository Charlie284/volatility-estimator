from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from .models import Event, PriceSeries


@dataclass(frozen=True)
class EventComparison:
    event_date: str
    event_name: str
    category: str
    window: int
    pre_start: str
    pre_end: str
    post_start: str
    post_end: str
    pre_volatility: float
    post_volatility: float
    volatility_ratio: float
    pre_mean_return: float
    post_mean_return: float
    source_url: str
    notes: str


def sample_volatility(returns: list[float], annualization: int = 252) -> float:
    if len(returns) < 2:
        raise ValueError("at least two returns are required")
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    return math.sqrt(variance * annualization)


def compare_event(series: PriceSeries, event: Event, window: int = 10, annualization: int = 252) -> EventComparison:
    """Compare equal observed-trading-day return windows before and from an event.

    The pre window contains the last `window` returns ending on the final observed
    trading day before the event date. The post window contains the first `window`
    returns beginning on the first observed trading day on or after the event date.
    Daily data cannot isolate intraday announcement timing, so this is a close-to-close
    event-window comparison, not realized intraday volatility.
    """
    if window < 2:
        raise ValueError("window must be at least 2")
    bars = series.bars
    returns = [None]
    for index in range(1, len(bars)):
        returns.append(math.log(bars[index].close / bars[index - 1].close))
    event_index = next((index for index, bar in enumerate(bars) if bar.day >= event.day), None)
    if event_index is None or event_index == 0:
        raise ValueError(f"event {event.day} is outside the available price history")
    pre_end = event_index - 1
    pre_start = pre_end - window + 1
    post_start = event_index
    post_end = event_index + window - 1
    if pre_start < 1 or post_end >= len(bars):
        raise ValueError(f"event {event.day} lacks {window} observed returns on both sides")
    pre_returns = [value for value in returns[pre_start : pre_end + 1] if value is not None]
    post_returns = [value for value in returns[post_start : post_end + 1] if value is not None]
    if len(pre_returns) != window or len(post_returns) != window:
        raise ValueError("internal return alignment error")
    pre_vol = sample_volatility(pre_returns, annualization)
    post_vol = sample_volatility(post_returns, annualization)
    return EventComparison(
        event_date=event.day.isoformat(),
        event_name=event.name,
        category=event.category,
        window=window,
        pre_start=bars[pre_start].day.isoformat(),
        pre_end=bars[pre_end].day.isoformat(),
        post_start=bars[post_start].day.isoformat(),
        post_end=bars[post_end].day.isoformat(),
        pre_volatility=pre_vol,
        post_volatility=post_vol,
        volatility_ratio=post_vol / pre_vol if pre_vol else math.nan,
        pre_mean_return=sum(pre_returns) / window,
        post_mean_return=sum(post_returns) / window,
        source_url=event.source_url,
        notes=event.notes,
    )


def compare_events(series: PriceSeries, events: list[Event], window: int = 10, annualization: int = 252) -> tuple[list[EventComparison], list[str]]:
    comparisons: list[EventComparison] = []
    skipped: list[str] = []
    for event in events:
        try:
            comparisons.append(compare_event(series, event, window, annualization))
        except ValueError as exc:
            skipped.append(str(exc))
    return comparisons, skipped


def write_event_csv(comparisons: list[EventComparison], path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "event_date",
            "event_name",
            "category",
            "window",
            "pre_start",
            "pre_end",
            "post_start",
            "post_end",
            "pre_volatility_annualized",
            "post_volatility_annualized",
            "volatility_ratio_post_over_pre",
            "pre_mean_log_return",
            "post_mean_log_return",
            "source_url",
            "notes",
        ])
        for row in comparisons:
            writer.writerow([
                row.event_date,
                row.event_name,
                row.category,
                row.window,
                row.pre_start,
                row.pre_end,
                row.post_start,
                row.post_end,
                f"{row.pre_volatility:.12g}",
                f"{row.post_volatility:.12g}",
                f"{row.volatility_ratio:.12g}",
                f"{row.pre_mean_return:.12g}",
                f"{row.post_mean_return:.12g}",
                row.source_url,
                row.notes,
            ])
