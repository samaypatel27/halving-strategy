"""Downloads from the data sources, with retries.

Every fetch returns daily candles: a DataFrame indexed by date (UTC midnight, named "date") with float
columns open, high, low, close and volume. Rows are returned as the source sends them; checking them is
validate.py's job.
"""
import logging
import time

import pandas as pd
import requests

log = logging.getLogger("halving.pipeline")

COLUMNS = ["open", "high", "low", "close", "volume"]
BITSTAMP_URL = "https://www.bitstamp.net/api/v2/ohlc/{symbol}/"
BITSTAMP_LIMIT = 1000          # candles per request (the API maximum)
DAY = 86400


class RetryableError(Exception):
    """A failure worth trying again: rate limit, server error, network trouble or an empty answer."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def with_retries(call, *, what, attempts=5, base_delay=2.0, max_delay=60.0, sleep=time.sleep):
    """Run `call()`, retrying after network errors and RetryableError. The wait doubles each time
    (base_delay, 2 x base_delay, ...), at most max_delay, and at least what a Retry-After header asked for."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except (RetryableError, requests.ConnectionError, requests.Timeout) as error:
            if attempt == attempts:
                log.error("%s: failed %d times, giving up: %s", what, attempts, error)
                raise
            delay = min(max_delay, base_delay * 2 ** (attempt - 1))
            if getattr(error, "retry_after", None):
                delay = min(max_delay, max(delay, error.retry_after))
            log.warning("%s: %s; retry %d of %d in %.0fs", what, error, attempt, attempts - 1, delay)
            sleep(delay)


def _retry_after(response):
    try:
        return float(response.headers.get("Retry-After"))
    except (TypeError, ValueError):
        return None


def _frame(index, values):
    """Sources give dates at different resolutions; store them all the same way, so merges and
    "has the file changed" comparisons match."""
    index = pd.DatetimeIndex(index, name="date").as_unit("ns")
    if index.tz is None:
        index = index.tz_localize("UTC")
    return pd.DataFrame(values, index=index)[COLUMNS].astype(float)


def bitstamp(symbol, start, *, session, retry, pause=0.3, sleep=time.sleep):
    """Daily candles of `symbol` (e.g. "btcusd") from `start` to now, BITSTAMP_LIMIT per request."""
    url = BITSTAMP_URL.format(symbol=symbol)
    t = int(pd.Timestamp(start).tz_localize("UTC").timestamp())
    rows = []
    while True:
        def page(t=t):
            r = session.get(url, params={"step": DAY, "limit": BITSTAMP_LIMIT, "start": t}, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                raise RetryableError(f"HTTP {r.status_code}", _retry_after(r))
            r.raise_for_status()
            return r.json()["data"]["ohlc"]

        when = pd.Timestamp(t, unit="s").date()
        batch = with_retries(page, what=f"Bitstamp {symbol} from {when}", sleep=sleep, **retry)
        rows += batch
        if len(batch) < BITSTAMP_LIMIT:
            break
        t = int(batch[-1]["timestamp"]) + DAY
        sleep(pause)                                   # be polite between pages
    if not rows:
        return _frame([], {c: [] for c in COLUMNS})
    index = pd.to_datetime([int(r["timestamp"]) for r in rows], unit="s", utc=True).normalize()
    return _frame(index, {c: [r[c] for r in rows] for c in COLUMNS})


def yahoo(symbol, start, *, ticker, retry, sleep=time.sleep):
    """Daily candles of `symbol` from Yahoo Finance via yfinance, from `start` to now, adjusted for
    dividends and splits. `ticker` is yfinance.Ticker (or a stand-in in tests)."""
    def get():
        try:
            history = ticker(symbol).history(start=str(pd.Timestamp(start).date()), interval="1d",
                                             auto_adjust=True, raise_errors=True)
        except Exception as error:                       # yfinance raises many kinds; all are worth a retry
            raise RetryableError(f"{type(error).__name__}: {error}") from error
        if history.empty:                                # the range always holds a stored day, so empty = failure
            raise RetryableError("no rows returned")
        return history

    history = with_retries(get, what=f"Yahoo {symbol} from {pd.Timestamp(start).date()}", sleep=sleep, **retry)
    index = pd.to_datetime([d.date() for d in history.index]).tz_localize("UTC")   # the exchange's trading day
    return _frame(index, {c: history[c.capitalize()].to_numpy() for c in COLUMNS})
