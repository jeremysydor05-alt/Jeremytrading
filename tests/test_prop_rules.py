"""Prop-firm rule simulator tests with hand-worked scenarios."""

import pandas as pd
import pytest

from propquant.prop_rules import (FIRMS, PropRules, TrailMode,
                                  simulate_account)


def make_daily(pnls, min_exc=None, max_exc=None, start="2024-01-01"):
    idx = pd.bdate_range(start, periods=len(pnls))
    df = pd.DataFrame({"pnl": pnls}, index=idx)
    df["min_excursion"] = min_exc if min_exc is not None else df["pnl"].clip(upper=0)
    df["max_excursion"] = max_exc if max_exc is not None else df["pnl"].clip(lower=0)
    return df


RULES = PropRules(name="test", account_size=50_000, eval_profit_target=3_000,
                  max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
                  daily_loss_limit=1_000, trail_stops_at_initial=True,
                  consistency_pct=None)


def test_bust_on_touching_floor():
    out = simulate_account(make_daily([-500, -800, -800]), RULES)
    # cumulative: -500, -1300, then -1300-800 = -2100 <= -2000 -> bust
    assert out.busted and out.bust_date is not None


def test_trailing_floor_exact():
    daily = make_daily([750, 750, -1900], min_exc=[0, 0, -1900])
    r = PropRules(**{**RULES.__dict__, "daily_loss_limit": None})
    out = simulate_account(daily, r)
    assert not out.busted          # dips to -400, floor is -500
    daily2 = make_daily([750, 750, -2100], min_exc=[0, 0, -2100])
    out2 = simulate_account(daily2, r)
    assert out2.busted             # dips to -600 through the -500 floor


def test_floor_locks_at_initial():
    # +2500 profit: floor would be +500, but locks at 0 (initial balance)
    daily = make_daily([2500, -2400], min_exc=[0, -2400])
    r = PropRules(**{**RULES.__dict__, "daily_loss_limit": None})
    out = simulate_account(daily, r)
    # balance 2500, floor locked at 0; dip to 100 -> survives
    assert not out.busted


def test_intraday_trailing_uses_max_excursion():
    # Apex-style: intraday peak +2600 raises floor to +100 (capped at 0
    # by trail_stops_at_initial), so a fall back to +50 busts... capped
    # floor = 0 -> fall to -100 busts.
    daily = make_daily([0, -100], min_exc=[0, -100], max_exc=[2600, 0])
    r = PropRules(**{**RULES.__dict__, "trail_mode": TrailMode.INTRADAY,
                     "daily_loss_limit": None})
    out = simulate_account(daily, r)
    assert out.busted


def test_eval_pass_and_payouts():
    # steady +150/day for 3 months ≈ +3150/month
    pnls = [150.0] * 63
    out = simulate_account(make_daily(pnls), RULES,
                           monthly_payout_target=2000, payout_buffer=500)
    assert out.passed_eval
    assert out.payout_months() >= 2
    assert out.total_paid_out >= 4000


def test_consistency_rule_blocks_payout():
    r = PropRules(**{**RULES.__dict__, "consistency_pct": 0.5,
                     "daily_loss_limit": None})
    # one huge day dominates the month -> no payout allowed
    pnls = [3000.0] + [10.0] * 21
    out = simulate_account(make_daily(pnls), r, monthly_payout_target=1000)
    assert out.passed_eval
    assert out.payout_months() == 0


def test_daily_loss_limit_caps_day():
    daily = make_daily([-1500], min_exc=[-1500])
    out = simulate_account(daily, RULES)
    assert out.daily_limit_hits == 1
    assert out.final_balance == pytest.approx(-1000)  # flattened at limit


def test_firm_presets_load():
    assert set(FIRMS) >= {"topstep_50k", "topstep_100k", "apex_50k"}


