#!/usr/bin/env python3
"""Run the full research pipeline on downloaded data.

For each candidate strategy x instrument:
  1. Walk-forward backtest (net of costs).
  2. Cost stress (2x slippage, 2x commission).
  3. Monte Carlo through prop-firm rules: P(bust), P(pass eval),
     P(>= 9 payout months of the target size in 12 months).

Prints a ranked table and writes reports/research_summary.md. Nothing is
filtered to look good: every tested combination is reported, including
the failures.
"""

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from propquant.data import build_continuous, load_contract_bars
from propquant.engine import run_backtest
from propquant.instruments import INSTRUMENTS, Instrument
from propquant.prop_rules import FIRMS
from propquant.strategies.meanrev import IndexMeanReversion
from propquant.strategies.tsmom import TSMomentum
from propquant.validation import monte_carlo_prop, summarize_daily

FIRM = FIRMS["topstep_50k"]
PAYOUT_TARGET = 2_000.0          # 4% of $50k nominal, monthly
TARGET_MONTHS = 9


def candidates(inst: Instrument):
    pv = inst.point_value
    yield ("tsmom_100d", TSMomentum(100, 40, daily_risk_dollars=250,
                                    point_value=pv))
    yield ("tsmom_50d", TSMomentum(50, 40, daily_risk_dollars=250,
                                   point_value=pv))
    yield ("tsmom_200d_long", TSMomentum(200, 40, daily_risk_dollars=250,
                                         point_value=pv, long_only=True))
    if inst.symbol in ("ES", "MES", "NQ", "MNQ"):
        yield ("meanrev_rsi3", IndexMeanReversion(point_value=pv,
                                                  daily_risk_dollars=250))


def stress_instrument(inst: Instrument) -> Instrument:
    return replace(inst, slippage_ticks=inst.slippage_ticks * 2,
                   commission_rt=inst.commission_rt * 2)


def main():
    rows = []
    for sym in ("MES", "MNQ", "MCL", "MGC", "ZN", "6E"):
        # micros trade off the parent's price series; use parent data
        data_root = {"MES": "ES", "MNQ": "NQ", "MCL": "CL",
                     "MGC": "GC"}.get(sym, sym)
        inst = INSTRUMENTS[sym]
        try:
            per_contract = load_contract_bars(data_root)
        except FileNotFoundError as e:
            print(f"SKIP {sym}: {e}")
            continue
        bars = build_continuous(per_contract)[["open", "high", "low",
                                               "close"]]
        # build two independent strategy objects per candidate so the
        # stress run never reuses mutated strategy state
        base_runs = dict(candidates(inst))
        stress_runs = dict(candidates(inst))
        for name in base_runs:
            res = run_backtest(bars, base_runs[name], inst)
            stats = summarize_daily(res.daily)
            res_stress = run_backtest(bars, stress_runs[name],
                                      stress_instrument(inst))
            mc = monte_carlo_prop(res.daily, FIRM, PAYOUT_TARGET,
                                  target_months=TARGET_MONTHS)
            rows.append({
                "instrument": sym, "strategy": name, **stats,
                "stress_total_pnl": res_stress.total_pnl,
                "p_bust": mc.p_bust, "p_pass_eval": mc.p_pass_eval,
                "p_9of12_payouts": mc.p_target_months,
                "median_payout_months": mc.median_payout_months,
            })
            print(f"{sym:4s} {name:18s} pnl/yr ${stats['pnl_per_year']:>9,.0f} "
                  f"sharpe {stats['sharpe']:5.2f} "
                  f"P(bust) {mc.p_bust:5.1%} "
                  f"P(9/12 payouts) {mc.p_target_months:5.1%}")

    if rows:
        df = pd.DataFrame(rows).sort_values("p_9of12_payouts",
                                            ascending=False)
        out = Path(__file__).resolve().parent.parent / "reports"
        out.mkdir(exist_ok=True)
        (out / "research_summary.md").write_text(
            "# Research summary (auto-generated, unfiltered)\n\n"
            f"Firm rules: {FIRM.name}; payout target "
            f"${PAYOUT_TARGET:,.0f}/month; goal {TARGET_MONTHS}/12 months.\n\n"
            + df.to_markdown(index=False, floatfmt=".3f"))
        print(f"\nwrote {out / 'research_summary.md'}")


if __name__ == "__main__":
    main()
