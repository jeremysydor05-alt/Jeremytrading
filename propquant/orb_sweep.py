"""Exhaustive opening-range-breakout window sweep.

Answers: across every possible opening-range window on a 24-hour futures
session -- every start minute, every range length from 2 to 30 minutes --
which window produces the biggest run after the first 1-minute candle
closes outside the range?

Definitions used here (these are choices, and they matter):

* **Session.** The CME trade session, 18:00 ET -> 16:59 ET the next day.
  17:00-17:59 ET is the daily maintenance halt and carries no data, so a
  session is exactly ``SLOTS`` = 1380 minutes and there are 1380 -- not
  1440 -- possible start minutes. Slot 0 is 18:00 ET. Working in local ET
  (not UTC) makes the session boundary DST-correct automatically.

* **Opening range.** For start slot ``s`` and length ``L``, the range is
  the high/low extremes of bars ``s .. s+L-1`` (wicks, not closes).

* **Breakout.** The first bar ``j >= s+L`` whose *close* is strictly
  outside the range. Long if ``close > range_high``, short if
  ``close < range_low``. Only the first one counts, either direction.

* **Run.** Max favourable excursion measured from the breakout bar's
  close, running until the first bar that *closes back inside* the range
  (for a long: ``close <= range_high``). The bar that ends the run still
  contributes its high/low to the excursion -- that price genuinely
  traded. If price never re-enters the range, the run is capped at the
  session end.

* **Excluded.** Setups whose range is degenerate (high == low, which
  happens in dead overnight minutes) and setups with no room left in the
  session. Sessions where a window never breaks out contribute to
  ``n_setup`` but not to the run averages -- the caller decides which
  denominator to use.

The kernel is parallel over chunks of sessions rather than over window
lengths, because that lets each session build its rolling range extremes
incrementally in L (``ORH[L] = max(ORH[L-1], high[s+L-1])``), which is
what makes the whole sweep cheap enough to run. Each chunk owns a private
accumulator slice, so no atomics and no races.
"""

import numpy as np
import pandas as pd
from numba import njit, prange

SLOTS = 1380          # minutes in one CME session (18:00 ET -> 16:59 ET)
SESSION_START_MIN = 18 * 60

# accumulator layout
STAT_NAMES = [
    "n_setup",        # valid setups (non-degenerate range, room to trade)
    "n_bo",           # of those, how many produced a breakout
    "sum_pts",        # run, index points
    "sumsq_pts",      # for the standard error
    "sum_pct",        # run as % of entry price
    "sum_r",          # run / range width
    "sum_ttb",        # bars from window end to breakout
    "sum_dur",        # bars from breakout to run end
    "sum_range",      # range width, points
    "n_long",         # breakouts that went long
    "n_eod",          # runs that never re-entered the range (capped at session end)
]
NSTAT = len(STAT_NAMES)


def build_session_grid(df, tz="America/New_York"):
    """Reshape a flat 1-minute bar frame into [n_sessions, SLOTS] arrays.

    Returns (high, low, close, first_valid, n_valid, session_dates).
    Missing minutes are forward-filled as flat synthetic bars
    (high == low == close == previous close): no trade means no price
    change, and a flat bar can neither create a breakout nor extend a run.
    """
    ts = pd.to_datetime(df["ts_event"], utc=True).dt.tz_convert(tz)
    mins = ts.dt.hour.to_numpy() * 60 + ts.dt.minute.to_numpy()

    evening = mins >= SESSION_START_MIN
    slot = np.where(evening, mins - SESSION_START_MIN, mins + (1440 - SESSION_START_MIN))
    # an evening bar belongs to the *next* calendar day's session
    sess_date = ts.dt.normalize() + pd.to_timedelta(evening.astype(int), unit="D")
    sess_date = sess_date.dt.tz_localize(None).to_numpy()

    keep = (slot >= 0) & (slot < SLOTS)
    slot, sess_date = slot[keep], sess_date[keep]

    dates, day_idx = np.unique(sess_date, return_inverse=True)
    n = len(dates)

    high = np.full((n, SLOTS), np.nan)
    low = np.full((n, SLOTS), np.nan)
    close = np.full((n, SLOTS), np.nan)
    high[day_idx, slot] = df["high"].to_numpy()[keep]
    low[day_idx, slot] = df["low"].to_numpy()[keep]
    close[day_idx, slot] = df["close"].to_numpy()[keep]

    present = ~np.isnan(close)
    first_valid = np.argmax(present, axis=1).astype(np.int32)
    # last present slot + 1; argmax on the reversed mask finds it
    n_valid = (SLOTS - np.argmax(present[:, ::-1], axis=1)).astype(np.int32)
    has_any = present.any(axis=1)
    first_valid[~has_any] = 0
    n_valid[~has_any] = 0

    _ffill_flat(high, low, close, present, first_valid, n_valid)
    return high, low, close, first_valid, n_valid, dates


