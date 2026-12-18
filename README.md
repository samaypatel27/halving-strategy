# halving-strategy

A backtest of a Bitcoin trading strategy built around the halving cycle.

## The strategy

Start on the 2020 halving (2020-05-11) holding Bitcoin, then:

| Rule | What happens |
|---|---|
| **Support band** | The band is the 20-week SMA and 20-week EMA. Sell when a week opens below it; buy back after 2 weekly opens in a row above it. |
| **Pi Cycle Top** | Sell when the 111-day SMA crosses above 2 x the 350-day SMA. The band must then reset (a weekly open below it) before a band buy counts. |
| **Sell window** | Sells only count from 9 months after a halving until the next halving. |
| **Bottom buy** | After the first sell of a cycle, buy back once if the weekly close is below the 174-week average and either the dollar index is below its 20-week average or 8-week volatility is below its 52-week average. Band sells are then ignored until the next sell window. |

While out of Bitcoin the money sits in the S&P 500 (SPY). Each buy and sell costs 0.1%.
All numbers above are settings in [`config.yaml`](config.yaml).

The report compares the full strategy with simpler versions and with buy & hold, breaks results down by
cycle, and runs a random-timing test (5,000 strategies with the same out-of-market periods at random dates).

This is a backtest on past data, with rules chosen with hindsight. It is not financial advice.

## Run it

Requires Python 3.14 (the version the locked packages and results were checked with). PowerShell:

```powershell
py -3.14 -m venv .venv
.venv\Scripts\pip install -r requirements.lock.txt
.venv\Scripts\pip install -e . --no-deps
.venv\Scripts\python -m halving.pipeline update      # download the prices (first time: full history)
.venv\Scripts\python scripts\run_backtest.py
```

On macOS or Linux, use `python3.14` and `.venv/bin/`.

Options: `--no-plots` (report only), `--save-plots DIR` (PNG files), `--config FILE`, `--data-dir DIR`,
`--snapshot` (use the frozen data the golden files were made from, instead of the live data).

