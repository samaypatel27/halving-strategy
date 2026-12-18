"""The paper-trading bot against a fake Alpaca account. No test calls Alpaca or any other network service."""
import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

import halving.paper.__main__ as cli
from halving.data import load_config, price_files
from halving.paper.alerts import send_alert
from halving.paper.alpaca import Alpaca, AlpacaError, LiveAccountError, check_paper_settings
from halving.paper.db import TradeLog
from halving.paper.signal import Signal, StaleDataError, check_fresh, todays_signal
from halving.paper.trader import run_once

ROOT = Path(__file__).resolve().parents[1]
SYMBOLS = {"BTC": "BTC/USD", "SPY": "SPY"}
SETTINGS = {"symbols": SYMBOLS, "cash_buffer": 0.01, "min_position_usd": 1, "fill_timeout": 5,
            "retry": {"attempts": 2, "base_delay": 0, "max_delay": 0}, "db": "paper.db",
            "settings_file": "strategy_settings.yaml"}
PRICES = {"BTCUSD": 50_000.0, "SPY": 500.0}
OPEN = {"new", "accepted", "partially_filled"}


def signal(target, since="2026-08-02"):
    return Signal(pd.Timestamp("2026-12-16"), target, pd.Timestamp(since), f"switch to {target}")


class FakeAlpaca:
    """A paper account in memory. Crypto fills at once; stock orders fill only while the market is open
    (otherwise they stay open, like Alpaca queuing them for the open). `stall` keeps new orders open."""

    def __init__(self, cash=100_000.0, holdings=None, market_open=True, number="PA0TEST"):
        self.cash, self.holdings = cash, dict(holdings or {})          # key -> qty
        self.market_open, self.number = market_open, number
        self.orders, self.calls, self.stall = [], [], False

    def account(self):
        value = self.cash + sum(q * PRICES[k] for k, q in self.holdings.items())
        return {"account_number": self.number, "cash": str(self.cash), "equity": str(value)}

    def positions(self):
        return [{"symbol": k, "qty": str(q), "qty_available": str(q), "market_value": str(q * PRICES[k])}
                for k, q in self.holdings.items() if q]

    def open_orders(self):
        return [o for o in self.orders if o["status"] in OPEN]

    def clock(self):
        return {"is_open": self.market_open}

    def order(self, order_id):
        return next(o for o in self.orders if o["id"] == order_id)

    def order_by_client_id(self, cid):
        return next((o for o in self.orders if o["client_order_id"] == cid), None)

    def submit_order(self, *, client_order_id, symbol, side, time_in_force, qty=None, notional=None):
        self.calls.append((side, symbol, client_order_id))
        existing = self.order_by_client_id(client_order_id)
        if existing:                                   # what Alpaca + the client do with a repeated id
            return existing
        order = {"id": f"id{len(self.orders)}", "client_order_id": client_order_id, "symbol": symbol, "side": side,
                 "qty": qty, "notional": notional, "time_in_force": time_in_force, "status": "accepted",
                 "filled_qty": None, "filled_avg_price": None}
        self.orders.append(order)
        if not self.stall and ("/" in symbol or self.market_open):
            self.fill(order)
        return dict(order)

    def fill(self, order):
        key, price = order["symbol"].replace("/", ""), PRICES[order["symbol"].replace("/", "")]
        qty = float(order["qty"]) if order["qty"] else float(order["notional"]) / price
        sign = 1 if order["side"] == "buy" else -1
        self.holdings[key] = self.holdings.get(key, 0.0) + sign * qty
        self.cash -= sign * qty * price
        order.update(status="filled", filled_qty=str(qty), filled_avg_price=str(price))

    def open_market(self):
        self.market_open = True
        for o in self.open_orders():
            self.fill(o)

    def held(self):
        return {k for k, q in self.holdings.items() if q * PRICES[k] >= 1}


def run(client, sig, trade_log=None, dry_run=False):
    run_id = trade_log.start_run() if trade_log else None
    return run_once(client, sig, SYMBOLS, settings=SETTINGS, dry_run=dry_run, trade_log=trade_log, run_id=run_id,
                    sleep=lambda s: None)


@pytest.fixture
def trade_log(tmp_path):
    db = TradeLog(tmp_path / "paper.db")
    yield db
    db.close()


# ---------------------------------------------------------------- the right orders for each switch

