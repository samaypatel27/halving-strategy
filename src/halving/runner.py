"""Run the halving strategy, and the versions it is compared with, on the engine."""
import copy

import pandas as pd

from engine import Broker, DoNothing, Market, run_backtest
from halving.data import load_btc, load_close, park_returns, read_prices
from halving.indicators import bottom_check_series, pi_cycle, weekly_bands
from halving.stats import bottom_table, cycle_table, monte_carlo, signal_table, stats
from halving.strategy import HalvingStrategy

FILLS = ("next_open", "prev_close")


def _previous_close_bars(close):
    """Bars whose open is the previous close, so a next-open fill happens at the deciding price."""
    return pd.DataFrame({"open": close.shift(1).fillna(close), "close": close})


def load_market(config, files, fills="next_open"):
    """Returns (market, daily BTC candles). `files` comes from halving.data.price_files.

    fills="next_open": real opens; SPY trades only on stock market days.
    fills="prev_close": every open is the previous close (the original script's prices), and SPY is
    carried over weekends. Used by the golden test.
    """
    if fills not in FILLS:
        raise ValueError(f"fills must be one of {FILLS}, not {fills!r}")
    btc = load_btc(files["btc"])
    exact = fills == "prev_close"
    assets = {"BTC": _previous_close_bars(btc["close"]) if exact else btc[["open", "close"]]}
    if config["backtest"]["park"] == "sp500":
        if exact:
            spy = load_close(files["spy"])
            spy = spy.reindex(btc.index.union(spy.index)).ffill().reindex(btc.index).dropna()
            assets["SPY"] = _previous_close_bars(spy)
        else:
            spy = read_prices(files["spy_ohlc"])[["open", "close"]]
            assets["SPY"] = spy[(spy.index >= btc.index[0]) & (spy.index <= btc.index[-1])]
    return Market(assets, {"DXY": load_close(files["dxy"])}), btc


def for_period(config, name):
    """A copy of the config covering one of the experiment periods."""
    config = copy.deepcopy(config)
    start, end = config["experiments"]["periods"][name]
    config["backtest"]["test_start"], config["backtest"]["test_end"] = start, end
    config["report"]["cycles"] = [[name, start, end]]
    return config


def make_strategy(config, *, use_pi=None, use_window=True, use_bottom=None):
    band, pi, window, bottom = (config[k] for k in ("band", "pi_cycle", "sell_window", "bottom_buy"))
    return HalvingStrategy(
        test_start=config["backtest"]["test_start"], halvings=config["halvings"],
        sma_weeks=band["sma_weeks"], ema_weeks=band["ema_weeks"], weeks_to_buy=band["weeks_above_to_buy"],
        pi_fast=pi["fast"], pi_slow=pi["slow"], pi_multiplier=pi["multiplier"],
        sell_window_months=window["months"], window_applies_to=window["applies_to"],
        btc_ma_weeks=bottom["btc_ma_weeks"], dxy_ma_weeks=bottom["dxy_ma_weeks"],
        vol_weeks=bottom["vol_weeks"], vol_normal_weeks=bottom["vol_normal_weeks"], bottom_rule=bottom["rule"],
        use_pi=pi["enabled"] if use_pi is None else use_pi, use_window=use_window,
        use_bottom=bottom["enabled"] if use_bottom is None else use_bottom,
        park="SPY" if config["backtest"]["park"] == "sp500" else None)


def simulate(config, market, strategy, opening=None):
    bt = config["backtest"]
    broker = Broker(config["broker"]["fee"], config["broker"]["slippage"])
    return run_backtest(strategy, market, broker, start=bt["test_start"], end=bt["test_end"],
                        cash=bt["start_cash"], opening={"BTC": 1.0} if opening is None else opening)


