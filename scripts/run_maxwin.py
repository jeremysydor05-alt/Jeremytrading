"""Push the win rate to its ceiling. No constraint on reward:risk.

The rule stays pure price action: buy, exit on a price level, re-enter.
Only the two levels move. Reported on the S&P 500 total-return series
(Shiller monthly, 1871-2024) and on ES daily bars for finer granularity.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.shiller import load_shiller
from propquant.barrier import run_barrier_trades

TARGETS = [0.005, 0.01, 0.02, 0.03, 0.05]
STOPS = [0.30, 0.50, 0.70, 0.80, 0.90, 0.95, 0.99]


def sweep(eq, per_year, label, targets=TARGETS, stops=STOPS):
    rows = []
    for u in targets:
        for dn in stops:
            o, dur = run_barrier_trades(eq, np.log1p(u), np.log1p(-dn))
            if len(o) < 10:
                continue
            wr = (o > 0).mean()
            rows.append({"target": u, "stop": dn, "n": len(o), "wins": int((o > 0).sum()),
                         "losses": int((o < 0).sum()), "win_rate": wr,
                         "baseline": dn / (dn + u),
                         "edge": wr - dn / (dn + u),
                         "exp_pct": wr * u - (1 - wr) * dn,
                         "med_hold": np.median(dur) / per_year,
                         "max_hold": dur.max() / per_year})
    R = pd.DataFrame(rows)
    print("\n" + "=" * 96)
    print(label)
    print("=" * 96)
    print(f"{'target':>8}{'stop':>7}{'R:R':>8}{'WIN RATE':>11}{'baseline':>10}{'edge':>8}"
          f"{'trades':>8}{'losses':>8}{'med hold':>10}{'max hold':>10}")
    print("-" * 96)
    for _, x in R.sort_values(["win_rate", "n"], ascending=[False, False]).iterrows():
        print(f"{x.target:>8.1%}{x.stop:>7.0%}{'1:%.0f'%(x.stop/x.target):>8}"
              f"{x.win_rate:>11.2%}{x.baseline:>10.2%}{x.edge:>+8.2%}"
              f"{int(x.n):>8}{int(x.losses):>8}{x.med_hold:>9.2f}y{x.max_hold:>9.1f}y")
    return R


def main():
    d = load_shiller()
    eq = np.concatenate([[0.0], np.cumsum(d["logtr"].values)])
    R1 = sweep(eq, 12, "S&P 500 TOTAL RETURN, MONTHLY, 1871-2024 (154 years)")

    perfect = R1[R1.losses == 0].sort_values("n", ascending=False)
    print("\n" + "=" * 96)
    print("CONFIGURATIONS THAT NEVER LOST IN 154 YEARS")
    print("=" * 96)
    if len(perfect):
        for _, x in perfect.iterrows():
            print(f"  target +{x.target:.1%}, stop -{x.stop:.0%}  ->  {int(x.n)} trades, "
                  f"{x.win_rate:.1%} win rate, median hold {x.med_hold:.2f}y, "
                  f"longest {x.max_hold:.1f}y, expectancy {x.exp_pct:+.2%}")
    else:
        print("  none")

    best = R1.sort_values("win_rate", ascending=False).iloc[0]
    print(f"\n  CEILING on this data: {best.win_rate:.2%} "
          f"(+{best.target:.1%} / -{best.stop:.0%}, {int(best.n)} trades, "
          f"{int(best.losses)} losses)")

    # finer granularity on daily ES bars
    p = Path("data/raw/ES.parquet")
    if p.exists():
        df = pd.read_parquet(p)
        df["date"] = pd.to_datetime(df["ts_event"]).dt.tz_convert("UTC").dt.date
        df = df.groupby("date", as_index=False).last().sort_values("date")
        r = np.log(df["close"].astype(float)).diff()
        roll = df["instrument_id"].ne(df["instrument_id"].shift(1)); roll.iloc[0] = True
        r[roll.values] = np.nan
        eqd = np.concatenate([[0.0], np.cumsum(r.fillna(0).values[1:])])
        sweep(eqd, 252, "ES FUTURES, DAILY BARS, 2010-2026 (16 years, finer granularity)",
              targets=[0.002, 0.005, 0.01, 0.02], stops=[0.10, 0.20, 0.30, 0.50])


if __name__ == "__main__":
    main()
