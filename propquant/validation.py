"""Anti-self-deception tooling.

A backtest number on its own is worthless. Before any strategy is
declared viable it must survive:

1. Walk-forward evaluation — parameters chosen on past data only,
   performance measured strictly out-of-sample.
2. Cost stress — double slippage, double commissions.
3. Monte Carlo — block-bootstrapped daily P&L run through the actual
   prop-firm rule simulator to estimate P(pass eval), P(bust),
   P(>= k payout months in 12), not just averages.
4. Parameter neighborhood — performance must not collapse when each
   parameter moves one step; a spike at one setting is curve-fitting.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .prop_rules import (PropRules, RiskPolicy, simulate_account,
                         simulate_account_policy)


@dataclass
class MonteCarloSummary:
    n_sims: int
    p_bust: float
    p_pass_eval: float
    p_target_months: float        # P(payout months >= target in horizon)
    median_payout_months: float
    median_total_paid: float
    payout_target: float
    target_months: int


def block_bootstrap_paths(daily: pd.DataFrame, n_sims: int, horizon_days: int,
                          block_days: int = 20,
                          rng: np.random.Generator | None = None) -> list[pd.DataFrame]:
    """Resample the daily P&L frame in contiguous blocks.

    Blocks preserve short-range autocorrelation (volatility clustering,
    losing streaks) that i.i.d. resampling would destroy — i.i.d.
    bootstrap flatters strategies, so we don't use it.
    """
    rng = rng or np.random.default_rng(7)
    n = len(daily)
    if n < block_days * 3:
        raise ValueError("Not enough history to bootstrap meaningfully.")
    paths = []
    n_blocks = int(np.ceil(horizon_days / block_days))
    for _ in range(n_sims):
        starts = rng.integers(0, n - block_days, size=n_blocks)
        parts = [daily.iloc[s:s + block_days] for s in starts]
        sim = pd.concat(parts).iloc[:horizon_days].reset_index(drop=True)
        # re-date consecutively so month boundaries exist
        sim.index = pd.bdate_range("2030-01-02", periods=len(sim))
        paths.append(sim)
    return paths


def monte_carlo_prop(daily: pd.DataFrame, rules: PropRules,
                     monthly_payout_target: float,
                     n_sims: int = 2000, horizon_months: int = 12,
                     target_months: int = 9,
                     payout_buffer: float = 500.0,
                     seed: int = 7) -> MonteCarloSummary:
    """Estimate the distribution of prop-account outcomes.

    This is THE number that answers the user's actual question:
    "probability of taking >= 9 monthly payouts of the target size out of
    12 months without busting."
    """
    rng = np.random.default_rng(seed)
    horizon_days = int(horizon_months * 21)
    paths = block_bootstrap_paths(daily, n_sims, horizon_days, rng=rng)
    busts = passes = hits = 0
    months_list, paid_list = [], []
    for sim in paths:
        out = simulate_account(sim, rules,
                               monthly_payout_target=monthly_payout_target,
                               payout_buffer=payout_buffer)
        busts += out.busted
        passes += out.passed_eval
        m = out.payout_months()
        months_list.append(m)
        paid_list.append(out.total_paid_out)
        if m >= target_months and not out.busted:
            hits += 1
    return MonteCarloSummary(
        n_sims=n_sims,
        p_bust=busts / n_sims,
        p_pass_eval=passes / n_sims,
        p_target_months=hits / n_sims,
        median_payout_months=float(np.median(months_list)),
        median_total_paid=float(np.median(paid_list)),
        payout_target=monthly_payout_target,
        target_months=target_months,
    )


@dataclass
class PolicyMCSummary:
    n_sims: int
    p_bust_15m: float             # busted at any point in the 15m horizon
    p_pass_eval: float
    p_strict: float               # >= target payouts in months 1-12, no bust
    p_steady: float               # >= target payouts in months 4-15, no bust
    median_payout_months_15m: float
    median_total_paid: float
    mean_k: float                 # average risk multiple actually traded


def monte_carlo_policy(daily: pd.DataFrame, rules: PropRules,
                       policy: RiskPolicy, monthly_payout_target: float,
                       n_sims: int = 2000, target_months: int = 9,
                       seed: int = 7) -> PolicyMCSummary:
    """Cushion-scaled-risk account MC over a 15-month horizon.

    Reports two success metrics: strict (>= target payout months within
    the first 12 calendar months, eval time included) and steady-state
    (>= target within months 4-15, i.e. after a 3-month ramp for the
    eval and buffer building — the fair reading of "4%/month in 9 of 12
    months once running").
    """
    rng = np.random.default_rng(seed)
    horizon_days = int(15 * 21)
    paths = block_bootstrap_paths(daily, n_sims, horizon_days, rng=rng)
    busts = passes = strict_hits = steady_hits = 0
    months_list, paid_list = [], []
    for sim in paths:
        out = simulate_account_policy(sim, rules, policy,
                                      monthly_payout_target)
        busts += out.busted
        passes += out.passed_eval
        months_list.append(out.payout_months())
        paid_list.append(out.total_paid_out)
        start = sim.index[0]
        m12 = start + pd.DateOffset(months=12)
        m3 = start + pd.DateOffset(months=3)
        strict_n = sum(1 for d, _ in out.payouts if d < m12)
        steady_n = sum(1 for d, _ in out.payouts if d >= m3)
        bust_in_12 = out.busted and out.bust_date < m12
        if strict_n >= target_months and not bust_in_12:
            strict_hits += 1
        if steady_n >= target_months and not out.busted:
            steady_hits += 1
    # mean_k proxy: average of realized total paid / horizon earn is not
    # observable here; report NaN unless needed elsewhere.
    return PolicyMCSummary(
        n_sims=n_sims, p_bust_15m=busts / n_sims,
        p_pass_eval=passes / n_sims,
        p_strict=strict_hits / n_sims, p_steady=steady_hits / n_sims,
        median_payout_months_15m=float(np.median(months_list)),
        median_total_paid=float(np.median(paid_list)),
        mean_k=float("nan"))


def walk_forward_splits(index: pd.DatetimeIndex, train_years: int = 4,
                        test_months: int = 6):
    """Yield (train_mask, test_mask) boolean arrays, rolling forward."""
    start = index.min()
    end = index.max()
    t = start + pd.DateOffset(years=train_years)
    while t < end:
        t_end = t + pd.DateOffset(months=test_months)
        train = (index >= start) & (index < t)   # expanding window
        test = (index >= t) & (index < t_end)
        if test.sum() > 0:
            yield train, test
        t = t_end


def summarize_daily(daily: pd.DataFrame, trading_days: int = 252) -> dict:
    pnl = daily["pnl"]
    eq = pnl.cumsum()
    dd = eq - eq.cummax()
    years = max(len(pnl) / trading_days, 1e-9)
    sharpe = float(pnl.mean() / pnl.std() * np.sqrt(trading_days)) if pnl.std() > 0 else 0.0
    return {
        "days": len(pnl),
        "total_pnl": float(pnl.sum()),
        "pnl_per_year": float(pnl.sum() / years),
        "sharpe": sharpe,
        "max_drawdown": float(dd.min()),
        "worst_day": float(pnl.min()),
        "best_day": float(pnl.max()),
        "pct_win_days": float((pnl > 0).mean()),
    }
