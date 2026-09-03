# Confirmed 15-Min ORB — TradingView indicator

`confirmed_15min_orb.pine` implements the strategy exactly as written on the
**Quick Reference** tab of `ORB_Backtest_Template.xlsx`.

## Install

1. TradingView → **Pine Editor** → paste the contents of
   `confirmed_15min_orb.pine`.
2. **Save**, then **Add to chart**.
3. Open a **1-minute** NQ or MNQ chart. The script refuses to compute an
   opening range on anything coarser than the range itself and will say so
   on the chart.
4. Alerts → condition **Confirmed 15-Min ORB** → *Any alert() function call*.
   You get one alert on entry (with size, target and stop) and one on exit
   (with the reason and the P&L).

## What it draws

- The **09:30–09:44 opening range** as a shaded box, extended across the day.
- The **OR direction**, decided by the 09:44 close against the 09:30 open.
  Bullish arms longs only; bearish arms shorts only.
- Live **entry, target and stop** lines once a trade triggers.
- A label when the first break goes *against* the OR direction — that is a
  no-trade day, the `Confirmed? = NO` row in the sheet.
- Optionally a stats panel and a live trade HUD. **Both ship switched
  off**, because they are floating overlays that get in the way. Turn
  either on under **Visuals**:
  - *Stats panel* — a fixed corner table: OR direction, state, win rate,
    **the break-even win rate this reward:risk requires**, profit factor,
    net points, worst losing run and running P&L. Its corner is
    selectable.
  - *Live trade HUD* — a small box pinned to the last bar while a trade is
    open, showing points, dollars, R multiple and minutes left.

## Drawings are anchored to time, not to bar count

Every box, line and label is created with `xloc = xloc.bar_time` and real
`time` coordinates rather than Pine's default `bar_index`. Bar indices are
renumbered when TradingView back-fills history as you scroll, so
index-anchored drawings slide away from the candles they were drawn on.
Timestamps do not move. If you edit the script, keep the `xloc.bar_time`
argument on every `box.new`, `line.new` and `label.new`.

## If a panel is still on the chart after updating

TradingView stores each indicator instance's settings on the chart, and
those saved settings win over new defaults in the code. Pasting a new
version into the Pine Editor does not clear them. Remove the indicator from
the chart entirely, then add it back, and the shipped defaults apply.

Nothing this script draws can follow your mouse. Pine tables are pinned to a
fixed chart corner and labels are pinned to a bar. A readout that tracks the
cursor is TradingView's own: the crosshair legend, or the Data Window
(`Ctrl`/`Cmd`+`I`), both toggled in the chart's right-hand toolbar.

## Two places it is deliberately pessimistic

1. **Fills.** A stop order cannot fill better than the market. If the bar
   that breaks the level *opens* beyond it, the entry is taken at the open,
   not at the level. Assuming the level is how a backtest invents money —
   on NQ the open sits outside the prior day's range 42% of the time.
2. **Stop before target.** When a single bar touches both, the script takes
   the stop. Within one bar you cannot know which came first, and assuming
   the favourable one flatters the result.

## Verified numbers from the workbook's own trade log

The Quick Reference and the Dashboard disagree with the trade rows. Counting
the 58 rows where `Confirmed? = YES` and an exit was recorded:

| | Quick Reference claims | Dashboard shows | **Trade log actually shows** |
|---|---|---|---|
| Trades | 558 (2023–2025) | 94 | **58** |
| Win rate | 86.2% | 46.8% | **75.9%** (44W / 14L) |
| Profit factor | 2.34 | `#VALUE!` | **1.21** |

Exits: 43 TP, 12 SL, 3 TIME. Average win +29.18 pts, average loss −75.89 pts,
net +221.5 pts = **$886 on 2 MNQ**.

### Why the margin is thin

A +30 target against an −80 stop needs

```
80 / (30 + 80) = 72.7% win rate just to break even
```

The log's 75.9% clears that by **3.1 percentage points**. The claimed 86.2%
would be comfortable; the measured 75.9% is not. The indicator therefore
shows the break-even rate next to the live win rate, so the gap is visible
while you trade rather than after.

### Against the prop limits

| size | one loss | losses to bust the $1,000 account |
|---|---|---|
| 1 MNQ | $160 | 6.2 |
| 2 MNQ | $320 | **3.1** |
| 3 MNQ | $480 | 2.1 |

At the default tier of 2 MNQ, **four consecutive losses end the challenge**.
The log's worst run was two. At the observed 24.1% loss rate, four in a row
is a 0.34% event per window — roughly one occurrence every 300 trades.

At $120 per win and $320 per loss, expectancy is **$13.79 per trade**, so the
$1,500 target takes about **109 trades — some 22 weeks** at one trade a day,
not the ~5 weeks the Quick Reference projects.
