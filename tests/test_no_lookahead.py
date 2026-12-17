"""Changing prices after a date must not change signals before it."""
import numpy as np
import pandas as pd
import pytest

from halving.indicators import bottom_check_series, pi_cycle, weekly_bands
from halving.strategy import band_pi_positions

DATES = pd.date_range("2018-01-01", "2022-12-31", freq="D")


def toy_prices():
    rng = np.random.default_rng(1)
    swing = np.sin(np.arange(len(DATES)) / 60)
    close = 1000 * np.exp(0.6 * swing + np.cumsum(rng.normal(0, 0.01, len(DATES))))
    data = pd.DataFrame({"open": np.r_[close[0], close[:-1]], "high": close, "low": close, "close": close},
                        index=DATES)
    dxy = pd.Series(100 + np.cumsum(rng.normal(0, 0.3, len(DATES))), index=DATES)
    return data, dxy


def signals(data, dxy):
    """The full strategy (band, Pi Cycle, sell window, bottom buy) with short windows."""
    weekly = weekly_bands(data, 4, 4)
    checks = bottom_check_series(weekly, dxy, 20, 4, 4, 8)
    return band_pi_positions(
        data.index, weekly, pi_cycle(data["close"], 10, 40, 1.1).cross,
        pd.to_datetime(["2018-03-01", "2020-05-11"]), test_start="2018-06-04", weeks_to_buy=2,
        sell_window_months=(9, None), window_applies_to="all", use_pi=True, use_window=True,
        use_bottom=True, checks=checks, bottom_rule="B", btc_ma_weeks=20)


def test_toy_data_exercises_every_signal_type():
    _, reasons = signals(*toy_prices())
    kinds = {r.split(" (")[0] for r in reasons.values()}
    assert kinds == {"Band buy", "Band sell", "Pi Cycle Top sell", "Bottom buy"}


def signals_with_future_changed(cut, factor):
    """Run the strategy with every BTC and dollar price after `cut` multiplied by `factor`."""
    data, dxy = toy_prices()
    later = data.index > cut
    data.loc[later] *= factor
    dxy[later] *= factor
    return signals(data, dxy)


@pytest.fixture(scope="module")
def baseline():
    return signals(*toy_prices())


# Every weekday as the cut-off, plus points spread over the whole series.
@pytest.mark.parametrize("cut", [*pd.date_range("2020-09-07", periods=7),
                                 *pd.to_datetime(["2019-03-15", "2019-11-02", "2021-06-20", "2022-04-04"])],
                         ids=lambda d: str(d.date()))
@pytest.mark.parametrize("factor", [0.01, 100.0], ids=["crash", "surge"])
def test_future_prices_do_not_change_past_signals(baseline, cut, factor):
    pos, reasons = baseline

    new_pos, new_reasons = signals_with_future_changed(cut, factor)

    # The position dated `cut` trades at the next day's open, which was changed, so compare before it.
    pd.testing.assert_series_equal(new_pos[new_pos.index < cut], pos[pos.index < cut])
    assert {d: r for d, r in new_reasons.items() if d < cut} == {d: r for d, r in reasons.items() if d < cut}


def test_changing_the_future_does_change_later_signals(baseline):
    """Guards the test above against passing only because the change has no effect at all."""
    new_pos, _ = signals_with_future_changed(pd.Timestamp("2020-09-07"), 0.01)
    assert not new_pos.equals(baseline[0])


@pytest.mark.parametrize("factor", [0.01, 100.0], ids=["crash", "surge"])
def test_cutting_right_after_each_signal(baseline, factor):
    """The sharpest cut-off: everything after the price a signal trades at changes, the signal must not."""
    _, reasons = baseline
    for day in reasons:
        cut = day + pd.Timedelta(days=1)
        _, new_reasons = signals_with_future_changed(cut, factor)
        assert new_reasons.get(day) == reasons[day], f"signal on {day.date()} depends on prices after {cut.date()}"
