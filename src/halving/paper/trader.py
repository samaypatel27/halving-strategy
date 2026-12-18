"""Bring the Alpaca paper account in line with the strategy's target. Alpaca is the source of truth: every
run starts from the account's real positions, cash and open orders, never from what a past run did."""
import logging
import math
import time
from dataclasses import dataclass, field

from halving.paper.alpaca import check_paper_account

log = logging.getLogger("halving.paper")
NOT_FILLED_FOR_GOOD = {"canceled", "expired", "rejected", "suspended", "stopped"}


@dataclass
class Holding:
    asset: str
    symbol: str
    qty: str                     # as Alpaca reports it, so a sell can close the position exactly
    value: float


@dataclass
class AccountState:
    number: str
    cash: float
    equity: float
    holdings: dict               # asset -> Holding, for the assets the strategy trades
    other: list                  # symbols of positions the bot does not manage
    open_orders: list            # open orders in the managed symbols
    market_open: bool            # the US stock market
    positions: list


@dataclass
class Plan:
    sells: list = field(default_factory=list)       # assets to sell now
    buy: str = None                                  # asset to buy now, after the sells have filled
    waiting: list = field(default_factory=list)     # (asset, side) that must wait for the stock market

    @property
    def in_sync(self):
        return not (self.sells or self.buy or self.waiting)


@dataclass
class Outcome:
    status: str                  # "in sync", "traded", "waiting" or "dry run"
    message: str
    plan: Plan
    orders: list = field(default_factory=list)
    after: AccountState = None


def _key(symbol):
    return symbol.replace("/", "")       # crypto positions are reported as BTCUSD, orders use BTC/USD


def is_crypto(symbol):
    return "/" in symbol


def read_state(client, symbols):
    account = client.account()
    check_paper_account(account)
    by_key = {_key(s): a for a, s in symbols.items()}
    holdings, other = {}, []
    positions = client.positions()
    for p in positions:
        asset = by_key.get(_key(p["symbol"]))
        if asset is None:
            other.append(p["symbol"])
        else:
            holdings[asset] = Holding(asset, p["symbol"], p.get("qty_available") or p["qty"], float(p["market_value"]))
    open_orders = [o for o in client.open_orders() if _key(o["symbol"]) in by_key]
    return AccountState(account["account_number"], float(account["cash"]), float(account["equity"]), holdings,
                        other, open_orders, bool(client.clock()["is_open"]), positions)


def make_plan(target, state, symbols, *, min_position_usd):
    """What to do now, and what has to wait. Crypto trades around the clock; stocks only while the market is
    open. Sells come first, and the buy waits until every sell can happen."""
    def can_trade(asset):
        return is_crypto(symbols[asset]) or state.market_open

    held = [a for a, h in state.holdings.items() if h.value >= min_position_usd]
    wrong = [a for a in held if a != target]
    plan = Plan(sells=[a for a in wrong if can_trade(a)], waiting=[(a, "sell") for a in wrong if not can_trade(a)])
    if target is not None and target not in held:
        if plan.waiting or not can_trade(target):
            plan.waiting.append((target, "buy"))
        else:
            plan.buy = target
    return plan


def order_id(client, signal, side, asset):
    """halving-<switch day>-<side>-<asset>-<n>: the same for every run that acts on the same switch, so a
    repeated request is rejected by Alpaca. n counts earlier attempts that ended without the account matching."""
    base = f"halving-{signal.since:%Y%m%d}-{side}-{asset}"
    n = 1
    while client.order_by_client_id(f"{base}-{n}") is not None:
        n += 1
    return f"{base}-{n}"


def wait_for_fill(client, order, *, timeout, sleep=time.sleep, clock=time.monotonic):
    deadline = clock() + timeout
    while order["status"] != "filled" and order["status"] not in NOT_FILLED_FOR_GOOD and clock() < deadline:
        sleep(1)
        order = client.order(order["id"])
    return order


