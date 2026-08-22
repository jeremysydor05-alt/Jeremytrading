# Jeremytrading — prop-firm futures strategy research

**Question asked:** find a futures strategy that passes a prop-firm
evaluation and pays out 4% of nominal account size per month, in at
least 9 of 12 months.

**Answer found:** no strategy tested here does that, and the reason is
arithmetic rather than insufficient searching. The full evidence,
including every failure, is in [`RESEARCH_LOG.md`](RESEARCH_LOG.md).
This README states the conclusion up front because a research repo that
buries its negative result is worse than useless.

## The core arithmetic

A "$50,000" Topstep account is not $50,000 of capital. The real risk
capital is the trailing drawdown — **$2,000**. A 4%-of-nominal payout is
**$2,000/month**, which is 100% of true risk capital *per month*, about
1,200% per year.

Sized so the strategy's historical worst drawdown just fits that $2,000
budget, the required ratio of annual return to maximum drawdown (MAR)
is about **12**.

| | MAR |
|---|---|
| Required for the 4%/month target | **~12.0** |
| Best measured here, out-of-sample | **~0.14** |
| Best at deliberately optimistic costs | ~0.23 |
| Elite managed-futures programs, long run | 0.5 – 1.5 |

The gap is 50–90x. Bigger accounts are worse, not better: Topstep 100K
asks $4,000/month against a $3,000 drawdown (ratio 1.33 versus the 50K's
1.00).

## What was actually tested

Real CME data from Databento (GLBX.MDP3) — daily bars 2010–2026 for six
markets, 1-minute bars 2019–2026 for eight (~35M bars). No synthetic
data outside the unit tests. Roughly 200 configurations across:
time-series momentum, RSI mean reversion, opening-range breakout (with
gap, trend, ATR-stop, breakeven, re-entry and range filters), VWAP
reversion, midday momentum, gap fade, lunch-dip reversion, European
session breakout, and the published market-intraday-momentum effect.

Three findings worth keeping:

1. **The best in-sample result was overfit, and the hold-out proved it.**
   A filtered Nasdaq breakout reached in-sample Sharpe 1.33 and survived
   parameter-neighbourhood and 2x cost stress. On the untouched
   2024–2026 hold-out it inverted to **−0.68**, losing money in all
   three out-of-sample years. The same recipe also loses on Russell and
   Dow — an effect that were it real market structure should generalise.

2. **A small, genuine effect does persist.** Unfiltered opening-range
   breakout on Nasdaq is positive in-sample *and* out-of-sample at all
   three range lengths (six of six). But it earns Sharpe 0.35 with
   MAR 0.11, and at doubled costs it collapses to Sharpe 0.04 — the edge
   is thinner than the commissions.

3. **The selection process itself carries no information.** Walk-forward
   (pick the best configuration on the trailing 2 years, trade it the
   next 6 months, repeat): on Nasdaq, best-in-window selection returned
   Sharpe 0.28 while a **random** pick returned 0.45. Choosing by recent
   performance was worse than choosing blindly.

## Why you can trust the negative

The framework was built so that fooling ourselves is hard, and it caught
a real self-deception during this project: an early risk policy reported
**P(bust) = 0.0%**, which was an artifact — a daily loss cap set as a
fraction of remaining cushion shrinks with the cushion, so the account
can never reach the bust line. Real accounts cannot size below one
contract. `RiskPolicy.base_trade_risk` fixes it and
`test_breaker_floor_keeps_bust_possible` asserts the artifact returns if
the fix is removed.

Also enforced: fills at the next bar's open, commission *and* slippage
charged per side, forced end-of-day close-outs charged full costs,
bar-by-bar simulation of trailing drawdown / daily loss limits /
consistency rules / payout extraction, block-bootstrap Monte Carlo
rather than single equity curves, and a fast intraday engine that is
equivalence-tested against the slow reference engine
(`test_fast_runner_matches_slow_engine`). 24 unit tests, hand-computed.

## Layout

```
propquant/            engine, prop-firm rules, data, validation
propquant/strategies/ strategy implementations
scripts/download_data.py        Databento fetch (prints cost first)
scripts/run_research.py         daily-bar screen
scripts/run_intraday_research.py intraday screen (in-sample only)
scripts/screen_sessions.py      non-equity session screen
scripts/validate_final.py       the single scripted hold-out look
scripts/walk_forward.py         selection-process test + random control
reports/                        unfiltered outputs, losers included
```

```bash
pip install -r requirements.txt
python -m pytest tests/ -q          # verify the engine before trusting it
export DATABENTO_API_KEY=db-...     # never commit this
python scripts/download_data.py --estimate
```

## If you want to keep going

The framework is the durable asset here; point it at new ideas and it
will tell you the truth about them. What would actually have to change
for the original target to be reachable:

- **A far higher MAR**, not a higher Sharpe. Drawdown is the binding
  constraint, not return.
- **Fewer, larger-edge trades.** Every strategy here died on cost drag;
  high-frequency thin edges cannot survive retail futures costs.
- **A different payout structure.** At a realistic MAR of ~0.5 (already
  elite), a $2,000 drawdown budget supports roughly $80/month, not
  $2,000. Reaching $2,000/month honestly needs far more risk capital
  than a prop evaluation provides.
