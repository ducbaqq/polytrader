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

## Extensions, pre-registered 2026-11-30 (before any run)
Both look for more of the same fills (takers released from the hold after a fast move). **Train days only** (11-24,
11-27; 11-30 when complete). The validation days 11-26 and 11-29 are not used: a variant that looks good here gets one
look on the next unseen validation day (12-02). ttl 2 s, 55 ms, 10 shares, 5m + 15m, same metrics as above.
1. **Smaller shocks on BTC**: `k` 2.5, 3 and 5 against the frozen 4 (BTC only, BTC trigger). Expectation: more fills,
   smaller per-share edge; the question is where the 10 s markout stops covering a c or two of model error.
2. **Own-coin trigger**: every coin is triggered by its own Binance shock (`trigger: own`, `signal: own`, k 4), all 8
   coins. Expectation: weaker than BTC 5m because the alts' hold is about 0.2 s (BTC 5m 0.6 s and more).

### Extension results (2026-11-30, train days 11-24 and 11-27 only; 4 variants, 9 in total)
| Variant | Run | Orders | Fills | Settlement c/sh | 10 s markout c/sh | P&L 2 days |
|---|---|---|---|---|---|---|
| BTC, k 2.5 | `2026-11-30T1741-25f1f4` | 1,810 | 80 | +12.1 [+1.9, +22.2] | +8.0 [+5.1, +11.0] | +$57 |
| BTC, k 3 | `2026-11-30T1743-e144a1` | 1,525 | 62 | +8.8 [-6.8, +26.2] | +6.8 [+3.8, +10.1] | +$34 |
| BTC, k 5 | `2026-11-30T1746-0462cf` | 615 | 45 | +2.0 [-17.3, +22.6] | +11.8 [+5.4, +17.6] | +$5 |
| own-coin trigger, 8 coins, k 4 | `2026-11-30T1738-046e34` | 3,485 | 78 | +6.5 [-6.1, +18.2] | +9.9 [+5.3, +14.9] | +$33 |

- **Smaller shocks add little**: three times the orders of k 5 for under twice the fills, at a somewhat lower markout
  (the 30 s decluster and the 2 s window cap the count). Nothing here argues for moving k off 4.
- **The edge is BTC 5m.** With each coin on its own shock, BTC 5m has 50 of the 78 fills at +15.6 c/sh [+9.7, +21.6];
  the 25 fills on the other seven coins have a markout around zero (SOL 5m -1.1, SOL 15m -4.9, ETH +3 to +6 on 7 fills).
  That fits the mechanism: BTC 5m is the market with the long hold.
- Decision: keep the frozen rule (k 4, BTC trigger). No variant goes to the validation look.

## Slower shocks, pre-registered 2026-11-30 (before any run; train days 11-24 and 11-27 only)
The frozen trigger is a 1 s move. Does a move of the same size in sigma terms over 3 s or 10 s leave the same stale
flow (`window_ms` 3000 and 10000, threshold k x sig15 x sqrt(seconds), k 4, BTC only, ttl 2 s, 55 ms)? Expectation:
weaker, since slower moves give takers time to reprice. Counted as 2 more variants (11 in total).

## Early exit, pre-registered 2026-11-30 (before any run; train days 11-24 and 11-27 only)
Holding to settlement turns a +10c edge into a bet with a standard deviation near 50c a share. Selling with resting
orders after the fill should keep the edge that the 10 s markout shows and drop most of the variance. Variants:
`exit_ms` 10000 and 60000 (post-only SELL one tick above the best bid, re-placed every 2 s up to 5 times, the rest
held), BTC only, k 4, ttl 2 s, 55 ms. Metric: P&L per market with its spread across markets (mean, standard deviation,
t), against the same run without exit. 2 more variants (13 in total).

## Liquidation trigger and the model filter (2026-11-30, train days)
Event study without the simulator (`a 2 s bid one tick under the ask of the favoured BTC 5m/15m token, arriving 135 ms
after the event, filled by any trade through it`), scratch script:
| Event | Events | Fills | 10 s markout c/sh |
|---|---|---|---|
| 4-sigma 1 s BTC shock (method check) | 1,437 | 458 | +6.8 [+5.6, +8.1] (5m +9.6) |
| liquidations >= $60k / $200k / $500k in a second, no shock within 5 s | 120 / 53 / 16 | 76 / 30 / 13 | +0.0 / -0.3 / +1.1, CIs span 0 |
| random times, random side | 400 | 300 | -0.1 [-1.1, +0.8] |

Liquidations by themselves leave no stale flow. The shock does, even with no fair-value condition at all (the study
has no margin rule and 7x the simulator's fills), so one more pre-registered variant: `margin: -0.5` (always bid one
tick under the ask after a shock), BTC, train days. 14 variants in total.

