"""Run the halving-cycle backtest, print the report and show the charts."""
import argparse
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

from halving.backtest import backtest, buy_hold
from halving.data import load_btc, load_close, load_config, park_returns, price_files, require_files
from halving.indicators import bottom_check_series, pi_cycle, weekly_bands
from halving.stats import (bottom_runs, bottom_table, cycle_table, monte_carlo, pi_top_table, signal_table,
                           stats)
from halving.strategy import band_pi_positions

ROOT = Path(__file__).resolve().parents[1]


def run(config, files):
    """Compute everything from the price files in `files` (from halving.data.price_files).
    Does not download or plot."""
    band, bt = config["band"], config["backtest"]
    pi_cfg, window, bottom = config["pi_cycle"], config["sell_window"], config["bottom_buy"]
    test_start, fee, start_cash = bt["test_start"], bt["fee"], bt["start_cash"]
    halvings = pd.to_datetime(config["halvings"])
    months = tuple(window["months"])

    data = load_btc(files["btc"])
    close = data["close"]
    if bt["park"] == "sp500":
        park_ret, park_name = park_returns(close.index, load_close(files["spy"])), "S&P 500"
    else:
        park_ret, park_name = park_returns(close.index), "cash"

    weekly = weekly_bands(data, band["sma_weeks"], band["ema_weeks"])
    pi = pi_cycle(close, pi_cfg["fast"], pi_cfg["slow"], pi_cfg["multiplier"])
    checks = bottom_check_series(weekly, load_close(files["dxy"]), bottom["btc_ma_weeks"],
                                 bottom["dxy_ma_weeks"], bottom["vol_weeks"], bottom["vol_normal_weeks"])

    def simulate(use_pi, use_window=False, use_bottom=False):
        pos, reasons = band_pi_positions(
            close.index, weekly, pi.cross, halvings, test_start=test_start,
            weeks_to_buy=band["weeks_above_to_buy"], sell_window_months=months,
            window_applies_to=window["applies_to"], use_pi=use_pi, use_window=use_window,
            use_bottom=use_bottom, checks=checks, bottom_rule=bottom["rule"],
            btc_ma_weeks=bottom["btc_ma_weeks"])
        eq, trades = backtest(close, pos, park_ret, start=test_start, fee=fee, start_cash=start_cash)
        return pos, reasons, eq, trades

    _, _, eq_band, trades_band = simulate(use_pi=False)
    _, _, eq_pi, trades_pi = simulate(use_pi=pi_cfg["enabled"])
    _, _, eq_win, trades_win = simulate(use_pi=pi_cfg["enabled"], use_window=True)
    pos, reasons, eq, trades = simulate(use_pi=pi_cfg["enabled"], use_window=True, use_bottom=bottom["enabled"])
    bh = buy_hold(close, start=test_start, fee=fee, start_cash=start_cash)

    name_win = (("Band + Pi Cycle" if pi_cfg["enabled"] else "Band")
                + (" (Pi in window)" if window["applies_to"] == "pi" else " (sell window)"))
    name_full = name_win + (f" + bottom buy ({bottom['rule']})" if bottom["enabled"] else "")
    columns = {name_full: stats(eq, start_cash)}
    if bottom["enabled"]:
        columns[name_win] = stats(eq_win, start_cash)
    columns.update({"Band + Pi Cycle (no window)": stats(eq_pi, start_cash),
                    "Band only": stats(eq_band, start_cash), "Buy & hold": stats(bh, start_cash)})

    mc = monte_carlo(pos, close, park_ret, test_start=test_start, sims=config["monte_carlo"]["sims"],
                     seed=config["monte_carlo"]["seed"], fee=fee, start_cash=start_cash)
    sig = signal_table(pos, close, reasons, test_start)
    daily = pd.DataFrame({"position": pos, "equity": eq.reindex(pos.index)})
    daily.index.name = "date"
    cycles = cycle_table(eq, bh, eq_band, config["report"]["cycles"])
    chk = bottom_table(checks, weekly, bottom["rule"])

    results = {
        "close": close, "weekly": weekly, "pi": pi, "halvings": halvings, "checks": checks, "chk": chk,
        "pos": pos, "reasons": reasons, "eq": eq, "eq_band": eq_band, "eq_pi": eq_pi, "eq_win": eq_win,
        "bh": bh, "mc": mc, "signals": sig, "daily": daily, "columns": columns, "cycles": cycles,
        "trades": {"band": trades_band, "pi": trades_pi, "window": trades_win, "full": trades},
        "park_name": park_name,
    }
    results["final_values"] = final_values(results, test_start)
    results["report"] = build_report(config, results)
    return results


