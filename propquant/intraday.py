"""Intraday pure-price-action setups on ES 1-minute bars.

One-minute data matters here: on daily bars you cannot tell whether the
high or the low came first, so every target/stop test needs a
conservative assumption. With the minute path you simply walk it and see
which level was touched first. Nothing is assumed.

Sessions are US regular trading hours, 09:30-16:00 America/New_York.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

DATA_1M = Path(__file__).resolve().parent.parent / "data" / "es1m"
TICK = 0.25
COST_TICKS = 1.0          # 1 tick round-trip friction on ES: conservative


def load_1m(data_dir: Path = DATA_1M) -> pd.DataFrame:
    fs = sorted(Path(data_dir).glob("*.parquet"))
    df = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    df["ts"] = pd.to_datetime(df["ts_event"], utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("ts").reset_index(drop=True)
    df["date"] = df["ts"].dt.date
    df["minute"] = df["ts"].dt.hour * 60 + df["ts"].dt.minute
    return df


def rth(df: pd.DataFrame) -> pd.DataFrame:
    """09:30 (570) through 15:59 (959)."""
    return df[(df["minute"] >= 570) & (df["minute"] <= 959)]


def sessions(df1m: pd.DataFrame) -> dict[object, pd.DataFrame]:
    r = rth(df1m)
    return {d: g.reset_index(drop=True) for d, g in r.groupby("date") if len(g) > 300}


def walk_to_barrier(highs, lows, entry, target, stop, is_long):
    """Walk the minute path; return (+1 win, -1 loss, 0 timeout) and exit px.

    Both levels checked per minute; if a single minute spans both, the
    STOP is taken -- one-minute bars still have an unknowable internal
    order, and the conservative reading is the honest one.
    """
    for k in range(len(highs)):
        if is_long:
            if lows[k] <= stop:
                return -1, stop, k
            if highs[k] >= target:
                return 1, target, k
        else:
            if highs[k] >= stop:
                return -1, stop, k
            if lows[k] <= target:
                return 1, target, k
    return 0, None, len(highs) - 1
