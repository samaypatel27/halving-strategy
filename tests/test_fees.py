"""Fee math on one buy and one sell."""
import numpy as np
import pandas as pd
import pytest

from halving.backtest import backtest


def test_one_buy_and_one_sell():
    dates = pd.date_range("2020-01-01", periods=4)
    close = pd.Series([100.0, 110.0, 120.0, 130.0], index=dates)
    pos = pd.Series([1, 1, 0, 0], index=dates)      # buy at day 1's close, sell at day 3's close
    eq, trades = backtest(close, pos, np.zeros(4), start="2020-01-01", fee=0.001, start_cash=10_000)

    assert trades == 2
    assert eq.iloc[0] == pytest.approx(10_000 * 0.999)
    # Bought at 100, sold at 120; the later move to 130 is missed.
    assert eq.iloc[-1] == pytest.approx(10_000 * 0.999 * 1.2 * 0.999)
