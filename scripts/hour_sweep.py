#!/usr/bin/env python3
"""Which hour of the 24-hour session produces the longest breakout?

Everything earlier in this repo looked only at 08:30-11:00 CT. NQ trades
almost around the clock, so this sweeps all 24 hourly starts.

Method: build a 24-hour volume-rolled continuous 1-minute series, then
for each hour take a range of `length` minutes from the top of the hour,
find the first candle CLOSING beyond it, and measure the largest single
candle (body, in the break direction) over the following 10 candles.

The scan runs on a flat timeline rather than per calendar day, so a
window that crosses midnight is handled correctly. Windows spanning the
daily maintenance halt or a weekend are dropped by requiring the whole
window to elapse inside 3 hours of wall-clock time.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from propquant.data import DATA_DIR
from propquant.intraday import build_intraday_continuous

IS_END = pd.Timestamp("2024-01-01", tz="America/Chicago")
AFTER = 10          # candles measured after the break
SCAN = 45           # candles allowed for the break to occur
BIG = 10 ** 6


def build_24h():
    cache = DATA_DIR / "NQ_1m_24h.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    raw = pd.read_parquet(DATA_DIR / "NQ_1m.parquet")
    print(f"building 24-hour continuous series from {len(raw):,} rows ...",
          flush=True)
    cont = build_intraday_continuous(raw, start="00:00", end="23:59")
    cont.to_parquet(cache)
    print(f"  cached {cache} ({len(cont):,} rows)")
    return cont


def sweep(cont, Ln):
    ts = cont.index
    O = cont["open"].to_numpy(float); H = cont["high"].to_numpy(float)
    L = cont["low"].to_numpy(float);  C = cont["close"].to_numpy(float)
    minute = cont["minute"].to_numpy()
    epoch = ts.view("int64") // 10 ** 9
    is_mask = ts < IS_END
    n = len(C)

    out = []
    for hr in range(24):
        starts = np.flatnonzero((minute == hr * 60)
                                & (np.arange(n) + Ln + SCAN + AFTER < n))
        if len(starts) < 100:
            continue
        span = Ln + SCAN + AFTER
        # drop windows interrupted by the maintenance halt or a weekend
        ok = (epoch[starts + span] - epoch[starts]) <= 3 * 3600
        starts = starts[ok]
        if len(starts) < 100:
            continue

        ridx = starts[:, None] + np.arange(Ln)[None, :]
        orh = H[ridx].max(1); orl = L[ridx].min(1)
        sidx = starts[:, None] + Ln + np.arange(SCAN)[None, :]
        seg = C[sidx]
        up = seg > orh[:, None]; dn = seg < orl[:, None]
        f_up = np.where(up.any(1), up.argmax(1), BIG)
        f_dn = np.where(dn.any(1), dn.argmax(1), BIG)
        off = np.minimum(f_up, f_dn)
        d = np.where(f_up < f_dn, 1.0, np.where(f_dn < f_up, -1.0, 0.0))
        live = (off < BIG) & (d != 0)
        if live.sum() < 100:
            continue

        s = starts[live]; o = off[live]; di = d[live]
        bar = s + Ln + o + 1
        aidx = bar[:, None] + np.arange(AFTER)[None, :]
        aidx = np.clip(aidx, 0, n - 1)
        body = di[:, None] * (C[aidx] - O[aidx])
        biggest = np.nanmax(body, axis=1)

        m_is = np.asarray(is_mask)[s]
        out.append(dict(hour=hr, n=int(live.sum()),
                        width=float(np.median((orh - orl)[live])),
                        brk=float(100 * live.mean()),
                        IS=float(biggest[m_is].mean()) if m_is.any() else np.nan,
                        OOS=float(biggest[~m_is].mean()) if (~m_is).any() else np.nan))
    return pd.DataFrame(out)


def main():
    cont = build_24h()
    for Ln in (5, 15, 30):
        df = sweep(cont, Ln)
        df["worst"] = df[["IS", "OOS"]].min(axis=1)
        print(f"\n{'='*70}\nNQ — {Ln}-minute range from the top of each hour."
              f"\nLargest single candle in the {AFTER} candles after the break "
              f"(NQ points)\n{'='*70}")
        print(f"  {'hour CT':>8s} {'hour ET':>8s} {'n':>6s} {'broke%':>7s}"
              f" {'width':>7s} {'in-sample':>10s} {'hold-out':>9s}")
        for _, r in df.sort_values("worst", ascending=False).iterrows():
            hr = int(r.hour)
            et = (hr + 1) % 24
            print(f"  {hr:5d}:00 {et:5d}:00 {int(r.n):6d} {r.brk:6.1f}%"
                  f" {r.width:7.1f} {r.IS:10.1f} {r.OOS:9.1f}")


if __name__ == "__main__":
    main()
