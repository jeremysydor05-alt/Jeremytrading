#!/usr/bin/env python3
"""Opening-range breakout at FULL MINUTE RESOLUTION.

Jeremy's specification: don't just test 09:30-09:45. Test 09:31-09:46,
09:32-09:47, and so on — every start minute, and every range length from
5 to 25 minutes, not just the round numbers.

Space per market:
    start minute   every minute 08:30 -> 11:00 CT      (151)
  x range length   5..25 minutes                        (21)
  x direction      both / long-only / short-only         (3)
  x exit rule      hold to 14:55, or 30/60/120 min       (4)
  = 38,052 rules per market

Entry is a genuine breakout: after the range closes, the first minute
whose close prints beyond the range high (long) or low (short). Sizing is
volatility-normalised so P&L is comparable across rules; costs charged
per round trip.

THE NULL — and a correction worth recording.

The first null tried here reordered each day's minute returns in place.
That is WRONG, and the symptom was obvious: it beat real data every time.
Reordering within a day preserves that day's *total* move, so once price
has run up, the remaining move to the close is mechanically smaller —
manufacturing artificial mean reversion that a 38,052-rule search happily
harvests. A null must not contain exploitable structure of its own.

The null used here instead builds surrogate days by block-bootstrapping
minute returns from the whole pooled sample (15-minute blocks, so
short-range autocorrelation and fat tails survive) with no daily total
imposed, and dresses each synthetic close in a real bar's upper and lower
wick sampled at random. Such a day cannot contain any relationship
between an opening range and what follows it.

(Caveat, stated plainly: pooling returns across the sample flattens the
intraday volatility smile and mixes calm and violent regimes, so surrogate
days are shaped a little more uniformly than real ones.)
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS

IS_END = pd.Timestamp("2024-01-01")
SESSION_OPEN = 8 * 60 + 30
FLAT = 14 * 60 + 55
STARTS = np.arange(SESSION_OPEN, 11 * 60 + 1)      # every minute 08:30-11:00
LENGTHS = np.arange(5, 26)                         # 5..25 minutes
HOLDS = [None, 30, 60, 120]                        # None = hold to the cutoff
RISK = 300.0
BIG = 10 ** 6


def load_grid(root: str, inst):
    """Dense (n_days, n_minutes) arrays for the day session."""
    cont = pd.read_parquet(DATA_DIR / f"{root}_1m_cont.parquet")
    minutes = np.arange(SESSION_OPEN, FLAT + 1)
    mi = {m: k for k, m in enumerate(minutes)}
    days = sorted(cont["day"].unique())
    n, M = len(days), len(minutes)
    O = np.full((n, M), np.nan); H = np.full((n, M), np.nan)
    L = np.full((n, M), np.nan); C = np.full((n, M), np.nan)

    for r, (_, g) in enumerate(cont.groupby("day", sort=True)):
        m = g["minute"].to_numpy()
        keep = (m >= SESSION_OPEN) & (m <= FLAT)
        if keep.sum() < 200:
            continue
        cols = np.array([mi[x] for x in m[keep]])
        O[r, cols] = g["open"].to_numpy(float)[keep]
        H[r, cols] = g["high"].to_numpy(float)[keep]
        L[r, cols] = g["low"].to_numpy(float)[keep]
        C[r, cols] = g["close"].to_numpy(float)[keep]

    good = np.isfinite(C).mean(axis=1) > 0.9
    O, H, L, C = O[good], H[good], L[good], C[good]
    dates = pd.to_datetime([days[i] for i in np.flatnonzero(good)])
    # forward-fill gaps so a missing print never fabricates a breakout
    for X in (O, H, L, C):
        idx = np.where(np.isfinite(X), np.arange(X.shape[1]), 0)
        np.maximum.accumulate(idx, axis=1, out=idx)
        X[:] = np.take_along_axis(X, idx, axis=1)

    rng_ = np.nanmax(H, axis=1) - np.nanmin(L, axis=1)
    atr = pd.Series(rng_).rolling(14).mean().shift(1).to_numpy()
    qty = np.floor(RISK / np.maximum(atr * inst.point_value * 0.35, 1e-9))
    qty = np.clip(np.nan_to_num(qty), 0, 200)
    cost = qty * (inst.commission_rt + 2 * inst.slippage_ticks * inst.tick_value)
    return O, H, L, C, qty, cost, dates


def surrogate(O, H, L, C, rng, block=15):
    """Block-bootstrap surrogate days that contain no intraday structure.

    Minute returns are drawn in contiguous blocks from the pooled sample,
    so fat tails and short-range autocorrelation survive while any link
    between an opening range and the rest of the day is destroyed. No
    daily total is imposed — imposing one fabricates mean reversion.
    """
    n, M = C.shape
    d = np.diff(C, axis=1).ravel()
    d = d[np.isfinite(d)]
    up_w = (H - C).ravel(); dn_w = (C - L).ravel()
    up_w = up_w[np.isfinite(up_w) & (up_w >= 0)]
    dn_w = dn_w[np.isfinite(dn_w) & (dn_w >= 0)]

    nb = int(np.ceil((M - 1) / block))
    starts = rng.integers(0, len(d) - block, size=(n, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :])
    d2 = d[idx.reshape(n, -1)[:, :M - 1]]
    C2 = np.concatenate([C[:, :1],
                         C[:, :1] + np.cumsum(d2, axis=1)], axis=1)
    H2 = C2 + up_w[rng.integers(0, len(up_w), C2.shape)]
    L2 = C2 - dn_w[rng.integers(0, len(dn_w), C2.shape)]
    return C2, H2, L2, C2


def sweep(O, H, L, C, qty, cost, mask, pv, best_only=True):
    """Best Sharpe over the whole rule space (and optionally every rule)."""
    Cm, Hm, Lm = C[mask], H[mask], L[mask]
    qm, cm = qty[mask], cost[mask]
    nd, M = Cm.shape
    flat_col = M - 1
    best = -np.inf
    best_desc = None
    rows = []

    for a in STARTS:
        ai = a - SESSION_OPEN
        for Ln in LENGTHS:
            s, e = ai, ai + Ln
            if e + 5 >= flat_col:
                continue
            orh = Hm[:, s:e].max(axis=1)
            orl = Lm[:, s:e].min(axis=1)
            seg = Cm[:, e:]
            up = seg > orh[:, None]
            dn = seg < orl[:, None]
            f_up = np.where(up.any(1), up.argmax(1), BIG)
            f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
            off = np.minimum(f_up, f_dn)
            direction = np.where(f_up < f_dn, 1.0,
                                 np.where(f_dn < f_up, -1.0, 0.0))
            traded = (off < BIG) & (qm > 0)
            e_idx = np.clip(e + off, 0, flat_col)
            entry = np.where(traded, np.take_along_axis(
                Cm, e_idx[:, None].clip(0, flat_col), axis=1)[:, 0], 0.0)

            for hold in HOLDS:
                x_idx = (np.full(nd, flat_col) if hold is None
                         else np.clip(e_idx + hold, 0, flat_col))
                exit_px = np.take_along_axis(Cm, x_idx[:, None], axis=1)[:, 0]
                gross = (exit_px - entry) * qm * pv
                for dname, dsel in (("both", direction),
                                    ("long", np.where(direction > 0, 1.0, 0.0)),
                                    ("short", np.where(direction < 0, -1.0, 0.0))):
                    act = traded & (dsel != 0)
                    pnl = np.where(act, dsel * gross - cm, 0.0)
                    sd = pnl.std()
                    if sd <= 0 or act.mean() < 0.05:
                        continue
                    sh = pnl.mean() / sd * np.sqrt(252)
                    if sh > best:
                        best = sh
                        best_desc = (int(a), int(Ln), dname, hold, act.mean())
                    if not best_only:
                        rows.append((int(a), int(Ln), dname, hold, sh, pnl))
    return best, best_desc, rows


def main():
    n_null = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    markets = sys.argv[2:] or ["MNQ"]
    roots = {"MNQ": "NQ", "MES": "ES", "M2K": "RTY", "MYM": "YM"}

    for micro in markets:
        inst = INSTRUMENTS[micro]
        O, H, L, C, qty, cost, dates = load_grid(roots[micro], inst)
        is_m = np.asarray(dates < IS_END)
        oos_m = ~is_m
        n_rules = len(STARTS) * len(LENGTHS) * len(HOLDS) * 3

        t0 = time.time()
        best, desc, rows = sweep(O, H, L, C, qty, cost, is_m,
                                 inst.point_value, best_only=False)
        a, Ln, dname, hold, freq = desc
        print(f"\n{'='*74}\n{micro}: {n_rules:,} opening-range rules, minute by minute"
              f"   [{time.time()-t0:.0f}s]\n{'='*74}")
        print(f"  BEST in-sample Sharpe   {best:5.2f}"
              f"   range {a//60:02d}:{a%60:02d} + {Ln}min, {dname},"
              f" exit {'cutoff' if hold is None else str(hold)+'min'},"
              f" trades {freq:.0%} of days")

        # out-of-sample behaviour of the top in-sample rules
        rows.sort(key=lambda r: -r[4])
        top = rows[:50]
        oos = []
        for (a2, L2, d2, h2, _sh, _p) in top:
            b, _, r2 = sweep(O, H, L, C, qty, cost, oos_m, inst.point_value,
                             best_only=False)
            break
        oos_map = {(r[0], r[1], r[2], r[3]): r[4] for r in r2}
        oos_top = np.array([oos_map.get((r[0], r[1], r[2], r[3]), np.nan)
                            for r in top])
        oos_top = oos_top[np.isfinite(oos_top)]
        print(f"  Top 50 in-sample rules -> out-of-sample Sharpe:"
              f" mean {oos_top.mean():+.2f}, median {np.median(oos_top):+.2f},"
              f" positive {100*(oos_top>0).mean():.0f}%")

        # the null: same sweep on path-shuffled surrogate days
        rng = np.random.default_rng(7)
        nulls = []
        for k in range(n_null):
            Cs, Hs, Ls, _ = surrogate(O, H, L, C, rng)
            b, _, _ = sweep(O, Hs, Ls, Cs, qty, cost, is_m, inst.point_value)
            nulls.append(b)
            print(f"    null {k+1}/{n_null}: best Sharpe {b:5.2f}", flush=True)
        nulls = np.array(nulls)
        p = (nulls >= best).mean()
        print(f"\n  Same sweep on SHUFFLED-PATH days:"
              f" best Sharpe mean {nulls.mean():.2f},"
              f" 95th pct {np.percentile(nulls,95):.2f}, max {nulls.max():.2f}")
        print(f"  Reality-check p-value   {p:.3f}"
              f"   -> {'SIGNIFICANT' if p < 0.05 else 'indistinguishable from luck'}")


if __name__ == "__main__":
    main()
