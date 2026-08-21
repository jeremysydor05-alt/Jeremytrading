#!/usr/bin/env python3
"""After the first break of the opening range, how clean is the run?

This is a measurement question, not a strategy search: given a range
defined from `start` for `length` minutes, when price first closes beyond
it, what happens next?

Metrics per break (1-minute candles, 90-minute window after entry):
  run    consecutive candles closing in the break direction, immediately
         after entry — literally "the sequence of candles"
  MFE    furthest favourable travel, in ATR units
  MAE    furthest adverse travel, in ATR units
  hold   minutes before price closes back through the broken level
         (a high number means the break did not fail)
  clean  share of breaks reaching +0.5 ATR before -0.25 ATR

Reported three ways, because they answer different questions:
  1. marginal by RANGE LENGTH   (averaged over all start times)
  2. marginal by BREAK HOUR     (averaged over all ranges)
  3. the single best cells      — flagged, because the best of ~3,000
                                  cells is selected and will overstate
Everything is shown in-sample AND out-of-sample so drift is visible.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS

IS_END = pd.Timestamp("2024-01-01")
SESSION_OPEN, FLAT = 8 * 60 + 30, 14 * 60 + 55
STARTS = np.arange(SESSION_OPEN, 11 * 60 + 1, 1)
LENGTHS = np.arange(5, 31)
WIN = 90
BIG = 10 ** 6


def load_grid(root, inst):
    cont = pd.read_parquet(DATA_DIR / f"{root}_1m_cont.parquet")
    minutes = np.arange(SESSION_OPEN, FLAT + 1)
    mi = {m: k for k, m in enumerate(minutes)}
    days = sorted(cont["day"].unique())
    n, M = len(days), len(minutes)
    H = np.full((n, M), np.nan); L = np.full((n, M), np.nan)
    C = np.full((n, M), np.nan)
    for r, (_, g) in enumerate(cont.groupby("day", sort=True)):
        m = g["minute"].to_numpy()
        keep = (m >= SESSION_OPEN) & (m <= FLAT)
        if keep.sum() < 200:
            continue
        cols = np.array([mi[x] for x in m[keep]])
        H[r, cols] = g["high"].to_numpy(float)[keep]
        L[r, cols] = g["low"].to_numpy(float)[keep]
        C[r, cols] = g["close"].to_numpy(float)[keep]
    good = np.isfinite(C).mean(axis=1) > 0.9
    H, L, C = H[good], L[good], C[good]
    dates = pd.to_datetime([days[i] for i in np.flatnonzero(good)])
    for X in (H, L, C):
        idx = np.where(np.isfinite(X), np.arange(X.shape[1]), 0)
        np.maximum.accumulate(idx, axis=1, out=idx)
        X[:] = np.take_along_axis(X, idx, axis=1)
    atr = pd.Series(np.nanmax(H, axis=1) - np.nanmin(L, axis=1)) \
            .rolling(14).mean().shift(1).to_numpy()
    return H, L, C, atr, dates


def cell_stats(H, L, C, atr, mask, a_off, Ln):
    Cm, Hm, Lm, am = C[mask], H[mask], L[mask], atr[mask]
    ok_atr = np.isfinite(am) & (am > 0)
    M = Cm.shape[1]
    s, e = a_off, a_off + Ln
    if e + WIN >= M:
        return None
    orh = Hm[:, s:e].max(axis=1)
    orl = Lm[:, s:e].min(axis=1)
    seg = Cm[:, e:]
    up, dn = seg > orh[:, None], seg < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    hit = (off < BIG) & (d != 0) & ok_atr
    if hit.sum() < 60:
        return None

    e_idx = np.clip(e + off, 0, M - 1)
    idx = np.clip(e_idx[:, None] + np.arange(WIN + 1)[None, :], 0, M - 1)
    P = np.take_along_axis(Cm, idx, axis=1)
    p0 = P[:, 0]
    level = np.where(d > 0, orh, orl)

    rel = d[:, None] * (P - p0[:, None]) / am[:, None]
    mfe = np.nanmax(rel, axis=1)
    mae = np.nanmin(rel, axis=1)

    step = d[:, None] * np.diff(P, axis=1)
    cont = step > 0
    run = np.where(cont.all(1), WIN, np.argmin(cont, axis=1))

    back = d[:, None] * (P - level[:, None]) <= 0
    back[:, 0] = False
    hold = np.where(back.any(1), back.argmax(1), WIN)

    # first-touch race: +0.5 ATR before -0.25 ATR
    reach_up = rel >= 0.5
    reach_dn = rel <= -0.25
    t_up = np.where(reach_up.any(1), reach_up.argmax(1), BIG)
    t_dn = np.where(reach_dn.any(1), reach_dn.argmax(1), BIG)
    clean = (t_up < t_dn)

    # A raw "clean" rate confounds predictability with volatility: a break
    # into a fast hour simply has more chance of travelling far enough
    # inside the window. Condition on breaks that RESOLVED (touched one
    # barrier) and the volatility term cancels. Benchmarks for a driftless
    # random walk: 1/3 for the 0.5/0.25 race, 1/2 for the symmetric race.
    resolved = np.minimum(t_up, t_dn) < BIG
    su = rel >= 0.5
    sd = rel <= -0.5
    s_up = np.where(su.any(1), su.argmax(1), BIG)
    s_dn = np.where(sd.any(1), sd.argmax(1), BIG)
    sym_res = np.minimum(s_up, s_dn) < BIG
    sym_win = s_up < s_dn

    h = hit
    hr, hs = h & resolved, h & sym_res
    return dict(n=int(h.sum()), run=float(np.median(run[h])),
                run_mean=float(run[h].mean()),
                mfe=float(np.median(mfe[h])), mae=float(np.median(mae[h])),
                hold=float(np.median(hold[h])),
                clean=float(clean[h].mean()),
                resolved=float(resolved[h].mean()),
                cond=float(clean[hr].mean()) if hr.sum() >= 30 else np.nan,
                sym=float(sym_win[hs].mean()) if hs.sum() >= 30 else np.nan,
                brk_min=float(np.median(e_idx[h]) + SESSION_OPEN))


def main():
    markets = sys.argv[1:] or ["MNQ"]
    roots = {"MNQ": "NQ", "MES": "ES", "M2K": "RTY", "MYM": "YM"}
    for micro in markets:
        inst = INSTRUMENTS[micro]
        H, L, C, atr, dates = load_grid(roots[micro], inst)
        is_m = np.asarray(dates < IS_END)
        oos_m = ~is_m
        rows = []
        for a in STARTS:
            for Ln in LENGTHS:
                r_is = cell_stats(H, L, C, atr, is_m, a - SESSION_OPEN, Ln)
                if r_is is None:
                    continue
                r_oos = cell_stats(H, L, C, atr, oos_m, a - SESSION_OPEN, Ln)
                rows.append(dict(start=int(a), length=int(Ln),
                                 **{f"is_{k}": v for k, v in r_is.items()},
                                 **({f"oos_{k}": v for k, v in r_oos.items()}
                                    if r_oos else {})))
        df = pd.DataFrame(rows)
        df["hour"] = (df["is_brk_min"] // 60).astype(int)

        print(f"\n{'='*78}\n{micro}: break quality over {len(df):,} "
              f"(start, length) combinations\n{'='*78}")

        print("\n  BY RANGE LENGTH  (averaged over every start minute — robust)")
        print(f"  {'len':>4s} {'run':>6s} {'MFE':>6s} {'MAE':>6s} {'MFE/MAE':>8s}"
              f" {'hold':>6s} {'clean%':>7s} | {'OOS run':>8s} {'OOS clean%':>11s}")
        g = df.groupby("length")
        for Ln, sub in g:
            if Ln % 5 and Ln not in (7, 8, 12):
                continue
            ratio = sub["is_mfe"].mean() / abs(sub["is_mae"].mean())
            print(f"  {Ln:4d} {sub['is_run'].mean():6.2f} {sub['is_mfe'].mean():6.2f}"
                  f" {sub['is_mae'].mean():6.2f} {ratio:8.2f}"
                  f" {sub['is_hold'].mean():6.1f} {100*sub['is_clean'].mean():7.1f}"
                  f" | {sub['oos_run'].mean():8.2f}"
                  f" {100*sub['oos_clean'].mean():11.1f}")

        print("\n  BY HOUR THE BREAK HAPPENS  (averaged over all ranges — robust)")
        print(f"  {'hour CT':>8s} {'run':>5s} {'MFE':>5s} {'MFE/MAE':>8s}"
              f" {'raw clean%':>11s} {'resolved%':>10s}"
              f" | {'CONDITIONAL, vol-controlled':>28s}")
        print(f"  {'':>8s} {'':>5s} {'':>5s} {'':>8s} {'':>11s} {'':>10s}"
              f" | {'0.5/0.25 (rw 33.3%)':>21s} {'sym (rw 50%)':>13s}")
        for hr, sub in df.groupby("hour"):
            ratio = sub["is_mfe"].mean() / abs(sub["is_mae"].mean())
            print(f"  {hr:5d}:00 {sub['is_run'].mean():5.2f}"
                  f" {sub['is_mfe'].mean():5.2f} {ratio:8.2f}"
                  f" {100*sub['is_clean'].mean():11.1f}"
                  f" {100*sub['is_resolved'].mean():10.1f}"
                  f" | {100*sub['is_cond'].mean():21.1f}"
                  f" {100*sub['is_sym'].mean():13.1f}")

        print("\n  BY RANGE LENGTH, vol-controlled")
        print(f"  {'len':>4s} {'0.5/0.25 (rw 33.3%)':>21s} {'sym (rw 50%)':>13s}"
              f" | {'OOS sym':>9s}")
        for Ln, sub in df.groupby("length"):
            if Ln % 5 and Ln not in (7, 8):
                continue
            print(f"  {Ln:4d} {100*sub['is_cond'].mean():21.1f}"
                  f" {100*sub['is_sym'].mean():13.1f}"
                  f" | {100*sub['oos_sym'].mean():9.1f}")

        print("\n  SINGLE BEST CELLS by in-sample clean% "
              "(SELECTED — expect the OOS column to disappoint)")
        top = df.nlargest(8, "is_clean")
        print(f"  {'range':>16s} {'n':>5s} {'run':>5s} {'MFE':>5s} {'MFE/MAE':>8s}"
              f" {'clean%':>7s} | {'OOS clean%':>11s} {'drop':>7s}")
        for _, r in top.iterrows():
            hh, mm = int(r['start']) // 60, int(r['start']) % 60
            ratio = r["is_mfe"] / abs(r["is_mae"])
            drop = 100 * (r.get("oos_clean", np.nan) - r["is_clean"])
            print(f"  {hh:02d}:{mm:02d}+{int(r['length']):02d}min {int(r['is_n']):5d}"
                  f" {r['is_run']:5.2f} {r['is_mfe']:5.2f} {ratio:8.2f}"
                  f" {100*r['is_clean']:7.1f} | {100*r.get('oos_clean', np.nan):11.1f}"
                  f" {drop:+7.1f}")
        base = df["is_clean"].mean()
        print(f"\n  Baseline clean% across ALL cells: in-sample "
              f"{100*base:.1f}%, out-of-sample {100*df['oos_clean'].mean():.1f}%")


if __name__ == "__main__":
    main()
