"""Prop-firm account rule simulation.

Models the rule sets of major futures prop firms (Topstep, Apex, etc.)
against a daily P&L stream: trailing max drawdown (end-of-day or
intraday), daily loss limits, evaluation profit targets, consistency
rules, and monthly payout extraction.

The key honesty point this module enforces: a "$50,000" prop account is
not $50,000 of capital. The real capital at risk is the trailing
drawdown (e.g. $2,000). Any payout expectation must be judged against
that number, and against the probability of busting the account.
"""

from dataclasses import dataclass, field
from enum import Enum

import numpy as np
import pandas as pd


class TrailMode(Enum):
    EOD = "eod"            # drawdown trails end-of-day balance highs (Topstep)
    INTRADAY = "intraday"  # drawdown trails intraday equity highs (Apex)


@dataclass(frozen=True)
class PropRules:
    name: str
    account_size: float          # nominal account size ($)
    eval_profit_target: float    # profit needed to pass evaluation ($)
    max_trailing_dd: float       # trailing max drawdown ($)
    trail_mode: TrailMode
    daily_loss_limit: float | None   # None = no daily loss limit
    trail_stops_at_initial: bool     # True: DD floor locks at initial balance
                                     # once high-water >= initial + max_dd
    consistency_pct: float | None    # max share of profit from best day
                                     # required at payout (e.g. 0.5), or None
    min_trading_days_eval: int = 2


# Rule sets as published mid-2025/2026. VERIFY against the firm's current
# terms before going live — firms change these frequently.
FIRMS: dict[str, PropRules] = {
    "topstep_50k": PropRules(
        name="Topstep 50K Combine",
        account_size=50_000, eval_profit_target=3_000,
        max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
        daily_loss_limit=1_000, trail_stops_at_initial=True,
        consistency_pct=0.50,
    ),
    "topstep_100k": PropRules(
        name="Topstep 100K Combine",
        account_size=100_000, eval_profit_target=6_000,
        max_trailing_dd=3_000, trail_mode=TrailMode.EOD,
        daily_loss_limit=2_000, trail_stops_at_initial=True,
        consistency_pct=0.50,
    ),
    "topstep_150k": PropRules(
        name="Topstep 150K Combine",
        account_size=150_000, eval_profit_target=9_000,
        max_trailing_dd=4_500, trail_mode=TrailMode.EOD,
        daily_loss_limit=3_000, trail_stops_at_initial=True,
        consistency_pct=0.50,
    ),
    "apex_50k": PropRules(
        name="Apex 50K Full",
        account_size=50_000, eval_profit_target=3_000,
        max_trailing_dd=2_500, trail_mode=TrailMode.INTRADAY,
        daily_loss_limit=None, trail_stops_at_initial=True,
        consistency_pct=0.30,
    ),
}


@dataclass
class AccountOutcome:
    busted: bool
    bust_date: pd.Timestamp | None
    passed_eval: bool
    eval_pass_date: pd.Timestamp | None
    final_balance: float
    payouts: list[tuple[pd.Timestamp, float]] = field(default_factory=list)
    daily_limit_hits: int = 0

    @property
    def total_paid_out(self) -> float:
        return sum(p for _, p in self.payouts)

    def payout_months(self) -> int:
        return len(self.payouts)


