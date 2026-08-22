#!/usr/bin/env python3
"""Can this strategy PASS a prop-firm evaluation? (a different, lower bar)

Passing is a first-passage problem, not a yield problem: reach +$3,000
before the $2,000 trailing drawdown or the $1,000 daily loss limit ends
the account. That is a far lower bar than sustaining a 4%/month payout,
so it deserves its own measurement.

The essential control: an evaluation is partly passable by LUCK. A
strategy with exactly zero edge, sized aggressively, passes some of the
time. So every number here is reported beside a zero-edge control built
by demeaning the same P&L stream — identical volatility and shape,
expectancy removed. If the real strategy does not beat its own demeaned
shadow, "it passed" means nothing.

Sizing is a fixed multiple of base risk (evaluations are short; cushion
scaling matters less than in the payout question).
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

TARGET = 3_000.0      # Topstep 50K combine profit target
TRAIL_DD = 2_000.0    # trailing max drawdown
DLL = 1_000.0         # daily loss limit
MAX_DAYS = 120        # give up after ~6 months of trying


def ensemble(cont, inst, risk=100.0):
    ds = [run_intraday(cont, ORB(inst.point_value, open_minutes=om,
                                 risk_dollars=risk, max_contracts=200), inst)
          for om in (5, 15, 30)]
    idx = ds[0].index
    for d in ds[1:]:
        idx = idx.union(d.index)
    return pd.DataFrame({c: sum(d[c].reindex(idx).fillna(0) for d in ds)
                         for c in ("pnl", "min_excursion", "max_excursion")})


def first_passage(pnl, lo, hi, k, rng, n_sims, block=20):
    """P(reach +TARGET before busting), sampling blocks of real days."""
    n = len(pnl)
    passes = busts = timeouts = 0
    days_to_pass = []
    for _ in range(n_sims):
        bal = 0.0
        high = 0.0
        floor = -TRAIL_DD
        day = 0
        done = False
        while day < MAX_DAYS and not done:
            s = rng.integers(0, n - block)
            for j in range(s, s + block):
                if day >= MAX_DAYS:
                    break
                p, l, h = pnl[j] * k, lo[j] * k, hi[j] * k
                if -l >= DLL:                 # firm flattens you at the limit
                    p = max(p, -DLL)
                    l = -DLL
                if bal + l <= floor:          # intraday touch = account dead
                    busts += 1
                    done = True
                    break
                bal += p
                high = max(high, bal)
                floor = max(floor, min(high - TRAIL_DD, 0.0))
                day += 1
                if bal >= TARGET:
                    passes += 1
                    days_to_pass.append(day)
                    done = True
                    break
        if not done:
            timeouts += 1
    return (passes / n_sims, busts / n_sims, timeouts / n_sims,
            float(np.median(days_to_pass)) if days_to_pass else float("nan"))


def report(label, daily, n_sims=4000):
    pnl = daily["pnl"].to_numpy(float)
    lo = daily["min_excursion"].to_numpy(float)
    hi = daily["max_excursion"].to_numpy(float)
    # zero-edge control: same shape and volatility, expectancy removed
    pnl0 = pnl - pnl.mean()

    print(f"\n{label}   (base edge ${pnl.mean()*252:,.0f}/yr at 1.0x)")
    print(f"  {'size':>5s} {'P(pass)':>8s} {'P(bust)':>8s} {'P(neither)':>11s}"
          f" {'median days':>12s} | {'CONTROL P(pass)':>16s} {'edge':>7s}")
    for k in (1, 2, 3, 5, 8):
        rng = np.random.default_rng(101)
        p, b, t, d = first_passage(pnl, lo, hi, k, rng, n_sims)
        rng0 = np.random.default_rng(101)
        p0, _, _, _ = first_passage(pnl0, lo, hi, k, rng0, n_sims)
        dd = f"{d:.0f}" if d == d else "—"
        print(f"  {k:4d}x {p:8.1%} {b:8.1%} {t:11.1%} {dd:>12s} |"
              f" {p0:16.1%} {p - p0:+7.1%}")


def main():
    inst = INSTRUMENTS["MNQ"]
    cont = pd.read_parquet(DATA_DIR / "NQ_1m_cont.parquet")
    e = ensemble(cont, inst)
    oos = pd.Timestamp("2024-01-01")
    report("MNQ unfiltered ORB ensemble — FULL PERIOD 2019-2026", e)
    report("MNQ unfiltered ORB ensemble — HOLD-OUT ONLY 2024-2026",
           e[e.index >= oos])


if __name__ == "__main__":
    main()
