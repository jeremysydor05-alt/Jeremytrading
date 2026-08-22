#!/usr/bin/env python3
"""How long does an ES opening-range breakout run before price closes back
inside the range?

    PYTHONPATH=. python scripts/orb_return_time.py

The sweep already accumulates a mean duration, but that mean is
**right-censored**: runs that never re-enter the range are truncated at the
session close, and on the leading windows that is ~10% of sessions. Their
recorded duration is a lower bound, not an observation. This script
therefore reports, for each window:

* the share of sessions that never return at all (you would be closed out
  at the bell instead);
* the median of the observed returns, and a Kaplan-Meier median that uses
  the censored sessions for what they do tell us;
* the mean, flagged for what it is -- an "exit at the close" average that
  the long tail dominates;
* the wall-clock time the return actually lands on.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from propquant.orb_sweep import (  # noqa: E402
    SLOTS, build_session_grid, km_median, per_session_timing, slot_to_et,
)

DATA = ROOT / "data"
REPORTS = ROOT / "reports"
ROOT_SYM = "ES"

# the leading band from the sweep, plus the windows traders actually use
WINDOWS = [("09:42", 7), ("09:46", 3), ("09:43", 6), ("09:28", 2), ("09:49", 6),
           ("09:30", 5), ("09:30", 15), ("09:30", 30),
           ("08:30", 15), ("03:00", 15), ("18:00", 15)]

BUCKETS = [(0, 1, "1 min"), (2, 5, "2-5 min"), (6, 15, "6-15 min"),
           (16, 30, "16-30 min"), (31, 60, "31-60 min"), (61, 120, "1-2 h"),
           (121, 240, "2-4 h"), (241, 10**9, "4 h+")]


def et_to_slot(label):
    h, m = (int(x) for x in label.split(":"))
    return ((h * 60 + m) - 18 * 60) % 1440


def med_slot(slots):
    """Median wall-clock slot -> 'HH:MM' ET."""
    return slot_to_et(int(np.median(slots))) if len(slots) else "—"


def still_out(dur, cens, runway, horizon):
    """Share still outside the range `horizon` minutes after the breakout.

    Restricted to sessions that actually had `horizon` minutes of session
    left, which is the whole point: a raw "never returned" rate is
    confounded with how much runway the window had. A 16:30 breakout has
    under half an hour before the close, so it looks like it never returns
    for purely mechanical reasons. Comparing a fixed horizon across the
    clock removes that.
    """
    elig = runway >= horizon
    if elig.sum() < 30:
        return float("nan")
    returned = (~cens) & (dur <= horizon)
    return 100.0 * (1.0 - returned[elig].mean())


def main():
    REPORTS.mkdir(exist_ok=True)
    df = pd.read_parquet(DATA / f"{ROOT_SYM}_1m.parquet")
    h, l, c, fv, nv, dates = build_session_grid(df)
    print(f"{ROOT_SYM}: {len(dates)} sessions  "
          f"{pd.Timestamp(dates[0]).date()} -> {pd.Timestamp(dates[-1]).date()}\n")

    combos = [(et_to_slot(a), L) for a, L in WINDOWS]
    bo, end, cens = per_session_timing(h, l, c, fv, nv, combos)

    rows = []
    for i, (a, L) in enumerate(WINDOWS):
        ok = bo[i] >= 0
        dur = (end[i] - bo[i])[ok].astype(float)
        cn = cens[i][ok].astype(bool)
        obs = dur[~cn]
        runway = ((nv[ok] - 1) - bo[i][ok]).astype(float)
        rows.append({
            "window": f"{a}+{L}m", "n": int(ok.sum()),
            "never_ret_%": 100.0 * cn.mean(),
            "median_obs": float(np.median(obs)),
            "km_median": km_median(dur, cn),
            "mean_all": float(dur.mean()),
            "p25": float(np.percentile(obs, 25)),
            "p75": float(np.percentile(obs, 75)),
            "p90": float(np.percentile(obs, 90)),
            "out@60m_%": still_out(dur, cn, runway, 60),
            "out@120m_%": still_out(dur, cn, runway, 120),
            "med_bo_et": med_slot(bo[i][ok]),
            "med_ret_et": med_slot(end[i][ok][~cn]),
        })
    tab = pd.DataFrame(rows)
    print("TIME FROM BREAKOUT TO THE CLOSE BACK INSIDE THE RANGE (minutes)")
    print("  median_obs = median of sessions that did return; km_median = "
          "censoring-aware;\n  mean_all = mean with non-returns capped at the "
          "session close.\n")
    print(tab.to_string(index=False, float_format=lambda x: f"{x:.1f}"))
    tab.to_csv(REPORTS / "orb_return_time_ES.csv", index=False)

    # ---- distribution for the winning window -----------------------------
    i = 0
    ok = bo[i] >= 0
    dur = (end[i] - bo[i])[ok]
    cn = cens[i][ok].astype(bool)
    print(f"\nDISTRIBUTION for {WINDOWS[i][0]}+{WINDOWS[i][1]}m "
          f"({int(ok.sum())} sessions with a breakout):")
    tot = int(ok.sum())
    for lo, hi, lab in BUCKETS:
        k = int(((dur >= lo) & (dur <= hi) & ~cn).sum())
        print(f"  returns within {lab:<9s} {k:5d}  {100.0*k/tot:5.1f}%  "
              f"{'#' * int(round(60.0*k/tot))}")
    k = int(cn.sum())
    print(f"  never returns{'':<12s}{k:5d}  {100.0*k/tot:5.1f}%  "
          f"{'#' * int(round(60.0*k/tot))}")
    cum = np.cumsum([int(((dur >= lo) & (dur <= hi) & ~cn).sum())
                     for lo, hi, _ in BUCKETS]) / tot
    print(f"\n  {100*cum[1]:.0f}% of breakouts are back inside within 5 minutes; "
          f"{100*cum[2]:.0f}% within 15; {100*cum[3]:.0f}% within 30.")

    # ---- does the return time depend on time of day? ---------------------
    print("\nRETURN TIME ACROSS THE CLOCK (7-minute range, every 30 min)")
    print("  out@60m / out@120m = still outside the range that long after the "
          "breakout,\n  among sessions that had that much session left "
          "(removes the end-of-day artefact).\n")
    grid = [(s, 7) for s in range(0, SLOTS - 8, 30)]
    gbo, gend, gcens = per_session_timing(h, l, c, fv, nv, grid)
    out = []
    for i, (s, L) in enumerate(grid):
        ok = gbo[i] >= 0
        if ok.sum() < 50:
            continue
        dur = (gend[i] - gbo[i])[ok].astype(float)
        cn = gcens[i][ok].astype(bool)
        runway = ((nv[ok] - 1) - gbo[i][ok]).astype(float)
        out.append({"starts": slot_to_et(s), "n": int(ok.sum()),
                    "never_%": 100.0 * cn.mean(),
                    "median_obs": float(np.median(dur[~cn])),
                    "km_median": km_median(dur, cn),
                    "out@60m_%": still_out(dur, cn, runway, 60),
                    "out@120m_%": still_out(dur, cn, runway, 120),
                    "mean_all": float(dur.mean())})
    gt = pd.DataFrame(out)
    print(gt.to_string(index=False, float_format=lambda x: f"{x:.1f}"))
    gt.to_csv(REPORTS / "orb_return_time_by_clock_ES.csv", index=False)
    print(f"\nwrote tables to {REPORTS}")


if __name__ == "__main__":
    main()
