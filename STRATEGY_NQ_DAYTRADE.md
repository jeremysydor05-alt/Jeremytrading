# Day-trading NQ on pure price action

**Question:** a basic day-to-day strategy for NQ, pure price action.

**Honest answer first: nothing I tested clears statistical significance.**
The best setup over 17 years is **+0.022R per trade with a t-statistic of
1.43**. You would need roughly **3,300 trades — about 32 years — to tell
it apart from zero.** It also lost money every year from 2010 to 2017.

Below is that best setup, stated concretely so you can run it, plus the
two bugs that made earlier versions look far better than they are.

---

## The setup

> **Prior-day range break.** Mark yesterday's regular-hours high and low.
> If today opens *inside* that range, place a buy stop at the high and a
> sell stop at the low. Whichever fills, you are in that direction. Stop
> goes one full prior-day range away. Target is 2R, or just hold to the
> close. Flat by 16:00 New York either way.

| | |
|---|---|
| Fires on | 48% of sessions (~104 trades/year, one every ~2 days) |
| Win rate | **51.3%** |
| Expectancy | +0.022R per trade (t = 1.43, **not significant**) |
| Profit factor | 1.21 |
| Median time in trade | 352 minutes — effectively all day |
| Still open at the close | 88% |
| Worst drawdown | −30.4R |
| Longest losing streak | 11 trades |

**Skip the day if NQ opens outside yesterday's range.** That is 52% of
sessions. It is not optional — see the first bug below.

### Sizing, in real money

Prior-day range on NQ, 2024–2026: **median 270 points**, quartiles
197 / 390.

| stop | points | risk on NQ | risk on MNQ |
|---|---|---|---|
| 1× range | 270 | $5,390 | $539 |
| 0.5× range | 135 | $2,695 | $270 |
| 0.25× range | 67 | $1,348 | $135 |

A full-size NQ contract risks over five thousand dollars per trade at the
tested stop. **Use MNQ** unless your account is large enough that $5,390
is a normal day.

### Daily routine

1. Before the open, mark yesterday's RTH high and low (09:30–16:00 NY).
2. At 09:30, check where NQ opened. **Outside the range → no trade today.**
3. Inside the range → resting buy stop at the high, sell stop at the low.
4. Whichever fills, cancel the other. Stop one full range from entry.
5. Target 2R, or hold to 15:59 and exit at market. Both tested the same.
6. Flat by the close, every day, no exceptions.

---

## Two bugs that made this look far better than it is

**1. Phantom fills on gap days — worth $107k/year of fiction.**
The first version placed the entry at the prior-day high even when NQ had
already *opened above it*. NQ opens outside the prior day's range on
**42% of sessions**, and filling those at the level gifted an average of
**48.4 points ($968) per gap day** — a price the market never offered.
That alone produced a 59.3% win rate, $107k/year on one contract, profit
factor 2.07. With the guard added, the same setup is $13k/year at PF 1.21
and the trade count drops from 3,143 to 1,684.
`test_break_setup_is_skipped_when_price_gaps_through_the_level` pins it.

**2. The dollar figures were flattered by NQ's price level.**
NQ went from ~1,800 in 2010 to ~24,000 in 2026, so an identical trade pays
about 13× more now. Measured in dollars the setup shows t = 2.47 and a
second half far better than the first. Measured in **R multiples**, which
removes the scale effect, t falls to **1.43** and the split is −0.013R
versus +0.057R. Most of the "improvement over time" was the price level,
not the edge.

## What the controls say

| | win rate | $/trade | profit factor |
|---|---|---|---|
| prior-day break (best setup) | 51.3% | $125 | 1.21 |
| **control: long from open to close** | 53.8% | $20 | 1.03 |
| control: short from open to close | 44.6% | −$50 | 0.94 |

Being long all day beats most of the tested setups on win rate. That is
the drift, not skill. Any setup worth running has to beat that control,
and only the prior-day break does so by a margin worth discussing — with
a t-statistic that does not clear the bar.

## Everything tested

Opening-range breakout and fade (15/30/60-minute ranges, stop at 0.5× and
1× the range, targets 1R/2R/3R/hold-to-close), prior-day range break,
overnight-range break, gap fill, and both directional controls. 3,494 RTH
sessions of NQ 1-minute data, 2010-06 to 2026-08, costs charged at 0.75
NQ points ($15) round trip — one tick of slippage per side plus
commission.

Best by dollars: prior-day break, 1× stop, 2R target — $13,072/year on one
contract. Best by win rate among profitable setups: the same family at
52.4%. Every ORB variant lands between $6k and $9k/year at profit factors
of 1.05–1.10, which is inside the noise.

## Reproduce

```bash
python -m pytest tests/ -q
python scripts/run_nq_daytrade.py
```
