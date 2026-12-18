import os, time
import requests
import pandas as pd

FILE = "btc_daily_full.csv"
START = "2012-01-01"     # Bitstamp has BTC/USD prices back to 2011
END   = "2026-11-17"     # today

def fetch_bitstamp(start, end):
    """Daily BTC/USD candles from Bitstamp (one of the oldest exchanges), 1000 days per request."""
    url = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
    t, end_s = int(pd.Timestamp(start, tz="UTC").timestamp()), 
    nt(pd.Timestamp(end, tz="UTC").timestamp())
    rows = []
    while t < end_s:
        for attempt in range(6):
            r = requests.get(url, params={"step": 86400, "limit": 1000, "start": t}, timeout=30)
            if r.status_code == 200:
                break
            time.sleep(1 + attempt)
        r.raise_for_status()
        batch = r.json()["data"]["ohlc"]
        if not batch:
            break
        rows += batch
        last = int(batch[-1]["timestamp"])
        if last + 86400 <= t:
            break
        t = last + 86400
        print(f"  got data up to {pd.Timestamp(last, unit='s').date()}")
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["timestamp"].astype(int), unit="s").dt.normalize()
    df = df.drop_duplicates("date").sort_values("date").set_index("date")
    df = df[["open", "high", "low", "close"]].astype(float)
    return df[df.index < pd.Timestamp(end)]

if os.path.exists(FILE):
    print("Data already saved - skipping download.")
else:
    fetch_bitstamp(START, END).to_csv(FILE)
data = pd.read_csv(FILE, index_col=0, parse_dates=True)
print(f"{len(data)} days, {data.index[0].date()} to {data.index[-1].date()}")
print(data.tail(3))

# ---------------- Download S&P 500 daily prices (SPY fund, adjusted for dividends) ----------------
import os
import pandas as pd

SPX_FILE = "spy_daily.csv"
if os.path.exists(SPX_FILE):
    print("S&P 500 data already saved - skipping download.")
else:
    try:
        import yfinance as yf
        spy = yf.download("SPY", start="2012-01-01", end="2026-11-18", auto_adjust=True, progress=False)
        spy = spy["Close"].squeeze().rename("close")
    except Exception as e:
        print("yfinance failed, trying Stooq instead:", e)
        spy = pd.read_csv("https://stooq.com/q/d/l/?s=spy.us&i=d", index_col=0, parse_dates=True)["Close"].rename("close")
    spy.index = pd.to_datetime(spy.index).tz_localize(None).normalize()
    spy.to_frame().to_csv(SPX_FILE)
spx = pd.read_csv(SPX_FILE, index_col=0, parse_dates=True)["close"]
print(f"{len(spx)} S&P 500 trading days, {spx.index[0].date()} to {spx.index[-1].date()}")

import numpy as np
import pandas as pd

# ---------------- Settings (Rabinovich's band rules, fixed; only the parking spot is ours) ----------------
SMA_WEEKS = 20               # 20-week simple moving average
EMA_WEEKS = 20               # 21-week exponential moving average
WEEKS_ABOVE_TO_BUY = 2       # buy after this many weekly opens in a row above the band
TEST_START = "2020-05-11"    # the 2020 halving (a Monday): trading and results start here
FEE = 0.001                  # 0.1% per buy and per sell
START_CASH = 10_000
PARK = "sp500"               # where the money goes while out of Bitcoin: "sp500" or "cash"
USE_PI_CYCLE = True          # add Rabinovich's Pi Cycle Top sell on top of the band
PI_FAST, PI_SLOW = 111, 350  # Pi Cycle: 111-day SMA vs 2 x 350-day SMA (daily closes)
SELL_WINDOW_MONTHS = (9, None)  # sells only allowed from 9 months after a halving until the next halving
                                # (None = no upper limit; e.g. (9, 18) would allow sells only 9-18 months after)
WINDOW_APPLIES_TO = "all"    # "pi"  = only the Pi Cycle sell must be in the window (band sells work any time)
                             # "all" = Pi Cycle AND band sells must be in the window
HALVINGS = pd.to_datetime(["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20"])

