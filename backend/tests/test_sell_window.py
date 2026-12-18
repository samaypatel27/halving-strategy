"""No sells in the first 9 months after a halving."""
import numpy as np
import pandas as pd

from halving.indicators import pi_cycle, weekly_bands
from halving.strategy import band_pi_positions

HALVINGS = pd.to_datetime(["2019-07-01", "2021-07-05"])


def toy_data():
    """A price that swings up and down every few months, so there is always something to sell."""
    dates = pd.date_range("2019-01-07", "2023-01-01", freq="D")
    close = 1000 + 600 * np.sin(np.arange(len(dates)) / 20)
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close}, index=dates)


def sell_days(use_window):
    data = toy_data()
    pos, _ = band_pi_positions(
        data.index, weekly_bands(data, 3, 3), pi_cycle(data["close"], 5, 30, 1.2).cross, HALVINGS,
        test_start="2019-07-01", weeks_to_buy=2, sell_window_months=(9, None), window_applies_to="all",
        use_pi=True, use_window=use_window)
    return pos.index[pos.diff() == -1]


def in_first_9_months(days):
    return [d for d in days for h in HALVINGS if h <= d < h + pd.DateOffset(months=9)]


def test_no_sells_in_first_9_months_after_a_halving():
    assert in_first_9_months(sell_days(use_window=True)) == []


def test_toy_data_would_sell_there_without_the_window():
    """Guards the test above against passing only because nothing ever tried to sell."""
    days = in_first_9_months(sell_days(use_window=False))
    for h in HALVINGS:
        assert any(h <= d < h + pd.DateOffset(months=9) for d in days)
    assert len(sell_days(use_window=True)) > 0