@njit(cache=True)
def _ffill_flat(high, low, close, present, first_valid, n_valid):
    for d in range(high.shape[0]):
        last = np.nan
        for t in range(first_valid[d], n_valid[d]):
            if present[d, t]:
                last = close[d, t]
            else:
                high[d, t] = last
                low[d, t] = last
                close[d, t] = last


@njit(parallel=True, cache=True)
def _sweep_kernel(high, low, close, first_valid, n_valid,
                  min_len, n_lens, chunk_lo, chunk_hi, acc):
    """acc has shape [n_chunks, NSTAT, n_lens, SLOTS]."""
    n_chunks = chunk_lo.shape[0]
    for ci in prange(n_chunks):
        orh = np.empty((n_lens, SLOTS))
        orl = np.empty((n_lens, SLOTS))
        for d in range(chunk_lo[ci], chunk_hi[ci]):
            fv = first_valid[d]
            nv = n_valid[d]
            if nv - fv < min_len + 2:
                continue

            # rolling range extremes, built incrementally in L
            for s in range(fv, nv - min_len + 1):
                h = high[d, s]
                lo = low[d, s]
                for t in range(s + 1, s + min_len):
                    if high[d, t] > h:
                        h = high[d, t]
                    if low[d, t] < lo:
                        lo = low[d, t]
                orh[0, s] = h
                orl[0, s] = lo
            for li in range(1, n_lens):
                L = min_len + li
                for s in range(fv, nv - L + 1):
                    e = s + L - 1
                    h = orh[li - 1, s]
                    lo = orl[li - 1, s]
                    if high[d, e] > h:
                        h = high[d, e]
                    if low[d, e] < lo:
                        lo = low[d, e]
                    orh[li, s] = h
                    orl[li, s] = lo

            for li in range(n_lens):
                L = min_len + li
                for s in range(fv, nv - L):
                    H = orh[li, s]
                    Lo = orl[li, s]
                    if not (H > Lo):          # degenerate / NaN range
                        continue
                    acc[ci, 0, li, s] += 1.0
                    acc[ci, 8, li, s] += H - Lo

                    # first close outside the range
                    j = -1
                    direction = 0
                    for t in range(s + L, nv):
                        c = close[d, t]
                        if c > H:
                            j = t
                            direction = 1
                            break
                        if c < Lo:
                            j = t
                            direction = -1
                            break
                    if j < 0:
                        continue

                    entry = close[d, j]
                    end = nv - 1
                    hit_eod = 1.0
                    if direction == 1:
                        peak = high[d, j]
                        for t in range(j + 1, nv):
                            if high[d, t] > peak:
                                peak = high[d, t]
                            if close[d, t] <= H:
                                end = t
                                hit_eod = 0.0
                                break
                        run = peak - entry
                    else:
                        trough = low[d, j]
                        for t in range(j + 1, nv):
                            if low[d, t] < trough:
                                trough = low[d, t]
                            if close[d, t] >= Lo:
                                end = t
                                hit_eod = 0.0
                                break
                        run = entry - trough

                    acc[ci, 1, li, s] += 1.0
                    acc[ci, 2, li, s] += run
                    acc[ci, 3, li, s] += run * run
                    acc[ci, 4, li, s] += 100.0 * run / entry
                    acc[ci, 5, li, s] += run / (H - Lo)
                    acc[ci, 6, li, s] += j - (s + L)
                    acc[ci, 7, li, s] += end - j
                    if direction == 1:
                        acc[ci, 9, li, s] += 1.0
                    acc[ci, 10, li, s] += hit_eod


def sweep(high, low, close, first_valid, n_valid,
          min_len=2, max_len=30, n_chunks=None):
    """Run the full sweep. Returns acc summed over chunks: [NSTAT, n_lens, SLOTS]."""
    n_sessions = high.shape[0]
    n_lens = max_len - min_len + 1
    if n_chunks is None:
        n_chunks = max(1, min(n_sessions, 16))
    bounds = np.linspace(0, n_sessions, n_chunks + 1).astype(np.int32)
    chunk_lo, chunk_hi = bounds[:-1].copy(), bounds[1:].copy()

    acc = np.zeros((n_chunks, NSTAT, n_lens, SLOTS))
    _sweep_kernel(high, low, close, first_valid, n_valid,
                  min_len, n_lens, chunk_lo, chunk_hi, acc)
    return acc.sum(axis=0)


