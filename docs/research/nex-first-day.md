# NEX, first day (measured 2026-12-15)

Polymarket replaced its matching engine with NEX on 2026-12-14. Question: does it help any of our strategies?
Short answer: the speed ideas are dead more firmly than before; the taker hold is now short and flat, which helps
slow taker rules (hour-reversal) a little; the public feed got slower and the trade stream changed format.

Scripts and the probe log: `data/research-notes/nex_lag.py`, `data/research-notes/probes_nex.jsonl` (not committed).

## The switch

In the recording, Polymarket trades and book updates stop at about 06:03 UTC on 12-14 and resume just before 08:00
(a few hundred rows in between), the window announced in the press. Everything from 08:00 UTC on 12-14 is NEX.

## How fast the book follows Binance

Shock: Binance futures mid moves 5 bp (BTC) or 6.5 bp (ETH) within 1 s, 50 ms buckets, 10 s dead time. For the open
5m and 15m market of that coin (30 s after its start to 45 s before its end, Up mid 0.15-0.85, spread 3c or less)
whose mid moved 2c or more with the shock over the next 5 s: time from the shock to half of that move. Singapore
recorder; hours 08-23 UTC unless stated. 12-11 and 12-14 are validation days (read for timing only, no rule was
fitted); 12-09 and 12-12 are train days.

Median ms to half the move, by Polymarket's own timestamp (`ts_ms`), events in brackets:

| Market | 12-09 Wed | 12-11 Fri | 12-12 Sat | 12-14 00-06 | **12-14 08-23, NEX** |
|---|---|---|---|---|---|
| BTC 5m | 1,074 (192) | 1,188 (92) | 1,448 (30) | 1,005 (21) | **57** (49) |
| BTC 15m | 497 (271) | 533 (114) | 735 (51) | 446 (26) | **96** (73) |
| ETH 5m | 300 (79) | 366 (30) | 377 (13) | 799 (5) | **18** (28) |
| ETH 15m | 217 (101) | 302 (50) | 496 (20) | 594 (4) | **77** (39) |

The same by our receive time (`recv_ms`), what a trader on the public feed sees:

| Market | 12-09 | 12-11 | 12-12 | 12-14 00-06 | **NEX** |
|---|---|---|---|---|---|
| BTC 5m | 1,393 | 1,496 | 1,823 | 1,467 | **991** |
| BTC 15m | 624 | 595 | 906 | 576 | **715** |
| ETH 5m | 426 | 517 | 519 | 864 | **433** |
| ETH 15m | 358 | 426 | 675 | 562 | **507** |

- The 1-2 s stall of the BTC 5m book after a shock is gone. In engine time the book is half-way 20-100 ms after
  the Binance tick reaches Singapore; Amsterdam sees that tick 86 ms later (docs/RECORDER.md, "Recorder location").
- With-shock trades in the first second after a shock on BTC 5m: 6-9 before, 34 on NEX.
- On the public feed the visible lag barely changed, because the feed is slower (next section). The stale quotes a
  feed reader sees after a shock are mostly gone inside the engine.
- Caveat: `ts_ms` may mean something else on NEX. The fastest rows still arrive 125 ms after their `ts_ms`, as
  before, so it reads as engine time plus a publishing backlog; not proven from the feed alone.

## The public feed

`recv_ms - ts_ms`, ms, p50 / p90 / p99, 08-23 UTC:

| Stream | 12-09 | 12-11 | 12-12 | **12-14, NEX** |
|---|---|---|---|---|
| `pm_best_bid_ask` (BTC and ETH 5m/15m) | 130 / 317 / 1,781 | 131 / 284 / 1,263 | 136 / 273 / 1,009 | **193 / 1,048 / 13,549** |
| `pm_trade` (same markets) | 130 / 522 / 2,567 | 133 / 420 / 2,002 | 134 / 328 / 1,540 | **314 / 6,475 / 22,872** |

- In the 3 s after a shock the book feed's p90 lag is 0.6-2.2 s (0.16-0.3 s before).
- The trade backlog starts about 10:00 UTC, not at 08:00, and is worst on BTC 5m (p90 10.6 s, p99 24.6 s after
  12:00). One day only; it may be launch trouble.
- **Format change in `pm_trade`:** no `tx_hash` any more (NULL), and one row per fill: BTC 5m at 15:00 has 30,303
  rows with a mean size of 19 shares against 13,965 rows of 40 shares at 05:00 for the same share volume.

## The taker hold (real probes)

`hold_probe.py` (unmatchable $1 fill-and-kill buys at 0.01), paper droplet in Amsterdam, 2026-12-15 00:01 to 02:01
UTC, one order every 5 s over four markets, started with the user's OK. 1,060 probes, none filled. Hold = order
round trip minus a plain authenticated read, ms:

| Market | Old engine, calm (11-29/30): n, p50 / p90 / max | NEX: n, p50 / p90 / p99 / max |
|---|---|---|
| BTC 5m | 272, 531 / 1,604 / 3,045 | 225, 183 / 197 / 217 / 221 |
| ETH 5m | 272, 190 / 391 / 2,365 | 229, 183 / 196 / 217 / 223 |
| BTC 15m | 549, 205 / 499 / 1,994 | 293, 183 / 199 / 230 / 268 |
| ETH 15m | 550, 185 / 301 / 2,280 | 313, 183 / 197 / 231 / 338 |

