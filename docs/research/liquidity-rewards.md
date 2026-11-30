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
