# Market Data Recorder

Records everything we can get about Polymarket's recurring crypto **Up/Down** markets and the
underlying coins on Binance, so strategies can be researched and backtested on our own data.

Code: `src/recorder/` · Verification: `scripts/recorder/verify.py` · Runs on the droplet as the
`polytrader-recorder` systemd service.

## What is recorded

| Source | Coverage |
|---|---|
| Polymarket CLOB WebSocket | 37 series: BTC, ETH, SOL, XRP, DOGE, BNB, HYPE, ZEC × 5m / 15m / hourly / 4h / daily (not every coin has every timeframe). Each market from 2 windows (min 10 min) before it opens until 3 min after it closes. |
| Polymarket Gamma API | Full market/event metadata at discovery and at resolution |
| Polymarket Data API v2 | Every trade of every resolved market, **with trader wallet** |
| Polymarket RTDS | Chainlink prices (the resolution source) and Polymarket's Binance relay, ~1/s per coin |
| Binance spot | Every trade, every top-of-book change, 100 ms depth diffs; 1000-level snapshot each minute |
| Binance USDⓈ-M perps | Every agg trade, every top-of-book change, 100 ms depth diffs, mark/index/funding each second, all-market liquidations; 1000-level snapshot each minute; open interest each minute; long/short + taker ratios every 5 min |

## Files

`/opt/polytrader/data/raw/YYYY-MM-DD/HH/<stream>.<fileStartMs>.<tsv|jsonl>.zst`

- One file per stream per **5 minutes** (UTC), named by slot start (since 2026-11-24 10:36; earlier
  files are named by the time they were opened). A file only becomes readable once closed. Files
  are pre-started at a random moment in the last minute of the previous slot and closed 2–22 s
  after their slot ends, so streams don't all rotate at the same instant.
- zstd level 9. TSV files have a header row; every row starts with `recv_ms` (our receive time,
  ms since epoch, clock synced with chrony). JSONL rows are `{"recv_ms": ..., "d": <payload>}`.
- For analysis use `polydata` ([analysis/README.md](../analysis/README.md)), which syncs these files,
  converts them to Parquet and exposes them as DuckDB views. Raw files can also be read directly:
  `SELECT * FROM read_csv('raw/2026-11-23/*/bn_fut_bbo.*.tsv.zst', delim='\t', header=true)`

### Polymarket

`asset` = `<market slug>|U` (Up token) or `|D` (Down token). Slugs end with the window start in
Unix seconds, e.g. `btc-updown-5m-1795452900` (5m, 15m, 1h, 4h, 1d).

| Stream | Columns / content |
|---|---|
| `pm_book` | ts_ms, asset, bids, asks (`price:size\|price:size…`), hash — full book snapshot (on subscribe and after trades) |
| `pm_price_change` | ts_ms, asset, side, price, size, best_bid, best_ask — every level change (size = new total at that price, 0 = removed) |
| `pm_best_bid_ask` | ts_ms, asset, best_bid, best_ask, spread |
| `pm_trade` | ts_ms, asset, side, price, size, fee_rate_bps, tx_hash |
| `pm_market_meta` | Gamma event JSON at discovery (token ids, fees, tick size, config) |
| `pm_resolution` | Gamma event JSON at resolution + outcome |
| `pm_api_trades` | Data API v2 trades incl. `proxy_wallet`, pseudonym, tx hash |
| `pm_new_market` | Every `new_market` broadcast (all of Polymarket, not just our series) |
| `pm_other` | Anything else, e.g. `tick_size_change`, `market_resolved` |
| `rtds_price` | topic (`crypto_prices_chainlink` / `crypto_prices`), symbol, ts_ms, value, full_accuracy_value, server_ts_ms, conn (`a`/`b`; added 2026-11-24 — two redundant connections, deduplicated by timestamp; read with `union_by_name=true`) |

### Binance