After shocks: 48 BTC shocks (5 bp in 1 s, the largest 18 bp) fell in the two hours; 15 BTC probes were sent within
3 s of one: median 182, max 213 ms (38 within 10 s: 183.5 / 221). On the old engine the median after a BTC shock
was 2.3 s on BTC 5m and 0.5-1.0 s on the others. So the hold is a flat 0.18 s. Limits: two quiet hours (00-02
UTC), no shock above 18 bp, no post-only order timed yet.

## What it means

- **btc-shock-alts, shock-maker and any trigger on a Binance move: dead.** An Amsterdam taker's order is matched
  about 290 ms after the tick reaches Singapore (86 ms later arrival, about 15 ms order path, 183 ms hold); the BTC
  5m book is half-way at 57 ms and 90% done at a median 434 ms. The "re-test on NEX" note is answered.
- **Market making from Amsterdam:** makers can now cancel in time, and whoever moves the book in under 100 ms is
  faster than we can be. Not re-tested.
- **hour-reversal:** its cost was the hold's selection (about 1c per filled share, 72% fills, at an assumed
  225 + 250 ms and a real 0.5-2 s). A flat 183 ms should lower it; not measured yet. The paper days from 12-14
  08:00 UTC are a different regime: read them apart from the earlier ones. The maker shadow arm simulates fills
  from trade prints, which now arrive late and one row per fill: suspect until the runner is checked on it.
- **Simulator:** for days from 12-14 08:00 UTC use `taker_delay_ms` 185 on every 5m/15m market; the latency draws
  fitted on the old engine do not apply (docs/BACKTESTER.md). Never mix the two regimes in one run.

## Second day (2026-12-15, written the same day)

**Trade rows and the fill model.** On 12-14, BTC 15m and ETH 5m/15m:

- A trade's `ts_ms` now equals the `ts_ms` of the `pm_price_change` at its price, to the millisecond, in all 26,461
  trades of 13-17 UTC (old engine, 02-06 UTC: the trade trailed by a median 20 ms, p90 30, p99 155). So `ts_ms` is
  engine time on NEX, and the feed lag above is publishing delay. The exchange model's 150 ms trade echo is now
  stricter than needed (it skips real fills in an order's first 150 ms): pessimistic, not kind.
- 22-26% of taker orders print as several rows with one `ts_ms` (0.1-0.2% before), 3-5% at more than one price.
  The trade-through rule subtracts the volume taken at better levels from each row's size; a row now holds only
  its own level's volume, so sweeps under-fill our resting orders in the simulator. Again pessimistic.
- The paper runner voids a market that receives a row later than its 10 s hold-back. Markets with a book or trade
  row more than 11 s late, 08-23 UTC: BTC 5m 50% (1% on 12-11 and 12-12), BTC 15m 11% (0%), ETH 5m 1%, ETH 15m 0%.

**The paper droplet runs out of memory** (found while checking the above; not caused by NEX, made worse by it).
Each paper run holds 1.3 GB resident on the 4 GB droplet with 9.5 GB of swap in use, and the runner's event loop
stalls: 12-11 3,131 s in 169 stalls (39 over 10 s, from 20:08 UTC, longest 214 s), 12-12 20 s, 12-14 9,768 s (43
over 10 s, from 16:56, longest 470 s), 12-15 7,472 s by 15:16 UTC (from 10:08). hour-reversal on 12-11 voided 467 of
748 markets (110 with a gap over 10 s), on 12-12 195 of 736; the 12-14 run ended about 22:48 UTC without a results
file. The "Binance gap just over 1 s" voids in the hour-reversal journal are probably these stalls (not proven).

**Probes in US hours.** `hold_probe.py` (15:12 UTC) and the new `post_probe.py` (15:15 UTC; a 5-share post-only bid
at 0.01, cancelled at once), both every 5 s, user OK the same day. Up to 15:22:17 UTC:

| | n | p10 / p50 / p90 / max, ms |
|---|---|---|
| Taker hold (round trip minus ping) | 76 | 173 / 183 / 202 / 268 |
| Post-only: place round trip | 82 | 45 / 52 / 67 / 91 |
| Post-only: cancel round trip | 82 | 44 / 54 / 67 / 106 |
| Plain authenticated read (ping) | 82 | 32 / 37 / 49 / 147 |

So a resting order costs about 15 ms over the network round trip (old engine after shocks: 66 ms to 5.2 s). Ten
minutes only, not matched against shocks, on a swapping machine.

**"trading is disabled".** From 15:22:22 UTC every order of both probes was rejected with
`RequestRejectedError: trading is disabled` (the post probe stopped itself after 5; the hold probe sent 274
rejected orders until it was stopped at 15:48). Nothing filled, no order left resting, cash unchanged,
`get_closed_only_mode` false, the markets still accepting orders. Polymarket's geoblock endpoint answers
`blocked: true` for the droplet (NL); what it answered before is not recorded. Cause unknown: either the location
block now applies to API orders, or the account was limited for the pattern (two probes, one order per 2.5 s, none
tradable). **Do not run two probes at once again, and send no order from this account until the user has looked.**

## Open

- Whether orders from the Amsterdam droplet are accepted again, and why they were refused (user's call).
- The paper droplet's memory: stop one arm, a bigger droplet, or the runner's memory growth.
- Post-only timing right after a shock: the ten minutes above are too few.
- Whether the feed backlog persists after launch week.
- The simulator's trade echo and trade-through rules on NEX rows (both pessimistic now).
