#!/usr/bin/env python3
"""Walk-forward search: the honest test of the whole research process.

Every result earlier in this project came from picking a configuration
after looking at a fixed in-sample window. That biases the answer even
when the hold-out is respected, because the *choice* of what to take to
the hold-out was informed by the in-sample data.

This script removes that bias by simulating the selection process
itself. At each step it:

  1. looks only at the trailing `train_years` of data,
  2. picks the single best configuration by in-window Sharpe,
  3. trades that choice, untouched, over the next `test_months`,
  4. steps forward and repeats.

The concatenated test segments are a genuine out-of-sample equity curve
for the strategy *plus the process that selects it*. If this is not
positive, no configuration in the grid is worth trading, however good
any individual backtest looked.

A random-choice control runs alongside: if picking the best config beats
picking one at random, the selection carries information. If it doesn't,
the in-window Sharpe ranking is noise.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS
from propquant.intraday import run_intraday
from propquant.strategies.intraday_lib import ORB
from propquant.validation import summarize_daily

TRAIN_YEARS = 2
TEST_MONTHS = 6


def grid(pv: float, risk: float = 300.0):
    """Configuration grid. Deliberately modest: a huge grid guarantees a
    lucky in-window winner and is exactly what this test is designed to
    expose."""
    out = {}
    for om in (5, 15, 30):
        for filt, kw in (("plain", {}),
                         ("gapw", dict(gap_mode="with")),
                         ("trendw", dict(trend_mode="with")),
                         ("stopatr", dict(stop_atr=0.35))):
            out[f"orb{om}_{filt}"] = dict(open_minutes=om, risk_dollars=risk,
                                          max_contracts=200, **kw)
    return out


def leg_series(cont: pd.DataFrame, inst, kw: dict) -> pd.DataFrame:
    return run_intraday(cont, ORB(inst.point_value, **kw), inst)


def main():
    rng = np.random.default_rng(17)
    for micro, root in (("MNQ", "NQ"), ("MES", "ES")):
        inst = INSTRUMENTS[micro]
        cont = pd.read_parquet(DATA_DIR / f"{root}_1m_cont.parquet")
        configs = grid(inst.point_value)
        # precompute each config's full daily P&L once
        daily = {name: leg_series(cont, inst, kw)
                 for name, kw in configs.items()}
        idx = sorted(set().union(*[set(d.index) for d in daily.values()]))
        idx = pd.DatetimeIndex(idx)

        picked_rows, random_rows, picks = [], [], []
        start = idx.min()
        t = start + pd.DateOffset(years=TRAIN_YEARS)
        while t < idx.max():
            t_end = t + pd.DateOffset(months=TEST_MONTHS)
            best, best_sh = None, -np.inf
            for name, d in daily.items():
                tr = d[(d.index >= start) & (d.index < t)]
                if len(tr) < 100:
                    continue
                sh = summarize_daily(tr)["sharpe"]
                if sh > best_sh:
                    best, best_sh = name, sh
            if best is None:
                t = t_end
                continue
            rand = str(rng.choice(sorted(daily.keys())))
            for name, sink in ((best, picked_rows), (rand, random_rows)):
                te = daily[name]
                te = te[(te.index >= t) & (te.index < t_end)]
                if len(te):
                    sink.append(te)
            picks.append((t.date(), best, best_sh))
            t = t_end

        print("=" * 74)
        print(f"{micro}: walk-forward ({TRAIN_YEARS}y train / {TEST_MONTHS}mo test)")
        print("=" * 74)
        for d, name, sh in picks:
            print(f"  {d}  picked {name:16s} (train sharpe {sh:5.2f})")
        for label, rows in (("SELECTED (best-in-window)", picked_rows),
                            ("CONTROL (random pick)", random_rows)):
            if not rows:
                continue
            oos = pd.concat(rows).sort_index()
            st = summarize_daily(oos)
            print(f"\n  {label}")
            print(f"    OOS days {st['days']}, pnl/yr ${st['pnl_per_year']:,.0f}, "
                  f"sharpe {st['sharpe']:.2f}, maxDD ${st['max_drawdown']:,.0f}")
            yr = oos["pnl"].groupby(oos.index.year).sum()
            print(f"    yearly: {[f'{int(y)}:${v:,.0f}' for y, v in yr.items()]}")
        print()


if __name__ == "__main__":
    main()
