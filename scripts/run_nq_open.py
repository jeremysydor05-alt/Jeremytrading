"""New-York-open scalps on NQ: in and out, 15 minutes maximum.

Every setup arms at 09:30, must trigger inside the first 30 minutes, and
is force-flat 15 minutes after entry. Pure price action: the only inputs
are the opening bars, the prior RTH close, and the overnight range.

Results are reported in R multiples with a t-statistic, not in dollars.
NQ ran from ~1,800 to ~24,000 over the sample, so dollar figures flatter
recent years by ~13x and make flat edges look like improving ones.
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.nq_intraday import load_1m, build_days, run_setup, POINT_VALUE

BIG = 1e9
MAX_HOLD = 15          # minutes
WINDOW = 30            # setup must trigger inside the first 30 minutes


def _bracket(entry, risk, is_long, target_R):
    stop = entry - risk if is_long else entry + risk
    if target_R is None:
        tgt = entry + BIG if is_long else entry - BIG
    else:
        tgt = entry + risk * target_R if is_long else entry - risk * target_R
    return tgt, stop


def drive(rec, p, fade=False):
    """The first K minutes make a bar; trade its direction (or fade it)."""
    s, K = rec["rth"], p["K"]
    if len(s) < WINDOW + MAX_HOLD + 2:
        return None
    hi, lo = s["high"].iloc[:K].max(), s["low"].iloc[:K].min()
    rng = hi - lo
    if rng <= 0:
        return None
    up = s["close"].iloc[K - 1] > s["open"].iloc[0]
    is_long = (not up) if fade else up
    entry = s["close"].iloc[K - 1]
    tgt, stop = _bracket(entry, rng * p["stop_mult"], is_long, p["target_R"])
    return is_long, K - 1, entry, tgt, stop


def drive_fade(rec, p):
    return drive(rec, p, fade=True)


def _armed_break(s, start, hi, lo, limit):
    """First break of hi/lo between `start` and `limit`.

    Refuses the trade if price is already outside the level when the order
    would have been resting -- a stop cannot fill at a level the market
    gapped through.
    """
    H, L, O = s["high"].values, s["low"].values, s["open"].values
    if not (lo < O[start] < hi):
        return None
    for k in range(start, min(limit, len(s) - MAX_HOLD - 1)):
        if H[k] >= hi:
            return True, k, hi
        if L[k] <= lo:
            return False, k, lo
    return None


def range_break(rec, p, fade=False):
    s, K = rec["rth"], p["K"]
    if len(s) < WINDOW + MAX_HOLD + 2:
        return None
    hi, lo = s["high"].iloc[:K].max(), s["low"].iloc[:K].min()
    rng = hi - lo
    if rng <= 0:
        return None
    br = _armed_break(s, K, hi, lo, WINDOW)
    if br is None:
        return None
    is_long, k, entry = br
    if fade:
        is_long = not is_long
    tgt, stop = _bracket(entry, rng * p["stop_mult"], is_long, p["target_R"])
    return is_long, k, entry, tgt, stop


def range_fade(rec, p):
    return range_break(rec, p, fade=True)


def gap(rec, p, fade=False):
    """Open away from yesterday's RTH close; go with it or against it."""
    s = rec["rth"]
    if len(s) < MAX_HOLD + 2:
        return None
    entry = s["open"].iloc[0]
    g = entry - rec["prev_close"]
    if abs(g) < p["min_gap"]:
        return None
    is_long = (g < 0) if fade else (g > 0)
    tgt, stop = _bracket(entry, abs(g) * p["stop_mult"], is_long, p["target_R"])
    return is_long, 0, entry, tgt, stop


def gap_fade(rec, p):
    return gap(rec, p, fade=True)


def on_break(rec, p):
    s = rec["rth"]
    if not np.isfinite(rec["on_high"]) or not np.isfinite(rec["on_low"]):
        return None
    if len(s) < WINDOW + MAX_HOLD + 2:
        return None
    rng = rec["on_high"] - rec["on_low"]
    if rng <= 0:
        return None
    br = _armed_break(s, 1, rec["on_high"], rec["on_low"], WINDOW)
    if br is None:
        return None
    is_long, k, entry = br
    tgt, stop = _bracket(entry, rng * p["stop_mult"], is_long, p["target_R"])
    return is_long, k, entry, tgt, stop


def ctrl_long(rec, p):
    e = rec["rth"]["open"].iloc[0]
    return True, 0, e, e + BIG, e - BIG


def ctrl_short(rec, p):
    e = rec["rth"]["open"].iloc[0]
    return False, 0, e, e - BIG, e + BIG


