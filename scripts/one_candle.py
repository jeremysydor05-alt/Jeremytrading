#!/usr/bin/env python3
"""The one-candle trade: break, take a single candle, get out.

Entry convention is the realistic one and matches the backtest engine:
the break is SIGNALLED by a candle closing beyond the range, and you are
filled at the NEXT candle's open. "1 candle" means you exit at that same
candle's close. Held-longer variants are shown beside it.

Reported per interval, in NQ index points (1 tick = 0.25 pts):
  gross    mean signed move captured, in the break direction
  net      gross minus round-trip cost (MNQ 1.35 pts, NQ 0.97 pts)
  win%     share of candles that closed in the break direction
  bigmax   mean size of the LARGEST single candle in the next 5 bars,
           i.e. how big "one long candle" actually gets
Everything shown in-sample (2019-23) and out-of-sample (2024-26).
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
BIG = 10 ** 6
TICK = 0.25
COST_MNQ = 1.35      # pts, round trip, incl. 1.5 ticks/side slippage
COST_NQ = 0.97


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
    return A, pd.to_datetime([days[i] for i in np.flatnonzero(good)])


def cell(A, mask, a_off, Ln):
    O, H, L, C = (A[k][mask] for k in "OHLC")
    M = C.shape[1]
    s, e = a_off, a_off + Ln
    if e + 10 >= M:
        return None
    orh, orl = H[:, s:e].max(1), L[:, s:e].min(1)
    seg = C[:, e:]
    up, dn = seg > orh[:, None], seg < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    hit = (off < BIG) & (d != 0) & (e + off + 6 < M)
    if hit.sum() < 60:
        return None

    sig = np.clip(e + off, 0, M - 2)          # candle that signalled
    ent = sig + 1                             # filled at ITS open
    fill = np.take_along_axis(O, ent[:, None], axis=1)[:, 0]

    out = dict(n=int(hit.sum()))
    for k in (1, 2, 3, 5):
        x = np.clip(sig + k, 0, M - 1)
        px = np.take_along_axis(C, x[:, None], axis=1)[:, 0]
        g = d * (px - fill)
        out[f"g{k}"] = float(g[hit].mean())
        out[f"w{k}"] = float((g[hit] > 0).mean())

    idx5 = np.clip(ent[:, None] + np.arange(5)[None, :], 0, M - 1)
    body = d[:, None] * (np.take_along_axis(C, idx5, axis=1)
                         - np.take_along_axis(O, idx5, axis=1))
    out["bigmax"] = float(np.nanmax(body, axis=1)[hit].mean())
    out["body1"] = float(body[:, 0][hit].mean())
    return out


def main():
    for micro, root, cost in (("MNQ", "NQ", COST_MNQ), ("MES", "ES", COST_MNQ)):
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

        print(f"\n{'='*78}\n{micro}: the one-candle trade after a break "
              f"({len(df):,} intervals)\n{'='*78}")
        print(f"  Round-trip cost charged: {cost:.2f} pts "
              f"({cost/TICK:.1f} ticks)")

        print(f"\n  BEST INTERVALS by 1-candle NET expectancy (in-sample)")
        df["net1"] = df["g1"] - cost
        print(f"  {'interval':>16s} {'n':>5s} {'gross':>7s} {'NET':>7s}"
              f" {'win%':>6s} {'1st body':>9s} {'best of 5':>10s}"
              f" | {'OOS gross':>9s} {'OOS NET':>8s}")
        for _, r in df.nlargest(10, "net1").iterrows():
            hh, mm = int(r["start"]) // 60, int(r["start"]) % 60
            og = r.get("o_g1", float("nan"))
            print(f"  {hh:02d}:{mm:02d}+{int(r['length']):02d}min {int(r['n']):5d}"
                  f" {r['g1']:7.2f} {r['net1']:7.2f} {100*r['w1']:5.1f}%"
                  f" {r['body1']:9.2f} {r['bigmax']:10.2f}"
                  f" | {og:9.2f} {og-cost:8.2f}")

        print(f"\n  HOW LONG IS 'ONE LONG CANDLE'? (mean pts, in-sample)")
        print(f"    first candle body        {df['body1'].mean():6.2f} pts"
              f"  ({df['body1'].mean()/TICK:5.1f} ticks)")
        print(f"    largest of the next 5    {df['bigmax'].mean():6.2f} pts"
              f"  ({df['bigmax'].mean()/TICK:5.1f} ticks)")
        print(f"    cost to trade it         {cost:6.2f} pts"
              f"  ({cost/TICK:5.1f} ticks)")

        print(f"\n  HOLD LENGTH, averaged over ALL {len(df):,} intervals")
        print(f"  {'hold':>6s} {'gross':>7s} {'NET':>7s} {'win%':>6s}"
              f" | {'OOS gross':>9s} {'OOS NET':>8s}")
        for k in (1, 2, 3, 5):
            g, w = df[f"g{k}"].mean(), df[f"w{k}"].mean()
            og = df[f"o_g{k}"].mean()
            print(f"  {k:4d}cd {g:7.3f} {g-cost:7.3f} {100*w:5.1f}%"
                  f" | {og:9.3f} {og-cost:8.3f}")


if __name__ == "__main__":
    main()
