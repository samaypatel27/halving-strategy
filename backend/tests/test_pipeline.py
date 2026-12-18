"""The data pipeline on small fake datasets. No test touches the network: Bitstamp's HTTP responses and
yfinance are replaced by stand-ins."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest
import requests

from halving.data import load_btc, load_close, read_prices
from halving.pipeline import sources
from halving.pipeline.__main__ import main, make_fetch
from halving.pipeline.update import Dataset, merge, read, update_all, update_dataset
from halving.pipeline.validate import validate

NO_WAIT = {"attempts": 3, "base_delay": 0, "max_delay": 0}


def candles(start, n, step=1.0, *, freq="D"):
    """n clean daily candles from `start`, indexed by UTC midnight."""
    index = pd.date_range(start, periods=n, freq=freq, tz="UTC", name="date", unit="ns")
    close = 100 + step * np.arange(n)
    return pd.DataFrame({"open": close - 0.5, "high": close + 1, "low": close - 1, "close": close,
                         "volume": 10.0}, index=index)


def check(frame, *, today="2024-02-01", every_day=True, strict_range=True):
    return validate(frame, today=dt.date.fromisoformat(today), every_day=every_day,
                    strict_range=strict_range, max_move=0.5, max_gap_days=5)


# ---------------------------------------------------------------- validation

def test_clean_data_passes():
    report = check(candles("2024-01-01", 20))
    assert report.ok and not report.warnings


@pytest.mark.parametrize("damage, expected", [
    (lambda f: pd.concat([f, f.iloc[[3]]]).sort_index(), "duplicate date"),
    (lambda f: f.drop(f.index[5]), "missing day"),
    (lambda f: f.assign(low=f["low"].where(f.index != f.index[4], 0.0)), "zero or negative"),
    (lambda f: f.assign(close=f["close"].where(f.index != f.index[4], -3.0)), "zero or negative"),
    (lambda f: f.assign(high=f["high"].where(f.index != f.index[4], 50.0)), "high below low"),
    (lambda f: f.assign(open=f["open"].where(f.index != f.index[4], 200.0)), "outside the high-low range"),
    (lambda f: f.assign(close=f["close"].where(f.index != f.index[4], np.nan)), "missing prices"),
    (lambda f: f.iloc[::-1], "not in order"),
], ids=["duplicate", "missing-day", "zero", "negative", "high<low", "open-out-of-range", "nan", "order"])
def test_each_kind_of_bad_data_is_an_error(damage, expected):
    report = check(damage(candles("2024-01-01", 20)))
    assert not report.ok
    assert any(expected in e for e in report.errors), report.errors


def test_todays_unfinished_candle_is_an_error():
    report = check(candles("2024-01-01", 20), today="2024-01-20")       # the last row is dated 2024-01-20
    assert any("unfinished" in e for e in report.errors)


def test_big_move_is_a_warning_and_the_row_is_kept():
    frame = candles("2024-01-01", 20)
    frame.iloc[10, :4] = frame.iloc[10, :4] * 3                          # +200%, then back down
    report = check(frame)
    assert report.ok
    assert any("over 50%" in w and "2024-01-11" in w for w in report.warnings)


def test_stock_gaps_are_normal_but_missing_crypto_days_are_not():
    weekdays = candles("2024-01-01", 20, freq="B")                       # no weekends
    assert check(weekdays, every_day=False).ok
    assert not check(weekdays, every_day=False).warnings
    assert not check(weekdays, every_day=True).ok
    long_gap = weekdays.drop(weekdays.index[5:12])                       # a 10-day hole
    assert any("longer than 5 days" in w for w in check(long_gap, every_day=False).warnings)


def test_range_problem_is_only_a_warning_when_not_strict():
    frame = candles("2024-01-01", 20)
    frame.iloc[4, frame.columns.get_loc("close")] = 104.9                # high is 105, low 103
    frame.iloc[4, frame.columns.get_loc("open")] = 105.2
    report = check(frame, strict_range=False)
    assert report.ok
    assert any("outside the high-low range" in w for w in report.warnings)


# ---------------------------------------------------------------- a fake Bitstamp

class FakeResponse:
    def __init__(self, status, payload=None, headers=None):
        self.status_code, self._payload, self.headers = status, payload, headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeBitstamp:
    """Serves `self.data` like Bitstamp's OHLC endpoint. `errors` are answered first, one per request."""

    def __init__(self, data, errors=()):
        self.data, self.errors, self.starts = data, list(errors), []

    def __call__(self):                       # used as the session factory
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url, params, timeout):
        if self.errors:
            error = self.errors.pop(0)
            if isinstance(error, Exception):
                raise error
            return error
        start = pd.Timestamp(params["start"], unit="s", tz="UTC")
        self.starts.append(start)
        rows = self.data[self.data.index >= start].iloc[:params["limit"]]
        ohlc = [{"timestamp": str(int(d.timestamp())), **{c: f"{v:.2f}" if c != "volume" else str(v)
                                                          for c, v in row.items()}}
                for d, row in rows.iterrows()]
        return FakeResponse(200, {"data": {"pair": "BTC/USD", "ohlc": ohlc}})


