"""Fetch the two datasets the 3-in-a-row study uses. Credentials from env only.

    export DATABENTO_API_KEY=db-...
    python scripts/download_streak_data.py

Databento daily OHLCV for these symbols costs $0.00 in credits (checked
via metadata.get_cost before each request).
"""
import os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SYMS = ["ES", "NQ", "YM", "RTY", "ZN", "ZB", "ZF", "ZT", "GC", "SI", "HG", "CL",
        "NG", "HO", "RB", "6E", "6J", "6B", "6A", "6C", "6S", "ZC", "ZS", "ZW",
        "ZL", "LE", "HE", "PL"]
START, END = "2010-06-07", "2026-08-29"
SHILLER = "http://www.econ.yale.edu/~shiller/data/ie_data.xls"


def fetch_shiller() -> None:
    dst = ROOT / "data" / "shiller.xls"
    if dst.exists():
        print("shiller.xls cached"); return
    dst.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(SHILLER, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dst, "wb") as f:
        f.write(r.read())
    print(f"shiller.xls {dst.stat().st_size} bytes")


def fetch_futures(key: str) -> None:
    import databento as db
    RAW.mkdir(parents=True, exist_ok=True)

    def one(sym: str) -> str:
        out = RAW / f"{sym}.parquet"
        if out.exists():
            return f"{sym} cached"
        err = ""
        for attempt in range(4):
            try:
                c = db.Historical(key=key)
                data = c.timeseries.get_range(
                    dataset="GLBX.MDP3", symbols=[f"{sym}.v.0"], stype_in="continuous",
                    schema="ohlcv-1d", start=START, end=END)
                df = data.to_df().reset_index()
                df["root"] = sym
                df.to_parquet(out)
                return f"{sym} {len(df)} rows"
            except Exception as e:            # transient 504s are common here
                err = str(e)[:70]
                time.sleep(2 ** attempt)
        return f"{sym} FAILED {err}"

    with ThreadPoolExecutor(max_workers=7) as ex:
        for msg in ex.map(one, SYMS):
            print(msg, flush=True)


if __name__ == "__main__":
    fetch_shiller()
    api_key = os.environ.get("DATABENTO_API_KEY")
    if not api_key:
        print("DATABENTO_API_KEY not set - skipping futures "
              "(the headline 154-year result only needs shiller.xls)")
        sys.exit(0)
    fetch_futures(api_key)
