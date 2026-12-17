"""Market data, and the view of it that a strategy is allowed to see."""
import numpy as np
import pandas as pd


class Market:
    """All the data of a backtest.

    assets: name -> DataFrame of daily bars with at least `open` and `close` (tradable).
    series: name -> Series of values a strategy may read but not trade.
    The calendar is every date on which any asset has a bar.
    """

    def __init__(self, assets, series=None):
        self.assets = dict(assets)
        self.series = dict(series or {})
        calendar = None
        for frame in self.assets.values():
            calendar = frame.index if calendar is None else calendar.union(frame.index)
        self.calendar = calendar
        self._dates = {name: frame.index for name, frame in self.assets.items()}
        self._columns = {name: {c: frame[c].to_numpy(dtype=float) for c in frame.columns}
                         for name, frame in self.assets.items()}

    def price(self, asset, date, column):
        """Price of `asset` on `date`, or None if it has no bar that day."""
        i = self._dates[asset].searchsorted(date)
        if i == len(self._dates[asset]) or self._dates[asset][i] != date:
            return None
        return float(self._columns[asset][column][i])

    def last_close(self, asset, date):
        """Most recent close on or before `date`."""
        i = self._dates[asset].searchsorted(date, side="right")
        if i == 0:
            raise ValueError(f"{asset} has no price on or before {date}")
        return float(self._columns[asset]["close"][i - 1])


class History:
    """What is known at the close of `date`. Every value returned is a copy that ends at `date`."""

    def __init__(self, market, date):
        self._market = market
        self.date = date

    def price(self, asset, column="close"):
        """Today's price of `asset`, or None if it has no bar today."""
        return self._market.price(asset, self.date, column)

    def closes(self, asset, n=None):
        """The last `n` closes (all of them if n is None), oldest first."""
        end = self._market._dates[asset].searchsorted(self.date, side="right")
        start = 0 if n is None else max(0, end - n)
        return np.array(self._market._columns[asset]["close"][start:end])

    def series(self, name, after=None):
        """Values of a non-tradable series dated after `after` and up to today."""
        s = self._market.series[name]
        end = s.index.searchsorted(self.date, side="right")
        start = 0 if after is None else s.index.searchsorted(pd.Timestamp(after), side="right")
        return s.iloc[start:end].copy()
