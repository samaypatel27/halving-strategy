"""Keeping the Parquet files up to date: incremental downloads, merging, checks and saving."""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from halving.pipeline.validate import Report, validate

log = logging.getLogger("halving.pipeline")


@dataclass(frozen=True)
class Dataset:
    name: str                    # key in the config, e.g. "btc"
    source: str                  # "bitstamp" or "yahoo"
    symbol: str
    path: Path
    start: str                   # first day of a full download
    every_day: bool = False      # trades every calendar day (crypto)
    strict_range: bool = False   # open/close outside high-low is an error, not a warning
    adjusted: bool = False       # the source rescales past prices (dividends)


@dataclass
class Outcome:
    dataset: Dataset
    full: bool = False           # a full download rather than an incremental one
    fetched: int = 0             # rows downloaded (after dropping today's candle)
    added: int = 0              # days that were not stored before
    changed: int = 0             # stored days whose values were replaced
    rows: int = 0
    first: pd.Timestamp = None
    last: pd.Timestamp = None
    saved: bool = False
    seconds: float = 0.0
    report: Report = field(default_factory=Report)
    error: str = None


class ValidationError(Exception):
    pass


def datasets(config, data_dir):
    """The datasets in config `pipeline.datasets`, with their paths under `data_dir`."""
    return [Dataset(name=name, path=Path(data_dir) / config["data"][name], **spec)
            for name, spec in config["pipeline"]["datasets"].items()]


def read(path):
    return pd.read_parquet(path) if Path(path).exists() else None


def write(frame, path):
    """Write via a temporary file, so a crash never leaves a half-written file behind."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    frame.to_parquet(tmp)
    os.replace(tmp, path)


def finished(frame, today):
    """Rows before `today` (UTC): today's candle is still forming and is never stored."""
    return frame[frame.index < pd.Timestamp(today, tz="UTC")]


def merge(old, new):
    """Stored rows plus downloaded rows; on the same day the downloaded row wins.
    Duplicates inside `new` are kept, so validation reports them instead of hiding them."""
    return pd.concat([old[~old.index.isin(new.index)], new]).sort_index(kind="stable")


def rescaled(old, new, rtol=1e-5):
    """True if days present in both disagree, e.g. after a dividend rescaled adjusted prices.
    Yahoo's adjusted prices differ by up to ~1e-6 between downloads; a dividend moves them by ~1e-3."""
    both = old.index.intersection(new.index[~new.index.duplicated()])
    if both.empty:
        return False
    a = old.loc[both, "close"].to_numpy()
    b = new[~new.index.duplicated()].loc[both, "close"].to_numpy()
    return not np.allclose(a, b, rtol=rtol, atol=0)


def update_dataset(ds, fetch, *, today, refetch_days=2, checks=None):
    """Bring one Parquet file up to date. Raises ValidationError (and saves nothing) on serious problems.

    fetch(ds, start) returns the source's candles from `start` (a date) to now.
    """
    began = time.perf_counter()
    out = Outcome(ds)
    old = read(ds.path)
    if old is None or old.empty:
        out.full, start = True, pd.Timestamp(ds.start)
    else:
        start = old.index[-1].tz_convert(None) - pd.Timedelta(days=refetch_days - 1)
    log.info("%s: %s download from %s", ds.name, "full" if out.full else "incremental", start.date())
    new = finished(fetch(ds, start), today)

    if not out.full and ds.adjusted and rescaled(old, new):
        log.info("%s: stored prices no longer match the source (dividend adjustment); downloading full history",
                 ds.name)
        out.full = True
        new = finished(fetch(ds, pd.Timestamp(ds.start)), today)
    merged = new if out.full else merge(old, new)

    out.fetched = len(new)
    if old is not None:
        unique = merged[~merged.index.duplicated(keep="last")]
        out.added = len(unique.index.difference(old.index))
        both = old.index.intersection(unique.index)
        out.changed = int((~np.isclose(old.loc[both].to_numpy(), unique.loc[both].to_numpy(),
                                       rtol=0, atol=0, equal_nan=True)).any(axis=1).sum())
    else:
        out.added = len(merged.index.unique())
    out.rows, out.first, out.last = len(merged), merged.index.min(), merged.index.max()

    out.report = validate(merged, today=today, every_day=ds.every_day, strict_range=ds.strict_range,
                          **(checks or {}))
    if not out.report.ok:
        out.seconds = time.perf_counter() - began
        raise ValidationError("; ".join(out.report.errors), out)
    if old is None or not merged.equals(old):              # unchanged files are not rewritten
        write(merged, ds.path)
        out.saved = True
    out.seconds = time.perf_counter() - began
    log.info("%s: fetched %d rows, %d new day(s), %d changed; %d rows to %s, in %.1fs", ds.name, out.fetched,
             out.added, out.changed, out.rows, out.last.date(), out.seconds)
    return out


def update_all(sets, fetch, *, today, workers=1, refetch_days=2, checks=None):
    """Update every dataset; with workers > 1, several at the same time. One failing dataset does not
    stop the others. Returns (outcomes, total seconds)."""
    def one(ds):
        try:
            return update_dataset(ds, fetch, today=today, refetch_days=refetch_days, checks=checks)
        except ValidationError as error:
            out = error.args[1]
            out.error = f"validation failed: {error.args[0]}"
            log.error("%s: %s (file left unchanged)", ds.name, out.error)
            return out
        except Exception as error:
            log.exception("%s: update failed (file left unchanged)", ds.name)
            return Outcome(ds, error=f"{type(error).__name__}: {error}")

    began = time.perf_counter()
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(one, sets))
    else:
        outcomes = [one(ds) for ds in sets]
    return outcomes, time.perf_counter() - began


def summary(outcomes, seconds, workers, today):
    """The short report printed after an update (also used as the data branch's commit message)."""
    failed = [o for o in outcomes if o.error]
    lines = [f"Data update for {today}: {len(outcomes) - len(failed)} of {len(outcomes)} datasets OK "
             f"({'parallel' if workers > 1 else 'one after another'}, {seconds:.1f}s)", ""]
    for o in outcomes:
        ds = o.dataset
        if o.error and o.rows == 0:
            lines.append(f"{ds.name:4} FAILED  {o.error}")
            continue
        status = "FAILED" if o.error else "OK"
        lines.append(f"{ds.name:4} {status:6}  {ds.source}/{ds.symbol}: {o.rows:,} rows "
                     f"{o.first.date()} to {o.last.date()}, +{o.added} new, {o.changed} changed, "
                     f"{'full' if o.full else 'incremental'} download {o.seconds:.1f}s"
                     + ("" if o.saved or o.error else ", unchanged"))
        lines += [f"       error: {e}" for e in o.report.errors]
        lines += [f"       warning: {w}" for w in o.report.warnings]
    return "\n".join(lines) + "\n"
