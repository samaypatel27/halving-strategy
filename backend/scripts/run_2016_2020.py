"""The strategy with unchanged rules from the 2016 halving to the 2020 halving (next-open fills)."""
from pathlib import Path

from halving import runner
from halving.data import load_config, price_files, require_files
from run_backtest import build_report

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = load_config(ROOT / "config.yaml")
    files = price_files(config, ROOT)
    require_files(files)
    config = runner.for_period(config, "2016-2020")
    results = runner.run(config, files)
    print(build_report(config, results), end="")
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    results["trade_log"].to_csv(out / "trades_2016_2020.csv", index=False)


if __name__ == "__main__":
    main()
