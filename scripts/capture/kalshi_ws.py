#!/usr/bin/env python3
"""Capture Kalshi's streaming feed for the 15-minute Up/Down markets (read-only: it subscribes, it never sends orders).

Why: `venues.py` polls Kalshi's books every 5 s and sees no trades. The websocket sends every trade and the best
bid/ask about once a second per market (`ticker`), which the comparison of Kalshi's opening prices with Polymarket's needs. The stream needs an API key even for
public data: KALSHI_KEY_ID and KALSHI_PRIVATE_KEY_PATH (RSA) from the environment, never from the repo.

Output: stream `kalshi_ws` under --out, same file layout as venues.py (`recv_ms<TAB>raw message`). Every minute it
lists the open and about-to-open markets of each series (public REST), subscribes to new ones and unsubscribes closed ones.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import shutil
import time
from pathlib import Path

from venues import KALSHI, Out, aget

HOST, PATH = "wss://api.elections.kalshi.com", "/trade-api/ws/v2"
STREAM = "kalshi_ws"


def auth_headers(key, key_id: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    ts = str(int(time.time() * 1000))
    sig = key.sign((ts + "GET" + PATH).encode(),
                   padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": key_id, "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
            "KALSHI-ACCESS-TIMESTAMP": ts}


class Subs:
    """Subscribed tickers and the server's subscription ids (`sid`, one per channel).

    A second `subscribe` for the same channels adds its tickers to the existing sids (the server answers `ok`), so new
    markets are added with `subscribe` and closed ones removed with `update_subscription` / `delete_markets`.
    """

    def __init__(self, channels: list[str]):
        self.channels, self.next_id, self.tickers, self.sids = channels, 1, set(), set()

    def _id(self) -> int:
        self.next_id += 1
        return self.next_id - 1

    def on_message(self, m: dict) -> None:
        if m.get("type") == "subscribed":
            self.sids.add(m["msg"]["sid"])

    def diff(self, open_tickers: list[str]) -> list[dict]:
        new = [t for t in open_tickers if t not in self.tickers]
        gone = [t for t in self.tickers if t not in open_tickers]
        cmds = []
        if new:
            cmds.append({"id": self._id(), "cmd": "subscribe", "params": {"channels": self.channels, "market_tickers": new}})
        if gone:
            cmds += [{"id": self._id(), "cmd": "update_subscription",
                      "params": {"sids": [sid], "market_tickers": gone, "action": "delete_markets"}} for sid in sorted(self.sids)]
        self.tickers = set(open_tickers)
        return cmds


async def open_tickers(series: list[str], ahead_s: float = 300) -> list[str]:
    """Open markets plus those opening within `ahead_s`: subscribing only after a market shows as open misses its first minute."""
    from datetime import datetime, timedelta, timezone

    soon = (datetime.now(timezone.utc) + timedelta(seconds=ahead_s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for s in series:
        d = await aget(f"{KALSHI}/markets?series_ticker={s}&status=open&limit=20")
        out += [m["ticker"] for m in d.get("markets", [])]
        d = await aget(f"{KALSHI}/markets?series_ticker={s}&status=unopened&limit=200")
        out += [m["ticker"] for m in d.get("markets", []) if (m.get("open_time") or "9") <= soon]
    return out


async def run(a) -> None:
    import websockets
    from cryptography.hazmat.primitives import serialization

    key_id = os.environ["KALSHI_KEY_ID"]
    with open(os.environ["KALSHI_PRIVATE_KEY_PATH"], "rb") as f:
        key = serialization.load_pem_private_key(f.read(), None)
    out = Out(Path(a.out))
    series = a.series.split(",")
    state = {"write": True, "n": 0}

    async def housekeeping():
        while True:
            await asyncio.sleep(15)
            out.flush()
            free = shutil.disk_usage(a.out).free / 1e9
            if state["write"] != (free > a.min_free_gb):
                state["write"] = free > a.min_free_gb
                print(f"disk free {free:.0f} GB: writing {'on' if state['write'] else 'OFF'}", flush=True)

    async def stats():
        last = 0
        while True:
            await asyncio.sleep(300)
            print(f"rows/5min: {STREAM} {state['n'] - last}", flush=True)
            last = state["n"]

    async def feed():
        while True:
            subs = Subs(a.channels.split(","))
            try:
                async with websockets.connect(HOST + PATH, additional_headers=auth_headers(key, key_id),
                                              ping_interval=20, max_size=2**23) as ws:
                    out.write(STREAM, {"event": "open"})
                    listed = 0.0
                    while True:
                        if time.time() - listed > a.list_s:
                            try:
                                for c in subs.diff(await open_tickers(series)):
                                    await ws.send(json.dumps(c))
                            except OSError as e:  # listing failed: keep the stream, try again next round
                                out.write(STREAM, {"event": "list-error", "error": str(e)[:120]})
                            listed = time.time()
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=5)
                        except asyncio.TimeoutError:
                            continue
                        if '"subscribed"' in msg[:40]:
                            subs.on_message(json.loads(msg))
                        if state["write"]:
                            out.write(STREAM, msg)
                            state["n"] += 1
            except Exception as e:  # noqa: BLE001 - reconnect on anything
                out.write(STREAM, {"event": "closed", "error": f"{type(e).__name__}: {e}"[:200]})
                await asyncio.sleep(3)

    await asyncio.gather(feed(), housekeeping(), stats())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="/opt/polytrader/live/venues")
    ap.add_argument("--series", default="KXBTC15M,KXETH15M")
    ap.add_argument("--channels", default="trade,ticker",
                    help="orderbook_delta adds every book change: about 1,800 messages a second, 3 GB a day gzipped")
    ap.add_argument("--list-s", type=float, default=60, help="seconds between listings of open markets")
    ap.add_argument("--min-free-gb", type=float, default=20, help="stop writing below this much free disk")
    asyncio.run(run(ap.parse_args()))
