"""Command line: python -m halving.paper run [--dry-run] [--skip-update]

1. Update the prices (the data pipeline).
2. Run the strategy on the engine up to the last completed day: today's target (BTC or SPY).
3. Read the Alpaca paper account and trade to match the target.
4. Log the run to data/paper_trading.db. Any failure sends an alert to ALERT_WEBHOOK_URL and exits with 1.
"""
import argparse
import logging
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from halving.data import load_config, price_files, require_files
from halving.paper.alerts import send_alert
from halving.paper.alpaca import PAPER_URL, Alpaca, check_paper_settings
from halving.paper.db import TradeLog
from halving.paper.signal import check_fresh, todays_signal
from halving.paper.trader import run_once
from halving.settings import effective, load_overrides, overrides_path

log = logging.getLogger("halving.paper")


def update_prices(config_path):
    from halving.pipeline.__main__ import main as pipeline
    if pipeline(["update", "--config", str(config_path)]) != 0:
        raise RuntimeError("the price update failed (see the log above); not trading")


def main(argv=None, *, client=None, update=update_prices, today=None, sleep=time.sleep):
    parser = argparse.ArgumentParser(prog="python -m halving.paper", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="update prices, work out today's target and trade the paper account")
    run.add_argument("--dry-run", action="store_true", help="show what it would do; place no orders, log nothing")
    run.add_argument("--skip-update", action="store_true", help="use the prices already in data/")
    run.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", stream=sys.stdout, force=True)
    logging.Formatter.converter = time.gmtime                      # log times in UTC

    root = args.config.resolve().parent
    load_dotenv(root / ".env")                                     # variables already set (e.g. GitHub secrets) win
    key_id, secret = os.environ.get("ALPACA_API_KEY_ID", ""), os.environ.get("ALPACA_API_SECRET_KEY", "")
    base_url = os.environ.get("ALPACA_BASE_URL") or PAPER_URL
    webhook = os.environ.get("ALERT_WEBHOOK_URL", "")
    config = load_config(args.config)
    settings = config["paper"]
    today = today or datetime.now(timezone.utc).date()

    trade_log = None if args.dry_run else TradeLog(root / config["data"]["dir"] / settings["db"])
    run_id = trade_log.start_run() if trade_log else None
    try:
        check_paper_settings(base_url, key_id)                     # before anything touches the network
        changed = load_overrides(overrides_path(config, root))
        if changed:
            log.info("strategy settings changed in the dashboard: %s", changed)
        config = effective(config, root)
        if not args.skip_update:
            update(args.config)
        files = price_files(config, root)
        require_files(files)
        signal = todays_signal(config, files)
        log.info("data through %s: target %s since %s (%s)", signal.data_through.date(), signal.target or "cash",
                 signal.since.date(), signal.reason)
        if trade_log:
            trade_log.update_run(run_id, data_through=str(signal.data_through.date()), target=signal.target or "cash",
                                 since=str(signal.since.date()), reason=signal.reason)
        check_fresh(signal, today)
        client = client or Alpaca(base_url, key_id, secret, retry=settings["retry"], sleep=sleep)
        outcome = run_once(client, signal, settings["symbols"], settings=settings, dry_run=args.dry_run,
                           trade_log=trade_log, run_id=run_id, sleep=sleep)
        after = outcome.after
        if trade_log:
            trade_log.record_positions(run_id, after.positions)
            trade_log.finish_run(run_id, outcome.status, outcome.message, account_value=after.equity, cash=after.cash)
        print(f"\nPAPER TRADING {today}: {outcome.status.upper()} - {outcome.message}\n"
              f"  target {signal.target or 'cash'} since {signal.since.date()} ({signal.reason}); "
              f"data through {signal.data_through.date()}\n"
              f"  account value ${after.equity:,.2f}, cash ${after.cash:,.2f}, holding "
              + (", ".join(f"{h.symbol} ${h.value:,.2f}" for h in after.holdings.values()) or "nothing"))
        return 0
    except Exception as error:
        log.error("paper trading failed:\n%s", traceback.format_exc())
        if trade_log:
            trade_log.finish_run(run_id, "error", f"{type(error).__name__}: {error}")
        send_alert(webhook, f"halving paper trading failed ({today}): {type(error).__name__}: {error}",
                   secrets=(key_id, secret))
        return 1
    finally:
        if trade_log:
            trade_log.close()


if __name__ == "__main__":
    sys.exit(main())