BTC = Dataset("btc", "bitstamp", "btcusd", path=None, start="2024-01-01", every_day=True, strict_range=True)


def btc_at(tmp_path):
    return Dataset(**{**BTC.__dict__, "path": tmp_path / "bitstamp" / "btcusd_daily.parquet"})


def fetch_from(server, ticker=None):
    return make_fetch(NO_WAIT, session_factory=server, ticker=ticker or (lambda s: None), sleep=lambda s: None)


# ---------------------------------------------------------------- incremental updates and the partial candle

def test_first_run_downloads_full_history_without_today(tmp_path):
    ds = btc_at(tmp_path)
    server = FakeBitstamp(candles("2024-01-01", 40))                     # to 2024-02-09
    out = update_dataset(ds, fetch_from(server), today=dt.date(2024, 2, 9))
    assert out.full and server.starts[0] == pd.Timestamp("2024-01-01", tz="UTC")
    stored = read(ds.path)
    assert stored.index[-1] == pd.Timestamp("2024-02-08", tz="UTC")       # today's candle is not stored
    assert len(stored) == 39 and stored.index.is_unique
    assert str(stored.index.tz) == "UTC"


def test_incremental_update_adds_only_new_days_and_never_duplicates(tmp_path):
    ds = btc_at(tmp_path)
    full = candles("2024-01-01", 40)
    update_dataset(ds, fetch_from(FakeBitstamp(full.iloc[:30])), today=dt.date(2024, 1, 31))
    before = read(ds.path)

    server = FakeBitstamp(full)
    out = update_dataset(ds, fetch_from(server), today=dt.date(2024, 2, 5))
    after = read(ds.path)
    assert not out.full
    assert server.starts == [pd.Timestamp("2024-01-29", tz="UTC")]       # the last 2 stored days, then new ones
    assert out.added == 5 and len(after) == len(before) + 5
    assert after.index.is_unique and after.index.is_monotonic_increasing
    pd.testing.assert_frame_equal(after.loc[before.index], before)

    again = update_dataset(ds, fetch_from(FakeBitstamp(full)), today=dt.date(2024, 2, 5))
    assert again.added == 0 and not again.saved                         # nothing new: file not rewritten
    pd.testing.assert_frame_equal(read(ds.path), after)


def test_partial_candle_is_replaced_by_the_final_one(tmp_path):
    ds = btc_at(tmp_path)
    data = candles("2024-01-01", 31)
    partial = data.copy()
    partial.loc["2024-01-31", "close"] = 999.0                           # today's candle, still forming
    update_dataset(ds, fetch_from(FakeBitstamp(partial)), today=dt.date(2024, 1, 31))
    assert read(ds.path).index[-1] == pd.Timestamp("2024-01-30", tz="UTC")

    # A day later 2024-01-31 is finished; even if a partial value had been stored, the re-fetch replaces it.
    stored = read(ds.path)
    stored.loc[pd.Timestamp("2024-01-30", tz="UTC"), "close"] = 555.0     # pretend a partial value got in
    stored.to_parquet(ds.path)
    out = update_dataset(ds, fetch_from(FakeBitstamp(data)), today=dt.date(2024, 2, 1))
    final = read(ds.path)
    assert final.loc["2024-01-31", "close"].item() == data.loc["2024-01-31", "close"].item()
    assert final.loc["2024-01-30", "close"].item() == data.loc["2024-01-30", "close"].item()
    assert out.added == 1 and out.changed == 1