def test_cash_to_btc_buys_with_all_but_the_buffer(trade_log):
    alpaca = FakeAlpaca()
    out = run(alpaca, signal("BTC"), trade_log)
    assert out.status == "traded"
    assert [(o["side"], o["symbol"], o["notional"]) for o in alpaca.orders] == [("buy", "BTC/USD", "99000.00")]
    assert alpaca.orders[0]["client_order_id"] == "halving-20260802-buy-BTC-1"
    assert alpaca.orders[0]["time_in_force"] == "gtc"
    assert alpaca.held() == {"BTCUSD"}


@pytest.mark.parametrize("start, target, expected", [
    ({"BTCUSD": 2.0}, "SPY", [("sell", "BTC/USD"), ("buy", "SPY")]),
    ({"SPY": 200.0}, "BTC", [("sell", "SPY"), ("buy", "BTC/USD")]),
], ids=["btc-to-spy", "spy-to-btc"])
def test_switch_sells_first_then_buys(trade_log, start, target, expected):
    alpaca = FakeAlpaca(cash=0.0, holdings=start)
    out = run(alpaca, signal(target), trade_log)
    assert out.status == "traded"
    assert [(o["side"], o["symbol"]) for o in alpaca.orders] == expected
    assert alpaca.orders[0]["qty"] == str(next(iter(start.values())))          # the whole position is sold
    assert alpaca.held() == {SYMBOLS[target].replace("/", "")}
    assert {o["time_in_force"] for o in alpaca.orders if o["symbol"] == "SPY"} == {"day"}
    rows = trade_log.rows("orders")
    assert [(r["side"], r["status"]) for r in rows] == [(s, "filled") for s, _ in expected]


def test_account_already_matching_places_nothing(trade_log):
    alpaca = FakeAlpaca(cash=500.0, holdings={"BTCUSD": 2.0})
    assert run(alpaca, signal("BTC"), trade_log).status == "in sync"
    assert alpaca.orders == []


def test_leftover_dust_is_ignored(trade_log):
    alpaca = FakeAlpaca(cash=100_000.0, holdings={"BTCUSD": 0.000001})           # worth 5 cents
    run(alpaca, signal("SPY"), trade_log)
    assert [(o["side"], o["symbol"]) for o in alpaca.orders] == [("buy", "SPY")]


# ---------------------------------------------------------------- no duplicates

def test_second_run_the_same_day_places_no_orders(trade_log):
    alpaca = FakeAlpaca(holdings={"BTCUSD": 2.0}, cash=0.0)
    run(alpaca, signal("SPY"), trade_log)
    orders = list(alpaca.orders)
    out = run(alpaca, signal("SPY"), trade_log)
    assert out.status == "in sync" and alpaca.orders == orders and len(alpaca.calls) == 2


def test_an_order_still_working_blocks_new_orders(trade_log):
    alpaca = FakeAlpaca(holdings={"BTCUSD": 2.0}, cash=0.0)
    alpaca.stall = True
    first = run(alpaca, signal("SPY"), trade_log)
    assert first.status == "waiting" and len(alpaca.orders) == 1                # the sell, not yet filled
    second = run(alpaca, signal("SPY"), trade_log)
    assert second.status == "waiting" and "open order" in second.message
    assert len(alpaca.orders) == 1 and len(alpaca.calls) == 1


def test_repeated_order_request_returns_the_existing_order():
    """If the answer to an order is lost and the request is sent again, Alpaca rejects the repeated
    client_order_id (HTTP 422); the client then returns the order that already exists."""
    class Resp:
        def __init__(self, status, body):
            self.status_code, self._body = status, body
            self.text, self.content = str(body), b"x"

        def json(self):
            return self._body

    class Session:
        headers = {}

        def __init__(self):
            self.requests = []

        def request(self, method, url, params=None, json=None, timeout=None):
            self.requests.append((method, url))
            if method == "POST":
                return Resp(422, {"message": "client_order_id must be unique"})
            return Resp(200, {"id": "abc", "client_order_id": params["client_order_id"], "status": "filled"})

    session = Session()
    client = Alpaca("https://paper-api.alpaca.markets", "PKTEST", "secret", retry=SETTINGS["retry"], session=session)
    order = client.submit_order(client_order_id="halving-1", symbol="BTC/USD", side="buy", time_in_force="gtc",
                                notional="10.00")
    assert order["id"] == "abc"
    assert [m for m, _ in session.requests] == ["POST", "GET"]


# ---------------------------------------------------------------- SPY waits for the stock market

