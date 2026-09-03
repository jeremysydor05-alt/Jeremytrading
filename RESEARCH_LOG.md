# Research log

Honest running record. Every entry states what was done, what the
numbers were, and what is still unknown. Nothing is deleted to make the
history look cleaner.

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

## 2026-08-30 — Entry 1: network unblocked; the 3-in-a-row question answered

**Context:** separate question from the prop-firm goal above — *at a strict
1:1 risk:reward, find a strategy that wins 3 times in a row >50% of the
time.* Full writeup in `STRATEGY_3_IN_A_ROW.md`.

**Unblocked:** `hist.databento.com` now resolves and authenticates from
this environment (the Entry 0 blocker is gone). Daily OHLCV cost $0.00 in
credits. Downloaded 28 CME futures, volume-rolled continuous, 2010-06-07
to 2026-08-28. Also pulled Shiller's monthly S&P series (1871-2024) for a
154-year sample, since 16 years cannot test 1-2 year holding periods.

**Result: the bar is cleared.** Requirement is p > 0.5^(1/3) = 79.37%.
S&P 500 total return 1871-2024, risking 25% to make 25%: **86.4% win rate
(70/81 trades), 67.1% of consecutive 3-trade windows were 3 straight
wins**, median hold 1.3 years. Block bootstrap puts P(clears 50%) at 98%.
Out-of-sample (rule fixed on 1871-1949, traded 1950-2024): 90.5% win rate,
70.0% three-in-a-row. Clears in all five 30-year eras and after inflation
(58.8%).

**Correctness fix found mid-study:** a bracket symmetric in *log* space is
not 1:1 in money — ±0.25 in logs is +28.4%/-22.1% in cash, a 1.29:1 trade.
All barriers are now symmetric in cash (`dollar_bracket`), which is
asymmetric in log space and slightly harder on the upside. The first pass
of this analysis had the log-symmetric bug; the numbers above are post-fix.

**Mechanism:** a 1:1 bracket does not imply a 50% win rate. For drift m,
vol s and bracket ±b, P(win) = 1/(1+exp(-2mb/s²)). Drift grows with t,
diffusion with √t, so widening the bracket buys win rate with holding
time. Design equations: b ≈ 1.07·σ·√T and required Sharpe ≈ 0.63/√T.
Verified against Monte Carlo, and against 28 real futures markets:
corr(predicted, realised win rate) = **0.982**, MAE 0.021, n=109 cells.

**What does NOT work:** any short holding period. 1 day requires Sharpe
~10, 1 month ~2.2. Also: only equity indices cleared the bar among the 28
futures — FX, rates, energy, metals and grains have drift indistinguishable
from zero, and no bracket width rescues that. The win rate comes from the
risk premium; the bracket only converts it into a hit rate.

**Negative result (kept, not deleted):** a 28-market vol-targeted futures
portfolio (risk premia + 12m TSMOM) built to raise Sharpe and shorten
holds *underperformed* plain S&P buy-and-hold — net Sharpe 0.393 vs 0.643,
out-of-sample streak probability 9.1%. Trend following had a poor
2010-2026 and ~5x leverage made costs bite. The naive vehicle won.

**Caveats stated in full:** ~18-month median hold, a loss is a real -25%,
the Gaussian formula is optimistic at wide brackets (predicts 90.7%,
delivered 83.1% — markets have fatter tails), and the whole result is a
bet that the equity risk premium persists. Zero drift ⇒ 50% wins ⇒ 12.5%.
This is also *not* a prop-firm strategy: a 25% stop cannot coexist with a
trailing-drawdown evaluation account.

**Tests:** 29 passing, including hand-computed barrier P&L, a
scramble-the-future lookahead canary on the portfolio builder, and a
Monte Carlo check that the closed-form win-rate formula matches simulation.

## 2026-09-01 — Entry 2: correction, and the recommended width changes

**What was wrong:** Entry 1 and `STRATEGY_3_IN_A_ROW.md` claimed ±25% was
the *narrowest* bracket clearing every 30-year era. That was false. Only
±20% and ±25% had ever been tested, and the claim was written as prose
reasoning rather than computed.

**What is actually true:** ±15% clears every era too — 1871-1900: 56.2%,
1900-1930: 53.6%, 1930-1960: 60.6%, 1960-1990: 58.3%, 1990-2025: 71.9% —
and clears after inflation (51.4%). The pattern is **not monotonic in
width**: ±20% is the odd one out, failing 1871-1900 at 38.5% on a
15-trade sample. So the widths clearing everything are {15%, 25%, 30%},
and the narrowest is 15%.

**Why it matters:** ±15% holds a median 9 months against ±25%'s 16, so
three trades take a median **3.0 years instead of 5.8**. That changes the
recommendation for any human actually running this. Cost of the switch:
P(3 in a row) 60.8% vs 67.1%, bootstrap P(clears 50%) 87% vs 98%, and a
worst historical losing streak of 6 rather than 4.

