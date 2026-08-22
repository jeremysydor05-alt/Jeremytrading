"""Engine correctness tests with hand-computed P&L.

Synthetic bars are used here ONLY to verify arithmetic — never to make
performance claims.
"""

import numpy as np
import pandas as pd
import pytest

from propquant.engine import Strategy, run_backtest
from propquant.instruments import Instrument

# frictionless instrument for clean arithmetic checks
FRICTIONLESS = Instrument("TEST", "test", tick_size=0.25, tick_value=12.50,
                          commission_rt=0.0, slippage_ticks=0.0)
COSTLY = Instrument("TEST2", "test", tick_size=0.25, tick_value=12.50,
                    commission_rt=4.0, slippage_ticks=1.0)


def make_bars(closes, opens=None):
    n = len(closes)
    closes = np.asarray(closes, float)
    opens = np.asarray(opens, float) if opens is not None else closes.copy()
    idx = pd.bdate_range("2024-01-01", periods=n)
    return pd.DataFrame({
        "open": opens,
        "high": np.maximum(opens, closes) + 1.0,
        "low": np.minimum(opens, closes) - 1.0,
        "close": closes,
    }, index=idx)


class HoldFromBar(Strategy):
    def __init__(self, start_i, qty):
        self.start_i, self.qty = start_i, qty

    def target_position(self, bars, i):
        return self.qty if i >= self.start_i else 0.0


def test_long_one_contract_pnl():
    # buy at bar1 open (=101), close of last bar 105: 4 points * $50/pt
    bars = make_bars(closes=[100, 102, 104, 105], opens=[100, 101, 103, 104.5])
    res = run_backtest(bars, HoldFromBar(0, 1), FRICTIONLESS)
    assert res.total_pnl == pytest.approx((105 - 101) * 50.0)


def test_short_position_pnl():
    bars = make_bars(closes=[100, 98, 97], opens=[100, 100, 98])
    res = run_backtest(bars, HoldFromBar(0, -2), FRICTIONLESS)
    # short 2 filled at 100, final close 97 -> +3 pts * 2 * $50
    assert res.total_pnl == pytest.approx(3 * 2 * 50.0)


def test_costs_charged_per_side():
    bars = make_bars(closes=[100, 100, 100, 100], opens=[100, 100, 100, 100])

    class InOut(Strategy):
        def target_position(self, bars, i):
            return 1.0 if i == 0 else 0.0

    res = run_backtest(bars, InOut(), COSTLY)
    # flat market: loss = full round trip = commission + 2 ticks slippage
    assert res.total_pnl == pytest.approx(-COSTLY.cost_per_round_trip())


def test_overnight_gap_attributed():
    # position held over a gap: open jumps from 100 close to 110 open
    bars = make_bars(closes=[100, 100, 111], opens=[100, 100, 110])
    res = run_backtest(bars, HoldFromBar(0, 1), FRICTIONLESS)
    # entry at bar1 open 100; final close 111 => 11 pts
    assert res.total_pnl == pytest.approx(11 * 50.0)
    # the gap day's pnl includes the 10-point gap + 1 intraday
    assert res.bar_pnl.iloc[2] == pytest.approx(11 * 50.0)


def test_daily_excursions_bracket_pnl():
    bars = make_bars(closes=[100, 95, 105], opens=[100, 99, 96])
    res = run_backtest(bars, HoldFromBar(0, 1), FRICTIONLESS)
    d = res.daily
    assert (d["min_excursion"] <= d[["pnl"]].min(axis=1)).all()
    assert (d["max_excursion"] >= d[["pnl"]].max(axis=1)).all()
    assert (d["min_excursion"] <= 0).all() and (d["max_excursion"] >= 0).all()


def test_no_lookahead_canary():
    """Truncating future bars must not change past decisions."""
    rng = np.random.default_rng(3)
    closes = 100 + np.cumsum(rng.normal(0, 1, 300))
    bars = make_bars(closes)

    from propquant.strategies.tsmom import TSMomentum
    strat = lambda: TSMomentum(lookback_days=50, vol_days=20,
                               daily_risk_dollars=100, point_value=50.0)
    full = [strat().target_position(bars, i) for i in range(250)]
    trunc = [strat().target_position(bars.iloc[:251], i) for i in range(250)]
    assert full == trunc
