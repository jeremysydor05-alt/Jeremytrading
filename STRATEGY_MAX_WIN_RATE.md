# The highest-win-rate pure price-action strategy

**Question:** maximise win rate. Any reward:risk, favourable or not. Pure
price action.

**Answer: 100.00%.** Buy the S&P 500, take profit at **+0.5%**, stop at
**−90%**, re-enter immediately. **500 trades, 154 years, zero losses.**

Median hold one month, mean 3.7 months. It compounds at 9.28% a year.

The 100% is not a prediction — it is arithmetic about the stop. The worst
peak-to-trough decline in S&P total return since 1871 is **−81.76%**
(September 1929 to June 1932). Any stop deeper than that never fires, so
every trade resolves at its target. Set it at −80% instead and the record
becomes 99.811% with one loss. That single boundary is the whole result.

```
stop -99%  ->  100.000%   0 losses / 500 trades
stop -90%  ->  100.000%   0 losses / 500 trades
stop -82%  ->  100.000%   0 losses / 500 trades
stop -80%  ->   99.811%   1 loss  / 530 trades
```

The price of never losing is that you sit through the full −81.8%
unrealised drawdown, and one trade — opened October 1929 — stayed open
until **February 1945**, 15.3 years. 3.2% of trades ran over two years.

The same thing on ES futures daily bars, 2010–2026: **100.00%** at any
target from +0.2% to +2% with a −50% stop, because ES never fell 50% in
that window. Shorter sample, shallower worst drawdown, shallower stop
needed. The rule generalises: *the stop that yields 100% is whatever is
deeper than the worst drawdown in your data.*

<details>
<summary>The previous answer, when positive reward:risk was still assumed</summary>

**99.5%** — buy the S&P, take profit +2%, stop −50%, 1:25 reward:risk. Buy the S&P 500, take profit at **+2%**, stop
at **−50%**, re-enter immediately. 378 trades over 154 years, two losses (June 1931 and May 1932).
Expectancy +1.72% per trade, beating the 96.2% coin-flip baseline.
</details>

Both versions return **9.28% a year against buy-and-hold's 9.27%**, with
buy-and-hold's drawdown. Stated once and not laboured: the stop cannot
protect you when the rule re-enters immediately after it fires, so a
higher win rate here is relabelling rather than risk reduction. That is
the answer to the question as asked, not an objection to it.

---

## 0. How to actually run it

**Step 1 — put it in a tax-sheltered account.** This is step one because it
is worth about 3% a year. 93.8% of the trades are held under twelve
months, so almost every exit is a short-term realisation, and the rule
turns over roughly 9% of capital per year in taxable gains that
buy-and-hold would have deferred indefinitely.

| where you run it | CAGR |
|---|---|
| no tax, no cost (the headline number) | 9.28% |
| IRA / 401k / Roth / ISA | **9.13%** |
| taxable, 24% marginal / 15% LTCG | 6.92% |
| taxable, 35% marginal / 15% LTCG | 5.95% |
| taxable, 37% marginal / 20% LTCG | 5.74% |
| *buy and hold, pre-tax* | *9.27%* |

**Step 2 — pick a broad total-return index vehicle.** VOO, SPY, VTI or an
accumulating equivalent. Turn **dividend reinvestment on**: the tested
series is total return, and measuring +0.5% on price alone while
dividends leak out as cash is a different, worse rule.

**Step 3 — size it as a full position, not as 1R.** The −90% stop never
fires, so it gives you no protection and there is no meaningful "1R" here.
Your real risk is the entire position. Decide how much of the account you
want in equities and put that in — the same decision you would make for
buy-and-hold, because it is the same exposure.

**Step 4 — record the entry basis.** The dollars invested. Every later
check measures against that number, not against the share price.

**Step 5 — set the two levels on total position value.**
Target: **value ≥ 1.005 × basis**. Stop: **value ≤ 0.10 × basis**.

**Step 6 — check on the last trading day of each month.** Do not leave a
resting order. The backtest evaluates month-end closes only; a live stop
would be picked off by intraday wicks the test never saw, and a live
limit order would fill at exactly +0.5% instead of the +2.78% the monthly
overshoot actually delivers.

**Step 7 — when the target is hit, sell and immediately rebuy the full
proceeds.** The new basis is the proceeds. This is what makes the chain
compound at the index's own rate.

**Step 8 — log it W.** It will be a W. That is the point.

### Worked example

Put $50,000 in. Sell when the position reaches **$50,250**, or if it ever
falls to **$5,000**. Say it reaches $51,400 at a month-end four months
later — that overshoot is normal and is where the return actually comes
from. Bank the W, rebuy all $51,400, and the new levels are $51,657 and
$5,140.

### What to expect

- About **3.25 trades a year**. Median hold one month, mean 3.7 months.
- **3.2% of trades run over two years.** The one opened October 1929 did
  not close until February 1945.
- If 1929 repeats you ride the entire **−81.8%** down and back. The stop
  is decorative — that is precisely why the win rate is 100%.
- Return equals buy-and-hold. In a taxable account it is materially
  *worse* than buy-and-hold. The 100% win rate is a scoreboard, not a
  source of return.

## 1. Win rate is a dial, not an achievement

On a driftless walk with target `t` and stop `s`, the win rate is exactly
`s/(s+t)`. You set it. Nothing is earned.

