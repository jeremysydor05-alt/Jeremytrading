"""The classic high-win-rate price-action trades, tested on the real path.

Gap fill, prior-day-level touch, and opening-range fade -- the setups a
price-action trader would actually name -- on ES 1-minute bars 2010-2026,
net of one tick of round-trip friction.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.intraday import load_1m, sessions, walk_to_barrier, TICK, COST_TICKS


def build(df1m):
    S = sessions(df1m)
    days = sorted(S.keys())
    rec = []
    for i in range(1, len(days)):
        p, d = S[days[i - 1]], S[days[i]]
        rec.append({
            "date": days[i],
            "prev_close": p["close"].iloc[-1],
            "prev_high": p["high"].max(), "prev_low": p["low"].min(),
            "open": d["open"].iloc[0],
            "high": d["high"].max(), "low": d["low"].min(),
            "close": d["close"].iloc[-1],
            "sess": d,
        })
    return rec


def run(rec, name, entry_fn, stop_R, label_target):
    """entry_fn(r) -> (is_long, entry_px, target_px, stop_px, entry_idx) or None.

    entry_idx is the session bar the trade is entered on. The path walk
    starts at entry_idx+1. Getting this wrong is how a backtest replays
    the very bars that defined the setup and reports a 99% win rate.
    """
    out = []
    for r in rec:
        e = entry_fn(r, stop_R)
        if e is None:
            continue
        is_long, entry, target, stop, eidx = e
        s = r["sess"]
        h, l = s["high"].values[eidx + 1:], s["low"].values[eidx + 1:]
        if len(h) == 0:
            continue
        res, px, k = walk_to_barrier(h, l, entry, target, stop, is_long)
        if res == 0:
            px = s["close"].iloc[-1]
        sgn = 1 if is_long else -1
        pnl = sgn * (px - entry) - COST_TICKS * TICK
        risk = abs(entry - stop)
        out.append({"date": r["date"], "pnl": pnl, "R": pnl / risk if risk else 0,
                    "win": pnl > 0, "mins": k, "timeout": res == 0})
    T = pd.DataFrame(out)
    if T.empty:
        return None
    return {"setup": name, "target": label_target, "n": len(T),
            "win_rate": T["win"].mean(), "exp_R": T["R"].mean(),
            "exp_pts": T["pnl"].mean(), "timeout_pct": T["timeout"].mean(),
            "med_mins": T["mins"].median(), "total_pts": T["pnl"].sum()}


def main():
    print("loading ES 1-minute bars...")
    df = load_1m()
    rec = build(df)
    print(f"{len(rec)} RTH sessions, {rec[0]['date']} .. {rec[-1]['date']}\n")

    results = []
    for stop_R in [1.0, 2.0, 4.0, 8.0]:      # stop as a multiple of the gap/level distance
        # --- 1. GAP FILL: open away from prior close, target = prior close ---
        def gap_fill(r, sR):
            g = r["open"] - r["prev_close"]
            if abs(g) < 2 * TICK:
                return None
            is_long = g < 0
            entry = r["open"]
            target = r["prev_close"]
            dist = abs(target - entry)
            stop = entry - (1 if is_long else -1) * sR * dist
            return is_long, entry, target, stop, 0
        results.append(run(rec, "gap fill -> prior close", gap_fill, stop_R, f"stop {stop_R:g}x gap"))

        # --- 2. Fade the open back to the prior day's midpoint ---
        def to_mid(r, sR):
            mid = (r["prev_high"] + r["prev_low"]) / 2
            d = mid - r["open"]
            if abs(d) < 2 * TICK:
                return None
            is_long = d > 0
            entry = r["open"]; target = mid; dist = abs(d)
            stop = entry - (1 if is_long else -1) * sR * dist
            return is_long, entry, target, stop, 0
        results.append(run(rec, "open -> prior day mid", to_mid, stop_R, f"stop {stop_R:g}x dist"))

        # --- 3. Opening-range (first 30m) fade back to the range midpoint ---
        def or_fade(r, sR):
            s = r["sess"]
            if len(s) < 40:
                return None
            orh, orl = s["high"].iloc[:30].max(), s["low"].iloc[:30].min()
            px = s["close"].iloc[29]
            mid = (orh + orl) / 2
            d = mid - px
            if abs(d) < 2 * TICK:
                return None
            is_long = d > 0
            dist = abs(d)
            return is_long, px, mid, px - (1 if is_long else -1) * sR * dist, 29
        results.append(run(rec, "opening-range fade", or_fade, stop_R, f"stop {stop_R:g}x dist"))

    R = pd.DataFrame([r for r in results if r])
    R.to_csv("data/intraday_sweep.csv", index=False)
    print("=" * 92)
    print("ES 1-MINUTE, REAL PATH, NET OF 1 TICK ROUND TRIP")
    print("=" * 92)
    print(f"{'setup':<26}{'stop':>14}{'win rate':>10}{'exp (R)':>10}"
          f"{'exp (pts)':>11}{'timeout':>9}{'trades':>8}")
    print("-" * 92)
    for _, x in R.sort_values("win_rate", ascending=False).iterrows():
        print(f"{x.setup:<26}{x.target:>14}{x.win_rate:>10.1%}{x.exp_R:>+10.4f}"
              f"{x.exp_pts:>+11.3f}{x.timeout_pct:>9.1%}{int(x.n):>8}")
    print("\nexp (pts) is ES index points per trade after costs; 1 point = $50 on ES.")


if __name__ == "__main__":
    main()
