#!/usr/bin/env python3
"""Is the winning ORB window real, or the luckiest of 40,000 numbers?

    PYTHONPATH=. python scripts/orb_validate.py [ES NQ ...]

Three checks the headline ranking cannot do on its own:

1. **Per-period argmax.** Re-run the whole sweep on each of the four
   independent 12-month periods and see where the winner lands each time.
   If the best window jumps across the clock from year to year, the
   "best window" is noise; if it keeps landing in the same neighbourhood,
   the neighbourhood is the finding.

2. **Paired bootstrap.** Compare candidate windows on the *same sessions*
   and bootstrap the paired difference. Two windows an hour apart share
   most of their day-to-day variance, so the paired spread is far tighter
   than each window's own standard error -- this is the only fair way to
   ask "is A actually better than B".

3. **Concentration of the leaderboard.** What fraction of the top 100
   windows sit in the same part of the clock. A leaderboard scattered
   uniformly over 24 hours means the sweep found nothing.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from propquant.orb_sweep import (  # noqa: E402
    build_session_grid, per_session_runs, results_frame, slot_to_et, sweep,
)

DATA = ROOT / "data"
REPORTS = ROOT / "reports"
MIN_LEN, MAX_LEN = 2, 30
N_BOOT = 20000

CANDIDATES = {
    "ES": [("09:42", 7), ("09:28", 2), ("09:46", 3), ("09:30", 15),
           ("09:30", 5), ("09:30", 30), ("03:00", 15), ("18:00", 15)],
    "NQ": [("09:28", 2), ("09:24", 6), ("09:26", 2), ("09:30", 15),
           ("09:30", 5), ("09:30", 30), ("03:00", 15), ("18:00", 15)],
}


def et_to_slot(label):
    h, m = (int(x) for x in label.split(":"))
    return ((h * 60 + m) - 18 * 60) % 1440


def period_bounds(dates, n_periods=4):
    """Split the history into n_periods equal-length calendar spans."""
    d = pd.DatetimeIndex(dates)
    t0, t1 = d[0], d[-1]
    edges = pd.date_range(t0, t1, periods=n_periods + 1)
    out = []
    for k in range(n_periods):
        lo, hi = edges[k], edges[k + 1]
        m = (d >= lo) & (d < hi) if k < n_periods - 1 else (d >= lo) & (d <= hi)
        out.append((f"{lo.date()}..{hi.date()}", np.where(m)[0]))
    return out


def main():
    REPORTS.mkdir(exist_ok=True)
    rng = np.random.default_rng(2024)

    for root in (sys.argv[1:] or ["ES", "NQ"]):
        print(f"\n{'=' * 78}\n{root} -- validation\n{'=' * 78}")
        df = pd.read_parquet(DATA / f"{root}_1m.parquet")
        h, l, c, fv, nv, dates = build_session_grid(df)
        grids = (h, l, c, fv, nv)

        full = results_frame(sweep(*grids, MIN_LEN, MAX_LEN), MIN_LEN)
        best = full.nlargest(1, "mean_pts").iloc[0]
        print(f"full-sample winner: {best['window_et']} "
              f"({best['length_min']}m)  {best['mean_pts']:.2f} pts")

        # ---- 1. per-period argmax -------------------------------------
        print("\n1) INDEPENDENT 12-MONTH PERIODS -- where does the winner land?")
        rows = []
        for label, idx in period_bounds(dates):
            a = sweep(h[idx], l[idx], c[idx], fv[idx], nv[idx], MIN_LEN, MAX_LEN)
            r = results_frame(a, MIN_LEN)
            top = r.nlargest(1, "mean_pts").iloc[0]
            r = r.sort_values("mean_pts", ascending=False).reset_index(drop=True)
            m = ((r["start_slot"] == best["start_slot"]) &
                 (r["length_min"] == best["length_min"]))
            rank = int(r.index[m][0]) + 1 if m.any() else -1
            pct = 100.0 * rank / len(r)
            rows.append({"period": label, "period_best": top["window_et"],
                         "len": int(top["length_min"]),
                         "best_pts": top["mean_pts"],
                         "fullwinner_rank": rank,
                         "fullwinner_pctile": 100 - pct})
            print(f"   {label}  best={top['window_et']:>13s} ({int(top['length_min']):2d}m) "
                  f"{top['mean_pts']:7.2f} pts   |  full-sample winner ranked "
                  f"{rank:5d}/{len(r)} (top {pct:.2f}%)")
        pd.DataFrame(rows).to_csv(REPORTS / f"orb_periods_{root}.csv", index=False)

        # ---- 2. paired bootstrap --------------------------------------
        cands = CANDIDATES[root]
        combos = [(et_to_slot(a), L) for a, L in cands]
        labels = [f"{a}+{L}m" for a, L in cands]
        runs = per_session_runs(*grids, combos)

        print("\n2) PAIRED BOOTSTRAP vs the full-sample winner "
              f"({labels[0]}), same sessions:")
        base = runs[0]
        print(f"   {'window':<12s} {'mean':>8s} {'diff':>8s} "
              f"{'95% CI of diff':>20s}  {'n pairs':>8s}")
        for i, lab in enumerate(labels):
            v = runs[i]
            ok = ~np.isnan(v) & ~np.isnan(base)
            d = (v - base)[ok]
            idx = rng.integers(0, len(d), size=(N_BOOT, len(d)))
            bs = d[idx].mean(axis=1)
            lo, hi = np.percentile(bs, [2.5, 97.5])
            star = "" if (lo <= 0 <= hi) else "  <-- significant"
            print(f"   {lab:<12s} {np.nanmean(v):8.2f} {d.mean():8.2f} "
                  f"  [{lo:7.2f}, {hi:7.2f}] {ok.sum():8d}{star}")

        # ---- 3. leaderboard concentration ------------------------------
        top100 = full.nlargest(100, "mean_pts")
        hours = pd.Series([int(x.split(":")[0]) for x in top100["start_et"]])
        print("\n3) WHERE THE TOP 100 WINDOWS LIVE (start hour, ET):")
        vc = hours.value_counts().sort_index()
        for hr, n in vc.items():
            print(f"   {hr:02d}:00 ET  {'#' * n} {n}")
        in_open = ((top100["start_slot"] >= et_to_slot("09:00")) &
                   (top100["start_slot"] <= et_to_slot("10:30"))).mean()
        print(f"   -> {in_open:.0%} of the top 100 start between 09:00 and 10:30 ET")
        print(f"   -> top-100 length range: {top100['length_min'].min()}"
              f"-{top100['length_min'].max()} min "
              f"(median {int(top100['length_min'].median())})")


if __name__ == "__main__":
    main()
