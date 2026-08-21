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

## Status

See `RESEARCH_LOG.md` for the running log of what has been tried and
what the results actually were.