## Results of the 2026-11-30 variants (BTC only, train days 11-24 and 11-27, ttl 2 s, 55 ms)
| Variant | Run | Orders | Buys | Entry markout c/sh | P&L 2 days | Per market: mean, sd, t (n) |
|---|---|---|---|---|---|---|
| base (1 s shock, hold) | `2026-11-30T2139-c7539f` | 1,031 | 53 | +15.0 | +$31.1 | +0.78, 4.78, 1.03 (40) |
| 3 s shock | `2026-11-30T2141-62ce7a` | 470 | 43 | +9.1 | +$0.2 | +0.01, 4.35, 0.01 (30) |
| 10 s shock | `2026-11-30T2144-7a4bb1` | 215 | 21 | +8.1 | -$20.2 | -1.44, 4.85, -1.11 (14) |
| exit from 10 s | `2026-11-30T2147-8cb489` | 1,138 | 53 | +15.0 | **+$38.8** | **+0.97, 2.86, 2.15** (40); 54% of the shares sold |
| exit from 60 s | `2026-11-30T2149-f9a413` | 1,126 | 53 | +15.0 | +$32.9 | +0.82, 3.60, 1.44 (40); 44% sold |
| no model filter (`margin -0.5`) | see `shockmargin` run of 2026-11-30 | 1,586 | 76 | +11.6 [+7.0, +15.9] | +$53.7 | +0.98, 4.72, 1.53 (55) |

- **Slower shocks add nothing**: fewer events, a smaller markout, no settlement profit. The 1 s trigger stays.
- **Selling from 10 s after the fill** keeps the profit (+$38.8 against +$31.1) and cuts the per-market standard
  deviation from 4.78 to 2.86, although only about half the shares find a buyer in 10 s of resting offers. The t value
  doubles. Candidate for the real-order version, where the account is small.
- **Without the fair-value condition**: 43% more fills at a lower markout, more profit. Candidate.
- Both candidates are train-day results on 40-55 markets. The frozen rule is unchanged; each gets one look on the
  next unseen validation day (12-02) before anything depends on it.

## 2026-12-01: paper day, third train day, real-order test built
**Paper (Amsterdam, 2026-11-30 16:55-24:00 UTC, frozen rule, BTC + ETH)**: 330 orders, 17 fills in 13 markets,
replay parity passed. All fills: 10 s markout **+9.9c** a share, settlement +8.7c, +$10.26. The run's own P&L line
says -$3.64 because 40 of 224 markets were voided for 1-3.5 s Binance gaps on the droplet and four of the winning
fills (+$13.9) sat in them; a real order would have kept them. BTC 5m: 12 fills, +9.6c. Two outcome mismatches
(paper Chainlink settlement against Gamma), neither in a traded market.

**Third train day (2026-11-30, the first day built from the PolyBolt Chainlink export; 13:48-14:02 has no ticks)**:
no parameter was chosen on it.

| Variant (ttl 2 s, 55 ms) | Run | Orders | Buys | Entry markout c/sh | Settlement c/sh | P&L | Per market: mean, sd, t (n) |
|---|---|---|---|---|---|---|---|
| frozen rule, BTC + ETH | `2026-12-01T0844-9fe36c` | 1,098 | 57 | +10.6 | +5.2 | +$18.6 | +0.50, 4.39, 0.70 (37) |
| BTC base | `2026-12-01T0843-ea7e6e` | 629 | 53 | +12.1 | +7.5 | +$23.8 | +0.72, 4.17, 0.99 (33) |
| BTC, exit from 10 s | `2026-12-01T0843-293322` | 752 | 53 | +12.1 | n/a | **+$29.2** | **+0.88, 3.00, 1.69** (33); 52% of the shares sold |
| BTC, no model filter | `2026-12-01T0843-e87a5f` | 977 | 80 | +9.6 | +3.3 | +$16.3 | +0.33, 4.13, 0.56 (50) |

- The frozen rule's markout holds on a fifth day (+10.6c; BTC 5m +11.7c on 47 fills; ETH 15m 4 fills, negative).
- The early exit repeats: more profit than holding and a per-market sd of 3.0 against 4.2. Over the three train days
  (BTC): hold +$55, exit +$68. It stays the candidate for the real version.
- The no-filter variant does not repeat as an improvement: more fills, lower markout, less profit than base on this day
  (three days: +$70 against +$55, all of the difference from 11-24/11-27). Weaker candidate.
- Paper against backtest on the same 7 hours: backtest (Singapore data) 18 fills in 14 markets, paper (Amsterdam, live)
  17 fills in 13 markets, 8 markets in common. Same rate and markout from two locations and two fill simulations
  fed by different receive times; which shock fills is noisy.