To run the web app (dashboard), see [Run the web app](#run-the-web-app).

## Tests

```powershell
.venv\Scripts\pytest
```

No test uses the network. They cover the golden regression, the sell window, look-ahead, the Pi Cycle
cross date, fee math and the data pipeline (with fake Bitstamp and Yahoo responses). GitHub Actions runs
them on every push.

## Data

There are two copies of the prices, for two different jobs:

| Folder | What | Changes? | Used by |
|---|---|---|---|
| `snapshot/` (in git on `main`) | CSVs the original script ran on: BTC/USD from Bitstamp to 2026-11-16, SPY and the US Dollar Index from Yahoo | never | the golden tests, `run_backtest.py --snapshot` |
| `data/` (git-ignored on `main`) | Parquet files kept up to date by the pipeline | daily | `run_backtest.py` and the research scripts |

`golden/` holds the output of the original script, [`notebook/code.py`](notebook/code.py), on `snapshot/`.
`tests/test_golden.py` requires the package to reproduce it, so `snapshot/` must stay frozen.

### The pipeline

```powershell
.venv\Scripts\python -m halving.pipeline update            # all datasets
.venv\Scripts\python -m halving.pipeline update --only btc  # one dataset
```

| File | Source |
|---|---|
| `data/bitstamp/btcusd_daily.parquet` | Bitstamp BTC/USD daily candles (the source the strategy has always used) |
| `data/yahoo/spy_daily.parquet` | SPY from Yahoo Finance, adjusted for dividends |
| `data/yahoo/dxy_daily.parquet` | US Dollar Index (`DX-Y.NYB`) from Yahoo Finance |

Each file has one row per day (open, high, low, close, volume), dated at UTC midnight. Settings are under
`pipeline` in `config.yaml`.

- **First run:** downloads the full history (BTC and SPY from 2012, the dollar index from 2011).
- **Later runs:** download only from the last 2 stored days onward. Those 2 days replace the stored ones
  (in case one was still changing), new days are added, and the same date is never stored twice.
- **Today's candle is never stored**, because it is not finished yet. "Today" is the UTC date.
- **SPY dividends:** Yahoo rescales all past SPY prices after each dividend. When the re-downloaded days no
  longer match the stored ones, the whole SPY history is downloaded again.
- **Checks on every update** (the report is printed at the end). These stop the update and leave the file
  unchanged: duplicate dates, missing BTC days, zero or negative prices, high below low, BTC opens or closes
  outside the high-low range, and today's unfinished candle. These are only warnings, and the rows are kept:
  one-day moves over 50%, SPY and dollar-index opens or closes outside the high-low range, and SPY or
  dollar-index gaps longer than 5 days (weekends and holidays are normal).
- **Network errors, rate limits (HTTP 429) and server errors** are tried up to 5 times, waiting 2, 4, 8
  and 16 seconds between tries (longer if the server asks).
- The command exits with code 1 if any dataset fails, so a scheduled job shows as failed.

There is no fallback source for SPY. Stooq, the original script's fallback, now blocks scripted downloads.

**Speed.** The three datasets download at the same time (`workers: 3`; `--workers 1` downloads them one
after another). Median of 3 runs on 2026-12-17, home connection:

| | One after another | At the same time |
|---|---|---|
| Full download (all history) | 5.6 s | 4.2 s (-25%) |
| Incremental update | 2.0 s | 1.1 s (-45%) |

Bitstamp sets the floor: its full history takes about 6 requests of 1,000 days, with a short pause
between them, so the full download only saves the Yahoo time. The times are for the downloads, checks
and saving; Python start-up is not included.

### Daily updates on GitHub Actions

[`.github/workflows/update-data.yml`](.github/workflows/update-data.yml) runs the pipeline every day at
00:30 UTC (after Bitcoin's daily candle closes), and whenever you click **Run workflow**:

1. It checks out `main` (the code), then the `data` branch into `data/`. On the first run there is no
   `data` branch, so it is created with a full download.
2. It installs the locked packages and runs `python -m halving.pipeline update`.
3. If any file changed, it commits to the `data` branch as `github-actions[bot]` and pushes. Otherwise it
   commits nothing. `main` never receives data.

If a download or a check fails, the run fails and GitHub emails you. For the scheduled run, the email goes
to whoever last changed the `cron` line. Emails are on by default; they are set under your GitHub
**Settings → Notifications → Actions**.

**Did it run?**

- On GitHub: **Actions → update-data**. Each run shows green or red. Its page shows the report, and the
  **Update prices** step has the full log.
- The `data` branch's commits: one a day when there are new prices, titled
  `Data update for <date>: 3 of 3 datasets OK`.
- Scheduled runs can start 10 to 60 minutes late when GitHub is busy. On a public repo, GitHub turns
  scheduled workflows off after 60 days without repository activity; if that happens, turn it back on
  from the Actions tab.

**Using the live data on your laptop:** run the pipeline locally, or copy the robot's files:
`git fetch origin data` then `git worktree add data origin/data` (the folder must not already exist).

**Adding the paper-trading runner later:** it becomes one more step before the commit (a commented-out
example is in the workflow). Store the Alpaca keys under the repo's **Settings → Secrets and variables →
Actions** as `ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY`. The step passes them in as environment
variables, which the runner reads instead of `.env`.

## Engine and research scripts

`src/engine/` is a small backtesting engine that knows nothing about halvings. A strategy's
`on_bar(history)` sees data only up to the current bar and returns target weights; the broker fills at the
next bar's open with fee and slippage from `config.yaml`. The one exception is the opening position, bought
at the first day's close. `halving.strategy.HalvingStrategy` is this strategy on that engine, deciding
weekly trades at Sunday's close.

These scripts use real next-open fills (settings under `experiments` in `config.yaml`; CSV output in
`results/`):

```powershell
.venv\Scripts\python scripts\run_2016_2020.py     # unchanged rules, 2016 to 2020 halving
.venv\Scripts\python scripts\run_robustness.py    # 225 nearby settings on both periods
.venv\Scripts\python scripts\run_fees.py          # 0.1%, 0.5% and 0.9% Bitcoin fee
```

The 2016-2020 run is not a true out-of-sample test: the rules were chosen with that data visible.
`run_backtest.py` still uses the original calculation, which the golden files were made with.

## Paper trading

`python -m halving.paper run` trades the strategy every day on an Alpaca **paper** (fake money) account:

1. It updates the prices (the pipeline above).
2. It runs the full strategy on the engine, with the same rules and settings as the backtest, up to the
   last completed UTC day. The last target is today's holding: BTC or SPY.
3. It reads the paper account's positions, cash and open orders. Alpaca is the source of truth; nothing
   about past runs is assumed.
4. If the account does not match, it sells the wrong holding in full, then buys the target with the cash,
   leaving 1% unspent. Bitcoin trades around the clock; SPY only while the US stock market is open. If SPY
   cannot trade yet, the trade is recorded as pending and done by the next run during market hours. In a
   switch from BTC to SPY, Bitcoin is sold at once and the money waits as cash.
5. It logs the run to `data/paper_trading.db` (SQLite): tables `runs`, `orders` (with fills), `positions`
   and `pending`.

```powershell
.venv\Scripts\python -m halving.paper run --dry-run    # show what it would do; no orders, nothing logged
.venv\Scripts\python -m halving.paper run              # for real (on the paper account)
```

**Keys.** Copy `.env.example` to `.env` and fill in the paper keys from app.alpaca.markets (switch to the
Paper account, then **API Keys → Generate New Keys**). `ALERT_WEBHOOK_URL` (a Discord webhook) is optional:
errors are posted there. Without it they are only logged. Variables already set in the environment win
over `.env`, which is how GitHub secrets will be passed in later.

**Safety.**

- It refuses to run unless the URL is exactly `https://paper-api.alpaca.markets`, the key ID starts with
  `PK` (paper keys) and the account number starts with `PA` (paper accounts).
- Running it twice is safe. A second run finds the account already matching and does nothing. An order
  still working from an earlier run blocks new orders. Each order's ID is fixed for a given switch
  (`halving-<switch day>-<side>-<asset>-<n>`), so a repeated request is rejected by Alpaca.
- It never trades on stale data: the prices must end yesterday (UTC).
- It stops, without trading, if the account holds anything other than BTC and SPY.
- Network errors and rate limits are retried. Any failure is logged to the database, alerted, and ends
  the command with exit code 1.

**Run it daily on your laptop.** Run this once in PowerShell. It registers a Windows scheduled task at 10:00
local time; if your laptop is not on New York time, pick the local time that matches 10:00 there. A run
missed while the laptop was off or asleep runs as soon as it is back. Output goes to `data\paper_run.log`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\schedule_paper.ps1            # or add: -Time 11:30
Unregister-ScheduledTask -TaskName "halving paper trading"                    # to remove it
```

10:00 New York time is after the UTC day has closed (so yesterday's candle is final) and, on weekdays,
while the stock market is open (so a switch involving SPY completes in one run).

**Differences from the backtest.**

- Alpaca charges 0.25% per crypto trade, taken from the Bitcoin received, against 0.1% in the backtest.
- Bitcoin fills at the price when the bot runs, not at the 00:00 UTC open.
- On the first run (2026-12-17) Alpaca's paper exchange filled $97,194 of a $99,000 Bitcoin order, so
  about 2.8% of the account stayed in cash.

## Dashboard

A web app: a React + TypeScript page (in `frontend/`) with a FastAPI backend (`src/halving/dashboard/`).

### Run the web app

You need Python 3.14 and Node.js 24 (https://nodejs.org). Run these in PowerShell, from the project folder.

1. **Set up Python** (first time only):

   ```powershell
   py -3.14 -m venv .venv
   .venv\Scripts\pip install -r requirements.lock.txt
   .venv\Scripts\pip install -e . --no-deps
   ```

2. **Add your Alpaca paper keys** (first time only), so the Account tab can show your balance. Copy
   `.env.example` to `.env` and fill in `ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY` (see
   [Paper trading](#paper-trading) for where to get them). Without keys, the Signals and Settings tabs
   still work, and the Account tab shows an error instead of your balance.

3. **Download the prices** (first time, then whenever you want the newest day; the bot also does this
   on every run):

   ```powershell
   .venv\Scripts\python -m halving.pipeline update
   ```

4. **Build the page** (first time, and again after any change in `frontend/`):

   ```powershell
   cd frontend
   npm install
   npm run build
   cd ..
   ```

5. **Start it:**

   ```powershell
   .venv\Scripts\python -m halving.dashboard
   ```

   It opens http://127.0.0.1:8050/ in your browser. Leave the PowerShell window open while you use it;
   press **Ctrl+C** there to stop it. Use `--port 8060` if port 8050 is taken, and `--no-browser` to not
   open a browser tab.

After the first time, only step 5 is needed (plus step 3 for fresh prices if the bot has not run).

**Troubleshooting**

- *"The dashboard page is not built yet"*: run step 4.
- *"missing price files"* on the Signals or Settings tab: run step 3.
- *"Could not read the Alpaca account"* on the Account tab: check the keys in `.env` (step 2).

**Changing the page with live reload:** start the backend with
`.venv\Scripts\python -m halving.dashboard --no-browser`, then in a second PowerShell window run
`npm run dev` in `frontend/` and open http://127.0.0.1:5173/. Edits to `frontend/src/` show up at once.
The API's own documentation is at http://127.0.0.1:8050/api/docs.

### What it shows

There are three tabs:

- **Account:** the paper account's value, cash and holdings (live from Alpaca), the bot's last run and
  anything waiting for the stock market, the account value after each day's run, and every trade.
- **Signals:** today's target and where each signal stands: the weekly band, the Pi Cycle Top, the sell
  window and the bottom-buy checks. It also shows the strategy against buy and hold since 2020-05-11, the
  Bitcoin price with every signal, and how each kind of signal has worked (what Bitcoin did until the
  next signal).
- **Settings:** the strategy's rules. **Test changes** runs the backtest with your changes next to the
  current settings, and warns you if today's holding would change. **Save** stores them in
  `data/strategy_settings.yaml`, which the bot uses from its next run. `config.yaml` itself is never
  changed, because the golden tests depend on it. **Back to defaults** removes the file.

The signals come from the same strategy run as the bot, so the page shows exactly what the bot acts on.
The page only accepts connections from your own computer, and only the page itself can change settings.

## API keys

Only the paper-trading bot needs keys (see above). The price sources need none.

## Layout

```
src/engine/       generic backtesting engine
src/halving/      data, indicators, strategy, backtest, stats, plots, runner
src/halving/pipeline/  price downloads, checks and the update command
src/halving/paper/     the paper-trading bot (Alpaca client, signal, trading, SQLite log, alerts)
src/halving/dashboard/ the dashboard's FastAPI backend (app.py) and the page data (views.py)
frontend/         the dashboard page: React + TypeScript, built with Vite
src/halving/settings.py  strategy settings that can be changed from the dashboard
scripts/          run_backtest.py, the three research scripts, make_golden.py (one-time)
tests/            pytest suite
snapshot/         frozen prices for the golden tests
data/             live prices (git-ignored; the `data` branch on GitHub)
config.yaml       all settings
```
