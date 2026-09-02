# The highest-win-rate pure price-action strategy

**Question:** maximise win rate. Any reward:risk. Pure price action.

**Literal answer: 99.5%.** Buy the S&P 500, take profit at **+2%**, stop
at **−50%**, re-enter immediately. 378 trades over 154 years, two losses.
Expectancy is positive (+1.72% per trade) and it beats the coin-flip
baseline for that reward:risk (96.2%).

**But it returns 9.28% a year against buy-and-hold's 9.27%, with an
identical −76.5% drawdown.** It is buy-and-hold in a costume. That is not
a criticism of the strategy — it is the answer to the question.

---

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
