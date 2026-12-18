import { useEffect, useState } from "react";
import { api, type SettingField, type SettingsPage, type SettingValue, type TestResult } from "../api";
import { Chart } from "../Chart";
import { num, pct, usd } from "../format";

type Message = { tone: "ok" | "err"; text: string } | null;

const ROWS: [string, keyof TestResult["current"]["stats"], (v: number | null) => string][] = [
  ["Final value", "final $", v => usd(v)], ["Per year", "per year %", v => pct(v)],
  ["Worst drop", "max drawdown %", v => pct(v)], ["Sharpe", "Sharpe", v => num(v)],
];

function Input({ field, value, onChange }: { field: SettingField; value: SettingValue; onChange: (v: SettingValue) => void }) {
  const id = `f-${field.name}`;
  if (field.kind === "bool")
    return <input id={id} type="checkbox" checked={value as boolean} onChange={e => onChange(e.target.checked)} />;
  if (field.kind === "str")
    return <select id={id} value={value as string} onChange={e => onChange(e.target.value)}>
      {field.allowed!.map(v => <option key={v}>{v}</option>)}</select>;
  const [min, max] = field.allowed as number[];
  return <input id={id} type="number" value={value as number} min={min} max={max} step={field.kind === "int" ? 1 : 0.01}
    onChange={e => onChange(e.target.value === "" ? "" : Number(e.target.value))} />;
}

export function Settings({ data, reload }: { data: SettingsPage; reload: () => Promise<void> }) {
  const [values, setValues] = useState<Record<string, SettingValue>>(
    () => Object.fromEntries(data.fields.map(f => [f.name, f.value])));
  const [result, setResult] = useState<TestResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message>(null);
  const changed = Object.keys(data.changed);

  useEffect(() => {                                       // after a save, show the saved values
    setValues(Object.fromEntries(data.fields.map(f => [f.name, f.value])));
    setResult(null);
  }, [data]);

  function edit(name: string, value: SettingValue) {
    setValues(v => ({ ...v, [name]: value }));
    setResult(null);                                     // a new test is needed before saving
  }

  async function run(action: () => Promise<void>) {
    setBusy(true); setMessage(null);
    try { await action(); } catch (e) { setMessage({ tone: "err", text: (e as Error).message }); }
    finally { setBusy(false); }
  }

  const test = () => run(async () => setResult(await api<TestResult>("/api/settings/test", values)));
  const save = (body: Record<string, SettingValue>, text: string) => run(async () => {
    await api<SettingsPage>("/api/settings", body);
    await reload();
    setMessage({ tone: "ok", text });
  });

  return (
    <>
      <p className="note">These are the strategy's rules. Test a change to see its backtest next to the current settings, then save it.
        Saved settings are used by the bot from its next run. The defaults come from <code>config.yaml</code>.</p>
      {changed.length > 0 && <div className="msg warn">Changed from the defaults: {changed.join(", ")}</div>}

      <div className="fields">{data.fields.map(f => (
        <div key={f.name} className={`field ${f.value !== f.default ? "changed" : ""}`}>
          <label htmlFor={`f-${f.name}`}>{f.label}{f.value !== f.default && <small>default {String(f.default)}</small>}</label>
          <Input field={f} value={values[f.name]} onChange={v => edit(f.name, v)} />
        </div>
      ))}</div>

      <div className="buttons">
        <button className="primary" disabled={busy} onClick={test}>{busy && !result ? "Testing…" : "Test changes"}</button>
        <button disabled={busy || !result} onClick={() => save(values, "Saved. The bot uses these settings from its next run.")}>Save</button>
        <button disabled={busy} onClick={() => save(Object.fromEntries(data.fields.map(f => [f.name, f.default])),
          "Back to the defaults from config.yaml.")}>Back to defaults</button>
      </div>
      {message && <div className={`msg ${message.tone}`}>{message.text}</div>}

      {result && (
        <>
          {result.changes_holding_now && <div className="msg warn">With these settings the strategy would hold
            <b> {result.proposed.holding_now}</b> today instead of <b>{result.current.holding_now}</b>: saving them makes the bot trade on its next run.</div>}
          <table>
            <thead><tr><th></th><th className="num">Current settings</th><th className="num">Your changes</th><th className="num">Buy and hold</th></tr></thead>
            <tbody>
              {ROWS.map(([name, key, f]) => (
                <tr key={name}><td>{name}</td><td className="num">{f(result.current.stats[key])}</td>
                  <td className="num"><b>{f(result.proposed.stats[key])}</b></td><td className="num">{f(result.buy_and_hold.stats[key])}</td></tr>
              ))}
              <tr><td>Switches</td><td className="num">{result.current.switches}</td><td className="num"><b>{result.proposed.switches}</b></td><td className="num">0</td></tr>
              <tr><td>Holding today</td><td className="num">{result.current.holding_now}</td><td className="num"><b>{result.proposed.holding_now}</b></td><td className="num">BTC</td></tr>
            </tbody>
          </table>
          <p className="note">The settings were chosen by looking at this same history, so a better backtest here does not mean better future results.</p>
          <Chart log series={[{ name: "Current settings", color: "#1d2330", points: result.current.equity },
                              { name: "Your changes", color: "#e8890c", points: result.proposed.equity },
                              { name: "Buy and hold", color: "#9aa3af", points: result.buy_and_hold.equity }]} />
        </>
      )}
    </>
  );
}
