# fv-maker: the dead taker signals as short post-only bids

**Family:** fair-value | **Status:** abandoned | **Strategy code:** `fv-maker`

## Hypothesis
fv-taker, settlement-lock and the opening gap all saw the book away from a model fair value and could not take it
(taker hold, fees). shock-maker reached a similar mispricing with a 2 s post-only bid. The same entry may work for the
other signals: bid `min(ask - 1 tick, fair - margin)` when that is at or above the best bid, cancel after `ttl_ms`.
Against it: shock-maker's fills come from stale held takers right after a shock; a fair-value bid at a random moment
has no such counterparty, and the model's fair value was wrong often enough to sink fv-taker.

## Pre-registration (2026-11-30, before any run; train days 11-24 and 11-27 only; 55 ms; 10 shares; 5m + 15m)
1. **Whole window**: margin 0.03, ttl 2 s, more than 60 s left. BTC, ETH, SOL, XRP.
2. **Settlement minute**: 3-60 s left (fair value uses the observed part of the 60 s average), margin 0.01, ttl 2 s.
3. **Opening**: only the first 5 s of the window, both sides, margin 0.02, ttl 5 s (idea "quote both sides in the
   opening second"; the strike is the previous minute's average, so fair is not 0.50).
4. **BTC shock on the other coins** (`shock-maker`, BTC trigger, SOL XRP BNB DOGE HYPE ZEC): the alt version of
   btc-shock as a maker.
Metric: 10 s markout and settlement c/sh with market-clustered CIs. Worth a validation look only with a markout CI
above 0 on both train days and >= 100 fills.

## Results (2026-11-30, train days 11-24 and 11-27, BTC ETH SOL XRP, 5m + 15m, 55 ms; market-clustered 95% CIs)
| Variant | Run | Orders | Fills | 10 s markout c/sh | Settlement c/sh | P&L 2 days |
|---|---|---|---|---|---|---|
| 1 whole window, margin 3c | `2026-11-30T2103-46bc10` | 69,141 | 2,714 | -0.84 [-1.19, -0.44] | +0.82 [-1.42, +2.98] | +$136 |
| 2 settlement minute, margin 1c | `2026-11-30T2109-3b4066` | 6,314 | 1,200 | -0.82 [-1.93, +0.41] | **-2.63 [-4.73, -0.31]** | -$188 |
| 3 opening 5 s, both sides, margin 2c | `2026-11-30T2115-6f1832` | 3,368 | 627 | -1.48 [-2.25, -0.68] | -0.97 [-5.46, +3.55] | -$37 |
| 4 shock-maker, BTC trigger, 6 alts | `2026-11-30T2119-3e33a5` | 1,800 | 28 | -2.31 [-5.85, +1.02] | +0.58 | +$1 |

- None passes. A fair-value bid at an arbitrary moment is filled by flow that is right more often than the model:
  the price is against it 10 s later in every variant and on every coin (BTC about 0, SOL and XRP -1 to -3).
- The whole-window +$136 is the 15m markets' settlement luck (+4.3 [-0.0, +8.3]); the 5m markets are -0.4.
- In the settlement minute the model is confidently wrong: average fill 0.22, win rate 0.20 (ETH 0.16).
- The opening quote is negative too. Takers lose heavily in the first 30 s of 5m markets
  (docs/research/taker-flow-study.md), but a model-priced bid does not meet those takers: it is hit by the informed
  side.
- The BTC shock barely fills on the alts (28 fills in 1,800 orders): no stale flow there, as the own-coin trigger showed.

**Status: abandoned** (4 variants, train days only; no validation look spent). What made shock-maker work is the
moment (stale held takers right after a shock on BTC 5m), not the post-only entry by itself.
