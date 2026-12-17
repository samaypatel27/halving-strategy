"""Regression test: results on the frozen data snapshot (snapshot/, never the live data/) must match golden/.

Signals and text compare exactly. Floats allow a relative difference of 1e-12, only for
last-digit differences between operating systems.
"""
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from halving.data import price_files
from run_backtest import run

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "golden"
REL = 1e-12


@pytest.fixture(scope="module")
def results():
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    files = price_files(config, ROOT, snapshot=True)
    missing = [str(f) for k, f in files.items() if k != "spy_ohlc" and not f.exists()]
    assert not missing, f"data snapshot missing: {missing} (the test never downloads)"
    return run(config, files)


def assert_close(actual, expected, path="final_values"):
    if isinstance(expected, dict):
        assert list(actual) == list(expected), path
        for k in expected:
            assert_close(actual[k], expected[k], f"{path}.{k}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        for i, (a, e) in enumerate(zip(actual, expected)):
            assert_close(a, e, f"{path}[{i}]")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=REL, abs=0), path
    else:
        assert actual == expected, path


def test_signal_list(results):
    actual = results["signals"].to_csv(lineterminator="\n")
    assert actual == (GOLDEN / "signals.csv").read_text(encoding="utf-8")


def test_final_values(results):
    expected = json.loads((GOLDEN / "final_values.json").read_text(encoding="utf-8"))
    assert_close(results["final_values"], expected)


def test_daily_positions_and_equity(results):
    expected = pd.read_csv(GOLDEN / "daily.csv", index_col=0, parse_dates=True)
    pd.testing.assert_frame_equal(results["daily"], expected, check_exact=False, rtol=REL, atol=0,
                                  check_index_type=False, check_freq=False)


def test_report_text(results):
    assert results["report"] == (GOLDEN / "stdout.txt").read_text(encoding="utf-8")
