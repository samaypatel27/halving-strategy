"""The data behind the dashboard's three pages (account, signals, settings), as JSON-ready dicts.

Signals come from the same strategy and engine run as the backtest and the paper-trading bot, so what the
dashboard shows is exactly what the bot acts on.
"""
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from engine import DoNothing
from engine.history import History
from halving import runner
from halving.paper.trader import read_state
from halving.settings import EDITABLE, apply, current
from halving.stats import stats
from halving.strategy import in_sell_window


def day(ts):
    return None if ts is None or pd.isna(ts) else str(pd.Timestamp(ts).date())


def series(s):
    """A Series as [[date, value], ...]."""
    return [[day(d), float(v)] for d, v in s.dropna().items()]


# ---------------------------------------------------------------- the strategy run

def run_strategy(config, files):
    market, btc = runner.load_market(config, files, fills="next_open")
    strategy = runner.make_strategy(config)
    result = runner.simulate(config, market, strategy)
    return market, btc, strategy, result


def holdings(targets):
    """What is held after each day's close: "BTC", "SPY" or "cash"."""
    return targets.idxmax(axis=1).where(targets.max(axis=1) > 0.5, "cash")


def signals(market, btc, strategy, result):
    """Every switch since the start, with what Bitcoin did until the next switch.

    A buy worked if Bitcoin rose until the next sell; a sell worked if Bitcoin was cheaper at the next buy
    (it avoided a fall). The last signal is still open and is measured to the latest close.
    """
    held = holdings(result.targets)
    days = list(held.index[held.ne(held.shift())][1:])
    rows = []
    for i, d in enumerate(days):
        trade = d + pd.Timedelta(days=1)
        price = market.price("BTC", trade, "open") or float(btc["close"].asof(d))
        if i + 1 < len(days):
            nxt = days[i + 1] + pd.Timedelta(days=1)
            later = market.price("BTC", nxt, "open") or float(btc["close"].asof(days[i + 1]))
        else:
            nxt, later = None, float(btc["close"].iloc[-1])
        action = "BUY" if held[d] == "BTC" else "SELL"
        move = later / price - 1
        rows.append({"decided": day(d), "trade_on": day(trade), "action": action, "to": held[d],
                     "reason": strategy.reasons.get(d, ""), "price": price, "until": day(nxt),
                     "btc_move_pct": move * 100, "open": nxt is None,
                     "worked": None if nxt is None else bool(move > 0 if action == "BUY" else move < 0)})
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r["reason"].split(" (")[0], {"signals": 0, "closed": 0, "worked": 0, "moves": []})
        k["signals"] += 1
        if not r["open"]:
            k["closed"] += 1
            k["worked"] += r["worked"]
            k["moves"].append(r["btc_move_pct"])
    summary = [{"kind": name, "signals": k["signals"], "closed": k["closed"], "worked": k["worked"],
                "avg_btc_move_pct": float(np.mean(k["moves"])) if k["moves"] else None}
               for name, k in kinds.items()]
    return rows, summary


def status(config, market, btc, strategy):
    """Where each signal stands after the last completed day."""
    today = btc.index[-1]
    close = btc["close"]
    band, pi, bottom = config["band"], config["pi_cycle"], config["bottom_buy"]
    months = config["sell_window"]["months"]
    halvings = pd.to_datetime(config["halvings"])

    weekly = strategy.weekly_closes
    sunday = today - pd.Timedelta(days=(today.day_of_week + 1) % 7)
    sma = float(np.mean(weekly[-band["sma_weeks"]:])) if len(weekly) >= band["sma_weeks"] else None
    lines = [strategy.ema] + ([sma] if sma is not None else [])
    top, bottom_line = max(lines), min(lines)
    last = weekly[-1]

    fast = float(close.iloc[-pi["fast"]:].mean())
    slow = float(pi["multiplier"] * close.iloc[-pi["slow"]:].mean())

    newest = halvings[halvings <= today].max()
    later = halvings[halvings > today]
    in_window = bool(in_sell_window(today, halvings, tuple(months)))
    hold_until = strategy.hold_until
    holding_through = hold_until is not None and (hold_until is pd.NaT or today < hold_until)

    strategy._read_dollar(History(market, today))
    ok, dollar_down, low_vol = strategy._bottom_checks(today)
    ma = float(np.mean(weekly[-bottom["btc_ma_weeks"]:]))
    dollar = [v for friday, v in strategy.dxy_weeks.items() if friday <= today][-bottom["dxy_ma_weeks"]:]
    vols = strategy.vols
    return {
        "data_through": day(today), "holding": "BTC" if strategy.holding else (strategy.park or "cash"),
        "band": {"week_closed": day(sunday), "weekly_close": last, "ema": strategy.ema, "sma": sma,
                 "top": top, "bottom": bottom_line,
                 "position": "above" if last > top else "below" if last < bottom_line else "inside",
                 "weeks_above": strategy.streak, "weeks_needed": band["weeks_above_to_buy"],
                 "needs_reset": strategy.need_reset},
        "pi_cycle": {"enabled": pi["enabled"], "fast": fast, "slow": slow, "fast_vs_slow_pct": fast / slow * 100,
                     "crossed": fast > slow},
        "sell_window": {"open": in_window, "halving": day(newest),
                        "opens_on": day(newest + pd.DateOffset(months=months[0])),
                        "closes_on": day(later.min()) if len(later) else None},
        "hold_through": {"active": holding_through,
                         "until": None if not holding_through or hold_until is pd.NaT else day(hold_until)},
        "bottom_buy": {"enabled": bottom["enabled"], "rule": bottom["rule"],
                       "armed": bool(bottom["enabled"] and not strategy.holding and strategy.sold_this_cycle
                                     and not strategy.bottom_used),
                       "used_this_cycle": strategy.bottom_used, "passes": bool(ok),
                       "below_long_average": bool(last < ma), "weekly_close": last, "long_average": ma,
                       "dollar_down": bool(dollar_down), "dollar": dollar[-1] if dollar else None,
                       "dollar_average": float(np.mean(dollar)) if dollar else None,
                       "low_volatility": bool(low_vol), "volatility": vols[-1] if vols else None,
                       "normal_volatility": float(np.mean(vols[-bottom["vol_normal_weeks"]:])) if vols else None},
    }