def stats(res):
    T = res["_trades"]
    R = T["R"].replace([np.inf, -np.inf], np.nan).dropna()
    if len(R) < 30:
        return None
    t = R.mean() / (R.std() / np.sqrt(len(R)))
    h = len(R) // 2
    return {**{k: v for k, v in res.items() if k != "_trades"},
            "mean_R": R.mean(), "t_stat": t,
            "R_first_half": R[:h].mean(), "R_second_half": R[h:].mean()}


def main():
    print("loading NQ 1-minute bars...")
    days = build_days(load_1m())
    print(f"{len(days)} sessions, {days[0]['date']} .. {days[-1]['date']}")
    print(f"window: trigger inside first {WINDOW} min, hard {MAX_HOLD} min hold\n")

    out = []
    for K in (1, 3, 5):
        for sm in (0.5, 1.0):
            for tR in (1.0, 2.0, None):
                p = {"K": K, "stop_mult": sm, "target_R": tR}
                lab = f"K{K} stop{sm:g}xOR tgt{tR if tR else 'time'}"
                for fn, nm in [(drive, "open drive"), (drive_fade, "open drive fade"),
                               (range_break, f"{K}min range break"),
                               (range_fade, f"{K}min range fade")]:
                    r = run_setup(days, fn, nm, p, lab, max_bars=MAX_HOLD)
                    if r:
                        s = stats(r)
                        if s:
                            out.append(s)
    for sm in (1.0, 2.0):
        for tR in (1.0, None):
            p = {"stop_mult": sm, "target_R": tR, "min_gap": 10.0}
            lab = f"stop{sm:g}xgap tgt{tR if tR else 'time'}"
            for fn, nm in [(gap, "gap continuation"), (gap_fade, "gap fade")]:
                r = run_setup(days, fn, nm, p, lab, max_bars=MAX_HOLD)
                if r:
                    s = stats(r)
                    if s:
                        out.append(s)
    for sm in (0.5, 1.0):
        for tR in (1.0, None):
            p = {"stop_mult": sm, "target_R": tR}
            r = run_setup(days, on_break, "overnight break", p,
                          f"stop{sm:g}xON tgt{tR if tR else 'time'}", max_bars=MAX_HOLD)
            if r:
                s = stats(r)
                if s:
                    out.append(s)
    for fn, nm in [(ctrl_long, "CONTROL long 15min"), (ctrl_short, "CONTROL short 15min")]:
        r = run_setup(days, fn, nm, {}, "from 09:30", max_bars=MAX_HOLD)
        if r:
            out.append({**{k: v for k, v in r.items() if k != "_trades"},
                        "mean_R": np.nan, "t_stat": np.nan,
                        "R_first_half": np.nan, "R_second_half": np.nan})

    R = pd.DataFrame(out)
    R.to_csv("data/nq_open_scalp.csv", index=False)

    def show(df, title, n=14):
        print("=" * 108)
        print(title)
        print("=" * 108)
        print(f"{'setup':<22}{'params':<26}{'win%':>7}{'meanR':>8}{'t':>6}"
              f"{'pts':>7}{'$/trade':>9}{'$/yr':>9}{'n':>7}")
        print("-" * 108)
        for _, x in df.head(n).iterrows():
            ts = f"{x.t_stat:.2f}" if np.isfinite(x.t_stat) else "  -"
            mr = f"{x.mean_R:+.3f}" if np.isfinite(x.mean_R) else "    -"
            print(f"{x.setup:<22}{str(x.params):<26}{x.win_rate:>7.1%}{mr:>8}{ts:>6}"
                  f"{x.pts_per_trade:>7.2f}{x.usd_per_trade:>9.0f}{x.usd_per_year:>9.0f}{int(x.n):>7}")
        print()

    show(R.sort_values("win_rate", ascending=False), "RANKED BY WIN RATE")
    show(R[R.t_stat.notna()].sort_values("t_stat", ascending=False),
         "RANKED BY t-STATISTIC (the honest ranking)")
    print("Controls (15 minutes from the open, no stop):")
    for _, x in R[R.setup.str.startswith("CONTROL")].iterrows():
        print(f"  {x.setup:<22} win {x.win_rate:.1%}  {x.pts_per_trade:+.2f} pts  "
              f"{x.usd_per_trade:+.0f}$/trade  {x.usd_per_year:+.0f}$/yr")
    best = R[R.t_stat.notna()].sort_values("t_stat", ascending=False).iloc[0]
    print(f"\nBest t-statistic anywhere in the sweep: {best.t_stat:.2f} "
          f"({best.setup}, {best.params})")
    print(f"  -> {'SIGNIFICANT' if abs(best.t_stat) > 2 else 'NOT significant'} "
          f"at the conventional |t| > 2 bar, before any multiple-testing penalty.")
    print(f"  {len(R[R.t_stat.notna()])} configurations were tested, so by chance alone")
    print(f"  you would expect ~{0.05*len(R[R.t_stat.notna()]):.0f} to clear |t| > 2.")


if __name__ == "__main__":
    main()
