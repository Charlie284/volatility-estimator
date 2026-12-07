"""Deterministic invented data for an offline walkthrough."""
from datetime import date, timedelta

from .models import Event, PriceBar, PriceSeries


def make_demo() -> tuple[PriceSeries, list[Event]]:
    day = date(2024, 1, 2)
    cents = 10_000
    bars = []
    for index in range(180):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        # An invented higher-variance regime makes the event comparison visible.
        amplitude = 34 if 100 <= index < 125 else 8
        cents += 3 + amplitude * ((index * 17) % 11 - 5)
        bars.append(PriceBar(day, cents / 100))
        day += timedelta(days=1)
    prices = PriceSeries(
        symbol="SYNTHETIC",
        bars=tuple(bars),
        source="Synthetic demo (invented prices, not market data)",
        source_url="Built-in offline fixture",
        retrieved_at="Not downloaded",
        synthetic=True,
    )
    events = [
        Event(
            bars[100].day,
            "Synthetic volatility shift",
            "Synthetic",
            "Built-in offline fixture",
            "Invented event for demonstrating the window comparison.",
        )
    ]
    return prices, events
