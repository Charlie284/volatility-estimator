from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from .data import USER_AGENT, validate_bars
from .models import PriceBar, PriceSeries

BINANCE_MONTHLY_URL = "https://data.binance.vision/data/spot/monthly/klines/{symbol}/1d/{symbol}-1d-{month}.zip"
BINANCE_DATASET_URL = "https://data.binance.vision/"
BINANCE_DOCS_URL = "https://github.com/binance/binance-public-data"


def month_sequence(start: str, end: str) -> list[str]:
    start_year, start_month = [int(part) for part in start.split("-", 1)]
    end_year, end_month = [int(part) for part in end.split("-", 1)]
    if (end_year, end_month) < (start_year, start_month):
        raise ValueError("end month must not precede start month")
    result: list[str] = []
    year, month = start_year, start_month
    while (year, month) <= (end_year, end_month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return result


def parse_open_time(raw: str) -> date:
    value = int(raw)
    # Binance public-data documentation says spot timestamps are milliseconds
    # before 2025 and microseconds from 2025 onward.
    if value > 10_000_000_000_000:
        value //= 1000
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).date()


def parse_kline_csv(text: str, month: str) -> list[PriceBar]:
    bars: list[PriceBar] = []
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if not row or not row[0].strip().isdigit():
            continue
        if len(row) < 5:
            raise ValueError(f"Binance {month} kline row has fewer than five columns")
        close = float(row[4])
        if close <= 0:
            raise ValueError(f"Binance {month} kline row has non-positive close")
        bars.append(PriceBar(parse_open_time(row[0]), close))
    return bars


def fetch_binance_month(symbol: str, month: str, *, timeout: int = 30) -> list[PriceBar]:
    url = BINANCE_MONTHLY_URL.format(symbol=symbol.upper(), month=month)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"Binance returned HTTP {response.status} for {month}")
            archive = response.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"could not download Binance {symbol} {month}: {exc}") from exc
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            names = [name for name in zipped.namelist() if name.endswith(".csv")]
            if len(names) != 1:
                raise RuntimeError(f"Binance archive for {month} did not contain exactly one CSV")
            text = zipped.read(names[0]).decode("utf-8")
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"Binance archive for {month} was not a valid zip file") from exc
    return parse_kline_csv(text, month)



def fetch_binance_daily_close(
    symbol: str = "BTCUSDT",
    start_month: str = "2022-01",
    end_month: str = "2024-12",
    cache_dir: str | Path = "data/cache",
    *,
    timeout: int = 30,
) -> PriceSeries:
    """Download documented Binance public monthly spot klines and cache date,close CSV."""
    symbol = symbol.upper()
    all_bars: list[PriceBar] = []
    months = month_sequence(start_month, end_month)
    for month in months:
        all_bars.extend(fetch_binance_month(symbol, month, timeout=timeout))
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    series = validate_bars(
        all_bars,
        symbol=symbol,
        source="Binance Vision public spot klines",
        source_url=BINANCE_DATASET_URL,
        retrieved_at=retrieved_at,
        synthetic=False,
    )
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    raw_path = cache / f"{symbol}.csv"
    meta_path = cache / f"{symbol}.meta.json"
    with raw_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "close"])
        for bar in series.bars:
            writer.writerow([bar.day.isoformat(), f"{bar.close:.8f}"])
    meta = {
        "provider": "binance-vision",
        "symbol": symbol,
        "dataset_url": BINANCE_DATASET_URL,
        "documentation_url": BINANCE_DOCS_URL,
        "terms_url": "https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md",
        "retrieved_at_utc": retrieved_at,
        "start_month": start_month,
        "end_month": end_month,
        "monthly_url_template": BINANCE_MONTHLY_URL,
        "rows_valid": len(series.bars),
        "first_date": series.bars[0].day.isoformat(),
        "last_date": series.bars[-1].day.isoformat(),
        "data_policy": "Daily UTC close (column 5 of spot klines). No rows are fabricated and returns are never forward-filled.",
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return series
