#!/usr/bin/env python3
"""Which time interval works best for Jeremy's setup?

Setup, fixed: build a range from `start` for `length` minutes; the break
is the first candle to CLOSE beyond it; enter at the next candle's open;
bracket the trade 1:1; exit at the cutoff if neither level is touched.

Swept: every start minute 08:30-11:00 CT x every length 5-30 min = 3,926
intervals, at three bracket sizes, on full-size NQ.

Ranking rule matters more than the ranking. Sorting by in-sample profit
picks the luckiest cell of 3,926 and it will not repeat — that failure is
already documented in this repo. So intervals are ranked by the WORSE of
their two periods (in-sample, out-of-sample). An interval only rises to
the top by working in both, which is the only property worth having.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR

IS_END = pd.Timestamp("2024-01-01")
SESSION_OPEN, FLAT = 8 * 60 + 30, 14 * 60 + 55
BIG = 10 ** 6
TICK = 0.25
COST_NQ = 0.47      # pts: $4.50 commission + 1 tick entry slippage
COST_MNQ = 1.35
HORIZON = 30        # candles to resolve the bracket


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


def evaluate(A, mask, start, Ln, bracket, cost):
    O, H, L, C = (A[k][mask] for k in "OHLC")
    M = C.shape[1]
    s, e = start - SESSION_OPEN, start - SESSION_OPEN + Ln
    if e + HORIZON + 2 >= M:
        return None
    orh, orl = H[:, s:e].max(1), L[:, s:e].min(1)
    up = C[:, e:] > orh[:, None]
    dn = C[:, e:] < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    live = (off < BIG) & (d != 0) & (e + off + HORIZON + 1 < M)
    if live.sum() < 100:
        return None
    i = np.flatnonzero(live)
    bar = np.clip(e + off, 0, M - 2)[i] + 1
    di = d[i]
    Oi, Hi, Li, Ci = O[i], H[i], L[i], C[i]     # restrict rows to the trades
    fill = np.take_along_axis(Oi, bar[:, None], axis=1)[:, 0] + di * TICK

    idx = np.clip(bar[:, None] + np.arange(HORIZON + 1)[None, :], 0, M - 1)
    Hp = np.take_along_axis(Hi, idx, axis=1)
    Lp = np.take_along_axis(Li, idx, axis=1)
    Cp = np.take_along_axis(Ci, idx, axis=1)
    fav = di[:, None] * (np.where(di[:, None] > 0, Hp, Lp) - fill[:, None])
    adv = di[:, None] * (np.where(di[:, None] > 0, Lp, Hp) - fill[:, None])

    t_tp = np.where((fav >= bracket).any(1), (fav >= bracket).argmax(1), BIG)
    t_sl = np.where((adv <= -bracket).any(1), (adv <= -bracket).argmax(1), BIG)
    # same-candle ties are unresolvable on bar data -> treat as the stop
    pnl = np.where(t_tp < t_sl, bracket,
                   np.where(t_sl < BIG, -bracket,
                            di * (Cp[:, -1] - fill)))
    pnl = pnl - cost
    return dict(n=len(i), ev=float(pnl.mean()),
                win=float((t_tp < t_sl).mean()), total=float(pnl.sum()))


def main():
    A, dates = load("NQ")
    is_m = np.asarray(dates < IS_END)
    starts = np.arange(SESSION_OPEN, 11 * 60 + 1)
    lengths = np.arange(5, 31)

    for bracket in (10.0, 15.0, 20.0):
        rows = []
        for a in starts:
            for Ln in lengths:
                r1 = evaluate(A, is_m, a, Ln, bracket, COST_NQ)
                if r1 is None:
                    continue
                r2 = evaluate(A, ~is_m, a, Ln, bracket, COST_NQ)
                if r2 is None:
                    continue
                rows.append(dict(start=int(a), length=int(Ln),
                                 n1=r1["n"], ev1=r1["ev"], w1=r1["win"],
                                 n2=r2["n"], ev2=r2["ev"], w2=r2["win"],
                                 worst=min(r1["ev"], r2["ev"])))
        df = pd.DataFrame(rows)
        both = (df.ev1 > 0) & (df.ev2 > 0)

        print(f"\n{'='*80}\nNQ — {bracket:.0f}-point 1:1 bracket, cost "
              f"{COST_NQ:.2f} pts. {len(df):,} intervals swept.\n{'='*80}")
        print(f"  Profitable in BOTH periods: {both.sum():,} of {len(df):,} "
              f"({100*both.mean():.1f}%)")
        print(f"  Mean EV across all intervals:  in-sample "
              f"{df.ev1.mean():+.3f}, out-of-sample {df.ev2.mean():+.3f} pts")

        print(f"\n  BEST BY THE HONEST RULE (ranked on the worse of the two periods)")
        print(f"  {'interval':>16s} {'IS n':>6s} {'IS EV':>7s} {'IS win':>7s}"
              f" | {'OOS n':>6s} {'OOS EV':>7s} {'OOS win':>8s}")
        for _, r in df.nlargest(8, "worst").iterrows():
            hh, mm = int(r.start) // 60, int(r.start) % 60
            print(f"  {hh:02d}:{mm:02d}+{int(r.length):02d}min {int(r.n1):6d}"
                  f" {r.ev1:+7.3f} {100*r.w1:6.1f}% | {int(r.n2):6d}"
                  f" {r.ev2:+7.3f} {100*r.w2:7.1f}%")

        top_is = df.nlargest(1, "ev1").iloc[0]
        hh, mm = int(top_is.start) // 60, int(top_is.start) % 60
        print(f"\n  For contrast, the best IN-SAMPLE interval "
              f"({hh:02d}:{mm:02d}+{int(top_is.length):02d}min):")
        print(f"    in-sample {top_is.ev1:+.3f} pts/trade  ->  "
              f"out-of-sample {top_is.ev2:+.3f} pts/trade")


if __name__ == "__main__":
    main()