def test_btc_to_spy_with_the_market_closed_sells_now_and_buys_spy_next_run(trade_log):
    alpaca = FakeAlpaca(cash=0.0, holdings={"BTCUSD": 2.0}, market_open=False)
    first = run(alpaca, signal("SPY"), trade_log)
    assert first.status == "waiting"
    assert [(o["side"], o["symbol"]) for o in alpaca.orders] == [("sell", "BTC/USD")]
    assert alpaca.held() == set() and alpaca.cash == 100_000.0                     # money waits as cash
    assert [(p["asset"], p["side"], p["status"]) for p in trade_log.rows("pending")] == [("SPY", "buy", "open")]

    again = run(alpaca, signal("SPY"), trade_log)                                 # still closed: nothing new
    assert again.status == "waiting" and len(alpaca.orders) == 1
    assert len(trade_log.rows("pending")) == 1

    alpaca.market_open = True
    last = run(alpaca, signal("SPY"), trade_log)
    assert last.status == "traded" and alpaca.held() == {"SPY"}
    assert [(p["asset"], p["status"]) for p in trade_log.rows("pending")] == [("SPY", "done")]


def test_spy_to_btc_with_the_market_closed_waits_for_the_spy_sale(trade_log):
    alpaca = FakeAlpaca(cash=0.0, holdings={"SPY": 200.0}, market_open=False)
    first = run(alpaca, signal("BTC"), trade_log)
    assert first.status == "waiting" and alpaca.orders == []                        # the buy needs the SPY money
    assert {(p["asset"], p["side"]) for p in trade_log.rows("pending")} == {("SPY", "sell"), ("BTC", "buy")}
    alpaca.market_open = True
    assert run(alpaca, signal("BTC"), trade_log).status == "traded"
    assert alpaca.held() == {"BTCUSD"}
    assert {p["status"] for p in trade_log.rows("pending")} == {"done"}


def test_pending_trade_is_cancelled_when_the_strategy_switches_back(trade_log):
    alpaca = FakeAlpaca(cash=0.0, holdings={"BTCUSD": 2.0}, market_open=False)
    run(alpaca, signal("SPY", since="2026-08-02"), trade_log)
    run(alpaca, signal("BTC", since="2026-08-09"), trade_log)                    # back to Bitcoin first
    assert [(p["asset"], p["status"]) for p in trade_log.rows("pending")] == [("SPY", "cancelled")]
    assert alpaca.held() == {"BTCUSD"}


# ---------------------------------------------------------------- safety

@pytest.mark.parametrize("url, key", [
    ("https://api.alpaca.markets", "PKTEST"),                       # the live endpoint
    ("https://paper-api.alpaca.markets.evil.example", "PKTEST"),
    ("http://paper-api.alpaca.markets", "PKTEST"),
    ("https://paper-api.alpaca.markets", "AKLIVEKEY"),               # a live key
    ("https://paper-api.alpaca.markets", ""),
], ids=["live-url", "lookalike-url", "http", "live-key", "no-key"])
def test_live_settings_are_refused(url, key):
    with pytest.raises(LiveAccountError):
        check_paper_settings(url, key)
    with pytest.raises(LiveAccountError):
        Alpaca(url, key, "secret", retry=SETTINGS["retry"], session=object())


def test_live_account_number_is_refused_before_any_order(trade_log):
    alpaca = FakeAlpaca(number="LIVE123")
    with pytest.raises(LiveAccountError):
        run(alpaca, signal("BTC"), trade_log)
    assert alpaca.calls == []


def test_dry_run_places_no_orders():
    alpaca = FakeAlpaca(cash=0.0, holdings={"BTCUSD": 2.0})
    out = run(alpaca, signal("SPY"), dry_run=True)
    assert out.status == "dry run" and "sell BTC/USD; buy SPY" in out.message and alpaca.calls == []


def test_positions_the_bot_does_not_manage_stop_it(trade_log):
    alpaca = FakeAlpaca()
    alpaca.holdings["AAPL"] = 1.0
    PRICES["AAPL"] = 200.0
    try:
        with pytest.raises(RuntimeError, match="does not manage: AAPL"):
            run(alpaca, signal("BTC"), trade_log)
    finally:
        del PRICES["AAPL"]
    assert alpaca.calls == []


def test_stale_data_is_refused():
    check_fresh(signal("BTC"), dt.date(2026, 12, 17))
    with pytest.raises(StaleDataError):
        check_fresh(signal("BTC"), dt.date(2026, 12, 18))


