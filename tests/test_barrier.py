"""Hand-computed tests for the barrier engine. If these fail, no result below is trustworthy."""
import numpy as np
import pytest
from propquant.barrier import (run_barrier_trades, streak_stats, analytic_p_win,
                               required_barrier, forward_streak_from_every_start)


def test_two_clean_wins():
    o, d = run_barrier_trades(np.array([0.0, 0.5, 1.0]), b=0.4)
    assert list(o) == [1, 1] and list(d) == [1, 1]


def test_single_loss():
    o, _ = run_barrier_trades(np.array([0.0, -0.5]), b=0.4)
    assert list(o) == [-1]


def test_unresolved_tail_is_dropped_not_counted():
    # never travels 0.4 in either direction -> zero completed trades
    o, _ = run_barrier_trades(np.array([0.0, 0.1, 0.2, 0.1]), b=0.4)
    assert len(o) == 0


def test_chain_restarts_from_exit_level_not_from_zero():
    # +0.5 (win) then needs to reach 1.0 or 0.0 from 0.5; 0.05 is a loss
    o, _ = run_barrier_trades(np.array([0.0, 0.5, 0.05]), b=0.4)
    assert list(o) == [1, -1]


def test_streak_counts_overlapping_triples():
    st = streak_stats(np.array([1, 1, 1, -1, 1]), k=3)
    assert st["n_windows"] == 3          # (1,1,1) (1,1,-1) (1,-1,1)
    assert st["n_streaks"] == 1
    assert st["p_3_streak"] == pytest.approx(1 / 3)
    assert st["p_win"] == pytest.approx(4 / 5)


def test_iid_benchmark_is_p_cubed():
    st = streak_stats(np.array([1, 1, 1, 1]), k=3)
    assert st["p_3_iid_benchmark"] == pytest.approx(1.0)


def test_analytic_matches_monte_carlo():
    """The gambler's-ruin formula must match a simulated random walk."""
    m, s, b = 0.10, 0.10, 0.067          # ~Sharpe 1.0
    rng = np.random.default_rng(7)
    dt = 1 / 252
    wins = 0
    N = 4000
    for _ in range(N):
        x = 0.0
        for _ in range(20000):
            x += m * dt + s * np.sqrt(dt) * rng.standard_normal()
            if x >= b:
                wins += 1; break
            if x <= -b:
                break
    mc = wins / N
    assert abs(mc - analytic_p_win(m, s, b)) < 0.02


def test_required_barrier_roundtrips():
    b = required_barrier(0.08, 0.16, 0.7937)
    assert analytic_p_win(0.08, 0.16, b) == pytest.approx(0.7937, abs=1e-4)


def test_no_lookahead_barrier_uses_only_forward_path():
    """Truncating the future must never change an already-resolved trade."""
    path = np.cumsum(np.r_[0.0, np.random.default_rng(3).standard_normal(500) * 0.01])
    full, _ = run_barrier_trades(path, 0.05)
    part, _ = run_barrier_trades(path[:300], 0.05)
    assert list(full[:len(part)]) == list(part)


def test_forward_streak_all_up_path_is_certain():
    eq = np.linspace(0, 5, 200)
    r = forward_streak_from_every_start(eq, b=0.4, k=3, step=10)
    assert r["p_3_streak"] == 1.0


def test_portfolio_has_no_lookahead():
    """Scrambling the future must not change any past portfolio return.

    Builds the portfolio twice on identical history; the second copy has
    every return after day 800 replaced with noise. If a weight, a vol
    estimate or the leverage used future data, the pre-800 net returns
    would differ.
    """
    import pandas as pd
    from propquant.portfolio import build_portfolio
    rng = np.random.default_rng(11)
    idx = pd.bdate_range("2012-01-02", periods=1200)
    cols = ["ES", "NQ", "ZN", "ZB", "GC", "CL"]
    base = pd.DataFrame(rng.standard_normal((1200, len(cols))) * 0.01 + 0.0002,
                        index=idx, columns=cols)
    alt = base.copy()
    alt.iloc[800:] = rng.standard_normal((400, len(cols))) * 0.05   # scrambled future

    a = build_portfolio(base)["net"]
    b = build_portfolio(alt)["net"]
    common = a.index.intersection(b.index)
    common = common[common < idx[800]]
    assert len(common) > 300
    np.testing.assert_allclose(a.loc[common].values, b.loc[common].values, atol=1e-12)


