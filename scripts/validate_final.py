#!/usr/bin/env python3
"""FINAL validation: the one scripted look at the 2024+ hold-out.

Runs the frozen strategy legs (see LEGS) over the full 2019-2026 data,
reports in-sample vs hold-out performance per leg and for the equal-risk
portfolio, re-runs everything at 2x costs, and pushes the portfolio's
daily P&L through the prop-account policy Monte Carlo for several firms
and risk settings.

This script is run ONCE per frozen portfolio definition, per the
protocol in RESEARCH_LOG.md. Its full output is committed unedited.
"""

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS
from propquant.intraday import run_intraday
from propquant.prop_rules import FIRMS, RiskPolicy
from propquant.strategies.intraday_lib import ORB
from propquant.validation import monte_carlo_policy, summarize_daily

OOS_START = pd.Timestamp("2024-01-01", tz="America/Chicago")

# ---- frozen legs (filled ONLY from in-sample evidence) --------------------
# name -> (micro instrument, data root, ORB kwargs, flat_minute)
LEGS = {
    # RTH leg: 5-minute opening range, traded only with the overnight gap
    # direction and the 20-day trend.
    "MNQ_rth_orb5": (
        "MNQ", "NQ_1m_cont",
        dict(open_minutes=5, gap_mode="with", trend_mode="with",
             stop_atr=0.35, risk_dollars=300, max_contracts=60),
        14 * 60 + 55),
    # European-session leg: 30-minute opening range from 02:00 CT, trend
    # aligned, flat by 07:30 CT. Uncorrelated with the RTH leg in-sample
    # (rho = -0.01).
    "MNQ_eu_orb30": (
        "MNQ", "NQ_1m_eu",
        dict(open_minutes=30, trend_mode="with", session_open=2 * 60,
             entry_cutoff=6 * 60, exit_minute=7 * 60 + 30,
             risk_dollars=300, max_contracts=60),
        7 * 60 + 30),
}


def leg_daily(sym: str, series: str, kw: dict, flat_minute: int,
              cost_mult: float = 1.0) -> pd.DataFrame:
    inst = INSTRUMENTS[sym]
    if cost_mult != 1.0:
        inst = replace(inst, slippage_ticks=inst.slippage_ticks * cost_mult,
                       commission_rt=inst.commission_rt * cost_mult)
    cont = pd.read_parquet(DATA_DIR / f"{series}.parquet")
    strat = ORB(inst.point_value, **kw)
    return run_intraday(cont, strat, inst, flat_minute=flat_minute)


def show(tag: str, d: pd.DataFrame):
    st = summarize_daily(d)
    print(f"  {tag:22s} days {st['days']:5d}  pnl/yr ${st['pnl_per_year']:>8,.0f}"
          f"  sharpe {st['sharpe']:5.2f}  maxDD ${st['max_drawdown']:>8,.0f}"
          f"  worst day ${st['worst_day']:>7,.0f}")


def main():
    legs = {}
    legs_stress = {}
    for name, (sym, root, kw, flat) in LEGS.items():
        legs[name] = leg_daily(sym, root, kw, flat)
        legs_stress[name] = leg_daily(sym, root, kw, flat, cost_mult=2.0)

    print("=" * 78)
    print("PER-LEG: in-sample (2019-2023) vs HOLD-OUT (2024+), net of costs")
    print("=" * 78)
    for name, d in legs.items():
        print(name)
        show("in-sample", d[d.index < OOS_START.tz_localize(None)])
        show("HOLD-OUT", d[d.index >= OOS_START.tz_localize(None)])
        show("2x costs, hold-out",
             legs_stress[name][legs_stress[name].index
                               >= OOS_START.tz_localize(None)])

    # ---- equal-risk portfolio: sum of leg daily P&L ----------------------
    all_days = sorted(set().union(*[set(d.index) for d in legs.values()]))
    port = pd.DataFrame(index=pd.DatetimeIndex(all_days))
    for col in ("pnl", "min_excursion", "max_excursion"):
        port[col] = sum(d[col].reindex(port.index).fillna(0.0)
                        for d in legs.values())
    # note: summing min_excursions across legs assumes worst moments
    # coincide — conservative for the drawdown/DLL checks.
    port_stress = pd.DataFrame(index=port.index)
    for col in ("pnl", "min_excursion", "max_excursion"):
        port_stress[col] = sum(d[col].reindex(port.index).fillna(0.0)
                               for d in legs_stress.values())

    print("=" * 78)
    print("PORTFOLIO (equal-risk sum)")
    print("=" * 78)
    show("in-sample", port[port.index < OOS_START.tz_localize(None)])
    show("HOLD-OUT", port[port.index >= OOS_START.tz_localize(None)])
    show("full period", port)
    show("full 2x costs", port_stress)
    yearly = port["pnl"].groupby(port.index.year).sum()
    print("  yearly: ", {int(y): f"${v:,.0f}" for y, v in yearly.items()})

    # ---- prop-account policy Monte Carlo ---------------------------------
    print("=" * 78)
    print("POLICY MONTE CARLO (block bootstrap, 15-month horizon, 2000 sims)")
    print("payout target = 4% of nominal/month; steady = months 4-15")
    print("=" * 78)
    for firm_key, payout in (("topstep_50k", 2000.0),
                             ("apex_50k", 2000.0)):
        rules = FIRMS[firm_key]
        for kappa in (0.5, 1.0, 2.0, 3.0):
            pol = RiskPolicy(kappa=kappa, k_min=0.25, k_max=8.0,
                             buffer=2000.0, daily_stop_frac=0.20,
                             daily_stop_overshoot=1.5,
                             base_trade_risk=300.0)
            for tag, dd in (("full", port),
                            ("holdout",
                             port[port.index >= OOS_START.tz_localize(None)])):
                mc = monte_carlo_policy(dd, rules, pol, payout, n_sims=2000)
                print(f"{firm_key:13s} k={kappa:4.2f} {tag:7s}"
                      f"  P(bust) {mc.p_bust_15m:5.1%}"
                      f"  P(pass) {mc.p_pass_eval:5.1%}"
                      f"  P(9/12 strict) {mc.p_strict:5.1%}"
                      f"  P(9/12 steady) {mc.p_steady:5.1%}"
                      f"  medPaid ${mc.median_total_paid:>7,.0f}",
                      flush=True)


if __name__ == "__main__":
    main()
