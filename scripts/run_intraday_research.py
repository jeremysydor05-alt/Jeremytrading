#!/usr/bin/env python3
"""Intraday strategy screen under prop-firm rules.

Protocol (fixed before results were seen, to prevent self-deception):
  1. Build/cache the 1-minute continuous series for ES and NQ.
  2. Screen all candidate configs on the IN-SAMPLE window (2019-2023)
     only. Report every config, winners and losers alike.
  3. Only configs that clear the in-sample bar (positive net P&L, enough
     trades to matter) may be evaluated on the 2024+ hold-out — and that
     evaluation happens once, in the validation script, not here.

Usage:
    python scripts/run_intraday_research.py [--full]   # --full = all data
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS
from propquant.intraday import build_intraday_continuous, run_intraday
from propquant.strategies.intraday_lib import (ORB, GapFade, MiddayMomentum,
                                               VwapReversion)
from propquant.validation import summarize_daily

IS_END = "2024-01-01"          # in-sample / hold-out split, fixed a priori


def load_cont_1m(root: str) -> pd.DataFrame:
    cache = DATA_DIR / f"{root}_1m_cont.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    raw = pd.read_parquet(DATA_DIR / f"{root}_1m.parquet")
    print(f"building {root} continuous 1m series ({len(raw):,} raw rows)...",
          flush=True)
    cont = build_intraday_continuous(raw)
    cont.to_parquet(cache)
    print(f"  cached {cache} ({len(cont):,} rows, "
          f"{cont['day'].nunique()} sessions)")
    return cont


def candidates(pv: float, risk: float = 300.0):
    for om in (5, 15, 30):
        yield (f"orb{om}", ORB(pv, open_minutes=om, risk_dollars=risk))
        yield (f"orb{om}_2R", ORB(pv, open_minutes=om, risk_dollars=risk,
                                  target_r=2.0))
        yield (f"orb{om}_rev", ORB(pv, open_minutes=om, risk_dollars=risk,
                                   allow_reverse=True))
    yield ("orb15_long", ORB(pv, open_minutes=15, risk_dollars=risk,
                             direction="long"))
    yield ("orb15_stopatr", ORB(pv, open_minutes=15, risk_dollars=risk,
                                stop_atr=0.35))
    yield ("orb30_rangeflt", ORB(pv, open_minutes=30, risk_dollars=risk,
                                 min_range_atr=0.10, max_range_atr=0.50))
    yield ("vwap_rev_050", VwapReversion(pv, entry_atr=0.50, stop_atr=0.50,
                                         risk_dollars=risk))
    yield ("vwap_rev_075", VwapReversion(pv, entry_atr=0.75, stop_atr=0.50,
                                         risk_dollars=risk))
    yield ("vwap_rev_long", VwapReversion(pv, entry_atr=0.50, stop_atr=0.50,
                                          risk_dollars=risk,
                                          direction="long"))
    yield ("midday_mom", MiddayMomentum(pv, stop_atr=0.50,
                                        risk_dollars=risk))
    yield ("midday_mom_s10", MiddayMomentum(pv, stop_atr=1.0,
                                            risk_dollars=risk))
    yield ("gap_fade", GapFade(pv, risk_dollars=risk))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true",
                    help="run on ALL data (validation only!)")
    args = ap.parse_args()

    rows = []
    for sym, root in (("MES", "ES"), ("MNQ", "NQ")):
        inst = INSTRUMENTS[sym]
        cont = load_cont_1m(root)
        if not args.full:
            cont = cont[cont.index < pd.Timestamp(IS_END,
                                                  tz="America/Chicago")]
        for name, strat in candidates(inst.point_value):
            t0 = time.time()
            daily = run_intraday(cont, strat, inst)
            stats = summarize_daily(daily)
            tpd = float(daily["n_trades"].mean())
            rows.append({"instrument": sym, "strategy": name, **stats,
                         "trades_per_day": tpd})
            print(f"{sym:4s} {name:16s} pnl/yr ${stats['pnl_per_year']:>9,.0f}"
                  f" sharpe {stats['sharpe']:6.2f}"
                  f" maxDD ${stats['max_drawdown']:>8,.0f}"
                  f" worst day ${stats['worst_day']:>7,.0f}"
                  f" trades/d {tpd:4.1f}"
                  f" [{time.time() - t0:4.1f}s]", flush=True)

    df = pd.DataFrame(rows).sort_values(["instrument", "sharpe"],
                                        ascending=[True, False])
    out = Path(__file__).resolve().parent.parent / "reports"
    out.mkdir(exist_ok=True)
    tag = "full" if args.full else "insample"
    path = out / f"intraday_screen_{tag}.md"
    path.write_text(f"# Intraday screen ({tag}, unfiltered)\n\n"
                    + df.to_markdown(index=False, floatfmt=".2f"))
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