**Process fix:** `scripts/run_longrun.py` now *computes* the
clears-every-era verdict across all four widths and prints the narrowest
passing one, and `test_which_widths_clear_every_era` pins the result
(including that 20% fails) so the claim cannot silently rot. A second
test pins that ±10% sits exactly *on* the 50% bar rather than above it.
Lesson: any claim of the form "X is the narrowest/best" must be produced
by a sweep, not by reasoning over the two cases that happened to be run.

**Also added:** operating numbers now emitted by the same script — median
and p75 hold, longest trade, time for 3 consecutive trades, worst
realised loss, longest losing streak — plus a step-by-step operating
procedure in `STRATEGY_3_IN_A_ROW.md` §5. The realised-loss column is the
important one: monthly checking means gaps overshoot the nominal stop, so
±15% actually lost an average of -19.9% and a worst of -31.0%.

34 tests passing.

## 2026-09-02 — Entry 3: max-win-rate pure price action; patterns have no edge

**Question:** highest possible win rate, any reward:risk, pure price
action. Full writeup in `STRATEGY_MAX_WIN_RATE.md`.

**Framing that makes the question answerable:** on a driftless walk with
target t and stop s the win rate is exactly s/(s+t) — you set it, you do
not earn it, and expectancy is zero at every setting. So every result is
reported as **edge = realised win rate − geometric baseline**.

**Result 1 — classic chart patterns have no edge.** 15 pure-OHLC setups
(inside bar, NR7, engulfing, pin bar, outside-bar reversal, gap fade, N
consecutive closes, prior-bar breaks) × 7 reward:risk cells × 28 CME
futures, daily 2010-2026, pooled, net of costs, stop-first when a bar
spans both levels. corr(win rate, expectancy) = **−0.328**. Zero of 105
cells had win rate >90% with positive expectancy. Highest win rate with
positive expectancy: 80.7% at +0.0022 R — indistinguishable from zero.
The best cells (2:1, ~35% win rate, +2.3% edge) barely beat an
"always long" control at +2.1%: the patterns add essentially nothing.

**Result 2 — intraday, on the real minute path.** ES 1-minute, 4.9M bars,
3,494 RTH sessions. Opening-range fade 81.0% win rate but −0.479 pts/trade;
gap fill 65.7% and −0.040 pts; open→prior-day-mid 62.7% and +0.309 pts.

**Bug found and fixed:** the first opening-range run reported **99.4%**
win rate with zero timeouts. It entered at minute 29 but walked the path
from minute 1, replaying the bars that defined its own target. Corrected
it is 81.0% and loses money — the entire 18-point "edge" was lookahead.
`test_intraday_walk_must_start_after_the_entry_bar` pins it now. Lesson:
a suspiciously round win rate plus a zero timeout rate is a bug signature,
not a discovery.

**Result 3 — the only real edge is drift.** Small target + wide stop on
S&P total return 1871-2024: **all 28 cells beat their baseline and all 28
have positive expectancy**. Highest win rate with positive expectancy is
**99.5%** (+2% target, −50% stop, 1:25), +1.72%/trade, 378 trades, 2 losses.

**The catch, which is the finding:** every such configuration returns
9.2-9.3% CAGR with a 76-82% max drawdown — identical to buy-and-hold's
9.27% and −76.5%. The stop never protects, because the rule re-enters
immediately. The high win rate is relabelling, not risk reduction. The
two losses at +2%/−50% were June 1931 (−50.3%) and May 1932 (−52.7%),
both realising worse than the stop because price gapped through it.

52 tests passing.

## 2026-09-02 — Entry 4: the win-rate ceiling is 100%, and it is a stop-depth fact

Follow-up: constraint on reward:risk dropped entirely. Push win rate to
its maximum.

**Result: 100.00%.** S&P total return, target +0.5%, stop -90%: **500
trades, 154 years, zero losses**, median hold 1 month, CAGR 9.28%.

**Why:** the worst peak-to-trough decline in S&P total return since 1871
is **-81.76%** (Sep 1929 - Jun 1932). Any stop deeper than that cannot
fire, so every trade resolves at its target. The boundary is sharp:
-82% gives 100.000%, -80% gives 99.811% with one loss. The same on ES
daily 2010-2026, where a -50% stop suffices because the sample's worst
drawdown is shallower. General rule: the 100%-win-rate stop is whatever
sits below the worst drawdown in your data. It is a statement about the
sample, not a predictive edge.

**Cost:** you hold through the full -81.8% unrealised drawdown, and the
trade opened Oct 1929 did not close until Feb 1945 (15.3 years). 3.2% of
trades exceed two years.

**Arithmetic slip caught mid-analysis:** first CAGR came out at 1.64%,
computed as (1.005)^500 — assuming every win equalled the +0.5% target.
Monthly bars overshoot, so realised wins average +2.78%; the corrected
chain CAGR is 9.28%, matching buy-and-hold. `test_chain_cagr_matches_
buy_and_hold_because_it_captures_the_same_path` now pins it, and
`test_hundred_percent_win_rate_is_a_statement_about_the_stop_depth` pins
the -81.76% boundary.

54 tests passing.

## 2026-09-03 — Entry 5: tax drag decides whether the 100% rule is runnable

