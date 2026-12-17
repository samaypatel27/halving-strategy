"""Run the ORIGINAL notebook/code.py on snapshot/ and freeze its outputs into golden/.

Run once. Do not rerun to make a failing test pass (see CLAUDE.md).
If snapshot/*.csv are missing, the original script downloads them.
"""
import contextlib
import io
import json
import os
import runpy
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def main(figure_dir=None):
    figures = []

    def fake_show():
        figures.append(plt.gcf())
        if figure_dir:
            plt.gcf().savefig(Path(figure_dir) / f"original_{len(figures)}.png", dpi=80)
        plt.close()

    rounded = []                     # tables before the script rounds them for printing
    original_round = pd.DataFrame.round

    def spy_round(self, *args, **kwargs):
        rounded.append(self.copy())
        return original_round(self, *args, **kwargs)

    plt.show = fake_show
    pd.DataFrame.round = spy_round
    out = io.StringIO()
    os.chdir(ROOT / "snapshot")
    with contextlib.redirect_stdout(out):
        g = runpy.run_path(str(ROOT / "notebook" / "code.py"))
    pd.DataFrame.round = original_round

    # Download progress and the data preview are not part of the report.
    report = out.getvalue()
    report = report[report.index("TEST PERIOD "):]

    stats_table = next(t for t in rounded if "Buy & hold" in t.columns)
    cycles = next(t for t in rounded if "cycle" in t.columns)
    final = {
        "stats": {name: {k: float(v) for k, v in col.items()} for name, col in stats_table.items()},
        "trades": {"band": g["n_trades_band"], "pi": g["n_trades_pi"],
                   "window": g["n_trades_win"], "full": g["n_trades"]},
        "days_out": int((g["pos"][g["test_days"]] == 0).sum()),
        "cycles": cycles.to_dict(orient="records"),
        "monte_carlo": {"beat_pct": float(g["pct"]), "beat_bh_pct": float(g["pct_bh"]),
                        "median": float(np.median(g["rand_final"])),
                        "p5": float(np.percentile(g["rand_final"], 5)),
                        "p95": float(np.percentile(g["rand_final"], 95))},
    }

    golden = ROOT / "golden"
    golden.mkdir(exist_ok=True)
    signals = g["sig"].copy()
    signals.to_csv(golden / "signals.csv", lineterminator="\n")
    daily = pd.DataFrame({"position": g["pos"], "equity": g["eq"].reindex(g["pos"].index)})
    daily.index.name = "date"
    daily.to_csv(golden / "daily.csv", lineterminator="\n")
    (golden / "final_values.json").write_text(json.dumps(final, indent=2) + "\n", encoding="utf-8")
    (golden / "stdout.txt").write_text(report, encoding="utf-8", newline="\n")
    print(report)


if __name__ == "__main__":
    main(*sys.argv[1:])
