"""Intraday (1-minute, day-session) continuous series and fast backtester.

Prop firms force accounts flat before the futures close, so every
strategy here is day-session only and ends each day flat. That also
removes overnight gap risk — the thing that killed the daily-bar
strategies against a $2k trailing drawdown.

The fast backtester replicates the fill semantics of propquant.engine
exactly (decide on bar i's close, fill at bar i+1's open, slippage per
side + commission, per-bar open-equity excursions) but runs vectorized
per day, so a 7-year 1-minute backtest takes seconds instead of minutes.
Equivalence with the slow engine is enforced by a unit test.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import build_continuous
from .instruments import Instrument

SESSION_TZ = "America/Chicago"
RTH_START = "08:30"   # CME equity index RTH open, CT
RTH_END = "15:10"     # last bar allowed (Topstep requires flat by 15:10 CT)


def build_intraday_continuous(per_contract_1m: pd.DataFrame,
                              tz: str = SESSION_TZ,
                              start: str = RTH_START,
                              end: str = RTH_END) -> pd.DataFrame:
    """Volume-rolled, difference-back-adjusted continuous 1-minute series.

    The roll schedule and adjustments are derived from session-aggregated
    bars of the *same* 1-minute data (via data.build_continuous), so the
    intraday series is self-consistent: each session date uses exactly
    one contract, and its prices are shifted by that date's cumulative
    roll adjustment.

    Returns a frame indexed by bar-open timestamp (tz-aware, exchange
    time) with columns open/high/low/close (adjusted), close_unadj,
    volume, day (date), minute (minutes since midnight exchange time).
    """
    df = per_contract_1m.copy()
    ts = pd.to_datetime(df["ts_event"], utc=True).dt.tz_convert(tz)
    df["ts_local"] = ts
    df["day"] = ts.dt.date
    df["minute"] = ts.dt.hour * 60 + ts.dt.minute

    lo = _hm(start)
    hi = _hm(end)
    df = df[(df["minute"] >= lo) & (df["minute"] < hi)
            & (ts.dt.dayofweek < 5)]

    # session-aggregate per (day, contract) and reuse the daily roll logic
    agg = (df.sort_values("ts_local")
             .groupby(["day", "contract"], sort=True)
             .agg(open=("open", "first"), high=("high", "max"),
                  low=("low", "min"), close=("close", "last"),
                  volume=("volume", "sum"))
             .reset_index())
    agg["ts_event"] = pd.to_datetime(agg["day"])
    sched = build_continuous(agg[["ts_event", "contract", "open", "high",
                                  "low", "close", "volume"]])
    sched = sched.reset_index()
    sched["day"] = sched["date"].dt.date
    sched["adj"] = sched["close"] - sched["close_unadj"]

    m = df.merge(sched[["day", "contract", "adj"]], on=["day", "contract"],
                 how="inner")
    m = m.sort_values("ts_local").set_index("ts_local")
    out = pd.DataFrame({
        "open": m["open"] + m["adj"], "high": m["high"] + m["adj"],
        "low": m["low"] + m["adj"], "close": m["close"] + m["adj"],
        "close_unadj": m["close"], "volume": m["volume"],
        "day": m["day"], "minute": m["minute"],
    })
    return out


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


@dataclass
class DayData:
    """One session's bars as plain numpy arrays (bar-open ordered)."""
    day: object                 # datetime.date
    minute: np.ndarray          # minutes since midnight, exchange time
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray


class DayStrategy:
    """Interface for intraday strategies.

    For each session, `targets(day)` returns an array t of len(day)
    where t[i] is the signed contract position to hold from bar i+1's
    open onward (identical semantics to engine.Strategy). The runner
    forces t to 0 from the flat cutoff onward, so strategies cannot
    accidentally hold into the close. Cross-day state (ATR, prev close)
    may be kept on self; days arrive in chronological order.
    """

    def targets(self, day: DayData) -> np.ndarray:
        raise NotImplementedError


def run_intraday(bars: pd.DataFrame, strategy: DayStrategy,
                 inst: Instrument, flat_minute: int = _hm("14:55")
                 ) -> pd.DataFrame:
    """Fast day-by-day backtest. Returns the daily frame consumed by
    prop_rules.simulate_account: pnl, min_excursion, max_excursion.
    """
    pv = inst.point_value
    slip_px = inst.slippage_ticks * inst.tick_size
    cost_per_contract = slip_px * pv + inst.commission_rt / 2.0

    rows = {}
    for day, g in bars.groupby("day", sort=True):
        d = DayData(day, g["minute"].to_numpy(),
                    g["open"].to_numpy(float), g["high"].to_numpy(float),
                    g["low"].to_numpy(float), g["close"].to_numpy(float),
                    g["volume"].to_numpy(float))
        n = len(d.minute)
        if n < 5:
            continue
        t = np.asarray(strategy.targets(d), float).copy()
        if len(t) != n:
            raise ValueError("strategy returned wrong-length target array")
        t[d.minute >= flat_minute] = 0.0
        t[-1] = 0.0  # nothing can be held past the last bar

        # position during bar j is t[j-1]; across the j-1 -> j gap it is t[j-2]
        pos = np.concatenate(([0.0], t[:-1]))
        gap_pos = np.concatenate(([0.0, 0.0], t[:-2]))
        o, h, l, c = d.open, d.high, d.low, d.close
        prev_c = np.concatenate(([o[0]], c[:-1]))

        gap_pnl = gap_pos * (o - prev_c) * pv
        intra_pnl = pos * (c - o) * pv
        traded = np.abs(pos - gap_pos)
        cost = traded * cost_per_contract
        # a position still open during the last bar (short session / data
        # gap) is force-closed at that bar's close — with full costs, so
        # the forced flatten can never flatter results
        if pos[-1] != 0.0:
            traded[-1] += abs(pos[-1])
            cost[-1] += abs(pos[-1]) * cost_per_contract
        pnl = gap_pnl + intra_pnl - cost

        lo_px = np.where(pos >= 0, l, h)
        hi_px = np.where(pos >= 0, h, l)
        intra_lo = pos * (lo_px - o) * pv
        intra_hi = pos * (hi_px - o) * pv
        exc_lo = np.minimum.reduce([np.zeros(n), gap_pnl,
                                    gap_pnl + intra_lo, pnl])
        exc_hi = np.maximum.reduce([np.zeros(n), gap_pnl,
                                    gap_pnl + intra_hi, pnl])

        cum = np.cumsum(pnl)
        prev_eq = np.concatenate(([0.0], cum[:-1]))
        rows[day] = {
            "pnl": float(pnl.sum()),
            "min_excursion": float(min(0.0, (prev_eq + exc_lo).min())),
            "max_excursion": float(max(0.0, (prev_eq + exc_hi).max())),
            "n_trades": float((traded > 0).sum()),
            "contracts_traded": float(traded.sum()),
        }

    daily = pd.DataFrame.from_dict(rows, orient="index")
    daily.index = pd.to_datetime(daily.index)
    daily.index.name = "date"
    return daily
