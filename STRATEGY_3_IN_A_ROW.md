# A 1:1 strategy that wins 3 in a row more than half the time

**Question:** at a strict 1:1 risk-to-reward ratio, find a strategy whose
next three trades are all winners more than 50% of the time.

**Answer:** yes, and here is the one that does it — but the thing you have
to give up is not edge, it is *time*.

---

## 1. The bar

Three independent wins in a row at probability `p` each is `p³`. So

```
p³ > 0.50   ⟺   p > 0.5^(1/3) = 79.37%
```

You need to win **79.4%** of your 1:1 trades. That is not a modest ask. At
1:1 it implies an expectancy of **+0.587R per trade** and a per-trade
Sharpe of 0.726, which annualises to:

| trades per year | implied annual Sharpe |
|---|---|
| 50 | 5.1 |
| 250 | 11.5 |
| 1000 | 23.0 |

Medallion is estimated around 2–3. So *if you are trading often*, this is
not a hard problem, it is an impossible one.

## 2. Why it is nonetheless possible

The trap is the assumption that a 1:1 bracket implies a coin-flip win
rate. It does not. For a series with log-drift `m` and volatility `s`,
traded with a symmetric bracket at `±b`, the probability of touching the
target before the stop is the classic gambler's-ruin result:

```
P(win) = 1 / (1 + exp(-2·m·b / s²))
```

Drift accumulates with `t`. Diffusion only accumulates with `√t`. So on
any asset with a genuinely positive expected return, **widening the
bracket raises the win rate** — while risk and reward stay exactly equal.
The win rate is a free parameter, and the currency you buy it with is
holding time.

Setting `P(win) = 79.37%` and solving gives the two design equations:

```
bracket        b ≈ 1.07 · σ · √(holding period in years)
required Sharpe  S ≈ 0.63 / √(holding period in years)
```

| you hold each trade for | Sharpe you need | verdict |
|---|---|---|
| 1 day | 9.99 | impossible |
| 1 week | 4.54 | no fund on earth |
| 1 month | 2.18 | top-decile quant fund |
| 3 months | 1.26 | a good systematic fund |
| 6 months | 0.89 | a plain diversified portfolio |
| 1 year | 0.63 | a plain diversified portfolio |
| 2 years | 0.44 | a plain diversified portfolio |

The crossover from impossible to routine sits between one month and six
months of holding time. Both formulas are verified against Monte Carlo in
`scripts/required_sharpe.py` and unit-tested in `tests/test_barrier.py`.

## 3. Is the formula real, or just Gaussian theory?

Tested on **28 CME futures markets**, 2010–2026, Databento GLBX.MDP3
daily bars, volume-rolled with roll-day contract gaps removed
(`scripts/validate_formula.py`). For each market the bracket was set to
one standard deviation of a T-year move, for T = 0.25/0.5/1/2 years:

```
109 market-horizon cells across 28 futures
correlation(predicted, realised win rate) = 0.982
mean error = +0.003      MAE = 0.021
```

The mechanism is real and it is quantitatively predictable. Note what
*does* clear 79.4% in that test — only the equity indices (ES, NQ, YM).
Everything else (FX, rates, energy, metals, grains) has a drift
statistically indistinguishable from zero, so no bracket width saves it.
**The win rate comes from the risk premium, not from the bracket.** The
bracket only converts a premium you already have into a hit rate.

## 4. The strategy

> **Hold a broad equity index. Exit at +25% or −25%, whichever comes
> first. Re-enter immediately. Repeat.**

Risk and reward are identical by construction, so it is exactly 1:1.
Size it so that 25% of the position equals the 1R you are willing to
lose — if 1R is 1% of your capital, the position is 4% of your capital.

### Results — S&P 500 total return, 1871–2024 (Shiller), 154 years

| bracket | win rate | P(3 in a row) | trades | median hold |
|---|---|---|---|---|
| 15% | 77.9% | 51.7% | 149 | 0.8y |
| 20% | 81.4% | 56.0% | 102 | 1.1y |
| **25%** | **83.1%** | **61.3%** | **77** | **1.5y** |
| 30% | 85.5% | 65.0% | 62 | 2.0y |
| 50% | 90.6% | 76.7% | 32 | 4.1y |

**At a ±25% bracket: 83.1% of trades won (64 of 77), and 61.3% of all
consecutive three-trade windows were three straight wins.** The
requirement was >50%.

### Does it survive scrutiny?

- **Block bootstrap** (24-month blocks, 600 replicates): P(3 in a row)
  = 62.8%, 90% CI [47.1%, 78.4%]. Probability the true value clears
  50%: **90%**.
- **Out of sample.** Calibrate the bracket on 1871–1949 *only* (that era's
  Sharpe of 0.450 prescribes a 23.2% bracket), then trade 1950–2024
  untouched: **88.4% win rate, 68.3% three-in-a-row.**
- **Every era.** 1871-1900: 71.4% · 1900-1930: 53.3% · 1930-1960: 58.8% ·
  1960-1990: 72.7% · 1990-2024: 64.3%. Including the Great Depression.
- **After inflation.** Real (CPI-deflated) returns still clear at a 25%
  bracket: 78.6% win rate, 51.5% three-in-a-row. This is the tightest
  margin in the whole study — at a 20% bracket the real-terms version
  *fails* (41.2%). If you care about real purchasing power, use 25%+.

## 5. What this costs you, stated plainly

1. **Each trade takes about eighteen months.** Three in a row is roughly
   a four-and-a-half-year commitment. You are not going to feel like a
   trader doing this.
2. **A loss is −25%.** The win rate is high, but 1R is a large, real
   drawdown, and roughly one trade in six is a loss. Two consecutive
   losses happened in this sample.
3. **It is a bet that the equity risk premium is real.** That is the whole
   engine. If forward drift is zero, the win rate collapses to 50% and
   P(3 in a row) to 12.5%, at any bracket width. The 154-year record is
   the evidence, not a guarantee.
4. **The Gaussian formula is optimistic at wide brackets.** It predicts
   90.7% at a 25% bracket; reality delivered 83.1%. Markets crash more
   than a normal distribution allows. Trust the empirical column.
5. **This is not a prop-firm strategy.** A 25% stop is incompatible with
   a trailing-drawdown evaluation account. See `README.md` for that
   separate question.

## 6. One thing to watch out for

If what you actually meant was *"a 3-win streak shows up somewhere in my
next N trades"*, that needs **no edge whatsoever**. At a pure coin flip,
P(some 3-win streak) passes 50% by the 10th trade (50.8%) and hits 78.7%
by the 20th. Any strategy at all satisfies that reading, so it is worth
being precise about which claim is being made.

## 7. Reproduce

```bash
pip install -r requirements.txt
python -m pytest tests/ -q                  # 29 tests, incl. a lookahead canary
python scripts/required_sharpe.py           # the two design equations, vs Monte Carlo
python scripts/validate_formula.py          # formula vs 28 real futures markets
python scripts/run_longrun.py               # the headline 154-year result
python scripts/run_streak_research.py       # futures portfolio comparison
```

## 8. A negative result worth recording

A diversified 28-market vol-targeted futures portfolio (long risk premia
plus 12-month time-series momentum) was built to raise Sharpe and thereby
shorten holding time. It **failed**: net Sharpe 0.393 versus 0.643 for
simply holding the S&P, because 2010–2026 was a poor stretch for trend
following and the ~5x leverage needed to hit a 10% vol target made
transaction costs bite. Its out-of-sample streak probability was 9.1%.
The naive vehicle beat the sophisticated one, and the sophisticated one
is reported here rather than deleted.