def test_shiller_loads_and_is_sane():
    """Guards the long-run dataset the headline result rests on."""
    from propquant.shiller import load_shiller, XLS
    if not XLS.exists():
        import pytest as _p
        _p.skip("shiller.xls not downloaded")
    d = load_shiller()
    assert len(d) > 1800                       # ~154 years of months
    assert str(d.index[0]) == "1871-02"
    m = d["logtr"].mean() * 12
    s = d["logtr"].std() * np.sqrt(12)
    assert 0.06 < m < 0.11                     # long-run equity log drift
    assert 0.11 < s < 0.18                     # long-run equity vol
    # total return must beat price-only return (dividends are additive)
    assert d["logtr"].mean() > np.log(d["P"] / d["P"].shift(1)).mean()


def test_wide_bracket_beats_narrow_on_a_drifting_series():
    """The core claim: on a positive-drift series, widening a 1:1 bracket
    raises the win rate. If this ever fails, the whole result is wrong."""
    rng = np.random.default_rng(5)
    r = rng.standard_normal(200_000) * 0.01 + 0.0004      # Sharpe ~0.63/yr equivalent
    eq = np.concatenate([[0.0], np.cumsum(r)])
    ps = [streak_stats(run_barrier_trades(eq, b)[0], 3)["p_win"]
          for b in (0.02, 0.05, 0.10, 0.20)]
    assert all(ps[i] < ps[i + 1] for i in range(len(ps) - 1)), ps
    assert ps[-1] > 0.75


def test_dollar_bracket_is_truly_one_to_one_in_cash():
    """A log-symmetric bracket is NOT 1:1 in money. This guards that bug."""
    from propquant.barrier import dollar_bracket
    for q in (0.10, 0.25, 0.40):
        up, dn = dollar_bracket(q)
        assert np.exp(up) - 1 == pytest.approx(q)        # target = +q in cash
        assert np.exp(dn) - 1 == pytest.approx(-q)       # stop   = -q in cash
        assert abs(dn) > up                              # asymmetric in log space
    # the bug being guarded: log-symmetric 0.25 pays 1.29x what it risks
    assert (np.exp(0.25) - 1) / (1 - np.exp(-0.25)) == pytest.approx(1.2840, abs=1e-3)


def test_dollar_bracket_trades_resolve_at_the_right_cash_levels():
    from propquant.barrier import dollar_bracket
    up, dn = dollar_bracket(0.25)
    # +25% exactly -> a win; -25% exactly -> a loss
    o, _ = run_barrier_trades(np.array([0.0, np.log(1.25)]), up, dn)
    assert list(o) == [1]
    o, _ = run_barrier_trades(np.array([0.0, np.log(0.75)]), up, dn)
    assert list(o) == [-1]
    # -22% is NOT yet a 25% loss, and +24% is not yet a win
    o, _ = run_barrier_trades(np.array([0.0, np.log(0.78), np.log(1.24)]), up, dn)
    assert len(o) == 0


def test_asymmetric_barriers_are_actually_honoured():
    """Down barrier must be used, not silently mirrored from the up one."""
    o, _ = run_barrier_trades(np.array([0.0, -0.20]), b=0.10, b_down=-0.30)
    assert len(o) == 0                    # -0.20 has not reached -0.30
    o, _ = run_barrier_trades(np.array([0.0, -0.35]), b=0.10, b_down=-0.30)
    assert list(o) == [-1]


def _era_clears(d, q, lo, hi):
    from propquant.barrier import dollar_bracket
    up, dn = dollar_bracket(q)
    mask = (d.index.year >= lo) & (d.index.year < hi)
    eq = np.concatenate([[0.0], np.cumsum(d["logtr"].values[mask])])
    o, _ = run_barrier_trades(eq, up, dn)
    return streak_stats(o, 3)["p_3_streak"]


