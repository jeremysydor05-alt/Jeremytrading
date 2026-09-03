# Jeremytrading — prop-firm futures strategy research

Goal: find a futures strategy that (a) passes a prop-firm evaluation and
(b) sustains a monthly payout of **4% of nominal account size** in at
least **9 of 12 months**, without busting the account.

This repo is a research framework built to answer that question
**honestly** — it is engineered so that fooling ourselves is hard:

- Every backtest is net of conservative commissions **and** slippage
  (`propquant/instruments.py`), and re-run at 2x costs as a stress test.
- Prop-firm rules are simulated bar-by-bar (`propquant/prop_rules.py`):
  trailing max drawdown (EOD and intraday variants), daily loss limits,
  consistency rules, evaluation targets, and monthly payout extraction.
- Outcomes are reported as **probabilities from block-bootstrap Monte
  Carlo** (`propquant/validation.py`) — P(bust), P(pass eval),
  P(≥9 payout months in 12) — never as a single cherry-picked equity curve.
- The engine and rule simulator are covered by hand-computed unit tests
  (`tests/`). Synthetic data appears **only** in tests, never in results.
- The runner reports every tested combination, including the losers.

## The math you need to see first

A "$50,000" prop account is not $50,000 of capital. The real risk
capital is the trailing drawdown — **$2,000** on a Topstep 50K. A
$2,000/month payout (4% of nominal) therefore means earning ~100% of
your true risk capital **every month**. For context, elite CTAs earn
15–30% *per year* on risk capital comparable drawdown-adjusted.

That does not make the goal impossible — prop accounts are cheap,
replaceable lottery-ticket-shaped bets, and intraday strategies with
tight stops can run high leverage against a small drawdown. But it does
mean the honest framing is probabilistic: *what is the probability of
hitting 9/12 payout months before busting, and what is the expected cost
in blown evaluations?* That is exactly the number
`scripts/run_research.py` estimates. Expect P(9/12) well below 100% for
any real strategy; the decision is whether the number is high enough to
be worth the evaluation fees.

## Data

Market data comes from [Databento](https://databento.com) (CME Globex
GLBX.MDP3), per-contract, from which we build volume-rolled,
difference-back-adjusted continuous series ourselves
(`propquant/data.py`) so the roll methodology is transparent.

```bash
export DATABENTO_API_KEY=db-...     # never commit this
python scripts/download_data.py --estimate   # check credit cost first
python scripts/download_data.py --daily --yes
```

Instrument universe: ES/MES, NQ/MNQ, CL/MCL, GC/MGC, ZN, 6E — deep,
liquid markets whose *vol-normalized* behavior is stable across decades
(all signals are computed on volatility-scaled series, which is what
makes 2010 data informative about 2026 — the "law of large numbers"
requirement).

## Run

```bash
pip install -r requirements.txt
python -m pytest tests/ -q         # verify the engine before trusting it
python scripts/run_research.py     # requires downloaded data
```

## Companion study: the 3-in-a-row question

A separate question — *at a strict 1:1 risk:reward, can a strategy win 3
times in a row more than 50% of the time?* — is answered in
**[`STRATEGY_3_IN_A_ROW.md`](STRATEGY_3_IN_A_ROW.md)**. Short version:
yes, and it needs a 79.37% win rate, which is unreachable at any short
holding period but routine at long ones, because a 1:1 bracket does not
imply a coin-flip win rate:

    P(win) = 1 / (1 + exp(-2*m*b / s^2))

Widening the bracket buys win rate with holding time. S&P 500 total
return 1871-2024, risking 15% to make 15% (symmetric in *cash* — a
log-symmetric bracket is really 1.29:1): **82.1% win rate, and 60.8% of
consecutive 3-trade windows were 3 straight wins**, median hold 9
months. Widening to ±25% raises that to 86.4% / 67.1% for a 16-month
median hold. The formula was validated against 28 real futures markets
(corr 0.982). Note that such a stop is *incompatible* with the
trailing-drawdown prop accounts this repo otherwise studies.

```bash
python scripts/download_streak_data.py   # Shiller + (optional) Databento
python scripts/run_longrun.py            # the headline result
```

## Companion study: maximum win rate

**[`STRATEGY_MAX_WIN_RATE.md`](STRATEGY_MAX_WIN_RATE.md)** asks for the
highest possible win rate at any reward:risk, using pure price action.
Answer: **100.00%** — 500 trades, 154 years, zero losses (+0.5% target,
-90% stop) — because the worst S&P total-return drawdown since 1871 is
-81.76%, so a deeper stop can never fire. It returns what buy-and-hold
returns (9.28% vs 9.27%) and holds through the same -81.8% drawdown.
Separately, 15 classic chart patterns across 28 futures markets showed
**no edge** — win rate and expectancy are *negatively* correlated
(-0.328), and the patterns barely beat an "always long" control.

## Companion study: day-trading NQ

**[`STRATEGY_NQ_DAYTRADE.md`](STRATEGY_NQ_DAYTRADE.md)** tests pure
price-action day-trading setups on NQ 1-minute bars, 2010-2026. No setup
clears significance: the best (prior-day range break) is +0.022R/trade at
**t = 1.43**, and being long from open to close has a *higher* win rate
(53.8%) than most setups. Two bugs are documented there because both
inflated results badly: phantom fills on gap days (worth $107k/year of
fiction) and a price-level confound that turned t = 1.43 into t = 2.47.

## Companion study: the New York open, 15-minute hold

**[`STRATEGY_NQ_OPEN.md`](STRATEGY_NQ_OPEN.md)** — NQ, pure price action,
maximum 15-minute hold. Of 84 configurations, **zero** are significantly
profitable and **61 are significantly losing**: gross of costs most are
slightly positive, and friction of 0.10-0.20R per trade buries them. One
survivor (1-min opening-range break, 0.5x stop, exit on the 15-minute
timer) runs +0.212R at t = 3.66 over 2019-2026 with 8/8 profitable years
and both legs independently significant — at a **26% win rate**.

## Status

See `RESEARCH_LOG.md` for the running log of what has been tried and
what the results actually were.
