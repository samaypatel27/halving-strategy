"""Account value over time."""
import numpy as np
import pandas as pd


def backtest(close, pos, park_ret, *, start, end=None, fee, start_cash):
    """Returns (equity curve, number of trades).

    What we hold after day t's close earns day t+1's move; a fee is paid on every switch.
    `park_ret` is the daily return earned while out of Bitcoin, aligned with `close`.
    """
    sel = (close.index >= pd.Timestamp(start)) & (close.index < pd.Timestamp(end or "2100-01-01"))
    c = close[sel]
    p = pos[sel].to_numpy()
    ret = c.pct_change().fillna(0).to_numpy()
    park = park_ret[sel]
    park[0] = 0.0
    held = np.r_[p[0], p[:-1]]
    value, trades = start_cash * (1 - fee * p[0]), int(p[0])
    eq = np.empty(len(c))
    for t in range(len(c)):
        value *= 1 + (ret[t] if held[t] else park[t])        # Bitcoin's move, or the parking spot's
        if t > 0 and p[t] != p[t - 1]:
            value *= 1 - fee
            trades += 1
        eq[t] = value
    return pd.Series(eq, index=c.index), trades


def buy_hold(close, *, start, end=None, fee, start_cash):
    sel = (close.index >= pd.Timestamp(start)) & (close.index < pd.Timestamp(end or "2100-01-01"))
    c = close[sel]
    return start_cash * (1 - fee) * c / c.iloc[0]
