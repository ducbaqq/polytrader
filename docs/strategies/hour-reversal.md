# hour-reversal

**Family:** fair-value | **Status:** pre-registered 2026-12-08; mechanics run, then paper
**Current version:** 4a0d68e49d65 (`analysis/src/polydata/bt/strategies/hour_reversal.py`, config `analysis/configs/hour-reversal.yaml`) | **sim_version:** 3cf9aecfcf93

## Pre-registration (written before any simulator run)
**Hypothesis:** after a strong hour in a coin, the next 5 or 15 minute window usually drifts back a little and occasionally continues hard. A binary pays
for "usually"; a position on Binance earns the average, which is zero. The opening Polymarket book prices part of this, not all of it.

**Evidence before the rule was frozen (2026-12-08):**
- History: Binance 1-minute bars, 2023-11..2026-10, 315k synthetic 5m windows per coin (105k 15m). Target: window outcome minus the Up frequency of its
  start-state bin (50 bins of z0), demeaned per year. One logistic score from r60, r5 and the futures premium z-score, fitted on 2023-11..2025-10 and
  confirmed unchanged on 2025-11..2026-10. Residual Up frequency in the lowest / highest 10% of the score, confirm period: BTC −5.0 / +4.9 pts, ETH −5.3 / +5.3,
  SOL −3.8 / +3.2, XRP −3.9 / +3.7, DOGE −4.4 / +3.7; same sign every year 2023-2026. 15m windows by r60 decile: BTC +5.7 / −5.0, ETH +6.0 / −5.5.
- It is a median effect: forward return of the bottom / top r60 decile, mean against median, bp: ETH 15m +0.5 vs +4.1 / −0.2 vs −3.1. Top-minus-bottom mean
  return is under 2 bp at every horizon from 5 minutes to 4 hours, so there is nothing to trade on Binance.
- Book: train days 11-24, 11-27, 11-30, 12-03, Up mid 5 s after the start minus the history frequency for the same z0 (Chainlink price to beat and tick),
  demeaned. Low / high score groups, book tilt against history tilt, and the net gap (history − book − taker fee at 0.5 − half spread):

| Market | Low: book / history / net | High: book / history / net | Ask size (median) |
|---|---|---|---|
| BTC 5m | −2.30 (se 0.48) / −4.11 / +0.06 | +1.95 (0.61) / +3.70 / +0.01 | 340 / 285 |
| BTC 15m | −2.05 (0.69) / −5.47 / +1.67 | +1.85 (0.62) / +4.67 / +1.07 | 139 / 220 |
| ETH 5m | −2.59 (0.53) / −4.42 / +1.08 | +1.93 (0.56) / +4.55 / +1.87 | 50 / 47 |
| ETH 15m | −2.08 (0.65) / −6.04 / +3.21 | +2.31 (0.52) / +6.06 / +3.01 | 47 / 90 |

  SOL, XRP and DOGE fail on depth (under 30 shares at the ask) or on the gap; 1h markets fail on spread. Realised P&L on these four days says nothing
  (se about 3 pts; the buy-Up side lost 5-10c a share on falling days).

**Frozen rule:** markets ETH 5m, ETH 15m, BTC 15m (BTC 15m is judged on its own, never pooled with ETH). Score, weights and cut-offs are the class defaults
(10% / 90% of each timeframe's 2023-11..2026-10 score; premium z-score over 24 h, at least 700 minutes). 5 s after the window start, on every signal window:
buy the side against the hour (score below the low cut: Down; at or above the high cut: Up) with one limit order at that token's best ask, when its spread
is 2c or less; size min(50, shares shown at the ask); cancel what is left after 3 s; hold to settlement. No fair-value filter (it would select windows where our
Chainlink input is stale). Tables are never refitted during the test.

**Differences between the fitted score and the running one (known before the run):** the fit used Binance spot and futures 1-minute closes; the strategy
builds minutes from the Binance futures mid and uses the Chainlink tick at the minute close as spot. A backtest replays single days, so the simulator config
starts the premium z-score after 240 minutes; the paper config uses the frozen 700.

**What decides (in order):**
1. Net gap re-measured on every new day: history tilt − book tilt at the price the order obtained − fee. Continue only if it is 1 pt or more with se 0.5 or
   less on at least ETH after 12 or more days of paper plus new train days. Stop if it falls under 0.5 pt with se under 0.5.
2. Slippage and fill rate: ask seen at 5 s against the fill after 225 ms and the taker hold; fill rate 70% or more.
3. Sanity only: realised P&L clustered by hour within 2 SE of expectation, not carried by one side. Stop if it is under −1c a share after 500 bets and more
   than 2 SE below expectation.
No validation or sealed look before that decision. Real money is the user's decision.

**What a normal bad week looks like** (confirm year, r60 deciles at fair odds, summed per share): ETH 5m 56 bets a day, +2.55 a day, sd 3.67, worst day −8.1,
worst week −7.1, 23% losing days. BTC 15m 19 a day, +1.05, sd 2.12, worst day −6.0. ETH 15m 19 a day, +1.02, sd 2.18, worst day −7.4. After the book's share and
costs the daily Sharpe is near 0.2, so about 75 days of outcomes are needed for t = 2: outcomes cannot decide this test. At 50 shares the three markets together
have a daily sd of roughly $250 and a worst day near −$500 against an expected $40-60; a first real test would be 5-10 shares.

## Variants tried
Count: **1** (the frozen rule). Upstream selection: 5 coins x 3 timeframes screened for the net gap, 3 kept.

## Results
| Date | Run | Days | Result |
|---|---|---|---|
| 2026-12-08 | `2026-12-08T1217-618600`, mechanics only (premium warm-up 240 min), 225 ms + 250 ms hold | train 11-24, 11-27, 11-30, 12-03 | 306 signals (Down 128, Up 178), 26 skipped on spread or size, 280 orders, 254 fills; −$76.20 on 7,647 shares = −1.0c/share (t −0.2, noise). Fill rate and price: ETH 5m 69% of orders (66% of shares), fill 0.74c below the ask seen at 5 s; ETH 15m 75%, 0.30c below; BTC 15m 81%, 0.21c below. 88% taker, fill 475 ms after the decision. |

**What the mechanics run showed (2026-12-08).** The taker hold selects against the order. Mid of the bought token against its mid at 5 s: filled orders −0.45c
at 5.5 s, −1.22c at 10 s, −2.94c at 30 s; orders that did not fill +1.34c at 5.5 s, +2.28c at 7 s. Over all 306 signal windows the token is 0.83c cheaper at 15 s
(se 0.42) and 1.71c cheaper at 30 s: the book at 5 s may not be where it settles (four mostly falling days, so this can also be those days' trend). The frozen
rule is unchanged; the paper test's first statistic (net gap at the price obtained) measures exactly this.
