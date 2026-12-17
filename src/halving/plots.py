"""The three charts. Each function returns a figure; the caller shows or saves it."""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def _window_label(months):
    lo, hi = months
    return (f"{lo}+ months after a halving (until the next halving)" if hi is None
            else f"{lo}-{hi} months after a halving")


def _halving_lines(ax, halvings, first, last):
    shown = halvings[(halvings >= first) & (halvings <= last)]
    for k, h in enumerate(shown):
        ax.axvline(h, color="black", linestyle="--", linewidth=1.2, label="Halving" if k == 0 else None)
    return shown


def plot_pi_cycle(close, pi, halvings, sell_window_months, *, fast, slow, multiplier):
    dates = close.index
    cross_days = dates[pi.cross]
    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(dates, close.to_numpy(), color="#555555", linewidth=0.8, label="BTC daily price")
    ax.plot(dates, pi.fast, color="#d97f0f", linewidth=1.4, label=f"{fast}-day SMA")
    ax.plot(dates, pi.slow, color="#7a3fc0", linewidth=1.4, label=f"{multiplier} x {slow}-day SMA")
    ax.scatter(cross_days, close[cross_days], marker="X", color="#d03b3b", s=140, zorder=5,
               label="Pi Cycle Top signal (SELL)")
    lo, hi = sell_window_months
    for k, h in enumerate(_halving_lines(ax, halvings, dates[0], dates[-1])):
        nxt_h = halvings[halvings > h]
        end = (nxt_h.min() if len(nxt_h) else dates[-1]) if hi is None else h + pd.DateOffset(months=hi)
        ax.axvspan(h + pd.DateOffset(months=lo), end, color="#f2c14e", alpha=0.3,
                   label=f"Sell window ({_window_label(sell_window_months)})" if k == 0 else None)
    ax.set_yscale("log")
    ax.set_ylabel("BTC price ($, log scale)")
    ax.set_title(f"Pi Cycle Top: sell when the {fast}-day SMA crosses above {multiplier} x the {slow}-day SMA")
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    return fig


def plot_bottom(close, weekly, btc_ma, chk, reasons, halvings, *, btc_ma_weeks, rule):
    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(weekly.index, weekly["close"], color="#555555", linewidth=0.8, label="BTC weekly close")
    ax.plot(btc_ma.index, btc_ma, color="#2a78d6", linewidth=1.5, label=f"{btc_ma_weeks}-week average")
    pw = chk.index[chk["rule passes"]]
    ax.scatter(pw, weekly.loc[pw, "close"], color="#1baf7a", s=14, zorder=6, label=f"Bottom rule {rule} passes")
    bb = [d for d, r in reasons.items() if r.startswith("Bottom")]
    if bb:
        ax.scatter(bb, close[bb], marker="^", color="black", s=160, zorder=5, label="Bottom buy (strategy)")
    _halving_lines(ax, halvings, close.index[0], close.index[-1])
    ax.set_yscale("log")
    ax.set_ylabel("BTC price ($, log scale)")
    ax.set_title(f"Bottom buy: below the {btc_ma_weeks}-week average + (dollar down or low volatility)")
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    return fig


def plot_results(close, weekly, pos, sig, eq, bh, mc, halvings, *, test_start, sma_weeks, ema_weeks,
                 park_name, start_cash):
    """Price with signals, account value, and the random-timing histogram. `mc` may be None."""
    dates = close.index
    t0 = pd.Timestamp(test_start)
    show = dates >= t0
    wk = weekly[weekly.index >= t0]
    fig, axes = plt.subplots(3, 1, figsize=(14, 14), gridspec_kw={"height_ratios": [1.4, 1, 0.8]})

    def mark_halvings(ax):
        """Dashed line + date at every halving inside the chart's date range."""
        for h in _halving_lines(ax, halvings, t0, dates[-1]):
            ax.text(h, 0.02, f" Halving\n {h:%b %d, %Y}", transform=ax.get_xaxis_transform(),
                    ha="left", va="bottom", fontsize=8)

    ax = axes[0]
    ax.plot(dates[show], close[show].to_numpy(), color="#555555", linewidth=0.8, label="BTC daily price")
    ax.step(wk.index, wk["band_top"], where="post", color="#2a78d6", linewidth=1.4,
            label=f"Band ({sma_weeks}w SMA / {ema_weeks}w EMA)")
    ax.step(wk.index, wk["band_bottom"], where="post", color="#2a78d6", linewidth=1.4)
    ax.fill_between(wk.index, wk["band_bottom"], wk["band_top"], step="post", color="#2a78d6", alpha=0.25)
    ax.set_yscale("log")
    outb = (pos == 0) & show
    starts = dates[(outb & ~outb.shift(1, fill_value=False)).to_numpy()]
    ends = dates[(outb & ~outb.shift(-1, fill_value=False)).to_numpy()]
    for k, (a, b) in enumerate(zip(starts, ends)):
        ax.axvspan(a, b, color="#eb6834", alpha=0.18,
                   label=f"Strategy out of Bitcoin, in {park_name}" if k == 0 else None)
    first = close[show]
    ax.scatter(first.index[0], first.iloc[0], marker="o", color="black", s=90, zorder=4, label="Start: first buy")
    if len(sig):
        sells = sig[sig.action == "SELL"]
        buys = sig[sig.action == "BUY"]
        ax.scatter(sells.index, sells.price, marker="X", color="#d03b3b", s=140, zorder=5, label="SELL signal")
        ax.scatter(buys.index, buys.price, marker="P", color="#1baf7a", s=140, zorder=5, edgecolor="black",
                   label="BUY back signal")
    mark_halvings(ax)
    ax.set_ylabel("BTC price ($, log scale)")
    ax.set_title("Bull Market Support Band strategy: what it did")
    handles, labels = ax.get_legend_handles_labels()
    unique = dict(zip(labels, handles))
    ax.legend(unique.values(), unique.keys(), loc="upper left", fontsize=7.2, markerscale=0.8)

    ax = axes[1]
    ax.plot(bh.index, bh, color="#999999", label="Buy & hold")
    ax.plot(eq.index, eq, color="#2a78d6", label="Band strategy")
    ax.set_yscale("log")
    ax.set_ylabel("Account value ($, log scale)")
    ax.set_title(f"${start_cash:,.0f} invested on {test_start}  (while out of Bitcoin, the strategy holds {park_name})")
    mark_halvings(ax)
    ax.legend(loc="upper left")

    ax = axes[2]
    if mc is not None:
        final = mc["final"]
        bins = np.logspace(np.log10(min(final.min(), eq.iloc[-1], bh.iloc[-1]) * 0.95),
                           np.log10(max(final.max(), eq.iloc[-1], bh.iloc[-1]) * 1.05), 60)
        ax.hist(final, bins=bins, color="#cccccc", label=f"{len(final):,} random-timing strategies")
        ax.set_xscale("log")
        ax.axvline(eq.iloc[-1], color="#2a78d6", linewidth=2,
                   label=f"Band strategy (beat {(final < eq.iloc[-1]).mean() * 100:.2f}% of random)")
        ax.axvline(bh.iloc[-1], color="#555555", linestyle="--",
                   label=f"Buy & hold ({(final > bh.iloc[-1]).mean() * 100:.2f}% of random strategies beat it)")
        ax.set_xlabel("Final account value ($, log scale)")
        ax.set_ylabel("Number of random strategies")
        ax.set_title(f"Random-timing test: same time in {park_name} as the band strategy, but at random dates")
        ax.legend()
    else:
        ax.axis("off")
    fig.tight_layout()
    return fig
