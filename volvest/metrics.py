from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from .models import PriceSeries

TRADING_DAYS_PER_YEAR = 252


@dataclass(frozen=True)
class VolatilityRow:
    day: str
    close: float
    log_return: float | None
    rolling_20: float | None
    rolling_60: float | None
    rolling_120: float | None
    ewma_retrospective: float | None
    ewma_forecast: float | None


def log_returns(closes: list[float]) -> list[float | None]:
    """Return log returns aligned to closes; the first observation has no return."""
    if len(closes) < 2:
        return [None] * len(closes)
    return [None] + [math.log(closes[index] / closes[index - 1]) for index in range(1, len(closes))]


def trailing_sample_volatility(returns: list[float | None], window: int, annualization: int = TRADING_DAYS_PER_YEAR) -> list[float | None]:
    """Annualized trailing sample volatility using exactly `window` past returns.

    The value at index t uses returns through t only. No centered or forward window
    is used, so the series is free of lookahead bias. Warm-up positions are None.
    """
    if window < 2:
        raise ValueError("window must be at least 2")
    result: list[float | None] = []
    valid_returns: list[float] = []
    for value in returns:
        if value is not None:
            valid_returns.append(value)
        if len(valid_returns) >= window:
            sample = valid_returns[-window:]
            mean = sum(sample) / window
            variance = sum((item - mean) ** 2 for item in sample) / (window - 1)
            result.append(math.sqrt(variance * annualization))
        else:
            result.append(None)
    return result


def ewma_volatility(
    returns: list[float | None],
    decay: float = 0.94,
    annualization: int = TRADING_DAYS_PER_YEAR,
) -> tuple[list[float | None], list[float | None]]:
    """Return (retrospective, forecast) annualized EWMA volatility.

    Explicit initialization: variance at the first observed return is that return
    squared. At each later return t, variance is first propagated from t-1 and is
    recorded as `forecast` for day t before the day-t return is incorporated. The
    updated end-of-day variance is then recorded as `retrospective`. Therefore the
    forecast column never uses the return being forecast.

    Missing input rows are represented by None but, because input series validation
    rejects fabricated observations, this implementation expects contiguous rows in
    the observed series; calendar gaps are simply absent dates rather than returns.
    """
    if not 0 < decay < 1:
        raise ValueError("decay must be between 0 and 1")
    retrospective: list[float | None] = []
    forecast: list[float | None] = []
    variance: float | None = None
    for value in returns:
        if value is None:
            retrospective.append(None)
            forecast.append(None)
            continue
        if variance is None:
            variance = value * value
            forecast.append(None)
        else:
            propagated = variance
            forecast.append(math.sqrt(propagated * annualization))
            variance = decay * variance + (1.0 - decay) * value * value
        retrospective.append(math.sqrt(variance * annualization))
    return retrospective, forecast


def compute_volatility(series: PriceSeries, decay: float = 0.94, annualization: int = TRADING_DAYS_PER_YEAR) -> list[VolatilityRow]:
    closes = [bar.close for bar in series.bars]
    returns = log_returns(closes)
    rolling = {
        20: trailing_sample_volatility(returns, 20, annualization),
        60: trailing_sample_volatility(returns, 60, annualization),
        120: trailing_sample_volatility(returns, 120, annualization),
    }
    ewma_retro, ewma_forecast = ewma_volatility(returns, decay, annualization)
    rows: list[VolatilityRow] = []
    for index, bar in enumerate(series.bars):
        rows.append(
            VolatilityRow(
                day=bar.day.isoformat(),
                close=bar.close,
                log_return=returns[index],
                rolling_20=rolling[20][index],
                rolling_60=rolling[60][index],
                rolling_120=rolling[120][index],
                ewma_retrospective=ewma_retro[index],
                ewma_forecast=ewma_forecast[index],
            )
        )
    return rows


def write_volatility_csv(rows: list[VolatilityRow], path: str | Path) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "date",
            "close",
            "log_return",
            "rolling_20_annualized",
            "rolling_60_annualized",
            "rolling_120_annualized",
            "ewma_retrospective_annualized",
            "ewma_forecast_annualized",
        ])
        for row in rows:
            writer.writerow([
                row.day,
                f"{row.close:.10g}",
                "" if row.log_return is None else f"{row.log_return:.12g}",
                "" if row.rolling_20 is None else f"{row.rolling_20:.12g}",
                "" if row.rolling_60 is None else f"{row.rolling_60:.12g}",
                "" if row.rolling_120 is None else f"{row.rolling_120:.12g}",
                "" if row.ewma_retrospective is None else f"{row.ewma_retrospective:.12g}",
                "" if row.ewma_forecast is None else f"{row.ewma_forecast:.12g}",
            ])
