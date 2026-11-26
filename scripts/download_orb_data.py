#!/usr/bin/env python3
"""Download the 1-minute bars the ORB sweep runs on.

    export DATABENTO_API_KEY=db-...        # never hard-code the key
    python scripts/download_orb_data.py --estimate
    python scripts/download_orb_data.py --yes

Pulls volume-rolled front-month continuous contracts (``ES.v.0``,
``NQ.v.0``) from Databento GLBX.MDP3. The continuous series switches
contract at the volume roll rather than back-adjusting prices, which is
what we want here: every run is measured inside a single session, so only
the handful of roll days see two contracts, and no synthetic adjustment
is introduced into the price levels the breakout logic reads.

Always prints a cost estimate first and requires --yes (or an interactive
confirmation) before spending credits.
"""

import argparse
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATASET = "GLBX.MDP3"
SCHEMA = "ohlcv-1m"
ROOTS = ["ES", "NQ"]
YEARS = 4
COLS = ["ts_event", "open", "high", "low", "close", "volume", "instrument_id"]


def client():
    import databento as db
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        sys.exit("Set DATABENTO_API_KEY in the environment (do not commit it).")
    return db.Historical(key)


def window(years=YEARS):
    end = pd.Timestamp.utcnow().normalize().tz_localize(None)
    return (end - pd.DateOffset(years=years)).strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="*", default=None)
    ap.add_argument("--years", type=int, default=YEARS)
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    roots = args.roots or ROOTS
    start, end = window(args.years)

    c = client()
    print(f"{SCHEMA} {start} -> {end}")
    total = 0.0
    for r in roots:
        cost = c.metadata.get_cost(dataset=DATASET, symbols=[f"{r}.v.0"],
                                   stype_in="continuous", schema=SCHEMA,
                                   start=start, end=end)
        print(f"  {r}.v.0: ${cost:.2f}")
        total += cost
    print(f"  TOTAL: ${total:.2f}")
    if args.estimate:
        return
    if not args.yes and input("Proceed with download? [y/N] ").strip().lower() != "y":
        sys.exit("aborted")

    DATA.mkdir(exist_ok=True)
    for r in roots:
        print(f"downloading {r} ...", flush=True)
        df = c.timeseries.get_range(dataset=DATASET, symbols=[f"{r}.v.0"],
                                    stype_in="continuous", schema=SCHEMA,
                                    start=start, end=end).to_df().reset_index()
        out = DATA / f"{r}_1m.parquet"
        df[[x for x in COLS if x in df.columns]].to_parquet(out)
        print(f"  wrote {out} ({len(df):,} rows)")


if __name__ == "__main__":
    main()
