import type { AccountPage } from "../api";
import { Chart } from "../Chart";
import { num, tone, usd, utc } from "../format";

const STATUS_TONE: Record<string, string> = { error: "bad", waiting: "warn", traded: "good", "in sync": "good" };

export function Account({ data }: { data: AccountPage }) {
  const { alpaca: a, runs, orders, pending } = data;
  const last = runs[0];
  const byDay = new Map<string, number>();                     // the last run of each day
  for (const r of [...runs].reverse()) if (r.account_value != null) byDay.set(r.started_at.slice(0, 10), r.account_value);

  return (
    <>
      {data.alpaca_error && <div className="msg err">Could not read the Alpaca account: {data.alpaca_error}</div>}
      {a && (
        <div className="row">
          <div className="card"><div className="label">Account value</div><div className="big">{usd(a.value, 2)}</div>
            <div className="note">Alpaca paper account {a.account}</div></div>
          <div className="card"><div className="label">Cash</div><div className="big">{usd(a.cash, 2)}</div></div>
          <div className="card"><div className="label">Holding (gain or loss)</div>
            <div className="big small">{a.positions.length ? a.positions.map(p => (
              <div key={p.symbol}>{p.symbol} {usd(+p.market_value)}{" "}
                <span className={tone(Number(p.unrealized_pl))}>({usd(Number(p.unrealized_pl))})</span></div>
            )) : "nothing"}</div></div>
          <div className="card"><div className="label">US stock market</div><div className="big">{a.market_open ? "Open" : "Closed"}</div>
            <div className="note">SPY trades only while it is open</div></div>
        </div>
      )}

      <h2>The bot</h2>
      {!last ? <div className="card note">The bot has not run yet. Run <code>python -m halving.paper run</code>.</div> : (
        <div className="row">
          <div className="card">
            <h3>Last run <span className={`pill ${STATUS_TONE[last.status] ?? ""}`}>{last.status}</span></h3>
            <div>{utc(last.started_at)} UTC: {last.message}</div>
            <div className="note">Target {last.target ?? "–"} since {last.since ?? "–"} ({last.reason}); prices through {last.data_through ?? "–"}</div>
          </div>
          <div className="card">
            <h3>Waiting for the stock market <span className="pill">{pending.length || "none"}</span></h3>
            {pending.length ? pending.map(p => <div key={p.id}>{p.side} {p.asset} (since run {p.created_run})</div>)
              : <div className="note">Nothing waiting.</div>}
          </div>
        </div>
      )}

      <h2>Account value after each day's run</h2>
      <Chart series={[{ name: "Account value", color: "#1d2330", points: [...byDay.entries()] }]} />

      <h2>Trades</h2>
      {orders.length ? (
        <table>
          <thead><tr><th>Submitted (UTC)</th><th>Side</th><th>Symbol</th><th className="num">Quantity</th>
            <th className="num">Avg price</th><th className="num">Value</th><th>Status</th></tr></thead>
          <tbody>{orders.map(o => (
            <tr key={o.id}>
              <td>{utc(o.submitted_at)}</td><td>{o.side}</td><td>{o.symbol}</td>
              <td className="num">{num(o.filled_qty, 6)}</td><td className="num">{usd(o.filled_avg_price, 2)}</td>
              <td className="num">{usd(o.filled_qty && o.filled_avg_price ? o.filled_qty * o.filled_avg_price : null, 2)}</td>
              <td>{o.status}</td>
            </tr>
          ))}</tbody>
        </table>
      ) : <div className="card note">No trades yet.</div>}
    </>
  );
}
