# Live mirror: real small orders that copy a paper run

`mirror.py` follows a paper run and sends a real order for each simulated one, so real fills can be compared with the
simulator's. It decides nothing itself. Real money: read the stops below before changing anything.

```
paper run (configs/paper/btc-shock-live.yaml, publish_orders: true)
   -> <run>/live_orders.jsonl          every simulated order and fill, as it happens
mirror.py --stem btc-shock-live
   -> real fill-and-kill BUY, 5 shares, same limit price     /opt/polytrader/live/<stem>/orders.jsonl
   -> every minute: redeem resolved markets, check the stops  /opt/polytrader/live/<stem>/sweep.jsonl, state.json
```

- **The paper runner never places real orders.** The mirror is a separate program with its own Python environment
  (`/opt/polytrader/ordertest/.venv`, the `polymarket-client` SDK). Keys are only in `/opt/polytrader/.env`.
- **Timing.** The paper run's strategy clock is 150 ms behind wall time (`hold_back_ms: 100`, `skew_ms: 50`; it was 500 ms
  until 2026-11-29 15:50 UTC), so a real order leaves about 0.15 s after the data that triggered it, plus Binance's
  ~116 ms to Amsterdam (the runner connects to Binance directly; its matching engine is in Tokyo). The backtest at
  600 ms order latency is the comparison (train day 2026-11-27: +$234/day at 10 shares, against +$304 at 200 ms).
- **Redeeming is not automatic.** The sweep calls the SDK's `redeem_positions(condition_id=...)` (gasless, relayer key)
  for each market we hold shares in, from 60 s after its end. Polymarket refuses until it has closed the market, about
  5 minutes after the end; the sweep just tries again each minute. A market leaves the list only when both token
  balances are zero.

- **The connection is kept warm.** One cheap authenticated read every 2 s; without it the first order after a pause
  took 0.3-1.2 s to get an answer (measured 2026-11-29) and arrived after the quote was gone. The status line shows
  the read's round trip (`api ms`).

## The taker hold (`hold_probe.py`)

Polymarket holds a marketable order before matching it, and the hold is not the 250 ms the simulator assumed:
real orders were answered after 0.2-1.3 s in a calm market and 0.7-2.9 s right after BTC shocks (2026-11-29).
`hold_probe.py` measures it without trading: every 15 s a $1 fill-and-kill BUY with a 0.01 limit on one market
(rotating BTC/ETH/SOL 5m, BTC/ETH 15m, BTC 1h and 4h), which cannot match; the round trip minus the plain API round
trip is the hold. `systemctl start polytrader-hold-probe` runs it for 24 h; results in
`/opt/polytrader/live/hold-probe/probes.jsonl`.

On NEX (2026-12-15, 2 h, `--every 5` on BTC/ETH 5m and 15m, 1,060 probes): 183 ms median on all four, p99 217-231,
max 338, the same within 3 s of a BTC shock (docs/research/nex-first-day.md). The old-engine probes are kept as
`probes.pre-nex.jsonl`.

### Resting orders (`post_probe.py`)

The same for a post-only order: every 5 s a post-only BUY of 5 shares at 0.01 on the Up token (only when the best
bid is 0.10 or more, so it rests far below the market; worst case $0.05), cancelled as soon as the answer is back.
Logs signing, place and cancel times apart in `/opt/polytrader/live/hold-probe/post_probes.jsonl`. Stops on any
fill or on an order it cannot cancel (Telegram). Needs the user's OK per run, like every real order.

**Run one probe at a time.** On 2026-12-15 this probe and `hold_probe.py` ran together (one order per 2.5 s) and after
7 minutes every order of the account was refused with "trading is disabled" (docs/research/nex-first-day.md).

    systemd-run --unit=polytrader-post-probe --uid=polytrader --gid=polytrader \
      /opt/polytrader/ordertest/.venv/bin/python -u /opt/polytrader/app/scripts/live/post_probe.py --hours 2

## Stops

| Stop | Default | What happens |
|---|---|---|
| Loss: start cash − (cash + cost of unredeemed positions) | $20 (`--max-loss`) | halt + Telegram |
| Order errors in a row (not "no match") | 5 (`--max-errors`) | halt + Telegram |
| A market's redeem failed 10 times | | halt + Telegram |
| `touch /opt/polytrader/live/<stem>/HALT` | | halt + Telegram |
| Unredeemed cost would pass | $30 (`--max-tied`) | that order is skipped |
| Simulated order older than | 1.5 s (`--max-age-ms`) | skipped |
| Orders per UTC day | 600 (`--max-orders`) | skipped |

A halt stops new orders only; the sweep keeps redeeming. The start cash and the halt survive restarts (`state.json`).
After fixing the cause: `mirror.py --stem <stem> --reset-halt`, remove the `HALT` file, restart the service.

## Operate (as root on the paper droplet)

```
cp /opt/polytrader/app/scripts/live/systemd/* /etc/systemd/system/ && systemctl daemon-reload
install -d -o polytrader -g polytrader /opt/polytrader/live
systemctl enable --now polytrader-paper@btc-shock-live.timer && systemctl start polytrader-paper@btc-shock-live
systemctl enable --now polytrader-live-mirror@btc-shock-live
journalctl -u polytrader-live-mirror@btc-shock-live -n 20        # one status line per minute
systemctl stop polytrader-live-mirror@btc-shock-live             # stop sending orders (positions stay redeemable)
```

