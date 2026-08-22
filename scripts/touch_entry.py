#!/usr/bin/env python3
"""ORB with a resting STOP order at the range extreme (Jeremy's method).

Entry convention matters more than it looks. Two versions exist:

  close-confirmed  wait for a candle to CLOSE beyond the range, enter at
                   the next candle's open. Misses the break candle.
  TOUCH (this one) a resting stop order sits at the range high/low; the
                   moment price trades there you are filled, capturing
                   the break candle itself.

Touch entry has no lookahead — the order is resting before the move — and
it is what an ORB trader actually does. Fill is the range level plus
slippage (a stop order fills at or worse than its trigger).

Measures, for each candle after the fill: how far price travels in the
break direction, per candle and cumulatively, so a target can be sized
against what actually happens rather than against a guess.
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
NQ_PT = 20.0        # $ per NQ point
MNQ_PT = 2.0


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


def entries(A, mask, start, Ln, mode="close", slip_ticks=1.0):
    """Locate the break and the fill.

    mode="close"  the break is a candle CLOSING beyond the range; you are
                  filled at the next candle's open (within a tick of that
                  close). This is the convention Jeremy trades.
    mode="touch"  a resting stop order at the range extreme fills the
                  moment price trades there, capturing the break candle.
    """
    O, H, L, C = (A[k][mask] for k in "OHLC")
    n, M = C.shape
    s, e = start - SESSION_OPEN, start - SESSION_OPEN + Ln
    orh, orl = H[:, s:e].max(1), L[:, s:e].min(1)
    if mode == "touch":
        up = H[:, e:] >= orh[:, None]
        dn = L[:, e:] <= orl[:, None]
    else:
        up = C[:, e:] > orh[:, None]
        dn = C[:, e:] < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    live = (off < BIG) & (d != 0) & (e + off + 13 < M)
    sig = np.clip(e + off, 0, M - 2)
    if mode == "touch":
        fill = np.where(d > 0, orh, orl) + d * slip_ticks * TICK
        bar = sig
    else:
        bar = sig + 1                       # the candle you are in
        fill = np.take_along_axis(O, bar[:, None], axis=1)[:, 0] \
            + d * slip_ticks * TICK
    return d, bar, fill, live, (orh - orl)


def main():
    start, Ln = 9 * 60 + 10, 20          # 09:10-09:30 CT, as on the chart
    A, dates = load("NQ")
    is_m = np.asarray(dates < IS_END)

    modes = [("close", "CLOSE-CONFIRMED (your method)"),
             ("touch", "TOUCH / resting stop order")]
    for mode, mlabel in modes:
      for tag, mask in (("IN-SAMPLE 2019-23", is_m), ("HOLD-OUT 2024-26", ~is_m)):
        O, H, L, C = (A[k][mask] for k in "OHLC")
        M = C.shape[1]
        d, bar, fill, live, width = entries(A, mask, start, Ln, mode)
        i = np.flatnonzero(live)
        K = 12
        idx = np.clip(bar[:, None] + np.arange(K + 1)[None, :], 0, M - 1)
        Cp = np.take_along_axis(C, idx, axis=1)[i]
        Hp = np.take_along_axis(H, idx, axis=1)[i]
        Lp = np.take_along_axis(L, idx, axis=1)[i]
        di, fi = d[i][:, None], fill[i][:, None]

        cum = di * (Cp - fi)                       # cumulative from fill
        per = np.diff(np.concatenate([np.zeros((len(i), 1)), cum], axis=1),
                      axis=1)
        fav = di * (np.where(di > 0, Hp, Lp) - fi)  # favourable excursion
        adv = di * (np.where(di > 0, Lp, Hp) - fi)  # adverse excursion

        print(f"\n{'='*78}\nNQ  09:10-09:30 range (20 min) — {mlabel}"
              f"\n{tag} — {len(i)} breaks, "
              f"median range width {np.median(width[i]):.1f} pts\n{'='*78}")
        print(f"  {'candle':>7s} {'mean move':>10s} {'median':>8s}"
              f" {'cum mean':>9s} {'cum med':>8s} {'best so far':>12s}"
              f" {'worst so far':>13s}")
        for k in range(1, 9):
            print(f"  {k:7d} {per[:, k-1].mean():10.2f} "
                  f"{np.median(per[:, k-1]):8.2f} {cum[:, k].mean():9.2f}"
                  f" {np.median(cum[:, k]):8.2f}"
                  f" {np.maximum.accumulate(fav, axis=1)[:, k].mean():12.2f}"
                  f" {np.minimum.accumulate(adv, axis=1)[:, k].mean():13.2f}")

        print(f"\n  SIZING A TARGET — how often price reaches X pts in your"
              f" favour BEFORE going X against (1:1, within 12 candles)")
        print(f"  {'X pts':>6s} {'ticks':>6s} {'reach fav%':>11s} "
              f"{'hit adv 1st%':>13s} {'neither%':>9s} {'ambiguous%':>11s}"
              f" | {'win% (excl amb)':>16s}")
        for X in (5, 10, 15, 20, 30, 40):
            up_t = np.where((fav >= X).any(1), (fav >= X).argmax(1), BIG)
            dn_t = np.where((adv <= -X).any(1), (adv <= -X).argmax(1), BIG)
            win = up_t < dn_t
            lose = dn_t < up_t
            tie = (up_t == dn_t) & (up_t < BIG)     # same candle: unresolvable
            none = (up_t == BIG) & (dn_t == BIG)
            res = win.sum() + lose.sum()
            wr = 100 * win.sum() / max(res, 1)
            print(f"  {X:6d} {X/TICK:6.0f} {100*win.mean():10.1f}% "
                  f"{100*lose.mean():12.1f}% {100*none.mean():8.1f}%"
                  f" {100*tie.mean():10.1f}% | {wr:15.1f}%")


if __name__ == "__main__":
    main()
