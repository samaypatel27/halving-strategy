"""Run the full strategy over a grid of nearby settings, on both periods (next-open fills)."""
import copy
import itertools
from pathlib import Path

import pandas as pd

from engine import DoNothing
from halving import runner
from halving.data import load_config, price_files, require_files
from halving.stats import stats

ROOT = Path(__file__).resolve().parents[1]


def with_settings(config, band_weeks, weeks_above_to_buy, btc_ma_weeks, sell_window_start):
    config = copy.deepcopy(config)
    config["band"].update(sma_weeks=band_weeks, ema_weeks=band_weeks, weeks_above_to_buy=weeks_above_to_buy)
    config["bottom_buy"]["btc_ma_weeks"] = btc_ma_weeks
    config["sell_window"]["months"] = [sell_window_start, config["sell_window"]["months"][1]]
    return config


def main():
    config = load_config(ROOT / "config.yaml")
    files = price_files(config, ROOT)
    require_files(files)
    grid = config["experiments"]["robustness_grid"]
    chosen = (config["band"]["sma_weeks"], config["band"]["weeks_above_to_buy"],
              config["bottom_buy"]["btc_ma_weeks"], config["sell_window"]["months"][0])
    rows, summary = [], []
    for period in config["experiments"]["periods"]:
        base = runner.for_period(config, period)
        cash = base["backtest"]["start_cash"]
        market, _ = runner.load_market(base, files)
        hold = stats(runner.simulate(base, market, DoNothing()).equity, cash)
        for values in itertools.product(*grid.values()):
            settings = dict(zip(grid, values))
            cfg = with_settings(base, **settings)
            result = runner.simulate(cfg, market, runner.make_strategy(cfg))
            rows.append({"period": period, **settings, **stats(result.equity, cash),
                         "chosen": values == chosen})
        runs = pd.DataFrame([r for r in rows if r["period"] == period])
        mine = runs[runs["chosen"]]
        line = {"period": period, "settings": len(runs), "buy & hold $": hold["final $"],
                "worst $": runs["final $"].min(), "median $": runs["final $"].median(),
                "best $": runs["final $"].max(),
                "beat buy & hold %": (runs["final $"] > hold["final $"]).mean() * 100,
                "median drawdown %": runs["max drawdown %"].median()}
        if len(mine):
            line["chosen $"] = mine["final $"].iloc[0]
            line["chosen rank"] = int((runs["final $"] > mine["final $"].iloc[0]).sum()) + 1
        summary.append(line)

    runs = pd.DataFrame(rows)
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    runs.to_csv(out / "robustness.csv", index=False)
    print("SUMMARY")
    print(pd.DataFrame(summary).set_index("period").T.round(1).to_string())
    for name in grid:
        print(f"\nMEDIAN FINAL $ BY {name}")
        print(runs.pivot_table(index=name, columns="period", values="final $", aggfunc="median")
              .round(0).to_string())


if __name__ == "__main__":
    main()
