"""The engine: fill timing, costs, conservation of value and buy & hold."""
import numpy as np
import pandas as pd
import pytest

from engine import Broker, DoNothing, Market, Strategy, run_backtest

DATES = pd.date_range("2020-01-01", periods=6)


def bars(opens, closes, dates=DATES):
    return pd.DataFrame({"open": opens, "close": closes}, index=dates, dtype=float)


class Scripted(Strategy):
    """Returns the given target on the given dates, and records what it was shown."""

    def __init__(self, orders):
        self.orders = {pd.Timestamp(d): t for d, t in orders.items()}
        self.seen = []

    def on_bar(self, history):
        self.seen.append((history.date, history.closes("BTC")))
        return self.orders.get(history.date)


def two_assets():
    return Market({"BTC": bars([10, 11, 13, 15, 17, 19], [10.5, 12, 14, 16, 18, 20]),
                   "SPY": bars([100, 101, 102, 103, 104, 105], [100, 101, 102, 103, 104, 105])})


def test_orders_fill_at_the_next_bars_open():
    result = run_backtest(Scripted({"2020-01-02": {"BTC": 1.0}}), two_assets(), Broker(),
                          start=DATES[0], cash=1000)
    trade, = result.trades.itertuples()
    assert trade.time == pd.Timestamp("2020-01-03")    # decided on the 2nd, filled on the 3rd
    assert trade.price == 13                           # the 3rd's open, not the 2nd's close
    assert result.equity["2020-01-02"] == 1000


def test_strategy_only_sees_data_up_to_the_current_bar():
    strategy = Scripted({})
    market = two_assets()
    run_backtest(strategy, market, Broker(), start=DATES[0], cash=1000)
    for date, closes in strategy.seen:
        np.testing.assert_array_equal(closes, market.assets["BTC"]["close"][:date])


def test_order_for_a_closed_asset_waits_in_cash():
    spy = bars([100, 101, 104], [100, 101, 104], dates=DATES[[0, 1, 4]])
    market = Market({"BTC": two_assets().assets["BTC"], "SPY": spy})
    result = run_backtest(Scripted({"2020-01-02": {"SPY": 1.0}}), market, Broker(), start=DATES[0],
                          cash=1000, opening={"BTC": 1.0})
    assert list(result.trades["side"]) == ["BUY", "SELL", "BUY"]
    assert result.trades["time"].iloc[1] == DATES[2]      # BTC trades every day
    assert result.trades["time"].iloc[2] == DATES[4]      # SPY opens again two days later
    assert result.equity[DATES[2]] == result.equity[DATES[3]] == pytest.approx(1000 / 10.5 * 13)


def test_fee_and_slippage_math():
    result = run_backtest(Scripted({"2020-01-01": {"BTC": 1.0}, "2020-01-03": {}}), two_assets(),
                          Broker(fee=0.01, slippage=0.02), start=DATES[0], cash=1000)
    buy, sell = result.trades.itertuples()
    assert buy.price == pytest.approx(11 * 1.02)
    assert buy.fee == pytest.approx(10)
    assert buy.qty == pytest.approx(990 / (11 * 1.02))
    assert sell.price == pytest.approx(15 * 0.98)
    assert sell.fee == pytest.approx(buy.qty * 15 * 0.98 * 0.01)
    assert result.equity.iloc[-1] == pytest.approx(buy.qty * 15 * 0.98 * 0.99)


@pytest.mark.parametrize("fee,slippage", [(0.0, 0.0), (0.005, 0.0), (0.0, 0.003), (0.009, 0.004)])
def test_value_is_conserved_apart_from_costs(fee, slippage):
    """Replaying the ledger: every change in value comes from prices moving, fees or slippage."""
    rng = np.random.default_rng(3)
    dates = pd.date_range("2020-01-01", periods=60)
    assets = {name: bars(rng.uniform(50, 150, 60), rng.uniform(50, 150, 60), dates) for name in ("BTC", "SPY")}
    targets = [{"BTC": 1.0}, {"SPY": 1.0}, {"BTC": 0.5, "SPY": 0.5}, {"BTC": 0.25}, {}]
    orders = {d: targets[rng.integers(len(targets))] for d in dates[::3]}
    result = run_backtest(Scripted(orders), Market(assets), Broker(fee, slippage), start=dates[0], cash=10_000)

    cash, held, expected = 10_000.0, {"BTC": 0.0, "SPY": 0.0}, []
    for date in dates:
        value_before = cash + sum(held[a] * assets[a]["open"][date] for a in held)
        costs = 0.0
        for t in result.trades[result.trades["time"] == date].itertuples():
            sign = 1 if t.side == "BUY" else -1
            market_price = assets[t.asset]["open"][date]
            assert t.price == pytest.approx(market_price * (1 + sign * slippage))
            cash -= sign * t.qty * t.price + t.fee
            held[t.asset] += sign * t.qty
            costs += t.fee + t.qty * abs(t.price - market_price)
        value_after = cash + sum(held[a] * assets[a]["open"][date] for a in held)
        assert value_after == pytest.approx(value_before - costs)
        assert cash >= -1e-6
        expected.append(cash + sum(held[a] * assets[a]["close"][date] for a in held))
    np.testing.assert_allclose(result.equity.to_numpy(), expected)
    assert len(result.trades) > 10


def test_do_nothing_matches_buy_and_hold_exactly():
    market = two_assets()
    result = run_backtest(DoNothing(), market, Broker(fee=0.001), start=DATES[1], cash=10_000,
                          opening={"BTC": 1.0})
    close = market.assets["BTC"]["close"][DATES[1]:]
    pd.testing.assert_series_equal(result.equity, 10_000 * (1 - 0.001) * close / close.iloc[0],
                                   check_names=False, check_freq=False, rtol=1e-15)
    assert len(result.trades) == 1
