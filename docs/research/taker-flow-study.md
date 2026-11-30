# Who loses? Taker results by wallet and by price paid (2026-11-30)

Data: `pm_api_trades` (Data API trades with wallet; 99.7% of rows are the taker's side), 5m + 15m markets, all 8
coins, 2026-11-24, 11-26, 11-27, 11-29: 2.64M trades, 16,076 wallets, about $8-9M a day. Result = settlement value
minus price paid, before the taker fee. Our copy of this feed arrives 5-12 minutes after the trade (polling).

## 1. Losers persist, winners do not
Wallets with >= 200 trades on 11-24 + 11-27 (1,150 wallets, 65% of volume), ranked by ROI there, measured on 11-26 + 11-29:

| Group | Wallets | Ranking days | Other days |
|---|---|---|---|
| worst 10% | 115 | -13.6% on $484k | **-3.6% on $324k** (33% of wallets positive) |
| worst 25% | 288 | -6.7% on $2.03M | **-2.5% on $1.38M, -$35.0k** (38% positive) |
| middle 20% | 230 | +0.2% | +0.8% on $2.58M |
| best 10% | 115 | +14.6% on $489k | -0.6% on $465k |

Everyone else as a taker: -0.20% on $15.4M. The worst quarter is 8% of taker volume and more than half of all taker
losses, $17.5k a day. It is BTC (84% of their volume), 5m (-2.1%) and 15m (-4.4%), worst in the first quarter of a
window (-6.6%) and the last tenth (-12%), and when buying below 0.10 (-51%) or at 0.50-0.90 (-3.7%). The largest
loser trades in bursts (median gap 1 s) of about 100 shares.
Not actionable from our feed (minutes late). It would need wallet addresses from the chain within seconds, and a way
to be the counterparty: open.

## 2. By price paid (taker buys, all wallets, market-clustered 95% CIs)
| Price paid | $ over 4 days | Edge c/sh | By day (11-24, 11-26, 11-27, 11-29) |
|---|---|---|---|
| <= 0.10 | $296k | -0.57 [-1.05, -0.02] | -0.89, -0.69, -0.33, -0.37 |
| 0.10-0.20 | $616k | +0.42 [-1.43, +2.38] | mixed |
| 0.20-0.40 | $2.78M | +1.43 [-0.40, +3.29] | -0.11, -0.23, +3.41, +2.99 |
| 0.60-0.80 | $6.02M | **-2.09 [-3.69, -0.35]** | -1.35, -1.49, -2.93, -2.77 |
| 0.80-0.90 | $3.64M | -0.47 [-2.26, +1.09] | mixed |

Buyers of 0.60-0.80 favourites overpay on all four days, most before the window starts (-5.1) and in its first 40%
(-2.8), on BTC (-2.5) and not on ETH (+0.9). The maker side of those trades earned that 2c.

## 3. Can a resting bid on the underdog collect it? No (simulator)
`underdog-maker` over the whole window (start 900 s, stop 30 s before the end, underdog mid 0.20-0.40, 5m + 15m, 8
coins, 55 ms, same four days; run `2026-11-30T1954-d28ef2`): 4,708 fills, settlement **-0.14 c/sh [-1.69, +1.45]**,
10 s markout -1.23 [-1.50, -0.96], -$41. By day +4.0 / -1.4 / +0.5 / -1.6. BTC +1.5 [-1.1, +4.4], ETH -2.6.
A bid joining the back of the queue is filled when the underdog is falling (average fill 0.327, win rate 0.325); the
2c in section 2 is earned by whoever is at the front when large buyers of the favourite arrive, not by the average
resting order. underdog-maker stays abandoned.

## 4. Also negative the same day
Market making on six smaller coins (SOL, XRP, BNB, DOGE, HYPE, ZEC 5m) with Amsterdam timing at 60 ms, session
2026-11-27 09:04-24:00: markout -0.19 [-0.86, +0.49] (mm-binance-pull, 811 fills) and -0.04 [-0.94, +0.87]
(mm-side-pull, 540 fills). Break-even, like BTC and ETH.

## 5. More slices and a counterparty match (same day)
Losers (ranked on 11-24 + 11-27) on 11-26 + 11-29: buying Up -4.8% ($622k) against buying Down +0.8% ($588k); by 4 h
block UTC +0.5 / -1.5 / -1.2 / -3.9 / -0.2 / -6.2%; trades above 20 shares -3 to -4%, smaller ones about +1%. In 5m
markets by seconds into the window: before the start +11.2%, 0-15 s -10.6%, 15-30 s -19.2%, 30-60 s -5.3%, later about
-1%. Everyone else: 15-30 s -5.2%, otherwise within +-1.5%.
Simulated maker fills matched to the taker flow of the same market and second (coarse: the Data API timestamp is in
seconds; 48-64% of fills matched): touch market making on BTC, 11-29, markout +0.5 to +1.2 c/sh in seconds with some
loser flow against -0.4 to -0.8 with none (4 runs, 370-770 against 475-900 fills); underdog-maker shows no difference.
About 1c, known only after the fill: not a rule.

## 6. Rules read 2026-11-30 (Gamma)
Hourly and daily "<coin> above K" ladders settle on Binance <coin>/USDT candle closes (1h candle; 1m candle at noon ET),
fee rate 0.01. The 1h Up/Down settles on the Chainlink 60 s TWAP against the price at the start. A 1h Up/Down leg
against a ladder leg is therefore not riskless. CLOB `seconds_delay` is 0 on all of them, including markets with a
measured 0.2 s hold: the flag does not tell whether a market has the taker hold.

## 7. Taker hold on the ladders (timing probes, 2026-11-30 21:24 UTC, `scripts/live/ladder_probe.py`)
15 unmatchable $1 probes each (round trip minus an API ping, first probe left out), none filled:

| Market | Hold, median (min-max) |
|---|---|
| BTC hourly ladder ("above 58,800 at 5PM ET") | 178 ms (143-229) |
| BTC daily ladder ("above 58k on December 1") | **24 ms (14-43): no hold** |
| control: BTC 4h Up/Down | 25 ms (10-39) |
| control: BTC 5m Up/Down | 433 ms (180-1,768), 7 probes |

The daily ladder (and 4h) can be taken without the hold, at the 0.01 fee rate. Whether its quotes lag Binance after a
shock is not known yet (the capture polls its books every 5 s since 2026-11-30 19:00 UTC).
