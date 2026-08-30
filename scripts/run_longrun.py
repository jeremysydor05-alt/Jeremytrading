"""The definitive test: 154 years of S&P 500 monthly total returns.

A trade = buy the index, exit at +q (win) or -q (loss) IN CASH TERMS.
Risking q% and targeting q% is exactly 1:1. Note that a cash-symmetric
bracket is deliberately ASYMMETRIC in log space -- ln(1+q) up against
ln(1-q) down -- because a log-symmetric bracket would quietly pay more
than it risks (at b=0.25 that is +28.4%/-22.1%, a 1.29:1 trade).
Trades are chained: the next opens where the last one closed.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.shiller import load_shiller
from propquant.barrier import (run_barrier_trades, streak_stats, dollar_bracket,
                               block_bootstrap_ci, forward_streak_from_every_start)

TARGET = 0.5 ** (1 / 3)
QS = [0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50]


def run(eq, q):
    u, d = dollar_bracket(q)
    o, dur = run_barrier_trades(eq, u, d)
    return o, dur, streak_stats(o, 3)


def main():
    d = load_shiller()
    r = d["logtr"].values
    eq = np.concatenate([[0.0], np.cumsum(r)])
    m, s = r.mean() * 12, r.std() * np.sqrt(12)
    print("=" * 78)
    print("S&P 500 TOTAL RETURN 1871-2024 (Shiller) -- TRUE 1:1 CASH BRACKETS")
    print("=" * 78)
    print(f"{len(d)} months ({len(d)/12:.1f}y)   log drift {m:+.4f}/yr   vol {s:.4f}/yr   Sharpe {m/s:.3f}")
    print(f"Bar to clear: p > 0.5^(1/3) = {TARGET:.4%}\n")
    print(f"{'risk=reward':>12}{'win rate':>10}{'P(3 in row)':>13}{'p^3':>8}"
          f"{'trades':>8}{'windows':>9}{'med hold':>10}{'worst':>8}")
    print("-" * 78)
    for q in QS:
        o, dur, st = run(eq, q)
        if st["n_windows"] < 3:
            print(f"{q:>11.0%}   only {st['n_trades']} trades"); continue
        # worst realised loss (monthly data overshoots the stop)
        u, dn = dollar_bracket(q)
        print(f"{q:>11.0%}{st['p_win']:>10.1%}{st['p_3_streak']:>13.1%}"
              f"{st['p_3_iid_benchmark']:>8.1%}{st['n_trades']:>8}{st['n_windows']:>9}"
              f"{np.median(dur)/12:>9.1f}y{np.expm1(dn)*100:>7.0f}%")

    print("\n" + "=" * 78)
    print("HEADLINE + UNCERTAINTY (block bootstrap, 24-month blocks, 600 reps)")
    print("=" * 78)
    for q in [0.20, 0.25, 0.30]:
        u, dn = dollar_bracket(q)
        o, dur, st = run(eq, q)
        fw = forward_streak_from_every_start(eq, u, 3, 1, dn)
        ci = block_bootstrap_ci(r, u, 3, n_boot=600, block=24, seed=1, b_down=dn)
        print(f"  +/-{q:.0%}: win {st['p_win']:.1%} ({int((o>0).sum())}/{st['n_trades']})  "
              f"P(3row) {st['p_3_streak']:.1%}  any-start {fw['p_3_streak']:.1%}  "
              f"hold {np.median(dur)/12:.1f}y")
        print(f"          bootstrap P(3row) {ci['p_3_streak_mean']:.1%} "
              f"[{ci['p_3_streak_ci'][0]:.1%},{ci['p_3_streak_ci'][1]:.1%}]  "
              f"P(clears 50%) {ci['P(p_3_streak > 0.5)']:.0%}")

    print("\n" + "=" * 78)
    print("OUT-OF-SAMPLE: rule fixed on 1871-1949, traded untouched 1950-2024")
    print("=" * 78)
    cut = int(np.searchsorted(d.index, pd.Period("1950-01", "M")))
    tr = r[:cut]
    m_tr, s_tr = tr.mean() * 12, tr.std() * np.sqrt(12)
    print(f"  train Sharpe {m_tr/s_tr:.3f} (1871-1949)")
    eq_te = np.concatenate([[0.0], np.cumsum(r[cut:])])
    for q in [0.20, 0.25, 0.30]:
        u, dn = dollar_bracket(q)
        o, dur = run_barrier_trades(eq_te, u, dn); st = streak_stats(o, 3)
        print(f"  +/-{q:.0%} on 1950-2024: win {st['p_win']:.1%} "
              f"({int((o>0).sum())}/{st['n_trades']})  P(3row) {st['p_3_streak']:.1%} "
              f"({st['n_windows']} windows)  hold {np.median(dur)/12:.1f}y")

    print("\n" + "=" * 78)
    print("ROBUSTNESS: every era, and after inflation")
    print("=" * 78)
    for q in [0.20, 0.25, 0.30]:
        u, dn = dollar_bracket(q)
        print(f"\n  +/-{q:.0%}")
        for lo, hi in [(1871,1900),(1900,1930),(1930,1960),(1960,1990),(1990,2025)]:
            mask = (d.index.year >= lo) & (d.index.year < hi)
            e = np.concatenate([[0.0], np.cumsum(d["logtr"].values[mask])])
            o, _ = run_barrier_trades(e, u, dn); st = streak_stats(o, 3)
            w = f"{st['p_3_streak']:>6.1%}" if st["n_windows"] >= 1 else "   n/a"
            print(f"    {lo}-{hi}: win {st['p_win']:>6.1%} ({st['n_trades']:>2} trades)  P(3row) {w}")
        e = np.concatenate([[0.0], np.cumsum(d["real_logtr"].values)])
        o, _ = run_barrier_trades(e, u, dn); st = streak_stats(o, 3)
        print(f"    REAL (CPI-adjusted) 1871-2024: win {st['p_win']:.1%} "
              f"({st['n_trades']} trades)  P(3row) {st['p_3_streak']:.1%}")


if __name__ == "__main__":
    main()