def test_alerts_hide_secrets_and_never_raise():
    sent = []

    class Ok:
        def raise_for_status(self):
            pass

    assert send_alert("https://hook", "failed with key PKSECRET", secrets=("PKSECRET",),
                      post=lambda url, json, timeout: sent.append(json) or Ok())
    assert sent == [{"content": "failed with key ***"}]

    def broken(*a, **k):
        raise ConnectionError("down")
    assert send_alert("https://hook", "x", post=broken) is False
    assert send_alert("", "x") is False


# ---------------------------------------------------------------- the command

@pytest.fixture
def setup(tmp_path, monkeypatch):
    config = tmp_path / "config.yaml"
    config.write_text("data: {dir: data}\npaper:\n" + "".join(
        f"  {k}: {v}\n" for k, v in {**SETTINGS, "symbols": "{BTC: BTC/USD, SPY: SPY}",
                                     "retry": "{attempts: 2, base_delay: 0, max_delay: 0}"}.items()),
        encoding="utf-8")
    for name in ("ALPACA_API_KEY_ID", "ALPACA_API_SECRET_KEY", "ALPACA_BASE_URL", "ALERT_WEBHOOK_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ALPACA_API_KEY_ID", "PKTEST")
    monkeypatch.setenv("ALPACA_API_SECRET_KEY", "s3cret")
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hook")
    monkeypatch.setattr(cli, "price_files", lambda config, root: {})
    monkeypatch.setattr(cli, "require_files", lambda files: None)
    monkeypatch.setattr(cli, "todays_signal", lambda config, files: signal("BTC"))
    alerts = []
    monkeypatch.setattr(cli, "send_alert", lambda url, text, secrets: alerts.append(text))
    return config, alerts


def command(config, client, **kw):
    return cli.main(["run", "--config", str(config)], client=client, update=kw.pop("update", lambda p: None),
                    today=dt.date(2026, 12, 17), sleep=lambda s: None, **kw)


def test_command_trades_and_logs_the_run(setup):
    config, alerts = setup
    alpaca = FakeAlpaca()
    assert command(config, alpaca) == 0
    assert alpaca.held() == {"BTCUSD"} and alerts == []
    db = TradeLog(config.parent / "data" / "paper.db")
    try:
        (r,) = db.rows("runs")
        assert (r["status"], r["target"], r["since"], r["data_through"]) == ("traded", "BTC", "2026-08-02", "2026-12-16")
        assert r["account_value"] == pytest.approx(100_000) and r["finished_at"]
        assert [p["symbol"] for p in db.rows("positions")] == ["BTCUSD"]
        assert len(db.rows("orders")) == 1
    finally:
        db.close()
    assert command(config, alpaca) == 0 and len(alpaca.orders) == 1                # second run: no new order


def test_command_refuses_live_settings_before_doing_anything(setup, monkeypatch):
    config, alerts = setup
    monkeypatch.setenv("ALPACA_BASE_URL", "https://api.alpaca.markets")
    updates, alpaca = [], FakeAlpaca()
    assert command(config, alpaca, update=updates.append) == 1
    assert updates == [] and alpaca.calls == []
    assert len(alerts) == 1 and "LiveAccountError" in alerts[0]


def test_command_failure_is_logged_and_alerted(setup):
    config, alerts = setup

    def failing_update(path):
        raise RuntimeError("the price update failed")
    assert command(config, FakeAlpaca(), update=failing_update) == 1
    assert "the price update failed" in alerts[0]
    db = TradeLog(config.parent / "data" / "paper.db")
    try:
        assert db.rows("runs")[0]["status"] == "error"
    finally:
        db.close()


# ---------------------------------------------------------------- the same rules as the backtest

def test_signal_matches_the_backtests_last_signal_on_the_frozen_data():
    config = load_config(ROOT / "config.yaml")
    sig = todays_signal(config, price_files(config, ROOT, snapshot=True))
    last = pd.read_csv(ROOT / "golden" / "signals.csv").iloc[-1]             # BUY on 2026-08-03, a bottom buy
    assert sig.target == "BTC" and last["action"] == "BUY"
    assert sig.since + pd.Timedelta(days=1) == pd.Timestamp(last["trade on"])
    assert sig.reason == last["reason"]
    assert sig.data_through == pd.Timestamp("2026-11-16")
