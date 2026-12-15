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
Count: **1** traded (the frozen rule) plus **2 shadows** registered on 2026-12-08 after the mechanics run, before any paper day:
- later entry: the same net gap at the mids of 30 s and 60 s for all signal windows, no orders (60 s uses the z60 table; 30 s borrows the 60 s tilt, approximate);
- one maker arm: post-only bid one tick under the ask seen at 5 s, cancelled at 30 s, same size, pessimistic fill (only when the market trades through the price).

**A shadow can nominate, never pass.** If a shadow looks best after the 12 days, it becomes a new frozen rule and starts its own test period on days none of
this touched. Nobody promotes the best of three on the same data.

**Primary statistic, exact form:** fair at the fill time (base for z at the fill, spot = Chainlink moved by the Binance change since its last tick, plus the decile
tilt) minus fill price minus fee, averaged over all orders with unfilled orders as zero; also per fill. Fill rule: 70% or more per market at the decision, or that
market is out whatever its gap. Upstream selection: 5 coins x 3 timeframes screened for the net gap, 3 kept.

## Results
| Date | Run | Days | Result |
|---|---|---|---|
| 2026-12-08 | `2026-12-08T1217-618600`, mechanics only (premium warm-up 240 min), 225 ms + 250 ms hold | train 11-24, 11-27, 11-30, 12-03 | 306 signals (Down 128, Up 178), 26 skipped on spread or size, 280 orders, 254 fills; −$76.20 on 7,647 shares = −1.0c/share (t −0.2, noise). Fill rate and price: ETH 5m 69% of orders (66% of shares), fill 0.74c below the ask seen at 5 s; ETH 15m 75%, 0.30c below; BTC 15m 81%, 0.21c below. 88% taker, fill 475 ms after the decision. |

**What the mechanics run showed (2026-12-08).** The taker hold selects against the order. Mid of the bought token against its mid at 5 s: filled orders −0.45c
at 5.5 s, −1.22c at 10 s, −2.94c at 30 s; orders that did not fill +1.34c at 5.5 s, +2.28c at 7 s. Over all 306 signal windows the token is 0.83c cheaper at 15 s
(se 0.42) and 1.71c cheaper at 30 s: the book at 5 s may not be where it settles (four mostly falling days, so this can also be those days' trend). The frozen
rule is unchanged; the paper test's first statistic (net gap at the price obtained) measures exactly this.

**Is the effect spent after a minute? (2026-12-08, history and train days).** No. Residual tilt on the state at 60 s, confirm period: ETH 15m −4.9 / +4.5,
BTC 15m −4.3 / +4.3, ETH 5m −2.8 / +3.5 (from −5.2 / +5.3 at the start); same sign every year. The book at 60 s still prices about 40% of it: net gap at 60 s
ETH 15m +2.5 / +2.3, BTC 15m +1.1 / +2.0, ETH 5m +0.5 / +0.3. So a later entry is not better, and ETH 5m is about zero once the hold's selection (about 1c a
filled share) is counted. On the four train days Binance continued against the reversal in the first 25 s (−1.5 to −4.6 bp), which explains most of the 30 s
drift; with Binance held fixed about 1c is left (se 0.7 per market). Honest size if it holds: ETH 15m, about 19 bets a day at 40-50 shares and 1-2c, $5-15 a day.

**Paper run (from 2026-12-08, Amsterdam droplet, no real orders).** Configs `analysis/configs/paper/hour-reversal.yaml` (the traded rule) and
`hour-reversal-maker.yaml` (the maker shadow). The strategy file gained two things for this, neither changes the traded rule: `seed` (the daily script preloads
24 h of minute closes, Binance futures klines plus the local Chainlink capture, so the 24 h premium window is full at 00:30 UTC) and `maker`. The strategy
version therefore differs from the mechanics run's 4a0d68e49d65, and changes daily with the seed. Sealed days are skipped. FOMC 2026-12-09 19:00 UTC: no
exclusion, those windows are read separately.

