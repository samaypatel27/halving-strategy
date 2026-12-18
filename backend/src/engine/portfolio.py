"""Cash, positions and the trade ledger."""
from typing import NamedTuple

import pandas as pd


class Trade(NamedTuple):
    time: pd.Timestamp
    asset: str
    side: str          # "BUY" or "SELL"
    qty: float
    price: float       # fill price, including slippage
    fee: float         # in account currency


class Portfolio:
    def __init__(self, cash):
        self.cash = float(cash)
        self.positions = {}
        self.ledger = []

    def buy(self, time, asset, spend, price, fee_rate):
        """Spend `spend` of cash: the fee comes out of it and the rest buys the asset at `price`."""
        fee = spend * fee_rate
        qty = (spend - fee) / price
        self.cash -= spend
        self.positions[asset] = self.positions.get(asset, 0.0) + qty
        self.ledger.append(Trade(time, asset, "BUY", qty, price, fee))

    def sell(self, time, asset, qty, price, fee_rate):
        proceeds = qty * price
        fee = proceeds * fee_rate
        self.cash += proceeds - fee
        left = self.positions[asset] - qty
        if left <= 1e-12 * qty:
            del self.positions[asset]
        else:
            self.positions[asset] = left
        self.ledger.append(Trade(time, asset, "SELL", qty, price, fee))

    def value(self, prices):
        """Cash plus positions, valued at `prices` (asset -> price)."""
        return self.cash + sum(qty * prices[asset] for asset, qty in self.positions.items())
