# tests

Automatic checks that the code does what it should; run them all with `pytest`.
The most important one, `test_golden.py`, checks that the strategy still gives exactly the same results as the original script.
The others check each piece on small made-up data: the signals, the backtester, the price downloader, the trading bot (against a fake broker, so no real orders) and the dashboard.
They run on GitHub after every push and never use the internet.
