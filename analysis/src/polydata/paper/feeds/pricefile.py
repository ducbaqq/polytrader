"""Chainlink prices from the local PolyBolt capture (scripts/live/price_feed.py) instead of the RTDS socket.

Polymarket switched the RTDS price topics off on 2026-11-30 and PolyBolt needs CLOB credentials, which the paper
runner must not hold. The capture service (its own process and environment) writes `<dir>/<UTC day>.jsonl`; this feed
tails that file and emits the same `rtds_price` rows `RtdsFeed` did (topic `crypto_prices_chainlink`, symbol
`btc/usd`), under the source name `polymarket-rtds-a`. A file that stops growing for `STALE_MS` is a closed
connection (`ws_stale` + `ws_close`, then `ws_open` when rows return), so the usual gap rules apply.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

NAME = "polymarket-rtds-a"  # the name gaps.py already knows (a change there would change sim_version)
STALE_MS = 5_000
POLL_S = 0.02


def parse_line(line: str, last_ts: dict) -> list[tuple[str, object]]:
    """rtds_price rows for the points of one capture line that are newer than last_ts[symbol] (updated here)."""
    try:
        m = json.loads(line)
    except ValueError:
        return []
    if not isinstance(m, dict) or m.get("channel") != "prices.crypto" or not m.get("symbol"):
        return []
    sym = str(m["symbol"])
    symbol = f"{sym[:-3]}/usd" if sym.endswith("usd") else sym
    rows = []
    for p in m.get("points") or []:
        try:
            ts, v = int(p[0]), Decimal(str(p[1]))
        except (TypeError, ValueError, IndexError, InvalidOperation):
            continue
        if ts <= last_ts.get(symbol, 0):
            continue
        last_ts[symbol] = ts
        rows.append(("rtds_price", ("crypto_prices_chainlink", symbol, str(ts), str(float(v)), str(int(v * 10**18)),
                                    str(m.get("recv_ms", "")), "f")))
    return rows


class PriceFileFeed:
    def __init__(self, directory: str | Path, emit: Callable[[list[tuple[str, object]]], None],
                 event: Callable[[str, str, str], None], clock: Callable[[], int]):
        self.dir, self.emit, self.event, self.clock = Path(directory), emit, event, clock
        self.last_ts: dict[str, int] = {}
        self._stop = False

    def _path(self) -> Path:
        return self.dir / f"{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"

    async def run(self) -> None:
        path, f, buf, up, last = None, None, "", False, self.clock()
        try:
            while not self._stop:
                p = self._path()
                if p != path or f is None:
                    if p.exists():
                        if f is not None:
                            f.close()
                        first = path is None
                        path, f, buf = p, open(p, "r"), ""
                        if first:
                            f.seek(0, 2)  # only rows written from now on (a day's new file is read from its start)
                got = False
                chunk = f.read() if f is not None else ""
                if chunk:
                    buf += chunk
                    *lines, buf = buf.split("\n")
                    rows = [r for ln in lines for r in parse_line(ln, self.last_ts)]
                    if rows:
                        got = True
                        if not up:
                            up = True
                            self.event("ws_open", NAME, "")
                        self.emit(rows)
                now = self.clock()
                if got:
                    last = now
                elif up and now - last > STALE_MS:
                    up = False
                    self.event("ws_stale", NAME, f"no message for {now - last} ms")
                    self.event("ws_close", NAME, "price file stopped growing")
                await asyncio.sleep(POLL_S)
        finally:
            if f is not None:
                f.close()

    def stop(self) -> None:
        self._stop = True


__all__ = ["PriceFileFeed", "parse_line", "NAME"]
