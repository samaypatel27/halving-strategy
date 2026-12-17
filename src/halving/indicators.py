"""Weekly band, Pi Cycle Top and bottom-buy checks."""
from typing import NamedTuple

import numpy as np
import pandas as pd


def weekly_bands(data, sma_weeks, ema_weeks):
    """Weekly candles (weeks run Monday to Sunday, UTC) with the support band.

    At the OPEN of a week we only know the averages of the weeks that have already finished,
    so this week's open is compared with LAST week's band (no peeking ahead).
    """
    weekly = data.resample("W-MON", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    weekly["sma"] = weekly["close"].rolling(sma_weeks).mean()
    weekly["ema"] = weekly["close"].ewm(span=ema_weeks, adjust=False).mean()
    weekly["band_top"] = weekly[["sma", "ema"]].max(axis=1).shift(1)
    weekly["band_bottom"] = weekly[["sma", "ema"]].min(axis=1).shift(1)
    weekly["above"] = weekly["open"] > weekly["band_top"]
    weekly["below"] = weekly["open"] < weekly["band_bottom"]
    return weekly.dropna(subset=["band_top"])


class PiCycle(NamedTuple):
    fast: pd.Series        # short SMA of daily closes
    slow: pd.Series        # multiplier x long SMA
    cross: np.ndarray      # True on the day the fast line crosses above the slow line


def pi_cycle(close, fast, slow, multiplier):
    """SELL signal = fast line crosses above slow line at a daily close (yesterday <=, today >)."""
    pi_fast = close.rolling(fast).mean()
    pi_slow = multiplier * close.rolling(slow).mean()
    cross = ((pi_fast > pi_slow) & (pi_fast.shift(1) <= pi_slow.shift(1))).to_numpy()
    return PiCycle(pi_fast, pi_slow, cross)


class BottomChecks(NamedTuple):
    check1: pd.Series      # weekly close below the long average (indexed by the Monday the week started)
    dxy_down: pd.Series    # check 2: dollar below its average (indexed by Friday)
    check3: pd.Series      # volatility below normal
    btc_ma: pd.Series      # the long average used by check 1


def bottom_check_series(weekly, dxy, btc_ma_weeks, dxy_ma_weeks, vol_weeks, vol_normal_weeks):
    dxy_wk = dxy.resample("W-FRI").last().dropna()           # Friday closes (the dollar doesn't trade weekends)
    dxy_ma = dxy_wk.rolling(dxy_ma_weeks).mean()
    dxy_down = (dxy_wk < dxy_ma) & dxy_ma.notna()

    btc_ma = weekly["close"].rolling(btc_ma_weeks).mean()
    check1 = (weekly["close"] < btc_ma) & btc_ma.notna()
    wk_ret = np.log(weekly["close"]).diff()
    vol = wk_ret.rolling(vol_weeks).std()
    vol_normal = vol.rolling(vol_normal_weeks).mean()
    check3 = (vol < vol_normal) & vol_normal.notna()
    return BottomChecks(check1, dxy_down, check3, btc_ma)


def dollar_down(dxy_down, week):
    """Check 2 for the BTC week that started on Monday `week` (it closed on Sunday, week + 6 days)."""
    sunday = week + pd.Timedelta(days=6)
    return bool(dxy_down.asof(sunday)) if sunday >= dxy_down.index[0] else False


def bottom_checks(done_wk, checks, rule):
    """(rule passes, check1, check2, check3) for the finished week that started on Monday `done_wk`."""
    c1 = bool(checks.check1.get(done_wk, False))
    c2 = dollar_down(checks.dxy_down, done_wk)
    c3 = bool(checks.check3.get(done_wk, False))
    ok = (c1 and c2 and c3) if rule == "A" else (c1 and (c2 or c3))
    return ok, c1, c2, c3
