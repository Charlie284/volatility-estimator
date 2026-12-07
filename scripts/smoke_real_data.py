from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from volvest.cli import main as cli_main
from volvest.data import load_cached_series


def main() -> int:
    cache = ROOT / "data" / "cache"
    try:
        series = load_cached_series("BTCUSDT", cache)
    except FileNotFoundError:
        print("smoke: no cache; attempting one online Binance Vision fetch")
        if cli_main(["fetch-binance", "--symbol", "BTCUSDT", "--cache-dir", str(cache)]) != 0:
            print("smoke: offline and no real-data cache is present")
            return 1
        series = load_cached_series("BTCUSDT", cache)
    if series.synthetic or len(series.bars) < 300:
        print("smoke: cache is synthetic or too short")
        return 1
    outdir = ROOT / "reports" / "example"
    code = cli_main([
        "report",
        "--input",
        str(cache / "BTCUSDT.csv"),
        "--series",
        "BTCUSDT",
        "--annualization",
        "365",
        "--events",
        str(ROOT / "data" / "events.csv"),
        "--outdir",
        str(outdir),
    ])
    if code != 0:
        return code
    required = [outdir / "REPORT.md", outdir / "volatility_metrics.csv", outdir / "event_comparison.csv"]
    missing = [str(path) for path in required if not path.exists() or path.stat().st_size == 0]
    if missing:
        print("smoke: missing outputs " + ", ".join(missing))
        return 1
    print(f"smoke: PASS using {series.source}, {len(series.bars)} observations through {series.bars[-1].day}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
