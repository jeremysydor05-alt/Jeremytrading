#!/usr/bin/env python3
"""After a range break, how many candles run in the break direction?

Two definitions, because they are NOT the same thing and a backtest
built on one will not match intuition formed from the other:

  A  "continuation"  consecutive candles whose CLOSE moves further in the
                     break direction (close[t] > close[t-1] for a long)
  B  "same-colour"   consecutive candles that are themselves green/red
                     (close[t] > open[t] for a long) — what most people
                     mean when they say "candles in a row"

Counted from the first candle after the break candle. Reported as mean,
median, and the share of breaks reaching 3+ and 5+ in a row, in-sample
(2019-2023) and out-of-sample (2024-2026).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR

IS_END = pd.Timestamp("2024-01-01")
SESSION_OPEN, FLAT = 8 * 60 + 30, 14 * 60 + 55
STARTS = np.arange(SESSION_OPEN, 11 * 60 + 1)
LENGTHS = np.arange(5, 31)
WIN = 60
BIG = 10 ** 6


def load(root):
    cont = pd.read_parquet(DATA_DIR / f"{root}_1m_cont.parquet")
    minutes = np.arange(SESSION_OPEN, FLAT + 1)
    mi = {m: k for k, m in enumerate(minutes)}
    days = sorted(cont["day"].unique())
    n, M = len(days), len(minutes)
    A = {k: np.full((n, M), np.nan) for k in "OHLC"}
    for r, (_, g) in enumerate(cont.groupby("day", sort=True)):
        m = g["minute"].to_numpy()
        keep = (m >= SESSION_OPEN) & (m <= FLAT)
        if keep.sum() < 200:
            continue
        cols = np.array([mi[x] for x in m[keep]])
        for k, name in zip("OHLC", ("open", "high", "low", "close")):
            A[k][r, cols] = g[name].to_numpy(float)[keep]
    good = np.isfinite(A["C"]).mean(axis=1) > 0.9
    for k in A:
        A[k] = A[k][good]
        idx = np.where(np.isfinite(A[k]), np.arange(A[k].shape[1]), 0)
        np.maximum.accumulate(idx, axis=1, out=idx)
        A[k][:] = np.take_along_axis(A[k], idx, axis=1)
    dates = pd.to_datetime([days[i] for i in np.flatnonzero(good)])
    return A, dates


def lead_run(flags):
    """Length of the leading True streak in each row."""
    allt = flags.all(axis=1)
    return np.where(allt, flags.shape[1], np.argmin(flags, axis=1))


def cell(A, mask, a_off, Ln):
    O, H, L, C = (A[k][mask] for k in "OHLC")
    M = C.shape[1]
    s, e = a_off, a_off + Ln
    if e + WIN >= M:
        return None
    orh, orl = H[:, s:e].max(1), L[:, s:e].min(1)
    seg = C[:, e:]
    up, dn = seg > orh[:, None], seg < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    hit = (off < BIG) & (d != 0)
    if hit.sum() < 60:
        return None
    e_idx = np.clip(e + off, 0, M - 1)
    idx = np.clip(e_idx[:, None] + np.arange(WIN + 1)[None, :], 0, M - 1)
    Cp = np.take_along_axis(C, idx, axis=1)
    Op = np.take_along_axis(O, idx, axis=1)

    runA = lead_run(d[:, None] * np.diff(Cp, axis=1) > 0)
    runB = lead_run(d[:, None] * (Cp[:, 1:] - Op[:, 1:]) > 0)
    h = hit
    return dict(n=int(h.sum()),
                A_mean=float(runA[h].mean()), A_med=float(np.median(runA[h])),
                A_3=float((runA[h] >= 3).mean()), A_5=float((runA[h] >= 5).mean()),
                B_mean=float(runB[h].mean()), B_med=float(np.median(runB[h])),
                B_3=float((runB[h] >= 3).mean()), B_5=float((runB[h] >= 5).mean()),
                brk=float(np.median(e_idx[h]) + SESSION_OPEN))


def main():
    for micro, root in (("MNQ", "NQ"), ("MES", "ES")):
        A, dates = load(root)
        is_m = np.asarray(dates < IS_END)
        rows = []
        for a in STARTS:
            for Ln in LENGTHS:
                r = cell(A, is_m, a - SESSION_OPEN, Ln)
                if r is None:
                    continue
                o = cell(A, ~is_m, a - SESSION_OPEN, Ln)
                rows.append(dict(start=int(a), length=int(Ln), **r,
                                 **({f"o_{k}": v for k, v in o.items()}
                                    if o else {})))
        df = pd.DataFrame(rows)
        df["hour"] = (df["brk"] // 60).astype(int)

        print(f"\n{'='*76}\n{micro} — candles in a row after the break "
              f"({len(df):,} intervals)\n{'='*76}")

        print("\n  BY RANGE LENGTH (averaged over all start minutes)")
        print(f"  {'len':>4s} | {'A: continuation':^30s} | {'B: same-colour':^30s}")
        print(f"  {'':>4s} | {'mean':>6s} {'med':>4s} {'3+%':>6s} {'5+%':>6s}"
              f" {'OOSmean':>6s} | {'mean':>6s} {'med':>4s} {'3+%':>6s} {'5+%':>6s}"
              f" {'OOSmean':>6s}")
        for Ln, sub in df.groupby("length"):
            if Ln % 5:
                continue
            print(f"  {Ln:4d} | {sub['A_mean'].mean():6.2f} {sub['A_med'].mean():4.1f}"
                  f" {100*sub['A_3'].mean():5.1f}% {100*sub['A_5'].mean():5.1f}%"
                  f" {sub['o_A_mean'].mean():6.2f} |"
                  f" {sub['B_mean'].mean():6.2f} {sub['B_med'].mean():4.1f}"
                  f" {100*sub['B_3'].mean():5.1f}% {100*sub['B_5'].mean():5.1f}%"
                  f" {sub['o_B_mean'].mean():6.2f}")

        print("\n  BY HOUR OF THE BREAK (averaged over all ranges)")
        print(f"  {'hour':>6s} | {'A mean':>7s} {'A 3+%':>7s} {'A OOS':>7s} |"
              f" {'B mean':>7s} {'B 3+%':>7s} {'B OOS':>7s}")
        for hr, sub in df.groupby("hour"):
            print(f"  {hr:3d}:00 | {sub['A_mean'].mean():7.2f}"
                  f" {100*sub['A_3'].mean():6.1f}% {sub['o_A_mean'].mean():7.2f} |"
                  f" {sub['B_mean'].mean():7.2f} {100*sub['B_3'].mean():6.1f}%"
                  f" {sub['o_B_mean'].mean():7.2f}")

        for lab, key in (("A: continuation", "A_mean"), ("B: same-colour", "B_mean")):
            print(f"\n  LONGEST AVERAGE RUN — top 8 intervals, {lab}")
            print(f"  {'interval':>16s} {'n':>5s} {'mean':>6s} {'med':>4s}"
                  f" {'3+%':>7s} {'5+%':>7s} | {'OOS mean':>9s}")
            for _, r in df.nlargest(8, key).iterrows():
                hh, mm = int(r["start"]) // 60, int(r["start"]) % 60
                p = "A" if key == "A_mean" else "B"
                print(f"  {hh:02d}:{mm:02d}+{int(r['length']):02d}min {int(r['n']):5d}"
                      f" {r[f'{p}_mean']:6.2f} {r[f'{p}_med']:4.0f}"
                      f" {100*r[f'{p}_3']:6.1f}% {100*r[f'{p}_5']:6.1f}%"
                      f" | {r.get(f'o_{p}_mean', float('nan')):9.2f}")


if __name__ == "__main__":
    main()
