# The New York open, in and out inside 15 minutes

**Brief:** NQ, pure price action, hold no longer than 15 minutes.

**Result:** one setup survives. It wins **26% of the time** — the opposite
of a high win rate — and makes money because the winners are 3× the size
of the losers.

---

## The setup

> **09:30–09:31 makes one bar.** Note its high and its low.
>
> Rest a **buy stop at that high** and a **sell stop at that low**.
> Whichever fills first, cancel the other.
>
> **Stop:** half that bar's range from your entry.
> **No profit target.** Exit at the stop, or **15 minutes after entry**,
> whichever comes first. Flat either way.

| 2019–2026 | |
|---|---|
| Win rate | **26.2%** |
| Expectancy | **+0.212R per trade** (t = 3.66) |
| Average win | +48.5 pts ($970 NQ / $97 MNQ) |
| Average loss | −14.8 pts (−$295 NQ / −$29 MNQ) |
| Fires on | 97% of sessions (~245 trades/year) |
| Median hold | **2 minutes** |
| Reach the 15-min stop | 28% |
| Profitable years | **8 of 8** |
| Worst drawdown | −49.2R |
| Longest losing streak | **21 trades** |

Long and short work independently — long t = 3.03, short t = 2.11 — so
this is not the market's upward drift in disguise. The control of simply
being long for 15 minutes from the open *loses* money in every era tested.

### Sizing

The 1-minute opening bar has a median range of 29 NQ points in 2023–2026,
so the stop is about **14.5 points**: **$290 on NQ, $29 on MNQ**. That is
small enough to trade honestly on a modest account. Risk a fixed fraction
of the account per trade and let the bar's own range set the size.

### The routine

1. **09:30:00** — let the first minute complete.
2. **09:31:00** — mark that bar's high and low. If price is already
   outside it, no trade (rare here, ~3% of days).
3. Rest a buy stop at the high, a sell stop at the low.
4. On fill, cancel the other and place a stop half the bar's range away.
5. **Set a 15-minute timer.** No target. Exit on the stop or the timer.
6. Done for the day.

---

## Why nothing else worked

84 configurations were tested: opening-drive continuation and fade,
1/3/5-minute range breaks and fades, gap continuation and fade, and
overnight-range breaks, each across stop and target grids.

```
configurations with t > +2 (significantly winning):  0
configurations with t < -2 (significantly losing):  61
best t-statistic in the whole sweep:              +1.75 (full sample)
profitable in dollars:                            7 of 86
```

**Sixty-one setups lose with high confidence.** The worst reaches
t = −17.93. That is not noise — it is friction, and it is the whole story
of short-horizon trading.

### The friction arithmetic

Round-trip cost is 0.75 NQ points ($15): one tick of slippage each side
plus commission. Measured against the risk being taken, that is enormous:

| setup | gross R | friction | net R |
|---|---|---|---|
| 1-min break, 0.5× stop, 1R target | **+0.026** | −0.197 | −0.171 |
| open drive K3, 0.5× stop, 1R target | **+0.021** | −0.128 | −0.107 |
| 5-min break, 0.5× stop, 1R target | **+0.038** | −0.104 | −0.066 |

Read the gross column. **Most of these setups are slightly positive
before costs.** They are not bad ideas; they are ideas too small to pay
the toll. Friction of 0.10–0.20R per trade buries a gross edge of 0.03R.

### Why the surviving setup only works recently

| era | mean R | t |
|---|---|---|
| 2010–2026 (full) | +0.080 | 1.75 |
| 2019–2026 | **+0.212** | **3.66** |
| 2023–2026 | +0.147 | 1.77 |

The mechanism is not mysterious. **Friction is fixed in points; the stop
scales with price.** NQ ran from ~1,800 to ~24,000, so a 0.5× opening-bar
stop grew from roughly 2 points to roughly 14. The same $15 went from
~30% of the risk to ~5% of it. The years the setup loses (2012: −0.456R,
2013: −0.518R) are exactly the years when NQ was cheap and the toll was
proportionally crushing.

## Read this before trading it

1. **It was selected from 84 configurations, and the era was chosen after
   seeing the full-sample result.** That is double selection. The honest
   reading is "coherent mechanism, 8/8 years, both legs independently
   significant" — not "t = 3.66, therefore proven".
2. **26% win rate.** Three losses out of four. If you need to be right
   often, do not trade this.
3. **21 consecutive losers happened**, and a −49.2R drawdown. At 1% risk
   per trade that is a 40%+ account drawdown.
4. **The whole edge is in the tail.** Average win 48.5 points against an
   average loss of 14.8. Cut one winner short and the expectancy is gone.
5. **Your costs must match the test.** At 1.5 points round trip instead of
   0.75, subtract roughly another 0.1R and the edge halves.

## Reproduce

```bash
python -m pytest tests/ -q
python scripts/run_nq_open.py
```
