"""Highest win rate that ACTUALLY makes money.

Pure price action patterns turned out to have no edge (see
run_priceaction.py / run_intraday.py). But drift does. With a small
target q_up and a wide stop q_dn on a positive-drift series, the win rate
both goes high AND beats the s/(s+t) coin-flip baseline -- and unlike the
wide-stop trick, expectancy stays positive.

Entry rule is pure price action in the only sense that matters here:
buy, and exit on price alone. No indicator is consulted.
S&P 500 total return, Shiller 1871-2024.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.shiller import load_shiller
from propquant.barrier import run_barrier_trades, streak_stats

UPS = [0.02, 0.03, 0.05, 0.075, 0.10, 0.15]
DNS = [0.10, 0.20, 0.30, 0.40, 0.50]


def main():
    d = load_shiller()
    r = d["logtr"].values
    eq = np.concatenate([[0.0], np.cumsum(r)])
    rows = []
    for u in UPS:
        for dn in DNS:
            if u >= dn:
                continue
            up_log, dn_log = np.log1p(u), np.log1p(-dn)
            o, dur = run_barrier_trades(eq, up_log, dn_log)
            if len(o) < 20:
                continue
            wr = (o > 0).mean()
            base = dn / (dn + u)                      # coin-flip baseline in cash
            exp_cash = wr * u - (1 - wr) * dn
            rows.append({"target": u, "stop": dn, "rr": f"1:{dn/u:.0f}",
                         "n": len(o), "win_rate": wr, "baseline": base,
                         "edge": wr - base, "exp_pct": exp_cash,
                         "med_hold_y": np.median(dur) / 12,
                         "p3": streak_stats(o, 3)["p_3_streak"]})
    R = pd.DataFrame(rows)
    R.to_csv("data/asymmetric_sweep.csv", index=False)

    print("=" * 94)
    print("S&P 500 TOTAL RETURN 1871-2024 -- small target, wide stop, exit on price alone")
    print("=" * 94)
    print(f"{'target':>8}{'stop':>7}{'R:R':>7}{'win rate':>10}{'baseline':>10}{'edge':>8}"
          f"{'exp/trade':>11}{'hold':>8}{'trades':>8}")
    print("-" * 94)
    for _, x in R.sort_values("win_rate", ascending=False).iterrows():
        flag = "" if x.exp_pct > 0 else "  <-- loses"
        print(f"{x.target:>8.1%}{x.stop:>7.0%}{x.rr:>7}{x.win_rate:>10.1%}"
              f"{x.baseline:>10.1%}{x.edge:>+8.1%}{x.exp_pct:>+11.2%}"
              f"{x.med_hold_y:>7.1f}y{int(x.n):>8}{flag}")

    best = R[R.exp_pct > 0].sort_values("win_rate", ascending=False)
    print("\n" + "=" * 94)
    print("HIGHEST WIN RATE WITH POSITIVE EXPECTANCY")
    print("=" * 94)
    if len(best):
        b = best.iloc[0]
        print(f"  target +{b.target:.1%}, stop -{b.stop:.0%}  ({b.rr} reward:risk)")
        print(f"  win rate      {b.win_rate:.1%}   (coin-flip baseline {b.baseline:.1%}, "
              f"edge {b.edge:+.1%})")
        print(f"  expectancy    {b.exp_pct:+.2%} per trade")
        print(f"  median hold   {b.med_hold_y:.1f} years over {int(b.n)} trades")
        print(f"  3 in a row    {b.p3:.1%}")
    print(f"\n  cells beating their baseline: {(R.edge>0).sum()}/{len(R)}")
    print(f"  cells with positive expectancy: {(R.exp_pct>0).sum()}/{len(R)}")
    print(f"  corr(win rate, expectancy) = {R.win_rate.corr(R.exp_pct):.3f}")


if __name__ == "__main__":
    main()
