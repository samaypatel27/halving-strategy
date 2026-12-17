"""The trading rules: when to hold Bitcoin and when to sell."""
import numpy as np
import pandas as pd

from engine import Strategy
from halving.indicators import bottom_checks


def in_sell_window(when, halvings, months):
    """True if `when` is at least months[0] months after the most recent halving (and, if months[1]
    is set, before that many months). Since it's always measured from the MOST RECENT halving, the
    window automatically ends when the next halving happens."""
    h = halvings[halvings <= when]
    if len(h) == 0:
        return False
    h = h.max()
    lo, hi = months
    return when >= h + pd.DateOffset(months=lo) and (hi is None or when < h + pd.DateOffset(months=hi))


def band_pi_positions(dates, weekly, pi_cross, halvings, *, test_start, weeks_to_buy, sell_window_months,
                      window_applies_to, use_pi, use_window, use_bottom=False, checks=None,
                      bottom_rule=None, btc_ma_weeks=None):
    """Walk the band rules day by day so the daily Pi Cycle can step in.

    Returns (positions, reasons): positions[d] is 1 if we hold Bitcoin after day d's close, else 0;
    reasons maps each signal day to why it fired.

    - Band SELL: a week opens below the band. Band BUY: `weeks_to_buy` weekly opens in a row above it.
    - Pi Cycle SELL: the fast SMA crosses above the slow line at a daily close.
    - After a Pi Cycle sell, price is still far above the band, so the band would buy straight back.
      The band has to RESET first: a week must open below the band before a band buy counts again.
    - use_window: a Pi Cycle sell (and, if window_applies_to == "all", a band sell too) only counts
      inside the sell window. Outside the window that sell signal is ignored.
    - use_bottom (needs checks, bottom_rule and btc_ma_weeks): after the FIRST sell following a halving,
      check every Monday (using last week's data) whether the bottom checks pass. If they do while we're
      out of Bitcoin: BOTTOM BUY (once per cycle). Price is then still below the band, so band sells are
      ignored until the sell window of the NEXT halving opens.
    """
    start = pd.Timestamp(test_start)
    streak_by_week = {}
    streak = 0
    for wk, row in weekly.iterrows():
        streak = streak + 1 if row["above"] else 0
        streak_by_week[wk] = streak
    state, need_reset, started = 1, False, False
    out, reasons = [], {}
    last_halving = halvings[halvings <= start].max()
    sold_this_cycle, bottom_used, hold_until = False, False, None
    for i, d in enumerate(dates):
        nxt = d + pd.Timedelta(days=1)                       # positions[d] = holding after day d's close
        if not started:
            if nxt >= start:
                started, state = True, 1                     # trading starts: buy, like buy & hold
            out.append(state)
            continue
        newest = halvings[halvings <= d].max()
        if newest > last_halving:                            # a new halving: new cycle
            last_halving, sold_this_cycle, bottom_used = newest, False, False
        pi_ok = (not use_window) or in_sell_window(d, halvings, sell_window_months)
        band_sell_ok = ((not use_window) or window_applies_to == "pi"
                        or in_sell_window(d, halvings, sell_window_months))
        holding_through = hold_until is not None and (hold_until is pd.NaT or d < hold_until)
        if holding_through:
            band_sell_ok = False                             # hold-through after a bottom buy
        else:
            hold_until = None
        # weekly band decision, made at Sunday's close = Monday's open
        if nxt in streak_by_week:
            row = weekly.loc[nxt]
            if row["below"]:
                need_reset = False                           # the band has reset
                if state == 1 and band_sell_ok:
                    state = 0
                    reasons[d] = "Band sell"
                    sold_this_cycle = True
            elif state == 0 and streak_by_week[nxt] >= weeks_to_buy and not need_reset:
                state = 1
                reasons[d] = "Band buy"
            # bottom buy: only after we've sold in this cycle, once per cycle, while out of Bitcoin
            if use_bottom and state == 0 and sold_this_cycle and not bottom_used:
                ok, c1, c2, c3 = bottom_checks(nxt - pd.Timedelta(days=7), checks, bottom_rule)
                if ok:
                    state, bottom_used, need_reset = 1, True, False
                    reasons[d] = (f"Bottom buy (below {btc_ma_weeks}w avg"
                                  + (", dollar down" if c2 else "") + (", low volatility" if c3 else "") + ")")
                    later = halvings[halvings > d]
                    hold_until = ((later.min() + pd.DateOffset(months=sell_window_months[0]))
                                  if len(later) else pd.NaT)
        # daily Pi Cycle decision, made at the daily close
        if use_pi and pi_cross[i] and state == 1 and pi_ok:
            state, need_reset = 0, True
            reasons[d] = "Pi Cycle Top sell"
            sold_this_cycle = True
            hold_until = None
        out.append(state)
    return pd.Series(out, index=dates), reasons


