"""The dashboard (FastAPI backend) and its settings, on the frozen snapshot prices and a fake Alpaca account.
No network."""
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from halving.dashboard.app import create_app
from halving.data import load_config
from halving.paper.db import TradeLog
from halving.settings import apply, current, effective, load_overrides, overrides_path, save_overrides, validate
from test_paper import FakeAlpaca

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_SIGNALS = pd.read_csv(ROOT / "golden" / "signals.csv")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A project folder whose live data is a copy of snapshot/, and the real config.yaml pointed at it."""
    root = tmp_path_factory.mktemp("project")
    (root / "data").mkdir()
    for name in ("btc_daily_full.csv", "spy_daily_ohlc.csv", "dxy_daily.csv"):
        shutil.copy(ROOT / "snapshot" / name, root / "data" / name)
    config = load_config(ROOT / "config.yaml")
    config["data"].update(dir="data", btc="btc_daily_full.csv", spy="spy_daily_ohlc.csv", dxy="dxy_daily.csv")
    (root / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    return root


class Client:
    """The API through FastAPI's test client: route(method, path, body) -> (status, json)."""

    def __init__(self, project, client_factory):
        self.http = TestClient(create_app(project / "config.yaml", client_factory), base_url="http://127.0.0.1:8050",
                               raise_server_exceptions=False)

    def route(self, method, path, body=None):
        r = self.http.request(method, path, json=body, headers={"X-Dashboard": "1"} if method == "POST" else {})
        return r.status_code, r.json()


@pytest.fixture
def app(project):
    yield Client(project, lambda: FakeAlpaca(cash=500.0, holdings={"BTCUSD": 2.0}))
    overrides_path(load_config(project / "config.yaml"), project).unlink(missing_ok=True)


# ---------------------------------------------------------------- settings

def test_validate_accepts_good_values_and_lists_every_problem():
    assert validate({"sma_weeks": "21", "pi_multiplier": 2.5, "pi_enabled": False, "park": "cash"}) == \
        {"sma_weeks": 21, "pi_multiplier": 2.5, "pi_enabled": False, "park": "cash"}
    with pytest.raises(ValueError) as error:
        validate({"sma_weeks": 0, "weeks_above_to_buy": 1.5, "pi_enabled": "yes", "park": "gold", "fee": 0,
                  "pi_fast": 400, "pi_slow": 350})
    message = str(error.value)
    for part in ("SMA length", "weeks above", "Pi Cycle Top sell: on", "Out of Bitcoin", "unknown setting 'fee'",
                 "fast SMA must be shorter"):
        assert part in message


def test_apply_changes_a_copy():
    config = load_config(ROOT / "config.yaml")
    changed = apply(config, {"sell_window_start": 6, "bottom_rule": "A"})
    assert changed["sell_window"]["months"] == [6, None] and changed["bottom_buy"]["rule"] == "A"
    assert config["sell_window"]["months"] == [9, None] and config["bottom_buy"]["rule"] == "B"


def test_saved_settings_keep_only_changes_and_never_touch_config_yaml(project):
    before = (project / "config.yaml").read_text(encoding="utf-8")
    config = load_config(project / "config.yaml")
    path = overrides_path(config, project)
    assert save_overrides(config, project, {**current(config), "weeks_above_to_buy": 3}) == {"weeks_above_to_buy": 3}
    assert load_overrides(path) == {"weeks_above_to_buy": 3}
    assert effective(config, project)["band"]["weeks_above_to_buy"] == 3
    assert save_overrides(config, project, current(config)) == {} and not path.exists()     # back to defaults
    assert (project / "config.yaml").read_text(encoding="utf-8") == before


# ---------------------------------------------------------------- pages

def test_signals_page_matches_the_backtest(app):
    status, page = app.route("GET", "/api/signals")
    assert status == 200
    assert [(s["trade_on"], s["action"], s["reason"]) for s in page["signals"]] == \
        list(GOLDEN_SIGNALS[["trade on", "action", "reason"]].itertuples(index=False, name=None))
    last = page["signals"][-1]
    assert last["open"] and last["worked"] is None and last["until"] is None
    assert sum(k["signals"] for k in page["summary"]) == len(GOLDEN_SIGNALS)
    s = page["status"]
    assert s["data_through"] == "2026-11-16" and s["holding"] == "BTC"
    assert s["hold_through"]["active"] and s["bottom_buy"]["used_this_cycle"]       # after the 2026 bottom buy
    assert s["sell_window"]["open"] and s["sell_window"]["opens_on"] == "2025-01-20"
    assert json.dumps(page, allow_nan=False)                                       # valid JSON, no NaN


