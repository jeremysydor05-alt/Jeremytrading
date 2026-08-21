"""Tests for the fast intraday runner and 1-minute continuous builder.

The most important test here is the equivalence test: the fast
vectorized runner must produce the same daily P&L and excursions as the
slow, already-tested bar-by-bar engine for identical target sequences.
If they diverge, the fast path is wrong and nothing downstream can be
trusted.
"""

import numpy as np
import pandas as pd
import pytest

from propquant.engine import Strategy, run_backtest
from propquant.instruments import Instrument
from propquant.intraday import (DayData, DayStrategy,
                                build_intraday_continuous, run_intraday)
from propquant.strategies.intraday_lib import ORB

INST = Instrument("TEST", "Test", tick_size=0.25, tick_value=1.25,
                  commission_rt=1.20, slippage_ticks=1.0)


def _make_bars(n_days=3, bars_per_day=40, seed=3):
    rng = np.random.default_rng(seed)
    frames = []
    for d in range(n_days):
        day = pd.Timestamp(f"2024-01-{8 + d:02d}", tz="America/Chicago")
        idx = pd.date_range(day + pd.Timedelta(hours=8, minutes=30),
                            periods=bars_per_day, freq="1min")
        steps = rng.normal(0, 1.0, bars_per_day).cumsum() + 100 + d * 3
        o = steps
        c = o + rng.normal(0, 0.5, bars_per_day)
        h = np.maximum(o, c) + rng.uniform(0, 0.5, bars_per_day)
        l = np.minimum(o, c) - rng.uniform(0, 0.5, bars_per_day)
        frames.append(pd.DataFrame(
            {"open": o, "high": h, "low": l, "close": c,
             "volume": rng.integers(1, 100, bars_per_day),
             "day": day.date(),
             "minute": idx.hour * 60 + idx.minute}, index=idx))
    return pd.concat(frames)


class ScriptedDay(DayStrategy):
    """Replays a fixed global target array day by day."""

    def __init__(self, targets):
        self.t = np.asarray(targets, float)
        self.cursor = 0

    def targets(self, day: DayData) -> np.ndarray:
        n = len(day.minute)
        out = self.t[self.cursor:self.cursor + n]
        self.cursor += n
        return out


class ScriptedBar(Strategy):
    """Same fixed global target array, for the slow engine."""

    def __init__(self, targets):
        self.t = np.asarray(targets, float)

    def target_position(self, bars, i):
        return float(self.t[i])


def test_fast_runner_matches_slow_engine():
    bars = _make_bars()
    n = len(bars)
    rng = np.random.default_rng(11)
    raw = rng.choice([-2.0, -1.0, 0.0, 1.0, 3.0], size=n,
                     p=[0.1, 0.2, 0.4, 0.2, 0.1])
    # apply the fast runner's flat rule so both engines see identical targets
    t = raw.copy()
    minute = bars["minute"].to_numpy()
    t[minute >= 14 * 60 + 55] = 0.0
    # flatten the last two bars of each day: the fast runner charges a
    # forced close-out on the final bar that the slow engine does not
    # model, so the equivalence check keeps positions clear of it
    is_last = np.zeros(n, bool)
    ends = np.flatnonzero(np.diff(bars["day"].to_numpy()) != 0)
    is_last[ends] = True
    is_last[ends - 1] = True
    is_last[-1] = is_last[-2] = True
    t[is_last] = 0.0

    fast = run_intraday(bars, ScriptedDay(t), INST)
    slow = run_backtest(bars[["open", "high", "low", "close"]],
                        ScriptedBar(t), INST)

    assert len(fast) == len(slow.daily)
    for col in ("pnl", "min_excursion", "max_excursion"):
        np.testing.assert_allclose(fast[col].to_numpy(),
                                   slow.daily[col].to_numpy(),
                                   atol=1e-9, err_msg=col)


