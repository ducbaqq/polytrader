# Liquidity rewards: is quoting slow markets for the daily reward worth it? (first look, 2026-11-30)

Polymarket pays a daily reward per market to resting orders near the mid (docs: programs/liquidity-rewards). Score per
order `((v - s) / v)^2 x size` (v = the market's max spread, s = distance from the mid), orders below the market's
minimum size do not count, two-sided quotes score fully, one-sided a third (only for mids in 0.10-0.90); the book is
sampled once a minute and a maker's share of the day's score is its share of that market's daily rate.

## Snapshot (2026-11-30 about 18:00 UTC, public APIs only)
`analysis/scripts/reward_yield_study.py` (run where the CLOB REST API is reachable): the reward markets list, one
book per market, existing score inside the band, and our share for the minimum size on both sides, half way between
the mid and the cutoff (score 0.25 x size per side, capital about $1 per share of minimum size).
- 1,474 markets with a live reward, **$10,420 a day in total**; 1,468 have a two-sided book. Minimum sizes 20-200 shares.
  Only one crypto Up/Down market has a reward.
- 1,087 have a book tighter than 3c; there our share at minimum size is small (median 1.2%).
- **332 markets have no qualifying competing quote**: $550 a day in total for about $18k of minimum-size quotes; their
  median book spread is 12.8c and median 24 h volume 0.
- Best-first by (reward - risk proxy) per dollar: $1,000 over about 27 markets = $150-190 a day on paper; $5,000 over
  about 140 = $480-520. Risk proxy: one side of minimum size run over by a move like yesterday's, $21-35 and about $105
  a day. |1-day price change|: median 0.4c, 90th percentile 4c.

## Why these numbers are not believable yet
- One snapshot. A band that is empty at 18:00 may be quoted most of the day, and the score is a 1,440-sample average.
- Yields of 10%+ a day do not sit unclaimed; something in the estimate (the adjusted midpoint, who else scores, how
  uncontested markets pay out) or in the risk is wrong. The uncontested markets have 13c-wide books: nobody knows the
  price there, and a two-sided quote 2c from the mid is filled by whoever knows better, repeatedly.
- A fill leaves a position in a market that resolves in months; exits cost the spread.
- Not modelled: the size-cutoff-adjusted midpoint, in-game multipliers, payout minimum ($1 per day).

## Next
- Repeat the snapshot every 10 minutes for 24 h (competition and mid stability over a day).
- The decisive test is real and cheap: minimum-size two-sided quotes in one or two uncontested markets for 24 h,
  then read the reward actually paid. Needs the user's OK (real orders, about $20-40).

## Real test, first result (2026-11-30 18:17 to 2026-12-01 05:39 UTC)
`scripts/live/reward_quote.py`, market `will-hyperliquid-hip-3-open-interest-hit-5b-in-2026` ($5 a day, band +-4.5c,
minimum 20 shares): 20 shares bid on each outcome about half the band from the mid, about $19 resting, 11.4 h.
Both orders reported `scoring: True` throughout. **No fills.** Cash unchanged ($32.87).

| UTC day | hours quoted | earnings shown by the API | per 24 h | share of the pool | per dollar resting |
|---|---|---|---|---|---|
| 2026-11-30 | 5.7 | $0.077 | $0.32 | 6.5% | 1.7% a day |
| 2026-12-01 | 5.7 | $0.034 | $0.14 | 2.9% | 0.8% a day |

- **Nothing was actually paid**: both days are under the $1 daily minimum, and the cash balance did not change.
- The market was empty inside the band before we arrived (snapshot score 0) and **empty again within an hour of our
  quote stopping**. While we quoted, another quoter sat just inside us with 5-40 times our score (bid side score about
  200 against our 5). It quotes only when someone else does. "Uncontested" in a snapshot means "nobody is being
  rewarded right now", not "the reward is free".
- With that competitor counted, the snapshot model predicted $0.17-0.33 a day for us; the API showed $0.14-0.32. The
  model is right once competition is included, and the paper figure of $150 a day on $1,000 (15% a day) was the
  uncontested fantasy. The measured figure is about **1% a day** on the money resting, before any fill.
- The quote stopped itself at 05:39 on five rejected orders: after a jump in the others' midpoint its new Yes bid
  would have crossed its own No bid. Fixed (a bid never crosses our own order on the other outcome), resumed 08:17 for
  the remaining 12.6 h of the approved 24 h.

## 24 h of snapshots (119 snapshots, every ~7 min, 2026-11-30 17:59 to 2026-12-01 08:13 UTC)
- Of 332 markets with no qualifying quote in the first snapshot, 253 never had one; the median such market is
  unquoted in 100% of later snapshots. They stay empty until someone shows up (see above).
- Mid moves over the 14 h: median 8% of the band; 17% of markets moved more than half the band, 8% more than the whole
  band (a resting bid at half the band would have been filled or left behind).
- Markets that already have competing quotes in at least 90% of snapshots (the competition is in the number): at
  minimum size on both sides, pessimistic scoring, all 1,100 together pay about $65 a day on $54,800 (0.12% a day).
  The best 10 pay 0.6-1.7% a day on $20-30 each, that is $0.15-0.60 a day per market; one market shows more than $1.
- So a realistic book is a few dozen thin markets at about 1% a day: of the order of $5-10 a day on $1,000, each
  position in a market nobody trades that resolves in months, and under $1 a day in total nothing is paid at all.

## Verdict so far
Real but small, and it does not scale: the reward per market is a few dollars and a reactive competitor takes most of
it. Not worth more engineering unless a larger test (about $150 over five or six markets, enough to clear the $1
minimum and to see fills) shows the 1% a day survives fills. That needs new money and the user's OK.