@njit(cache=True)
def runs_for_combos(high, low, close, first_valid, n_valid, starts, lens, out):
    """Per-session run for a specific list of (start, length) combos.

    ``out`` is [n_combos, n_sessions], pre-filled with NaN; a session with
    no valid setup or no breakout is left as NaN. Same definitions as the
    sweep kernel -- this exists so the top combos can be bootstrapped and
    broken down by year, which the aggregate accumulator cannot support.
    """
    for ci in range(starts.shape[0]):
        s = starts[ci]
        L = lens[ci]
        for d in range(high.shape[0]):
            fv = first_valid[d]
            nv = n_valid[d]
            if s < fv or s + L >= nv:
                continue
            H = high[d, s]
            Lo = low[d, s]
            for t in range(s + 1, s + L):
                if high[d, t] > H:
                    H = high[d, t]
                if low[d, t] < Lo:
                    Lo = low[d, t]
            if not (H > Lo):
                continue
            j = -1
            direction = 0
            for t in range(s + L, nv):
                c = close[d, t]
                if c > H:
                    j = t
                    direction = 1
                    break
                if c < Lo:
                    j = t
                    direction = -1
                    break
            if j < 0:
                continue
            entry = close[d, j]
            if direction == 1:
                peak = high[d, j]
                for t in range(j + 1, nv):
                    if high[d, t] > peak:
                        peak = high[d, t]
                    if close[d, t] <= H:
                        break
                out[ci, d] = peak - entry
            else:
                trough = low[d, j]
                for t in range(j + 1, nv):
                    if low[d, t] < trough:
                        trough = low[d, t]
                    if close[d, t] >= Lo:
                        break
                out[ci, d] = entry - trough


def per_session_runs(high, low, close, first_valid, n_valid, combos):
    """combos: iterable of (start_slot, length). Returns [n_combos, n_sessions]."""
    starts = np.asarray([c[0] for c in combos], dtype=np.int64)
    lens = np.asarray([c[1] for c in combos], dtype=np.int64)
    out = np.full((len(starts), high.shape[0]), np.nan)
    runs_for_combos(high, low, close, first_valid, n_valid, starts, lens, out)
    return out


def spearman(a, b):
    """Rank correlation without pulling in scipy."""
    a = pd.Series(np.asarray(a, dtype=float))
    b = pd.Series(np.asarray(b, dtype=float))
    ok = a.notna() & b.notna()
    return a[ok].rank().corr(b[ok].rank())


def slot_to_et(slot):
    """Slot index -> 'HH:MM' ET label."""
    m = (SESSION_START_MIN + slot) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def results_frame(acc, min_len=2):
    """Flatten the accumulator into a tidy per-(start, length) table."""
    nstat, n_lens, slots = acc.shape
    li, s = np.meshgrid(np.arange(n_lens), np.arange(slots), indexing="ij")
    d = {name: acc[i].ravel() for i, name in enumerate(STAT_NAMES)}
    df = pd.DataFrame(d)
    df["length_min"] = (li + min_len).ravel()
    df["start_slot"] = s.ravel()
    df = df[df["n_setup"] > 0].copy()

    n_bo = df["n_bo"].to_numpy()
    ok = n_bo > 0
    for col, num in (("mean_pts", "sum_pts"), ("mean_pct", "sum_pct"),
                     ("mean_r", "sum_r"), ("mean_bars_to_bo", "sum_ttb"),
                     ("mean_run_bars", "sum_dur")):
        v = np.full(len(df), np.nan)
        v[ok] = df[num].to_numpy()[ok] / n_bo[ok]
        df[col] = v

    # standard error of the points mean, so we can tell signal from noise
    var = np.full(len(df), np.nan)
    m = n_bo > 1
    mu = df["sum_pts"].to_numpy() / np.where(n_bo > 0, n_bo, 1)
    var[m] = (df["sumsq_pts"].to_numpy()[m] - n_bo[m] * mu[m] ** 2) / (n_bo[m] - 1)
    df["se_pts"] = np.sqrt(np.maximum(var, 0)) / np.sqrt(np.where(m, n_bo, np.nan))

    df["mean_range_pts"] = df["sum_range"] / df["n_setup"]
    df["bo_rate"] = df["n_bo"] / df["n_setup"]
    df["long_share"] = np.where(ok, df["n_long"] / np.where(ok, n_bo, 1), np.nan)
    df["eod_share"] = np.where(ok, df["n_eod"] / np.where(ok, n_bo, 1), np.nan)
    df["start_et"] = [slot_to_et(x) for x in df["start_slot"]]
    df["window_et"] = [f"{slot_to_et(a)}-{slot_to_et(a + b)}"
                       for a, b in zip(df["start_slot"], df["length_min"])]

    cols = ["window_et", "start_et", "length_min", "start_slot", "n_setup", "n_bo",
            "bo_rate", "mean_pts", "se_pts", "mean_pct", "mean_r", "mean_range_pts",
            "mean_bars_to_bo", "mean_run_bars", "long_share", "eod_share"]
    return df[cols].reset_index(drop=True)


