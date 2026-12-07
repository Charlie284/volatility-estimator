from __future__ import annotations

import csv
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from volvest.binance import parse_kline_csv
from volvest.data import DataValidationError, load_user_csv, parse_fred_csv, validate_bars
from volvest.events import compare_event
from volvest.metrics import compute_volatility, ewma_volatility, log_returns, trailing_sample_volatility
from volvest.models import Event, PriceBar


def make_series(closes: list[float], start: date = date(2024, 1, 2)):
    bars = [PriceBar(start + timedelta(days=index), close) for index, close in enumerate(closes)]
    return validate_bars(bars, symbol="TEST", source="unit fixture", source_url="local", retrieved_at="test", synthetic=True)


class MetricsTests(unittest.TestCase):
    def test_known_log_returns(self):
        self.assertEqual(log_returns([100.0])[0], None)
        values = log_returns([100.0, 105.0, 100.0])
        self.assertIsNone(values[0])
        self.assertAlmostEqual(values[1], math.log(1.05))
        self.assertAlmostEqual(values[2], math.log(100.0 / 105.0))

    def test_flat_price_has_zero_volatility(self):
        result = trailing_sample_volatility(log_returns([100.0] * 8), 5, annualization=252)
        self.assertEqual(result[-1], 0.0)

    def test_warmup_is_explicit(self):
        returns = log_returns([100.0 + index for index in range(25)])
        result = trailing_sample_volatility(returns, 20)
        self.assertTrue(all(value is None for value in result[:20]))
        self.assertIsNotNone(result[20])

    def test_annualization_square_root_scaling(self):
        closes = [100, 101, 99, 102, 98, 103, 97, 104]
        daily = trailing_sample_volatility(log_returns(closes), 5, annualization=1)[-1]
        annual = trailing_sample_volatility(log_returns(closes), 5, annualization=252)[-1]
        self.assertAlmostEqual(annual, daily * math.sqrt(252))

    def test_no_lookahead_in_rolling_windows(self):
        base = [100, 102, 101, 103, 102, 104, 103, 105, 104, 106]
        changed_future = base[:7] + [1000, 900, 800]
        first = trailing_sample_volatility(log_returns(base), 4)
        second = trailing_sample_volatility(log_returns(changed_future), 4)
        for index in range(7):
            if first[index] is None:
                self.assertIsNone(second[index])
            else:
                self.assertAlmostEqual(first[index], second[index])

    def test_ewma_initialization_and_forecast_causality(self):
        returns = [None, 0.01, 0.02]
        retro, forecast = ewma_volatility(returns, decay=0.5, annualization=1)
        self.assertIsNone(retro[0])
        self.assertAlmostEqual(retro[1], 0.01)
        self.assertIsNone(forecast[1])
        self.assertAlmostEqual(forecast[2], 0.01)
        expected_variance = 0.5 * 0.0001 + 0.5 * 0.0004
        self.assertAlmostEqual(retro[2], math.sqrt(expected_variance))

    def test_output_is_aligned(self):
        series = make_series([100, 101, 102, 101, 103])
        rows = compute_volatility(series)
        self.assertEqual(len(rows), 5)
        self.assertIsNone(rows[0].log_return)
        self.assertAlmostEqual(rows[1].log_return, math.log(1.01))


class DataValidationTests(unittest.TestCase):
    def test_duplicate_dates_are_rejected(self):
        bars = [PriceBar(date(2024, 1, 2), 100), PriceBar(date(2024, 1, 2), 101)]
        with self.assertRaisesRegex(DataValidationError, "duplicate"):
            validate_bars(bars, symbol="X", source="test", source_url="local", retrieved_at="test")

    def test_nonpositive_close_is_rejected(self):
        bars = [PriceBar(date(2024, 1, 2), 100), PriceBar(date(2024, 1, 3), 0)]
        with self.assertRaisesRegex(DataValidationError, "positive"):
            validate_bars(bars, symbol="X", source="test", source_url="local", retrieved_at="test")

    def test_infinite_close_is_rejected(self):
        bars = [PriceBar(date(2024, 1, 2), 100), PriceBar(date(2024, 1, 3), math.inf)]
        with self.assertRaisesRegex(DataValidationError, "positive finite"):
            validate_bars(bars, symbol="X", source="test", source_url="local", retrieved_at="test")

    def test_user_csv_schema_and_sorting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            with path.open("w", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["date", "close"])
                writer.writerow(["2024-01-03", "101"])
                writer.writerow(["2024-01-02", "100"])
            series = load_user_csv(path)
            self.assertEqual([bar.day for bar in series.bars], [date(2024, 1, 2), date(2024, 1, 3)])


    def test_fred_parser_accepts_observation_date_and_omits_missing_rows(self):
        series = parse_fred_csv(
            "observation_date,SP500\n2024-01-02,100\n2024-01-03,.\n2024-01-04,101\n",
            "SP500",
            retrieved_at="test",
        )
        self.assertEqual(len(series.bars), 2)
        self.assertEqual(series.skipped_missing_rows, 1)
        self.assertEqual(series.bars[-1].day.isoformat(), "2024-01-04")

    def test_calendar_gaps_are_not_forward_filled(self):
        bars = [
            PriceBar(date(2024, 1, 2), 100),
            PriceBar(date(2024, 1, 3), 101),
            PriceBar(date(2024, 1, 8), 102),
        ]
        series = validate_bars(bars, symbol="X", source="test", source_url="local", retrieved_at="test", synthetic=True)
        rows = compute_volatility(series)
        self.assertEqual(len(rows), 3)
        self.assertEqual([row.day for row in rows], ["2024-01-02", "2024-01-03", "2024-01-08"])
        self.assertNotEqual(rows[2].log_return, 0.0)
        self.assertAlmostEqual(rows[2].log_return, math.log(102 / 101))


    def test_binance_kline_parser_reads_close_and_millisecond_timestamp(self):
        rows = parse_kline_csv(
            "1704067200000,1,2,0.5,1.5,0,0,0,0,0,0,0\n"
            "1704153600000,1.5,2,1,1.75,0,0,0,0,0,0,0\n",
            "2024-01",
        )
        self.assertEqual(rows[0].day.isoformat(), "2024-01-01")
        self.assertEqual(rows[0].close, 1.5)
        self.assertEqual(rows[1].day.isoformat(), "2024-01-02")

    def test_csv_schema_rejects_missing_close_column(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("date,price\n2024-01-02,100\n", encoding="utf-8")
            with self.assertRaisesRegex(DataValidationError, "date and close"):
                load_user_csv(path)


class EventTests(unittest.TestCase):
    def test_event_windows_are_equal_and_ordered(self):
        closes = [100 * (1.001**index) for index in range(40)]
        series = make_series(closes)
        event_day = series.bars[20].day
        event = Event(event_day, "fixture event", "FOMC", "https://example.test", "synthetic fixture")
        comparison = compare_event(series, event, window=5, annualization=252)
        pre_days = (date.fromisoformat(comparison.pre_end) - date.fromisoformat(comparison.pre_start)).days + 1
        post_days = (date.fromisoformat(comparison.post_end) - date.fromisoformat(comparison.post_start)).days + 1
        self.assertEqual(pre_days, 5)
        self.assertEqual(post_days, 5)
        self.assertLess(date.fromisoformat(comparison.pre_end), event_day)
        self.assertGreaterEqual(date.fromisoformat(comparison.post_start), event_day)


if __name__ == "__main__":
    unittest.main()
