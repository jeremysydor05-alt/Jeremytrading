"""Hand-computed checks on the ORB sweep kernel.

Every expected number in this file was worked out by hand from the bar
table in the docstring of each test, not read back off the implementation.
"""

import numpy as np
import pandas as pd
import pytest

from propquant.orb_sweep import (
    SLOTS, STAT_NAMES, build_session_grid, km_median, per_session_runs,
    per_session_timing, results_frame, slot_to_et, spearman, sweep,
)

IDX = {name: i for i, name in enumerate(STAT_NAMES)}


def make_session(highs, lows, closes):
    """One session whose first len(highs) slots are real bars."""
    n = len(highs)
    high = np.full((1, SLOTS), np.nan)
    low = np.full((1, SLOTS), np.nan)
    close = np.full((1, SLOTS), np.nan)
    high[0, :n] = highs
    low[0, :n] = lows
    close[0, :n] = closes
    return (high, low, close,
            np.array([0], np.int32), np.array([n], np.int32))


def test_long_breakout_hand_computed():
    """slot:   0     1     2     3     4     5..9
    high:      10    11    12    13    12    10
    low:        9    10    10    11    10     9
    close:      9.5  10.5  11.5  12.5  10.5   9.5

    Window s=0, L=2 -> range high 11, low 9 (width 2).
    First close outside: slot 2 (11.5 > 11) -> long, entry 11.5.
    Excursion: high 12 then 13 at slot 3; slot 4 closes 10.5 <= 11, which
    ends the run and contributes its high (12, no new peak). Peak 13.
    Run = 13 - 11.5 = 1.5 pts = 0.75R; 0 bars to breakout, 2 bars of run.
    """
    highs = [10, 11, 12, 13, 12, 10, 10, 10, 10, 10]
    lows = [9, 10, 10, 11, 10, 9, 9, 9, 9, 9]
    closes = [9.5, 10.5, 11.5, 12.5, 10.5, 9.5, 9.5, 9.5, 9.5, 9.5]

    acc = sweep(*make_session(highs, lows, closes), min_len=2, max_len=2, n_chunks=1)
    at = lambda k: acc[IDX[k], 0, 0]        # length index 0 (L=2), start slot 0

    assert at("n_setup") == 1
    assert at("n_bo") == 1
    assert at("n_long") == 1
    assert at("n_eod") == 0
    assert at("sum_pts") == pytest.approx(1.5)
    assert at("sumsq_pts") == pytest.approx(2.25)
    assert at("sum_r") == pytest.approx(0.75)
    assert at("sum_pct") == pytest.approx(100 * 1.5 / 11.5)
    assert at("sum_ttb") == pytest.approx(0.0)
    assert at("sum_dur") == pytest.approx(2.0)
    assert at("sum_range") == pytest.approx(2.0)


def test_short_breakout_and_eod_cap():
    """slot:   0     1     2     3     4     5
    high:      10    11    10     9     8     8
    low:        9    10     8     7     6     6
    close:      9.5  10.5   8.5   7.5   6.5   6.5

    Window s=0, L=2 -> range high 11, low 9.
    First close outside: slot 2 (8.5 < 9) -> short, entry 8.5.
    Price never closes back at/above 9, so the run is capped at the last
    slot (5) and n_eod is charged. Trough = min low over slots 2..5 = 6.
    Run = 8.5 - 6 = 2.5 pts; range width 2 -> 1.25R; run lasts 3 bars.
    """
    highs = [10, 11, 10, 9, 8, 8]
    lows = [9, 10, 8, 7, 6, 6]
    closes = [9.5, 10.5, 8.5, 7.5, 6.5, 6.5]

    acc = sweep(*make_session(highs, lows, closes), min_len=2, max_len=2, n_chunks=1)
    at = lambda k: acc[IDX[k], 0, 0]

    assert at("n_bo") == 1
    assert at("n_long") == 0
    assert at("n_eod") == 1
    assert at("sum_pts") == pytest.approx(2.5)
    assert at("sum_r") == pytest.approx(1.25)
    assert at("sum_dur") == pytest.approx(3.0)