| reward:risk | win rate | expectancy |
|---|---|---|
| 1:1 | 50.0% | 0 |
| 1:4 | 80.0% | 0 |
| 1:9 | 90.0% | 0 |
| 1:99 | 99.0% | 0 |

Every row has *exactly zero* expectancy, and negative after costs. So the
only meaningful measure is **edge = realised win rate − geometric
baseline**. That is the column reported everywhere below.

## 2. Classic chart patterns: no edge

15 pure price-action setups — inside bars, NR7, engulfing, pin bars,
outside-bar reversals, gap fades, N consecutive closes, prior-bar breaks
— across **28 CME futures markets**, Databento daily bars 2010–2026,
volume-rolled with roll-day gaps removed. 105 signal × reward:risk cells,
pooled, net of costs. Stops resolved conservatively: when one bar spans
both levels, the **stop** is taken.

**Ranked by win rate**, the top of the table is uniform:

| setup | R:R | win rate | baseline | edge | expectancy |
|---|---|---|---|---|---|
| 4 down closes | 1:20 | 93.1% | 95.2% | **−2.2%** | −0.0114 R |
| gap fade | 1:20 | 93.0% | 95.2% | **−2.3%** | −0.0171 R |
| bullish engulfing | 1:20 | 92.9% | 95.2% | **−2.3%** | −0.0205 R |
| NR7 break | 1:20 | 92.7% | 95.2% | **−2.5%** | −0.0135 R |

Every one is *below* its own coin-flip baseline. The wide stop that buys
the high win rate costs more than it gives.

The best edges appear at the *opposite* end — 2:1 reward:risk, 35% win
rates — and even there the best pattern (+2.3%) barely beats a control
signal of simply **always being long** (+2.1%). The patterns add
essentially nothing.

```
correlation(win rate, expectancy) across 105 cells = -0.328
cells with win rate >90% AND positive expectancy   = 0 / 105
highest win rate with positive expectancy          = 80.7%, +0.0022 R
```

That last figure — outside-bar reversal at 1:4 — is 0.2% of risk per
trade. Statistically it is zero.

## 3. Intraday, on the real path

ES 1-minute bars, 3,494 regular-hours sessions 2010–2026, walking the
actual minute path so there is no ambiguity about which level came first.
Net of one tick round trip.

| setup | stop | win rate | expectancy (pts) |
|---|---|---|---|
| opening-range fade | 8× | 81.0% | **−0.479** |
| gap fill → prior close | 8× | 65.7% | −0.040 |
| open → prior-day mid | 8× | 62.7% | +0.309 |
| gap fill → prior close | 1× | 49.4% | −0.057 |

> **A bug worth recording.** The first version of the opening-range test
> reported **99.4%** with zero timeouts. It entered at minute 29 but
> replayed the path from minute 1 — re-walking the very bars that defined
> its own target. Fixed, it is 81.0% and loses money. The 18-point
> difference was entirely lookahead.
> `test_intraday_walk_must_start_after_the_entry_bar` now pins it.

## 4. What actually produces a high win rate

Drift. Not patterns. With a small target and a wide stop on a
positive-drift series, the win rate goes high **and** beats its baseline,
because the drift genuinely tilts the walk. S&P 500 total return,
1871–2024:

| target | stop | R:R | win rate | baseline | edge | exp/trade | hold |
|---|---|---|---|---|---|---|---|
| **+2%** | **−50%** | 1:25 | **99.5%** | 96.2% | **+3.3%** | +1.72% | 0.2y |
| +5% | −30% | 1:6 | 96.3% | 85.7% | +10.6% | +3.69% | 0.3y |
| +10% | −20% | 1:2 | 88.3% | 66.7% | +21.6% | +6.48% | 0.5y |
| +15% | −20% | 1:1 | 86.4% | 57.1% | +29.2% | +10.23% | 0.8y |

**All 28 cells beat their baseline. All 28 have positive expectancy.**
That is what a real edge looks like, and it is the opposite of section 2.

## 5. The catch, which is the whole story

| target/stop | win rate | CAGR | max drawdown |
|---|---|---|---|
| +2% / −50% | 99.5% | 9.28% | −76.5% |
| +5% / −30% | 96.3% | 9.26% | −75.5% |
| +10% / −20% | 88.3% | 9.28% | −81.8% |
| *buy and hold* | — | *9.27%* | *−76.5%* |

Every configuration returns what buy-and-hold returns, with the drawdown
buy-and-hold has. The stop does not protect you, because you re-enter
immediately after it fires. You have not built a better strategy; you
have relabelled the same one so that most of its outcomes get called
"wins".

The two losses at +2%/−50% were **June 1931 (−50.3%)** and **May 1932
(−52.7%)**. Both realised worse than the −50% stop, because price gapped
through it. 376 wins of +2%, two losses of −50%: the classic shape of
picking up pennies in front of something heavy.

## 6. If you want the honest version

Pick the win rate you can psychologically hold, then check the drawdown
you are accepting for it — they are the same decision. Nothing in 154
years of data or 28 futures markets suggests a chart pattern will move
that trade-off. Only drift does, and drift pays the same 9.3% however you
slice the exits.

## Reproduce

```bash
python -m pytest tests/ -q          # 52 tests
python scripts/run_priceaction.py   # 28 markets, 15 setups, 105 cells
python scripts/run_intraday.py      # ES 1-minute, real path
python scripts/run_asymmetric.py    # the drift result
```
