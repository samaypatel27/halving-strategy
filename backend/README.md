# backend

Everything in Python: the strategy, the backtester, the price downloader, the paper-trading bot and the dashboard's server (FastAPI).
`config.yaml` holds every strategy setting, `snapshot/` and `golden/` are the frozen prices and results the tests check against, and `notebook/` is the original script it all started from.
Live prices are downloaded into `data/` here (not stored in git), and the built `frontend/` page is served from `src/halving/dashboard/static/`.
Run all Python commands from this folder; the main README lists them.
