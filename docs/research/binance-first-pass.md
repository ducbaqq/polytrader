# Binance-only ideas and two cross-venue checks: first pass (2026-11-30)

Question: is there anything to trade on Binance alone, or between Polymarket flow and Binance? Cost wall first: a
futures round trip is about 10 bps with market orders (5 bps a side, plus ~1 bp slippage assumed here), BTC moves
3-5 bps a minute, so only effects worth 20+ bps over tens of minutes or longer can pay.

## Data
Binance public history (data.binance.vision), 2023-11 to 2026-10: 1-minute bars for 20 USDT pairs on spot and USDT-M
futures (BTC ETH SOL XRP BNB DOGE ADA LINK AVAX LTC BCH DOT TRX UNI AAVE SUI HYPE ZEC NEAR APT) and funding rates.
Local only (`data/binance_hist.noindex/`, 2.5 GB zips, 1.4 GB Parquet). Scripts: `analysis/scripts/bn_hist_build.py`
(zips to Parquet), `analysis/scripts/bn_hist_study.py DIR design|holdout`. HYPE is left out of the tests (listed 2025-05).
**Split, fixed before any number:** design 2023-11..2025-10, holdout 2025-11..2026-10. The rules below were written on
the design period and run once on the holdout, unchanged. Caveat: the coin list is today's large coins (survivorship),
which flatters anything that is long winners.

## Results
| Idea | Rule | Design (24 mo) | Holdout (12 mo) | Verdict |
|---|---|---|---|---|
| Funding carry | long spot, short perp, always on, BTC+ETH | +9.8%/yr | +3.0%/yr | real but small, needs capital; all-coin average 7.6% then -0.0% |
| Trend, per coin | sign of the past N-day return, 2% daily vol target per coin, 19 coins, 6 bps per turnover | Sharpe 0.25 / 0.29 / 0.56 / 0.45 for N = 3 / 7 / 14 / 28 | -0.31 / 0.67 / 0.80 / 0.53 | 7-28 d positive in both periods, modest (Sharpe 0.5-0.8); buy and hold was +81%/yr then -18%/yr |
| Trend, cross-section | long top 5, short bottom 5 by N-day return, weekly | Sharpe 0.80 (7 d), 0.73 (28 d) | 0.52, -0.55 | not stable |
| Pairs | hourly log-ratio z-score (7 d), enter 2, exit 0, stop 4, 24 bps a round trip, all 171 pairs | mean -71%, 25% of pairs positive | mean -48%; design's top 10 pairs: -16%, Sharpe -0.15 | dead: ratios trend, they do not revert |

The conditional funding rule (hold only while trailing funding is high) cut the yield in design (+4.4%/yr after
switching costs) and its holdout numbers are not valid (a bug with coins on 4 h funding); not pursued.

## Two event studies on our own recordings (train days 2026-11-24 and 11-27)
- **After large liquidations** (top 10% and top 1% of liquidation seconds, BTC/ETH/SOL futures): the next 10 s to 15 min
  move in the direction of the liquidation flow is about +-1 bp with standard errors of 1-20 bps. Nothing near 10 bps.
- **Does Polymarket flow lead Binance?** Signed Polymarket taker flow per second (buy Up / sell Down = up) against the
  next 1-120 s Binance return, best-case timing (Polymarket exchange time): correlation 0.004-0.010, and after the
  top 10% of flow seconds Binance moves 0.01-0.4 bps. No. Polymarket follows Binance.

## Reading
Nothing here beats fees at short horizons. The only survivor is slow trend following on daily bars: a known effect,
positive on the held-out year, Sharpe around 0.5-0.8 before any real-world frictions beyond 6 bps. It is a
weeks-to-months strategy, needs a funded futures account and a year-plus to judge live. Not a quick edge.
