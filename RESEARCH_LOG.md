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

## 2026-08-21 — Entry 1: data acquired; daily strategies fail; one intraday edge found (in-sample)

Network egress now allows `hist.databento.com`; the provided key works
and OHLCV aggregates cost $0.00 on this account. Downloaded: daily bars
2010-2026 for ES/NQ/CL/GC/ZN/6E; 1-minute bars 2019-2026 for ES and NQ
(CL, GC, ZN, 6E 1-minute in progress). All results below are net of
conservative costs (commission + 1-1.5 ticks slippage per side).

**Prior #1 confirmed.** Daily-bar strategies (tsmom 50/100/200d,
trend-filtered RSI-3 mean reversion) on MES/MNQ/MCL/MGC/ZN/6E under
Topstep 50K rules: best Sharpe 0.79, every combination shows
P(9/12 x $2k payout months) = 0.0%, P(bust) 30-98%. Overnight holds
against a $2k trailing drawdown are fatal. Dead end, as expected.

**Intraday screen (in-sample 2019-2023 ONLY; 2024+ untouched).**
- MES: every candidate fails (best Sharpe 0.24 ~ noise). VWAP
  reversion, gap fade, midday momentum, afternoon breakout, lunch-dip
  reversion: all negative or noise on both ES and NQ.
- MNQ: the ORB family is broadly positive (11 of 12 configs), best
  plain config Sharpe 0.72. Gap-direction alignment (trade breakouts
  only in the direction of the overnight gap) improves nearly the whole
  family and its inverse destroys it (-0.41) — a coherent opening-
  momentum story, not a lucky cell. Adding an EMA20 trend filter:
  Sharpe ~1.2, ~$6.2k/yr at $300 risk/trade. Re-entry and reverse
  variants do not improve it.
- Policy simulation (cushion-scaled risk, buffer-first payouts) on the
  single MNQ config: bust risk is controllable (P(bust) < 5% at low
  aggression) but P(9/12 x $2k) tops out ~7-11%. **A single Sharpe-1.2
  instrument cannot fund $2k/month from a $2k drawdown budget.** The
  remaining hope is a diversified portfolio (NQ + CL + GC + maybe
  ZN/6E morning sessions) pushing portfolio Sharpe toward ~2+.

## Pre-registered validation protocol (written BEFORE the 2024+ hold-out is examined)

1. Candidate configs are frozen on in-sample (2019-2023) evidence only:
   - MNQ: ORB(open=5min, gap_mode=with, trend_mode=with, stop_atr=0.35,
     entry cutoff 12:00 CT, flat 14:55 CT, risk $300/trade base).
   - CL/GC/ZN/6E: same ORB family screened in-sample on each market's
     morning session; any config kept must show family-level (not
     single-cell) strength. Portfolio = equal-risk sum of survivors.
2. The 2024-01-01..2026-08-18 hold-out is evaluated ONCE per final
   config/portfolio. No hold-out-driven parameter changes. If OOS
   fails, that is the result and it gets reported.
3. Stress: 2x slippage + 2x commission re-run on the full period.
4. Prop simulation: policy MC (block bootstrap, 15-month horizon) on
   full-period daily P&L; report P(bust), P(pass eval),
   P(9/12 strict) and P(9/12 steady-state), at several risk scales.
5. Parameter neighborhood on the final config (one step in each
   parameter) must not collapse.


## 2026-08-21 — Entry 2: ZN/6E rejected; more MNQ variants rejected; robustness passes

- **ZN and 6E morning-session ORB: rejected decisively.** Every config
  (3 open-ranges x 6 filter combos, both markets) is negative, most
  catastrophically (Sharpe -0.4 to -2.7 after costs). Rates/FX morning
  sessions mean-revert; breakout entries there just pay costs.
- MNQ rejected variants (all in-sample): afternoon day-range breakout
  (~0), lunch-dip reversion (negative), same-direction re-entry (worse
  than single entry), VWAP trailing exit (cuts the trend days that carry
  the edge; Sharpe 1.21 -> 0.70). The frozen config stands unchanged.
