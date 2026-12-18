# src

This is the project's main code, split into two parts.
`engine/` is a general-purpose backtester: it replays past prices day by day and simulates buying and selling, and it knows nothing about Bitcoin.
`halving/` holds everything specific to this project: the halving-cycle strategy and its signals, the price downloader (`pipeline/`), the paper-trading bot (`paper/`) and the dashboard's server (`dashboard/`), which talks to the web page in `frontend/`.
The scripts, tests and dashboard all use the code in here.