Added an operating procedure to `STRATEGY_MAX_WIN_RATE.md` and quantified
the one input that changes the answer in practice: **taxes**.

93.8% of the 500 trades are held under twelve months, and the rule
realises roughly 9% of capital per year in gains that buy-and-hold defers
indefinitely. Modelling tax at each realisation (short-term rate under 12
months, long-term over) plus 2bp round-trip spread:

    no tax / no cost (headline)        9.28%
    tax-sheltered account              9.13%
    taxable, 24% marginal / 15% LTCG   6.92%
    taxable, 35% marginal / 15% LTCG   5.95%
    taxable, 37% marginal / 20% LTCG   5.74%
    buy & hold, pre-tax                9.27%

So the 100% win rate is roughly free inside an IRA/401k and costs
2.4-3.5% a year in a taxable account. Sizing guidance also corrected: the
-90% stop never fires, so there is no meaningful 1R and the position must
be sized as full equity exposure, not as a multiple of risk.

## 2026-09-03 — Entry 6: NQ intraday price action; two bugs, no significant edge

Question: a day-to-day NQ strategy on pure price action. Writeup in
`STRATEGY_NQ_DAYTRADE.md`. Downloaded NQ 1-minute bars 2010-2026
(4.9M rows, 3,494 RTH sessions) alongside the existing ES set.

**Bug 1 — phantom fills on gap days.** The first sweep placed break-entry
orders at the prior-day high/low even when NQ had already opened beyond
them. NQ opens outside the prior day's range on **42% of sessions**, and
filling those at the level gifted a mean **48.4 points ($968)** per gap
day. That single error produced "prior-day break: 59.3% win rate, $107k
per year on one contract, PF 2.07". With the guard added: $13,072/year,
PF 1.21, and trades drop 3,143 -> 1,684. A stop order cannot fill at a
level the market gapped through; the setup simply never arms.

**Bug 2 — the price-level confound.** NQ went ~1,800 -> ~24,000 over the
sample, so an identical trade pays ~13x more now. In dollars the best
setup shows t = 2.47 with a much stronger second half. Normalised to R
multiples, t falls to **1.43** and the halves are -0.013R vs +0.057R.
Most of the apparent improvement was the price level.

**Result: no tested setup is significant.** Best is the prior-day range
break (stop 1x prior range, target 2R): 51.3% win, +0.022R/trade,
t = 1.43, PF 1.21, fires on 48% of sessions, 88% still open at the close,
worst drawdown -30.4R, longest losing streak 11. Reaching t = 2 at that
expectancy needs ~3,300 trades, roughly 32 years. It lost money every
year 2010-2017.

**Control matters:** long from open to close wins 53.8% at PF 1.03 — a
higher win rate than most tested setups. That is drift, not skill.

Tested: ORB break and fade (15/30/60min, 0.5x/1x stops, 1R/2R/3R/close),
prior-day break, overnight break, gap fill, long and short controls.
Costs 0.75 NQ points ($15) round trip.

62 tests passing.

## 2026-09-03 — Entry 7: NY open, 15-minute maximum hold

Brief: NQ, pure price action, in and out inside 15 minutes. Writeup in
`STRATEGY_NQ_OPEN.md`. 84 configurations across opening-drive
continuation/fade, 1/3/5-min range break/fade, gap continuation/fade and
overnight break, each with stop and target grids, hard 15-minute time stop.

**Headline: 0 configurations with t > +2, and 61 with t < -2.** Worst
reaches t = -17.93. Only 7 of 86 are profitable in dollars.

**The friction decomposition is the finding.** Gross of costs most setups
are slightly POSITIVE (+0.02 to +0.04R); friction of 0.10-0.20R per trade
is what buries them. Round trip is 0.75 NQ points ($15) against stops of
a few points. These are not bad ideas, they are ideas too small to pay
the toll.

**One survivor:** 1-minute opening-range break, stop 0.5x that bar's
range, no target, exit at the 15-minute time stop.
  full 2010-2026  +0.080R  t 1.75
  2019-2026       +0.212R  t 3.66   8/8 profitable years
  long leg t 3.03, short leg t 2.11 -- both sides independently positive,
  so it is not drift. Control (long 15 min from the open) loses in every era.
  win 26.2%, avg win +48.5 pts vs avg loss -14.8 pts, median hold 2 min,
  fires on 97% of sessions, worst drawdown -49.2R, longest losing streak 21.

**Why only recently:** friction is fixed in points, the stop scales with
price. NQ 1,800 -> 24,000 turned a ~2-point stop into a ~14-point stop, so
$15 went from ~30% of risk to ~5%. The losing years (2012 -0.456R, 2013
-0.518R) are exactly the cheap-NQ years.

**Caveat recorded honestly:** the config was selected from 84 and the era
chosen after seeing full-sample results. Double selection. The support is
the coherent mechanism plus 8/8 years plus both legs significant, not the
t-statistic on its own.

**Engine changes:** `max_bars` hard time stop added to walk()/run_setup(),
plus an off-by-one fix — a timed-out trade was being marked out one bar
late, handing it a bar of drift it never held. Three tests pin the time
stop, including that regression.

65 tests passing.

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
