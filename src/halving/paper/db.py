"""The paper-trading log: one SQLite file with every run, order, position and pending trade."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,           -- UTC, ISO 8601
    finished_at TEXT,
    data_through TEXT,                  -- last completed day in the price data
    target TEXT,                        -- BTC, SPY or cash
    since TEXT,                         -- day the strategy switched to the target
    reason TEXT,
    status TEXT,                        -- in sync, traded, waiting, error
    message TEXT,
    account_value REAL,
    cash REAL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    client_order_id TEXT NOT NULL,
    alpaca_id TEXT,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty TEXT,
    notional TEXT,
    status TEXT,
    filled_qty REAL,
    filled_avg_price REAL,
    submitted_at TEXT,
    filled_at TEXT
);
CREATE TABLE IF NOT EXISTS positions (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    symbol TEXT NOT NULL,
    qty REAL,
    market_value REAL
);
CREATE TABLE IF NOT EXISTS pending (     -- trades that had to wait for the stock market to open
    id INTEGER PRIMARY KEY,
    created_run INTEGER NOT NULL REFERENCES runs(id),
    resolved_run INTEGER REFERENCES runs(id),
    asset TEXT NOT NULL,
    side TEXT NOT NULL,
    since TEXT,
    status TEXT NOT NULL                -- open, done, cancelled
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _float(value):
    return None if value in (None, "") else float(value)


class TradeLog:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def _write(self, sql, args=()):
        with self.db:
            return self.db.execute(sql, args).lastrowid

    def start_run(self):
        return self._write("INSERT INTO runs (started_at, status) VALUES (?, 'running')", (now(),))

    def update_run(self, run_id, **fields):
        names = ", ".join(f"{k} = ?" for k in fields)
        self._write(f"UPDATE runs SET {names} WHERE id = ?", (*fields.values(), run_id))

    def finish_run(self, run_id, status, message="", **fields):
        self.update_run(run_id, status=status, message=message, finished_at=now(), **fields)

    def record_order(self, run_id, order):
        """Store an order as Alpaca reports it, or update the row it already has."""
        values = (order.get("id"), order.get("symbol"), order.get("side"), order.get("qty"), order.get("notional"),
                  order.get("status"), _float(order.get("filled_qty")), _float(order.get("filled_avg_price")),
                  order.get("submitted_at"), order.get("filled_at"))
        row = self.db.execute("SELECT id FROM orders WHERE client_order_id = ?", (order["client_order_id"],)).fetchone()
        if row:
            self._write("UPDATE orders SET alpaca_id=?, symbol=?, side=?, qty=?, notional=?, status=?, filled_qty=?, "
                        "filled_avg_price=?, submitted_at=?, filled_at=? WHERE id = ?", (*values, row["id"]))
        else:
            self._write("INSERT INTO orders (run_id, client_order_id, alpaca_id, symbol, side, qty, notional, status, "
                        "filled_qty, filled_avg_price, submitted_at, filled_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (run_id, order["client_order_id"], *values))

    def record_positions(self, run_id, positions):
        with self.db:
            self.db.executemany("INSERT INTO positions VALUES (?, ?, ?, ?)",
                                [(run_id, p["symbol"], _float(p.get("qty")), _float(p.get("market_value")))
                                 for p in positions])

    def open_pending(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM pending WHERE status = 'open' ORDER BY id")]

    def add_pending(self, run_id, asset, side, since):
        self._write("INSERT INTO pending (created_run, asset, side, since, status) VALUES (?, ?, ?, ?, 'open')",
                    (run_id, asset, side, since))

    def resolve_pending(self, pending_id, run_id, status):
        self._write("UPDATE pending SET status = ?, resolved_run = ? WHERE id = ?", (status, run_id, pending_id))

    def rows(self, table):
        return [dict(r) for r in self.db.execute(f"SELECT * FROM {table} ORDER BY rowid")]
