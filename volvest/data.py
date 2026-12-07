from __future__ import annotations

import csv
import io
import json
import math
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from .models import Event, PriceBar, PriceSeries

USER_AGENT = "volvest-local-research/0.1"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
FRED_SERIES_URL = "https://fred.stlouisfed.org/series/{series}"


class DataValidationError(ValueError):
    pass


def parse_iso_date(value: str, row_number: int) -> date:
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        raise DataValidationError(f"row {row_number}: date must be ISO YYYY-MM-DD, got {value!r}") from None


def validate_bars(
    bars: list[PriceBar],
    *,
    symbol: str,
    source: str,
    source_url: str,
    retrieved_at: str,
    synthetic: bool = False,
    skipped_missing_rows: int = 0,
) -> PriceSeries:
    if len(bars) < 2:
        raise DataValidationError("at least two valid price observations are required")
    ordered = sorted(bars, key=lambda bar: bar.day)
    seen: set[date] = set()
    for bar in ordered:
        if bar.day in seen:
            raise DataValidationError(f"duplicate date {bar.day.isoformat()}; duplicates are rejected, not merged")
        seen.add(bar.day)
        if not isinstance(bar.close, (int, float)) or not math.isfinite(bar.close) or bar.close <= 0:
            raise DataValidationError(f"date {bar.day.isoformat()}: close must be a positive finite number")
    return PriceSeries(
        symbol=symbol,
        bars=tuple(ordered),
        source=source,
        source_url=source_url,
        retrieved_at=retrieved_at,
        synthetic=synthetic,
        skipped_missing_rows=skipped_missing_rows,
    )


def load_user_csv(path: str | Path, *, symbol: str | None = None) -> PriceSeries:
    """Load a user CSV with exactly the documented date,close schema.

    Header names are case-insensitive. Missing dates in the file stay missing: no
    calendar is inferred and no price or return is forward-filled.
    """
    path = Path(path)
    bars: list[PriceBar] = []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise DataValidationError("CSV must include a header row")
        fields = {name.strip().lower(): name for name in reader.fieldnames if name}
        if "date" not in fields or "close" not in fields:
            raise DataValidationError("CSV schema must contain date and close columns")
        for row_number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            day = parse_iso_date(row[fields["date"]] or "", row_number)
            raw_close = (row[fields["close"]] or "").strip()
            try:
                close = float(raw_close)
            except ValueError:
                raise DataValidationError(f"row {row_number}: close must be numeric, got {raw_close!r}") from None
            bars.append(PriceBar(day, close))
    return validate_bars(
        bars,
        symbol=symbol or path.stem.upper(),
        source="User CSV import",
        source_url=str(path),
        retrieved_at="not applicable (local file)",
        synthetic=False,
    )


def parse_fred_csv(text: str, series_id: str, *, retrieved_at: str) -> PriceSeries:
    reader = csv.DictReader(io.StringIO(text))
    expected = {name.upper() for name in (reader.fieldnames or [])}
    if series_id.upper() not in expected or not {"DATE", "OBSERVATION_DATE"}.intersection(expected):
        raise DataValidationError(f"FRED response did not contain observation date and {series_id} columns")
    date_field = next(name for name in reader.fieldnames or [] if name.upper() in {"DATE", "OBSERVATION_DATE"})
    value_field = next(name for name in reader.fieldnames or [] if name.upper() == series_id.upper())
    bars: list[PriceBar] = []
    skipped = 0
    for row_number, row in enumerate(reader, start=2):
        raw_value = (row.get(value_field) or "").strip()
        if raw_value in {"", "."}:
            skipped += 1
            continue
        day = parse_iso_date(row.get(date_field) or "", row_number)
        try:
            close = float(raw_value)
        except ValueError:
            skipped += 1
            continue
        bars.append(PriceBar(day, close))
    return validate_bars(
        bars,
        symbol=series_id.upper(),
        source="FRED graph CSV",
        source_url=FRED_SERIES_URL.format(series=series_id.upper()),
        retrieved_at=retrieved_at,
        synthetic=False,
        skipped_missing_rows=skipped,
    )


