# Other-venue capture (paper droplet)

`venues.py` records public data from other venues next to our recorder: no keys, no orders. Output
`/opt/polytrader/live/venues/<stream>/<UTC day>T<hour>-<process start>.jsonl.gz`, one line = `recv_ms<TAB>payload` (Amsterdam receive
time). About 0.4 GB a day. Streams and reasons are in the script's docstring. A killed process leaves a gzip file cut off after its last 15 s flush: read with a tolerant reader (stop at EOFError / zlib.error). Not uploaded to Spaces yet.

```
cp scripts/capture/systemd/polytrader-venues.service /etc/systemd/system/ && systemctl daemon-reload
systemctl enable --now polytrader-venues
journalctl -u polytrader-venues -n 5      # rows per 5 minutes per stream
```