def simulate_account(
    daily: pd.DataFrame,
    rules: PropRules,
    monthly_payout_target: float = 0.0,
    payout_buffer: float = 0.0,
) -> AccountOutcome:
    """Run a daily P&L stream through a prop account's rule set.

    Parameters
    ----------
    daily : DataFrame indexed by date with columns:
        pnl       : net P&L for the day ($)
        min_excursion : worst intraday open-equity dip during the day ($,
                    <= 0, relative to the day's starting balance). Used for
                    intraday trailing DD and daily-loss-limit checks.
        max_excursion : best intraday open-equity peak ($, >= 0). Used for
                    intraday trailing high-water marks.
    rules : PropRules
    monthly_payout_target : withdraw this much at each month end if the
        account balance allows it (balance stays above the DD floor +
        payout_buffer after withdrawal). 0 disables payouts.
    payout_buffer : extra cushion required above the DD floor to take a
        payout.

    Notes
    -----
    - Evaluation phase and funded phase are simulated with the same DD
      rules (this is how Topstep/Apex funded accounts work: same trailing
      DD carries into the funded account).
    - Payouts do not reduce the DD floor (conservative: matches firms
      where the floor stays put after withdrawal).
    """
    balance = 0.0                       # P&L relative to initial balance
    high_water = 0.0
    floor = -rules.max_trailing_dd      # bust if balance touches floor
    out = AccountOutcome(False, None, False, None, 0.0)
    trading_days_seen = 0
    cur_month = None
    daily_pnls_since_payout: list[float] = []

    for date, row in daily.iterrows():
        pnl = float(row["pnl"])
        min_exc = float(row.get("min_excursion", min(pnl, 0.0)))
        max_exc = float(row.get("max_excursion", max(pnl, 0.0)))
        trading_days_seen += 1

        # --- daily loss limit: worst intraday dip vs day-start balance
        if rules.daily_loss_limit is not None and -min_exc >= rules.daily_loss_limit:
            out.daily_limit_hits += 1
            # Firm flattens you at the limit: cap the day's loss there.
            pnl = max(pnl, -rules.daily_loss_limit)
            min_exc = -rules.daily_loss_limit

        # --- intraday bust check (both modes bust on touching the floor
        #     intraday; the modes differ in how the floor *trails*)
        if balance + min_exc <= floor:
            out.busted = True
            out.bust_date = date
            out.final_balance = floor
            return out

        # --- update balance and trailing floor
        if rules.trail_mode is TrailMode.INTRADAY:
            high_water = max(high_water, balance + max_exc)
        balance += pnl
        if rules.trail_mode is TrailMode.EOD:
            high_water = max(high_water, balance)

        new_floor = high_water - rules.max_trailing_dd
        if rules.trail_stops_at_initial:
            new_floor = min(new_floor, 0.0)  # floor never rises above initial
        floor = max(floor, new_floor)

        daily_pnls_since_payout.append(pnl)

        # --- evaluation pass check
        if (not out.passed_eval
                and balance >= rules.eval_profit_target
                and trading_days_seen >= rules.min_trading_days_eval):
            out.passed_eval = True
            out.eval_pass_date = date

        # --- month-end payout attempt
        month = (date.year, date.month)
        if cur_month is None:
            cur_month = month
        if month != cur_month:
            cur_month = month
        # payout evaluated on last row of each month
        is_month_end = (
            daily.index.get_loc(date) == len(daily) - 1
            or (daily.index[daily.index.get_loc(date) + 1].month != date.month)
        )
        if (is_month_end and out.passed_eval and monthly_payout_target > 0):
            after = balance - monthly_payout_target
            consistency_ok = True
            if rules.consistency_pct is not None and daily_pnls_since_payout:
                gross = sum(p for p in daily_pnls_since_payout if p > 0)
                best = max(daily_pnls_since_payout)
                consistency_ok = gross > 0 and best / gross <= rules.consistency_pct
            if after >= floor + payout_buffer and consistency_ok:
                out.payouts.append((date, monthly_payout_target))
                balance = after
                daily_pnls_since_payout = []

    out.final_balance = balance
    return out


@dataclass(frozen=True)
class RiskPolicy:
    """Cushion-scaled sizing + buffer-first payout policy.

    The daily P&L stream is assumed linear in per-trade risk (contract
    rounding ignored — an approximation, stated in reports). Each day
    trades at `k` x base risk where

        k = clip(kappa * (balance - floor) / max_trailing_dd, k_min, k_max)

    i.e. risk is proportional to the *actual* remaining distance to the
    bust line. Payouts are taken at month end only once the eval is
    passed AND the post-payout balance retains `buffer` above the floor.
    """
    kappa: float = 1.0        # aggressiveness: risk multiple per DD-unit
    k_min: float = 0.25       # never trade below this multiple of base
    k_max: float = 8.0        # cap (also caps broker position limits)
    buffer: float = 2_000.0   # retained cushion required after a payout
    daily_stop_frac: float | None = None
    """Self-imposed daily circuit breaker: stop trading for the day once
    open equity is down this fraction of the *remaining cushion*
    (balance - floor). None disables it.

    Modelled by capping the day's loss when the intraday excursion
    breaches the level, with `daily_stop_overshoot` extra to account for
    the fact that you cannot always exit exactly at the trigger (gaps,
    slippage on the flatten). The overshoot keeps this conservative.
    """
    daily_stop_overshoot: float = 1.25
    base_trade_risk: float = 0.0
    """Dollar risk of ONE trade at base sizing (k = 1).

    Without this the circuit breaker is a Zeno's paradox: a loss cap
    proportional to the remaining cushion shrinks as the cushion shrinks,
    so the account can never actually bust. In reality you cannot size
    below one contract, and you cannot stop out mid-trade before your
    stop is hit — so the effective daily cap is floored at the current
    size's single-trade risk (k * base_trade_risk). Set this to the
    strategy's per-trade risk or the breaker's bust numbers are fiction.
    """


