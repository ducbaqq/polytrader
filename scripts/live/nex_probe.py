#!/usr/bin/env python3
"""Time orders on Polymarket's NEX sandbox (the new exchange; test money on Polygon Amoy, no real funds).

Places a post-only BUY of the minimum size at one tick on one sandbox market, reads it back and cancels it, --n times,
and prints the round-trip times of each step. With --ws it also listens on the user WebSocket and reports when the
"order live" and "order cancelled" events arrive after the request was sent. Nothing can fill at one tick unless a
bot sells there; a fill is reported and the probe stops.

Runs only from an allowlisted IP with the two NEX hostnames mapped (docs.polymarket.com/nex/connect). Environment
(/opt/polytrader/.env): NEX_PRIVATE_KEY (sandbox-only key), NEX_CLIENT_ID, NEX_CLIENT_SECRET; optional AMOY_RPC_URL.

  nex_probe.py [--n 20] [--every 1.0] [--ws] [--market SLUG] [--list]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

NEX_URL = "https://nex.preprod.defi.euw2.polymarket.sh"
NEX_WS = "wss://nex-ws.preprod.defi.euw2.polymarket.sh"
GAMMA = "https://gamma-api-preprod.polymarket.dev"
OUT = Path(os.environ.get("NEX_PROBE_DIR", "/opt/polytrader/live/nex-probe"))


def load_env(path: str = "/opt/polytrader/.env") -> None:
    try:
        for ln in open(path):
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.strip().split("=", 1)
                os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    except OSError:
        pass


async def make_client():
    from eth_account import Account
    from polymarket import AsyncSecureClient
    from polymarket._internal.environment import PRODUCTION_CONFIG, create_environment

    key = os.environ["NEX_PRIVATE_KEY"]
    amoy = create_environment(name="amoy", config=replace(
        PRODUCTION_CONFIG, chain_id=80002, rpc_url=os.environ.get("AMOY_RPC_URL", "https://polygon-amoy-bor-rpc.publicnode.com"),
        clob_url=NEX_URL, gamma_url=GAMMA, exchange_v3="0xe3333700cA9d93003F00f0F71f8515005F6c00Aa",
        position_manager="0x006F54F7f9A22e0000CC2AB60031000000ae9fEF"))
    return await AsyncSecureClient.create(private_key=key, wallet=Account.from_key(key).address, environment=amoy)


async def markets(limit: int = 50) -> list:
    import httpx
    from polymarket import Market

    hdr = {"x-client-id": os.environ["NEX_CLIENT_ID"], "x-client-secret": os.environ["NEX_CLIENT_SECRET"]}
    async with httpx.AsyncClient(timeout=20) as g:
        r = await g.get(f"{GAMMA}/markets/keyset", headers=hdr,
                        params=[("closed", "false"), ("version", "v2"), ("limit", str(limit))])
        r.raise_for_status()
    out = []
    for item in r.json()["markets"]:
        oc = item.get("outcomes") or []
        if isinstance(oc, str):
            oc = json.loads(oc)
        if len(oc) == 2:
            try:
                out.append(Market.parse_response(item))
            except Exception:  # noqa: BLE001 - a market the SDK cannot parse is skipped
                pass
    return out


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def line(name: str, xs: list[float]) -> str:
    if not xs:
        return f"{name}: none"
    return (f"{name}: n {len(xs)}  min {min(xs):.1f}  p50 {statistics.median(xs):.1f}  p90 {pct(xs, .9):.1f}  "
            f"max {max(xs):.1f} ms")


class UserFeed:
    """Order events from the user WebSocket: {order_id: {event type/status: receive time (perf_counter)}}."""

    def __init__(self, creds):
        self.creds, self.seen, self.raw, self.ready = creds, {}, [], asyncio.Event()

    async def run(self):
        import websockets

        async with websockets.connect(f"{NEX_WS}/ws/user", ping_interval=None) as ws:
            await ws.send(json.dumps({"type": "user", "auth": {
                "apiKey": self.creds.key, "secret": self.creds.secret, "passphrase": self.creds.passphrase}}))
            self.ready.set()

            async def ping():
                while True:
                    await asyncio.sleep(10)
                    await ws.send("PING")
            p = asyncio.create_task(ping())
            try:
                async for msg in ws:
                    t = time.perf_counter()
                    if msg == "PONG":
                        continue
                    try:
                        evs = json.loads(msg)
                    except ValueError:
                        continue
                    for e in evs if isinstance(evs, list) else [evs]:
                        if len(self.raw) < 6:
                            self.raw.append(e)
                        oid = e.get("id") or e.get("order_id")
                        kind = f"{e.get('event_type')}:{e.get('type') or e.get('status')}"
                        if oid:
                            self.seen.setdefault(oid, {}).setdefault(kind, t)
            finally:
                p.cancel()


async def main_async(a) -> int:
    load_env()
    ms = await markets()
    open_ms = [m for m in ms if m.state.accepting_orders]
    print(f"sandbox markets: {len(ms)} listed, {len(open_ms)} accepting orders")
    if a.list:
        for m in open_ms[:40]:
            print(" ", m.slug, "|", m.question)
        return 0
    m = next((x for x in open_ms if x.slug == a.market), None) if a.market else (open_ms[0] if open_ms else None)
    if m is None:
        print("no market to probe")
        return 1
    client = await make_client()
    asset = m.outcomes.yes.position_id
    book = await client.get_order_book(asset_id=asset)
    bids = sorted((float(x.price) for x in (book.bids or [])), reverse=True)
    asks = sorted(float(x.price) for x in (book.asks or []))
    print(f"market {m.slug}: tick {book.tick_size} min size {book.min_order_size} "
          f"best bid {bids[0] if bids else None} best ask {asks[0] if asks else None} "
          f"({len(bids)} bid / {len(asks)} ask levels)")
    feed, feed_task = None, None
    if a.ws:
        creds = getattr(client, "credentials", None) or getattr(client, "_credentials", None)
        if creds is None:
            print("no API credentials on the client object: --ws skipped")
        else:
            feed = UserFeed(creds)
            feed_task = asyncio.create_task(feed.run())
            await asyncio.wait_for(feed.ready.wait(), 10)
            await asyncio.sleep(1)
    OUT.mkdir(parents=True, exist_ok=True)
    log = open(OUT / "probes.jsonl", "a", buffering=1)
    place, get, cancel, ws_live, ws_cancel, sign = [], [], [], [], [], []
    for i in range(a.n):
        rec = {"t_ms": int(time.time() * 1000), "slug": m.slug}
        try:
            t0 = time.perf_counter()
            signed = await client.create_limit_order(asset_id=asset, price=str(book.tick_size),
                                                     size=str(book.min_order_size), side="BUY", post_only=True)
            t1 = time.perf_counter()
            r = await client.post_order(signed)
            t2 = time.perf_counter()
            oid = getattr(r, "order_id", None)
            rec.update(sign_ms=(t1 - t0) * 1e3, place_ms=(t2 - t1) * 1e3, status=str(getattr(r, "status", "")),
                       ok=bool(getattr(r, "ok", oid)), message=str(getattr(r, "message", ""))[:200])
            if not oid:
                raise RuntimeError(f"no order id: {r!r}"[:300])
            if float(getattr(r, "taking_amount", 0) or 0) > 0:
                print(f"probe {i} FILLED: stopping")
                log.write(json.dumps(rec) + "\n")
                break
            t3 = time.perf_counter()
            o = await client.get_order(order_id=oid)
            t4 = time.perf_counter()
            await client.cancel_order(order_id=oid)
            t5 = time.perf_counter()
            rec.update(get_ms=(t4 - t3) * 1e3, cancel_ms=(t5 - t4) * 1e3, read_status=str(getattr(o, "status", "")))
            if feed is not None:
                await asyncio.sleep(0.3)
                ev = feed.seen.get(oid, {})
                rec["ws_events"] = {k: round((v - t1) * 1e3, 1) for k, v in ev.items()}
                first = min(ev.values()) if ev else None
                if first is not None:
                    rec["ws_live_ms"] = (first - t1) * 1e3
                    ws_live.append(rec["ws_live_ms"])
                late = [v for k, v in ev.items() if "CANCEL" in k.upper()]
                if late:
                    rec["ws_cancel_ms"] = (min(late) - t4) * 1e3
                    ws_cancel.append(rec["ws_cancel_ms"])
            sign.append(rec["sign_ms"]); place.append(rec["place_ms"]); get.append(rec["get_ms"])
            cancel.append(rec["cancel_ms"])
        except Exception as e:  # noqa: BLE001
            rec["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            print(f"probe {i}: {rec['error']}")
        log.write(json.dumps(rec) + "\n")
        await asyncio.sleep(a.every)
    print(line("sign (local)", sign))
    print(line("place: post -> answer", place))
    print(line("read order", get))
    print(line("cancel: send -> answer", cancel))
    if feed is not None:
        print(line("user feed: post -> first order event", ws_live))
        print(line("user feed: cancel sent -> cancel event", ws_cancel))
        for e in feed.raw[:3]:
            print("  sample event:", json.dumps({k: v for k, v in e.items() if k not in ("owner", "order_owner")})[:400])
        feed_task.cancel()
    left = [o async for page in client.list_open_orders() for o in page.items]
    print(f"open orders left: {len(left)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--every", type=float, default=1.0)
    ap.add_argument("--ws", action="store_true", help="also time the user WebSocket's order events")
    ap.add_argument("--market", help="slug of the sandbox market (default: the first one accepting orders)")
    ap.add_argument("--list", action="store_true", help="list sandbox markets accepting orders and exit")
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