- Frozen MNQ config robustness (in-sample): parameter neighborhood is a
  plateau (Sharpe 1.00-1.21 across one-step moves in open-range length,
  stop, cutoff, trend filter), 2x costs still Sharpe 0.97 (~$5.0k/yr),
  yearly P&L 2019: -$1.9k, 2020: +$6.2k, 2021: +$12.7k, 2022: +$5.5k,
  2023: +$9.2k.
- CL/GC 1-minute data still downloading (Databento streams throttled;
  chunked serial download in progress). Their screen decides the final
  portfolio; protocol unchanged.


## 2026-08-21 — Entry 3: FINAL. Comprehensive negative result, and why.

This entry supersedes the hopeful reading of Entry 1. Everything below
is out-of-sample or structural. Nothing here is a curve-fit number.

### What was tested

Data: Databento GLBX.MDP3, real CME data, no synthetic fills anywhere.
Daily bars 2010-2026 for ES/NQ/CL/GC/ZN/6E; 1-minute bars 2019-2026 for
ES, NQ, RTY, YM, CL, GC, ZN, 6E (~35M bars). Split fixed a priori:
2019-2023 in-sample, 2024-2026 hold-out, looked at once.

Strategy families, all net of commission + slippage:
- Daily: time-series momentum (50/100/200d), trend-filtered RSI-3 mean
  reversion, on 6 markets. All fail: P(9/12 payouts) = 0.0%, P(bust)
  30-98%. Overnight gap risk against a $2k trailing drawdown is fatal.
- Intraday day-session: opening-range breakout (3 range lengths x 6
  filter combinations), VWAP reversion, midday momentum, gap fade,
  lunch-dip reversion, afternoon range breakout, VWAP-trailing exits.
- European-session (02:00-07:30 CT) breakout — legal under prop rules
  since it closes long before the daily flatten deadline.
- Market intraday momentum (Gao/Han/Li/Zhou, JFE 2018) — a published,
  peer-reviewed effect.
- ~200 configurations in total across 8 markets.

### Result 1: the filtered ORB was overfit. Confirmed by hold-out.

The best in-sample result was MNQ opening-range breakout filtered to
trade only with the overnight gap direction and the 20-day trend:
in-sample Sharpe 1.21 (RTH) and 0.70 (European session), correlation
-0.01 between them, combined 1.33, and it survived parameter
neighbourhood and 2x cost stress *in-sample*.

It failed the hold-out outright:

| leg       | in-sample 2019-23 | hold-out 2024-26 |
|-----------|-------------------|------------------|
| RTH       | +1.21 Sharpe, +$6,217/yr | **-0.50, -$2,196/yr** |
| European  | +0.70 Sharpe, +$3,978/yr | **-0.48, -$2,454/yr** |
| portfolio | +1.33 Sharpe, +$10,186/yr | **-0.68, -$4,644/yr** |

All three out-of-sample years lost money (2024 -$1,226, 2025 -$9,387,
2026 -$1,919). The same frozen recipe also loses on Russell (M2K) and
Dow (MYM) and is flat on S&P (MES) — if the effect were real market
structure it should appear across equity indexes. It does not.

### Result 2: the unfiltered core effect is real but too small to matter.

Stripping every filter off leaves a plain opening-range breakout on
Nasdaq that IS persistent:

| config | in-sample | hold-out |
|--------|-----------|----------|
| MNQ orb5  | 0.38 | 0.39 |
| MNQ orb15 | 0.39 | 0.48 |
| MNQ orb30 | 0.23 | 0.81 |

Six positive readings out of six. But a parameter-free ensemble of the
three earns Sharpe 0.35 and **MAR (annual return / max drawdown) of
0.11**, and the edge is thin relative to trading costs:

| cost assumption | pnl/yr | Sharpe | MAR |
|---|---|---|---|
| optimistic (0.5 tick, $0.60 RT) | $1,541 | 0.54 | 0.23 |
| moderate (1.0 tick, $1.20 RT) | $1,174 | 0.41 | 0.15 |
| base case (1.5 tick, $1.20 RT) | $1,007 | 0.35 | 0.11 |
| 2x stress (3.0 tick, $2.40 RT) | $107 | 0.04 | 0.01 |

### Result 3: walk-forward shows the SELECTION carries no information.