def simulate_account_policy(
    daily: pd.DataFrame,
    rules: PropRules,
    policy: RiskPolicy,
    monthly_payout_target: float,
) -> AccountOutcome:
    """simulate_account with cushion-proportional risk scaling.

    `daily` holds base-risk pnl/min_excursion/max_excursion columns; each
    day's row is scaled by that day's k before the rules are applied.
    """
    balance = 0.0
    high_water = 0.0
    floor = -rules.max_trailing_dd
    out = AccountOutcome(False, None, False, None, 0.0)
    trading_days_seen = 0
    daily_pnls_since_payout: list[float] = []
    n = len(daily)
    dates = daily.index
    pnl_a = daily["pnl"].to_numpy(float)
    lo_a = daily["min_excursion"].to_numpy(float)
    hi_a = daily["max_excursion"].to_numpy(float)

    for idx in range(n):
        date = dates[idx]
        budget = balance - floor
        k = min(max(policy.kappa * budget / rules.max_trailing_dd,
                    policy.k_min), policy.k_max)
        pnl = pnl_a[idx] * k
        min_exc = lo_a[idx] * k
        max_exc = hi_a[idx] * k
        trading_days_seen += 1

        # --- self-imposed daily circuit breaker (before the firm's DLL)
        if policy.daily_stop_frac is not None:
            trigger = max(policy.daily_stop_frac * budget,
                          k * policy.base_trade_risk)
            if trigger > 0 and -min_exc >= trigger:
                # you flatten at the trigger, so neither the realized loss
                # nor the equity dip goes beyond it (plus the overshoot).
                # max_exc is left untouched: the day's peak may have
                # happened before the breaker fired, and leaving it high
                # is the conservative choice for intraday-trailing firms.
                capped = -trigger * policy.daily_stop_overshoot
                pnl = max(pnl, capped)
                min_exc = max(min_exc, capped)

        if rules.daily_loss_limit is not None \
                and -min_exc >= rules.daily_loss_limit:
            out.daily_limit_hits += 1
            pnl = max(pnl, -rules.daily_loss_limit)
            min_exc = -rules.daily_loss_limit

        if balance + min_exc <= floor:
            out.busted = True
            out.bust_date = date
            out.final_balance = floor
            return out

        if rules.trail_mode is TrailMode.INTRADAY:
            high_water = max(high_water, balance + max_exc)
        balance += pnl
        if rules.trail_mode is TrailMode.EOD:
            high_water = max(high_water, balance)
        new_floor = high_water - rules.max_trailing_dd
        if rules.trail_stops_at_initial:
            new_floor = min(new_floor, 0.0)
        floor = max(floor, new_floor)

        daily_pnls_since_payout.append(pnl)

        if (not out.passed_eval
                and balance >= rules.eval_profit_target
                and trading_days_seen >= rules.min_trading_days_eval):
            out.passed_eval = True
            out.eval_pass_date = date

        is_month_end = (idx == n - 1 or dates[idx + 1].month != date.month)
        if is_month_end and out.passed_eval and monthly_payout_target > 0:
            after = balance - monthly_payout_target
            consistency_ok = True
            if rules.consistency_pct is not None and daily_pnls_since_payout:
                gross = sum(p for p in daily_pnls_since_payout if p > 0)
                best = max(daily_pnls_since_payout)
                consistency_ok = (gross > 0
                                  and best / gross <= rules.consistency_pct)
            if after >= floor + policy.buffer and consistency_ok:
                out.payouts.append((date, monthly_payout_target))
                balance = after
                daily_pnls_since_payout = []

    out.final_balance = balance
    return out
