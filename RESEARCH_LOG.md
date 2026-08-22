# Research log

Honest running record. Every entry states what was done, what the
numbers were, and what is still unknown. Nothing is deleted to make the
history look cleaner.

## 2026-08-22 — Entry 1: data access unblocked; exhaustive ORB window sweep

**Question asked:** across every possible opening range on a 24-hour
session — every start minute, every length from 2 to 30 minutes — which
window produces the biggest run after the first 1-minute candle closes
outside the range? Ranked by average run in index points, over the last
4 years, excluding sessions with no breakout.

**Data:** the network block from Entry 0 is gone. `hist.databento.com`
resolves and the supplied key works; billable size for 4 years of
`ohlcv-1m` is ~79 MB per root and the account's plan bills it at **$0.00**.
Pulled `ES.v.0` and `NQ.v.0` (volume-rolled continuous), 2022-08-22 →
2026-08-21, 1.42 M bars each, 1,043 CME sessions.

**Method:** `propquant/orb_sweep.py`. Sessions are gridded as 18:00 →
16:59 ET (the 17:00 hour is the maintenance halt, so there are **1,380**
start minutes, not 1,440); local-ET indexing makes the grid DST-correct.
29 lengths × 1,380 starts = 39,556 windows per instrument, ~41 M
window-sessions, run in numba (~1 s per full sweep).

**Verification before trusting any number:** 15 hand-computed unit tests,
plus an independently written brute-force ORB compared against the kernel
across 120 random windows × 60 real sessions — 0 mismatches.

**Result — the headline is not the window, it is the clock:**

| | ES | NQ |
|---|---|---|
| best window (avg run, points) | 09:42–09:49 (7m) → **11.22** | 09:28–09:30 (2m) → **68.48** |
| best *closing* minute | 09:47 ET | 09:30 ET |
| top-100 windows starting in the 09:00 ET hour | 100 / 100 | 94 / 100 |

Decomposing the variance in average run across all 39,556 windows:

| factor | ES | NQ |
|---|---|---|
| minute the range **ends** | **98.1%** | **97.4%** |
| minute the range starts | 93.1% | 90.1% |
| **length** of the range | **0.26%** | 0.53% |

So the strategy parameter that matters is *when the range closes*, and
range length is very nearly irrelevant — growing the ES range from 2 to
30 minutes moves the average run by 0.28 points in total. That is a
different statement from how ORB is normally parameterised.

**Honesty checks (all in `scripts/orb_validate.py`):**
- Split-half Spearman rank correlation of all 39,556 ES scores: **0.87**
  (NQ 0.76). The structure is not noise.
- Re-running the whole sweep on each of 4 independent 12-month periods,
  the 4-year ES winner ranks in the top 2.01%, 0.47%, 0.05% and 0.02%;
  the NQ winner ranks **2nd of 39,556 in three of the four years**.
- Paired bootstrap on the same sessions: the ES winner is **not**
  separable from ~the top 40 windows (09:26–09:56), and not even from the
  classic 09:30+15m (CI [-2.42, +0.05]). It *is* significantly better
  than 09:30+5m, 09:30+30m and every overnight window. On NQ the
  pre-open 09:28+2m beats 09:30+15m by 19.4 pts, CI [-28.2, -10.9] —
  significant.

**What this is not:** the run is maximum favourable excursion, i.e. the
best price offered after the breakout, *not* realised P&L — no stop, no
target, no costs. The distribution is violently right-skewed (ES winner:
mean 11.2, **median 3.0**, p90 32.2), so the average is made by a
minority of trend days. Levels track the vol regime (ES winner: 6.6 pts
in 2023, 14.8 in 2026); the *ranking* across the clock is what is stable.

**Open:** this measures where the market moves, which is an input to a
strategy, not a strategy. Wiring the 09:30-closing range into the
engine with stops/targets/costs and running it through `prop_rules.py` is
the next step, and is where the payout question from Entry 0 actually
gets answered.

## 2026-08-21 — Entry 0: framework built; data access blocked by environment

**Done:**
- Built `propquant`: backtest engine (fills at next open, slippage +
  commission per side, per-bar open-equity excursion tracking), prop-firm
  rule simulator (Topstep 50K/100K/150K, Apex 50K presets; EOD and
  intraday trailing drawdown, daily loss limits, consistency rules,
  monthly payout extraction), continuous-contract builder (volume roll,
  difference back-adjustment), block-bootstrap Monte Carlo of account
  outcomes, walk-forward splitter.
- 16 unit tests, all passing, with hand-computed P&L scenarios and a
  lookahead canary.
- Candidate strategies implemented, **untested against real data**:
  vol-targeted time-series momentum (daily), trend-filtered RSI(3) index
  mean reversion (daily), opening-range breakout (intraday, needs 1-min
  data).

**Blocked:**
- This Claude environment's network egress policy denies
  `hist.databento.com` (and every other market-data host tested:
  Yahoo, Stooq, FRED, Tiingo, Nasdaq Data Link, AlphaVantage — 403 at
  the proxy). Only package registries are allowed. **No backtest results
  exist yet for this reason.** The Databento API key was provided but
  has not been used or validated.

**Fix needed (user action):** in the Claude Code environment settings
for this repository, set the network policy to allow
`hist.databento.com` (or "trusted" / "unrestricted" access), then re-run
the session. `scripts/download_data.py --estimate` will show the credit
cost before anything is spent.

**Explicitly NOT done:** no synthetic-data "results", no claimed
performance numbers. There are none to report yet.

## Priors to test once data is available (so we can't move the goalposts later)

1. Daily-bar strategies (tsmom, meanrev) on micros under Topstep 50K
   rules: expect overnight gap risk to make P(bust) high — daily-bar
   strategies hold through nights/weekends against a $2k trailing DD.
2. The realistic path to a $2k/month payout with tolerable P(bust) is
   likely intraday (ORB or similar) on MES/MNQ with stop-based sizing —
   needs 1-minute data (~2019+ to keep cost reasonable).
3. If nothing clears P(9/12 payouts) ≈ 50% honestly, report that and
   evaluate scaling down (e.g. 2%/month target or 150K account, where
   the target is the same but the DD budget is 2.25x).
