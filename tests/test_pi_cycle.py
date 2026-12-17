"""The Pi Cycle signal fires on the exact day of a known cross."""
import pandas as pd

from halving.indicators import pi_cycle


def test_fires_only_on_the_day_of_the_cross():
    close = pd.Series(100.0, index=pd.date_range("2020-01-01", periods=20))
    close["2020-01-12"] = 1000.0
    # fast = 1-day average, slow line = 2 x 4-day average. On the spike day: 1000 > 2 x 325.
    pi = pi_cycle(close, fast=1, slow=4, multiplier=2)
    assert list(close.index[pi.cross]) == [pd.Timestamp("2020-01-12")]


def test_staying_above_does_not_fire_again():
    close = pd.Series([100.0] * 5 + [1000.0, 10000.0], index=pd.date_range("2020-01-01", periods=7))
    pi = pi_cycle(close, fast=1, slow=4, multiplier=2)
    assert (pi.fast.iloc[5:] > pi.slow.iloc[5:]).all()
    assert list(close.index[pi.cross]) == [pd.Timestamp("2020-01-06")]
