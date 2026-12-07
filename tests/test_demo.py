import csv
import tempfile
import unittest
from pathlib import Path

from volvest.cli import main
from volvest.demo import make_demo


class DemoTests(unittest.TestCase):
    def test_fixture_is_reproducible_and_fictional(self):
        series, events = make_demo()
        self.assertEqual((series, events), make_demo())
        self.assertTrue(series.synthetic)
        self.assertEqual(len(series.bars), 180)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].category, "Synthetic")

    def test_demo_writes_marked_report_and_populated_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main(["demo", "--outdir", tmp]), 0)
            out = Path(tmp)
            self.assertIn("SYNTHETIC FIXTURE", (out / "REPORT.md").read_text())
            with (out / "volatility_metrics.csv").open() as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 180)
            self.assertTrue(rows[-1]["rolling_120_annualized"])
            with (out / "event_comparison.csv").open() as handle:
                events = list(csv.DictReader(handle))
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["category"], "Synthetic")


if __name__ == "__main__":
    unittest.main()