**Tripwire for the first full paper day (registered 2026-12-08, before any paper result was read).** The live premium is the Binance futures mid minus a
Chainlink tick; the fit used Binance futures close minus Binance spot close. The z-score removes the level of that basis but not its minute-to-minute noise,
which can push more windows past the cut-offs. Check: the share of Down and Up signal windows per market against 10%. If either is outside 7-13% on ETH, the
live score is not the fitted score: switch the input to Binance spot (a definition fix, not tuning), note it here and restart the day count.

### Paper days so far (written 2026-12-10)

| Run | Hours | Signals | Orders | Fills | P&L | Note |
| - | - | - | - | - | - | - |
| taker 12-08 | 11.4 | 42 | 42 | 39 | +$79.5 | started 12:34 UTC |
| maker 12-08 | 11.4 | 42 | 42 | 42 | +$46.5 | started 12:34 UTC |
| taker 12-09 | 0 | - | - | - | - | **no run**: the 00:30 start was ignored because the 12-08 run was still writing results (ended 00:33) |
| maker 12-09 | 6.7 + 17.2 | 17 + 69 | 17 + 69 | 14 + 25 | -$4.0 + $9.1 | split at 06:48 UTC: an unattended upgrade restarted the service |

Fixes (PR #100): the timer also fires at 01:00 UTC; `needrestart` no longer restarts `polytrader-*` services. 12-10 is
sealed (no run), so the first clean full day is 12-11 and the day count for the taker arm starts there.

Signal shares (tripwire), over about 30 h with signals (each start has 1 to 2 h without any: r60 needs live minutes):
ETH 5m Down 14.2% / Up 8.5%, ETH 15m Down 13.1% / Up 7.4%, BTC 15m Down 13.1% / Up 6.6%. Total 21 to 23% against 20%
expected; the Down side is just above the 13% line, the Up side inside it. Read: not a definition error (that would
move the total, not skew one side; the skew fits two rising days) but not a pass either: no full day exists yet.
Re-check on 12-11, the rule unchanged.

40 to 48% of markets were voided, all for a Binance feed gap just over 1 s somewhere in the window (mostly 13-23 UTC).
The primary statistic uses orders and fair value at fill time and does not need the market's settlement, so voids do
not shrink its sample; the P&L column above excludes voided markets and is sanity only.

### Engine change on 2026-12-14 (written 2026-12-15)

Polymarket switched to its new engine (NEX) on 12-14, trading paused 06:03 to 07:55 UTC
(docs/research/nex-first-day.md). For this test:

- The taker hold is now a flat 183 ms (real probes), against 0.5 to 2 s before. The hold's selection cost (about 1c
  per filled share in the mechanics run) should fall and the fill rate rise; neither is measured yet.
- The public book feed is slower (p90 1.0 s behind its own timestamp, 0.3 s before), so the ask the rule reads at
  5 s is staler than it was.
- Trade prints arrive seconds late and one row per fill. The maker arm's simulated fills use them: treat its
  results from 12-14 08:00 UTC as suspect until the runner is checked on the new rows.

The rule and the tables stay frozen. The days before and after 12-14 08:00 UTC are read separately in the
re-measure; the decision rule applies to the NEX days on their own once there are 12 of them, and the earlier days
are reported beside them.

### Paper droplet out of memory (found 2026-12-15)

The two paper runs hold 1.3 GB each on the 4 GB droplet and swap heavily; the runner stalls for minutes
(docs/research/nex-first-day.md, "Second day": 52 min on 12-11, 2.7 h on 12-14, over 2 h on 12-15 by 15:16 UTC,
starting earlier each day). 12-11 voided 467 of 748 markets, 12-12 195 of 736, and the 12-14 run ended without a
results file. The void reason reads "bn gap", which the note of 12-10 took for Binance feed gaps; the stalls are
the likelier cause. Until this is fixed the test loses most of the busy hours (13-23 UTC), so the day count does
not advance on days with long stalls: count a day only if its stalls over 10 s total under 5 minutes.

Trade rows on NEX: `ts_ms` is exact engine time and sweeps print one row per fill; both make the maker arm's
simulated fills too few, not too many. Late rows void 11% of BTC 15m markets and under 1% on ETH.
