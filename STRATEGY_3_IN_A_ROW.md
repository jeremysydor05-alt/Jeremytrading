# A 1:1 strategy that wins 3 in a row more than half the time

**Question:** at a strict 1:1 risk-to-reward ratio, find a strategy whose
next three trades are all winners more than 50% of the time.

**Answer:** yes. Here it is. What you give up is not edge — it is *time*.

---

## 1. The bar

Three independent wins at probability `p` each is `p³`, so

```
p³ > 0.50   ⟺   p > 0.5^(1/3) = 79.37%
```

You need to win **79.4%** of your 1:1 trades. At 1:1 that is an
expectancy of **+0.587R per trade** and a per-trade Sharpe of 0.726,
which annualises to:

| trades per year | implied annual Sharpe |
|---|---|
| 50 | 5.1 |
| 250 | 11.5 |
| 1000 | 23.0 |

Medallion is estimated around 2–3. **If you are trading often, this is not
a hard problem — it is an impossible one.**

## 2. Why it is nonetheless possible

The trap is assuming a 1:1 bracket implies a coin-flip win rate. It does
not. For a series with log-drift `m` and volatility `s`, traded with a
symmetric bracket at `±b`, the probability of touching the target before
the stop is the classic gambler's-ruin result:

```
P(win) = 1 / (1 + exp(-2·m·b / s²))
```

Drift accumulates with `t`. Diffusion only accumulates with `√t`. So on
any asset with a genuinely positive expected return, **widening the
bracket raises the win rate** while risk and reward stay exactly equal.
The win rate is a free parameter, and the currency you buy it with is
holding time.

Setting `P(win) = 79.37%` and solving gives the two design equations:

```
bracket          b ≈ 1.07 · σ · √T
required Sharpe  S ≈ 0.63 / √T        (T = holding period in years)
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
months of holding time. Both formulas are verified against Monte Carlo
(`scripts/required_sharpe.py`) and unit-tested.

### A correctness note on what "1:1" means

A bracket that is symmetric in **log** space is *not* 1:1 in money. A
`±0.25` log bracket is **+28.4% / −22.1%** in cash — a 1.29:1 trade that
quietly pays more than it risks. Every result below uses barriers that
are symmetric in **cash**: risk `q`, target `q`, which in log space means
`ln(1+q)` up against `ln(1−q)` down — deliberately asymmetric, and
slightly harder on the upside. `propquant/barrier.py::dollar_bracket`,
guarded by tests.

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

The mechanism is real and quantitatively predictable. Note what *does*
clear 79.4% in that test — only the equity indices (ES, NQ, YM).
Everything else (FX, rates, energy, metals, grains) has a drift
statistically indistinguishable from zero, so no bracket width saves it.
**The win rate comes from the risk premium, not from the bracket.** The
bracket only converts a premium you already have into a hit rate.

## 4. The strategy

> **Hold a broad equity index. Exit at +25% or −25%, whichever comes
> first. Re-enter immediately. Repeat.**

Risk and reward are identical in cash, so it is exactly 1:1. Size it so
that 25% of the position equals the 1R you are willing to lose — if 1R is
1% of your capital, the position is 4% of your capital.

### Results — S&P 500 total return, 1871–2024 (Shiller), 154 years

| risk = reward | win rate | P(3 in a row) | trades | median hold |
|---|---|---|---|---|
| 10% | 75.4% | 50.0% | 256 | 0.4y |
| 15% | 82.1% | 60.8% | 145 | 0.8y |
| 20% | 84.1% | 65.7% | 107 | 1.0y |
| **25%** | **86.4%** | **67.1%** | **81** | **1.3y** |
| 30% | 89.2% | 73.0% | 65 | 1.9y |
| 40% | 91.7% | 82.6% | 48 | 2.6y |
| 50% | 97.1% | 90.9% | 35 | 3.4y |

**At ±25%: 86.4% of trades won (70 of 81), and 67.1% of all consecutive
three-trade windows were three straight wins.** The requirement was >50%.

Note the bottom row of the bar: a ±10% bracket lands at exactly 50.0% —
right *on* the threshold, not above it. The margin only opens up once the
bracket is wide enough to let drift outrun diffusion.

### Does it survive scrutiny?

- **Block bootstrap** (24-month blocks, 600 replicates): P(3 in a row)
  = 68.2%, 90% CI [53.7%, 82.1%]. Probability the true value clears 50%:
  **98%**.
- **Out of sample.** Fix the rule using 1871–1949 only (that era's Sharpe
  of 0.450), then trade 1950–2024 untouched: **90.5% win rate, 70.0%
  three-in-a-row** across 42 trades.
- **Every era.** 1871-1900: 100% (8 trades) · 1900-1930: 58.8% ·
  1930-1960: 66.7% · 1960-1990: 64.3% · 1990-2025: 64.7%. Every
  30-year block clears, Great Depression included.
- **After inflation.** Real CPI-deflated returns still clear: 84.3% win
  rate, **58.8%** three-in-a-row over 70 trades.

±25% is the recommended width because it is the narrowest that clears in
*every* era — at ±20% the 1871–1900 block fails (38.5%).

## 5. What this costs you, stated plainly

1. **Each trade takes about sixteen months.** Three in a row is roughly a
   four-year commitment. You will not feel like a trader doing this.
2. **A loss is −25% of the position.** The win rate is high, but 1R is a
   large, real drawdown, and roughly one trade in seven loses.
3. **It is a bet that the equity risk premium is real.** That is the whole
   engine. If forward drift is zero, the win rate collapses to 50% and
   P(3 in a row) to 12.5%, at any bracket width. The 154-year record is
   evidence, not a guarantee.
4. **Stops gap.** Monthly data resolves the June 2007 trade at −34%
   against a −25% stop, because October–November 2008 gapped straight
   through it. Real fills will be worse than the table implies.
5. **This is not a prop-firm strategy.** A 25% stop cannot coexist with a
   trailing-drawdown evaluation account. See `README.md` for that
   separate question.

## 6. One thing to watch out for

If what you actually meant was *"a 3-win streak shows up somewhere in my
next N trades"*, that needs **no edge whatsoever**. At a pure coin flip,
P(some 3-win streak) passes 50% by the 10th trade (50.8%) and reaches
78.7% by the 20th. Every strategy ever written satisfies that reading, so
it is worth being precise about which claim is being made.

## 7. Reproduce

```bash
pip install -r requirements.txt
python -m pytest tests/ -q                  # 32 tests, incl. a lookahead canary
python scripts/download_streak_data.py      # Shiller + (optional) Databento
python scripts/required_sharpe.py           # the two design equations vs Monte Carlo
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
