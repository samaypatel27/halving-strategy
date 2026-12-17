"""The bar loop."""
from typing import NamedTuple

import pandas as pd

from engine.history import History
from engine.portfolio import Portfolio, Trade
from engine.strategy import Strategy


class Result(NamedTuple):
    equity: pd.Series        # account value at each close
    trades: pd.DataFrame     # the ledger
    targets: pd.DataFrame    # target weights after each close (one column per asset)


class DoNothing(Strategy):
    """Keeps whatever it started with."""

    def on_bar(self, history):
        return None


def run_backtest(strategy, market, broker, *, start, end=None, cash, opening=None):
    """Run `strategy` over `market` from `start` (inclusive) to `end` (exclusive).

    Bars before `start` are shown to the strategy so it can warm up, but nothing trades.
    `opening` is what the account holds from the start: it is bought at the first day's close.
    This is the only fill that does not happen at a next bar's open.
    """
    start = pd.Timestamp(start)
    calendar = market.calendar
    if end is not None:
        calendar = calendar[calendar < pd.Timestamp(end)]
    portfolio = Portfolio(cash)
    current = dict(opening or {})
    equity, targets, dates = [], [], []

    for date in calendar:
        trading = date >= start
        if trading:
            if not dates:
                if current:
                    broker.submit(current)
                    broker.fill(portfolio, market, date, column="close")
            else:
                broker.fill(portfolio, market, date)

        target = strategy.on_bar(History(market, date))
        if not trading:
            continue
        if target is not None and dict(target) != current:
            current = dict(target)
            broker.submit(current)
        dates.append(date)
        equity.append(portfolio.value({a: market.last_close(a, date) for a in portfolio.positions}))
        targets.append({a: current.get(a, 0.0) for a in market.assets})

    index = pd.DatetimeIndex(dates)
    return Result(pd.Series(equity, index=index, dtype=float),
                  pd.DataFrame(portfolio.ledger, columns=Trade._fields),
                  pd.DataFrame(targets, index=index, columns=list(market.assets)))