The cleanest test: at each 6-month step, pick the best configuration on
the trailing 2 years, then trade it untouched for 6 months. This
measures the strategy *and the process that chooses it*.

| market | best-in-window selection | random-choice control |
|--------|--------------------------|-----------------------|
| MNQ | Sharpe 0.28, $1,385/yr | **Sharpe 0.45, $2,272/yr** |
| MES | Sharpe 0.33, $1,824/yr | Sharpe -0.21, -$1,156/yr |

On Nasdaq, choosing the best-performing recent configuration did WORSE
than choosing at random. The in-window Sharpe ranking is noise. MES
points the other way, which is exactly what you expect from noise. The
honest read: there is no reliable way to pick which variant to trade.

### Result 4: why the 4%/month target is structurally out of reach.

A "$50,000" Topstep account is not $50,000 of capital. The real risk
capital is the trailing drawdown: **$2,000**. A 4%-of-nominal monthly
payout is $2,000 — 100% of true risk capital **per month**, ~1,200% per
year.

Sizing so the strategy's historical maximum drawdown just fits the
$2,000 budget, the required ratio of annual return to maximum drawdown
(MAR) is about **12**.

- Best MAR measured here, out-of-sample: **~0.14**
- Best MAR at deliberately optimistic costs: **~0.23**
- Elite managed-futures programs, long-run: **0.5 - 1.5**

The gap is roughly **50-90x**, and it is not a gap that better parameter
tuning closes. The larger accounts are worse, not better: Topstep 100K
asks $4,000/month against a $3,000 drawdown (ratio 1.33 vs the 50K's
1.00). Apex 50K is mildly better (ratio 0.80) but uses a harsher
intraday trailing drawdown and its Monte Carlo outcomes were worse in
every run.

Expected sustainable payout from the one persistent edge found, on a
Topstep 50K sized to survive: roughly **$25-115/month**, against the
$2,000/month target.

### A methodological trap worth recording