def test_orb_hand_scenario():
    # one clean breakout day: OR = [100, 101] over first 15 bars,
    # breakout at bar 20, price runs up 3 points, no stop-out.
    bars_per_day = 60
    day = pd.Timestamp("2024-02-05", tz="America/Chicago")
    idx = pd.date_range(day + pd.Timedelta(hours=8, minutes=30),
                        periods=bars_per_day, freq="1min")
    o = np.full(bars_per_day, 100.5)
    h = np.full(bars_per_day, 101.0)
    l = np.full(bars_per_day, 100.0)
    c = np.full(bars_per_day, 100.5)
    o[20:] = 101.5; c[20:] = 101.5; h[20:] = 101.6; l[20:] = 101.4
    o[30:] = 103.5; c[30:] = 103.5; h[30:] = 103.6; l[30:] = 103.4
    bars = pd.DataFrame({"open": o, "high": h, "low": l, "close": c,
                         "volume": 10, "day": day.date(),
                         "minute": idx.hour * 60 + idx.minute}, index=idx)

    strat = ORB(point_value=INST.point_value, open_minutes=15,
                risk_dollars=100.0, max_contracts=10)
    strat._ranges.extend([2.0] * 14)          # seed ATR = 2.0
    strat._prev_close = 100.0
    t = strat.targets(DayData(day.date(), bars["minute"].to_numpy(),
                              o, h, l, c, bars["volume"].to_numpy(float)))
    # entry signal at bar 20 (close 101.5 > ORH 101); stop = ORL = 100
    # risk = 1.5 pts * $5 = $7.5/contract -> qty = floor(100/7.5) = 13 -> cap 10
    assert t[19] == 0.0
    assert t[20] == 10.0
    assert (t[20:] == 10.0).all()

    daily = run_intraday(bars, _reseed(strat), INST)
    # fill at bar 21 open 101.5 + 1 tick slip = 101.75; exits at flat cutoff
    # never reached (day ends 09:29); runner forces last bar flat: exit at
    # bar 59 open 103.5 - slip 0.25 = pnl 10 * (103.25 - 101.75) * 5 = 75
    # minus commission 2 * 10 * 0.60 = 12 -> 63
    assert daily["pnl"].iloc[0] == pytest.approx(63.0)


def _reseed(strat: ORB) -> ORB:
    s = ORB(point_value=strat.pv, open_minutes=strat.open_minutes,
            risk_dollars=strat.risk, max_contracts=strat.max_contracts)
    s._ranges.extend([2.0] * 14)
    s._prev_close = 100.0
    return s


def test_intraday_continuous_roll_adjustment():
    # two contracts, constant 5-point premium on the new one; volume
    # migrates on day 3. Adjusted series must show no roll jump.
    rows = []
    for d, (vol_a, vol_b) in enumerate([(100, 10), (100, 20), (10, 200),
                                        (5, 300)]):
        day = pd.Timestamp(f"2024-03-{4 + d:02d}", tz="America/Chicago")
        for m in range(20):
            ts = day + pd.Timedelta(hours=9, minutes=m)
            px = 100.0 + d
            rows.append({"ts_event": ts.tz_convert("UTC"),
                         "contract": "ESH4",
                         "open": px, "high": px + .5, "low": px - .5,
                         "close": px + .25, "volume": vol_a})
            rows.append({"ts_event": ts.tz_convert("UTC"),
                         "contract": "ESM4",
                         "open": px + 5, "high": px + 5.5, "low": px + 4.5,
                         "close": px + 5.25, "volume": vol_b})
    cont = build_intraday_continuous(pd.DataFrame(rows))
    days = sorted(set(cont["day"]))
    assert len(days) == 4
    # day closes of the adjusted series: no 5-point roll artifact
    closes = cont.groupby("day", sort=True)["close"].last().to_numpy()
    assert np.allclose(np.diff(closes), 1.0), closes
    # unadjusted shows the actual traded price of the front contract
    unadj = cont.groupby("day", sort=True)["close_unadj"].last().to_numpy()
    assert unadj[-1] == pytest.approx(108.25)


def test_orb_gap_filter_blocks_countergap_entries():
    # gap UP day: with gap_mode="with", only LONG breakouts are allowed;
    # a downside breakout must be ignored.
    bars_per_day = 40
    day = pd.Timestamp("2024-02-06", tz="America/Chicago")
    idx = pd.date_range(day + pd.Timedelta(hours=8, minutes=30),
                        periods=bars_per_day, freq="1min")
    o = np.full(bars_per_day, 100.5)
    h = np.full(bars_per_day, 101.0)
    l = np.full(bars_per_day, 100.0)
    c = np.full(bars_per_day, 100.5)
    # downside breakout after the 5-min OR
    o[10:] = 99.0; c[10:] = 99.0; h[10:] = 99.1; l[10:] = 98.9

    def make(gap_mode):
        s = ORB(point_value=INST.point_value, open_minutes=5,
                risk_dollars=100.0, max_contracts=10, gap_mode=gap_mode)
        s._ranges.extend([2.0] * 14)
        s._prev_close = 95.0        # prev close far below -> gap UP
        return s

    d = DayData(day.date(), (idx.hour * 60 + idx.minute).to_numpy(),
                o, h, l, c, np.full(bars_per_day, 10.0))
    t_with = make("with").targets(d)
    t_against = make("against").targets(d)
    assert (t_with == 0).all()          # short blocked on gap-up day
    assert (t_against < 0).any()        # inverse filter takes the short
