# shock-maker: enter the BTC-shock trade with a resting order

**Family:** latency-arb | **Status:** testing | **Strategy code:** `shock-maker` | Parent: [btc-shock-alts](btc-shock-alts.md)

## Hypothesis
BTC and ETH 5m/15m books under-react to a >4-sigma one-second BTC move for up to a minute (btc-shock-alts markouts). The
taker version cannot collect it: Polymarket holds marketable orders 0.5-2.3 s after a shock. Post-only orders are not
held (place 50-60 ms). A bid for the favoured token placed inside the spread right after the shock is filled by
sellers who have not repriced, at a better price than the ask, with no fee.
Against it: whoever sells into a fresh bid right after a shock may know more than the 1 s Binance move says (adverse
selection), and in a real shock nobody sells the favoured side.

## Pre-registration (written before any run, 2026-11-30)
- Trigger, filters and fair value: btc-shock-alts unchanged (k 4, margin 0.03, signal beta, min 60 s left, spread <= 0.03).
- Order: post-only BUY of the favoured token at `min(best ask - 1 tick, fair_side - margin)`, only if >= best bid; 10 shares;
  one resting order per market; cancelled `ttl_ms` after placing.
- Variants (3): ttl 2 s at 55 ms order latency (measured from Amsterdam), ttl 10 s at 55 ms, ttl 2 s at 200 ms.
- Coins BTC + ETH (one global run, split by coin and timeframe afterwards), 5m + 15m, `fill_report_latency_ms` default.
- Days: train 2026-11-24 and 11-27; validation 11-26 and 11-29 reported separately (one validation look, nothing tuned).
- Primary metric: P&L per share at settlement and the 10 s markout (mid 10 s after the fill - price), 15-minute-block
  CI. Pass to further work: both > 0 on train and validation, CI excluding 0 on the pooled days, >= 100 fills.
- Known bias: recorded timing is Singapore's (Binance early, Polymarket late), which flatters a Binance-led maker.

## Results (2026-11-30; days 11-24, 11-27 train; 11-26, 11-29 validation; sim_version as on main)
Global run, BTC + ETH, 5m + 15m, 10 shares. c/sh = cents per share, 15-minute-block 95% CIs. 4,293 orders per run
(126 rejected "would cross"), 54 of 2,718 markets voided.

| Variant | Run | Fills | Settlement c/sh | 10 s markout c/sh | P&L 4 days |
|---|---|---|---|---|---|
| ttl 2 s, 55 ms | `2026-11-30T1453-64358f` | 172 | +10.1 [+2.2, +18.3] | +9.7 [+7.0, +12.2] | +$111 |
| ttl 10 s, 55 ms | `2026-11-30T1511-6fd468` | 344 | +3.2 [-2.6, +9.1] | +4.6 [+2.6, +6.7] | +$69 |
| ttl 2 s, 200 ms | `2026-11-30T1620-bf7d5a` | 146 | +8.2 [-0.3, +16.9] | +10.5 [+7.8, +13.2] | +$73 |

ttl 2 s at 55 ms by split and market:

| Slice | Fills | Settlement c/sh | 10 s markout c/sh | P&L |
|---|---|---|---|---|
| train (11-24, 11-27) | 67 | +9.3 [-5.2, +23.0] | +12.3 [+7.1, +17.6] | +$39.5 |
| validation (11-26, 11-29) | 105 | +10.6 [+0.3, +20.6] | +8.0 [+5.5, +10.5] | +$71.5 |
| BTC 5m | 128 | +10.2 [-0.2, +20.6] | +11.6 [+8.3, +14.8] | +$82 |
| BTC 15m | 11 | +31.5 | +8.4 [+2.1, +13.1] | +$23 |
| ETH 5m | 17 | +19.7 | +3.9 [-2.0, +9.4] | +$21 |
| ETH 15m | 16 | -13.6 | +2.2 [-2.8, +6.6] | -$15 |

The 10 s markout is positive on each of the four days at both latencies (55 ms: +12.5 / +6.5 / +12.1 / +8.9).

## Reading
- **Passes the pre-registered bar** (both metrics > 0 on train and validation, pooled CI excludes 0 for the markout at
  both latencies and for settlement at 55 ms, >= 100 fills). First idea to do so on validation days.
- **Where the fills come from** (inspected trade by trade on 11-27): within 0.2-2 s of the shock somebody still trades
  against it, e.g. buys Up at 0.92 after a down move or sells 292 Up from 0.84 to 0.77 after an up move. Median fill
  648 ms after our order, 90% within 1.5 s. That is the taker hold seen from the other side: orders decided before the
  shock are released after it and hit the best bid. It is strongest on BTC 5m, the market with the longest hold.
- Fills after the first 2 s add nothing (ttl 10 s doubles the fills and halves the per-share result).
- 145 ms more latency costs 15% of the fills, not the per-share edge.
- **Small**: about 43 fills a day, 6.4 shares each, $18-28 a day at 10 shares. The trades that fill us are often
  100-300 shares, so size may scale; untested.

## Caveats
- Four days, 172 fills, one of which (11-29) carries 60% of the P&L.
- The maker fill model has never been checked against real orders. A real bid inside the spread could be beaten by
  other makers doing the same, or the takers' orders may be routed differently than the trade feed suggests.
- Recorded timing is Singapore's; the 200 ms run stands in for Amsterdam (Binance 116 ms + order 55 ms).
- Settlement P&L is noisy (win rate 0.60 at an average price of 0.50); the markout carries the evidence.

## Next
- Paper run from Amsterdam (real feed timing) with ttl 2 s, BTC + ETH.
- A small real-order test with post-only orders (needs the mirror to place and cancel resting orders, and the user's OK).
- Size: rerun at 30 and 100 shares. Remaining validation days as they arrive, unchanged.

Variant count: 3 (all pre-registered).

## Size (2026-11-30, same four days, ttl 2 s, 55 ms; 2 more variants, 5 in total)
| Shares per order | Run | Fills | Shares filled | Settlement c/sh | 10 s markout c/sh | P&L 4 days |
|---|---|---|---|---|---|---|
| 10 | `2026-11-30T1453-64358f` | 172 | 1,097 | +10.1 [+2.2, +18.3] | +9.7 [+7.0, +12.2] | +$111 ($28/day) |
| 30 | `2026-11-30T1706-d5256d` | 247 | 2,656 | +11.8 [+3.3, +20.1] | +9.4 [+6.9, +11.9] | +$313 ($78/day) |
| 100 | `2026-11-30T1715-4fe640` | 342 | 5,716 | +10.9 [+0.6, +21.0] | +9.1 [+6.3, +11.9] | +$625 ($156/day) |

The per-share result does not fall with size; the filled quantity grows less than the order (5.2x the shares for 10x
the order). Validation days alone at 100 shares: markout +8.5 [+5.2, +11.6]. Same caveats: the simulator assumes
our larger bid changes nobody's behaviour.

Paper run from Amsterdam started 2026-11-30 16:55 UTC (`configs/paper/shock-maker.yaml`).