@njit(cache=True)
def timing_for_combos(high, low, close, first_valid, n_valid, starts, lens,
                      bo_slot, end_slot, censored):
    """Per-session breakout and range-re-entry slots for specific combos.

    Mirrors the sweep kernel exactly, but records *when* things happened
    rather than how far price went. All three outputs are [n_combos,
    n_sessions] int arrays pre-filled with -1; a session with no valid
    setup or no breakout is left at -1.

    ``censored`` is 1 when price never closed back inside the range and the
    run was truncated by the session close. Those sessions have a *lower
    bound* on the return time, not an observation of it -- averaging them
    in as if they were real returns is the main way to get this number
    wrong, so they are flagged rather than silently mixed in.
    """
    for ci in range(starts.shape[0]):
        s = starts[ci]
        L = lens[ci]
        for d in range(high.shape[0]):
            fv = first_valid[d]
            nv = n_valid[d]
            if s < fv or s + L >= nv:
                continue
            H = high[d, s]
            Lo = low[d, s]
            for t in range(s + 1, s + L):
                if high[d, t] > H:
                    H = high[d, t]
                if low[d, t] < Lo:
                    Lo = low[d, t]
            if not (H > Lo):
                continue
            j = -1
            direction = 0
            for t in range(s + L, nv):
                c = close[d, t]
                if c > H:
                    j = t
                    direction = 1
                    break
                if c < Lo:
                    j = t
                    direction = -1
                    break
            if j < 0:
                continue
            end = nv - 1
            cens = 1
            if direction == 1:
                for t in range(j + 1, nv):
                    if close[d, t] <= H:
                        end = t
                        cens = 0
                        break
            else:
                for t in range(j + 1, nv):
                    if close[d, t] >= Lo:
                        end = t
                        cens = 0
                        break
            bo_slot[ci, d] = j
            end_slot[ci, d] = end
            censored[ci, d] = cens


def per_session_timing(high, low, close, first_valid, n_valid, combos):
    """combos: iterable of (start_slot, length).

    Returns (bo_slot, end_slot, censored), each [n_combos, n_sessions], -1
    where the session produced no breakout.
    """
    starts = np.asarray([c[0] for c in combos], dtype=np.int64)
    lens = np.asarray([c[1] for c in combos], dtype=np.int64)
    shape = (len(starts), high.shape[0])
    bo = np.full(shape, -1, dtype=np.int64)
    end = np.full(shape, -1, dtype=np.int64)
    cens = np.full(shape, -1, dtype=np.int64)
    timing_for_combos(high, low, close, first_valid, n_valid, starts, lens,
                      bo, end, cens)
    return bo, end, cens


def km_median(durations, censored):
    """Kaplan-Meier median of the return time, honouring right-censoring.

    Runs that never re-entered the range are censored at the session close,
    so the plain median of observed returns is biased low. The KM estimator
    uses the censored observations for what they do tell us -- that the
    return time exceeded that bound -- and returns NaN when the survival
    curve never reaches 0.5 (i.e. the median is beyond the data).
    """
    durations = np.asarray(durations, dtype=float)
    censored = np.asarray(censored).astype(bool)
    order = np.argsort(durations, kind="mergesort")
    d, c = durations[order], censored[order]
    n = len(d)
    surv = 1.0
    at_risk = n
    i = 0
    while i < n:
        t = d[i]
        tied = d == t
        events = int((tied & ~c).sum())
        total = int(tied.sum())
        if events:
            surv *= 1.0 - events / at_risk
            if surv <= 0.5:
                return float(t)
        at_risk -= total
        i += total
    return float("nan")
