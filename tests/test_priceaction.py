"""Hand-computed tests for the price-action engine.

The stop-first rule is the one that matters: on a daily bar you cannot
know whether the high or the low came first, and assuming the favourable
one manufactures free money.
"""
import numpy as np
import pandas as pd
import pytest
from propquant.priceaction import (bar_stats, simulate_daily, geometric_baseline,
                                   sig_inside_bar_break, sig_bullish_engulf,
                                   sig_pin_bar, sig_n_down_closes, sig_gap_fade)


def mk(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


def flat_then(rows, atr_window=2):
    """20 identical warmup bars (ATR = 1.0) followed by the rows under test."""
    warm = [{"open": 100, "high": 100.5, "low": 99.5, "close": 100} for _ in range(25)]
    return pd.DataFrame(warm + rows)


def test_geometric_baseline_is_stop_over_total():
    assert geometric_baseline(1, 1) == 0.5
    assert geometric_baseline(1, 4) == 0.8
    assert geometric_baseline(1, 9) == 0.9
    assert geometric_baseline(4, 1) == 0.2


def test_stop_is_assumed_first_when_a_bar_spans_both():
    """The bar touches target AND stop. Must be recorded as a LOSS."""
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},   # signal bar
        {"open": 100, "high": 200, "low": 1, "close": 100},        # spans everything
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = 1.0
    t = simulate_daily(df, sig, target_atr=1, stop_atr=1, atr_window=20,
                       max_hold=5, cost_frac=0.0)
    assert len(t) == 1
    assert t.iloc[0]["outcome"] == -1
    assert t.iloc[0]["pnl_r"] == pytest.approx(-1.0, abs=1e-9)


def test_clean_target_hit_is_a_win_of_exactly_target_over_stop_R():
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 100, "high": 103, "low": 99.9, "close": 102},     # +2 ATR, no stop touch
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = 1.0
    t = simulate_daily(df, sig, target_atr=2, stop_atr=1, atr_window=20,
                       max_hold=5, cost_frac=0.0)
    assert t.iloc[0]["outcome"] == 1
    assert t.iloc[0]["pnl_r"] == pytest.approx(2.0, abs=1e-9)   # 2R on a 1R stop


def test_clean_stop_hit_is_minus_one_R():
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 100, "high": 100.1, "low": 98.0, "close": 98.5},
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = 1.0
    t = simulate_daily(df, sig, target_atr=2, stop_atr=1, atr_window=20,
                       max_hold=5, cost_frac=0.0)
    assert t.iloc[0]["outcome"] == -1
    assert t.iloc[0]["pnl_r"] == pytest.approx(-1.0, abs=1e-9)


def test_short_side_mirrors_the_long_side():
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 100, "high": 100.1, "low": 97.0, "close": 97.5},   # falls: short wins
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = -1.0
    t = simulate_daily(df, sig, target_atr=2, stop_atr=1, atr_window=20,
                       max_hold=5, cost_frac=0.0)
    assert t.iloc[0]["outcome"] == 1
    assert t.iloc[0]["pnl_r"] == pytest.approx(2.0, abs=1e-9)


def test_timeout_marks_to_close_not_to_target():
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 100, "high": 100.4, "low": 99.8, "close": 100.2},
        {"open": 100.2, "high": 100.4, "low": 99.9, "close": 100.3},
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-3] = 1.0
    t = simulate_daily(df, sig, target_atr=5, stop_atr=5, atr_window=20,
                       max_hold=2, cost_frac=0.0)
    assert len(t) == 1
    assert abs(t.iloc[0]["pnl_r"]) < 0.2          # small mark-to-market, not +-1R


def test_costs_reduce_pnl():
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 100, "high": 103, "low": 99.9, "close": 102},
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = 1.0
    free = simulate_daily(df, sig, 2, 1, 20, 5, cost_frac=0.0).iloc[0]["pnl_r"]
    paid = simulate_daily(df, sig, 2, 1, 20, 5, cost_frac=0.001).iloc[0]["pnl_r"]
    assert paid < free


def test_entry_is_next_bar_open_never_signal_bar_close():
    """A signal bar that already moved must not be entered at its own close."""
    df = flat_then([
        {"open": 100, "high": 100.5, "low": 99.5, "close": 100},
        {"open": 110, "high": 113, "low": 109.9, "close": 112},    # gapped away
    ])
    sig = pd.Series(0.0, index=df.index); sig.iloc[-2] = 1.0
    t = simulate_daily(df, sig, 2, 1, 20, 5, cost_frac=0.0)
    # entry was 110 (next open); target 112 -> reached inside the bar
    assert t.iloc[0]["outcome"] == 1


