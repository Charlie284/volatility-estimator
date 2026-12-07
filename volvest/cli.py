from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .data import (
    DataValidationError,
    export_series_csv,
    fetch_fred_series,
    load_cached_fred_series,
    load_cached_series,
    load_events,
    load_user_csv,
    parse_fred_csv,
)
from .binance import fetch_binance_daily_close
from .demo import make_demo
from .events import compare_events, write_event_csv
from .metrics import compute_volatility, write_volatility_csv
from .report import write_markdown_report


def load_input(path: str, symbol: str | None):
    input_path = Path(path)
    lines = input_path.read_text(encoding="utf-8-sig").splitlines()
    if not lines:
        raise DataValidationError("input CSV is empty")
    first = lines[0].lower()
    if "date" in first and "close" in first:
        cache_meta = input_path.with_suffix(".meta.json")
        if cache_meta.exists():
            return load_cached_series((symbol or input_path.stem).upper(), input_path.parent)
        return load_user_csv(input_path, symbol=symbol)
    series_id = (symbol or input_path.stem).upper()
    return parse_fred_csv(input_path.read_text(encoding="utf-8-sig"), series_id, retrieved_at="loaded from local CSV")


def cmd_fetch(args: argparse.Namespace) -> int:
    try:
        series = fetch_fred_series(args.series, args.cache_dir, timeout=args.timeout)
    except Exception as exc:
        print(f"fetch failed: {exc}", file=sys.stderr)
        try:
            series = load_cached_fred_series(args.series, args.cache_dir)
        except Exception:
            return 1
        print(f"using existing cache: {series.bars[-1].day} ({len(series.bars)} observations)", file=sys.stderr)
        return 0
    print(f"fetched {series.symbol}: {len(series.bars)} observations through {series.bars[-1].day}")
    return 0


def cmd_fetch_binance(args: argparse.Namespace) -> int:
    try:
        series = fetch_binance_daily_close(args.symbol, args.start, args.end, args.cache_dir, timeout=args.timeout)
    except Exception as exc:
        print(f"fetch-binance failed: {exc}", file=sys.stderr)
        return 1
    print(f"fetched {series.symbol}: {len(series.bars)} observations through {series.bars[-1].day}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    series = load_input(args.input, args.series)
    events = load_events(args.events) if args.events else []
    return write_report(series, events, args)


def cmd_demo(args: argparse.Namespace) -> int:
    series, events = make_demo()
    return write_report(series, events, args)


def write_report(series, events, args: argparse.Namespace) -> int:
    rows = compute_volatility(series, decay=args.decay, annualization=args.annualization)
    comparisons, skipped = compare_events(series, events, window=args.window, annualization=args.annualization) if events else ([], [])
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    metrics_path = outdir / "volatility_metrics.csv"
    prices_path = outdir / "validated_prices.csv"
    events_path = outdir / "event_comparison.csv"
    report_path = outdir / "REPORT.md"
    write_volatility_csv(rows, metrics_path)
    export_series_csv(series, prices_path)
    write_event_csv(comparisons, events_path)
    write_markdown_report(
        series,
        rows,
        comparisons,
        skipped,
        report_path,
        decay=args.decay,
        window=args.window,
        annualization=args.annualization,
    )
    print(f"wrote {report_path}")
    print(f"wrote {metrics_path}")
    print(f"wrote {events_path}")
    if skipped:
        print(f"skipped {len(skipped)} event(s); see report", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="volvest", description="Local close-to-close volatility research CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch", help="download and cache a FRED series")
    fetch.add_argument("--series", default="SP500", help="FRED series ID, default SP500")
    fetch.add_argument("--cache-dir", default="data/cache")
    fetch.add_argument("--timeout", type=int, default=30)
    fetch.set_defaults(func=cmd_fetch)

    fetch_binance = sub.add_parser("fetch-binance", help="download and cache Binance Vision public daily spot closes")
    fetch_binance.add_argument("--symbol", default="BTCUSDT")
    fetch_binance.add_argument("--start", default="2022-01", help="inclusive YYYY-MM")
    fetch_binance.add_argument("--end", default="2024-12", help="inclusive YYYY-MM")
    fetch_binance.add_argument("--cache-dir", default="data/cache")
    fetch_binance.add_argument("--timeout", type=int, default=30)
    fetch_binance.set_defaults(func=cmd_fetch_binance)

    report = sub.add_parser("report", help="validate prices, compute volatility, export CSVs, and write a report")
    report.add_argument("--input", required=True, help="user CSV (date,close) or cached FRED CSV")
    report.add_argument("--series", help="series symbol override")
    report.add_argument("--events", default="data/events.csv")
    report.add_argument("--window", type=int, default=10, help="equal pre/post trading-day event window")
    report.add_argument("--decay", type=float, default=0.94)
    report.add_argument("--annualization", type=int, default=252)
    report.add_argument("--outdir", default="reports/latest")
    report.set_defaults(func=cmd_report)

    demo = sub.add_parser("demo", help="generate a report using built-in synthetic data (offline)")
    demo.add_argument("--outdir", default="reports/synthetic-demo")
    demo.set_defaults(func=cmd_demo, decay=0.94, window=10, annualization=252)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (DataValidationError, ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
