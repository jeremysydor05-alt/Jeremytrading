"""Build a diversified, vol-targeted futures portfolio from Databento daily bars.

Why a portfolio at all? The barrier result says P(win) rises with the
bracket width b, and the *time* a trade takes is

    E[T] ~ 1.35 / (2 * Sharpe^2)   years   (for the 79.4% win rate)

so the Sharpe ratio buys speed, not win rate. A single index at Sharpe
~0.6 needs ~2 years per trade -- far too few trades in 16 years of data
to say anything with confidence. Diversifying raises Sharpe, which is
the only honest way to get a testable number of trades.

Construction is deliberately plain and NOT optimised on this sample:
inverse-vol weights, two standard sleeves (static long risk premia, and
12-month time-series momentum), fixed 50/50 blend, constant vol target.
No parameter here was searched over the result.
"""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

DATA_RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

SECTORS: dict[str, list[str]] = {
    "equity": ["ES", "NQ", "YM", "RTY"],
    "rates":  ["ZT", "ZF", "ZN", "ZB"],
    "metals": ["GC", "SI", "HG", "PL"],
    "energy": ["CL", "NG", "HO", "RB"],
    "fx":     ["6E", "6J", "6B", "6A", "6C", "6S"],
    "ags":    ["ZC", "ZS", "ZW", "ZL", "LE", "HE"],
}
# Sleeve 1 holds only the assets with a documented, theory-backed positive
# risk premium (equity + duration). Commodities/FX have no such prior, so
# they enter only through the trend sleeve.
LONG_PREMIUM = ["ES", "NQ", "YM", "RTY", "ZT", "ZF", "ZN", "ZB"]

ROLL_COST_BPS = 2.0     # per unit of turnover, one way; conservative for liquid futures


def load_returns(data_raw: Path = DATA_RAW) -> pd.DataFrame:
    """Daily log returns per root, with roll-day gaps removed.

    Databento continuous contracts are stitched, not back-adjusted, so the
    price jump on a roll is a contract gap, not P&L -- you sell the old
    contract and buy the new one at the same instant. Those days are
    zeroed rather than counted as returns.
    """
    frames = {}
    for f in sorted(Path(data_raw).glob("*.parquet")):
        df = pd.read_parquet(f)
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["ts_event"]).dt.tz_convert("UTC").dt.date
        df = df.groupby("date", as_index=False).last().sort_values("date")
        r = np.log(df["close"].astype(float)).diff()
        roll = df["instrument_id"].ne(df["instrument_id"].shift(1))
        roll.iloc[0] = True
        r[roll.values] = np.nan               # contract gap, not a return
        frames[f.stem] = pd.Series(r.values, index=pd.to_datetime(df["date"]))
    out = pd.DataFrame(frames).sort_index()
    return out


def _vol(r: pd.DataFrame, halflife: int = 60) -> pd.DataFrame:
    """Ex-ante annualised vol, shifted so today's weight uses only past data."""
    return r.ewm(halflife=halflife, min_periods=40).std().shift(1) * np.sqrt(252)


def build_portfolio(rets: pd.DataFrame, vol_target: float = 0.10,
                    trend_lookback: int = 252, blend: float = 0.5,
                    cost_bps: float = ROLL_COST_BPS) -> pd.DataFrame:
    """Returns a frame with net portfolio returns and diagnostics.

    All signals use data strictly before the return they are applied to
    (`.shift(1)` on both vol and signal), so there is no lookahead.
    """
    r = rets.copy()
    vol = _vol(r)
    inv_vol = (1.0 / vol).replace([np.inf, -np.inf], np.nan)

    # --- sleeve 1: static long risk premium (equities + duration) ---
    prem_cols = [c for c in LONG_PREMIUM if c in r.columns]
    w_prem = inv_vol[prem_cols].div(inv_vol[prem_cols].sum(axis=1), axis=0)
    w_prem = w_prem.reindex(columns=r.columns).fillna(0.0)

    # --- sleeve 2: 12-month time-series momentum, sector-risk-balanced ---
    cum = r.fillna(0.0).cumsum()
    sig = np.sign(cum - cum.shift(trend_lookback)).shift(1)
    w_tr = (sig * inv_vol)
    w_tr = w_tr.div(w_tr.abs().sum(axis=1), axis=0).reindex(columns=r.columns).fillna(0.0)

    w = blend * w_prem + (1 - blend) * w_tr

    # --- scale to a constant vol target using TRAILING REALISED vol of the
    # --- unlevered blend (shifted one day, so no lookahead) ---
    unlev = (w * r.fillna(0.0)).sum(axis=1)
    trail = unlev.ewm(halflife=60, min_periods=60).std().shift(1) * np.sqrt(252)
    lev = (vol_target / trail).clip(upper=5.0)

    W = w.mul(lev, axis=0)
    gross = (W * r.fillna(0.0)).sum(axis=1)
    turnover = W.diff().abs().sum(axis=1)
    cost = turnover * cost_bps / 1e4
    net = gross - cost
    # sleeve diagnostics, each scaled the same way
    prem_only = (w_prem.mul(lev, axis=0) * r.fillna(0.0)).sum(axis=1)
    tr_only = (w_tr.mul(lev, axis=0) * r.fillna(0.0)).sum(axis=1)

    return pd.DataFrame({"gross": gross, "cost": cost, "net": net,
                         "leverage": lev, "turnover": turnover,
                         "sleeve_premium": prem_only, "sleeve_trend": tr_only,
                         "ex_ante_vol": trail}).dropna(subset=["net"])


def summarise(x: pd.Series, name: str = "") -> dict:
    m = x.mean() * 252
    s = x.std() * np.sqrt(252)
    eq = x.cumsum()
    dd = (eq - eq.cummax()).min()
    return {"name": name, "n_days": len(x), "log_drift": m, "vol": s,
            "sharpe": m / s if s else np.nan, "max_dd_log": dd}
