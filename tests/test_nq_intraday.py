"""Guards for the NQ day-trading engine.

The two ways an intraday backtest silently lies: resolving a trade on bars
that came before (or at) the entry, and picking the favourable level when
one bar spans both. Both are pinned here.
"""
import numpy as np
import pandas as pd
import pytest
from propquant.nq_intraday import walk, run_setup, FRICTION_PTS, POINT_VALUE


def test_walk_takes_the_stop_when_one_minute_spans_both():
    res, px, k = walk(np.array([200.0]), np.array([1.0]),
                      entry=100, target=110, stop=90, is_long=True)
    assert res == -1 and px == 90


def test_walk_short_side_mirrors():
    res, px, k = walk(np.array([100.5]), np.array([88.0]),
                      entry=100, target=90, stop=110, is_long=False)
    assert res == 1 and px == 90


def test_walk_reports_unresolved():
    res, px, _ = walk(np.array([101.0]), np.array([99.0]), 100, 110, 90, True)
    assert res == 0 and px is None


def _fake_day(highs, lows, closes=None):
    n = len(highs)
    closes = closes if closes is not None else list(lows)
    s = pd.DataFrame({"open": lows, "high": highs, "low": lows, "close": closes})
    return {"date": pd.Timestamp("2020-01-02").date(), "rth": s, "prev_high": 0, "prev_low": 0,
            "prev_close": 0, "on_high": np.nan, "on_low": np.nan}


def test_trade_cannot_resolve_on_bars_at_or_before_entry():
    """A setup entering at bar 3 must ignore bars 0-3 entirely."""
    highs = [500.0, 500.0, 500.0, 500.0, 101.0, 101.0]   # bars 0-3 would hit any target
    lows = [1.0, 1.0, 1.0, 1.0, 99.0, 99.0]              # and any stop
    day = _fake_day(highs, lows)
    def setup(rec, p):
        return True, 3, 100.0, 110.0, 90.0               # enter at bar 3
    out = run_setup([day], setup, "t", "p")
    assert out["n"] == 1
    # bars 4-5 never reach 110 or 90 -> must be an unresolved, closed at the last close
    assert out["timeout"] == 1.0


def test_costs_are_charged_and_denominated_correctly():
    highs = [100.0, 120.0]; lows = [100.0, 100.0]
    day = _fake_day(highs, lows)
    def setup(rec, p):
        return True, 0, 100.0, 110.0, 90.0
    out = run_setup([day], setup, "t", "p")
    assert out["pts_per_trade"] == pytest.approx(10.0 - FRICTION_PTS)
    assert out["usd_per_trade"] == pytest.approx((10.0 - FRICTION_PTS) * POINT_VALUE)


def test_a_scratch_trade_is_a_loss_after_costs():
    """Exiting exactly at entry still loses the friction."""
    highs = [100.0, 100.0]; lows = [100.0, 100.0]
    day = _fake_day(highs, lows, closes=[100.0, 100.0])
    def setup(rec, p):
        return True, 0, 100.0, 200.0, 1.0
    out = run_setup([day], setup, "t", "p")
    assert out["pts_per_trade"] == pytest.approx(-FRICTION_PTS)
    assert out["win_rate"] == 0.0


def test_short_trade_pnl_sign():
    highs = [100.0, 100.0]; lows = [100.0, 80.0]
    day = _fake_day(highs, lows)
    def setup(rec, p):
        return False, 0, 100.0, 90.0, 110.0
    out = run_setup([day], setup, "t", "p")
    assert out["pts_per_trade"] == pytest.approx(10.0 - FRICTION_PTS)


def test_break_setup_is_skipped_when_price_gaps_through_the_level():
    """Regression: a stop order at a level cannot fill at that level if the
    market opened beyond it. NQ opens outside the prior day's range on 42%
    of sessions; filling those at the level gifted ~48 points each and
    fabricated a $107k/year result."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "nqd", "scripts/run_nq_daytrade.py")
    nqd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nqd)

    # market opens at 120, well above the 110 breakout level -> no trade
    s = pd.DataFrame({"open": [120.0] * 10, "high": [125.0] * 10,
                      "low": [119.0] * 10, "close": [120.0] * 10})
    assert nqd._first_break(s, 1, 110.0, 90.0) is None

    # market opens inside the range and then breaks up -> a real trade at 110
    s2 = pd.DataFrame({"open": [100.0] * 20, "high": [101.0] * 5 + [111.0] * 15,
                       "low": [99.0] * 20, "close": [100.0] * 20})
    got = nqd._first_break(s2, 1, 110.0, 90.0)
    assert got is not None
    is_long, k, entry = got
    assert is_long is True and entry == 110.0 and k >= 5


def test_max_bars_time_stop_exits_at_the_right_bar():
    """A 15-minute cap must abandon the trade at minute 15, not ride on."""
    highs = np.array([101.0] * 10 + [500.0] * 10)   # target only reachable after bar 10
    lows = np.array([99.0] * 20)
    res, px, k = walk(highs, lows, 100, 110, 90, True, max_bars=5)
    assert res == 0 and k == 5


def test_max_bars_still_honours_an_earlier_stop():
    highs = np.array([101.0, 101.0, 101.0])
    lows = np.array([99.0, 80.0, 99.0])
    res, px, k = walk(highs, lows, 100, 110, 90, True, max_bars=10)
    assert res == -1 and px == 90 and k == 1


def test_time_stop_marks_out_at_the_bar_it_exited_not_the_session_close():
    """Regression guard: marking a timed-out trade at the session close
    would hand it hours of extra drift it never held."""
    n = 30
    s = pd.DataFrame({"open": [100.0] * n, "high": [101.0] * n,
                      "low": [99.0] * n,
                      "close": [100.0] * 6 + [900.0] * (n - 6)})
    day = {"date": pd.Timestamp("2020-01-02").date(), "rth": s, "prev_high": 0,
           "prev_low": 0, "prev_close": 0, "on_high": np.nan, "on_low": np.nan}
    def setup(rec, p):
        return True, 0, 100.0, 500.0, 1.0
    out = run_setup([day], setup, "t", {}, max_bars=5)
    assert out["pts_per_trade"] == pytest.approx(-FRICTION_PTS)   # exited at 100, not 900
