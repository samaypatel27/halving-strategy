"""A small client for Alpaca's trading API that only ever talks to the PAPER endpoint."""
import time
from urllib.parse import urlparse

import requests

from halving.pipeline.sources import RetryableError, with_retries

PAPER_URL = "https://paper-api.alpaca.markets"


class LiveAccountError(Exception):
    """The settings or the account look like real money. Nothing is sent."""


class AlpacaError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def check_paper_settings(base_url, key_id):
    """Refuse anything but the paper endpoint and paper keys (paper key IDs start with PK, live ones with AK)."""
    url = urlparse(base_url or "")
    if (url.scheme, url.netloc, url.path.rstrip("/")) != ("https", "paper-api.alpaca.markets", ""):
        raise LiveAccountError(f"ALPACA_BASE_URL must be {PAPER_URL}; refusing {base_url!r}")
    if not key_id:
        raise LiveAccountError("ALPACA_API_KEY_ID is not set (put the paper keys in .env)")
    if not key_id.startswith("PK"):
        raise LiveAccountError("ALPACA_API_KEY_ID does not start with PK, so it is not a paper key; refusing")


def check_paper_account(account):
    """Paper account numbers start with PA."""
    number = str(account.get("account_number", ""))
    if not number.startswith("PA"):
        raise LiveAccountError(f"account {number!r} is not a paper account (paper accounts start with PA); refusing")


class Alpaca:
    def __init__(self, base_url, key_id, secret, *, retry, session=None, sleep=time.sleep):
        check_paper_settings(base_url, key_id)
        self.base = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers.update({"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret or ""})
        self.retry, self.sleep = retry, sleep

    def _request(self, method, path, *, params=None, body=None, missing_ok=False):
        def call():
            r = self.session.request(method, self.base + path, params=params, json=body, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                raise RetryableError(f"HTTP {r.status_code}")
            return r

        r = with_retries(call, what=f"Alpaca {method} {path}", sleep=self.sleep, **self.retry)
        if r.status_code == 404 and missing_ok:
            return None
        if r.status_code >= 400:
            raise AlpacaError(f"Alpaca {method} {path}: HTTP {r.status_code} {r.text[:300]}", r.status_code)
        return r.json() if r.content else None

    def account(self):
        return self._request("GET", "/v2/account")

    def positions(self):
        return self._request("GET", "/v2/positions")

    def open_orders(self):
        return self._request("GET", "/v2/orders", params={"status": "open", "limit": 500})

    def clock(self):
        return self._request("GET", "/v2/clock")

    def order(self, order_id):
        return self._request("GET", f"/v2/orders/{order_id}")

    def order_by_client_id(self, client_order_id):
        return self._request("GET", "/v2/orders:by_client_order_id",
                             params={"client_order_id": client_order_id}, missing_ok=True)

    def submit_order(self, *, client_order_id, symbol, side, time_in_force, qty=None, notional=None):
        """A market order. If it was already received (for example the answer to a first attempt got
        lost), Alpaca rejects the repeated client_order_id and the existing order is returned instead."""
        body = {"symbol": symbol, "side": side, "type": "market", "time_in_force": time_in_force,
                "client_order_id": client_order_id}
        body.update({"qty": qty} if qty is not None else {"notional": notional})
        try:
            return self._request("POST", "/v2/orders", body=body)
        except AlpacaError as error:
            existing = self.order_by_client_id(client_order_id) if error.status == 422 else None
            if existing is None:
                raise
            return existing
