import type { ReactNode } from "react";
import type { SignalsPage, Stats } from "../api";
import { Chart } from "../Chart";
import { num, pct, usd } from "../format";

const Pill = ({ tone = "", children }: { tone?: string; children: ReactNode }) =>
  <span className={`pill ${tone}`}>{children}</span>;
const Check = ({ ok, children }: { ok: boolean; children: ReactNode }) => <div>{ok ? "✔" : "✘"} {children}</div>;
const percent = (v: number | null) => (v == null ? "–" : num(v * 100));

function StatCard({ name, stats }: { name: string; stats: Stats }) {
  return (
    <div className="card"><div className="label">{name}</div><div className="big">{usd(stats["final $"])}</div>
      <div className="note">{pct(stats["per year %"])} a year · worst drop {pct(stats["max drawdown %"])} · Sharpe {num(stats.Sharpe)}</div></div>
  );
}

export function Signals({ data }: { data: SignalsPage }) {
  const { status: s, signals, summary } = data;
  const { band: b, pi_cycle: p, sell_window: w, hold_through: h, bottom_buy: bb } = s;
  const last = signals[signals.length - 1];
  const holdingBtc = s.holding === "BTC";
  const bandSellsCount = w.open && !h.active;

  const bandText = holdingBtc
    ? (bandSellsCount ? `A weekly close below ${usd(b.bottom)} sells.` : "Band sells are ignored right now (see the sell window card).")
    : b.needs_reset ? "Waiting for a weekly close below the band first (after a Pi Cycle sell)."
      : `Buys after ${b.weeks_needed} weekly closes in a row above ${usd(b.top)}: ${b.weeks_above} so far.`;

  return (
    <>
      <div className="card">
        <div className="label">Today's target (prices through {s.data_through})</div>
        <div className="big">{holdingBtc ? "Hold Bitcoin" : s.holding === "SPY" ? "Hold the S&P 500 (SPY)" : "Hold cash"}</div>
        <div className="note">{last ? `Since ${last.trade_on}: ${last.reason}` : `Since the start on ${data.start}`}</div>
      </div>

      <h2>Where each signal stands</h2>
      <div className="row">
        <div className="card">
          <h3>Weekly band <Pill tone={b.position === "above" ? "good" : b.position === "below" ? "bad" : ""}>{b.position} the band</Pill></h3>
          <div>Close of the week to {b.week_closed}: <b>{usd(b.weekly_close)}</b></div>
          <div className="note">Band {usd(b.bottom)} – {usd(b.top)} (SMA {usd(b.sma)}, EMA {usd(b.ema)})</div>
          <div className="gap">{bandText}</div>
        </div>
        <div className="card">
          <h3>Pi Cycle Top {p.enabled ? <Pill tone={p.crossed ? "bad" : "good"}>{p.crossed ? "fast above slow" : "not crossed"}</Pill> : <Pill>off</Pill>}</h3>
          <div>Fast average is <b>{p.fast_vs_slow_pct.toFixed(0)}%</b> of the slow line</div>
          <div className="note">Fast {usd(p.fast)}, slow line {usd(p.slow)}. It sells when the fast average crosses above the slow line (100%), inside the sell window.</div>
        </div>
        <div className="card">
          <h3>Sell window <Pill tone={w.open ? "warn" : ""}>{w.open ? "open" : "closed"}</Pill></h3>
          <div>{w.open ? `Open since ${w.opens_on}` : `Opens ${w.opens_on}`}{w.closes_on ? `, until the halving on ${w.closes_on}` : ", until the next halving"}.</div>
          <div className="note">Sells only count inside it (last halving {w.halving}).</div>
          {h.active && <div className="gap"><Pill tone="warn">hold-through</Pill> After the bottom buy, band sells are
            ignored {h.until ? `until ${h.until}` : "until the next halving is added to the settings"}; only the Pi Cycle can sell.</div>}
        </div>
        <div className="card">
          <h3>Bottom buy {!bb.enabled ? <Pill>off</Pill> : bb.armed
            ? <Pill tone={bb.passes ? "good" : "warn"}>{bb.passes ? "passes: buys" : "armed"}</Pill>
            : <Pill>{bb.used_this_cycle ? "used this cycle" : "not armed"}</Pill>}</h3>
          <Check ok={bb.below_long_average}>Bitcoin below its long average: {usd(bb.weekly_close)} vs {usd(bb.long_average)}</Check>
          <Check ok={bb.dollar_down}>Dollar index below its average: {num(bb.dollar)} vs {num(bb.dollar_average)}</Check>
          <Check ok={bb.low_volatility}>Volatility below normal: {percent(bb.volatility)}% vs {percent(bb.normal_volatility)}%</Check>
          <div className="note">Rule {bb.rule}: {bb.rule === "A" ? "all three" : "the first, plus the second or third"}.
            It can buy once per cycle, after the cycle's first sell.</div>
        </div>
      </div>

      <h2>Strategy vs buy and hold since {data.start} (backtest, {usd(data.start_cash)} start)</h2>
      <div className="row spaced">
        <StatCard name="Strategy" stats={data.strategy} />
        <StatCard name="Buy and hold Bitcoin" stats={data.buy_and_hold} />
      </div>
      <Chart log series={[{ name: "Strategy", color: "#1d2330", points: data.equity },
                          { name: "Buy and hold", color: "#9aa3af", points: data.buy_and_hold_equity }]} />

      <h2>Bitcoin price and every signal</h2>
      <Chart log series={[{ name: "BTC/USD", color: "#e8890c", points: data.btc }]}
        markers={signals.map(x => ({ date: x.trade_on, value: x.price, color: x.action === "BUY" ? "#1a8a4a" : "#c43b3b",
                                     label: `${x.trade_on} ${x.action}: ${x.reason}` }))} />

      <h2>How each kind of signal has worked</h2>
      <p className="note">A sell worked if Bitcoin was cheaper when the strategy bought back; a buy worked if Bitcoin was higher at the next sell.</p>
      <table>
        <thead><tr><th>Signal</th><th className="num">Times</th><th className="num">Worked</th>
          <th className="num">Average Bitcoin move until the next signal</th></tr></thead>
        <tbody>{summary.map(k => {
          const good = k.avg_btc_move_pct == null ? "" : (k.kind.toLowerCase().includes("sell") ? -k.avg_btc_move_pct : k.avg_btc_move_pct) >= 0 ? "good" : "bad";
          return (
            <tr key={k.kind}><td>{k.kind}</td><td className="num">{k.signals}</td>
              <td className="num">{k.closed ? `${k.worked} of ${k.closed}` : "–"}</td>
              <td className={`num ${good}`}>{pct(k.avg_btc_move_pct)}</td></tr>
          );
        })}</tbody>
      </table>

      <h2>Every signal</h2>
      <table>
        <thead><tr><th>Trade on</th><th>Action</th><th>Reason</th><th className="num">BTC price</th><th>Until</th>
          <th className="num">Bitcoin move</th><th>Worked</th></tr></thead>
        <tbody>{[...signals].reverse().map(x => (
          <tr key={x.trade_on}>
            <td>{x.trade_on}</td><td className={x.action === "BUY" ? "good" : "bad"}>{x.action} → {x.to}</td><td>{x.reason}</td>
            <td className="num">{usd(x.price)}</td><td>{x.open ? "now (still open)" : x.until}</td>
            <td className="num">{pct(x.btc_move_pct)}</td>
            <td>{x.worked == null ? "–" : x.worked ? <span className="good">yes</span> : <span className="bad">no</span>}</td>
          </tr>
        ))}</tbody>
      </table>
    </>
  );
}
