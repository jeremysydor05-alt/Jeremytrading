"""Pure price-action signals: nothing but open, high, low, close.

No moving averages, no oscillators, no volume filters, no indicators of
any kind. Every signal here is a statement about the geometry of recent
bars -- the sort of thing a discretionary price-action trader points at
on a chart.

Signals are computed on bar t and traded from bar t+1's open, so nothing
uses information that was not available when the order would be placed.
`assert_no_lookahead` in the tests enforces this.
"""
from __future__ import annotations
import numpy as np
import pandas as pd


# --------------------------------------------------------------------------
# bar geometry primitives
# --------------------------------------------------------------------------
def bar_stats(df: pd.DataFrame) -> pd.DataFrame:
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    rng = (h - l).replace(0, np.nan)
    out = pd.DataFrame(index=df.index)
    out["range"] = h - l
    out["body"] = (c - o).abs()
    out["body_frac"] = out["body"] / rng
    out["upper_wick"] = h - np.maximum(o, c)
    out["lower_wick"] = np.minimum(o, c) - l
    out["close_loc"] = (c - l) / rng          # 1 = closed on the high
    out["up"] = c > o
    return out


# --------------------------------------------------------------------------
# signals -> +1 long, -1 short, 0 flat. All shifted by the caller.
# --------------------------------------------------------------------------
def sig_inside_bar_break(df):
    """Inside bar: today's range inside yesterday's. Trade the direction of
    the prior bar (continuation)."""
    inside = (df["high"] < df["high"].shift(1)) & (df["low"] > df["low"].shift(1))
    return (inside * np.sign(df["close"] - df["open"]).shift(0)).fillna(0)


def sig_nr7_break(df):
    """Narrowest range of the last 7 bars -- a coil. Trade prior-bar direction."""
    rng = df["high"] - df["low"]
    nr7 = rng == rng.rolling(7).min()
    return (nr7 * np.sign(df["close"] - df["open"])).fillna(0)


def sig_n_down_closes(df, n=3):
    """N consecutive lower closes -> buy (classic short-term mean reversion)."""
    dn = (df["close"] < df["close"].shift(1))
    return (dn.rolling(n).sum() == n).astype(float)


def sig_n_up_closes(df, n=3):
    up = (df["close"] > df["close"].shift(1))
    return -(up.rolling(n).sum() == n).astype(float)      # fade the run


def sig_close_near_low(df, frac=0.2):
    """Weak close in the lower `frac` of the day's range -> buy the flush."""
    b = bar_stats(df)
    return (b["close_loc"] < frac).astype(float)


def sig_close_near_high(df, frac=0.8):
    b = bar_stats(df)
    return (b["close_loc"] > frac).astype(float)          # momentum continuation


def sig_bullish_engulf(df):
    prev_dn = df["close"].shift(1) < df["open"].shift(1)
    engulf = (df["close"] > df["open"].shift(1)) & (df["open"] < df["close"].shift(1))
    return (prev_dn & engulf).astype(float)


def sig_pin_bar(df, ratio=2.0):
    """Long lower wick rejecting lower prices -> buy."""
    b = bar_stats(df)
    return ((b["lower_wick"] > ratio * b["body"]) & (b["lower_wick"] > b["upper_wick"])).astype(float)


def sig_outside_bar_rev(df):
    """Outside bar closing up after taking out the prior low -> buy."""
    outside = (df["high"] > df["high"].shift(1)) & (df["low"] < df["low"].shift(1))
    return (outside & (df["close"] > df["open"])).astype(float)


def sig_break_prior_high(df):
    return (df["close"] > df["high"].shift(1)).astype(float)


def sig_break_prior_low(df):
    return -(df["close"] < df["low"].shift(1)).astype(float)


def sig_gap_fade(df):
    """Open beyond yesterday's range -> fade back toward it."""
    gap_up = df["open"] > df["high"].shift(1)
    gap_dn = df["open"] < df["low"].shift(1)
    return (gap_dn.astype(float) - gap_up.astype(float))


def sig_always_long(df):
    return pd.Series(1.0, index=df.index)


SIGNALS = {
    "inside_bar_break":  sig_inside_bar_break,
    "nr7_break":         sig_nr7_break,
    "3_down_closes":     lambda d: sig_n_down_closes(d, 3),
    "2_down_closes":     lambda d: sig_n_down_closes(d, 2),
    "4_down_closes":     lambda d: sig_n_down_closes(d, 4),
    "3_up_closes_fade":  lambda d: sig_n_up_closes(d, 3),
    "close_near_low":    sig_close_near_low,
    "close_near_high":   sig_close_near_high,
    "bullish_engulf":    sig_bullish_engulf,
    "pin_bar":           sig_pin_bar,
    "outside_bar_rev":   sig_outside_bar_rev,
    "break_prior_high":  sig_break_prior_high,
    "break_prior_low":   sig_break_prior_low,
    "gap_fade":          sig_gap_fade,
    "always_long":       sig_always_long,
}


# --------------------------------------------------------------------------
# trade simulation on daily bars
# --------------------------------------------------------------------------
def simulate_daily(df: pd.DataFrame, signal: pd.Series, target_atr: float,
                   stop_atr: float, atr_window: int = 20, max_hold: int = 20,
                   cost_frac: float = 0.0001) -> pd.DataFrame:
    """Enter at next open; exit at target, stop, or after max_hold bars.

    Target and stop are sized in units of the average true range so the
    test is comparable across markets and eras. When BOTH levels fall
    inside one bar's high-low range, the STOP is assumed to have been hit
    first -- daily bars cannot say which came first, and assuming the
    favourable one is how backtests lie.
    """
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    tr = np.maximum(h[1:] - l[1:],
                    np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr = pd.Series(np.r_[np.nan, tr]).rolling(atr_window).mean().shift(1).values
    sig = signal.reindex(df.index).fillna(0).values

    rows = []
    n = len(df)
    for i in range(n - 1):
        s = sig[i]
        if s == 0 or not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        entry = o[i + 1]
        tgt = entry + s * target_atr * atr[i]
        stp = entry - s * stop_atr * atr[i]
        outcome, exit_px, bars = None, None, 0
        for j in range(i + 1, min(i + 1 + max_hold, n)):
            bars = j - i
            hit_t = (h[j] >= tgt) if s > 0 else (l[j] <= tgt)
            hit_s = (l[j] <= stp) if s > 0 else (h[j] >= stp)
            if hit_s:                      # stop checked first: conservative
                outcome, exit_px = -1, stp; break
            if hit_t:
                outcome, exit_px = 1, tgt; break
        if outcome is None:                # timed out -> mark to close
            j = min(i + max_hold, n - 1)
            exit_px, bars = c[j], j - i
            pnl_r = s * (exit_px - entry) / (stop_atr * atr[i])
            outcome = 1 if pnl_r > 0 else -1
        else:
            pnl_r = s * (exit_px - entry) / (stop_atr * atr[i])
        pnl_r -= cost_frac * entry / (stop_atr * atr[i])      # round-trip friction
        rows.append({"i": i, "dir": s, "outcome": 1 if pnl_r > 0 else -1,
                     "pnl_r": pnl_r, "bars": bars})
    return pd.DataFrame(rows)


def geometric_baseline(target_atr: float, stop_atr: float) -> float:
    """Win rate a coin-flip walk would produce at this reward:risk."""
    return stop_atr / (stop_atr + target_atr)
