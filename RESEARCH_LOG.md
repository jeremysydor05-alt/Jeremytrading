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
