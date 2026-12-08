# Other-venue capture (paper droplet)

`venues.py` records public data from other venues next to our recorder: no keys, no orders. Output
`/opt/polytrader/live/venues/<stream>/<UTC day>T<hour>-<process start>.jsonl.gz`, one line = `recv_ms<TAB>payload` (Amsterdam receive
time). About 0.4 GB a day. Streams and reasons are in the script's docstring. A killed process leaves a gzip file cut off after its last 15 s flush: read with a tolerant reader (stop at EOFError / zlib.error). Not uploaded to Spaces yet.

```
cp scripts/capture/systemd/polytrader-venues.service /etc/systemd/system/ && systemctl daemon-reload
systemctl enable --now polytrader-venues
journalctl -u polytrader-venues -n 5      # rows per 5 minutes per stream
```

## Kalshi streaming feed (`kalshi_ws.py`)

Kalshi's websocket needs an API key even for public data. `kalshi_ws.py` subscribes to `trade` and `ticker` (best bid/ask
about once a second) for the open BTC and ETH 15-minute markets and writes stream `kalshi_ws` in the same layout, about
0.15 GB a day. It only subscribes: no order endpoints. `--channels trade,ticker,orderbook_delta` adds every book change
(about 3 GB a day). It stops writing when the disk has less than 20 GB free.

The key lives only on the droplet: `/opt/polytrader/kalshi/env` (`KALSHI_KEY_ID=...`, `KALSHI_PRIVATE_KEY_PATH=...`) and
the private key file, both mode 600 and owned by `polytrader`. Own Python environment (`websockets`, `cryptography`):

```
cd /opt/polytrader/kalshi && sudo -u polytrader uv venv .venv && sudo -u polytrader uv pip install --python .venv/bin/python websockets cryptography
cp scripts/capture/systemd/polytrader-kalshi-ws.service /etc/systemd/system/ && systemctl daemon-reload
systemctl enable --now polytrader-kalshi-ws
```
