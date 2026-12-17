"""Checks on a dataset of daily candles. Errors stop the update (nothing is saved); warnings are reported
and the rows are kept."""
from dataclasses import dataclass, field

import pandas as pd

PRICES = ["open", "high", "low", "close"]
SHOW = 5                        # dates listed per problem


@dataclass
class Report:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.errors


def _dates(index):
    days = [str(d.date()) for d in index[:SHOW]]
    more = f" and {len(index) - SHOW} more" if len(index) > SHOW else ""
    return ", ".join(days) + more


def validate(frame, *, today, every_day, strict_range, max_move=0.5, max_gap_days=5, tolerance=1e-9):
    """Check `frame` (daily candles indexed by UTC midnight).

    today: the current UTC date; a candle dated today or later is unfinished, an error.
    every_day: one row is expected for every calendar day (crypto), so any missing day is an error;
        otherwise gaps (weekends, holidays) are normal and only gaps over max_gap_days are warnings.
    strict_range: open or close outside the high-low range is an error; otherwise a warning (stock and
        index data from Yahoo has small inconsistencies of this kind).
    max_move: one-day close-to-close moves bigger than this share are warnings.
    """
    report = Report()
    error, warn = report.errors.append, report.warnings.append
    if frame.empty:
        error("no rows")
        return report
    index = frame.index
    if not index.is_monotonic_increasing:
        error("dates are not in order")
    dupes = index[index.duplicated()].unique()
    if len(dupes):
        error(f"{len(dupes)} duplicate date(s): {_dates(dupes)}")
    unfinished = index[index >= pd.Timestamp(today, tz="UTC")]
    if len(unfinished):
        error(f"unfinished candle(s) dated today or later: {_dates(unfinished)}")

    prices = frame[PRICES]
    bad = prices.isna().any(axis=1)
    if bad.any():
        error(f"{bad.sum()} day(s) with missing prices: {_dates(index[bad])}")
    bad = (prices <= 0).any(axis=1)
    if bad.any():
        error(f"{bad.sum()} day(s) with a zero or negative price: {_dates(index[bad])}")
    bad = frame["high"] < frame["low"]
    if bad.any():
        error(f"{bad.sum()} day(s) with high below low: {_dates(index[bad])}")
    slack = tolerance * frame["high"].abs()
    bad = ((frame[["open", "close"]].gt(frame["high"] + slack, axis=0)
            | frame[["open", "close"]].lt(frame["low"] - slack, axis=0)).any(axis=1))
    if bad.any():
        (error if strict_range else warn)(
            f"{bad.sum()} day(s) with open or close outside the high-low range: {_dates(index[bad])}")

    days = index.unique().sort_values()
    if every_day:
        missing = pd.date_range(days[0], days[-1], freq="D").difference(days)
        if len(missing):
            error(f"{len(missing)} missing day(s): {_dates(missing)}")
    else:
        gaps = days.to_series().diff().dt.days
        long = gaps[gaps > max_gap_days]
        if len(long):
            warn(f"{len(long)} gap(s) longer than {max_gap_days} days, ending on: {_dates(long.index)}")

    close = frame["close"][~index.duplicated(keep="last")]
    moves = close.pct_change().abs()
    big = moves[moves > max_move]
    if len(big):
        warn(f"{len(big)} one-day move(s) over {max_move:.0%}: "
             + ", ".join(f"{d.date()} ({close.pct_change()[d]:+.0%})" for d in big.index[:SHOW])
             + (f" and {len(big) - SHOW} more" if len(big) > SHOW else ""))
    return report