def test_which_widths_clear_every_era():
    """Pins the corrected claim.

    An earlier draft asserted 25% was the NARROWEST width clearing every
    30-year era. That was wrong -- only 20% and 25% had been tested, and
    15% clears too (and is nearly twice as fast). 20% is the odd one out:
    it fails 1871-1900 on a 15-trade sample. Non-monotonic in width, which
    is exactly why the verdict must be computed rather than reasoned about.
    """
    from propquant.shiller import load_shiller, XLS
    if not XLS.exists():
        import pytest as _p
        _p.skip("shiller.xls not downloaded")
    d = load_shiller()
    eras = [(1871, 1900), (1900, 1930), (1930, 1960), (1960, 1990), (1990, 2025)]
    clears = {q: all(_era_clears(d, q, lo, hi) > 0.5 for lo, hi in eras)
              for q in (0.15, 0.20, 0.25, 0.30)}
    assert clears[0.15] is True
    assert clears[0.20] is False          # 1871-1900 fails at 38.5%
    assert clears[0.25] is True
    assert clears[0.30] is True
    assert min(q for q, v in clears.items() if v) == 0.15


def test_narrow_widths_do_not_clear_the_bar():
    """A 10% bracket sits ON the 50% threshold, not above it."""
    from propquant.shiller import load_shiller, XLS
    from propquant.barrier import dollar_bracket
    if not XLS.exists():
        import pytest as _p
        _p.skip("shiller.xls not downloaded")
    d = load_shiller()
    eq = np.concatenate([[0.0], np.cumsum(d["logtr"].values)])
    o, _ = run_barrier_trades(eq, *dollar_bracket(0.10))
    p3 = streak_stats(o, 3)["p_3_streak"]
    assert p3 == pytest.approx(0.50, abs=0.01)   # exactly at the bar, no margin


def test_hundred_percent_win_rate_is_a_statement_about_the_stop_depth():
    """The 100% win-rate config wins because its stop is deeper than the
    worst drawdown in the sample -- not because of any predictive edge.

    Worst S&P total-return peak-to-trough 1871-2024 is -81.76% (Sep 1929
    to Jun 1932). A stop deeper than that can never fire, so every trade
    resolves at its target. A stop shallower than it does fire.
    """
    from propquant.shiller import load_shiller, XLS
    if not XLS.exists():
        import pytest as _p
        _p.skip("shiller.xls not downloaded")
    d = load_shiller()
    eq = np.concatenate([[0.0], np.cumsum(d["logtr"].values)])
    lvl = np.exp(eq)
    worst = (lvl / np.maximum.accumulate(lvl) - 1).min()
    assert worst == pytest.approx(-0.8176, abs=0.002)

    deep, _ = run_barrier_trades(eq, np.log1p(0.005), np.log1p(-0.90))
    assert (deep > 0).all(), "a stop below the worst drawdown must never fire"
    assert len(deep) > 400

    shallow, _ = run_barrier_trades(eq, np.log1p(0.005), np.log1p(-0.80))
    assert (shallow < 0).any(), "a stop above the worst drawdown must fire"


def test_chain_cagr_matches_buy_and_hold_because_it_captures_the_same_path():
    """Guards the arithmetic slip of assuming every win equals the target.
    Monthly bars overshoot, so realised wins are larger than the target and
    the chain reproduces the index's own compound growth."""
    from propquant.shiller import load_shiller, XLS
    if not XLS.exists():
        import pytest as _p
        _p.skip("shiller.xls not downloaded")
    d = load_shiller()
    r = d["logtr"].values
    eq = np.concatenate([[0.0], np.cumsum(r)])
    up, dn = np.log1p(0.005), np.log1p(-0.90)
    o, _ = run_barrier_trades(eq, up, dn)
    moves, i, k = [], 0, 0
    while i < len(eq) - 1 and k < len(o):
        e0 = eq[i]; j = i + 1
        while j < len(eq):
            v = eq[j] - e0
            if v >= up or v <= dn:
                break
            j += 1
        else:
            break
        moves.append(v); i = j; k += 1
    yrs = len(d) / 12
    chain_cagr = np.exp(np.sum(moves) / yrs) - 1
    bh_cagr = np.exp(r.mean() * 12) - 1
    assert chain_cagr == pytest.approx(bh_cagr, abs=0.002)
    assert np.expm1(np.mean(moves)) > 0.005      # realised wins overshoot the target