def test_policy_simulator_hand_scenario():
    from propquant.prop_rules import (PropRules, RiskPolicy, TrailMode,
                                      simulate_account_policy)
    rules = PropRules(name="t", account_size=50_000, eval_profit_target=3_000,
                      max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
                      daily_loss_limit=None, trail_stops_at_initial=True,
                      consistency_pct=None)
    policy = RiskPolicy(kappa=1.0, k_min=0.25, k_max=8.0, buffer=1_000.0)
    daily = pd.DataFrame(
        {"pnl": [1000.0, 2000.0, -500.0, -800.0, -2000.0],
         "min_excursion": [-200.0, -100.0, -600.0, -900.0, -2200.0],
         "max_excursion": [1200.0, 2100.0, 0.0, 0.0, 0.0]},
        index=pd.to_datetime(["2024-01-29", "2024-01-30", "2024-01-31",
                              "2024-02-01", "2024-02-02"]))
    out = simulate_account_policy(daily, rules, policy,
                                  monthly_payout_target=500.0)
    # d1: k=1 -> bal 1000, floor -1000; d2: k=1 -> bal 3000, floor 0, eval
    # passed; d3: budget 3000, k=1.5 -> pnl -750, bal 2250; month-end payout
    # 500 leaves 1750 >= floor+buffer -> paid. d4: k=0.875 -> bal 1050.
    # d5: budget 1050, k=0.525 -> min_exc -1155 breaches floor 0 -> bust.
    assert out.passed_eval
    assert len(out.payouts) == 1 and out.payouts[0][1] == 500.0
    assert out.busted and str(out.bust_date.date()) == "2024-02-02"
    assert out.final_balance == 0.0  # floor at bust


def test_daily_circuit_breaker_caps_loss_and_excursion():
    from propquant.prop_rules import (PropRules, RiskPolicy, TrailMode,
                                      simulate_account_policy)
    rules = PropRules(name="t", account_size=50_000, eval_profit_target=3_000,
                      max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
                      daily_loss_limit=None, trail_stops_at_initial=True,
                      consistency_pct=None)
    # one huge losing day that would otherwise bust the account outright
    daily = pd.DataFrame(
        {"pnl": [-1_900.0], "min_excursion": [-1_900.0],
         "max_excursion": [0.0]},
        index=pd.to_datetime(["2024-03-01"]))

    # without a breaker: cushion 2000, k=1, dip -1900 -> survives barely
    no_brake = simulate_account_policy(
        daily, rules, RiskPolicy(kappa=1.0, buffer=0.0), 0.0)
    assert not no_brake.busted
    assert no_brake.final_balance == pytest.approx(-1_900.0)

    # with a 20% breaker: trigger = 0.2 * 2000 = 400, capped at
    # -400 * 1.25 = -500. The day's loss stops there.
    braked = simulate_account_policy(
        daily, rules,
        RiskPolicy(kappa=1.0, buffer=0.0, daily_stop_frac=0.2), 0.0)
    assert not braked.busted
    assert braked.final_balance == pytest.approx(-500.0)


def test_daily_breaker_never_worsens_a_shallow_day():
    from propquant.prop_rules import (PropRules, RiskPolicy, TrailMode,
                                      simulate_account_policy)
    rules = PropRules(name="t", account_size=50_000, eval_profit_target=3_000,
                      max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
                      daily_loss_limit=None, trail_stops_at_initial=True,
                      consistency_pct=None)
    # dip just past the trigger (-420) but shallower than the overshoot
    # cap (-500): the day must be left exactly as it was.
    daily = pd.DataFrame(
        {"pnl": [-420.0], "min_excursion": [-420.0], "max_excursion": [0.0]},
        index=pd.to_datetime(["2024-03-01"]))
    out = simulate_account_policy(
        daily, rules,
        RiskPolicy(kappa=1.0, buffer=0.0, daily_stop_frac=0.2), 0.0)
    assert out.final_balance == pytest.approx(-420.0)


def test_breaker_floor_keeps_bust_possible():
    """The circuit breaker must not make busting mathematically impossible.

    Without a single-trade floor, a cushion-proportional loss cap shrinks
    with the cushion and the account survives any losing streak. With the
    floor, a long enough streak at minimum size still busts.
    """
    from propquant.prop_rules import (PropRules, RiskPolicy, TrailMode,
                                      simulate_account_policy)
    rules = PropRules(name="t", account_size=50_000, eval_profit_target=3_000,
                      max_trailing_dd=2_000, trail_mode=TrailMode.EOD,
                      daily_loss_limit=None, trail_stops_at_initial=True,
                      consistency_pct=None)
    # 400 consecutive maximally-bad days
    n = 400
    daily = pd.DataFrame(
        {"pnl": [-10_000.0] * n, "min_excursion": [-10_000.0] * n,
         "max_excursion": [0.0] * n},
        index=pd.bdate_range("2024-01-01", periods=n))

    no_floor = simulate_account_policy(
        daily, rules,
        RiskPolicy(kappa=1.0, k_min=0.25, buffer=0.0, daily_stop_frac=0.2,
                   base_trade_risk=0.0), 0.0)
    assert not no_floor.busted        # the artifact this floor exists to kill

    with_floor = simulate_account_policy(
        daily, rules,
        RiskPolicy(kappa=1.0, k_min=0.25, buffer=0.0, daily_stop_frac=0.2,
                   base_trade_risk=300.0), 0.0)
    assert with_floor.busted
