#!/usr/bin/env python3
"""In-sample ORB-family screen for non-equity morning sessions.

Session windows are each market's liquid US morning, fixed a priori
(pit-open to settlement, CT), not tuned: CL 08:00-13:30, GC 07:20-12:30,
ZN 07:20-14:00, 6E 07:00-14:00. Screen window: 2019-2023 only.

Usage: python scripts/screen_sessions.py CL GC [ZN 6E]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from propquant.data import DATA_DIR
from propquant.instruments import INSTRUMENTS
from propquant.intraday import build_intraday_continuous, run_intraday
from propquant.strategies.intraday_lib import ORB
from propquant.validation import summarize_daily

IS_END = "2024-01-01"

# (session_start, session_end, ORB session_open minute, flat minute, micro)
SESSIONS = {
    "CL": ("08:00", "13:35", 8 * 60, 13 * 60 + 25, "MCL"),
    "GC": ("07:20", "12:35", 7 * 60 + 20, 12 * 60 + 25, "MGC"),
    "ZN": ("07:20", "14:05", 7 * 60 + 20, 13 * 60 + 55, "ZN"),
    "6E": ("07:00", "14:05", 7 * 60, 13 * 60 + 55, "6E"),
}


def load_session_cont(root: str) -> pd.DataFrame:
    start, end, _, _, _ = SESSIONS[root]
    cache = DATA_DIR / f"{root}_1m_cont.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    raw = pd.read_parquet(DATA_DIR / f"{root}_1m.parquet")
    print(f"building {root} session continuous ({len(raw):,} rows)...",
          flush=True)
    cont = build_intraday_continuous(raw, start=start, end=end)
    cont.to_parquet(cache)
    print(f"  cached {cache} ({len(cont):,} rows, "
          f"{cont['day'].nunique()} sessions)")
    return cont


def main():
    roots = sys.argv[1:] or ["CL", "GC"]
    rows = []
    for root in roots:
        _, _, sess_open, flat_min, micro = SESSIONS[root]
        inst = INSTRUMENTS[micro]
        cont = load_session_cont(root)
        cont = cont[cont.index < pd.Timestamp(IS_END, tz="America/Chicago")]
        entry_cutoff = sess_open + (flat_min - sess_open) * 2 // 3
        for om in (5, 15, 30):
            for fn, fkw in {"plain": {}, "gapw": dict(gap_mode="with"),
                            "trendw": dict(trend_mode="with"),
                            "gapw_trendw": dict(gap_mode="with",
                                                trend_mode="with"),
                            "stopatr": dict(stop_atr=0.35),
                            "gapw_stopatr": dict(gap_mode="with",
                                                 stop_atr=0.35)}.items():
                s = ORB(inst.point_value, open_minutes=om, risk_dollars=300,
                        session_open=sess_open, entry_cutoff=entry_cutoff,
                        max_contracts=60, **fkw)
                d = run_intraday(cont, s, inst, flat_minute=flat_min)
                st = summarize_daily(d)
                rows.append({"root": root, "om": om, "filt": fn,
                             "pnl_yr": st["pnl_per_year"],
                             "sharpe": st["sharpe"],
                             "maxdd": st["max_drawdown"],
                             "tpd": float(d["n_trades"].mean())})
                r = rows[-1]
                print(f"{root} orb{om:2d} {fn:13s} pnl/yr ${r['pnl_yr']:>7,.0f}"
                      f" sharpe {r['sharpe']:5.2f} maxDD ${r['maxdd']:>7,.0f}"
                      f" tpd {r['tpd']:.2f}", flush=True)
        print()
    df = pd.DataFrame(rows)
    out = Path(__file__).resolve().parent.parent / "reports"
    out.mkdir(exist_ok=True)
    path = out / f"sessions_screen_insample_{'_'.join(roots)}.md"
    path.write_text("# Non-equity session ORB screen (in-sample)\n\n"
                    + df.to_markdown(index=False, floatfmt=".2f"))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
