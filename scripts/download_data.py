#!/usr/bin/env python3
"""Download futures bars from Databento (GLBX.MDP3).

Usage:
    export DATABENTO_API_KEY=db-...        # never hard-code the key
    python scripts/download_data.py --estimate          # cost check only
    python scripts/download_data.py --daily             # daily bars
    python scripts/download_data.py --minute ES NQ      # 1-min bars

Downloads parent-symbology daily OHLCV for all listed contracts of each
root, which lets propquant.data build a transparent volume-rolled,
back-adjusted continuous series. Always prints a cost estimate and, for
real downloads, requires --yes or interactive confirmation so the user's
Databento credits are never spent silently.
"""

import argparse
import os
import sys
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATASET = "GLBX.MDP3"
DEFAULT_ROOTS = ["ES", "NQ", "CL", "GC", "ZN", "6E"]
DAILY_START = "2010-06-06"     # GLBX.MDP3 history begins 2010-06-06
MINUTE_START = "2019-01-01"    # keep minute pulls affordable


def client():
    import databento as db
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        sys.exit("Set DATABENTO_API_KEY in the environment (do not commit it).")
    return db.Historical(key)


def data_end() -> str:
    # GLBX.MDP3 historical is available with a 24h delay without a live
    # CME license, so end the range two days back to be safe.
    return (pd.Timestamp.utcnow() - pd.Timedelta(days=2)).strftime("%Y-%m-%d")


def estimate(c, roots, schema, start):
    total = 0.0
    end = data_end()
    for root in roots:
        cost = c.metadata.get_cost(
            dataset=DATASET, symbols=[f"{root}.FUT"], stype_in="parent",
            schema=schema, start=start, end=end)
        print(f"  {root:4s} {schema:8s} {start} -> {end}: ${cost:.2f}")
        total += cost
    print(f"  TOTAL: ${total:.2f}")
    return total


def download(c, roots, schema, start, suffix):
    end = data_end()
    DATA_DIR.mkdir(exist_ok=True)
    for root in roots:
        print(f"downloading {root} {schema} ...", flush=True)
        data = c.timeseries.get_range(
            dataset=DATASET, symbols=[f"{root}.FUT"], stype_in="parent",
            schema=schema, start=start, end=end)
        df = data.to_df()
        df = df.reset_index()
        df = df.rename(columns={"symbol": "contract"})
        keep = [x for x in ("ts_event", "contract", "open", "high", "low",
                            "close", "volume") if x in df.columns]
        df = df[keep]
        # drop spreads (e.g. ESZ4-ESH5) — outrights only
        df = df[~df["contract"].astype(str).str.contains("-")]
        out = DATA_DIR / f"{root}_{suffix}.parquet"
        df.to_parquet(out)
        print(f"  wrote {out} ({len(df):,} rows)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="*", default=None)
    ap.add_argument("--daily", action="store_true")
    ap.add_argument("--minute", action="store_true")
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    roots = args.roots or DEFAULT_ROOTS

    c = client()
    jobs = []
    if args.daily or args.estimate:
        jobs.append(("ohlcv-1d", DAILY_START, "contracts"))
    if args.minute:
        jobs.append(("ohlcv-1m", MINUTE_START, "1m"))
    if not jobs:
        ap.error("choose --daily, --minute and/or --estimate")

    print("Cost estimate:")
    for schema, start, _ in jobs:
        estimate(c, roots, schema, start)
    if args.estimate:
        return
    if not args.yes:
        if input("Proceed with download? [y/N] ").strip().lower() != "y":
            sys.exit("aborted")
    for schema, start, suffix in jobs:
        download(c, roots, schema, start, suffix)


if __name__ == "__main__":
    main()
