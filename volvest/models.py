from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class PriceBar:
    day: date
    close: float


@dataclass(frozen=True)
class PriceSeries:
    symbol: str
    bars: tuple[PriceBar, ...]
    source: str
    source_url: str
    retrieved_at: str
    synthetic: bool = False
    skipped_missing_rows: int = 0


@dataclass(frozen=True)
class Event:
    day: date
    name: str
    category: str
    source_url: str
    notes: str = ""
