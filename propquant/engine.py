"""Bar-by-bar backtest engine.

Works on daily or intraday bars of a back-adjusted continuous futures
series. Strategies emit a target position (signed number of contracts)
after each bar close; fills happen at the next bar's open with slippage
charged against the fill. All P&L is net of commission and slippage.

Outputs a per-day P&L frame with intraday excursion columns, which is
exactly what prop_rules.simulate_account consumes.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .instruments import Instrument


class Strategy:
    """Interface: consume bars, emit target position in contracts."""

    def target_position(self, bars: pd.DataFrame, i: int) -> float:
        """Desired signed contracts held from bar i+1's open onward.

        `bars` is the full frame; implementations must only use rows
        [0, i]. Lookahead is checked in tests via a truncation canary.
        """
        raise NotImplementedError


@dataclass
class BacktestResult:
    trades: pd.DataFrame          # one row per position change
    bar_pnl: pd.Series            # net P&L per bar ($)
    daily: pd.DataFrame           # pnl, min_excursion, max_excursion per day
    positions: pd.Series          # contracts held during each bar

    @property
    def total_pnl(self) -> float:
        return float(self.bar_pnl.sum())


def run_backtest(bars: pd.DataFrame, strategy: Strategy,
                 inst: Instrument) -> BacktestResult:
    """Simulate a strategy over `bars`.

    bars : DataFrame indexed by timestamp (bar close time; tz-aware for
        intraday data) with columns open, high, low, close holding
        back-adjusted prices.
    """
    n = len(bars)
    opens = bars["open"].to_numpy(float)
    highs = bars["high"].to_numpy(float)
    lows = bars["low"].to_numpy(float)
    closes = bars["close"].to_numpy(float)
    pv = inst.point_value
    slip_px = inst.slippage_ticks * inst.tick_size

    pos = np.zeros(n)          # contracts held during bar i
    bar_pnl = np.zeros(n)      # net $ P&L attributed to bar i
    exc_lo = np.zeros(n)       # worst open-equity move within bar i ($)
    exc_hi = np.zeros(n)       # best open-equity move within bar i ($)
    trade_rows = []

    cur = 0.0
    for i in range(n - 1):
        target = float(strategy.target_position(bars, i))
        j = i + 1
        # P&L of the old position over the gap from bar i close to bar j open
        gap = cur * (opens[j] - closes[i]) * pv
        delta = target - cur
        if delta != 0.0:
            fill = opens[j] + np.copysign(slip_px, delta)
            commission = abs(delta) * inst.commission_rt / 2.0  # per side
            slip_cost = abs(delta) * slip_px * pv
            trade_rows.append({"time": bars.index[j], "qty": delta,
                               "fill": fill,
                               "cost": commission + slip_cost})
            pnl = (gap + target * (closes[j] - opens[j]) * pv
                   - slip_cost - commission)
            cur = target
        else:
            pnl = gap + cur * (closes[j] - opens[j]) * pv

        pos[j] = cur
        bar_pnl[j] = pnl
        # Open-equity excursion within bar j, measured from equity at the
        # bar's start (close of bar i). The gap move happens first, then
        # the intra-bar path of the (possibly new) position from the open.
        if cur >= 0:
            lo_px, hi_px = lows[j], highs[j]
        else:
            lo_px, hi_px = highs[j], lows[j]
        intra_lo = cur * (lo_px - opens[j]) * pv
        intra_hi = cur * (hi_px - opens[j]) * pv
        exc_lo[j] = min(0.0, gap, gap + intra_lo, pnl)
        exc_hi[j] = max(0.0, gap, gap + intra_hi, pnl)

    bar_pnl_s = pd.Series(bar_pnl, index=bars.index, name="pnl")
    pos_s = pd.Series(pos, index=bars.index, name="position")

    # aggregate bars into trading days (exchange local time for intraday)
    idx = bars.index
    if getattr(idx, "tz", None) is not None:
        day_keys = idx.tz_convert(inst.session_tz).date
    else:
        day_keys = idx.date

    daily_rows = {}
    df = pd.DataFrame({"pnl": bar_pnl, "lo": exc_lo, "hi": exc_hi,
                       "day": day_keys})
    for day, g in df.groupby("day", sort=True):
        cum = g["pnl"].cumsum()
        prev = cum.shift(fill_value=0.0)   # equity within day before each bar
        daily_rows[day] = {
            "pnl": float(g["pnl"].sum()),
            "min_excursion": float(min(0.0, (prev + g["lo"]).min())),
            "max_excursion": float(max(0.0, (prev + g["hi"]).max())),
        }
    daily = pd.DataFrame.from_dict(daily_rows, orient="index")
    daily.index = pd.to_datetime(daily.index)
    daily.index.name = "date"

    trades = pd.DataFrame(trade_rows)
    return BacktestResult(trades=trades, bar_pnl=bar_pnl_s, daily=daily,
                          positions=pos_s)
