# halving-strategy

## What this is

This project tests a Bitcoin trading strategy built around Bitcoin's "halving", the event about every
four years when the reward for mining new Bitcoin is cut in half. It replays the strategy on past prices
to see how it would have done, and also runs it every day with fake money on a practice trading account.
It is a learning project, not financial advice.

## The research question

**Can Bitcoin's four-year halving cycle be used to time the market?**

People often say Bitcoin follows the same pattern after every halving: a big rise, a peak, a crash and
a recovery. I chose this question because I wanted to learn more about the halving cycle, and to test
whether those patterns actually hold up when you trade by fixed rules instead of by hindsight.

## Research it's based on

- M'bakob (2024), "Bubbles in Bitcoin and Ethereum: The role of halving in the formation of super
  cycles," *Sustainable Futures*.
  [Link](https://www.sciencedirect.com/science/article/pii/S2666188824000285)
- Rabinovich (2025), "Bitcoin cyclicality and investment strategy," *Finance, Accounting and Business
  Analysis*. [Link](https://doi.org/10.37075/FABA.2025.2.10)

## The strategy

The test starts on the 2020 halving, holding Bitcoin. All the numbers below can be changed in
[`backend/config.yaml`](backend/config.yaml).

- **Trend band:** a band made of two versions of Bitcoin's average price over the last 20 weeks. If a
  week opens below the band, sell. Buy back after two weeks in a row open above it.
- **Peak signal:** sell when Bitcoin's short-term average price (111 days) rises above twice its
  long-term average (350 days). In the past, this has happened close to the top of each cycle.
- **No selling too early:** sells only count from 9 months after a halving, because Bitcoin has usually
  kept rising during that first stretch.
- **Bottom signal:** after the first sell of a cycle, buy back once Bitcoin is cheap compared with its
  long-term average and the market looks calm (a weak US dollar, or price swings smaller than usual).
  Then hold until the next halving's selling period.
- **Parking the money:** while out of Bitcoin, the money sits in the S&P 500 (through the fund SPY)
  instead of doing nothing.

Each buy and each sell costs 0.1%.

## What's in the repo

The repo has two halves: `backend/` (Python: the strategy, the data, the trading bot and the dashboard's
server) and `frontend/` (the dashboard's web page, in React and TypeScript).

- **Backtesting engine** (`backend/src/engine/`, `backend/src/halving/`): replays past prices day by day
  and simulates the strategy's trades, then reports the results against simply holding Bitcoin.
- **Data pipeline** (`backend/src/halving/pipeline/`): downloads daily prices for Bitcoin, SPY and the US
  dollar, and checks them for errors. GitHub runs it every day and saves the prices to the `data` branch.
- **Paper trading** (`backend/src/halving/paper/`): a bot that works out today's holding (Bitcoin or SPY)
  and places the trades on an [Alpaca](https://alpaca.markets) practice account with fake money. It runs
  once a day on your computer; a GitHub step to run it there instead is prepared but not switched on yet.
- **Dashboard** (`frontend/`, with its server in `backend/src/halving/dashboard/`): a web page that shows
  the practice account, where each signal stands and how it has worked, and lets you try and save
  different settings.

Each folder has a short README of its own.

**How to run it** (Windows PowerShell; you need Python 3.14, and Node.js 24 for the dashboard). All the
Python commands run inside `backend/`:

```powershell
# one-time setup
cd backend
py -3.14 -m venv .venv
.venv\Scripts\pip install -r requirements.lock.txt
.venv\Scripts\pip install -e . --no-deps

# download the latest prices, then test the strategy on them
.venv\Scripts\python -m halving.pipeline update
.venv\Scripts\python scripts\run_backtest.py

# run all the tests
.venv\Scripts\pytest
```

For paper trading, copy `backend\.env.example` to `backend\.env` and fill in your Alpaca **paper** keys (from
app.alpaca.markets → Paper account → API Keys). Then:

```powershell
.venv\Scripts\python -m halving.paper run --dry-run   # show what it would do, without trading
.venv\Scripts\python -m halving.paper run             # trade on the practice account
powershell -ExecutionPolicy Bypass -File scripts\schedule_paper.ps1   # run it every day at 10:00
```

The bot only works with practice accounts and refuses to run with real-money keys.

To open the dashboard:

```powershell
cd ..\frontend; npm install; npm run build   # build the page (first time, and after changes)
cd ..\backend
.venv\Scripts\python -m halving.dashboard    # opens http://127.0.0.1:8050/
```
