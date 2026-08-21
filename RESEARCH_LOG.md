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