def test_merge_lets_new_rows_win():
    old, new = candles("2024-01-01", 5), candles("2024-01-04", 4, step=2.0)
    merged = merge(old, new)
    assert merged.index.is_unique and len(merged) == 7
    assert merged.loc["2024-01-04", "close"].item() == new.loc["2024-01-04", "close"].item()


def test_failed_validation_keeps_the_old_file(tmp_path):
    ds = btc_at(tmp_path)
    full = candles("2024-01-01", 40)
    update_dataset(ds, fetch_from(FakeBitstamp(full.iloc[:30])), today=dt.date(2024, 1, 31))
    before = read(ds.path)
    broken = full.drop(full.index[33])                                   # a missing day in the new data
    outcomes, _ = update_all([ds], fetch_from(FakeBitstamp(broken)), today=dt.date(2024, 2, 9))
    assert outcomes[0].error and "missing day" in outcomes[0].error
    pd.testing.assert_frame_equal(read(ds.path), before)


def test_bitstamp_pages_through_long_histories(tmp_path):
    ds = btc_at(tmp_path)
    server = FakeBitstamp(candles("2020-01-01", 2500, step=0.01))
    ds = Dataset(**{**ds.__dict__, "start": "2020-01-01"})
    update_dataset(ds, fetch_from(server), today=dt.date(2030, 1, 1))
    assert len(server.starts) == 3 and len(read(ds.path)) == 2500


# ---------------------------------------------------------------- retries

def test_rate_limit_and_network_errors_are_retried(tmp_path):
    ds = btc_at(tmp_path)
    waits = []
    server = FakeBitstamp(candles("2024-01-01", 10), errors=[
        FakeResponse(429, headers={"Retry-After": "7"}), requests.ConnectionError("reset"), FakeResponse(503)])
    fetch = make_fetch({"attempts": 4, "base_delay": 1, "max_delay": 60}, session_factory=server,
                       ticker=lambda s: None, sleep=waits.append)
    update_dataset(ds, fetch, today=dt.date(2024, 1, 11))
    assert waits == [7, 2, 4]                       # Retry-After honoured, then the wait doubles
    assert len(read(ds.path)) == 10


def test_gives_up_after_the_last_attempt(tmp_path):
    server = FakeBitstamp(candles("2024-01-01", 10), errors=[requests.Timeout("slow")] * 3)
    outcomes, _ = update_all([btc_at(tmp_path)], fetch_from(server), today=dt.date(2024, 1, 11))
    assert "Timeout" in outcomes[0].error
    assert not (tmp_path / "bitstamp").exists()


# ---------------------------------------------------------------- a fake Yahoo, adjusted prices

class FakeTicker:
    """Stands in for yfinance.Ticker: serves `data` in Yahoo's shape (New York dates, capitalised columns)."""

    def __init__(self, data):
        self.data, self.starts = data, []

    def __call__(self, symbol):
        return self

    def history(self, start, **kwargs):
        self.starts.append(start)
        rows = self.data[self.data.index >= pd.Timestamp(start, tz="UTC")]
        out = rows.rename(columns=str.capitalize)
        out.index = pd.DatetimeIndex(rows.index.tz_convert(None)).tz_localize("America/New_York")
        return out.assign(Dividends=0.0)


def spy_at(tmp_path):
    return Dataset("spy", "yahoo", "SPY", tmp_path / "yahoo" / "spy_daily.parquet", "2024-01-01", adjusted=True)


def test_yahoo_dates_are_trading_days_in_utc(tmp_path):
    ds = spy_at(tmp_path)
    data = candles("2024-01-01", 20, freq="B")
    update_dataset(ds, fetch_from(None, FakeTicker(data)), today=dt.date(2024, 2, 1))
    stored = read(ds.path)
    assert list(stored.index) == list(data.index) and str(stored.index.tz) == "UTC"