`configs/paper/btc-shock-live.yaml` has a header line `# allow-sealed: <purpose>`, so `paper-daily.sh` also runs it on
sealed days (each is recorded as a look). The rule is frozen while the test runs; if it is ever changed, the sealed
days it traded live count as used for this strategy.

## Resting-order mode (`--maker`): the shock-maker test

`mirror.py --stem shock-maker-live --maker` copies the paper run's post-only BUYs instead of its taker orders: a real
post-only BUY of `--shares` at the same price, cancelled `--ttl-ms` (2000) after sending, then one `get_order` to read
how much was matched. Same stops as above, plus: a post-only order rejected because it would cross is logged as
`crossed` (a measurement, not an error); resting dollars count against `--max-tied`; an order that cannot be cancelled
after four tries halts the mirror with a Telegram message. It cancels only its own order ids, so it can share the
account with `reward_quote.py`. Paper config `configs/paper/shock-maker-live.yaml` (frozen rule, BTC 5m/15m, clock
150 ms behind wall time), unit `systemd/polytrader-live-maker@.service` (5 shares, loss limit $15, at most $12 tied,
orders older than 400 ms skipped). Needs the user's explicit OK before it is started without `--dry-run`.

## Reading the result

Each line of `orders.jsonl` has the simulated order (`paper`), `age_ms` (wall time between the paper run emitting it
and the mirror seeing it), `send_ms` / `resp_ms`, and the real outcome (`got_shares`, `fill_px`, or `unfilled` /
`skipped` / `error`). The simulated fill of the same order is the `fill` line with the same `order_id` and `budget` in
the paper run's `live_orders.jsonl` (and `fills.parquet` after the run).

## Price feed (`price_feed.py`)
Polymarket stopped sending Chainlink prices on the old RTDS feed on 2026-11-30 13:48 UTC (the recorder's `rtds_price`
stream has been empty since). `price_feed.py` records the replacement (PolyBolt `prices.crypto` and the 60 s
`prices.crypto.twap` the markets settle on, provider Chainlink, 8 coins) with the account's CLOB credentials; no
Chainlink key was needed. Read-only. Output: `/opt/polytrader/live/price-feed/<UTC day>.jsonl` on the paper droplet
(receive times are Amsterdam's, not the recorder's). Service: `systemd/polytrader-price-feed.service`.

`price_feed_export.py` (hourly, `systemd/polytrader-price-feed-export.timer`, run through `price-feed-export.sh`)
writes each finished hour as a recorder-format file `raw/<day>/<HH>/rtds_price.polybolt.tsv.zst` and copies it to the
bucket, so `polydata sync` and `build` pick the prices up like any recorder file (rows have `conn` = `f`; nothing in
the bucket is deleted). The 60 s TWAP channel is recorded but not exported yet.

## Liquidity-reward test (`reward_quote.py`)
One market, one minimum-size post-only bid on each outcome inside the reward band, re-centred every 30 s on the
midpoint of the other participants' quotes (docs/research/liquidity-rewards.md). Never marketable, never sells. A
filled side is not quoted again. Stops and cancels on `--hours`, a `HALT` file in
`/opt/polytrader/live/reward-quote/<slug>/`, 5 errors in a row or `--max-usd` spent; Telegram on a fill and at the end.
```
systemd-run --unit=polytrader-reward-quote --uid=polytrader --working-directory=/opt/polytrader/app/scripts/live \
  /opt/polytrader/ordertest/.venv/bin/python -u reward_quote.py --slug <market slug> --size 20 --hours 24
```
`--dry-run` logs the quotes it would keep without sending anything.

## NEX sandbox probe (`nex_probe.py`)

Times orders on Polymarket's new exchange (NEX) in its sandbox: test money on Polygon Amoy, internal test markets,
no real funds. It places a minimum-size post-only bid at one tick, reads it back and cancels it, `--n` times, and with
`--ws` also times the order events on the user WebSocket. Log: `/opt/polytrader/live/nex-probe/probes.jsonl`.

    sudo -u polytrader /opt/polytrader/ordertest/.venv/bin/python scripts/live/nex_probe.py --n 200 --every 0.2 --ws --market <slug>
    ... nex_probe.py --list          # sandbox markets accepting orders

Setup (done 2026-12-02 on the paper droplet, whose IP Polymarket allowlisted): the two NEX hostnames mapped in
`/etc/hosts` to the address from Polymarket's approval email; `NEX_PRIVATE_KEY` (a sandbox-only key), `NEX_CLIENT_ID`
and `NEX_CLIENT_SECRET` in `/opt/polytrader/.env`; one `approve_erc20` of the sandbox pUSD token for the Amoy exchange
contract (an order is rejected with "missing approvals: PusdV2Exchange" without it). The public Amoy RPC of the docs
did not resolve; `polygon-amoy-bor-rpc.publicnode.com` works (`AMOY_RPC_URL` overrides).

First result (2026-12-02, 200 orders, calm, empty book, Amsterdam to London): place 15.1 ms median (p90 16.5, max 50),
cancel 14.5 ms (p90 15.5, max 125), a plain read 14.5 ms, so the engine adds about 1 ms to the network round trip.
The user WebSocket shows the order live 14.8 ms after sending. The current exchange from the same host: 55 ms calm,
750 ms median after a BTC shock. Not measured: NEX under load (the sandbox has no crypto markets and no shocks).