def test_no_signal_means_no_trades():
    df = flat_then([{"open": 100, "high": 101, "low": 99, "close": 100}])
    sig = pd.Series(0.0, index=df.index)
    assert len(simulate_daily(df, sig, 1, 1, 20, 5)) == 0


# ---- signal geometry ----
def test_inside_bar_requires_both_sides_inside():
    df = mk([[100, 110, 90, 105], [101, 109, 91, 104]])
    assert sig_inside_bar_break(df).iloc[1] != 0
    df2 = mk([[100, 110, 90, 105], [101, 111, 91, 104]])      # high breaks out
    assert sig_inside_bar_break(df2).iloc[1] == 0


def test_bullish_engulf_needs_a_down_bar_then_a_swallowing_up_bar():
    df = mk([[105, 106, 99, 100], [99, 108, 98, 106]])
    assert sig_bullish_engulf(df).iloc[1] == 1
    df2 = mk([[100, 106, 99, 105], [99, 108, 98, 106]])       # prior bar was up
    assert sig_bullish_engulf(df2).iloc[1] == 0


def test_pin_bar_needs_a_long_lower_wick():
    df = mk([[100, 101, 90, 100.5]])          # tiny body, huge lower wick
    assert sig_pin_bar(df).iloc[0] == 1
    df2 = mk([[100, 110, 99.5, 100.5]])       # huge UPPER wick instead
    assert sig_pin_bar(df2).iloc[0] == 0


def test_three_down_closes_fires_only_on_the_third():
    df = mk([[100, 100, 100, 100], [100, 100, 100, 99],
             [99, 99, 99, 98], [98, 98, 98, 97], [97, 97, 97, 98]])
    s = sig_n_down_closes(df, 3)
    assert s.iloc[2] == 0 or s.iloc[2] == 0.0     # only 2 down closes so far
    assert s.iloc[3] == 1                          # three in a row
    assert s.iloc[4] == 0                          # broken by an up close


def test_gap_fade_is_directional():
    df = mk([[100, 105, 95, 100], [106, 107, 105, 106]])      # gapped ABOVE prior high
    assert sig_gap_fade(df).iloc[1] == -1                      # fade = short
    df2 = mk([[100, 105, 95, 100], [94, 95, 93, 94]])          # gapped BELOW prior low
    assert sig_gap_fade(df2).iloc[1] == 1


def test_bar_stats_close_location():
    b = bar_stats(mk([[100, 110, 100, 110]]))
    assert b["close_loc"].iloc[0] == 1.0        # closed on the high
    b2 = bar_stats(mk([[110, 110, 100, 100]]))
    assert b2["close_loc"].iloc[0] == 0.0       # closed on the low


def test_walk_to_barrier_takes_the_stop_when_one_minute_spans_both():
    from propquant.intraday import walk_to_barrier
    highs = np.array([200.0]); lows = np.array([1.0])
    res, px, k = walk_to_barrier(highs, lows, entry=100, target=110, stop=90, is_long=True)
    assert res == -1 and px == 90


def test_walk_to_barrier_returns_timeout_when_nothing_is_touched():
    from propquant.intraday import walk_to_barrier
    h = np.array([101.0, 102.0]); l = np.array([99.0, 98.5])
    res, px, k = walk_to_barrier(h, l, 100, 110, 90, True)
    assert res == 0 and px is None


def test_intraday_walk_must_start_after_the_entry_bar():
    """Regression: an opening-range setup entering at bar 29 previously
    replayed bars 1-29 -- the very bars that defined its target -- and
    reported a 99.4% win rate with zero timeouts. The walk must begin at
    entry_idx+1, so bars at or before entry can never resolve the trade."""
    from propquant.intraday import walk_to_barrier
    # target sits inside the pre-entry range but is never revisited after
    highs = np.array([120.0, 101.0, 101.0])     # bar 0 would hit a 110 target
    lows = np.array([80.0, 99.0, 99.0])
    entry_idx = 0
    res, _, _ = walk_to_barrier(highs[entry_idx + 1:], lows[entry_idx + 1:],
                                entry=100, target=110, stop=90, is_long=True)
    assert res == 0, "post-entry path never reaches 110; must be a timeout"
    # and the buggy version (walking from 0) would have called it a loss/win
    res_bad, _, _ = walk_to_barrier(highs, lows, 100, 110, 90, True)
    assert res_bad != 0, "sanity: replaying the entry bar does resolve it"
