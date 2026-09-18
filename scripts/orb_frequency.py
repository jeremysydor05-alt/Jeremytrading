#!/usr/bin/env python3
"""ES: which opening-range window produces the most breakouts AND long runs?

    PYTHONPATH=. python scripts/orb_frequency.py

Every start minute of the CME session x every range length from 2 to 15
minutes (19,201 windows), scored on how often the window actually hands
you a large move rather than on its average alone.

Why the average alone is not enough: an average is a blend, and a window
can post a good one on the back of a handful of outliers. A count of
qualifying days is what "most breakouts + long runs" actually asks for.

Two things measured that the plain sweep does not separate:

* **Breakouts on a clock.** With no time limit essentially every window
  breaks out eventually -- 77% of them on 100% of sessions -- so breakout
  *count* cannot rank anything. Requiring the break within 30 minutes of
  the range closing turns it back into a real variable.
* **Long-run frequency.** Days per year on which the run reached 5, 10 or
  20 points. This is the headline: it rewards firing often and running
  far in one number, without letting either hide the other.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from propquant.orb_sweep import (  # noqa: E402
    SLOTS, build_session_grid, per_session_runs, per_session_timing, slot_to_et,
)

DATA = ROOT / "data"
REPORTS = ROOT / "reports"
MIN_LEN, MAX_LEN = 2, 15
BO_CLOCK = 30                      # minutes allowed for the break to happen
THRESHOLDS = [5, 10, 20]
CHUNK = 2000                       # combos per pass, to bound memory


def main():
    REPORTS.mkdir(exist_ok=True)
    df = pd.read_parquet(DATA / "ES_1m.parquet")
    h, l, c, fv, nv, dates = build_session_grid(df)
    n_sess = len(dates)
    years = n_sess / 252.0
    print(f"ES: {n_sess} sessions  {pd.Timestamp(dates[0]).date()} -> "
          f"{pd.Timestamp(dates[-1]).date()}  (~{years:.2f} trading years)\n")

    # n_setup per window comes from the already-verified sweep
    base = pd.read_parquet(DATA / "orb_sweep_ES.parquet")
    base = base[(base.length_min >= MIN_LEN) & (base.length_min <= MAX_LEN)]
    setup = {(int(s), int(L)): int(n) for s, L, n
             in zip(base.start_slot, base.length_min, base.n_setup)}

    combos = [(s, L) for L in range(MIN_LEN, MAX_LEN + 1)
              for s in range(SLOTS) if (s, L) in setup]
    print(f"scoring {len(combos):,} windows in chunks of {CHUNK} ...", flush=True)

    rows = []
    for off in range(0, len(combos), CHUNK):
        part = combos[off:off + CHUNK]
        runs = per_session_runs(h, l, c, fv, nv, part)
        bo, end, cens = per_session_timing(h, l, c, fv, nv, part)
        for i, (s, L) in enumerate(part):
            n = setup[(s, L)]
            if n == 0:
                continue
            v = runs[i]
            ok = ~np.isnan(v)
            got = v[ok]
            ttb = (bo[i][ok] - (s + L))            # minutes from range close to break
            rec = {"start_slot": s, "length_min": L, "n_setup": n,
                   "n_bo": int(ok.sum()),
                   "bo_rate": ok.sum() / n,
                   "bo_rate_30m": int((ttb <= BO_CLOCK).sum()) / n,
                   "mean_pts": float(got.mean()) if len(got) else np.nan,
                   "median_pts": float(np.median(got)) if len(got) else np.nan,
                   # expected points per session: no-breakout days count as zero
                   "exp_pts_per_session": float(got.sum()) / n}
            for t in THRESHOLDS:
                k = int((got >= t).sum())
                rec[f"days_ge{t}"] = k
                rec[f"peryear_ge{t}"] = k / years
            rows.append(rec)
        print(f"  {min(off+CHUNK, len(combos)):,}/{len(combos):,}", flush=True)

    r = pd.DataFrame(rows)
    r["start_et"] = [slot_to_et(s) for s in r.start_slot]
    r["window_et"] = [f"{slot_to_et(a)}-{slot_to_et(a + b)}"
                      for a, b in zip(r.start_slot, r.length_min)]
    r["end_slot"] = r.start_slot + r.length_min
    r["end_et"] = [slot_to_et(s % SLOTS) for s in r.end_slot]
    r.to_parquet(DATA / "orb_freq_ES.parquet")

    cols = ["window_et", "length_min", "peryear_ge10", "peryear_ge20",
            "peryear_ge5", "exp_pts_per_session", "mean_pts", "median_pts",
            "bo_rate_30m"]
    print("\n" + "=" * 78)
    print("TOP 20 BY DAYS PER YEAR WITH A RUN >= 10 POINTS")
    print("=" * 78)
    print(r.nlargest(20, "peryear_ge10")[cols].to_string(index=False,
          float_format=lambda x: f"{x:.2f}"))

    print("\nTOP 15 BY DAYS PER YEAR WITH A RUN >= 20 POINTS")
    print(r.nlargest(15, "peryear_ge20")[cols].to_string(index=False,
          float_format=lambda x: f"{x:.2f}"))

    print("\nTOP 15 BY EXPECTED POINTS PER SESSION (breakout rate x avg run)")
    print(r.nlargest(15, "exp_pts_per_session")[cols].to_string(index=False,
          float_format=lambda x: f"{x:.2f}"))

    print("\nTOP 15 BY BREAKOUT RATE WITHIN 30 MIN OF THE RANGE CLOSING")
    print(r.nlargest(15, "bo_rate_30m")[cols].to_string(index=False,
          float_format=lambda x: f"{x:.2f}"))

    # how much does each factor separate the windows?
    print("\n" + "=" * 78)
    print("WHAT DRIVES IT (share of weighted variance explained)")
    print("=" * 78)
    for metric in ["peryear_ge10", "exp_pts_per_session", "bo_rate_30m"]:
        v, w = r[metric].to_numpy(), r["n_setup"].to_numpy()
        gm = np.average(v, weights=w)
        den = (w * (v - gm) ** 2).sum()
        out = []
        for key in ["end_slot", "start_slot", "length_min"]:
            num = 0.0
            for _, idx in r.groupby(key).indices.items():
                ww = w[idx]
                num += ww.sum() * (np.average(v[idx], weights=ww) - gm) ** 2
            out.append(f"{key.replace('_slot','').replace('_min',''):>6s} {num/den:6.1%}")
        print(f"  {metric:<22s}  " + "   ".join(out))

    # per-length view: does length matter for FREQUENCY?
    print("\nBY RANGE LENGTH (best window of each length, by days/yr >= 10 pts)")
    best = r.loc[r.groupby("length_min")["peryear_ge10"].idxmax()]
    print(best[cols].to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    for name, col in [("freq10", "peryear_ge10"), ("exp", "exp_pts_per_session")]:
        r.nlargest(500, col).to_csv(REPORTS / f"orb_freq_ES_top500_{name}.csv",
                                    index=False)
    print(f"\nwrote tables to {REPORTS}")


if __name__ == "__main__":
    main()
