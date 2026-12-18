"""Today's target holding, from the same strategy and engine run as the backtest."""
from dataclasses import dataclass

import pandas as pd

from halving import runner


@dataclass(frozen=True)
class Signal:
    data_through: pd.Timestamp   # the last completed day in the data
    target: str                  # "BTC", "SPY", or None for cash
    since: pd.Timestamp          # the day the strategy switched to `target` (it trades the next day)
    reason: str


class StaleDataError(Exception):
    pass


def todays_signal(config, files):
    """Run the full strategy (next-open fills) from the test start to the last day in the data."""
    market, btc = runner.load_market(config, files, fills="next_open")
    strategy = runner.make_strategy(config)
    targets = runner.simulate(config, market, strategy).targets
    held = targets.idxmax(axis=1).where(targets.max(axis=1) > 0.5)        # NaN = cash
    switches = held.ne(held.shift()) & ~(held.isna() & held.shift().isna())
    since = held.index[switches][-1]
    target = held.iloc[-1]
    reason = strategy.reasons.get(since, f"held since the test started on {since.date()}")
    return Signal(btc.index[-1], None if pd.isna(target) else target, since, reason)


def check_fresh(signal, today):
    """The data must end yesterday (UTC): trading on older data would act on stale signals."""
    expected = pd.Timestamp(today) - pd.Timedelta(days=1)
    if signal.data_through < expected:
        raise StaleDataError(f"price data ends {signal.data_through.date()}, expected {expected.date()}; "
                             "not trading on stale data")
