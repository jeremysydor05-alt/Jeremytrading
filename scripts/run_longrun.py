"""The definitive test: 154 years of S&P 500 monthly total returns.

A trade = buy the index, exit at +b (win) or -b (loss). Risk and reward
are identical, so the 1:1 constraint is exact. Trades are chained: the
next one opens at the level where the last one closed.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.shiller import load_shiller
from propquant.barrier import (run_barrier_trades, streak_stats, analytic_p_win,
                               required_barrier, block_bootstrap_ci,
                               forward_streak_from_every_start)

TARGET = 0.5 ** (1 / 3)

def sweep(r, label, per_year=12):
    m, s = r.mean() * per_year, r.std() * np.sqrt(per_year)
    eq = np.concatenate([[0.0], np.cumsum(r)])
    print(f"\n{label}: drift {m:+.4f}/yr  vol {s:.4f}/yr  Sharpe {m/s:.3f}  "
          f"({len(r)} months, {len(r)/12:.1f}y)")
    print(f"{'bracket':>9}{'p_win':>8}{'(fml)':>8}{'P(3 in row)':>13}{'p^3':>8}"
          f"{'trades':>8}{'windows':>9}{'med hold':>10}")
    print("-" * 73)
    best = None
    for b in [0.05, 0.075, 0.10, 0.125, 0.15, 0.175, 0.20, 0.25, 0.30, 0.40, 0.50]:
        o, d = run_barrier_trades(eq, b)
        st = streak_stats(o, 3)
        if st["n_windows"] < 3:
            print(f"{b:>9.1%}   only {st['n_trades']} trades - not measurable"); continue
        print(f"{b:>9.1%}{st['p_win']:>8.1%}{analytic_p_win(m,s,b):>8.1%}"
              f"{st['p_3_streak']:>13.1%}{st['p_3_iid_benchmark']:>8.1%}"
              f"{st['n_trades']:>8}{st['n_windows']:>9}{np.median(d)/12:>9.1f}y")
        if st["p_3_streak"] > 0.5 and (best is None or st["n_trades"] > best[1]["n_trades"]):
            best = (b, st)
    return m, s, best

def main():
    d = load_shiller()
    print("=" * 78)
    print("154 YEARS OF S&P 500, MONTHLY TOTAL RETURN (Shiller 1871-2024)")
    print("=" * 78)
    print(f"Bar to clear: P(win) > 0.5^(1/3) = {TARGET:.4%}  =>  P(3 straight) > 50%")

    r = d["logtr"].values
    m, s, best = sweep(r, "NOMINAL TOTAL RETURN")
    b_star = required_barrier(m, s, TARGET)
    print(f"\nClosed-form bracket for exactly {TARGET:.2%} wins: b = {b_star:.2%}")

    print("\n" + "=" * 78)
    print("HEADLINE RESULT at the formula bracket")
    print("=" * 78)
    eq = np.concatenate([[0.0], np.cumsum(r)])
    for b in [b_star, 0.15, 0.20, 0.25]:
        o, dur = run_barrier_trades(eq, b)
        st = streak_stats(o, 3)
        fw = forward_streak_from_every_start(eq, b, 3, step=1)
        print(f"  b = {b:>6.2%}:  p_win {st['p_win']:.1%} ({int((o>0).sum())}/{st['n_trades']})   "
              f"P(3 in a row) {st['p_3_streak']:.1%} over {st['n_windows']} windows   "
              f"any-start {fw['p_3_streak']:.1%}   median hold {np.median(dur)/12:.1f}y")

    print("\n" + "=" * 78)
    print("UNCERTAINTY - block bootstrap (24-month blocks, 600 replicates)")
    print("=" * 78)
    for b in [b_star, 0.15, 0.20, 0.25]:
        ci = block_bootstrap_ci(r, b, 3, n_boot=600, block=24, seed=1)
        print(f"  b={b:>6.2%}  p_win {ci['p_win_mean']:.1%} "
              f"[{ci['p_win_ci'][0]:.1%},{ci['p_win_ci'][1]:.1%}]   "
              f"P(3row) {ci['p_3_streak_mean']:.1%} "
              f"[{ci['p_3_streak_ci'][0]:.1%},{ci['p_3_streak_ci'][1]:.1%}]   "
              f"P(clears 50%) {ci['P(p_3_streak > 0.5)']:.0%}")

    print("\n" + "=" * 78)
    print("OUT-OF-SAMPLE: bracket set on 1871-1949 only, traded 1950-2024")
    print("=" * 78)
    cut = int(np.searchsorted(d.index, pd.Period("1950-01", "M")))
    tr, te = r[:cut], r[cut:]
    m_tr, s_tr = tr.mean() * 12, tr.std() * np.sqrt(12)
    b_oos = required_barrier(m_tr, s_tr, TARGET)
    print(f"  train 1871-1949: drift {m_tr:+.4f} vol {s_tr:.4f} Sharpe {m_tr/s_tr:.3f}"
          f"  ->  bracket {b_oos:.2%}")
    eq_te = np.concatenate([[0.0], np.cumsum(te)])
    o, dur = run_barrier_trades(eq_te, b_oos)
    st = streak_stats(o, 3)
    print(f"  test  1950-2024: p_win {st['p_win']:.1%} ({int((o>0).sum())}/{st['n_trades']})"
          f"   P(3 in a row) {st['p_3_streak']:.1%} over {st['n_windows']} windows"
          f"   median hold {np.median(dur)/12:.1f}y")

    print("\n" + "=" * 78)
    print("ROBUSTNESS - does it survive in every era, and in real terms?")
    print("=" * 78)
    for b in [0.20, 0.25]:
        print(f"\n  bracket {b:.0%}:")
        for lo, hi in [(1871,1900),(1900,1930),(1930,1960),(1960,1990),(1990,2024)]:
            mask = (d.index.year >= lo) & (d.index.year < hi)
            rr = d["logtr"].values[mask]
            e = np.concatenate([[0.0], np.cumsum(rr)])
            o, _ = run_barrier_trades(e, b); st = streak_stats(o, 3)
            w = f"{st['p_3_streak']:>6.1%}" if st["n_windows"] >= 1 else "   n/a"
            print(f"    {lo}-{hi}: p_win {st['p_win']:>6.1%} ({st['n_trades']:>2} trades)"
                  f"  P(3row) {w} ({st['n_windows']} windows)")
        rr = d["real_logtr"].values
        e = np.concatenate([[0.0], np.cumsum(rr)])
        o, _ = run_barrier_trades(e, b); st = streak_stats(o, 3)
        print(f"    REAL (inflation-adjusted) 1871-2024: p_win {st['p_win']:.1%} "
              f"({st['n_trades']} trades)  P(3row) {st['p_3_streak']:.1%}")

if __name__ == "__main__":
    main()
