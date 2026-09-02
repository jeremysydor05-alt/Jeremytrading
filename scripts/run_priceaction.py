"""Which pure price-action setup has the highest win rate -- and is it edge?

Win rate at reward:reward t and stop s on a coin-flip walk is s/(s+t).
So a high win rate proves nothing on its own. The column that matters is
EDGE = realised win rate - geometric baseline. Expectancy is reported
next to it, because a win rate bought purely with a wide stop has none.

28 CME futures, Databento GLBX.MDP3 daily bars 2010-2026, volume-rolled
with roll-day contract gaps removed. Trades pooled across markets.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.portfolio import load_returns, DATA_RAW
from propquant.priceaction import SIGNALS, simulate_daily, geometric_baseline

GRID = [(0.10, 2.0), (0.25, 2.0), (0.50, 2.0), (0.25, 1.0),
        (0.50, 1.0), (1.00, 1.0), (2.00, 1.0)]
COST = 0.0001          # ~1bp round trip, liquid futures


def load_ohlc():
    out = {}
    for f in sorted(DATA_RAW.glob("*.parquet")):
        df = pd.read_parquet(f)
        if df.empty:
            continue
        df["date"] = pd.to_datetime(df["ts_event"]).dt.tz_convert("UTC").dt.date
        df = df.groupby("date", as_index=False).last().sort_values("date")
        df = df[["open", "high", "low", "close", "instrument_id"]].reset_index(drop=True)
        if len(df) > 1500:
            out[f.stem] = df.astype({"open": float, "high": float,
                                     "low": float, "close": float})
    return out


def main():
    mkts = load_ohlc()
    print(f"{len(mkts)} markets loaded\n")
    rows = []
    for name, fn in SIGNALS.items():
        for tgt, stp in GRID:
            allt = []
            for mk, df in mkts.items():
                sig = fn(df)
                t = simulate_daily(df, sig, tgt, stp, 20, 20, COST)
                if len(t):
                    allt.append(t)
            if not allt:
                continue
            T = pd.concat(allt)
            wr = (T["outcome"] > 0).mean()
            base = geometric_baseline(tgt, stp)
            rows.append({"signal": name, "rr": f"{tgt:g}:{stp:g}",
                         "n": len(T), "win_rate": wr, "baseline": base,
                         "edge": wr - base, "exp_R": T["pnl_r"].mean(),
                         "bars": T["bars"].median()})
    R = pd.DataFrame(rows)
    R.to_csv("data/priceaction_sweep.csv", index=False)

    print("=" * 86)
    print("RANKED BY WIN RATE -- what was actually asked for")
    print("=" * 86)
    print(f"{'signal':<20}{'R:R':>8}{'win rate':>10}{'baseline':>10}{'edge':>8}"
          f"{'exp (R)':>10}{'trades':>9}")
    print("-" * 86)
    for _, x in R.sort_values("win_rate", ascending=False).head(14).iterrows():
        print(f"{x.signal:<20}{x.rr:>8}{x.win_rate:>10.1%}{x.baseline:>10.1%}"
              f"{x.edge:>+8.1%}{x.exp_R:>+10.4f}{int(x.n):>9}")

    print("\n" + "=" * 86)
    print("RANKED BY EDGE -- win rate ABOVE what the reward:risk alone would give")
    print("=" * 86)
    print(f"{'signal':<20}{'R:R':>8}{'win rate':>10}{'baseline':>10}{'edge':>8}"
          f"{'exp (R)':>10}{'trades':>9}")
    print("-" * 86)
    for _, x in R.sort_values("edge", ascending=False).head(14).iterrows():
        print(f"{x.signal:<20}{x.rr:>8}{x.win_rate:>10.1%}{x.baseline:>10.1%}"
              f"{x.edge:>+8.1%}{x.exp_R:>+10.4f}{int(x.n):>9}")

    print("\n" + "=" * 86)
    print("THE TRAP, IN ONE TABLE: same signal, widening the stop")
    print("=" * 86)
    for sig in ["3_down_closes", "always_long"]:
        sub = R[R.signal == sig].sort_values("win_rate")
        print(f"\n  {sig}")
        print(f"    {'R:R':>8}{'win rate':>10}{'baseline':>10}{'edge':>8}{'exp (R)':>10}")
        for _, x in sub.iterrows():
            print(f"    {x.rr:>8}{x.win_rate:>10.1%}{x.baseline:>10.1%}"
                  f"{x.edge:>+8.1%}{x.exp_R:>+10.4f}")


if __name__ == "__main__":
    main()