def test_no_breakout_counts_as_setup_but_not_run():
    """Price stays strictly inside the range forever: a setup, but no
    breakout, so it must not contribute to any run total."""
    highs = [10, 11, 10.5, 10.5, 10.5, 10.5]
    lows = [9, 10, 9.5, 9.5, 9.5, 9.5]
    closes = [9.5, 10.5, 10.0, 10.0, 10.0, 10.0]

    acc = sweep(*make_session(highs, lows, closes), min_len=2, max_len=2, n_chunks=1)
    at = lambda k: acc[IDX[k], 0, 0]

    assert at("n_setup") == 1
    assert at("n_bo") == 0
    assert at("sum_pts") == 0.0


def test_degenerate_range_is_skipped():
    """A flat range (high == low) is not a tradeable setup at all."""
    flat = [10] * 6
    acc = sweep(*make_session(flat, flat, flat), min_len=2, max_len=2, n_chunks=1)
    assert acc[IDX["n_setup"], 0, 0] == 0
    assert acc[IDX["n_bo"], 0, 0] == 0


def test_breakout_must_be_strictly_outside_and_after_the_window():
    """A bar *inside* the window that closes beyond the eventual range
    must not trigger, and touching the boundary exactly is not a break.

    slot:   0     1     2     3     4
    high:   10    11    11    12    12
    low:     9    10    10    10    10
    close:   9.5  11.0  11.0  11.5  11.5

    Range over slots 0-1 is 9..11. Slot 2 closes exactly at 11 -> not
    strictly outside, no trigger. Slot 3 closes 11.5 -> breakout there.
    So bars_to_breakout = 3 - 2 = 1.
    """
    highs = [10, 11, 11, 12, 12]
    lows = [9, 10, 10, 10, 10]
    closes = [9.5, 11.0, 11.0, 11.5, 11.5]

    acc = sweep(*make_session(highs, lows, closes), min_len=2, max_len=2, n_chunks=1)
    assert acc[IDX["n_bo"], 0, 0] == 1
    assert acc[IDX["sum_ttb"], 0, 0] == pytest.approx(1.0)


def test_incremental_range_matches_naive_for_all_lengths():
    """The kernel builds range extremes incrementally in L; check that
    against a plain numpy rolling max/min on random data."""
    rng = np.random.default_rng(0)
    n = 200
    mid = 100 + np.cumsum(rng.normal(0, 0.5, n))
    highs = mid + rng.uniform(0.1, 1.0, n)
    lows = mid - rng.uniform(0.1, 1.0, n)
    closes = mid

    high, low, close, fv, nv = make_session(highs, lows, closes)
    acc = sweep(high, low, close, fv, nv, min_len=2, max_len=30, n_chunks=1)

    # mean_range_pts per (L, s) must equal the naive window width
    for li, L in enumerate([2, 7, 19, 30]):
        li = L - 2
        for s in (0, 5, 60, 150):
            if s + L >= n:
                continue
            want = highs[s:s + L].max() - lows[s:s + L].min()
            assert acc[IDX["sum_range"], li, s] == pytest.approx(want)


def test_chunking_does_not_change_totals():
    """Splitting sessions across parallel chunks must be exactly additive."""
    rng = np.random.default_rng(7)
    n_sess, n = 12, 300
    high = np.full((n_sess, SLOTS), np.nan)
    low = np.full((n_sess, SLOTS), np.nan)
    close = np.full((n_sess, SLOTS), np.nan)
    for d in range(n_sess):
        mid = 100 + np.cumsum(rng.normal(0, 0.5, n))
        high[d, :n] = mid + rng.uniform(0.1, 1.0, n)
        low[d, :n] = mid - rng.uniform(0.1, 1.0, n)
        close[d, :n] = mid
    fv = np.zeros(n_sess, np.int32)
    nv = np.full(n_sess, n, np.int32)

    a1 = sweep(high, low, close, fv, nv, 2, 30, n_chunks=1)
    a5 = sweep(high, low, close, fv, nv, 2, 30, n_chunks=5)
    assert np.allclose(a1, a5)


def test_session_grid_slot_mapping_and_date_roll():
    """18:00 ET is slot 0 and belongs to the *next* day's session;
    16:59 ET is the last slot of the session named for that same day."""
    ts = pd.to_datetime([
        "2024-03-11 22:00:00+00:00",   # 18:00 ET Mon -> Tue session, slot 0
        "2024-03-12 20:59:00+00:00",   # 16:59 ET Tue -> Tue session, last slot
    ])
    df = pd.DataFrame({"ts_event": ts, "high": [1.0, 2.0],
                       "low": [1.0, 2.0], "close": [1.0, 2.0]})
    high, low, close, fv, nv, dates = build_session_grid(df)

    assert len(dates) == 1
    assert pd.Timestamp(dates[0]).date() == pd.Timestamp("2024-03-12").date()
    assert close[0, 0] == 1.0
    assert close[0, SLOTS - 1] == 2.0
    assert fv[0] == 0 and nv[0] == SLOTS