def run(config, files, fills="next_open", with_monte_carlo=True):
    """The full comparison, in the shape scripts/run_backtest.py reports on."""
    bt, bottom = config["backtest"], config["bottom_buy"]
    pi_on, start_cash = config["pi_cycle"]["enabled"], bt["start_cash"]
    start = pd.Timestamp(bt["test_start"])
    market, btc = load_market(config, files, fills)
    if bt["test_end"] is not None:
        btc = btc[btc.index < pd.Timestamp(bt["test_end"])]
    close = btc["close"]

    def variant(**flags):
        strategy = make_strategy(config, **flags)
        return strategy, simulate(config, market, strategy)

    _, band_only = variant(use_pi=False, use_window=False, use_bottom=False)
    _, any_time = variant(use_pi=pi_on, use_window=False, use_bottom=False)
    _, windowed = variant(use_pi=pi_on, use_bottom=False)
    strategy, full = variant()
    hold = simulate(config, market, DoNothing())

    pos = full.targets["BTC"].round().astype(int).reindex(close.index).fillna(1).astype(int)
    eq, bh = full.equity, hold.equity
    name_win = (("Band + Pi Cycle" if pi_on else "Band")
                + (" (Pi in window)" if config["sell_window"]["applies_to"] == "pi" else " (sell window)"))
    name_full = name_win + (f" + bottom buy ({bottom['rule']})" if bottom["enabled"] else "")
    columns = {name_full: stats(eq, start_cash)}
    if bottom["enabled"]:
        columns[name_win] = stats(windowed.equity, start_cash)
    columns.update({"Band + Pi Cycle (no window)": stats(any_time.equity, start_cash),
                    "Band only": stats(band_only.equity, start_cash), "Buy & hold": stats(bh, start_cash)})

    if bt["park"] == "sp500":
        spy = market.assets["SPY"]["close"] if fills == "next_open" else load_close(files["spy"])
        park_ret, park_name = park_returns(close.index, spy), "S&P 500"
    else:
        park_ret, park_name = park_returns(close.index), "cash"
    mc = None
    if with_monte_carlo:
        mc = monte_carlo(pos, close, park_ret, test_start=start, sims=config["monte_carlo"]["sims"],
                         seed=config["monte_carlo"]["seed"], fee=config["broker"]["fee"]["BTC"],
                         start_cash=start_cash)

    halvings = pd.to_datetime(config["halvings"])
    weekly = weekly_bands(btc, config["band"]["sma_weeks"], config["band"]["ema_weeks"])
    checks = bottom_check_series(weekly, market.series["DXY"], bottom["btc_ma_weeks"], bottom["dxy_ma_weeks"],
                                 bottom["vol_weeks"], bottom["vol_normal_weeks"])
    daily = pd.DataFrame({"position": pos, "equity": eq.reindex(pos.index)})
    daily.index.name = "date"
    cycles = [(n, a, b) for n, a, b in config["report"]["cycles"]
              if len(eq[(eq.index >= a) & (eq.index < (b or "2100-01-01"))]) > 1]
    pi_cfg = config["pi_cycle"]
    return {
        "close": close, "weekly": weekly, "pi": pi_cycle(close, pi_cfg["fast"], pi_cfg["slow"], pi_cfg["multiplier"]),
        "halvings": halvings, "checks": checks, "chk": bottom_table(checks, weekly, bottom["rule"]),
        "pos": pos, "reasons": strategy.reasons, "eq": eq, "eq_band": band_only.equity,
        "eq_pi": any_time.equity, "eq_win": windowed.equity, "bh": bh, "mc": mc,
        "signals": signal_table(pos, close, strategy.reasons, start), "daily": daily, "columns": columns,
        "cycles": cycle_table(eq, bh, band_only.equity, cycles), "trade_log": full.trades,
        "trades": {"band": len_switches(band_only), "pi": len_switches(any_time),
                   "window": len_switches(windowed), "full": len_switches(full)},
        "park_name": park_name,
    }


def len_switches(result):
    """Trades as the original script counts them: one per move between Bitcoin and the parking spot."""
    held = result.targets["BTC"].round()
    return int((held.diff().fillna(0) != 0).sum()) + int(held.iloc[0])
