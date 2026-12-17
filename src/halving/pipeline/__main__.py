"""Command line: python -m halving.pipeline update [options]

Exits with code 1 if any dataset fails to download or fails validation, so a scheduled job shows as failed.
"""
import argparse
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from halving.data import load_config
from halving.pipeline import sources
from halving.pipeline.update import datasets, summary, update_all

log = logging.getLogger("halving.pipeline")


def make_fetch(retry, *, session_factory=requests.Session, ticker=None, sleep=time.sleep):
    """fetch(dataset, start) for update_all, using the real sources (or stand-ins, in tests)."""
    if ticker is None:
        import yfinance
        ticker = yfinance.Ticker

    def fetch(ds, start):
        if ds.source == "bitstamp":
            with session_factory() as session:
                return sources.bitstamp(ds.symbol, start, session=session, retry=retry, sleep=sleep)
        if ds.source == "yahoo":
            return sources.yahoo(ds.symbol, start, ticker=ticker, retry=retry, sleep=sleep)
        raise ValueError(f"unknown source {ds.source!r}")
    return fetch


def main(argv=None, *, fetch=None, today=None):
    parser = argparse.ArgumentParser(prog="python -m halving.pipeline", description="Update the daily prices.")
    sub = parser.add_subparsers(dest="command", required=True)
    up = sub.add_parser("update", help="download new days for every dataset, check them and save")
    up.add_argument("--config", type=Path, default=Path("config.yaml"))
    up.add_argument("--data-dir", type=Path, help="default: config data.dir, next to config.yaml")
    up.add_argument("--only", nargs="+", metavar="NAME", help="update only these datasets (e.g. btc spy)")
    up.add_argument("--workers", type=int, help="datasets downloaded at the same time (default: config)")
    up.add_argument("--summary", type=Path, help="also write the report to this file")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout, force=True)
    logging.Formatter.converter = time.gmtime                    # log times in UTC

    config = load_config(args.config)
    settings = config["pipeline"]
    data_dir = args.data_dir or args.config.resolve().parent / config["data"]["dir"]
    sets = datasets(config, data_dir)
    if args.only:
        unknown = set(args.only) - {ds.name for ds in sets}
        if unknown:
            parser.error(f"unknown dataset(s): {', '.join(sorted(unknown))}")
        sets = [ds for ds in sets if ds.name in args.only]
    workers = args.workers or settings["workers"]
    today = today or datetime.now(timezone.utc).date()
    checks = {"max_move": settings["max_move"], "max_gap_days": settings["max_gap_days"]}

    log.info("updating %s in %s (%d at a time)", ", ".join(ds.name for ds in sets), data_dir, workers)
    outcomes, seconds = update_all(sets, fetch or make_fetch(settings["retry"]), today=today, workers=workers,
                                   refetch_days=settings["refetch_days"], checks=checks)
    report = summary(outcomes, seconds, workers, today)
    print("\n" + report, end="")
    if args.summary:
        args.summary.write_text(report, encoding="utf-8")
    return 1 if any(o.error for o in outcomes) else 0


if __name__ == "__main__":
    sys.exit(main())
