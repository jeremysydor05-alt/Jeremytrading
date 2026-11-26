# Research log

Honest running record. Every entry states what was done, what the
numbers were, and what is still unknown. Nothing is deleted to make the
history look cleaner.

## 2026-09-18 — Entry 3: ES, lengths 2-15, ranked by how OFTEN a big run happens

**Question:** across every start minute and every range length from 2 to
15 minutes, which time produces the most breakouts *and* long runs?

**First finding is that half the question is degenerate.** With the
breakout defined as "first close outside the range, any time before the
session close", 77% of the 19,201 windows break out on 100% of sessions,
and the only ones below 99% are pressed against 16:59 with a minute of
runway. Breakout *count* cannot rank anything. Ranking by breakout rate
alone returns 2-minute overnight windows (19:34-19:36 and friends) that
break within 30 minutes every single session and then go nowhere — 3.9
expected points. Frequency of a *large* run is the question that has an
answer, so that is what `scripts/orb_frequency.py` scores.

**Headline — days per year with a run of 10+ points (ES, 1,043 sessions,
~4.14 trading years):**

| window | len | days/yr ≥10 pts | days/yr ≥20 pts | exp pts/session |
|---|---|---|---|---|
| **09:28–09:30** | 2m | **70.1** | 40.3 | 11.09 |
| 09:26–09:30 | 4m | 69.8 | 41.1 | 10.96 |
| 09:24–09:29 | 5m | 69.1 | 40.1 | 10.82 |
| 09:47–09:56 | 9m | 66.4 | **42.3** | 11.07 |
| 09:30–09:45 (classic) | 15m | 57.3 | 36.5 | 10.06 |

The pre-open cluster (09:20–09:30) wins on 10-point days; the post-open
cluster (09:46–09:57) wins on 20-point days. The classic 09:30–09:45
gives 57.3 big days a year against the winner's 70.1 — about 22% fewer.

**Expected points per session is the same ranking as Entry 1's mean**,
because breakout rate is ~1.0 everywhere: 09:42–09:49 at 11.22. Counting
no-breakout days as zero changes essentially nothing outside the last
hour of the session.

**Variance explained (weighted, across all 19,201 windows):**

| metric | end minute | start minute | length |
|---|---|---|---|
| days/yr ≥10 pts | **99.0%** | 95.7% | **0.0%** |
| exp pts/session | 98.7% | 95.4% | 0.0% |
| breakout rate ≤30 min | 62.2% | 54.1% | 27.3% |

Entry 1 found end-minute dominance for average run; it is stronger for
frequency. Length explains **0.0%** — the best window of every single
length from 2 to 15 lands in the 09:17–09:59 band, and the frequency only
drifts from 70.1 (2-minute) to 64.3 (14-minute). Length only matters for
the one metric it should: whether the break happens on a clock (27.3%).

**Best closing minute, pooled over every length that can end there:**
09:30 (67.0 days/yr), then 09:29, 09:28, 09:31, 09:59.

**If the open is unavailable**, the best alternative by end-hour is
**08:28–08:30** — the 08:30 ET data release — at 59.4 days/yr ≥10 pts.
After that 11:02–11:05 and 13:23–13:26 at ~46.9. Everything overnight is
20–33.

**Caveat carried forward:** runs are still maximum favourable excursion,
not realised P&L, and "70 days a year over 10 points" is 70 days out of
~252 — 28% of sessions. The other 72% are the small fast failures from
Entry 2.

## 2026-08-22 — Entry 2: how long ES breakouts stay outside the range

**Question:** on average, when does the candle close back inside the range
after an ES opening-range breakout?

**Method:** `propquant/orb_sweep.py::per_session_timing` records the
breakout slot, the re-entry slot and a censoring flag per session;
`scripts/orb_return_time.py` reports it. Two measurement traps, both
handled rather than ignored:

1. **Right-censoring.** Runs that never re-enter are truncated at the
   session close, so their duration is a lower bound. Reported separately,
   plus a Kaplan-Meier median (`km_median`) that uses them correctly.
2. **Runway confound.** A raw "never returned" rate is not comparable
   across the clock — a 16:30 breakout has under 30 minutes before the
   close. Fixed 60/120-minute horizons, restricted to sessions with that
   much session left, remove the artefact.

**Result — the median is 3 minutes, and it is flat across the whole clock:**

| window | median (obs) | KM median | mean* | never returns | still out @120m |
|---|---|---|---|---|---|
| 09:42–09:49 (winner) | **3 min** | 4 min | 62.3 | 10.5% | 15.2% |
| 09:30–09:45 (classic) | 3 min | 4 min | 55.1 | 8.5% | 13.6% |
| 03:00–03:15 | 3 min | 3 min | 50.0 | 1.9% | 10.3% |
| 18:00–18:15 | 3 min | 3 min | 73.4 | 2.1% | 8.8% |

\* mean with non-returns capped at the session close.

Every 30-minute bucket from 18:00 to 16:30 has an observed median of 2–3
minutes and a KM median of 3–4. Time of day does **not** change how fast
price comes back.

**The mean of 62 minutes is an artefact of the tail** — 68% of it is
contributed by the 10.5% of sessions that never return at all. Among
sessions that do return the mean is 21.9 minutes and the median is 3.
Do not quote the mean.

**Where the runs actually come from** (winner, by how long price stayed out):

| stayed out | sessions | mean run | share of all run |
|---|---|---|---|
| 1 min | 278 (27%) | 1.25 pts | 3.0% |
| 2–5 min | 314 (30%) | 2.81 pts | 7.6% |
| 6–30 min | 203 (20%) | 6.89 pts | 12.1% |
| 31+ min | 129 (13%) | 21.41 pts | 23.8% |
| never returned | 108 (10.5%) | 57.33 pts | **53.5%** |

**Correction to a tempting reading of Entry 1.** The raw "never returns"
rate looks like it jumps 7x at the open (8.5% vs 1.2% overnight), but
that is mostly the runway confound: overnight windows have 20+ hours for
price to come back, the 09:30 window has 7.5. At a matched 120-minute
horizon the gap shrinks to ~11.9% vs ~7.5% — real, but ~1.5x, not 7x.
So the open's larger runs are mostly a **volatility** effect (price
travels further in the same 3 minutes), not a "stays outside longer"
effect. Consistent with Entry 1's mean_r being *lower* at the open (1.07)
than overnight (1.48).

**Practical consequence:** 57% of these breakouts are back inside within
5 minutes and contribute ~11% of the total move. Any strategy built on
this has to survive a majority of fast failures to collect the 10% of
sessions that carry half the P&L — which is a statement about stop
placement and position sizing, and is the next thing to test.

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