def signals_page(config, files):
    market, btc, strategy, result = run_strategy(config, files)
    hold = runner.simulate(config, market, DoNothing())
    rows, summary = signals(market, btc, strategy, result)
    cash = config["backtest"]["start_cash"]
    start = pd.Timestamp(config["backtest"]["test_start"])
    return {"status": status(config, market, btc, strategy), "signals": rows, "summary": summary,
            "start": day(start), "start_cash": cash,
            "strategy": stats(result.equity, cash), "buy_and_hold": stats(hold.equity, cash),
            "equity": series(result.equity), "buy_and_hold_equity": series(hold.equity),
            "btc": series(btc["close"][btc.index >= start])}


# ---------------------------------------------------------------- settings

def settings_page(base, effective):
    now, default = current(effective), current(base)
    return {"fields": [{"name": name, "label": label, "kind": kind.__name__,
                        "allowed": list(allowed) if allowed else None, "value": now[name], "default": default[name]}
                       for name, (_, kind, allowed, label) in EDITABLE.items()],
            "changed": {k: v for k, v in now.items() if v != default[k]}}


def _summary(config, files):
    market, btc, strategy, result = run_strategy(config, files)
    held = holdings(result.targets)
    cash = config["backtest"]["start_cash"]
    return market, {"stats": stats(result.equity, cash), "equity": series(result.equity),
                    "holding_now": held.iloc[-1], "switches": int(held.ne(held.shift()).sum() - 1)}


def test_settings(effective, files, values):
    """The backtest with the current settings and with `values` changed, side by side."""
    proposed = apply(effective, values)
    market, now = _summary(effective, files)
    _, new = _summary(proposed, files)
    hold = runner.simulate(effective, market, DoNothing()).equity
    cash = effective["backtest"]["start_cash"]
    return {"current": now, "proposed": new, "buy_and_hold": {"stats": stats(hold, cash), "equity": series(hold)},
            "changes_holding_now": now["holding_now"] != new["holding_now"]}


# ---------------------------------------------------------------- account

def _rows(db, sql):
    return [dict(r) for r in db.execute(sql)]


def account_page(db_path, client=None, symbols=None, error=None):
    """Live balances from Alpaca (if it can be reached) and the bot's history from its log."""
    page = {"alpaca": None, "alpaca_error": error, "runs": [], "orders": [], "pending": []}
    if client is not None:
        try:
            state = read_state(client, symbols)
            page["alpaca"] = {
                "account": state.number, "value": state.equity, "cash": state.cash,
                "market_open": state.market_open,
                "positions": [{k: p.get(k) for k in ("symbol", "qty", "market_value", "avg_entry_price",
                                                       "current_price", "unrealized_pl", "unrealized_plpc")}
                              for p in state.positions]}
        except Exception as e:
            page["alpaca_error"] = f"{type(e).__name__}: {e}"
    if Path(db_path).exists():
        db = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            page["runs"] = _rows(db, "SELECT * FROM runs ORDER BY id DESC")
            page["orders"] = _rows(db, "SELECT * FROM orders ORDER BY id DESC")
            page["pending"] = _rows(db, "SELECT * FROM pending WHERE status = 'open' ORDER BY id")
        finally:
            db.close()
    return page
