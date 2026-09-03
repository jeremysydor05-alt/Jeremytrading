"""Day-trading setups on NQ, pure price action, 1-minute path.

Every setup is one trade per day, flat by the close. Costs are 0.75 NQ
points round trip ($15). Controls at the bottom answer the question that
matters: does the setup beat simply being long from the open?
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from propquant.nq_intraday import load_1m, build_days, run_setup, FRICTION_PTS

BIG = 1e9


def _or_levels(rec, or_min):
    s = rec["rth"]
    if len(s) < or_min + 30:
        return None
    return s["high"].iloc[:or_min].max(), s["low"].iloc[:or_min].min()


def _first_break(s, start, hi, lo):
    """First bar after `start` trading through hi (long) or lo (short).

    A stop order at `hi` can only be filled at `hi` if the market was BELOW
    it when the order was resting. If price is already through the level
    when we start watching -- NQ gaps outside the prior day's range on 42%
    of sessions -- then the break happened before we could act and there is
    no trade. Filling at the level anyway hands the backtest an average of
    48 free points on those days, which was enough on its own to fabricate
    a $107k/year, profit-factor-2.07 strategy.
    """
    H, L = s["high"].values, s["low"].values
    O = s["open"].values
    if not (lo < O[start] < hi):          # already outside: setup never armed
        return None
    for k in range(start, len(s) - 5):
        if H[k] >= hi:
            return True, k, hi
        if L[k] <= lo:
            return False, k, lo
    return None


def orb(rec, p):
    """Opening-range breakout: stop at the far side of the range."""
    lv = _or_levels(rec, p["or_min"])
    if lv is None:
        return None
    hi, lo = lv
    br = _first_break(rec["rth"], p["or_min"], hi, lo)
    if br is None:
        return None
    is_long, k, entry = br
    width = hi - lo
    if width <= 0:
        return None
    risk = width * p["stop_frac"]
    stop = entry - risk if is_long else entry + risk
    tgt = (entry + risk * p["target_R"] if is_long else entry - risk * p["target_R"]) \
        if p["target_R"] else (entry + BIG if is_long else entry - BIG)
    return is_long, k, entry, tgt, stop


def orb_fade(rec, p):
    """Fade the opening-range break instead of following it."""
    r = orb(rec, p)
    if r is None:
        return None
    is_long, k, entry, _, _ = r
    lv = _or_levels(rec, p["or_min"])
    hi, lo = lv
    risk = (hi - lo) * p["stop_frac"]
    is_long = not is_long
    stop = entry - risk if is_long else entry + risk
    tgt = (entry + risk * p["target_R"] if is_long else entry - risk * p["target_R"]) \
        if p["target_R"] else (entry + BIG if is_long else entry - BIG)
    return is_long, k, entry, tgt, stop


def prev_day_break(rec, p):
    s = rec["rth"]
    br = _first_break(s, 1, rec["prev_high"], rec["prev_low"])
    if br is None:
        return None
    is_long, k, entry = br
    risk = (rec["prev_high"] - rec["prev_low"]) * p["stop_frac"]
    if risk <= 0:
        return None
    stop = entry - risk if is_long else entry + risk
    tgt = (entry + risk * p["target_R"] if is_long else entry - risk * p["target_R"]) \
        if p["target_R"] else (entry + BIG if is_long else entry - BIG)
    return is_long, k, entry, tgt, stop


def overnight_break(rec, p):
    if not np.isfinite(rec["on_high"]) or not np.isfinite(rec["on_low"]):
        return None
    s = rec["rth"]
    br = _first_break(s, 1, rec["on_high"], rec["on_low"])
    if br is None:
        return None
    is_long, k, entry = br
    risk = (rec["on_high"] - rec["on_low"]) * p["stop_frac"]
    if risk <= 0:
        return None
    stop = entry - risk if is_long else entry + risk
    tgt = (entry + risk * p["target_R"] if is_long else entry - risk * p["target_R"]) \
        if p["target_R"] else (entry + BIG if is_long else entry - BIG)
    return is_long, k, entry, tgt, stop


def gap_fill(rec, p):
    s = rec["rth"]
    entry = s["open"].iloc[0]
    g = entry - rec["prev_close"]
    if abs(g) < 4 * 0.25:
        return None
    is_long = g < 0
    risk = abs(g) * p["stop_frac"]
    stop = entry - risk if is_long else entry + risk
    return is_long, 0, entry, rec["prev_close"], stop


def hold_long(rec, p):
    s = rec["rth"]
    e = s["open"].iloc[0]
    return True, 0, e, e + BIG, e - BIG


def hold_short(rec, p):
    s = rec["rth"]
    e = s["open"].iloc[0]
    return False, 0, e, e - BIG, e + BIG


def main():
    print("loading NQ 1-minute bars...")
    days = build_days(load_1m())
    print(f"{len(days)} RTH sessions, {days[0]['date']} .. {days[-1]['date']}\n")

    results = []
    for or_min in (15, 30, 60):
        for sf in (1.0, 0.5):
            for tR in (1.0, 2.0, 3.0, None):
                p = {"or_min": or_min, "stop_frac": sf, "target_R": tR}
                lbl = f"OR{or_min} stop{sf:g}xOR tgt{tR if tR else 'close'}"
                results.append(run_setup(days, orb, "ORB break", p, lbl))
                results.append(run_setup(days, orb_fade, "ORB fade", p, lbl))
    for sf in (0.5, 1.0):
        for tR in (1.0, 2.0, None):
            p = {"stop_frac": sf, "target_R": tR}
            lbl = f"stop{sf:g}xRange tgt{tR if tR else 'close'}"
            results.append(run_setup(days, prev_day_break, "prior-day break", p, lbl))
            results.append(run_setup(days, overnight_break, "overnight break", p, lbl))
    for sf in (1.0, 2.0, 4.0):
        results.append(run_setup(days, gap_fill, "gap fill", {"stop_frac": sf}, f"stop{sf:g}xgap"))
    results.append(run_setup(days, hold_long, "CONTROL long open->close", {}, "-"))
    results.append(run_setup(days, hold_short, "CONTROL short open->close", {}, "-"))

    R = pd.DataFrame([{k: v for k, v in r.items() if k != "_trades"}
                      for r in results if r])
    R.to_csv("data/nq_daytrade.csv", index=False)

    def show(df, title, n=16):
        print("=" * 104)
        print(title)
        print("=" * 104)
        print(f"{'setup':<26}{'params':<30}{'win%':>7}{'pts/trd':>9}"
              f"{'$/trade':>9}{'$/year':>10}{'PF':>6}{'trades':>8}")
        print("-" * 104)
        for _, x in df.head(n).iterrows():
            print(f"{x.setup:<26}{str(x.params):<30}{x.win_rate:>7.1%}{x.pts_per_trade:>9.2f}"
                  f"{x.usd_per_trade:>9.0f}{x.usd_per_year:>10.0f}{x.profit_factor:>6.2f}{int(x.n):>8}")
        print()

    show(R.sort_values("win_rate", ascending=False), "RANKED BY WIN RATE")
    show(R.sort_values("usd_per_year", ascending=False), "RANKED BY DOLLARS PER YEAR (1 NQ contract)")
    print("Controls:")
    for _, x in R[R.setup.str.startswith("CONTROL")].iterrows():
        print(f"  {x.setup:<28} win {x.win_rate:.1%}  {x.usd_per_trade:>7.0f}$/trade  "
              f"{x.usd_per_year:>8.0f}$/yr  PF {x.profit_factor:.2f}")


if __name__ == "__main__":
    main()
