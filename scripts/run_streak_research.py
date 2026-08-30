"""Can a strict 1:1 risk:reward strategy win 3 times in a row >50% of the time?

Answer path:
  1. The bar: IID trades need p > 0.5^(1/3) = 79.37%.
  2. That is NOT impossible at 1:1 -- but the win rate is bought with
     HOLDING TIME, not with a better entry signal. See propquant/barrier.py.
  3. Required annualised Sharpe ~ 0.63/sqrt(holding period in years).
  4. This script measures it on real Databento futures data, out of
     sample, net of costs, with block-bootstrap confidence intervals.

Nothing here is optimised against the reported statistic: the barrier
width is set by the closed-form formula from TRAINING-period drift and
vol only, then applied unchanged to the test period.
"""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.barrier import (run_barrier_trades, streak_stats, block_bootstrap_ci,
                               analytic_p_win, required_barrier, forward_streak_from_every_start)
from propquant.portfolio import load_returns, build_portfolio, summarise

P_TARGET = 0.5 ** (1 / 3)
pd.set_option("display.width", 200)


def hdr(t): print("\n" + "=" * 78 + f"\n{t}\n" + "=" * 78)


def barrier_table(logret: np.ndarray, label: str, bs=None):
    eq = np.concatenate([[0.0], np.cumsum(logret)])
    m, s = logret.mean() * 252, logret.std() * np.sqrt(252)
    bs = bs if bs is not None else [0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20, 0.30]
    print(f"\n{label}:  drift {m:+.3f}/yr  vol {s:.3f}/yr  Sharpe {m/s:.3f}  ({len(logret)} days)")
    print(f"{'b':>7}{'p_win':>8}{'(fml)':>8}{'P(3row)':>9}{'p^3':>8}{'trades':>8}{'wins':>6}{'medT_d':>8}")
    print("-" * 62)
    for b in bs:
        o, d = run_barrier_trades(eq, b)
        st = streak_stats(o, 3)
        if st["n_windows"] < 1:
            print(f"{b:>7.1%}   only {st['n_trades']} completed trades - not measurable"); continue
        print(f"{b:>7.1%}{st['p_win']:>8.1%}{analytic_p_win(m,s,b):>8.1%}{st['p_3_streak']:>9.1%}"
              f"{st['p_3_iid_benchmark']:>8.1%}{st['n_trades']:>8}{int((o>0).sum()):>6}{np.median(d):>8.0f}")
    return m, s