| Stream | Columns |
|---|---|
| `bn_spot_trade` | sym, event_ms, trade_ms, trade_id, price, qty, buyer_is_maker |
| `bn_spot_bbo` | sym, update_id, bid, bid_qty, ask, ask_qty |
| `bn_spot_depth` | sym, event_ms, first_update_id, last_update_id, bids, asks |
| `bn_fut_trade` | sym, event_ms, trade_ms, agg_id, first_id, last_id, price, qty, buyer_is_maker |
| `bn_fut_bbo` | sym, update_id, event_ms, txn_ms, bid, bid_qty, ask, ask_qty |
| `bn_fut_depth` | sym, event_ms, txn_ms, first_update_id, last_update_id, prev_update_id, bids, asks |
| `bn_fut_mark` | sym, event_ms, mark_price, index_price, est_settle_price, funding_rate, next_funding_ms |
| `bn_fut_liquidation` | sym, event_ms, trade_ms, side, order_type, tif, qty, price, avg_price, status, last_filled_qty, filled_qty (all symbols) |
| `bn_depth_snapshot` | JSON: market, sym, lastUpdateId, 1000 bids/asks — rebuild books from snapshot + depth diffs |
| `bn_fut_stats` | JSON: open interest, long/short account & position ratios, taker buy/sell ratio, OI history |

## Archive (DigitalOcean Spaces)

`scripts/recorder/archive.sh`, run hourly at :07 by `polytrader-archive.timer` (as `polytrader`):