def final_values(r, test_start):
    """The numbers compared against golden/final_values.json."""
    mc = r["mc"]
    return {
        "stats": {name: {k: float(v) for k, v in s.items()} for name, s in r["columns"].items()},
        "trades": r["trades"],
        "days_out": int((r["pos"][r["pos"].index >= pd.Timestamp(test_start)] == 0).sum()),
        "cycles": r["cycles"].to_dict(orient="records"),
        "monte_carlo": None if mc is None else {
            "beat_pct": float((mc["final"] < r["eq"].iloc[-1]).mean() * 100),
            "beat_bh_pct": float((mc["final"] > r["bh"].iloc[-1]).mean() * 100),
            "median": float(pd.Series(mc["final"]).median()),
            "p5": float(pd.Series(mc["final"]).quantile(0.05)),
            "p95": float(pd.Series(mc["final"]).quantile(0.95))},
    }


def build_report(config, r):
    """The printed text report."""
    band, bt, pi_cfg = config["band"], config["backtest"], config["pi_cycle"]
    window, bottom = config["sell_window"], config["bottom_buy"]
    test_start, park_name = bt["test_start"], r["park_name"]
    close, pos, eq, bh, mc, sig = r["close"], r["pos"], r["eq"], r["bh"], r["mc"], r["signals"]
    lo, hi = window["months"]
    w = (f"{lo}+ months after a halving (until the next halving)" if hi is None
         else f"{lo}-{hi} months after a halving")
    out = []

    out.append(
        f"TEST PERIOD {test_start} to {close.index[-1].date()}  |  band = {band['sma_weeks']}-week SMA + "
        f"{band['ema_weeks']}-week EMA, buy after {band['weeks_above_to_buy']} weekly opens above, "
        f"sell on 1 weekly open below"
        + (f", plus Pi Cycle Top sell ({pi_cfg['fast']}d SMA crosses above {pi_cfg['multiplier']}x "
           f"{pi_cfg['slow']}d SMA)" if pi_cfg["enabled"] else "")
        + ("; the Pi Cycle sell" if window["applies_to"] == "pi" else "; ALL sells") + f" only count {w}"
        + (f"; bottom buy rule {bottom['rule']} after the first sell of each cycle" if bottom["enabled"] else "")
        + f", fee {bt['fee'] * 100:.1f}%, money parked in {park_name} while out of Bitcoin")
    out.append(pd.DataFrame(r["columns"]).round(2).to_string())
    out.append(f"The sell window changes the result by ${r['eq_win'].iloc[-1] - r['eq_pi'].iloc[-1]:,.0f} "
               f"vs band + Pi Cycle with no window")
    if bottom["enabled"]:
        buys = [d for d, reason in r["reasons"].items() if reason.startswith("Bottom")]
        bought = ("bought on " + ", ".join(str((d + pd.Timedelta(days=1)).date()) for d in buys)
                  if buys else "it never triggered in the test period")
        out.append(f"The bottom buy adds ${eq.iloc[-1] - r['eq_win'].iloc[-1]:,.0f} on top of that ({bought})")
    days_out = (pos[pos.index >= pd.Timestamp(test_start)] == 0).sum()
    out.append(f"Trades: {r['trades']['full']}   |   days out of Bitcoin (in {park_name}): {days_out}")

    out.append("\nEACH CYCLE SEPARATELY")
    out.append(r["cycles"].round(1).to_string(index=False))

    out.append(f"\nEVERY SIGNAL IN THE TEST PERIOD (after the first buy on {test_start})")
    out.append(sig.to_string() if len(sig) else "  none - it held Bitcoin the whole time")

    tops = pi_top_table(close, r["pi"].cross, r["halvings"], tuple(window["months"]),
                        config["report"]["pi_top_window_days"])
    out.append("\nEVERY PI CYCLE TOP SIGNAL IN THE WHOLE DATA SET (negative 'days from top' = fired before the top)")
    out.append(tops.to_string(index=False) if len(tops) else "  none")

    runs = bottom_runs(r["chk"], r["weekly"])
    out.append(f"\nWEEKS WHERE THE BOTTOM RULE ({bottom['rule']}) PASSES, grouped into stretches (the strategy "
               "only acts on it after the first sell of a cycle, while out of Bitcoin)")
    out.append(runs.to_string(index=False) if len(runs) else "  none")

    if mc is None:
        out.append("The strategy never left Bitcoin in the test period, so there is no timing to test.")
    else:
        final, lengths = mc["final"], mc["out_lengths"]
        out.append(f"RANDOM-TIMING TEST: {len(final)} fake strategies with the same {len(lengths)} period(s) out "
                   f"of Bitcoin ({sum(lengths)} days in {park_name}) placed at random dates")
        out.append(f"  The band strategy beat {(final < eq.iloc[-1]).mean() * 100:.2f}% of them.  "
                   "(95%+ = timing likely real; around 50% = no better than luck)")
        out.append(f"  Random strategies that beat buy & hold: {(final > bh.iloc[-1]).mean() * 100:.2f}%")
        median, p5, p95 = (pd.Series(final).quantile(q) for q in (0.5, 0.05, 0.95))
        out.append(f"  Random: median ${median:,.0f}, middle 90% ${p5:,.0f} to ${p95:,.0f}  |  "
                   f"band strategy ${eq.iloc[-1]:,.0f}  |  buy & hold ${bh.iloc[-1]:,.0f}")
    return "".join(line + "\n" for line in out)


