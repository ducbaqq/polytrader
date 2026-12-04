# Other venues, first day of capture (2026-11-30 18:50 to 2026-12-01 08:15 UTC, 13.4 h)

Data: `scripts/capture/venues.py` on the paper droplet (Amsterdam receive times). Polymarket ladder books are polled
every 5 s, Kalshi books every 14 s, Kalshi market lists every 71 s, Deribit option summaries every 60 s; OKX, Bybit and
Coinbase tops are streamed. The window covers the evening of a train day and the first hours of a sealed day; nothing
here touches the Up/Down 5m/15m books, so no sealed Up/Down data was read. Scripts: scratch (`ladder_shock.py`,
`deribit_ladder.py`), not committed. One window, exploratory.

## 1. Taking the BTC ladders after a BTC shock (the "no hold" idea)
The daily "Bitcoin above K" ladder has no taker hold (24 ms, `ladder_probe.py`) and a 0.01 fee, so a taker could act
on a Binance move there if the book lags. Shock: OKX BTC perpetual moves more than k x its 15-minute 1 s volatility
in 1 s (30 s between shocks). Trade: buy the favoured side at the first book snapshot after the shock (0-5 s later),
strikes with a mid in 0.15-0.85 and a spread of 6c or less; markout = side mid later, minus price paid and fee.

| Ladder | k | shocks | (shock, strike) pairs | spread | mid already moved at the first snapshot | markout 10 s | 60 s (se) | 300 s |
|---|---|---|---|---|---|---|---|---|
| daily | 4 | 435 | 756 | 1.1c | +0.3c | -0.7c | -0.6c (0.1) | -0.5c |
| daily | 7 | 97 | 179 | 1.2c | +0.8c | -0.5c | -0.5c (0.1) | -0.7c |
| daily | 10 | 34 | 68 | 1.3c | +1.2c | -0.5c | -0.4c (0.2) | -0.6c |
| hourly | 4 | 191 | 259 | 11.6c | +3.8c | -5.8c | -5.6c (1.1) | -5.1c |

- **Daily ladder: no lag.** The mid has already made its whole move in snapshots taken less than 1 s after the shock
  (+1.1c of +1.2c at k = 10), and the taker loses half the spread plus the fee at every horizon and every delay bucket.
  About $1M a day trades there, 1c wide, 300 shares on the touch: it is quoted by fast makers.
- **Hourly ladder: nothing to take or to make.** 12c spreads, 6 shares on the touch, about $1,000 traded per hourly
  event (Gamma volume). Quoting it around Kalshi's price would earn cents.
- Verdict: abandoned. The missing taker hold on the daily ladder is not an opening; its makers reprice within a second.

## 2. Daily ladder against Deribit options
Fair = N(d2) with OKX spot and Deribit implied volatility at the nearest strike, total variance interpolated to the
ladder's 17:00 UTC resolution; 7 markets, 2,268 one-minute observations with a spread of 3c or less.
- Fair minus Polymarket mid: mean -2.0c (the simple model is biased: no skew term, perpetual instead of Binance spot),
  sd 1.2c overall, 0.6-1.1c within a market.
- After removing each market's mean, the gap predicts the next 5 minutes of the Polymarket mid with slope +0.43
  (correlation 0.18); when the gap exceeds 2c (54 observations) the mid moves +0.8c toward the model in 5 minutes and
  +1.2c in 30 minutes. A taker pays about 0.55c of half spread plus 0.25c fee: break-even. Too few independent
  observations (13 h, 7 markets) to call it an edge or to reject it.
- Verdict: not an edge at this precision. Worth a second look only with a proper digital price (skew) and several
  days; low priority.

## 3. Not tested, and why
- Kalshi 15m against Polymarket 15m as a signal: Kalshi is polled every 14-71 s, Binance arrives in milliseconds, so
  Kalshi cannot lead anything we could act on. As an arbitrage it needs a Kalshi account (the user's legal question)
  and the two venues settle on different indices.
- Coinbase/OKX/Bybit as a faster signal than Binance: needs Binance on the same clock; the recorder's Binance stream is
  stamped in Singapore, this capture in Amsterdam. Would need Binance added to this capture.
- 1h Up/Down against the hourly ladder: different settlement sources and a ladder that trades $1,000 an hour.

## Kalshi against Polymarket, BTC 15-minute Up/Down (2026-12-04)

Data: Kalshi order books of `KXBTC15M` (polled every 14 s) and its market list (every 71 s) from the venues capture;
Polymarket `pm_best_bid_ask` on train days 11-30 (from 18:00 UTC) and 12-03; Kalshi results from its public settled
markets API. Scratch scripts only (not committed).

- **The two venues settle the same way 99.1% of the time**: 6 of 632 windows disagree (11-24 to 12-03, non-sealed
  days). Kalshi's strike (60 s BRTI average) is $2.8 from Polymarket's (Chainlink) at the median, $7.6 at p90, against
  a median 15-minute move of $114.
- **Kalshi's market-list prices are about 25 s old.** Their mid matches Polymarket's mid of 20-30 s earlier best.
  Compared at the same instant they show a 5.6c average gap and a "locked" profit in 60% of snapshots: an artifact.
  Use the order book endpoint only.
- **With the order book the two mids are in step** (best match at 0 to 1 s) and 2.0c apart on average. Kalshi's
  spread is 0.8c, Polymarket's 1.1c.
- **Gaps that survive both taker fees** (Kalshi 0.07 p(1-p) assumed, Polymarket 0.05 p(1-p)): above 0 in 14.5% of
  6,466 snapshots (mean 0.9c), above 2c in 1.6% (48 of 110 windows, mean 4.9c), above 5c in 0.5%. They cluster in
  the last minute (17.8% of snapshots there) and sit in single 14 s snapshots, i.e. moments when one venue has moved
  first.
- **Paper outcome of buying the pair at the first gap above 2c per window:** 44 windows, quoted 3.9c, realised
  +6.1c a pair (one window paid on both legs, none on neither): luck is in that number, the quoted 3.9c is the fair
  read.
- **Not capturable today:** both legs are taker orders at the moment of a price move, and Polymarket holds takers
  0.5-2.3 s then. Whether Kalshi holds orders, its real fees on these markets and its minimum size are unknown
  (needs an account; the demo environment first). Re-check after NEX (2026-12-14, unconfirmed).
- Kalshi reports a median `volume_fp` of 4.5 million per BTC 15m window (unit not verified).
