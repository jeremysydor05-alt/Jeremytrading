"""Symmetric-barrier ("1:1 risk:reward") trade analysis.

A *trade* here is defined the way a retail bracket order defines one:
enter at the current equity level, exit at whichever comes first --
+b (win, +1R) or -b (loss, -1R). Risk and reward are equal by
construction, so the 1:1 constraint holds exactly and cannot drift.

The win *rate* of such a trade is not 50%. For a series with log-drift m
and vol s, the classic gambler's-ruin / drifted-Brownian result is

    P(win) = 1 / (1 + exp(-2*m*b/s^2))

Drift accumulates with t, diffusion only with sqrt(t), so a WIDER
bracket on a positive-drift series wins more often -- while staying 1:1.
This module measures that on real data instead of assuming it.
"""
from __future__ import annotations
import numpy as np
import pandas as pd


def dollar_bracket(q: float) -> tuple[float, float]:
    """Log barriers for a bracket that is symmetric in MONEY, not in logs.

    This distinction is the difference between honest 1:1 and a strategy
    that quietly pays more than it risks. A log-symmetric +/-0.25 bracket
    is +28.4% / -22.1% in cash -- a 1.29:1 reward:risk, not 1:1. Risking
    q and targeting q means log barriers of ln(1+q) and ln(1-q), which are
    deliberately asymmetric in log space.
    """
    return float(np.log1p(q)), float(np.log1p(-q))


def run_barrier_trades(logequity: np.ndarray, b: float,
                       b_down: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Chain non-overlapping barrier trades along a log-equity path.

    `b` is the up barrier; `b_down` the (negative) down barrier, defaulting
    to -b. Pass `*dollar_bracket(q)` for a true 1:1 cash bracket.

    Returns (outcomes, durations): outcomes are +1 win / -1 loss, one per
    resolved trade; durations are in bars. An unresolved tail trade is
    dropped (it is not yet a win or a loss -- counting it either way
    would be a lie).
    """
    lo = -b if b_down is None else b_down
    out, dur, i, n = [], [], 0, len(logequity)
    while i < n - 1:
        e0 = logequity[i]
        j = i + 1
        while j < n:
            d = logequity[j] - e0
            if d >= b:
                out.append(1); dur.append(j - i); break
            if d <= lo:
                out.append(-1); dur.append(j - i); break
            j += 1
        else:
            break          # tail never resolved -> discard, do not count
        i = j
    return np.array(out), np.array(dur)


def streak_stats(outcomes: np.ndarray, k: int = 3) -> dict:
    """P(next k trades are ALL wins), measured over consecutive k-tuples."""
    n = len(outcomes)
    if n < k:
        return {"n_trades": n, "n_windows": 0, "p_win": np.nan, f"p_{k}_streak": np.nan}
    w = (outcomes > 0).astype(int)
    windows = np.lib.stride_tricks.sliding_window_view(w, k)
    all_win = (windows.sum(axis=1) == k)
    p = w.mean()
    return {
        "n_trades": n,
        "n_windows": len(all_win),
        "p_win": p,
        f"p_{k}_streak": all_win.mean(),
        f"p_{k}_iid_benchmark": p ** k,   # what it WOULD be if trades were independent
        "n_streaks": int(all_win.sum()),
    }


def forward_streak_from_every_start(logequity: np.ndarray, b: float, k: int = 3,
                                    step: int = 1, b_down: float | None = None) -> dict:
    """'If I start on a random day, do my next k trades all win?'

    Runs k chained barrier trades from every step-th bar. Overlapping, so
    the point estimate is fine but the naive standard error is not --
    use block_bootstrap_ci for uncertainty.
    """
    n = len(logequity)
    res = []
    for s in range(0, n - 1, step):
        o, _ = run_barrier_trades(logequity[s:], b, b_down)
        if len(o) >= k:
            res.append(bool((o[:k] > 0).all()))
    if not res:
        return {"n_starts": 0, f"p_{k}_streak": np.nan}
    return {"n_starts": len(res), f"p_{k}_streak": float(np.mean(res))}


def block_bootstrap_ci(logret: np.ndarray, b: float, k: int = 3, n_boot: int = 400,
                       block: int = 63, seed: int = 0, b_down: float | None = None) -> dict:
    """Block-bootstrap CI for p_win and P(k-streak).

    Resamples blocks of daily returns (preserving short-horizon
    autocorrelation and vol clustering), rebuilds the equity path, and
    re-runs the barrier chain on each replicate.
    """
    rng = np.random.default_rng(seed)
    n = len(logret)
    nb = int(np.ceil(n / block))
    pw, ps = [], []
    for _ in range(n_boot):
        idx = rng.integers(0, max(n - block, 1), size=nb)
        path = np.concatenate([logret[i:i + block] for i in idx])[:n]
        eq = np.concatenate([[0.0], np.cumsum(path)])
        o, _ = run_barrier_trades(eq, b, b_down)
        st = streak_stats(o, k)
        if not np.isnan(st["p_win"]):
            pw.append(st["p_win"]); ps.append(st[f"p_{k}_streak"])
    q = lambda a, x: float(np.percentile(a, x)) if len(a) else np.nan
    return {
        "p_win_mean": float(np.mean(pw)) if pw else np.nan,
        "p_win_ci": (q(pw, 5), q(pw, 95)),
        f"p_{k}_streak_mean": float(np.mean(ps)) if ps else np.nan,
        f"p_{k}_streak_ci": (q(ps, 5), q(ps, 95)),
        f"P(p_{k}_streak > 0.5)": float(np.mean(np.array(ps) > 0.5)) if ps else np.nan,
        "n_boot_used": len(pw),
    }


def analytic_p_win(m_ann: float, s_ann: float, b: float) -> float:
    """P(win) for a +/-b log-barrier on drift m_ann, vol s_ann (annualised)."""
    return 1.0 / (1.0 + np.exp(-2.0 * m_ann * b / (s_ann ** 2)))


def required_barrier(m_ann: float, s_ann: float, p_target: float) -> float:
    """Barrier width b that delivers p_target, given drift and vol."""
    return np.log(p_target / (1 - p_target)) * s_ann ** 2 / (2.0 * m_ann)