# Bottom buy (Option B): once we've sold after a halving, buy back early near the bottom when
#   check 1 MUST pass:  BTC's last weekly close is below its 200-week average (= average price of ~one whole cycle)
#   and at least ONE of:
#   check 2: the dollar is trending down (DXY's last weekly close is below its 20-week average)
#   check 3: volatility is low (std of the last 8 weekly returns is below its average over the past 52 weeks)
USE_BOTTOM_BUY = True
BOTTOM_RULE = "B"            # "B" = check 1 + at least one of checks 2/3,   "A" = all 3 checks
BTC_MA_WEEKS = 174          # ~3 years 4 months = one cycle (M'bakob)
DXY_MA_WEEKS = 20
VOL_WEEKS, VOL_NORMAL_WEEKS = 8, 52
DXY_FILE = "dxy_daily.csv"

# ---------------- Daily Bitcoin prices ----------------
data = pd.read_csv(FILE, index_col=0, parse_dates=True)
data = data[data["close"] > 0]
C = data["close"].to_numpy()
DATES = data.index

# ---------------- Weekly candles (weeks run Monday to Sunday, UTC) ----------------
weekly = data.resample("W-MON", label="left", closed="left").agg(
    {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
weekly["sma"] = weekly["close"].rolling(SMA_WEEKS).mean()
weekly["ema"] = weekly["close"].ewm(span=EMA_WEEKS, adjust=False).mean()
# At the OPEN of a week we only know the averages of the weeks that have already finished,
# so compare this week's open with LAST week's band (no peeking ahead).
weekly["band_top"] = weekly[["sma", "ema"]].max(axis=1).shift(1)
weekly["band_bottom"] = weekly[["sma", "ema"]].min(axis=1).shift(1)
weekly["above"] = weekly["open"] > weekly["band_top"]
weekly["below"] = weekly["open"] < weekly["band_bottom"]
weekly = weekly.dropna(subset=["band_top"])

def band_positions(weeks_to_buy=WEEKS_ABOVE_TO_BUY):
    """Walk week by week. Hold Bitcoin from TEST_START; sell when a week opens below the band;
    buy back after `weeks_to_buy` weekly opens in a row above the band. Inside the band: do nothing."""
    start = pd.Timestamp(TEST_START)
    state, streak, out = 1, 0, []
    for wk, row in weekly.iterrows():
        streak = streak + 1 if row["above"] else 0
        if wk >= start:
            if wk == weekly.index[weekly.index >= start][0]:
                state = 1                                   # trading starts: buy, like buy & hold
            elif state == 1 and row["below"]:
                state = 0                                   # opened below the band: SELL
            elif state == 0 and streak >= weeks_to_buy:
                state = 1                                   # opened above the band 2 weeks in a row: BUY
        out.append(state)
    wk_state = pd.Series(out, index=weekly.index)
    # A Monday-open trade happens at Sunday's close (crypto trades 24/7, so they're the same price).
    # pos[d] = what we hold after the close of day d = the state of the week that starts the next day.
    week_of_next_day = (DATES + pd.Timedelta(days=1)).to_period("W-SUN").start_time
    pos = wk_state.reindex(week_of_next_day, method="ffill").fillna(1).astype(int).to_numpy()
    return pd.Series(pos, index=DATES), wk_state

# ---------------- Bottom-buy checks (weekly, only using weeks that have finished) ----------------
import os
if not os.path.exists(DXY_FILE):                             # download the US Dollar Index once
    import yfinance as yf
    _d = yf.download("DX-Y.NYB", start="2011-01-01", auto_adjust=True, progress=False)["Close"]
    if isinstance(_d, pd.DataFrame):
        _d = _d.iloc[:, 0]
    _d.index = pd.to_datetime(_d.index).tz_localize(None)
    _d.dropna().rename("close").to_csv(DXY_FILE)
dxy = pd.read_csv(DXY_FILE, index_col=0, parse_dates=True)["close"]
dxy_wk = dxy.resample("W-FRI").last().dropna()               # Friday closes (the dollar doesn't trade weekends)
dxy_ma = dxy_wk.rolling(DXY_MA_WEEKS).mean()
dxy_down = (dxy_wk < dxy_ma) & dxy_ma.notna()                # check 2

btc_ma = weekly["close"].rolling(BTC_MA_WEEKS).mean()
check1 = (weekly["close"] < btc_ma) & btc_ma.notna()         # check 1 (indexed by the Monday the week started)
wk_ret = np.log(weekly["close"]).diff()
vol = wk_ret.rolling(VOL_WEEKS).std()
vol_normal = vol.rolling(VOL_NORMAL_WEEKS).mean()
check3 = (vol < vol_normal) & vol_normal.notna()             # check 3

def bottom_checks(done_wk):
    """The 3 checks for the BTC week that started on Monday `done_wk` and closed on Sunday (done_wk + 6 days)."""
    c1 = bool(check1.get(done_wk, False))
    c2 = bool(dxy_down.asof(done_wk + pd.Timedelta(days=6))) if done_wk + pd.Timedelta(days=6) >= dxy_down.index[0] else False
    c3 = bool(check3.get(done_wk, False))
    ok = (c1 and c2 and c3) if BOTTOM_RULE == "A" else (c1 and (c2 or c3))
    return ok, c1, c2, c3

# ---------------- Pi Cycle Top (daily) ----------------
# Line A = 111-day average of daily closes. Line B = 2 x the 350-day average.
# SELL signal = Line A crosses above Line B at a daily close (yesterday A <= B, today A > B).
close_s = pd.Series(C, index=DATES)
pi_fast = close_s.rolling(PI_FAST).mean()
pi_slow2 = 2 * close_s.rolling(PI_SLOW).mean()
pi_cross = ((pi_fast > pi_slow2) & (pi_fast.shift(1) <= pi_slow2.shift(1))).to_numpy()

def in_sell_window(when):
    """True if `when` is at least 9 months after the most recent halving (and, if an upper limit is set,
    before that many months). Since it's always measured from the MOST RECENT halving, the window
    automatically ends when the next halving happens."""
    h = HALVINGS[HALVINGS <= when]
    if len(h) == 0:
        return False
    h = h.max()
    lo, hi = SELL_WINDOW_MONTHS
    return when >= h + pd.DateOffset(months=lo) and (hi is None or when < h + pd.DateOffset(months=hi))

def band_pi_positions(weeks_to_buy=WEEKS_ABOVE_TO_BUY, use_pi=True, use_window=False, use_bottom=False):
    """Same band rules as band_positions(), walked day by day so the daily Pi Cycle can step in.
    - Band SELL: a week opens below the band.   Band BUY: 2 weekly opens in a row above the band.
    - Pi Cycle SELL: the 111-day SMA crosses above 2 x the 350-day SMA at a daily close.
    - After a Pi Cycle sell, price is still far above the band, so the band would buy straight back.
      Like in Rabinovich's trade log (Pi sell Apr 2021 -> next buy Aug 2021), the band has to RESET
      first: a week must open below the band before a band buy counts again.
    - use_window=True: a Pi Cycle sell (and, if WINDOW_APPLIES_TO == "all", a band sell too) only counts
      inside the sell window (default: from 9 months after the most recent halving until the next halving).
      Outside the window that sell signal is ignored.
    - use_bottom=True: after the FIRST sell following a halving, check every Monday (using last week's data)
      whether the bottom checks pass. If they do while we're out of Bitcoin: BOTTOM BUY (once per cycle).
      Right after a bottom buy, price is still below the band, so the band would sell straight away.
      Like Rabinovich's "hold-through" rule, band sells are ignored after a bottom buy until the sell
      window of the NEXT halving opens (9 months after it)."""
    start = pd.Timestamp(TEST_START)
    streak_by_week = {}
    streak = 0
    for wk, row in weekly.iterrows():
        streak = streak + 1 if row["above"] else 0
        streak_by_week[wk] = streak
    state, need_reset, started = 1, False, False
    out, reasons = [], {}
    last_halving = HALVINGS[HALVINGS <= start].max()
    sold_this_cycle, bottom_used, hold_until = False, False, None
    for i, d in enumerate(DATES):
        nxt = d + pd.Timedelta(days=1)                       # pos[d] = holding after day d's close
        if not started:
            if nxt >= start:
                started, state = True, 1                     # trading starts: buy, like buy & hold
            out.append(state); continue
        newest = HALVINGS[HALVINGS <= d].max()
        if newest > last_halving:                            # a new halving: new cycle
            last_halving, sold_this_cycle, bottom_used = newest, False, False
        pi_ok = (not use_window) or in_sell_window(d)
        band_sell_ok = (not use_window) or WINDOW_APPLIES_TO == "pi" or in_sell_window(d)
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
                    state = 0; reasons[d] = "Band sell"; sold_this_cycle = True
            elif state == 0 and streak_by_week[nxt] >= weeks_to_buy and not need_reset:
                state = 1; reasons[d] = "Band buy"
            # bottom buy: only after we've sold in this cycle, once per cycle, while out of Bitcoin
            if use_bottom and state == 0 and sold_this_cycle and not bottom_used:
                ok, c1, c2, c3 = bottom_checks(nxt - pd.Timedelta(days=7))
                if ok:
                    state, bottom_used, need_reset = 1, True, False
                    reasons[d] = (f"Bottom buy (below {BTC_MA_WEEKS}w avg"
                                  + (", dollar down" if c2 else "") + (", low volatility" if c3 else "") + ")")
                    later = HALVINGS[HALVINGS > d]
                    hold_until = (later.min() + pd.DateOffset(months=SELL_WINDOW_MONTHS[0])) if len(later) else pd.NaT
        # daily Pi Cycle decision, made at the daily close
        if use_pi and pi_cross[i] and state == 1 and pi_ok:
            state, need_reset = 0, True
            reasons[d] = "Pi Cycle Top sell"; sold_this_cycle = True; hold_until = None
        out.append(state)
    return pd.Series(out, index=DATES), reasons

# ---------------- Where the money sits while out of Bitcoin ----------------
if PARK == "sp500":
    spx = pd.read_csv(SPX_FILE, index_col=0, parse_dates=True)["close"]
    PARK_RET = spx.reindex(DATES.union(spx.index)).ffill().reindex(DATES).pct_change().fillna(0).to_numpy()
    PARK_NAME = "S&P 500"
else:
    PARK_RET = np.zeros(len(DATES))
    PARK_NAME = "cash"

def backtest(pos, start=TEST_START, end=None, fee=FEE):
    """Account value. What we hold after day t's close earns day t+1's move; fee on every switch."""
    sel = (DATES >= pd.Timestamp(start)) & (DATES < pd.Timestamp(end or "2100-01-01"))
    c = pd.Series(C, index=DATES)[sel]
    p = pos[sel].to_numpy()
    ret = c.pct_change().fillna(0).to_numpy()
    park = PARK_RET[sel]
    park[0] = 0.0
    held = np.r_[p[0], p[:-1]]
    value, trades = START_CASH * (1 - fee * p[0]), int(p[0])
    eq = np.empty(len(c))
    for t in range(len(c)):
        value *= 1 + (ret[t] if held[t] else park[t])        # Bitcoin's move, or the parking spot's
        if t > 0 and p[t] != p[t - 1]:
            value *= 1 - fee
            trades += 1
        eq[t] = value
    return pd.Series(eq, index=c.index), trades

def buy_hold(start=TEST_START, end=None, fee=FEE):
    sel = (DATES >= pd.Timestamp(start)) & (DATES < pd.Timestamp(end or "2100-01-01"))
    c = pd.Series(C, index=DATES)[sel]
    return START_CASH * (1 - fee) * c / c.iloc[0]

def stats(eq):
    r = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return {"final $": eq.iloc[-1], "total return %": (eq.iloc[-1] / START_CASH - 1) * 100,
            "per year %": ((eq.iloc[-1] / START_CASH) ** (1 / years) - 1) * 100,
            "max drawdown %": (eq / eq.cummax() - 1).min() * 100,
            "Sharpe": r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else np.nan}

# ---------------- Run it ----------------
pos_band, _ = band_pi_positions(use_pi=False)               # band only (same as before)
eq_band, n_trades_band = backtest(pos_band)
pos_pi, _ = band_pi_positions(use_pi=USE_PI_CYCLE)          # band + Pi Cycle, sells any time
eq_pi, n_trades_pi = backtest(pos_pi)
pos_win, _ = band_pi_positions(use_pi=USE_PI_CYCLE, use_window=True)          # band + Pi + sell window
eq_win, n_trades_win = backtest(pos_win)
pos, reasons = band_pi_positions(use_pi=USE_PI_CYCLE, use_window=True, use_bottom=USE_BOTTOM_BUY)  # full strategy (used by Cell 4)
eq, n_trades = backtest(pos)
bh = buy_hold()
W = (f"{SELL_WINDOW_MONTHS[0]}+ months after a halving (until the next halving)" if SELL_WINDOW_MONTHS[1] is None
     else f"{SELL_WINDOW_MONTHS[0]}-{SELL_WINDOW_MONTHS[1]} months after a halving")
STRAT_WIN = ("Band + Pi Cycle" if USE_PI_CYCLE else "Band") + (" (Pi in window)" if WINDOW_APPLIES_TO == "pi" else " (sell window)")
STRAT = STRAT_WIN + (f" + bottom buy ({BOTTOM_RULE})" if USE_BOTTOM_BUY else "")
print(f"TEST PERIOD {TEST_START} to {DATES[-1].date()}  |  band = {SMA_WEEKS}-week SMA + {EMA_WEEKS}-week EMA, "
      f"buy after {WEEKS_ABOVE_TO_BUY} weekly opens above, sell on 1 weekly open below"
      + (f", plus Pi Cycle Top sell ({PI_FAST}d SMA crosses above 2x {PI_SLOW}d SMA)" if USE_PI_CYCLE else "")
      + (f"; the Pi Cycle sell" if WINDOW_APPLIES_TO == "pi" else "; ALL sells") + f" only count {W}"
      + (f"; bottom buy rule {BOTTOM_RULE} after the first sell of each cycle" if USE_BOTTOM_BUY else "")
      + f", fee {FEE*100:.1f}%, money parked in {PARK_NAME} while out of Bitcoin")
cols = {STRAT: stats(eq)}
if USE_BOTTOM_BUY:
    cols[STRAT_WIN] = stats(eq_win)
cols.update({"Band + Pi Cycle (no window)": stats(eq_pi), "Band only": stats(eq_band), "Buy & hold": stats(bh)})
print(pd.DataFrame(cols).round(2).to_string())
print(f"The sell window changes the result by ${eq_win.iloc[-1] - eq_pi.iloc[-1]:,.0f} vs band + Pi Cycle with no window")
if USE_BOTTOM_BUY:
    bb = [d for d, r in reasons.items() if r.startswith("Bottom")]
    print(f"The bottom buy adds ${eq.iloc[-1] - eq_win.iloc[-1]:,.0f} on top of that "
          f"({'bought on ' + ', '.join(str((d + pd.Timedelta(days=1)).date()) for d in bb) if bb else 'it never triggered in the test period'})")
test_days = DATES >= pd.Timestamp(TEST_START)
print(f"Trades: {n_trades}   |   days out of Bitcoin (in {PARK_NAME}): {(pos[test_days] == 0).sum()}")

rows = []
for name, a, b in [("Cycle 3 (2020 halving)", "2020-05-11", "2024-04-20"),
                   ("Cycle 4 (2024 halving, so far)", "2024-04-20", None)]:
    e, b_, eb = eq[eq.index >= a], bh[bh.index >= a], eq_band[eq_band.index >= a]
    if b:
        e, b_, eb = e[e.index < b], b_[b_.index < b], eb[eb.index < b]
    rows.append({"cycle": name, "strategy return %": (e.iloc[-1] / e.iloc[0] - 1) * 100,
                 "band only return %": (eb.iloc[-1] / eb.iloc[0] - 1) * 100,
                 "buy & hold return %": (b_.iloc[-1] / b_.iloc[0] - 1) * 100,
                 "strategy max drawdown %": (e / e.cummax() - 1).min() * 100,
                 "buy & hold max drawdown %": (b_ / b_.cummax() - 1).min() * 100})
print("\nEACH CYCLE SEPARATELY")
print(pd.DataFrame(rows).round(1).to_string(index=False))

chg = pos[test_days].diff().fillna(0)
sig = pd.DataFrame({"action": np.where(chg[chg != 0] > 0, "BUY", "SELL"),
                    "price": pd.Series(C, index=DATES)[chg[chg != 0].index].round(0),
                    "reason": [reasons.get(d, "") for d in chg[chg != 0].index]})
sig.index = sig.index + pd.Timedelta(days=1)       # show the Monday the trade takes effect
sig.index.name = "trade on"
print("\nEVERY SIGNAL IN THE TEST PERIOD (after the first buy on", TEST_START + ")")
print(sig.to_string() if len(sig) else "  none - it held Bitcoin the whole time")

# ---------------- Pi Cycle check over ALL the data: does it land near the tops? ----------------
import matplotlib.pyplot as plt
cross_days = DATES[pi_cross]
rows = []
for d in cross_days:
    win = close_s[(close_s.index >= d - pd.Timedelta(days=90)) & (close_s.index <= d + pd.Timedelta(days=90))]
    rows.append({"signal day": d.date(), "price": round(close_s[d]),
                 "in sell window?": "YES" if in_sell_window(d) else "no",
                 "highest price +/-90 days": round(win.max()), "top day": win.idxmax().date(),
                 "days from top": (d - win.idxmax()).days,
                 "price vs top %": round((close_s[d] / win.max() - 1) * 100, 1)})
print("\nEVERY PI CYCLE TOP SIGNAL IN THE WHOLE DATA SET (negative 'days from top' = fired before the top)")
print(pd.DataFrame(rows).to_string(index=False) if rows else "  none")

fig, ax = plt.subplots(figsize=(14, 6))
ax.plot(DATES, C, color="#555555", linewidth=0.8, label="BTC daily price")
ax.plot(DATES, pi_fast, color="#d97f0f", linewidth=1.4, label=f"{PI_FAST}-day SMA")
ax.plot(DATES, pi_slow2, color="#7a3fc0", linewidth=1.4, label=f"2 x {PI_SLOW}-day SMA")
ax.scatter(cross_days, close_s[cross_days], marker="X", color="#d03b3b", s=140, zorder=5,
           label="Pi Cycle Top signal (SELL)")
HALVINGS_ = pd.to_datetime(["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20"])
for k, h in enumerate(HALVINGS_[(HALVINGS_ >= DATES[0]) & (HALVINGS_ <= DATES[-1])]):
    ax.axvline(h, color="black", linestyle="--", linewidth=1.2, label="Halving" if k == 0 else None)
    nxt_h = HALVINGS_[HALVINGS_ > h]
    end = (nxt_h.min() if len(nxt_h) else DATES[-1]) if SELL_WINDOW_MONTHS[1] is None else h + pd.DateOffset(months=SELL_WINDOW_MONTHS[1])
    ax.axvspan(h + pd.DateOffset(months=SELL_WINDOW_MONTHS[0]), end,
               color="#f2c14e", alpha=0.3, label=f"Sell window ({W})" if k == 0 else None)
ax.set_yscale("log")
ax.set_ylabel("BTC price ($, log scale)")
ax.set_title("Pi Cycle Top: sell when the 111-day SMA crosses above 2 x the 350-day SMA")
ax.legend(loc="upper left", fontsize=8)
plt.tight_layout()
plt.show()

# ---------------- Bottom-buy checks over ALL the data ----------------
chk = pd.DataFrame({"check1 below 200w avg": check1,
                    "check2 dollar down": [bool(dxy_down.asof(w + pd.Timedelta(days=6))) if w + pd.Timedelta(days=6) >= dxy_down.index[0] else False for w in weekly.index],
                    "check3 low vol": check3}, index=weekly.index)
chk["rule passes"] = (chk.all(axis=1) if BOTTOM_RULE == "A"
                      else chk["check1 below 200w avg"] & (chk["check2 dollar down"] | chk["check3 low vol"]))
print(f"\nWEEKS WHERE THE BOTTOM RULE ({BOTTOM_RULE}) PASSES, grouped into stretches (the strategy only acts on it "
      "after the first sell of a cycle, while out of Bitcoin)")
runs, cur = [], None
for w, ok in chk["rule passes"].items():
    if ok and cur is None:
        cur = [w, w]
    elif ok:
        cur[1] = w
    elif cur is not None:
        runs.append(cur); cur = None
if cur is not None:
    runs.append(cur)
print(pd.DataFrame([{"from week of": a.date(), "to week of": b.date(), "weeks": int((b - a).days / 7) + 1,
                     "BTC price at start": round(weekly.loc[a, "close"])} for a, b in runs]).to_string(index=False)
      if runs else "  none")

fig, ax = plt.subplots(figsize=(14, 6))
ax.plot(weekly.index, weekly["close"], color="#555555", linewidth=0.8, label="BTC weekly close")
ax.plot(btc_ma.index, btc_ma, color="#2a78d6", linewidth=1.5, label=f"{BTC_MA_WEEKS}-week average")
pw = chk.index[chk["rule passes"]]
ax.scatter(pw, weekly.loc[pw, "close"], color="#1baf7a", s=14, zorder=6, label=f"Bottom rule {BOTTOM_RULE} passes")
bb = [d for d, r in reasons.items() if r.startswith("Bottom")]
if bb:
    ax.scatter(bb, close_s[bb], marker="^", color="black", s=160, zorder=5, label="Bottom buy (strategy)")
for k, h in enumerate(HALVINGS_[(HALVINGS_ >= DATES[0]) & (HALVINGS_ <= DATES[-1])]):
    ax.axvline(h, color="black", linestyle="--", linewidth=1.2, label="Halving" if k == 0 else None)
ax.set_yscale("log")
ax.set_ylabel("BTC price ($, log scale)")
ax.set_title(f"Bottom buy: below the {BTC_MA_WEEKS}-week average + (dollar down or low volatility)")
ax.legend(loc="upper left", fontsize=8)
plt.tight_layout()
plt.show()

import matplotlib.pyplot as plt

# ---------------- Monte Carlo: is the timing better than random? ----------------
test = DATES >= pd.Timestamp(TEST_START)
p_test = pos[test].to_numpy()
logr = np.log1p(pd.Series(C, index=DATES)[test].pct_change().fillna(0).to_numpy())
logr_park = np.log1p(PARK_RET[test]); logr_park[0] = 0.0

def spells(p):
    """Lengths of the runs of 1s and 0s, e.g. [1,1,0,0,0,1] -> [(1,2), (0,3), (1,1)]."""
    out, k = [], 0
    for t in range(1, len(p) + 1):
        if t == len(p) or p[t] != p[k]:
            out.append((p[k], t - k)); k = t
    return out

sp = spells(p_test)
out_lengths = [n for v, n in sp if v == 0]
n_in = sum(n for v, n in sp if v == 1)
SIMS = 5000
rng = np.random.default_rng(0)
if out_lengths:
    rand_final = np.empty(SIMS)
    for s in range(SIMS):
        order = rng.permutation(out_lengths)
        cuts = np.sort(rng.integers(0, n_in + 1, size=len(order)))
        gaps = np.diff(np.r_[0, cuts, n_in])
        path = []
        for g, c in zip(gaps[:-1], order):
            path += [1] * g + [0] * c
        path += [1] * gaps[-1]
        path = np.array(path)
        held = np.r_[path[0], path[:-1]]
        n_tr = int(path[0]) + int(np.sum(np.diff(path) != 0))
        rand_final[s] = START_CASH * np.exp(np.sum(held * logr + (1 - held) * logr_park)) * (1 - FEE) ** n_tr
    pct = (rand_final < eq.iloc[-1]).mean() * 100
    pct_bh = (rand_final > bh.iloc[-1]).mean() * 100
    print(f"RANDOM-TIMING TEST: {SIMS} fake strategies with the same {len(out_lengths)} period(s) out of Bitcoin "
          f"({sum(out_lengths)} days in {PARK_NAME}) placed at random dates")
    print(f"  The band strategy beat {pct:.2f}% of them.  (95%+ = timing likely real; around 50% = no better than luck)")
    print(f"  Random strategies that beat buy & hold: {pct_bh:.2f}%")
    print(f"  Random: median ${np.median(rand_final):,.0f}, middle 90% ${np.percentile(rand_final, 5):,.0f} to "
          f"${np.percentile(rand_final, 95):,.0f}  |  band strategy ${eq.iloc[-1]:,.0f}  |  buy & hold ${bh.iloc[-1]:,.0f}")
else:
    rand_final = None
    print("The strategy never left Bitcoin in the test period, so there is no timing to test.")

# ---------------- Charts (trading period only) ----------------
HALVINGS = pd.to_datetime(["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20"])
T0 = pd.Timestamp(TEST_START)
show = DATES >= T0
wk = weekly[weekly.index >= T0]
fig, axes = plt.subplots(3, 1, figsize=(14, 14), gridspec_kw={"height_ratios": [1.4, 1, 0.8]})

ax = axes[0]
ax.plot(DATES[show], C[show], color="#555555", linewidth=0.8, label="BTC daily price")
ax.step(wk.index, wk["band_top"], where="post", color="#2a78d6", linewidth=1.4, label=f"Band ({SMA_WEEKS}w SMA / {EMA_WEEKS}w EMA)")
ax.step(wk.index, wk["band_bottom"], where="post", color="#2a78d6", linewidth=1.4)
ax.fill_between(wk.index, wk["band_bottom"], wk["band_top"], step="post", color="#2a78d6", alpha=0.25)
ax.set_yscale("log")
outb = (pos == 0) & show
starts = DATES[(outb & ~outb.shift(1, fill_value=False)).to_numpy()]
ends = DATES[(outb & ~outb.shift(-1, fill_value=False)).to_numpy()]
for k, (a, b) in enumerate(zip(starts, ends)):
    ax.axvspan(a, b, color="#eb6834", alpha=0.18, label=f"Strategy out of Bitcoin, in {PARK_NAME}" if k == 0 else None)
first = pd.Series(C, index=DATES)[show]
ax.scatter(first.index[0], first.iloc[0], marker="o", color="black", s=90, zorder=4, label="Start: first buy")
if len(sig):
    s_ = sig[sig.action == "SELL"]; b_ = sig[sig.action == "BUY"]
    ax.scatter(s_.index, s_.price, marker="X", color="#d03b3b", s=140, zorder=5, label="SELL signal")
    ax.scatter(b_.index, b_.price, marker="P", color="#1baf7a", s=140, zorder=5, edgecolor="black", label="BUY back signal")
def mark_halvings(ax, label=True):
    """Dashed line + date at every halving inside the chart's date range."""
    for k, h in enumerate(HALVINGS[(HALVINGS >= T0) & (HALVINGS <= DATES[-1])]):
        ax.axvline(h, color="black", linestyle="--", linewidth=1.2, label="Halving" if (label and k == 0) else None)
        ax.text(h, 0.02, f" Halving\n {h:%b %d, %Y}", transform=ax.get_xaxis_transform(),
                ha="left", va="bottom", fontsize=8)
mark_halvings(ax)
ax.set_ylabel("BTC price ($, log scale)")
ax.set_title("Bull Market Support Band strategy: what it did")
h_, l_ = ax.get_legend_handles_labels()
ax.legend(dict(zip(l_, h_)).values(), dict(zip(l_, h_)).keys(), loc="upper left", fontsize=7.2, markerscale=0.8)

ax = axes[1]
ax.plot(bh.index, bh, color="#999999", label="Buy & hold")
ax.plot(eq.index, eq, color="#2a78d6", label="Band strategy")
ax.set_yscale("log")
ax.set_ylabel("Account value ($, log scale)")
ax.set_title(f"$10,000 invested on {TEST_START}  (while out of Bitcoin, the strategy holds {PARK_NAME})")
mark_halvings(ax)
ax.legend(loc="upper left")

ax = axes[2]
if rand_final is not None:
    bins = np.logspace(np.log10(min(rand_final.min(), eq.iloc[-1], bh.iloc[-1]) * 0.95),
                       np.log10(max(rand_final.max(), eq.iloc[-1], bh.iloc[-1]) * 1.05), 60)
    ax.hist(rand_final, bins=bins, color="#cccccc", label="5,000 random-timing strategies")
    ax.set_xscale("log")
    ax.axvline(eq.iloc[-1], color="#2a78d6", linewidth=2, label=f"Band strategy (beat {pct:.2f}% of random)")
    ax.axvline(bh.iloc[-1], color="#555555", linestyle="--", label=f"Buy & hold ({pct_bh:.2f}% of random strategies beat it)")
    ax.set_xlabel("Final account value ($, log scale)")
    ax.set_ylabel("Number of random strategies")
    ax.set_title(f"Random-timing test: same time in {PARK_NAME} as the band strategy, but at random dates")
    ax.legend()
else:
    ax.axis("off")
plt.tight_layout()
plt.show()