- Validation day 12-02 is still unseen: one look each for the frozen rule, the exit variant and the no-filter variant.

**Real-order test (built, not started; needs the user's OK)**: `scripts/live/mirror.py --maker` follows the paper run
`configs/paper/shock-maker-live.yaml` (frozen rule, BTC 5m/15m, strategy clock 150 ms behind wall time) and copies
each simulated post-only BUY as a real post-only BUY of 5 shares, cancelled 2 s after sending, held to settlement and
redeemed by the sweep. Stops: loss $15, at most $12 tied, 400 orders a day, orders older than 400 ms skipped, halt if
a cancel fails four times or after five order errors. The real order arrives about 200-250 ms after the Binance tick
(150 ms clock + 55 ms); the backtest at 200 ms latency kept the edge (+10.5c). Pass criterion written before the
start: after 100 real fills, mean 10 s markout above +4c a share and real fill rate at least half the paper run's.
Fail: markout at or below 0 after 100 fills, or the loss stop. Dry run since 2026-12-01 08:27 UTC.

## 2026-12-01: real orders arrive seconds late after a shock; the edge does not survive that (status: failing)
Real test started 08:58 UTC with the user's go (5 shares, limits as above). First 11 real orders: **0 fills**; the paper
run it copies had 2 fills among those 11.
- Our side is fast: signing 6-13 ms (token settings pre-loaded), order seen 5-10 ms after the paper run publishes it,
  sent about 0.3 s after the Binance move. Polymarket's answer to the post-only order then took 66 ms to 5.2 s:
  1 under 150 ms, 4 between 0.15 and 1 s, 1 between 1 and 3 s, **5 over 3 s** (three of them 3.38-3.40 s). Status at
  acceptance `live`: these orders are not in the documented taker delay (docs: only marketable orders are held); the
  engine is behind. Polymarket's own figure for the current CLOB is p99 order placement 1.55 s.
- One traced event (09:41:47 UTC, session feed): Binance drops at +0 s; the Down book shows no change and no trade
  until +3.3 s; first trades at +2.5 s are buyers of Down at the ask; our bid at 0.53, sent at +0.3 s, is acknowledged
  at +5.5 s with the best bid at 0.67.
- Both paper-filled orders: the paper fill is 0.3 s and 1.2 s after placing, the real order was acknowledged 3.4 s
  after sending. The trade the simulator matched us with printed before we were on the book.
- History, 2026-11-30, 327 shock orders in BTC 5m: sell prints at or below our bid within 2 s in 19% of them, at a
  median of 0.46 s after our decision, 82% of them before the favoured token's bid first rises (median 0.67 s; 4 ticks
  or more at 1.3 s). The simulator's fills sit in the window where the real engine has not yet processed our order.
- Backtest with the order delay we measure instead of 55 ms (BTC, train days 11-24, 11-27, 11-30, ttl 2 s; three more
  variants, 18 in total):

| Order latency | Run | Buys (3 days) | Entry markout c/sh | Settlement c/sh | P&L | t per market (n) |
|---|---|---|---|---|---|---|
| 55 ms (as registered) | earlier runs | 106 | +12 to +15 | +7.5 (11-30) | +$55 | about 1.0 per pair of days |
| 1,000 ms | `2026-12-01T1009-dc033d` | 22 | +8.5 | -9.8 | -$15.9 | -0.75 (17) |
| 2,000 ms | `2026-12-01T1009-73adad` | 26 | -5.9 | -11.2 | -$20.3 | -1.27 (18) |
| 3,500 ms | `2026-12-01T1009-9b6f04` | 21 | +1.1 | +4.2 | +$6.3 | 0.40 (16) |

**Reading**: the +10c markout exists only for an order that is on the book within a few hundred milliseconds of the
shock. The earlier latency checks stopped at 200 ms because 55 ms was the measured post-only round trip, measured in
calm minutes; after a shock it is seconds, the same mistake as the 250 ms taker hold. At 1-3.5 s the fills fall by 80%
and the rest lose or break even. The paper runner inherits the assumption (`order_latency_ms: 55`), so its +9.9c is
not independent evidence. The exit and no-filter candidates rest on the same fills: no validation look is spent on
them. The real test keeps running to about 40 orders for the latency distribution (loss stop $15), then stops.

**Open for the simulator**: resting-order latency must depend on the state of the market (seconds after a shock).
Until it does, every result that needs a resting order to arrive within a second of a move is suspect; calm-time
quoting results (mm-*, endgame, underdog, fv-maker) are not affected by this.