def test_a_sell_worked_if_bitcoin_was_cheaper_at_the_rebuy(app):
    _, page = app.route("GET", "/api/signals")
    for s in page["signals"][:-1]:
        assert s["worked"] == (s["btc_move_pct"] < 0 if s["action"] == "SELL" else s["btc_move_pct"] > 0)


def test_testing_settings_compares_without_saving(app, project):
    status, result = app.route("POST", "/api/settings/test", {"weeks_above_to_buy": 3})
    assert status == 200
    assert result["current"]["switches"] == len(GOLDEN_SIGNALS)
    assert result["current"]["stats"]["final $"] != result["proposed"]["stats"]["final $"]
    assert not overrides_path(load_config(project / "config.yaml"), project).exists()
    same = app.route("POST", "/api/settings/test", {})[1]
    assert same["current"]["stats"] == same["proposed"]["stats"] and not same["changes_holding_now"]


def test_saving_settings_changes_what_the_pages_show(app):
    status, page = app.route("POST", "/api/settings", {"park": "cash"})
    assert status == 200 and page["changed"] == {"park": "cash"}
    assert {f["name"]: f["value"] for f in app.route("GET", "/api/settings")[1]["fields"]}["park"] == "cash"
    assert all(s["to"] in ("BTC", "cash") for s in app.route("GET", "/api/signals")[1]["signals"])
    assert app.route("POST", "/api/settings", {"park": "sp500"})[1]["changed"] == {}


def test_bad_settings_are_refused(app):
    status, page = app.route("POST", "/api/settings", {"sma_weeks": 500})
    assert status == 400 and "SMA length" in page["detail"]
    assert app.route("GET", "/api/settings")[1]["changed"] == {}


def test_account_page_shows_alpaca_and_the_bots_log(app, project):
    log = TradeLog(project / "data" / "paper_trading.db")
    try:
        run = log.start_run()
        log.finish_run(run, "in sync", "account matches target", account_value=100_500.0, cash=500.0)
    finally:
        log.close()
    status, page = app.route("GET", "/api/account")
    assert status == 200 and page["alpaca_error"] is None
    assert page["alpaca"]["value"] == pytest.approx(100_500) and page["alpaca"]["positions"][0]["symbol"] == "BTCUSD"
    assert page["runs"][0]["status"] == "in sync"


def test_account_page_still_works_when_alpaca_cannot_be_reached(project):
    def broken():
        raise ConnectionError("no network")
    status, page = Client(project, broken).route("GET", "/api/account")
    assert status == 200 and "no network" in page["alpaca_error"] and page["alpaca"] is None


# ---------------------------------------------------------------- the web server

def test_server_serves_the_built_page(app):
    r = app.http.get("/")
    assert r.status_code == 200 and "<title>Halving strategy</title>" in r.text


def test_missing_price_files_give_a_clear_error(project, tmp_path):
    config = yaml.safe_load((project / "config.yaml").read_text(encoding="utf-8"))
    config["data"]["dir"] = str(tmp_path / "empty")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
    status, page = Client(tmp_path, lambda: FakeAlpaca()).route("GET", "/api/signals")
    assert status == 500 and "pipeline update" in page["detail"]


def test_server_refuses_other_hosts_and_changes_from_other_pages(app):
    http = app.http
    assert http.get("/api/account", headers={"Host": "attacker.example"}).status_code == 400
    body = json.dumps({"park": "cash"})
    r = http.post("/api/settings", content=body, headers={"Content-Type": "text/plain"})
    assert r.status_code == 403 and "only accepted from the dashboard" in r.json()["detail"]
    r = http.post("/api/settings", content="not json", headers={"X-Dashboard": "1", "Content-Type": "application/json"})
    assert r.status_code == 422
    r = http.post("/api/settings", content=body, headers={"X-Dashboard": "1", "Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["changed"] == {"park": "cash"}