An early version of the cushion-scaled risk policy produced
P(bust) = 0.0% across the board. That was an artifact, not a result: a
daily loss cap set as a fraction of the remaining cushion shrinks as the
cushion shrinks, so the account can never actually reach the bust line.
Real accounts cannot size below one contract. The fix (floor the daily
cap at one minimum-size trade's risk) is in `RiskPolicy.base_trade_risk`
and is locked in by `test_breaker_floor_keeps_bust_possible`, which
asserts the artifact reappears when the floor is removed. Reported bust
probabilities before that fix were fiction.

### Honest bottom line

No strategy tested here can deliver 4% of nominal per month for 9 of 12
months at an acceptable probability of ruin. The best honest numbers,
using the *in-sample* (i.e. flattering, now-falsified) P&L and
aggressive sizing, were P(9 payouts in 12 months) ~ 10-25% against
P(bust) ~ 70-90%. Using the out-of-sample P&L, they are ~0%.

That is the answer the evidence supports. What remains genuinely useful:
the validated framework, the real data, and a search process that
catches its own overfitting — which is what found all four results
above.


## 2026-08-21 — Entry 4: minute-resolution ORB sweep (Jeremy's specification)

Objection raised, and it was fair: earlier searches used coarse grids
(15-minute), so "09:30-09:45" was tested but "09:31-09:46" was not. The
request was to sweep every start minute and every range length.

Space per market: every start minute 08:30-11:00 CT (151) x range length
5-25 min (21) x direction (both/long/short) x exit rule (hold to 14:55,
or 30/60/120 min after entry) = **38,052 rules**, 152,208 across four
equity index futures. Genuine breakout entries (first close beyond the
range after it closes), vol-normalised sizing, costs charged.

### A null that had to be fixed first

The first null reordered each day's minute returns in place. That is
wrong, and the symptom was that it beat real data every single time: an
in-place reorder preserves the day's *total* move, so once price has run
up the remaining move to the close is mechanically smaller. It fabricates
mean reversion, which a 38,052-rule search immediately harvests. A null
containing exploitable structure of its own is not a null.

Replaced with a block bootstrap (15-minute blocks) over pooled minute
returns with no daily total imposed, and each synthetic bar dressed in a
real upper/lower wick sampled at random. Such a day cannot relate its
opening range to anything that follows.

### Results

| market | best real Sharpe | null best (mean / max) | p | top-50 OOS |
|---|---|---|---|---|
| MNQ | 0.92 (09:32 + 10min) | 1.26 / 1.71 | 1.000 | -0.20, 40% pos |
| MES | 0.60 (08:37 + 5min)  | 0.95 / 1.22 | 0.950 | -0.11, 38% pos |
| M2K | 0.54 (08:37 + 5min)  | 0.86 / 1.15 | 0.900 | -0.32, 20% pos |
| MYM | 0.42 (10:42 + 8min)  | 0.97 / 1.43 | 1.000 | -0.75, 6% pos |

In every market the best of 38,052 real-data rules is *below* the average
best that the identical search extracts from data containing no intraday
structure at all. Not one p-value is close to significant. And the top 50
in-sample rules have negative mean out-of-sample Sharpe in all four
markets — in the Dow's case, 6% of them are positive.

Note on comparability, stated plainly: surrogate days have more uniform
volatility than real ones (pooling mixes calm and violent regimes), which
plausibly makes high Sharpe slightly easier to reach there. So the exact
gap between real and null should not be over-read. What is not sensitive
to that caveat: a search of this size reliably produces Sharpe > 1
backtests from structureless data, and the real winners lose money
out-of-sample.

### What this closes

The "scan every possible window" family is now measured at full minute
resolution, not approximated. Combined with Entry 3, four independent
lines of evidence agree that price-and-time rules on liquid equity index
futures carry no tradeable edge at retail costs: hold-out inversion,
failure to generalise across indexes, walk-forward losing to a random
control, and now two reality checks over 174,672 rules.

Untested spaces that this family structurally cannot reach, and which
would need genuinely different inputs: order-flow microstructure (book
imbalance, signed trade flow — available from the same Databento
account), cross-asset or scheduled-event conditioning, and execution
quality rather than prediction (several strategies here had real gross
edges destroyed by cost drag).


## 2026-08-21 — Entry 5: what actually happens after a range break (diagnostic)

Question asked: when the first candle breaks the opening range, which
interval produces the cleanest / longest continuation? This is a
measurement, not a strategy search, so it is reported as descriptive
statistics with the confounds called out.

Method: 3,926 (start, length) combinations on MNQ — every start minute
08:30-11:00 CT, lengths 5-30. For each first break, measured over a
90-minute window: consecutive candles closing in the break direction,
MFE/MAE in ATR units, minutes until price closes back through the broken
level, and barrier races.

### Raw result: earliest breaks from the shortest ranges travel furthest

08:36-08:40 CT + 5-8 minute ranges: MFE 0.21 ATR, 16% "clean" (reached
+0.5 ATR before -0.25 ATR) against a 7.4% baseline over all cells — and
unlike everything else in this project it REPLICATED out-of-sample
(16.4% -> 17.3%). Monotonic decay through the day, both periods:

| break hour CT | clean% IS | clean% OOS | resolved% |
|---|---|---|---|
| 08:00 | 14.0 | 15.4 | 55.0 |
| 09:00 |  9.6 |  9.3 | 41.8 |
| 10:00 |  5.7 |  5.9 | 31.1 |
| 11:00 |  4.5 |  6.4 | 27.3 |

### The confound, and what survives it

The `resolved%` column explains the raw gradient: 55% of 08:00 breaks
travel far enough to touch a barrier inside 90 minutes versus 27% at
11:00. That is the intraday volatility profile, not predictive quality.

Conditioning on breaks that resolved removes the volatility term. The
0.5/0.25 barrier race then reads 25.5 / 23.0 / 18.4 / 16.5 percent by
hour — **every hour BELOW the 33.3% driftless random-walk benchmark.**
After controlling for volatility, breaks on this instrument FAIL more
often than chance. That is a positive structural finding, and it is
consistent with every breakout variant in Entries 1-4 coming up empty.

### The "long sequence of candles" does not exist

Median consecutive candles closing in the break direction: **0 to 1 at
every interval tested.** Median time before price closes back through
the broken level: ~4 minutes. MFE/MAE ratio ~1.0-1.08 everywhere, i.e.
no favourable skew.

### One cell that looked significant, and isn't

The symmetric race (+0.5 before -0.5 ATR) averaged 51-54% and rose with
range length, replicating OOS (30-min: 53.6% IS, 53.9% OOS). Tested
formally on individual cells with a binomial test:

| cell | IS rate (p) | OOS rate (p) |
|---|---|---|
| 08:30+30min | 47.5% (0.45) | 51.0% (0.87) |
| 09:00+30min | 57.5% (**0.04**) | 55.2% (0.33) |
| 08:30+05min | 47.1% (0.24) | 51.4% (0.71) |

09:00+30min clears p<0.05 in-sample — but it is one cell of thousands
(~150 would clear it by chance) and decays to p=0.33 out-of-sample. Not
a finding. Recorded here so it is not rediscovered later and believed.

### What this points at next

Breaks under-continuing relative to random is the first result in this
project that positively suggests a direction rather than merely failing
to reject one: the mirror trade — fading the break when price closes
back inside the range. Untested. It gets the same reality check
(`scripts/mass_search.py`, `scripts/orb_minute_sweep.py`) before any
claim is made about it.


## 2026-08-21 — Entry 6: full 24-hour sweep, and the first significant reality check

### 24-hour hourly sweep (new — earlier entries only covered 08:30-11:00 CT)

Built a 24-hour volume-rolled continuous 1-minute NQ series (2.5M rows,
`data/NQ_1m_24h.parquet`) and swept a range from the top of every hour,
measuring the largest single candle in the 10 candles after the break.
The scan runs on a flat timeline so windows crossing midnight are handled;
windows spanning the maintenance halt or a weekend are dropped.

| hour CT | hour ET | range width | IS | OOS |
|---|---|---|---|---|
| 09:00 | 10:00 | 33.5 | 11.3 | 19.0 |
| 10:00 | 11:00 | 24.2 |  9.0 | 15.0 |
| 14:00 | 15:00 | 19.0 |  7.9 | 11.2 |
| 08:00 | 09:00 | 14.0 |  6.2 |  9.8 |
| 02:00 | 03:00 | 15.0 |  5.9 |  8.2 |
| 23:00 | 00:00 |  5.8 |  2.7 |  4.6 |

09:00 CT (10:00 ET) ranks first in both periods and produces breakout
candles >4x the worst hour. It is also the widest-range hour, which is
the likely mechanism: 10:00 ET is when most US macro releases land.
Ranking is monotone in range width, i.e. this is largely a restatement of
when volatility occurs, not evidence of predictability.

### Reality check on the interval sweep: PASSED (p = 0.000)

First statistically significant result in the project. Swept 663
intervals (close-confirmed entry, 20-pt 1:1 bracket, NQ), counting those
profitable in BOTH periods, then repeated the entire sweep on 40
block-bootstrap surrogates containing no intraday structure.

| | both-period-positive | best worse-of-two EV |
|---|---|---|
| real data | 3.6% | +0.711 pts |
| null (40 surrogates) | 0.4% mean | +0.005 mean |
| p-value | **0.000** | **0.000** |

Not one of 40 surrogates reached either figure.

### What that does and does not establish

It establishes that break structure on NQ is not fully explained by a
process with no intraday predictability. That is a different conclusion
from Entries 3-5 and it is worth pursuing.

It does NOT establish that any specific interval is tradeable, and two
findings from this same entry argue against over-reading it:

1. **The fixed-bracket trap.** The strongest cluster (08:51-08:53 +
   22-30min) shows +1.00 IS / +0.89 OOS with a FIXED 20-point bracket and
   flips to -0.45 / -1.48 when the bracket scales to the range width. The
   edge was the bracket sitting at a lucky ratio to NQ range widths, not
   the time window. Range widths moved 48 -> 75 pts between periods.
2. **Cross-market failure.** The surviving cell (NQ 09:10+14min, 53.4% /
   54.1% resolved win) is negative on ES, RTY and YM at 45-50%. Every
   previous NQ-only finding in this project has failed.

A caveat on the null itself: surrogate days have more uniform volatility
than real ones (pooling mixes calm and violent regimes), and the fixed
bracket interacts with that. Some of the real-vs-null gap may be
volatility heterogeneity rather than predictability. Testing the same
hypothesis with a range-relative bracket would separate the two, and has
not been done.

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
