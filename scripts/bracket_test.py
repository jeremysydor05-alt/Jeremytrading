#!/usr/bin/env python3
"""Fixed-bracket break test: enter on the break, 1:1 stop and target.

Specification tested: 08:32 CT + 6-minute opening range, take the first
break either way, bracket the position with a symmetric stop and target.

Intrabar ambiguity is the crux. When a 1-minute candle's range spans BOTH
the stop and the target, 1-minute OHLC cannot say which was touched
first — the answer lives in the tick path inside that candle. So every
result is reported three ways:

  PESSIMISTIC   ambiguous candles resolve as the STOP  (what a careful
                backtest assumes)
  OPTIMISTIC    ambiguous candles resolve as the TARGET (what a careless
                backtest silently assumes, and why so many bracket
                strategies look profitable on bar data)
  AMBIGUOUS %   how often the question even arises — if this is high, the
                backtest is not measuring the strategy, it is measuring
                the assumption

Costs: commission is certain, slippage is not. Entry is a market/stop
order and pays slippage; a limit target does not; a stop exit does.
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

SPECS = {  # name: (commission $/RT, $ per tick)
    "MNQ": (1.20, 0.50),
    "NQ": (4.50, 5.00),
}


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


def run(A, mask, start, Ln, bracket, slip_ticks=1.0):
    O, H, L, C = (A[k][mask] for k in "OHLC")
    n, M = C.shape
    s, e = start - SESSION_OPEN, start - SESSION_OPEN + Ln
    orh, orl = H[:, s:e].max(1), L[:, s:e].min(1)
    seg = C[:, e:]
    up, dn = seg > orh[:, None], seg < orl[:, None]
    f_up = np.where(up.any(1), up.argmax(1), BIG)
    f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
    off = np.minimum(f_up, f_dn)
    d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
    live = (off < BIG) & (d != 0) & (e + off + 2 < M)

    sig = np.clip(e + off, 0, M - 2)
    ent = sig + 1
    slip = slip_ticks * TICK
    fill = np.take_along_axis(O, ent[:, None], axis=1)[:, 0] + d * slip

    res_p, res_o, amb, bars = [], [], [], []
    for i in np.flatnonzero(live):
        di, f = d[i], fill[i]
        tp, sl = f + di * bracket, f - di * bracket
        outcome_p = outcome_o = None
        ambiguous = False
        j = ent[i]
        while j < M:
            hi, lo = H[i, j], L[i, j]
            hit_tp = (hi >= tp) if di > 0 else (lo <= tp)
            hit_sl = (lo <= sl) if di > 0 else (hi >= sl)
            if hit_tp and hit_sl:
                ambiguous = True
                outcome_p, outcome_o = -bracket, +bracket
                break
            if hit_tp:
                outcome_p = outcome_o = +bracket
                break
            if hit_sl:
                outcome_p = outcome_o = -bracket
                break
            j += 1
        if outcome_p is None:                      # neither touched by cutoff
            px = C[i, M - 1]
            outcome_p = outcome_o = di * (px - f)
        res_p.append(outcome_p); res_o.append(outcome_o)
        amb.append(ambiguous); bars.append(j - ent[i] + 1)
    return (np.array(res_p), np.array(res_o), np.array(amb),
            np.array(bars), int(live.sum()))


def main():
    start, Ln = 8 * 60 + 32, 6
    bracket = 1.0                                  # points, stop AND target

    for micro, root in (("MNQ", "NQ"), ("NQ", "NQ")):
        comm, tick_usd = SPECS[micro]
        A, dates = load(root)
        is_m = np.asarray(dates < IS_END)

        med_range = float(np.nanmedian(A["H"] - A["L"]))
        print(f"\n{'='*76}\n{micro}: 08:32 + 6min range, "
              f"{bracket:.0f}-point stop AND target (1:1)\n{'='*76}")
        print(f"  Median 1-minute candle range: {med_range:.2f} pts "
              f"({med_range/TICK:.1f} ticks) vs your {bracket:.0f}-pt bracket "
              f"({bracket/TICK:.0f} ticks)")
        comm_pts = comm / tick_usd * TICK
        print(f"  Commission alone: ${comm:.2f}/RT = {comm/tick_usd:.1f} ticks"
              f" = {comm_pts:.2f} pts")
        print(f"  Breakeven win rate at 1:1 = (1 + cost)/2")

        for tag, mask in (("in-sample 2019-23", is_m),
                          ("HOLD-OUT 2024-26", ~is_m)):
            p, o, amb, bars, nlive = run(A, mask, start, Ln, bracket)
            for slip_t, slab in ((1.0, "1.0 tick entry slip"),
                                 (0.0, "zero slippage (best case)")):
                cost = comm_pts + slip_t * TICK
                need = (bracket + cost) / (2 * bracket)
                wp = float((p > 0).mean()); wo = float((o > 0).mean())
                ev_p = p.mean() - cost
                ev_o = o.mean() - cost
                print(f"\n  {tag} — {slab}  (cost {cost:.2f} pts, "
                      f"need {100*need:.1f}% wins)")
                print(f"    trades {len(p)}, ambiguous candles "
                      f"{100*amb.mean():.1f}%, median {np.median(bars):.0f} "
                      f"bars to resolve")
                print(f"    PESSIMISTIC  win {100*wp:5.1f}%  "
                      f"EV/trade {ev_p:+.3f} pts  "
                      f"total {(p - cost).sum():+8.1f} pts")
                print(f"    OPTIMISTIC   win {100*wo:5.1f}%  "
                      f"EV/trade {ev_o:+.3f} pts  "
                      f"total {(o - cost).sum():+8.1f} pts")
                # The honest middle: inside an ambiguous candle the stop
                # and target are equidistant from the fill, so absent any
                # intrabar information a coin flip is the neutral estimate.
                unamb_win = float((p > 0).mean())
                real_win = unamb_win + 0.5 * float(amb.mean())
                ev_r = (2 * real_win - 1) * bracket - cost
                print(f"    REALISTIC    win {100*real_win:5.1f}%  "
                      f"EV/trade {ev_r:+.3f} pts  "
                      f"total {ev_r*len(p):+8.1f} pts"
                      f"  (${ev_r*len(p)*bracket/TICK*tick_usd:+,.0f})")
                break   # slippage variants only for the first (see note)


if __name__ == "__main__":
    main()