def main():
    hdr("STEP 0 - the arithmetic that constrains everything")
    print(f"  P(3 straight wins) > 50%  <=>  p > 0.5^(1/3) = {P_TARGET:.4%} per trade at 1:1")
    print( "  A 1:1 bracket does NOT imply a 50% win rate. For drift m, vol s and")
    print( "  a symmetric +/-b bracket:  P(win) = 1/(1+exp(-2mb/s^2)).")
    print( "  => required Sharpe ~ 0.63/sqrt(holding years);  b ~ 1.07*sigma*sqrt(holding years)")

    hdr("STEP 1 - data")
    rets = load_returns()
    ok = [c for c in rets.columns if rets[c].notna().sum() > 1500]
    rets = rets[ok]
    print(f"  {len(rets.columns)} futures, {len(rets)} sessions, "
          f"{rets.index[0].date()} .. {rets.index[-1].date()}   (Databento GLBX.MDP3, volume-rolled)")
    per = pd.DataFrame({c: summarise(rets[c].dropna(), c) for c in rets.columns}).T
    print(per[["n_days", "log_drift", "vol", "sharpe"]].sort_values("sharpe", ascending=False).to_string(
          float_format=lambda x: f"{x:8.3f}"))

    hdr("STEP 2 - portfolio (raises Sharpe => shortens each trade => testable sample)")
    port = build_portfolio(rets)
    net, gross = port["net"], port["gross"]
    for nm, x in [("gross", gross), ("net of costs", net)]:
        d = summarise(x, nm)
        print(f"  {nm:<13} drift {d['log_drift']:+.4f}  vol {d['vol']:.4f}  "
              f"Sharpe {d['sharpe']:.3f}  maxDD {d['max_dd_log']:.3f}")
    print(f"  cost drag {port['cost'].mean()*252:.4f}/yr   avg leverage {port['leverage'].mean():.2f}")

    hdr("STEP 3 - barrier sweep, full sample (IN-SAMPLE, for shape only)")
    barrier_table(rets["ES"].dropna().values, "ES buy-and-hold")
    m_all, s_all = barrier_table(net.values, "Diversified portfolio, net",
                                 bs=[0.02, 0.03, 0.04, 0.05, 0.07, 0.10, 0.15])

    hdr("STEP 4 - OUT-OF-SAMPLE: barrier chosen on train half only, applied to test half")
    n = len(net); cut = n // 2
    tr, te = net.values[:cut], net.values[cut:]
    m_tr, s_tr = tr.mean() * 252, tr.std() * np.sqrt(252)
    b_oos = required_barrier(m_tr, s_tr, P_TARGET)
    print(f"  train {net.index[0].date()}..{net.index[cut-1].date()}  Sharpe {m_tr/s_tr:.3f}")
    print(f"  -> formula barrier b = {b_oos:.2%}  (predicted p_win {P_TARGET:.1%})")
    print(f"  test  {net.index[cut].date()}..{net.index[-1].date()}  "
          f"Sharpe {te.mean()*252/(te.std()*np.sqrt(252)):.3f}")
    eq_te = np.concatenate([[0.0], np.cumsum(te)])
    o, d = run_barrier_trades(eq_te, b_oos)
    st = streak_stats(o, 3)
    print(f"  TEST RESULT: {st['n_trades']} trades, p_win {st['p_win']:.1%}, "
          f"P(3 in a row) {st['p_3_streak']:.1%}, median hold {np.median(d):.0f} days")
    fw = forward_streak_from_every_start(eq_te, b_oos, 3, step=5)
    print(f"  every-start estimator on test half: P(next 3 all win) = "
          f"{fw['p_3_streak']:.1%} over {fw['n_starts']} start dates")

    hdr("STEP 5 - uncertainty (block bootstrap, 63-day blocks)")
    for b in [b_oos, 0.05, 0.07, 0.10]:
        ci = block_bootstrap_ci(net.values, b, 3, n_boot=300, block=63)
        print(f"  b={b:>6.2%}  p_win {ci['p_win_mean']:.1%} "
              f"[{ci['p_win_ci'][0]:.1%},{ci['p_win_ci'][1]:.1%}]   "
              f"P(3row) {ci['p_3_streak_mean']:.1%} "
              f"[{ci['p_3_streak_ci'][0]:.1%},{ci['p_3_streak_ci'][1]:.1%}]   "
              f"P(beats 50%) = {ci['P(p_3_streak > 0.5)']:.0%}")

    hdr("STEP 6 - stress: what if forward drift is HALF the backtest's?")
    half = net.values - (net.values.mean() * 0.5)
    m_h, s_h = half.mean() * 252, half.std() * np.sqrt(252)
    print(f"  halved-drift Sharpe {m_h/s_h:.3f}")
    b_h = required_barrier(m_h, s_h, P_TARGET)
    print(f"  barrier needed rises {b_oos:.2%} -> {b_h:.2%}; at the ORIGINAL b={b_oos:.2%} "
          f"p_win falls to {analytic_p_win(m_h,s_h,b_oos):.1%} => P(3row) {analytic_p_win(m_h,s_h,b_oos)**3:.1%}")
    print( "  -> the result is a bet on the drift being real. Zero drift = 50% wins = 12.5%.")

    hdr("STEP 7 - the trivial reading, for completeness")
    print("  'A 3-win streak happens somewhere in my next N trades' needs NO edge at all:")
    print("  at a pure coin flip (p=0.50) that is already >50% likely by N=10 trades.")
    return {"b_oos": b_oos, "sharpe_net": summarise(net)["sharpe"]}


if __name__ == "__main__":
    main()
