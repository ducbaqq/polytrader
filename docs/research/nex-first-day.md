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

## Open

- Post-only place and cancel times on NEX after a shock (needs real orders and the user's OK).
- A second probe run in US hours (13-20 UTC) for bigger shocks.
- Whether the feed backlog persists after launch week.
- The paper runner and the fill model on the new `pm_trade` rows.
