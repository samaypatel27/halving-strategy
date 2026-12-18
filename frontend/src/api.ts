// Types of the FastAPI backend's JSON (src/halving/dashboard/views.py) and a fetch helper.

export type Point = [string, number];
export type SettingValue = number | string | boolean;

export interface Stats {
  "final $": number;
  "total return %": number;
  "per year %": number;
  "max drawdown %": number;
  Sharpe: number | null;
}

export interface Position {
  symbol: string;
  qty: string;
  market_value: string;
  avg_entry_price: string | null;
  current_price: string | null;
  unrealized_pl: string | null;
  unrealized_plpc: string | null;
}

export interface Run {
  id: number;
  started_at: string;
  finished_at: string | null;
  data_through: string | null;
  target: string | null;
  since: string | null;
  reason: string | null;
  status: string;
  message: string | null;
  account_value: number | null;
  cash: number | null;
}

export interface Order {
  id: number;
  client_order_id: string;
  symbol: string;
  side: string;
  status: string | null;
  filled_qty: number | null;
  filled_avg_price: number | null;
  submitted_at: string | null;
}

export interface Pending {
  id: number;
  created_run: number;
  asset: string;
  side: string;
  since: string | null;
}

export interface AccountPage {
  alpaca: { account: string; value: number; cash: number; market_open: boolean; positions: Position[] } | null;
  alpaca_error: string | null;
  runs: Run[];
  orders: Order[];
  pending: Pending[];
}

export interface Signal {
  decided: string;
  trade_on: string;
  action: "BUY" | "SELL";
  to: string;
  reason: string;
  price: number;
  until: string | null;
  btc_move_pct: number;
  open: boolean;
  worked: boolean | null;
}

export interface SignalSummary {
  kind: string;
  signals: number;
  closed: number;
  worked: number;
  avg_btc_move_pct: number | null;
}

export interface Status {
  data_through: string;
  holding: string;
  band: {
    week_closed: string; weekly_close: number; ema: number; sma: number | null; top: number; bottom: number;
    position: "above" | "below" | "inside"; weeks_above: number; weeks_needed: number; needs_reset: boolean;
  };
  pi_cycle: { enabled: boolean; fast: number; slow: number; fast_vs_slow_pct: number; crossed: boolean };
  sell_window: { open: boolean; halving: string; opens_on: string; closes_on: string | null };
  hold_through: { active: boolean; until: string | null };
  bottom_buy: {
    enabled: boolean; rule: string; armed: boolean; used_this_cycle: boolean; passes: boolean;
    below_long_average: boolean; weekly_close: number; long_average: number;
    dollar_down: boolean; dollar: number | null; dollar_average: number | null;
    low_volatility: boolean; volatility: number | null; normal_volatility: number | null;
  };
}

export interface SignalsPage {
  status: Status;
  signals: Signal[];
  summary: SignalSummary[];
  start: string;
  start_cash: number;
  strategy: Stats;
  buy_and_hold: Stats;
  equity: Point[];
  buy_and_hold_equity: Point[];
  btc: Point[];
}

export interface SettingField {
  name: string;
  label: string;
  kind: "int" | "float" | "bool" | "str";
  allowed: (number | string)[] | null;
  value: SettingValue;
  default: SettingValue;
}

export interface SettingsPage {
  fields: SettingField[];
  changed: Record<string, SettingValue>;
}

export interface Backtest {
  stats: Stats;
  equity: Point[];
  holding_now: string;
  switches: number;
}

export interface TestResult {
  current: Backtest;
  proposed: Backtest;
  buy_and_hold: { stats: Stats; equity: Point[] };
  changes_holding_now: boolean;
}

export async function api<T>(path: string, body?: Record<string, SettingValue>): Promise<T> {
  const response = await fetch(path, body === undefined ? undefined : {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Dashboard": "1" },   // required for changes
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail ?? response.statusText));
  }
  return data as T;
}