def make_figures(config, r):
    from halving import plots

    band, bt, pi_cfg, bottom = config["band"], config["backtest"], config["pi_cycle"], config["bottom_buy"]
    months = tuple(config["sell_window"]["months"])
    return [
        plots.plot_pi_cycle(r["close"], r["pi"], r["halvings"], months, fast=pi_cfg["fast"],
                            slow=pi_cfg["slow"], multiplier=pi_cfg["multiplier"]),
        plots.plot_bottom(r["close"], r["weekly"], r["checks"].btc_ma, r["chk"], r["reasons"], r["halvings"],
                          btc_ma_weeks=bottom["btc_ma_weeks"], rule=bottom["rule"]),
        plots.plot_results(r["close"], r["weekly"], r["pos"], r["signals"], r["eq"], r["bh"], r["mc"],
                           r["halvings"], test_start=bt["test_start"], sma_weeks=band["sma_weeks"],
                           ema_weeks=band["ema_weeks"], park_name=r["park_name"], start_cash=bt["start_cash"]),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=ROOT / "config.yaml", type=Path)
    parser.add_argument("--data-dir", type=Path, help="folder of the live Parquet files (default: config data.dir)")
    parser.add_argument("--snapshot", action="store_true",
                        help="use the frozen CSVs golden/ was made from instead of the live data")
    parser.add_argument("--no-plots", action="store_true", help="print the report only")
    parser.add_argument("--save-plots", type=Path, metavar="DIR", help="save the charts as PNGs instead of showing them")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    config = load_config(args.config)
    files = price_files(config, args.config.resolve().parent, snapshot=args.snapshot, data_dir=args.data_dir)
    require_files(files)
    results = run(config, files)
    print(results["report"], end="")

    if args.no_plots:
        return
    import matplotlib
    if args.save_plots:
        matplotlib.use("Agg")
    figures = make_figures(config, results)
    if args.save_plots:
        args.save_plots.mkdir(parents=True, exist_ok=True)
        for i, fig in enumerate(figures, 1):
            fig.savefig(args.save_plots / f"chart_{i}.png", dpi=80)
    else:
        import matplotlib.pyplot as plt
        plt.show()


if __name__ == "__main__":
    main()