class HalvingStrategy(Strategy):
    """The same rules as band_pi_positions(), for the engine: one bar at a time, using only the past.

    Weekly decisions are made at Sunday's close. The band is built from the weeks finished by then
    and compared with that close.

    `park` is the asset to hold while out of Bitcoin (None = cash). `reasons` maps each signal day
    to why it fired.
    """

    def __init__(self, *, test_start, halvings, sma_weeks, ema_weeks, weeks_to_buy, pi_fast, pi_slow,
                 pi_multiplier, sell_window_months, window_applies_to, btc_ma_weeks, dxy_ma_weeks,
                 vol_weeks, vol_normal_weeks, bottom_rule, use_pi=True, use_window=True, use_bottom=True,
                 park="SPY", asset="BTC", dollar="DXY"):
        self.test_start = pd.Timestamp(test_start)
        self.halvings = pd.to_datetime(halvings)
        self.sma_weeks, self.ema_weeks, self.weeks_to_buy = sma_weeks, ema_weeks, weeks_to_buy
        self.pi_fast, self.pi_slow, self.pi_multiplier = pi_fast, pi_slow, pi_multiplier
        self.sell_window_months, self.window_applies_to = tuple(sell_window_months), window_applies_to
        self.btc_ma_weeks, self.dxy_ma_weeks = btc_ma_weeks, dxy_ma_weeks
        self.vol_weeks, self.vol_normal_weeks, self.bottom_rule = vol_weeks, vol_normal_weeks, bottom_rule
        self.use_pi, self.use_window, self.use_bottom = use_pi, use_window, use_bottom
        self.park, self.asset, self.dollar = park, asset, dollar

        self.reasons = {}
        self.weekly_closes = []
        self.ema = None
        self.streak = 0
        self.vols = []
        self.dxy_weeks = {}          # Friday -> last dollar index value of the week ending that day
        self.dxy_seen = None
        self.holding = True
        self.need_reset = False
        self.sold_this_cycle = False
        self.bottom_used = False
        self.hold_until = None
        past = self.halvings[self.halvings <= self.test_start]
        self.last_halving = past.max()

    def on_bar(self, history):
        day = history.date
        week = self._finish_week(history) if day.day_of_week == 6 else None
        if day >= self.test_start:
            self._decide(history, day, week)
        if self.holding:
            return {self.asset: 1.0}
        return {} if self.park is None else {self.park: 1.0}

    def _read_dollar(self, history):
        new = history.series(self.dollar, after=self.dxy_seen)
        for date, value in new.dropna().items():
            self.dxy_weeks[date + pd.Timedelta(days=(4 - date.day_of_week) % 7)] = value
        self.dxy_seen = history.date

    def _finish_week(self, history):
        """Add the week that ends today. Returns (opened above the band, below the band)."""
        close = history.price(self.asset)
        self.weekly_closes.append(close)
        alpha = 2 / (self.ema_weeks + 1)
        self.ema = close if self.ema is None else (1 - alpha) * self.ema + alpha * close
        if len(self.weekly_closes) > self.vol_weeks:
            returns = np.diff(np.log(self.weekly_closes[-self.vol_weeks - 1:]))
            self.vols.append(returns.std(ddof=1))
        if len(self.weekly_closes) == 1:        # the very first week has no earlier band to compare with
            return None
        lines = [self.ema]
        if len(self.weekly_closes) >= self.sma_weeks:
            lines.append(np.mean(self.weekly_closes[-self.sma_weeks:]))
        above, below = close > max(lines), close < min(lines)
        self.streak = self.streak + 1 if above else 0
        return above, below

    def _bottom_checks(self, day):
        """(rule passes, dollar down, low volatility) for the week that ends today."""
        closes = self.weekly_closes
        c1 = len(closes) >= self.btc_ma_weeks and closes[-1] < np.mean(closes[-self.btc_ma_weeks:])
        dollar = [v for friday, v in self.dxy_weeks.items() if friday <= day][-self.dxy_ma_weeks:]
        c2 = len(dollar) == self.dxy_ma_weeks and dollar[-1] < np.mean(dollar)
        c3 = (len(self.vols) >= self.vol_normal_weeks
              and self.vols[-1] < np.mean(self.vols[-self.vol_normal_weeks:]))
        ok = (c1 and c2 and c3) if self.bottom_rule == "A" else (c1 and (c2 or c3))
        return ok, c2, c3

    def _pi_crossed(self, history):
        closes = history.closes(self.asset, self.pi_slow + 1)
        if len(closes) <= self.pi_slow:
            return False
        fast, previous_fast = closes[-self.pi_fast:].mean(), closes[-self.pi_fast - 1:-1].mean()
        slow = self.pi_multiplier * closes[1:].mean()
        previous_slow = self.pi_multiplier * closes[:-1].mean()
        return fast > slow and previous_fast <= previous_slow

    def _decide(self, history, day, week):
        newest = self.halvings[self.halvings <= day].max()
        if newest > self.last_halving:                       # a new halving: new cycle
            self.last_halving, self.sold_this_cycle, self.bottom_used = newest, False, False
        holding_through = self.hold_until is not None and (self.hold_until is pd.NaT or day < self.hold_until)
        if not holding_through:
            self.hold_until = None

        if week is not None:
            above, below = week
            if below:
                self.need_reset = False
                if (self.holding and not holding_through          # hold-through after a bottom buy
                        and (self.window_applies_to == "pi" or self._in_window(day))):
                    self.holding = False
                    self.reasons[day] = "Band sell"
                    self.sold_this_cycle = True
            elif not self.holding and self.streak >= self.weeks_to_buy and not self.need_reset:
                self.holding = True
                self.reasons[day] = "Band buy"
            if self.use_bottom and not self.holding and self.sold_this_cycle and not self.bottom_used:
                self._try_bottom_buy(history, day)

        if self.use_pi and self.holding and self._pi_crossed(history) and self._in_window(day):
            self.holding, self.need_reset = False, True
            self.reasons[day] = "Pi Cycle Top sell"
            self.sold_this_cycle = True
            self.hold_until = None

    def _in_window(self, day):
        return (not self.use_window) or in_sell_window(day, self.halvings, self.sell_window_months)

    def _try_bottom_buy(self, history, day):
        self._read_dollar(history)
        ok, dollar_is_down, low_vol = self._bottom_checks(day)
        if not ok:
            return
        self.holding, self.bottom_used, self.need_reset = True, True, False
        self.reasons[day] = (f"Bottom buy (below {self.btc_ma_weeks}w avg"
                             + (", dollar down" if dollar_is_down else "")
                             + (", low volatility" if low_vol else "") + ")")
        later = self.halvings[self.halvings > day]
        self.hold_until = ((later.min() + pd.DateOffset(months=self.sell_window_months[0]))
                           if len(later) else pd.NaT)
