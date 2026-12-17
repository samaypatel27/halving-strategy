"""The halving strategy on the engine: matches the golden outputs, and never looks ahead."""
import json
from pathlib import Path

import pandas as pd
import pytest

from engine import Broker, Market, run_backtest
from halving import runner
from halving.data import load_config, price_files
from halving.strategy import HalvingStrategy
from run_backtest import build_report, final_values
from test_no_lookahead import toy_prices

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "golden"


@pytest.fixture(scope="module")
def engine_results():
    config = load_config(ROOT / "config.yaml")
    results = runner.run(config, price_files(config, ROOT, snapshot=True), fills="prev_close")
    results["report"] = build_report(config, results)
    results["final_values"] = final_values(results, config["backtest"]["test_start"])
    return results


def test_engine_matches_golden_signals_and_report(engine_results):
    assert engine_results["signals"].to_csv(lineterminator="\n") == (GOLDEN / "signals.csv").read_text("utf-8")
    assert engine_results["report"] == (GOLDEN / "stdout.txt").read_text("utf-8")


def test_engine_matches_golden_positions_and_final_values(engine_results):
    daily = pd.read_csv(GOLDEN / "daily.csv", index_col=0, parse_dates=True)
    assert (engine_results["daily"]["position"] == daily["position"]).all()
    golden = json.loads((GOLDEN / "final_values.json").read_text("utf-8"))
    for name, expected in golden["stats"].items():
        actual = engine_results["final_values"]["stats"][name]
        for key in ("final $", "total return %", "per year %", "max drawdown %"):
            assert actual[key] == pytest.approx(expected[key], rel=1e-12), (name, key)


def engine_signals(data, dxy):
    """The full strategy with short windows, run through the engine."""
    strategy = HalvingStrategy(
        test_start="2018-06-04", halvings=["2018-03-01", "2020-05-11"], sma_weeks=4, ema_weeks=4,
        weeks_to_buy=2, pi_fast=10, pi_slow=40, pi_multiplier=1.1, sell_window_months=(9, None),
        window_applies_to="all", btc_ma_weeks=20, dxy_ma_weeks=4, vol_weeks=4, vol_normal_weeks=8,
        bottom_rule="B", park=None)
    result = run_backtest(strategy, Market({"BTC": data}, {"DXY": dxy}), Broker(fee=0.001),
                          start="2018-06-04", cash=10_000, opening={"BTC": 1.0})
    return result, strategy.reasons


@pytest.mark.parametrize("factor", [0.01, 100.0], ids=["crash", "surge"])
def test_engine_strategy_does_not_look_ahead(factor):
    data, dxy = toy_prices()
    base, reasons = engine_signals(data, dxy)
    assert {r.split(" (")[0] for r in reasons.values()} == {"Band buy", "Band sell", "Pi Cycle Top sell",
                                                           "Bottom buy"}
    for day in reasons:                               # cut right after each signal
        later = data.index > day
        changed, changed_dxy = data.copy(), dxy.copy()
        changed.loc[later] *= factor
        changed_dxy[later] *= factor
        result, new_reasons = engine_signals(changed, changed_dxy)
        assert new_reasons.get(day) == reasons[day], f"signal on {day.date()} used later prices"
        pd.testing.assert_frame_equal(result.targets[:day], base.targets[:day])
        pd.testing.assert_series_equal(result.equity[:day], base.equity[:day])
