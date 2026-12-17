"""Performance numbers and report tables."""
import numpy as np
import pandas as pd

from halving.indicators import dollar_down
from halving.strategy import in_sell_window


def stats(eq, start_cash):
    r = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return {"final $": eq.iloc[-1], "total return %": (eq.iloc[-1] / start_cash - 1) * 100,
            "per year %": ((eq.iloc[-1] / start_cash) ** (1 / years) - 1) * 100,
            "max drawdown %": (eq / eq.cummax() - 1).min() * 100,
            "Sharpe": r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else np.nan}


def cycle_table(eq, bh, eq_band, cycles):
    """Each cycle separately. `cycles` is a list of (name, start, end); end None = to the last day."""
    rows = []
    for name, a, b in cycles:
        e, b_, eb = eq[eq.index >= a], bh[bh.index >= a], eq_band[eq_band.index >= a]
        if b:
            e, b_, eb = e[e.index < b], b_[b_.index < b], eb[eb.index < b]
        rows.append({"cycle": name, "strategy return %": (e.iloc[-1] / e.iloc[0] - 1) * 100,
                     "band only return %": (eb.iloc[-1] / eb.iloc[0] - 1) * 100,
                     "buy & hold return %": (b_.iloc[-1] / b_.iloc[0] - 1) * 100,
                     "strategy max drawdown %": (e / e.cummax() - 1).min() * 100,
                     "buy & hold max drawdown %": (b_ / b_.cummax() - 1).min() * 100})
    return pd.DataFrame(rows)


def signal_table(pos, close, reasons, test_start):
    """Every position change in the test period, dated by the day the trade takes effect."""
    chg = pos[pos.index >= pd.Timestamp(test_start)].diff().fillna(0)
    sig = pd.DataFrame({"action": np.where(chg[chg != 0] > 0, "BUY", "SELL"),
                        "price": close[chg[chg != 0].index].round(0),
                        "reason": [reasons.get(d, "") for d in chg[chg != 0].index]})
    sig.index = sig.index + pd.Timedelta(days=1)       # show the Monday the trade takes effect
    sig.index.name = "trade on"
    return sig


def pi_top_table(close, pi_cross, halvings, sell_window_months, window_days):
    """Every Pi Cycle signal in the data, compared with the highest price around it."""
    rows = []
    for d in close.index[pi_cross]:
        win = close[(close.index >= d - pd.Timedelta(days=window_days))
                    & (close.index <= d + pd.Timedelta(days=window_days))]
        rows.append({"signal day": d.date(), "price": round(close[d]),
                     "in sell window?": "YES" if in_sell_window(d, halvings, sell_window_months) else "no",
                     f"highest price +/-{window_days} days": round(win.max()), "top day": win.idxmax().date(),
                     "days from top": (d - win.idxmax()).days,
                     "price vs top %": round((close[d] / win.max() - 1) * 100, 1)})
    return pd.DataFrame(rows)


def bottom_table(checks, weekly, rule):
    """The three bottom checks and the rule result for every week."""
    chk = pd.DataFrame({"check1 below 200w avg": checks.check1,
                        "check2 dollar down": [dollar_down(checks.dxy_down, w) for w in weekly.index],
                        "check3 low vol": checks.check3}, index=weekly.index)
    chk["rule passes"] = (chk.all(axis=1) if rule == "A"
                          else chk["check1 below 200w avg"] & (chk["check2 dollar down"] | chk["check3 low vol"]))
    return chk


def bottom_runs(chk, weekly):
    """Group consecutive weeks where the rule passes into stretches."""
    runs, cur = [], None
    for w, ok in chk["rule passes"].items():
        if ok and cur is None:
            cur = [w, w]
        elif ok:
            cur[1] = w
        elif cur is not None:
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    return pd.DataFrame([{"from week of": a.date(), "to week of": b.date(), "weeks": int((b - a).days / 7) + 1,
                          "BTC price at start": round(weekly.loc[a, "close"])} for a, b in runs])


def spells(p):
    """Lengths of the runs of 1s and 0s, e.g. [1,1,0,0,0,1] -> [(1,2), (0,3), (1,1)]."""
    out, k = [], 0
    for t in range(1, len(p) + 1):
        if t == len(p) or p[t] != p[k]:
            out.append((p[k], t - k))
            k = t
    return out


def monte_carlo(pos, close, park_ret, *, test_start, sims, seed, fee, start_cash):
    """Is the timing better than random? Place the same out-of-Bitcoin periods at random dates.

    Returns None if the strategy never left Bitcoin, else a dict with `final` (final value of each
    random strategy) and `out_lengths`.
    """
    test = close.index >= pd.Timestamp(test_start)
    p_test = pos[test].to_numpy()
    logr = np.log1p(close[test].pct_change().fillna(0).to_numpy())
    logr_park = np.log1p(park_ret[test])
    logr_park[0] = 0.0
    sp = spells(p_test)
    out_lengths = [n for v, n in sp if v == 0]
    n_in = sum(n for v, n in sp if v == 1)
    if not out_lengths:
        return None
    rng = np.random.default_rng(seed)
    final = np.empty(sims)
    for s in range(sims):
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
        final[s] = start_cash * np.exp(np.sum(held * logr + (1 - held) * logr_park)) * (1 - fee) ** n_tr
    return {"final": final, "out_lengths": out_lengths}
