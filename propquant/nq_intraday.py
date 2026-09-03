"""Intraday NQ day-trading engine. Pure price action, real minute path.

Contract facts used throughout (NQ, E-mini Nasdaq-100):
    tick        0.25 index points
    tick value  $5.00        -> 1 point = $20
    friction    0.75 points round trip ($15) = 1 tick slippage per side
                plus ~$4 commission. Deliberately conservative for a
                retail account; MNQ is 1/10 the size with similar ticks.

Two rules keep the results honest:
  * the path is walked from entry_idx+1, never from the session start, so
    a setup defined over the first N minutes cannot resolve itself on the
    bars that defined it;
  * when one minute spans both target and stop, the STOP is taken.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

DATA_1M = Path(__file__).resolve().parent.parent / "data" / "nq1m"
TICK = 0.25
POINT_VALUE = 20.0
FRICTION_PTS = 0.75          # round trip, in index points

RTH_OPEN, RTH_CLOSE = 570, 959       # 09:30 and 15:59 New York, in minutes


def load_1m(data_dir: Path = DATA_1M) -> pd.DataFrame:
    fs = sorted(Path(data_dir).glob("*.parquet"))
    if not fs:
        raise FileNotFoundError(f"no NQ minute data in {data_dir}")
    df = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    df["ts"] = pd.to_datetime(df["ts_event"], utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("ts").reset_index(drop=True)
    df["date"] = df["ts"].dt.date
    df["minute"] = df["ts"].dt.hour * 60 + df["ts"].dt.minute
    return df


def build_days(df: pd.DataFrame) -> list[dict]:
    """One record per session: the RTH bars plus prior-day and overnight levels."""
    df = df.copy()
    rth_mask = (df["minute"] >= RTH_OPEN) & (df["minute"] <= RTH_CLOSE)
    rth = {d: g.reset_index(drop=True) for d, g in df[rth_mask].groupby("date") if len(g) > 300}
    # overnight = everything on the calendar date before 09:30
    on = {d: g for d, g in df[df["minute"] < RTH_OPEN].groupby("date")}
    days = sorted(rth.keys())
    out = []
    for i in range(1, len(days)):
        d, p = days[i], days[i - 1]
        prev, cur = rth[p], rth[d]
        o = on.get(d)
        out.append({
            "date": d, "rth": cur,
            "prev_high": prev["high"].max(), "prev_low": prev["low"].min(),
            "prev_close": prev["close"].iloc[-1],
            "on_high": o["high"].max() if o is not None and len(o) else np.nan,
            "on_low": o["low"].min() if o is not None and len(o) else np.nan,
        })
    return out


def walk(highs, lows, entry, target, stop, is_long, max_bars=None):
    """Return (+1 target, -1 stop, 0 unresolved), exit price, bars held.

    `max_bars` is a hard time stop: after that many minutes the trade is
    abandoned to the caller, which marks it out at the prevailing price.
    """
    n = len(highs) if max_bars is None else min(len(highs), max_bars)
    for k in range(n):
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
    return 0, None, n


def run_setup(days, setup_fn, name, params, label=None, max_bars=None) -> dict | None:
    """setup_fn(rec, params) -> (is_long, entry_idx, entry, target, stop) or None.

    `params` is handed to setup_fn; `label` is only for display.
    """
    rows = []
    for rec in days:
        sig = setup_fn(rec, params)
        if sig is None:
            continue
        is_long, eidx, entry, target, stop = sig
        s = rec["rth"]
        h, l = s["high"].values[eidx + 1:], s["low"].values[eidx + 1:]
        if len(h) == 0:
            continue
        res, px, k = walk(h, l, entry, target, stop, is_long, max_bars)
        if res == 0:
            # time stop (or session end): mark out at the close of the last
            # bar we were actually in, never at some later, kinder price
            # walk examined slice positions 0..k-1, i.e. session bars
            # eidx+1 .. eidx+k, so the last bar actually held is eidx+k
            j = min(eidx + k, len(s) - 1)
            px = s["close"].iloc[j]
        pts = (px - entry) * (1 if is_long else -1) - FRICTION_PTS
        risk = abs(entry - stop)
        rows.append({"date": rec["date"], "pts": pts, "win": pts > 0,
                     "R": pts / risk if risk > 0 else np.nan,
                     "mins": k, "timeout": res == 0, "dir": 1 if is_long else -1})
    if not rows:
        return None
    T = pd.DataFrame(rows)
    span_days = (pd.Timestamp(T["date"].iloc[-1]) - pd.Timestamp(T["date"].iloc[0])).days
    n_yrs = max(span_days, 1) / 365.25      # guard single-session spans
    return {
        "setup": name, "params": label if label is not None else params, "n": len(T),
        "win_rate": T["win"].mean(),
        "pts_per_trade": T["pts"].mean(),
        "usd_per_trade": T["pts"].mean() * POINT_VALUE,
        "usd_per_year": T["pts"].sum() * POINT_VALUE / n_yrs,
        "timeout": T["timeout"].mean(),
        "med_mins": T["mins"].median(),
        "trades_per_yr": len(T) / n_yrs,
        "profit_factor": (T.loc[T.pts > 0, "pts"].sum() /
                          abs(T.loc[T.pts < 0, "pts"].sum())) if (T.pts < 0).any() else np.inf,
        "_trades": T,
    }
