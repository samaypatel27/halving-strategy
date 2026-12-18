"""Turns target weights into fills."""

TOLERANCE = 1e-9      # ignore differences smaller than this share of account value


class Broker:
    """Fees and slippage are fractions, either one number or a dict per asset (missing = 0)."""

    def __init__(self, fee=0.0, slippage=0.0):
        self.fee = fee
        self.slippage = slippage
        self.pending = None          # target weights waiting to be filled

    def _rate(self, rates, asset):
        return rates.get(asset, 0.0) if isinstance(rates, dict) else rates

    def submit(self, target):
        if any(w < 0 for w in target.values()) or sum(target.values()) > 1 + TOLERANCE:
            raise ValueError(f"weights must be non-negative and add to at most 1: {target}")
        self.pending = dict(target)

    def fill(self, portfolio, market, date, column="open"):
        """Trade towards the pending target at today's `column` price.

        Sells go first. An asset with no bar today cannot trade: its order stays pending, and buys
        wait until every sell has filled, so the money sits in cash until then.
        """
        if self.pending is None:
            return
        target = self.pending
        prices = {}
        for asset in set(target) | set(portfolio.positions):
            price = market.price(asset, date, column)
            prices[asset] = price if price is not None else market.last_close(asset, date)
        equity = portfolio.value(prices)
        gaps = {asset: target.get(asset, 0.0) * equity - portfolio.positions.get(asset, 0.0) * prices[asset]
                for asset in prices}
        complete = True

        for asset, gap in sorted(gaps.items()):
            if gap < -TOLERANCE * equity:
                if market.price(asset, date, column) is None:
                    complete = False
                    continue
                price = prices[asset] * (1 - self._rate(self.slippage, asset))
                held = portfolio.positions[asset]
                qty = held if target.get(asset, 0.0) == 0 else min(held, -gap / prices[asset])
                portfolio.sell(date, asset, qty, price, self._rate(self.fee, asset))
        if not complete:
            return

        buys = [(a, g) for a, g in sorted(gaps.items()) if g > TOLERANCE * equity]
        fully_invested = sum(target.values()) > 1 - TOLERANCE
        for n, (asset, gap) in enumerate(buys):
            if market.price(asset, date, column) is None:
                complete = False
                continue
            last = n == len(buys) - 1 and fully_invested and complete
            spend = portfolio.cash if last else min(portfolio.cash, gap)
            price = prices[asset] * (1 + self._rate(self.slippage, asset))
            portfolio.buy(date, asset, spend, price, self._rate(self.fee, asset))
        if complete:
            self.pending = None
