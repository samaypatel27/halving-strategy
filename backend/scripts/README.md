# scripts

Small programs you run by hand to get results out of the project.
`run_backtest.py` is the main one: it tests the strategy on past prices and prints a report with charts, and the others look at it from other angles (the 2016–2020 cycle, different fees, changed settings).
`schedule_paper.ps1` sets up Windows to run the paper-trading bot once a day.
`make_golden.py` was run once to record the reference results in `golden/` and should not be run again.