**Real test closed (2026-12-01 08:58-10:54 UTC)**: 41 real orders, **1 fill**, +$1.60 (the one fill won), 10 orders
skipped as under $1, 1 rejected as crossing, no errors, nothing left open. Polymarket's answer to the post-only order:
p10 160 ms, p25 449 ms, **median 729 ms**, p75 2.2 s, p90 3.4 s, max 5.2 s (4 under 150 ms, 19 between 0.15 and 1 s,
10 between 1 and 3 s, 8 over 3 s); all `live` at acceptance. The paper run filled 8 of the same 41 orders. The single
real fill is the only one of those 8 whose real order was acknowledged (544 ms) before the paper fill's trade
(945 ms after placing); in the other 7 the acknowledgement (1.0-4.2 s) came after it (0.3-1.4 s). The simulator's
fills are right about which trades happen and wrong about our order being there in time. Mirror stopped; the paper
timers `shock-maker` and `shock-maker-live` are disabled. Status: **abandoned on the current engine**; re-test on NEX.
Order log: `data/live_test.noindex/shock_maker_live_orders.jsonl` (local).

**Measured-latency re-run (2026-12-01, `latency_model: measured`, BTC, train 11-24/11-27/11-30, 1665 orders each;
10 variants of the latency setting, rule frozen)**: each order's delay drawn from the 41 real acknowledgement times,
each cancel's from the 40 real cancel times (docs/BACKTESTER.md "Measured latency"). Against 106 buys and +$55 at
55 ms:

| Delay | Fills | P&L, 3 days |
|---|---|---|
| random draw, seeds 0-4 | 32 / 46 / 34 / 33 / 31 | +$14.4 / +$14.3 / -$2.5 / -$12.9 / -$19.1 (mean -$1.2) |
| every order at p10 (140 ms) | 77 | +$21.2 |
| p25 (300 ms) | 44 | -$19.7 |
| p50 (747 ms) | 28 | -$5.4 |
| p75 (2176 ms) | 17 | -$32.0 |
| p90 (3407 ms) | 7 | +$10.5 |

No edge at the real delays: the mean over seeds is zero and the sign flips between seeds and between quantiles.
Even 300 ms loses. The model is still kind: it keeps a third of the 55 ms fills, the real test kept 1 of 8.
What caused the delay (from the 41 orders' own timings): paper decision to mirror 172 ms (150 ms of it the paper
clock's hold-back), signing 11 ms, send to acknowledgement median 747 ms; at most two orders in flight (7 of 41 had
another one open), 41 orders in two hours, no rate-limit or error responses. So the engine, not our burst or signing.
**Verdict unchanged: abandoned on the current engine.** Only a path that lands under ~150 ms after a shock would bring
it back, and that is the engine's queue, not ours; re-test on NEX.

**NEX sandbox (2026-12-02)**: access granted; 200 post-only orders from the Amsterdam droplet were accepted in
15.1 ms median (p90 16.5 ms, max 50 ms), cancels 14.5 ms; about 1 ms above the bare network round trip
(scripts/live/README.md, "NEX sandbox probe"). Calm and on an empty test market only: the sandbox has no crypto
markets, so the delay after a shock (the number this strategy depends on) cannot be measured until NEX carries real
traffic. Re-test here when it is live.

**Recorder location and the 225 ms run (2026-12-07, 1 variant, rule frozen)**: the same recorder build ran in
Amsterdam beside the Singapore recorder for 10 minutes (docs/RECORDER.md, "Recorder location"). Singapore receives
Binance 86 ms earlier and Polymarket 117 ms later than Amsterdam, so a backtest on recorder data shows the Binance
signal 203 ms early against the Polymarket book. An Amsterdam trader with a 15 ms order path (NEX sandbox) therefore
corresponds to `order_latency_ms` of about 225, not 55. BTC, train 11-24/11-27/11-30, `order_latency_ms=225`:
1665 orders, 68 fills, **+$2.62** over 3 days (55 ms: +$55; 140 ms: +$21.2; 300 ms: -$19.7). Break-even: the 55 and
140 ms results were not reachable from Amsterdam on any engine. NEX alone does not bring this strategy back; it
would need a location nearer both feeds or a trigger that does not depend on being first after a Binance move.

**NEX is live (measured 2026-12-15, docs/research/nex-first-day.md)**: since 2026-12-14 08:00 UTC the book no longer
stalls after a shock. In Polymarket's own timestamps the BTC 5m mid is half-way through its move a median 57 ms after
the Binance tick reaches Singapore (1.0-1.4 s on the old engine; BTC 15m 96 ms against 0.5 s), and Amsterdam sees
that tick 86 ms later. Nothing is left for an order sent from Amsterdam after the move, resting or taking (the taker
hold is now a flat 183 ms). No simulator run: the fitted delays belong to the old engine. Status: **abandoned**; the
re-test on NEX is answered by the book's speed.