def place(client, signal, asset, side, symbols, *, qty=None, notional=None, timeout, sleep, trade_log, run_id):
    symbol = symbols[asset]
    cid = order_id(client, signal, side, asset)
    log.info("%s %s %s (%s)", side.upper(), symbol, f"qty {qty}" if qty else f"${notional}", cid)
    order = client.submit_order(client_order_id=cid, symbol=symbol, side=side, qty=qty, notional=notional,
                                time_in_force="gtc" if is_crypto(symbol) else "day")
    if trade_log:
        trade_log.record_order(run_id, order)
    order = wait_for_fill(client, order, timeout=timeout, sleep=sleep)
    if trade_log:
        trade_log.record_order(run_id, order)
    if order["status"] in NOT_FILLED_FOR_GOOD:
        raise RuntimeError(f"{side} order for {symbol} ended {order['status']} ({cid})")
    log.info("  %s: %s at %s", order["status"], order.get("filled_qty"), order.get("filled_avg_price"))
    return order


def describe(plan, symbols):
    parts = [f"sell {symbols[a]}" for a in plan.sells]
    if plan.buy:
        parts.append(f"buy {symbols[plan.buy]}")
    parts += [f"{side} {symbols[a]} when the stock market opens" for a, side in plan.waiting]
    return "; ".join(parts) or "nothing: the account already matches"


def run_once(client, signal, symbols, *, settings, dry_run=False, trade_log=None, run_id=None, sleep=time.sleep):
    """One run: read the account, compare with the target, trade if needed. Returns an Outcome."""
    state = read_state(client, symbols)
    if state.other:
        raise RuntimeError(f"the account holds positions the bot does not manage: {', '.join(state.other)}; "
                           "close them first")
    plan = make_plan(signal.target, state, symbols, min_position_usd=settings["min_position_usd"])
    log.info("account %s: cash $%s, value $%s, holding %s; stock market %s", state.number, f"{state.cash:,.2f}",
             f"{state.equity:,.2f}",
             ", ".join(f"{h.symbol} ${h.value:,.2f}" for h in state.holdings.values()) or "nothing",
             "open" if state.market_open else "closed")
    log.info("plan: %s", describe(plan, symbols))

    if dry_run:
        return Outcome("dry run", f"would {describe(plan, symbols)}", plan, after=state)
    if state.open_orders:                       # an earlier run's order is still working: never add to it
        for o in state.open_orders:
            if trade_log and str(o.get("client_order_id", "")).startswith("halving-"):
                trade_log.record_order(run_id, o)
        names = ", ".join(f"{o['side']} {o['symbol']} ({o['status']})" for o in state.open_orders)
        return Outcome("waiting", f"open order(s) from an earlier run: {names}", plan, after=state)

    orders = []
    kw = dict(timeout=settings["fill_timeout"], sleep=sleep, trade_log=trade_log, run_id=run_id)
    for asset in plan.sells:
        orders.append(place(client, signal, asset, "sell", symbols, qty=state.holdings[asset].qty, **kw))
    if orders and orders[-1]["status"] != "filled":
        status, message = "waiting", "a sell has not filled yet; the buy waits for the next run"
    else:
        if plan.buy:
            cash = float(client.account()["cash"])
            notional = math.floor(cash * (1 - settings["cash_buffer"]) * 100) / 100
            if notional < settings["min_position_usd"]:
                raise RuntimeError(f"no cash to buy {symbols[plan.buy]} (cash ${cash:,.2f})")
            orders.append(place(client, signal, plan.buy, "buy", symbols, notional=f"{notional:.2f}", **kw))
        unfilled = [o for o in orders if o["status"] != "filled"]
        if plan.waiting or unfilled:
            status = "waiting"
            message = describe(Plan(waiting=plan.waiting), symbols) if plan.waiting else "an order has not filled yet"
        else:
            status, message = ("traded", describe(plan, symbols)) if orders else ("in sync", "account matches target")

    if trade_log:
        _update_pending(trade_log, run_id, plan, signal)
    return Outcome(status, message, plan, orders, read_state(client, symbols))


def _update_pending(trade_log, run_id, plan, signal):
    """Pending trades are those waiting for the stock market. One stays open while it still waits for the
    same switch; it is done once it no longer waits, and cancelled if the strategy switched again."""
    since = str(signal.since.date())
    still = set(plan.waiting)
    for p in trade_log.open_pending():
        if p["since"] != since:
            trade_log.resolve_pending(p["id"], run_id, "cancelled")
        elif (p["asset"], p["side"]) in still:
            still.discard((p["asset"], p["side"]))
        else:
            trade_log.resolve_pending(p["id"], run_id, "done")
    for asset, side in plan.waiting:
        if (asset, side) in still:
            trade_log.add_pending(run_id, asset, side, since)