def test_session_grid_is_dst_correct():
    """The session must still open at slot 0 on the other side of a DST
    change -- 18:00 ET is 23:00 UTC in winter, 22:00 UTC in summer."""
    winter = pd.DataFrame({"ts_event": pd.to_datetime(["2024-01-08 23:00:00+00:00"]),
                           "high": [1.0], "low": [1.0], "close": [1.0]})
    summer = pd.DataFrame({"ts_event": pd.to_datetime(["2024-07-08 22:00:00+00:00"]),
                           "high": [1.0], "low": [1.0], "close": [1.0]})
    for df in (winter, summer):
        _, _, close, fv, _, _ = build_session_grid(df)
        assert fv[0] == 0
        assert close[0, 0] == 1.0


def test_missing_minutes_forward_fill_flat():
    """A gap inside the session becomes a flat bar at the previous close,
    which can neither break a range nor extend a run."""
    ts = pd.to_datetime(["2024-03-11 22:00:00+00:00",    # slot 0
                         "2024-03-11 22:03:00+00:00"])   # slot 3, gap at 1-2
    df = pd.DataFrame({"ts_event": ts, "high": [10.0, 12.0],
                       "low": [9.0, 11.0], "close": [9.5, 11.5]})
    high, low, close, fv, nv, _ = build_session_grid(df)
    assert nv[0] == 4
    for t in (1, 2):
        assert high[0, t] == low[0, t] == close[0, t] == 9.5


def test_per_session_runs_agrees_with_the_sweep():
    """The per-session extractor and the aggregate kernel are separate code
    paths; their means must agree on random multi-session data."""
    rng = np.random.default_rng(3)
    n_sess, n = 25, 400
    high = np.full((n_sess, SLOTS), np.nan)
    low = np.full((n_sess, SLOTS), np.nan)
    close = np.full((n_sess, SLOTS), np.nan)
    for d in range(n_sess):
        mid = 100 + np.cumsum(rng.normal(0, 0.4, n))
        high[d, :n] = mid + rng.uniform(0.05, 0.8, n)
        low[d, :n] = mid - rng.uniform(0.05, 0.8, n)
        close[d, :n] = mid
    fv = np.zeros(n_sess, np.int32)
    nv = np.full(n_sess, n, np.int32)

    acc = sweep(high, low, close, fv, nv, 2, 30)
    combos = [(3, 2), (17, 9), (100, 30), (250, 15), (0, 5)]
    runs = per_session_runs(high, low, close, fv, nv, combos)

    for i, (s, L) in enumerate(combos):
        li = L - 2
        ok = ~np.isnan(runs[i])
        assert ok.sum() == acc[IDX["n_bo"], li, s]
        assert runs[i][ok].sum() == pytest.approx(acc[IDX["sum_pts"], li, s])


def test_per_session_runs_hand_computed():
    """Same bar table as the long-breakout test: the single session's run
    must come back as 1.5 points."""
    highs = [10, 11, 12, 13, 12, 10, 10, 10, 10, 10]
    lows = [9, 10, 10, 11, 10, 9, 9, 9, 9, 9]
    closes = [9.5, 10.5, 11.5, 12.5, 10.5, 9.5, 9.5, 9.5, 9.5, 9.5]
    runs = per_session_runs(*make_session(highs, lows, closes), [(0, 2)])
    assert runs.shape == (1, 1)
    assert runs[0, 0] == pytest.approx(1.5)


def test_spearman_matches_known_values():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    # monotone but non-linear -> rank correlation is still exactly 1
    assert spearman([1, 2, 3, 4], [1, 4, 9, 16]) == pytest.approx(1.0)


def test_slot_to_et_labels():
    assert slot_to_et(0) == "18:00"
    assert slot_to_et(360) == "00:00"
    assert slot_to_et(1379) == "16:59"
    # 09:30 ET is 15.5h after the 18:00 open
    assert slot_to_et(930) == "09:30"


