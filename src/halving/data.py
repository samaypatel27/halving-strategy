"""Settings and price loading.

Prices come from one of two places:
- live: the Parquet files written by `python -m halving.pipeline update` (config `data`), or
- snapshot: the frozen CSVs that golden/ was made from (config `data.snapshot`), used by the golden tests.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

PRICES = ["open", "high", "low", "close"]


def load_config(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def price_files(config, root, *, snapshot=False, data_dir=None):
    """Paths of the price files, keyed btc, spy, spy_ohlc and dxy.

    Paths in the config are relative to `root` (the folder of config.yaml); `data_dir` replaces the
    configured folder. In the live files one SPY file has both opens and closes.
    """
    section = config["data"]["snapshot"] if snapshot else config["data"]
    folder = Path(data_dir) if data_dir is not None else Path(root) / section["dir"]
    files = {name: folder / section[name] for name in ("btc", "spy", "dxy")}
    files["spy_ohlc"] = folder / section.get("spy_ohlc", section["spy"])
    return files


def require_files(files):
    missing = sorted({str(path) for path in files.values() if not Path(path).exists()})
    if missing:
        raise FileNotFoundError("missing price files: " + ", ".join(missing)
                                + ". Run `python -m halving.pipeline update` first.")


def read_prices(path):
    """Daily prices indexed by date (no time zone). Parquet files store each day as UTC midnight."""
    path = Path(path)
    if path.suffix == ".parquet":
        data = pd.read_parquet(path)
        data.index = data.index.tz_convert(None)
        return data
    return pd.read_csv(path, index_col=0, parse_dates=True)


def load_btc(path):
    """Daily BTC candles, without days that have no price."""
    data = read_prices(path)[PRICES]
    return data[data["close"] > 0]


def load_close(path):
    """A single daily series of closing prices."""
    return read_prices(path)["close"]


def park_returns(dates, spx=None):
    """Daily return of the place money sits while out of Bitcoin: `spx` prices, or cash if None."""
    if spx is None:
        return np.zeros(len(dates))
    return spx.reindex(dates.union(spx.index)).ffill().reindex(dates).pct_change().fillna(0).to_numpy()