- Uploads every closed data file (older than 15 min) to `spaces:polytrader-recorder-sgp1/raw/...`
  (same layout as local; rclone verifies each upload's MD5).
- Day folders older than 3 days (`ARCHIVE_KEEP_DAYS`) are deleted locally **only after** `rclone
  check` confirms the bucket copy is identical.
- Once a day exports `rec_markets`, `rec_events`, `rec_stats` as CSV to `catalog/YYYY-MM-DD/`.
- Logs `archive_ok` / `archive_check_failed` / `archive_error` to `rec_events`.
- `ARCHIVE_PREFIX` (optional, e.g. `ams3/`) puts `raw/` and `catalog/` under that prefix (second recorder).
- Bucket is private (anonymous access returns 403). Credentials: `SPACES_*` in `/opt/polytrader/.env`.

## Postgres tables (catalog and health, not tick data)

- `rec_markets` — one row per market: series, coin, token ids, window, fee schedule, subscribe /
  unsubscribe times, `price_to_beat`, `outcome`, `resolved_at`, `api_trades` count.
- `rec_stats` — rows and bytes written per stream per minute (gaps show up as missing/low minutes).
- `rec_events` — reconnects, sequence gaps, REST errors, starts/stops.

## Things we learned (verified 2026-11-23)

- **Resolution:** markets resolve on Chainlink's 60-second **TWAP** stream, not the spot price.
  `priceToBeat` = mean of Chainlink prices over the 60 s before the window opens (our RTDS data
  reproduces it to ~0.2 bp median; the last spot price is off by ~2.5 bp). The outcome is Up if the
  closing TWAP ≥ priceToBeat.
- **4h markets have no `priceToBeat` in Gamma** (`eventMetadata` is null even after resolution);
  reconstruct it from `rtds_price` the same way.
- **Fees:** taker only, `shares × rate × p(1 − p)`; rate 0.05 on BTC 5m/15m, 0.01 on all other
  Up/Down markets. Verified on-chain; see [FEES.md](FEES.md) (rebates need $200k+ monthly volume).
- **Binance futures WebSocket is split:** `/public` serves bookTicker/depth, `/market` serves
  aggTrade/markPrice/forceOrder. The legacy `fstream.binance.com/stream` URL silently drops the
  `/market` streams.
- **Polymarket drops a single connection carrying ~200 tokens** ("1013 slow consumer: send buffer
  full"); the recorder uses one connection per series.
- Polymarket Data API v1 is retired; v2 `/v2/trades?condition_id=…` paginates with `next_cursor`.
- Volume: ~10 GB/day compressed at level 9; biggest streams are Binance futures top-of-book,
  Polymarket price changes and Binance futures depth.

### Recorder location (measured 2026-12-07)

The recorder runs in Singapore; orders are sent from Amsterdam. The same recorder build ran in Amsterdam for
10 minutes (11:20 to 11:30 UTC, both clocks within 0.2 ms of NTP) and rows were matched by their ids:

| Stream | Rows matched | Singapore `recv_ms` minus Amsterdam, ms (p10 / p50 / p90 / p99) |
|---|---|---|
| `bn_spot_trade`, `bn_fut_trade` | 68,214 / 47,629 | -90 / -86 / -83 / -27 |
| `bn_spot_bbo`, `bn_fut_bbo` | 250,425 / 1,035,365 | -90 / -86 / -84 / -48 (futures p90 -78) |
| `pm_price_change` | 3,087,312 | 112 / 117 / 155 / 600 |
| `pm_best_bid_ask`, `pm_book`, `pm_trade` | 164,862 / 7,164 / 3,567 | 111 / 117 / 137-213 / 353-944 |

Singapore sees Binance 86 ms earlier (every symbol alike) and Polymarket 117 ms later, with a tail: 1% of
Polymarket rows are 0.35 to 0.94 s later. Median lag behind the exchange's own timestamp: Binance 35 ms in
Singapore, 121 ms in Amsterdam; Polymarket 124 ms in Singapore, 7 ms in Amsterdam. Unmatched rows: under 0.02% per
stream. **A backtest on recorder data shows a Binance move 203 ms earlier against the Polymarket book than a trader
in Amsterdam sees it**: for strategies that react to Binance, add about 210 ms to `order_latency_ms` (a 15 ms order
path is about 225). The Polymarket tail cannot be corrected with a constant.

### Second recorder in Amsterdam (since 2026-12-07 13:31 UTC)

A second droplet (`RECORDER_AMS_HOST` in `.env`, AMS3, same plan as Singapore) runs the same recorder build, copied
from the Singapore droplet, so the two differ only in location. It is separate from the paper/live droplet on
purpose: the trader is updated often and must not disturb recording. Differences from Singapore:

- Uploads to the same bucket under `ams3/` (`ARCHIVE_PREFIX=ams3/`): `ams3/raw/...`, `ams3/catalog/...`.
  `polydata sync` does not read that prefix yet.
- Its catalog tables live in a Postgres on the droplet itself (`localhost`, TLS with a self-signed certificate at
  `/opt/polytrader/local-pg.crt`), not in the managed database, so the two recorders' `rec_*` tables stay apart.
- Its Telegram messages start with `[ams3]` (`WATCHDOG_LABEL`) and it does not answer `/status`
  (`WATCHDOG_COMMANDS=off`: only one host per bot can read the bot's incoming messages).

First check (13:35 to 13:40 UTC on the first day): row counts match Singapore (`bn_spot_trade` 49,713 against
49,719; `pm_price_change` 1,802,834 against 1,803,764; `bn_fut_bbo` 304 of 804,738 ids missing). **Open: in a busy
80 s (13:38:20 to 13:39:40, `bn_fut_bbo` at 3,700 rows/s against 2,200) Binance futures quotes reached Amsterdam
late: median lag behind the event time 0.4 to 2.0 s, up to 4.1 s, while Singapore stayed at 36 ms** and Polymarket
rows in Amsterdam stayed at 6 ms (so not the droplet's CPU: one process reads both). Spot trades and quotes lagged
less (10% of rows over 0.2 s late in that chunk). Whether this is the long Tokyo to Amsterdam path under load or
start-up noise needs the overlap days; if it repeats in bursts, a trader in Amsterdam sees Binance seconds late
exactly when prices jump.

Both recorders run side by side until the Amsterdam data is checked against Singapore's; then Singapore is switched
off. Open before that: `polydata sync` from the `ams3/` prefix, the PolyBolt Chainlink export (it writes to the
main `raw/`), and which day the backtest data switches location (`order_latency_ms` settings change with it).

## Data quality log

Use this when backtesting across these periods. All times UTC.

| Period | Issue | Impact | Status |
|---|---|---|---|
| 2026-11-23 16:50–17:46 | Development: 4 restarts, sharding/compression changes | Gaps of seconds to minutes; treat as test data | — |
| Every restart before 2026-11-24 10:13 | systemd killed zstd with the recorder, truncating the open file of every stream | Up to ~2.5 min lost per stream per restart (last at 10:10:00–10:12:39 on 11-24). 57 truncated files repaired (complete rows kept), 16 empty files removed. Resolutions and Data-API trades re-fetched (13 + 1,366 rows, `"backfill": true`) | Fixed: `KillMode=mixed` |
| 2026-11-23 17:21 – 2026-11-24 10:36 | All streams rotated files at once; the event loop stalled 1.5–4 s at almost every 5-min boundary | **No data lost** (sequence numbers continuous, 1 row/s streams complete), but `recv_ms` is late by up to ~4 s within ~5 s after each :x0/:x5 boundary. Use exchange timestamps there, not `recv_ms` | Fixed: staggered rotation, zstd at lower priority. Lag p99 now ~45 ms |
| 2026-11-23 17:46 – 2026-11-24 10:12 | Single RTDS connection stalled 59× (30 s detection) | Chainlink gaps 1.5% of time; 48 of 2,181 priceToBeat windows incomplete (Gamma's priceToBeat still available for them) | Fixed: 2 redundant connections, 5 s detection. Upstream gaps (both connections, e.g. 8 s at 11-24 10:45:07) remain |
| same | Polymarket CLOB: 4× "1013 slow consumer" (BTC 5m/15m), a few 60 s stale timeouts | Missing book updates and trades for those series for up to ~60 s (e.g. eth-updown-15m 06:45 window: 222 of 277 trades via WS; Data API has all) | Mitigated: per-market connections for BTC 5m/15m and ETH 5m, 25 s stale timeout |
| Every restart before 2026-11-24 14:16 | Markets that ended shortly before a restart were forgotten: no outcome, no Data API trades (66 unresolved, 16 without trades) | Outcomes and trades fetched late on 2026-11-24 14:16–14:20 (`pm_resolution` / `pm_api_trades` rows with late `recv_ms`); no data lost | Fixed: on startup the recorder resumes ended markets missing outcome/trades (7 days back) |
| Parquet built before build format 2 (analysis side, all dates) | `polydata build` sorted each hour by `(asset, recv_ms)` with an unstable sort, so rows sharing `(asset, recv_ms)` lost their arrival order (~38% of `pm_price_change` rows moved; same-ms changes to one level could apply in the wrong order) | Raw TSV files are unaffected. Order same-ms rows by `seq` | Fixed: Parquet format 2 adds `seq` (raw arrival order) and sorts by `(asset, recv_ms, seq)`; run `polydata build` to rebuild old hours |
| Before 2026-11-24 10:36 (backtester) | Late `recv_ms` at 5-minute boundaries (see above) and backfilled resolutions with late `recv_ms` | `polydata.bt` never replays data before 2026-11-24 10:36 UTC. A backfilled resolution delays the simulated payout cash (credited `redeem_delay_s` after its `recv_ms`); see [BACKTESTER.md](BACKTESTER.md#known-limitations) | Handled in the backtester |
| 4h/daily markets discovered in the same tick they were subscribed (until 2026-11-25 19:23) | The `rec_markets` INSERT and the `subscribed_at` UPDATE ran concurrently; when the UPDATE won, `subscribed_at` stayed NULL (e.g. zec-updown-4h 09:00 and 13:00 on 11-25), and the watchdog alerted "Not recording the current market" | **No data lost**: the WebSocket subscription happened and rows were written; only the catalog column is missing | Fixed: the UPDATE waits for the INSERT; deployed 2026-11-25 19:23 UTC; the two zec rows backfilled |
| 2026-11-25 19:23:35–19:23:53 | Recorder restart to deploy the fix above | ~3 s gap on Binance/RTDS, ~18 s on Polymarket (resubscribe after discovery); markets open then are voided by the gap rules (sealed day) | — |
| 2026-11-23 17:46 – 2026-11-26 (backtester) | `bt.gaps` did not map the recorder's source names `binance-fut-bbo` (since 11-23 17:46), `polymarket-rtds-a`/`-b` (since 11-24 11:50 / 14:06) and matched `pm:<slug>` (per-market connections, since 11-24 11:40) only through the paper runner | Only the legacy `binance-fut-public` produced Binance gaps, so a `binance-fut-bbo` close/stale never voided markets; `pm:<slug>` gaps were ignored by `voided_markets`. On 11-24, the identity check (btc/sol/xrp, 7 strategy cases) was byte-identical before and after the fix: no run there changed | Fixed in `bt.gaps` (`sim_version` changed). Backtests run before this fix may have traded through such gaps on other days or coins |
| 2026-11-30 13:48:56 onward | Polymarket switched off the RTDS price topics (`crypto_prices_chainlink`, `crypto_prices`): the socket connects and stays silent | `rtds_price` is empty from then on. Outcomes and `price_to_beat` (Gamma) are unaffected. Chainlink spot and the 60 s TWAP are recorded from PolyBolt on the paper droplet from 14:06 (`scripts/live/price_feed.py`, Amsterdam receive times); **17 min have no Chainlink ticks** (13:48:56–14:04, minus the ~2 min each snapshot backfills) | From 14:02 the capture is exported hourly as `raw/<day>/<HH>/rtds_price.polybolt.tsv.zst` (`scripts/live/price_feed_export.py`): same columns, `conn` = `f`, `server_ts_ms` empty, **`recv_ms` is Amsterdam's** (median 1.20 s after the tick's timestamp, against 1.41 s for the recorder's RTDS rows on 2026-11-29: these rows are stamped about 0.2 s earlier than the Singapore recorder would have stamped them, which is what a trader in Amsterdam sees). Open: move the feed into the recorder |
| 2026-12-14 06:03–07:55, and onward | Polymarket switched its matching engine to NEX: trading paused, then (a) `pm_trade` rows have no `tx_hash` and come one per fill (about twice the rows, half the size), (b) the public feed lags its own `ts_ms` more: `pm_best_bid_ask` p90 1.0 s / p99 13.5 s (was 0.3 / 1.3-1.8), `pm_trade` p90 6.5 s / p99 23 s from about 10:00 UTC, worst on BTC 5m | Almost no Polymarket rows in the pause. From 08:00 a trade's `recv_ms` can be many seconds after the match: anything that orders trades against the book by `recv_ms` (fill models, markouts) is affected; `ts_ms` is the better clock for trades. Old and new engine days are different regimes (docs/research/nex-first-day.md) | Open: recorder and fill model not yet adapted |

No HTTP 429/418 rate limiting has occurred. One Gamma HTTP 500 (retried on the next discovery cycle).

## Alerting (Telegram)

`scripts/recorder/watchdog.py` runs every minute (`polytrader-watchdog.timer`) and messages Telegram
**only for problems that need action**. A check must fail continuously for its threshold before it
pings. Self-healing blips never alert: dropped connections that reconnect, short upstream gaps,
transient REST errors, depth resyncs and single restarts. They are counted in the daily summary
(07:00 UTC). Each alert repeats every 3 h while it lasts, and a ✅ message is sent when it clears.

| Alert | Fires when |
|---|---|
| Recorder not running | service inactive for 2 min, or ≥ 3 restarts within an hour |
| Data stopped | a core stream (Binance trades/BBO/depth/mark, Polymarket book updates, Chainlink) has no rows for 5 min, or no stats at all for 5 min |
| Feed degraded | Chainlink or mark-price rate below normal for 15 min |
| Connection stuck | a WebSocket hasn't reconnected for 5 min |
| Coverage | a series' current market isn't subscribed for 5 min |
| Rate limited | Binance IP ban (HTTP 418) at once; Binance 429s if 5+ per 10 min for 3 min. Polymarket 429s don't alert: the recorder pauses that API (Retry-After, min 10 s, default 60 s) and backs off per market (30 s → 10 min); lasting effects trigger the coverage/resolution/trades alerts |
| Format change | parse errors or unexpected outcomes (Polymarket changed something) |
| Resolutions | markets without outcome/trades more than 1 h after their end, for 30 min |
| Archive | no successful Spaces upload for 2 h 15 min |
| Host | < 10 GB disk free, clock not synchronized for 30 min, memory > 900 MB for 15 min |

Send `/status` to the bot for a report. Config: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (and
optionally `HEALTHCHECK_URL`, pinged every run, so an external service can alert if the whole droplet
dies) in `/opt/polytrader/.env`. Test with `python3 /opt/polytrader/app/watchdog.py --test`;
`--dry-run` shows what would be sent.

## Operations

```bash
ssh -i ~/.ssh/id_polytrader polytrader@<droplet-ip>
sudo systemctl status polytrader-recorder          # as root
journalctl -u polytrader-recorder -f               # live log (as root)
journalctl -u polytrader-archive -n 20             # archive runs (as root)
systemctl start polytrader-archive                 # archive now (as root)
python3 /opt/polytrader/app/verify.py /opt/polytrader/data --since-minutes 30
```

systemd units: `scripts/recorder/systemd/` (copy to `/etc/systemd/system/`).

Deploy: `npm run build`, rsync `dist/recorder package.json package-lock.json` to
`/opt/polytrader/app/`, `npm ci --omit=dev` if dependencies changed, restart the service.