def test_dividend_rescale_triggers_a_full_download(tmp_path):
    ds = spy_at(tmp_path)
    data = candles("2024-01-01", 20, freq="B")
    update_dataset(ds, fetch_from(None, FakeTicker(data.iloc[:15])), today=dt.date(2024, 2, 1))
    rescaled = data.copy()
    rescaled.iloc[:, :4] *= 0.99                                         # a dividend lowered every past price
    ticker = FakeTicker(rescaled)
    out = update_dataset(ds, fetch_from(None, ticker), today=dt.date(2024, 2, 1))
    assert out.full and ticker.starts[-1] == "2024-01-01"
    pd.testing.assert_frame_equal(read(ds.path), rescaled, check_freq=False)


def test_empty_yahoo_answer_is_retried_then_fails(tmp_path):
    ds = spy_at(tmp_path)
    ticker = FakeTicker(candles("2024-01-01", 0, freq="B"))
    outcomes, _ = update_all([ds], fetch_from(None, ticker), today=dt.date(2024, 2, 1))
    assert "no rows returned" in outcomes[0].error and len(ticker.starts) == NO_WAIT["attempts"]


# ---------------------------------------------------------------- parallel run, command line, loaders

def test_parallel_and_sequential_runs_write_the_same_files(tmp_path):
    def run(folder, workers):
        sets = [Dataset(**{**btc_at(folder).__dict__}), spy_at(folder)]
        fetch = fetch_from(FakeBitstamp(candles("2024-01-01", 40)), FakeTicker(candles("2024-01-01", 25, freq="B")))
        outcomes, _ = update_all(sets, fetch, today=dt.date(2024, 2, 10), workers=workers)
        assert not any(o.error for o in outcomes)
        return [read(ds.path) for ds in sets]

    for a, b in zip(run(tmp_path / "one", 1), run(tmp_path / "three", 3)):
        pd.testing.assert_frame_equal(a, b)


def test_command_line_update_and_exit_codes(tmp_path, capsys):
    config = tmp_path / "config.yaml"
    config.write_text("""
data: {dir: prices, btc: bitstamp/btcusd_daily.parquet}
pipeline:
  workers: 2
  refetch_days: 2
  max_move: 0.5
  max_gap_days: 5
  retry: {attempts: 1, base_delay: 0, max_delay: 0}
  datasets:
    btc: {source: bitstamp, symbol: btcusd, start: "2024-01-01", every_day: true, strict_range: true}
""", encoding="utf-8")
    fetch = fetch_from(FakeBitstamp(candles("2024-01-01", 20)))
    assert main(["update", "--config", str(config), "--summary", str(tmp_path / "s.txt")],
                fetch=fetch, today=dt.date(2024, 1, 20)) == 0
    assert (tmp_path / "prices" / "bitstamp" / "btcusd_daily.parquet").exists()
    assert "btc  OK" in capsys.readouterr().out
    assert "+19 new" in (tmp_path / "s.txt").read_text(encoding="utf-8")

    bad = candles("2024-01-01", 25)
    bad.iloc[22, bad.columns.get_loc("high")] = 1.0                       # high below low
    assert main(["update", "--config", str(config)], fetch=fetch_from(FakeBitstamp(bad)),
                today=dt.date(2024, 1, 25)) == 1
    assert "btc  FAILED" in capsys.readouterr().out


def test_backtest_loaders_read_the_parquet_files(tmp_path):
    ds = btc_at(tmp_path)
    update_dataset(ds, fetch_from(FakeBitstamp(candles("2024-01-01", 10))), today=dt.date(2024, 1, 11))
    btc = load_btc(ds.path)
    assert list(btc.columns) == ["open", "high", "low", "close"]
    assert btc.index.tz is None and btc.index[0] == pd.Timestamp("2024-01-01")
    assert load_close(ds.path).iloc[-1] == 109.0
    assert read_prices(ds.path)["volume"].iloc[0] == 10.0
