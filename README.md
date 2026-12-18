# halving-strategy

> **Start with [`strategy_development/`](strategy_development/).** That is where the actual research
> happens: my notes on the papers, the findings from each attempt, and the reasoning behind every
> signal, with charts. The rest of the repo turns that research into tested code.

## What this is

Every four years or so, the reward for mining new Bitcoin is cut in half. This is the "halving". People
often say Bitcoin follows the same pattern after each one: a big rise, a peak, a crash and a recovery.
This project asks whether that pattern is real enough to trade on. I built a strategy one signal at a
time, tested each version on past prices against thousands of random strategies, and now run the final
version every day with fake money on a practice trading account. It is a learning project, not financial
advice.

## The research question

**Can Bitcoin's four-year halving cycle be used to time the market?**

I chose this question because I wanted to learn more about the halving cycle, and to test whether the
patterns people talk about actually hold up when you trade by fixed rules instead of by hindsight.

To check that, every version of the strategy is compared with 5,000 random strategies. Each one is out of
Bitcoin for exactly as long as mine, but at random dates. If my strategy beats at least 95% of them, the
timing is probably doing real work and not just luck. The research went through three approaches:

1. **[Trend band only](strategy_development/approach-1.md):** beat 81% of the random strategies
   (p ≈ 0.19). Not enough to rule out luck: it sold too late at the peak.
2. **[Adding a peak signal and a 9-month rule](strategy_development/approach-2.md):** beat 94% (p ≈ 0.06).
   Better, but still short of the 95% bar.
3. **[Adding a bottom signal](strategy_development/approach-3.md):** beat 98.8% (p ≈ 0.012). This is the
   final strategy. It still covers only a few cycles, and because several approaches were tried, this
   result is probably a little too good.

## Research it's based on

- M'bakob (2024), "Bubbles in Bitcoin and Ethereum: The role of halving in the formation of super
  cycles," *Sustainable Futures*.
  [Link](https://www.sciencedirect.com/science/article/pii/S2666188824000285)
  It finds boom-and-bust cycles about 3.4 years long, with peaks 9 to 13 months after each halving.
  That timing gave me the 9-month rule and the length of the "last cycle" average used for bottoms.
- Rabinovich (2025), "Bitcoin cyclicality and investment strategy," *Finance, Accounting and Business
  Analysis*. [Link](https://doi.org/10.37075/FABA.2025.2.10)
  It builds a halving-cycle trading strategy that beat buy and hold. It is where I got the idea of using
  moving averages, and of using the US dollar (Bitcoin tends to move the opposite way).

## The strategy

The test starts on the 2020 halving, holding Bitcoin. Each rule below links to the research note that
explains why it is there. All the numbers can be changed in
[`backend/config.yaml`](backend/config.yaml).

- **Trend band** ([approach 1](strategy_development/approach-1.md)): two 20-week averages of Bitcoin's
  price. If a week opens below them, sell. Buy back after two weeks in a row open above them. The band
  ignores small wiggles and follows the bigger trend.
- **Peak signal** ([approach 2](strategy_development/approach-2.md)): sell when Bitcoin's 111-day average
  price rises above twice its 350-day average (the "Pi Cycle Top"). The band alone sold too late at the
  2021 peak; this signal catches a fast run-up earlier.
- **No selling in the first 9 months after a halving** ([approach 2](strategy_development/approach-2.md)):
  peaks tend to come 9 to 13 months after a halving, so a sell signal before then is probably noise.
- **Bottom signal** ([approach 3](strategy_development/approach-3.md)): after the first sell of a cycle,
  buy back once Bitcoin is below its average price over the last cycle (174 weeks). One more sign must
  also hold: either the US dollar is weakening, or the price has calmed down compared with the past
  year. After that, hold until the next halving's selling period instead of waiting for the band.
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

Each folder has a short README of its own. The research notes and charts are in `strategy_development/`.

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