def fetch_fred_series(series_id: str, cache_dir: str | Path = "data/cache", *, timeout: int = 30) -> PriceSeries:
    series_id = series_id.upper()
    url = FRED_CSV_URL.format(series=series_id)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"FRED returned HTTP {response.status}")
            text = response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"could not download {series_id} from FRED: {exc}") from exc
    if text.lstrip().startswith("<"):
        raise RuntimeError("FRED returned HTML rather than CSV; access may have been blocked or challenged")
    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    series = parse_fred_csv(text, series_id, retrieved_at=retrieved_at)
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    raw_path = cache / f"{series_id}.csv"
    meta_path = cache / f"{series_id}.meta.json"
    raw_path.write_text(text, encoding="utf-8")
    meta = {
        "series_id": series_id,
        "download_url": url,
        "series_url": series.source_url,
        "retrieved_at_utc": retrieved_at,
        "rows_valid": len(series.bars),
        "rows_missing_skipped": series.skipped_missing_rows,
        "first_date": series.bars[0].day.isoformat(),
        "last_date": series.bars[-1].day.isoformat(),
        "data_policy": "Rows with missing values are omitted. Prices and returns are never forward-filled.",
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return series


def load_cached_fred_series(series_id: str, cache_dir: str | Path = "data/cache") -> PriceSeries:
    series_id = series_id.upper()
    cache = Path(cache_dir)
    raw_path = cache / f"{series_id}.csv"
    meta_path = cache / f"{series_id}.meta.json"
    if not raw_path.exists():
        raise FileNotFoundError(f"no cached FRED file at {raw_path}")
    retrieved_at = "unknown cache retrieval time"
    if meta_path.exists():
        retrieved_at = json.loads(meta_path.read_text(encoding="utf-8")).get("retrieved_at_utc", retrieved_at)
    return parse_fred_csv(raw_path.read_text(encoding="utf-8"), series_id, retrieved_at=retrieved_at)


def load_events(path: str | Path) -> list[Event]:
    events: list[Event] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"date", "name", "category", "source_url"}
        fields = {name.strip().lower() for name in (reader.fieldnames or [])}
        if not required.issubset(fields):
            raise DataValidationError("events CSV must contain date,name,category,source_url columns")
        for row_number, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            day = parse_iso_date(row.get("date") or "", row_number)
            category = (row.get("category") or "").strip().upper()
            if category not in {"FOMC", "CPI"}:
                raise DataValidationError(f"row {row_number}: category must be FOMC or CPI")
            events.append(
                Event(
                    day=day,
                    name=(row.get("name") or "").strip(),
                    category=category,
                    source_url=(row.get("source_url") or "").strip(),
                    notes=(row.get("notes") or "").strip(),
                )
            )
    return sorted(events, key=lambda event: event.day)


def export_series_csv(series: PriceSeries, path: str | Path) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "close"])
        for bar in series.bars:
            writer.writerow([bar.day.isoformat(), f"{bar.close:.10g}"])


def load_cached_series(symbol: str, cache_dir: str | Path = "data/cache") -> PriceSeries:
    """Load either a normalized date,close cache or a raw FRED cache."""
    symbol = symbol.upper()
    path = Path(cache_dir) / f"{symbol}.csv"
    if not path.exists():
        raise FileNotFoundError(f"no cached file at {path}")
    text = path.read_text(encoding="utf-8-sig")
    header = text.splitlines()[0].lower() if text.splitlines() else ""
    if "date" in header and "close" in header:
        series = load_user_csv(path, symbol=symbol)
        meta_path = Path(cache_dir) / f"{symbol}.meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return validate_bars(
                list(series.bars),
                symbol=series.symbol,
                source="Binance Vision public spot klines" if meta.get("provider") == "binance-vision" else series.source,
                source_url=meta.get("dataset_url", series.source_url),
                retrieved_at=meta.get("retrieved_at_utc", series.retrieved_at),
                synthetic=False,
            )
        return series
    return load_cached_fred_series(symbol, cache_dir)
