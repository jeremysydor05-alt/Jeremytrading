#!/usr/bin/env python3
"""Run the exhaustive ORB window sweep and write the result tables.

    PYTHONPATH=. python scripts/run_orb_sweep.py [ES NQ ...]

Sweeps every opening-range window on the CME session -- all 1380 start
minutes x every length from 2 to 30 minutes -- over ~4 years of 1-minute
bars, and measures the run after the first candle closes outside the
range (max favourable excursion until price closes back inside).

Because the sweep produces ~40,000 estimates per instrument, the single
best one is the maximum of 40,000 noisy numbers and is guaranteed to be
optimistically biased. This script therefore also produces:

* a split-sample table (first half of the history vs second half), so the
  winner can be checked out-of-sample rather than just admired in-sample;
* a locally-smoothed ranking (average over neighbouring start minutes and
  lengths), which is far more stable than the raw argmax;
* per-year means and a session-level bootstrap CI for the leading windows;
* the marginal structure by start minute and by range length, which is
  the part of the answer that is actually reliable.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from propquant.orb_sweep import (  # noqa: E402
    SLOTS, build_session_grid, per_session_runs, results_frame, slot_to_et,
    spearman, sweep,
)

DATA = ROOT / "data"
REPORTS = ROOT / "reports"
MIN_LEN, MAX_LEN = 2, 30
SMOOTH_START, SMOOTH_LEN = 2, 2      # +/- minutes for the smoothed ranking
N_BOOT = 2000

# windows traders actually use, for comparison against the sweep winner
REFERENCE = [("09:30", 5), ("09:30", 15), ("09:30", 30), ("09:30", 2),
             ("08:30", 15), ("18:00", 15), ("03:00", 15), ("09:45", 15)]


def et_to_slot(label):
    h, m = (int(x) for x in label.split(":"))
    return ((h * 60 + m) - 18 * 60) % 1440


def smoothed_mean_pts(acc):
    """Neighbourhood-averaged mean run, as a [n_lens, SLOTS] grid.

    Pools the raw sums over a (2*SMOOTH_LEN+1) x (2*SMOOTH_START+1) block
    of (length, start) before dividing, so a lucky single window cannot
    win on its own -- its neighbours have to agree.
    """
    from numpy.lib.stride_tricks import sliding_window_view

    sums, cnts = acc[2], acc[1]
    pad = ((SMOOTH_LEN, SMOOTH_LEN), (SMOOTH_START, SMOOTH_START))
    ps = np.pad(sums, pad, mode="constant")
    pc = np.pad(cnts, pad, mode="constant")
    kl, ks = 2 * SMOOTH_LEN + 1, 2 * SMOOTH_START + 1
    ws = sliding_window_view(ps, (kl, ks)).sum(axis=(-1, -2))
    wc = sliding_window_view(pc, (kl, ks)).sum(axis=(-1, -2))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(wc > 0, ws / np.where(wc > 0, wc, 1), np.nan), wc


def _wavg(g, col, w):
    return np.average(g[col], weights=g[w])


def marginals(df):
    """Average run by start minute (over all lengths) and by length."""
    def agg(g):
        return pd.Series({
            "mean_pts": _wavg(g, "mean_pts", "n_bo"),
            "mean_r": _wavg(g, "mean_r", "n_bo"),
            "mean_pct": _wavg(g, "mean_pct", "n_bo"),
            "mean_range_pts": _wavg(g, "mean_range_pts", "n_setup"),
            "n_bo": g["n_bo"].sum(),
        })

    by_start = df.groupby("start_slot").apply(agg, include_groups=False).reset_index()
    by_start["start_et"] = [slot_to_et(s) for s in by_start["start_slot"]]
    by_len = df.groupby("length_min").apply(agg, include_groups=False).reset_index()
    return by_start, by_len


def detail_table(grids, dates, combos, labels, rng):
    """Per-year means and a session bootstrap CI for specific combos."""
    runs = per_session_runs(*grids, combos)
    years = pd.DatetimeIndex(dates).year.to_numpy()
    uy = np.unique(years)

    rows = []
    for i, (lab, (s, L)) in enumerate(zip(labels, combos)):
        v = runs[i]
        ok = ~np.isnan(v)
        vv = v[ok]
        row = {"window": lab, "length_min": L, "n_bo": int(ok.sum()),
               "mean_pts": vv.mean() if len(vv) else np.nan,
               "median_pts": np.median(vv) if len(vv) else np.nan,
               "p90_pts": np.percentile(vv, 90) if len(vv) else np.nan}
        if len(vv) > 1:
            idx = rng.integers(0, len(vv), size=(N_BOOT, len(vv)))
            bs = vv[idx].mean(axis=1)
            row["ci_lo"], row["ci_hi"] = np.percentile(bs, [2.5, 97.5])
        else:
            row["ci_lo"] = row["ci_hi"] = np.nan
        for y in uy:
            m = ok & (years == y)
            row[f"y{y}"] = v[m].mean() if m.any() else np.nan
        rows.append(row)
    return pd.DataFrame(rows)


def run_instrument(root, rng):
    print(f"\n{'=' * 78}\n{root}\n{'=' * 78}")
    df = pd.read_parquet(DATA / f"{root}_1m.parquet")
    h, l, c, fv, nv, dates = build_session_grid(df)
    grids = (h, l, c, fv, nv)
    n = len(dates)
    print(f"sessions: {n}   {pd.Timestamp(dates[0]).date()} -> {pd.Timestamp(dates[-1]).date()}")

    acc = sweep(*grids, MIN_LEN, MAX_LEN)
    res = results_frame(acc, MIN_LEN)
    res.insert(0, "root", root)
    res["mins_left_in_session"] = SLOTS - (res["start_slot"] + res["length_min"])

    sm, sm_n = smoothed_mean_pts(acc)
    li, si = np.meshgrid(np.arange(sm.shape[0]), np.arange(SLOTS), indexing="ij")
    res = res.merge(pd.DataFrame({"length_min": (li + MIN_LEN).ravel(),
                                  "start_slot": si.ravel(),
                                  "smooth_mean_pts": sm.ravel()}),
                    on=["start_slot", "length_min"], how="left")

    # split-sample: first half vs second half of the history
    mid = n // 2
    ra = results_frame(sweep(h[:mid], l[:mid], c[:mid], fv[:mid], nv[:mid],
                             MIN_LEN, MAX_LEN), MIN_LEN)
    rb = results_frame(sweep(h[mid:], l[mid:], c[mid:], fv[mid:], nv[mid:],
                             MIN_LEN, MAX_LEN), MIN_LEN)
    cols = ["start_slot", "length_min", "mean_pts", "mean_r", "n_bo"]
    split = ra[cols].merge(rb[cols], on=["start_slot", "length_min"],
                           suffixes=("_h1", "_h2"))
    split["start_et"] = [slot_to_et(s) for s in split["start_slot"]]
    split_date = str(pd.Timestamp(dates[mid]).date())

    by_start, by_len = marginals(res)

    # ---------------- reporting ----------------
    print(f"\ncombos evaluated: {len(res):,}   "
          f"mean_pts {res['mean_pts'].min():.2f} .. {res['mean_pts'].max():.2f}")
    print(f"breakout rate: min {res['bo_rate'].min():.3f}  "
          f"median {res['bo_rate'].median():.3f}")

    show = ["window_et", "length_min", "n_bo", "mean_pts", "se_pts",
            "mean_pct", "mean_r", "mean_range_pts", "mean_run_bars", "eod_share"]
    print("\nTOP 15 by raw mean run (points):")
    print(res.nlargest(15, "mean_pts")[show].to_string(index=False))

    print("\nTOP 15 by neighbourhood-smoothed mean run (points):")
    print(res.nlargest(15, "smooth_mean_pts")[
        ["window_et", "length_min", "mean_pts", "smooth_mean_pts", "mean_r",
         "mean_range_pts"]].to_string(index=False))

    print("\nTOP 10 by mean run in R (run / range width):")
    print(res.nlargest(10, "mean_r")[show].to_string(index=False))

    print("\nTOP 10 by mean run in % of price:")
    print(res.nlargest(10, "mean_pct")[show].to_string(index=False))

    # out-of-sample honesty check
    r = spearman(split["mean_pts_h1"], split["mean_pts_h2"])
    k = max(1, len(split) // 100)
    top1 = split.nlargest(k, "mean_pts_h1")
    print(f"\nSPLIT-SAMPLE (halves split at {split_date}):")
    print(f"  spearman rank corr of mean_pts across halves : {r:.3f}")
    print(f"  h1 mean of the top 1% chosen in h1           : {top1['mean_pts_h1'].mean():.2f}")
    print(f"  h2 mean of that same top 1%                  : {top1['mean_pts_h2'].mean():.2f}")
    print(f"  h2 mean of all combos                        : {split['mean_pts_h2'].mean():.2f}")
    print(f"  -> shrinkage from picking in-sample          : "
          f"{top1['mean_pts_h1'].mean() - top1['mean_pts_h2'].mean():+.2f} pts")

    # per-year + bootstrap for the leaders and the reference windows
    top = res.nlargest(8, "mean_pts")
    smtop = res.nlargest(4, "smooth_mean_pts")
    combos, labels = [], []
    seen = set()
    for _, row in pd.concat([top, smtop]).iterrows():
        key = (int(row["start_slot"]), int(row["length_min"]))
        if key not in seen:
            seen.add(key)
            combos.append(key)
            labels.append(row["window_et"])
    for lab, L in REFERENCE:
        key = (et_to_slot(lab), L)
        if key not in seen:
            seen.add(key)
            combos.append(key)
            labels.append(f"{lab} +{L}m (ref)")
    det = detail_table(grids, dates, combos, labels, rng)
    print("\nLEADERS AND REFERENCE WINDOWS -- per-year mean run (points), "
          "with a session bootstrap 95% CI on the full-sample mean:")
    print(det.to_string(index=False, float_format=lambda x: f"{x:.2f}"))

    print("\nBEST 10 start minutes (averaged over all 29 lengths):")
    bs = by_start.sort_values("mean_pts", ascending=False)
    cols2 = ["start_et", "mean_pts", "mean_r", "mean_range_pts"]
    print(bs.head(10)[cols2].to_string(index=False))
    print("WORST 5:")
    print(bs.tail(5)[cols2].to_string(index=False))

    print("\nBY RANGE LENGTH (averaged over all 1380 start minutes):")
    print(by_len.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    print("\nMEAN RUN (pts) BY ET HOUR, averaged over all lengths:")
    bs2 = by_start.copy()
    bs2["hour"] = [int(x.split(":")[0]) for x in bs2["start_et"]]
    hourly = bs2.groupby("hour").apply(
        lambda g: pd.Series({"mean_pts": _wavg(g, "mean_pts", "n_bo"),
                             "mean_r": _wavg(g, "mean_r", "n_bo"),
                             "mean_range_pts": g["mean_range_pts"].mean()}),
        include_groups=False).reset_index()
    print(hourly.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    return res, split, by_start, by_len, det, hourly


def main():
    REPORTS.mkdir(exist_ok=True)
    rng = np.random.default_rng(12345)
    for root in (sys.argv[1:] or ["ES", "NQ"]):
        res, split, by_start, by_len, det, hourly = run_instrument(root, rng)
        res.to_parquet(DATA / f"orb_sweep_{root}.parquet")
        split.to_parquet(DATA / f"orb_split_{root}.parquet")
        by_start.to_csv(REPORTS / f"orb_by_start_{root}.csv", index=False)
        by_len.to_csv(REPORTS / f"orb_by_length_{root}.csv", index=False)
        hourly.to_csv(REPORTS / f"orb_by_hour_{root}.csv", index=False)
        det.to_csv(REPORTS / f"orb_leaders_{root}.csv", index=False)
        res.nlargest(1000, "mean_pts").to_csv(
            REPORTS / f"orb_top1000_{root}.csv", index=False)
    print(f"\nwrote tables to {REPORTS} and {DATA}")


if __name__ == "__main__":
    main()
