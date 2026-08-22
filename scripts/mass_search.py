#!/usr/bin/env python3
"""Exhaustive rule search with a permutation null (White's Reality Check).

The intuition this tests: "there are so many ways the market moves —
every candle, every minute — something in there must work."

The first half of that is true, and it is precisely the problem. Search
enough rules and one of them looks brilliant by chance alone. So the
question is never "did I find a good backtest" (you always will), it is
"is my best backtest better than what pure luck produces from the same
search?"

Method
------
Strategy space: enter at grid minute i, exit at grid minute j > i, with
direction given by one of 16 conditions computable strictly before i
(intraday momentum/reversal, gap, VWAP side, prior close, trend,
opening-range breakout/fade, short-term momentum/reversal, always
long/short). Volatility-normalised sizing, real costs, per market.

The null: permute the DAY ORDER of the outcome returns while leaving the
condition values untouched. That preserves every distributional property
of both series — fat tails, volatility clustering within a day, the
intraday shape, the marginal return distribution — and destroys only the
*link* between condition and outcome. It is exactly the hypothesis
"nothing here predicts anything".

Under that null we re-run the ENTIRE search and record its best Sharpe.
Repeating gives the distribution of "best of N rules when nothing works".
If the real best sits inside that distribution, the search found noise.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS

IS_END = pd.Timestamp("2024-01-01")
GRID_START, GRID_END, GRID_STEP = 8 * 60 + 30, 15 * 60, 15
RISK = 300.0
N_PERM = 100

COND_NAMES = [
    "always_long", "always_short",
    "intraday_mom", "intraday_rev",
    "gap_with", "gap_fade",
    "vwap_above", "vwap_below",
    "vs_prevclose", "vs_prevclose_inv",
    "trend_with", "trend_against",
    "or30_break", "or30_fade",
    "mom_30m", "rev_30m",
]


def build_matrices(cont: pd.DataFrame, inst):
    """Return (price grid, condition tensor, long-P&L tensor, cost matrix, dates)."""
    grid = np.arange(GRID_START, GRID_END + 1, GRID_STEP)
    ng = len(grid)
    days = sorted(cont["day"].unique())

    P = np.full((len(days), ng), np.nan)      # close at each grid minute
    VW = np.full((len(days), ng), np.nan)     # running VWAP at each grid minute
    op = np.full(len(days), np.nan)           # session open
    orh = np.full(len(days), np.nan)          # first 30-min high
    orl = np.full(len(days), np.nan)
    rng_ = np.full(len(days), np.nan)         # true range, for ATR
    kept = []

    for r, (day, g) in enumerate(cont.groupby("day", sort=True)):
        m = g["minute"].to_numpy()
        c = g["close"].to_numpy(float)
        h = g["high"].to_numpy(float)
        l = g["low"].to_numpy(float)
        v = g["volume"].to_numpy(float)
        if len(m) < 100:
            continue
        tp = (h + l + c) / 3.0
        cum_v = np.cumsum(v)
        cum_pv = np.cumsum(tp * v)
        # index of the last bar at or before each grid minute
        idx = np.searchsorted(m, grid, side="right") - 1
        ok = idx >= 0
        if not ok.all():
            continue
        P[r] = c[idx]
        VW[r] = np.where(cum_v[idx] > 0, cum_pv[idx] / np.maximum(cum_v[idx], 1),
                         tp[idx])
        op[r] = g["open"].to_numpy(float)[0]
        first = m < GRID_START + 30
        if not first.any():
            continue
        orh[r] = h[first].max()
        orl[r] = l[first].min()
        rng_[r] = h.max() - l.min()
        kept.append(r)

    kept = np.array(kept)
    P, VW, op, orh, orl, rng_ = (X[kept] for X in (P, VW, op, orh, orl, rng_))
    dates = pd.to_datetime([days[i] for i in kept])
    n = len(kept)

    prev_close = np.concatenate(([np.nan], P[:-1, -1]))
    atr = pd.Series(rng_).rolling(14).mean().to_numpy()
    ema = pd.Series(P[:, -1]).ewm(span=20, adjust=False).mean().shift(1).to_numpy()

    # ---- conditions, each (n_days, n_grid): the sign to trade if entering
    #      at that grid minute. Uses only information available by then.
    ones = np.ones_like(P)
    step = max(1, 30 // GRID_STEP)
    P_lag = np.full_like(P, np.nan)
    P_lag[:, step:] = P[:, :-step]

    C = np.stack([
        ones, -ones,
        np.sign(P - op[:, None]), -np.sign(P - op[:, None]),
        np.sign(op - prev_close)[:, None] * ones,
        -np.sign(op - prev_close)[:, None] * ones,
        np.sign(P - VW), -np.sign(P - VW),
        np.sign(P - prev_close[:, None]), -np.sign(P - prev_close[:, None]),
        np.sign(P - ema[:, None]), -np.sign(P - ema[:, None]),
        (P > orh[:, None]).astype(float) - (P < orl[:, None]).astype(float),
        (P < orl[:, None]).astype(float) - (P > orh[:, None]).astype(float),
        np.sign(P - P_lag), -np.sign(P - P_lag),
    ])                                             # (n_cond, n_days, n_grid)

    # ---- sizing: volatility-normalised contracts, then $ P&L for a LONG
    pv = inst.point_value
    qty = np.floor(RISK / np.maximum(atr * pv * 0.35, 1e-9))
    qty = np.clip(qty, 0, 200)
    cost_rt = inst.commission_rt + 2.0 * inst.slippage_ticks * inst.tick_value

    dP = P[:, None, :] - P[:, :, None]             # (n_days, in, out)
    L = dP * (qty[:, None, None] * pv)             # gross long P&L
    COST = np.broadcast_to((qty * cost_rt)[:, None, None], L.shape).copy()

    # drop the indicator warm-up (ATR-14, EMA-20, prev-close on day 0),
    # otherwise those NaN rows invalidate every rule
    warm = 25
    C, L, COST, dates, qty = (C[:, warm:], L[warm:], COST[warm:],
                              dates[warm:], qty[warm:])
    valid = (np.isfinite(L).all(axis=0)
             & np.triu(np.ones((ng, ng), bool), 1)
             & (qty > 0).any())
    C = np.nan_to_num(C)
    L = np.nan_to_num(L)
    return C, L, COST, valid, dates, qty


def sharpes(C, L, COST, valid, mask_days):
    """Sharpe of every (condition, entry, exit) rule. Returns (n_cond,in,out)."""
    L_ = L[mask_days]
    COST_ = COST[mask_days]
    out = np.full((C.shape[0], L.shape[1], L.shape[2]), np.nan)
    for c in range(C.shape[0]):
        s = C[c][mask_days][:, :, None]            # sign at entry minute
        pnl = s * L_ - np.abs(s) * COST_
        mu = pnl.mean(axis=0)
        sd = pnl.std(axis=0)
        sh = np.where(sd > 0, mu / np.maximum(sd, 1e-12) * np.sqrt(252), 0.0)
        out[c] = np.where(valid, sh, np.nan)
    return out


def main():
    rng = np.random.default_rng(20260821)
    grand = []
    for micro, root in (("MNQ", "NQ"), ("MES", "ES"), ("M2K", "RTY"),
                        ("MYM", "YM")):
        inst = INSTRUMENTS[micro]
        cont = pd.read_parquet(DATA_DIR / f"{root}_1m_cont.parquet")
        C, L, COST, valid, dates, qty = build_matrices(cont, inst)
        is_mask = np.asarray(dates < IS_END)
        oos_mask = ~is_mask
        n_rules = int(valid.sum() * C.shape[0])

        S_is = sharpes(C, L, COST, valid, is_mask)
        best = np.nanmax(S_is)
        ci, ii, oi = np.unravel_index(np.nanargmax(S_is), S_is.shape)

        # permutation null: shuffle the day order of OUTCOMES only
        null_best = []
        idx_is = np.flatnonzero(is_mask)
        for _ in range(N_PERM):
            perm = rng.permutation(idx_is)
            Lp, Cp = L.copy(), C.copy()
            Lp[idx_is] = L[perm]
            COSTp = COST.copy()
            COSTp[idx_is] = COST[perm]
            null_best.append(np.nanmax(sharpes(Cp, Lp, COSTp, valid, is_mask)))
        null_best = np.array(null_best)

        S_oos = sharpes(C, L, COST, valid, oos_mask)
        top_n = 25
        flat = S_is.ravel()
        order = np.argsort(np.where(np.isnan(flat), -np.inf, flat))[::-1][:top_n]
        oos_of_top = S_oos.ravel()[order]

        print(f"\n{'='*72}\n{micro}: searched {n_rules:,} rules on real data\n{'='*72}")
        def hhmm(gi):
            m = GRID_START + gi * GRID_STEP
            return f"{m // 60:02d}:{m % 60:02d}"
        print(f"  BEST in-sample Sharpe (real data)   {best:6.2f}"
              f"   [{COND_NAMES[ci]}, {hhmm(ii)} -> {hhmm(oi)} CT]")
        print(f"  Same search on SHUFFLED data:"
              f"  best Sharpe mean {null_best.mean():.2f},"
              f" 95th pct {np.percentile(null_best,95):.2f},"
              f" max {null_best.max():.2f}")
        pval = (null_best >= best).mean()
        verdict = "SIGNIFICANT" if pval < 0.05 else "indistinguishable from luck"
        print(f"  p-value (reality check)             {pval:.3f}   -> {verdict}")
        print(f"  Top {top_n} in-sample rules, out-of-sample Sharpe:"
              f" mean {oos_of_top.mean():+.2f}, median {np.median(oos_of_top):+.2f},"
              f" positive {100*(oos_of_top>0).mean():.0f}%")
        grand.append((micro, best, pval, oos_of_top.mean()))

    print(f"\n{'='*72}\nSUMMARY\n{'='*72}")
    print(f"  {'market':8s} {'best IS Sharpe':>15s} {'reality-check p':>16s} {'top-25 OOS':>12s}")
    for m, b, p, o in grand:
        print(f"  {m:8s} {b:15.2f} {p:16.3f} {o:+12.2f}")


if __name__ == "__main__":
    main()
