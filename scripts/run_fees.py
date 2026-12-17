"""The strategy and its comparisons at different Bitcoin fee levels, on both periods (next-open fills)."""
import copy
from pathlib import Path

import pandas as pd

from halving import runner
from halving.data import load_config, price_files, require_files

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = load_config(ROOT / "config.yaml")
    files = price_files(config, ROOT)
    require_files(files)
    rows = []
    for period in config["experiments"]["periods"]:
        for fee in config["experiments"]["btc_fees"]:
            cfg = copy.deepcopy(runner.for_period(config, period))
            cfg["broker"]["fee"]["BTC"] = fee
            results = runner.run(cfg, files, with_monte_carlo=False)
            for name, s in results["columns"].items():
                rows.append({"period": period, "fee %": fee * 100, "version": name, "final $": s["final $"],
                             "max drawdown %": s["max drawdown %"], "Sharpe": s["Sharpe"]})
    table = pd.DataFrame(rows)
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    table.to_csv(out / "fees.csv", index=False)
    for period, group in table.groupby("period", sort=False):
        print(f"\n{period}: FINAL $ BY BITCOIN FEE")
        print(group.pivot_table(index="version", columns="fee %", values="final $", sort=False).round(0).to_string())


if __name__ == "__main__":
    main()
