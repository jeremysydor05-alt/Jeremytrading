"""Does P(win) = 1/(1+exp(-2mb/s^2)) actually hold on real markets?

This is the load-bearing claim -- that a 1:1 bracket's win rate is set by
drift, vol and bracket width, and can be pushed above 79.37% by widening
the bracket. If the formula holds across many different futures markets
(which have wildly different drifts, vols and fat tails), the mechanism
is real and not an artefact of one lucky series.

For each market we set the bracket to a fixed number of "holding-period
sigmas" and compare the realised win rate to the formula's prediction.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.barrier import run_barrier_trades, streak_stats, analytic_p_win
from propquant.portfolio import load_returns

def main():
    rets = load_returns()
    rets = rets[[c for c in rets.columns if rets[c].notna().sum() > 1500]]
    rows = []
    for c in rets.columns:
        r = rets[c].dropna().values
        m, s = r.mean() * 252, r.std() * np.sqrt(252)
        eq = np.concatenate([[0.0], np.cumsum(r)])
        for T in (0.25, 0.5, 1.0, 2.0):          # bracket = 1 sigma of a T-year move
            b = s * np.sqrt(T)
            o, d = run_barrier_trades(eq, b)
            st = streak_stats(o, 3)
            if st["n_trades"] < 6:
                continue
            rows.append({"mkt": c, "T": T, "b": b, "sharpe": m / s,
                         "pred": analytic_p_win(m, s, b), "real": st["p_win"],
                         "n": st["n_trades"], "p3": st["p_3_streak"],
                         "medT": np.median(d) / 252})
    df = pd.DataFrame(rows)
    print("Predicted vs realised win rate, bracket = 1 sigma of a T-year move")
    print(f"{'market':>6}{'T':>6}{'bracket':>9}{'Sharpe':>8}{'pred':>8}{'realised':>10}{'trades':>8}{'hold_yr':>9}")
    print("-" * 66)
    for _, x in df.sort_values(["T", "sharpe"]).iterrows():
        print(f"{x.mkt:>6}{x['T']:>6.2f}{x.b:>9.1%}{x.sharpe:>8.2f}{x.pred:>8.1%}{x.real:>10.1%}"
              f"{int(x.n):>8}{x.medT:>9.2f}")
    err = df.real - df.pred
    print(f"\nN = {len(df)} market/horizon cells across {df.mkt.nunique()} futures")
    print(f"mean error (realised - predicted) = {err.mean():+.3f}   "
          f"MAE = {err.abs().mean():.3f}   corr(pred, realised) = {df.pred.corr(df.real):.3f}")
    w = df[df.real > 0.7937]
    print(f"\ncells that actually cleared the 79.37% bar: {len(w)}/{len(df)}")
    if len(w):
        print(w[["mkt","T","b","sharpe","real","p3","n","medT"]].to_string(
            index=False, float_format=lambda v: f"{v:.3f}"))
    df.to_csv("data/formula_validation.csv", index=False)
if __name__ == "__main__":
    main()