def test_results_frame_means_and_labels():
    highs = [10, 11, 12, 13, 12, 10, 10, 10, 10, 10]
    lows = [9, 10, 10, 11, 10, 9, 9, 9, 9, 9]
    closes = [9.5, 10.5, 11.5, 12.5, 10.5, 9.5, 9.5, 9.5, 9.5, 9.5]
    acc = sweep(*make_session(highs, lows, closes), min_len=2, max_len=2, n_chunks=1)
    df = results_frame(acc, min_len=2)

    row = df[(df["start_slot"] == 0) & (df["length_min"] == 2)].iloc[0]
    assert row["mean_pts"] == pytest.approx(1.5)
    assert row["mean_r"] == pytest.approx(0.75)
    assert row["bo_rate"] == pytest.approx(1.0)
    assert row["window_et"] == "18:00-18:02"


def test_timing_hand_computed_long():
    """Same table as test_long_breakout_hand_computed: breakout at slot 2,
    slot 4 is the first close back inside (10.5 <= range high 11), so the
    return takes 2 bars and is not censored."""
    highs = [10, 11, 12, 13, 12, 10, 10, 10, 10, 10]
    lows = [9, 10, 10, 11, 10, 9, 9, 9, 9, 9]
    closes = [9.5, 10.5, 11.5, 12.5, 10.5, 9.5, 9.5, 9.5, 9.5, 9.5]
    bo, end, cens = per_session_timing(*make_session(highs, lows, closes), [(0, 2)])
    assert bo[0, 0] == 2
    assert end[0, 0] == 4
    assert cens[0, 0] == 0


def test_timing_marks_censored_when_price_never_returns():
    """Short breakout that never closes back at/above the range low: the
    end is pinned to the last slot and the row is flagged censored."""
    highs = [10, 11, 10, 9, 8, 8]
    lows = [9, 10, 8, 7, 6, 6]
    closes = [9.5, 10.5, 8.5, 7.5, 6.5, 6.5]
    bo, end, cens = per_session_timing(*make_session(highs, lows, closes), [(0, 2)])
    assert bo[0, 0] == 2
    assert end[0, 0] == 5          # last valid slot
    assert cens[0, 0] == 1


def test_timing_agrees_with_sweep_durations():
    """The timing extractor and the aggregate kernel are separate code
    paths; total duration and censoring counts must match."""
    rng = np.random.default_rng(11)
    n_sess, n = 30, 400
    high = np.full((n_sess, SLOTS), np.nan)
    low = np.full((n_sess, SLOTS), np.nan)
    close = np.full((n_sess, SLOTS), np.nan)
    for d in range(n_sess):
        mid = 100 + np.cumsum(rng.normal(0, 0.4, n))
        high[d, :n] = mid + rng.uniform(0.05, 0.8, n)
        low[d, :n] = mid - rng.uniform(0.05, 0.8, n)
        close[d, :n] = mid
    fv = np.zeros(n_sess, np.int32)
    nv = np.full(n_sess, n, np.int32)

    acc = sweep(high, low, close, fv, nv, 2, 30)
    combos = [(3, 2), (17, 9), (100, 30), (250, 15)]
    bo, end, cens = per_session_timing(high, low, close, fv, nv, combos)

    for i, (s, L) in enumerate(combos):
        li = L - 2
        ok = bo[i] >= 0
        assert ok.sum() == acc[IDX["n_bo"], li, s]
        assert (end[i][ok] - bo[i][ok]).sum() == pytest.approx(acc[IDX["sum_dur"], li, s])
        assert cens[i][ok].sum() == acc[IDX["n_eod"], li, s]


def test_km_median_matches_plain_median_without_censoring():
    d = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert km_median(d, [0]*10) == pytest.approx(np.median(d), abs=1.0)


def test_km_median_is_not_dragged_down_by_censoring():
    """Six real returns at 1-6 min, four runs still going at 3 min. The
    naive median of all ten values understates; KM must not."""
    dur = [1, 2, 3, 4, 5, 6, 3, 3, 3, 3]
    cens = [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]
    naive = np.median(dur)
    km = km_median(dur, cens)
    assert km > naive


def test_km_median_nan_when_survival_never_reaches_half():
    """If almost everything is censored the median is beyond the data and
    must be reported as unknown rather than invented."""
    dur = [5, 9, 9, 9, 9, 9, 9, 9, 9, 9]
    cens = [0, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    assert np.isnan(km_median(dur, cens))
