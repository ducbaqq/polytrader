#!/usr/bin/env python3
"""Record Polymarket's PolyBolt reference prices (Chainlink spot and the 60 s TWAP the Up/Down markets settle on).

The recorder's RTDS topics (`crypto_prices_chainlink`, `crypto_prices`) went silent on 2026-11-30 13:48 UTC. PolyBolt
serves the same prices to an authenticated client (CLOB API credentials; no Chainlink key was needed on 2026-11-30).
Read-only: this never places an order. Same environment and keys as mirror.py (it reuses its client setup).

Writes one JSON line per event to /opt/polytrader/live/price-feed/<UTC day>.jsonl:
  recv_ms, channel (prices.crypto | prices.crypto.twap), type (subscribe = snapshot | update), seq, symbol, source,
  points [[ts_ms, value], ...]   (value is the exact decimal string)
Reconnects forever; a `gap` line marks every reconnect.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import mirror

OUT = Path("/opt/polytrader/live/price-feed")
SYMBOLS = ["btcusd", "ethusd", "solusd", "xrpusd", "bnbusd", "dogeusd", "hypeusd", "zecusd"]


def plain(x):
    """Any SDK event as JSON-able data (datetimes -> ms, decimals -> strings)."""
    if isinstance(x, datetime):
        return int(x.timestamp() * 1000)
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, (list, tuple, set)):
        return [plain(v) for v in x]
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if hasattr(x, "model_dump"):
        return plain(x.model_dump())
    if dataclasses.is_dataclass(x):
        return {f.name: plain(getattr(x, f.name)) for f in dataclasses.fields(x)}
    if hasattr(x, "value") and type(x).__module__ != "builtins":  # enum
        return plain(x.value)
    return plain(vars(x)) if hasattr(x, "__dict__") else str(x)


def row(ev) -> dict:
    d = plain(ev)
    p = d.get("payload") or {}
    pts = p.get("data") if isinstance(p.get("data"), list) else [p]
    points = [[q.get("timestamp"), q.get("full_accuracy_value") or q.get("value")] for q in pts if isinstance(q, dict)]
    return {"recv_ms": int(time.time() * 1000), "channel": d.get("topic"), "type": d.get("type"), "seq": d.get("seq"),
            "dropped": d.get("dropped"), "symbol": p.get("symbol"), "source": p.get("source"), "points": points}


class Writer:
    def __init__(self) -> None:
        self.day, self.f = None, None

    def write(self, r: dict) -> None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if day != self.day:
            if self.f:
                self.f.close()
            self.day, self.f = day, open(OUT / f"{day}.jsonl", "a", buffering=1)
        self.f.write(json.dumps(r, separators=(",", ":")) + "\n")


async def pump(client, name: str, make_spec, w: Writer, stats: dict) -> None:
    while True:
        try:
            async with await client.subscribe(make_spec()) as st:
                async for ev in st:
                    w.write(row(ev))
                    stats[name] = stats.get(name, 0) + 1
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - reconnect on anything
            print(f"{name}: {type(e).__name__}: {str(e)[:200]}; reconnecting", flush=True)
        w.write({"recv_ms": int(time.time() * 1000), "channel": name, "type": "gap"})
        await asyncio.sleep(2)


async def main_async(a) -> None:
    from polymarket.streams import CryptoPriceSpec, CryptoTwapPriceSpec

    OUT.mkdir(parents=True, exist_ok=True)
    ns = argparse.Namespace(stem="price-feed-client", shares=0, max_loss=0, max_tied=0, max_age_ms=0, max_orders=0,
                            max_errors=0, coins=[], timeframes=[], dry_run=True)
    mirror.LIVE_DIR = OUT / "_client"
    m = mirror.Mirror(ns, mirror.load_env())
    await m.connect()
    w, stats = Writer(), {}
    tasks = [asyncio.create_task(pump(m.client, "prices.crypto", lambda: CryptoPriceSpec(symbols=a.symbols, provider="chainlink"), w, stats)),
             asyncio.create_task(pump(m.client, "prices.crypto.twap", lambda: CryptoTwapPriceSpec(symbols=a.symbols, provider="chainlink"), w, stats))]
    print(f"price feed: {a.symbols} -> {OUT}", flush=True)
    last = {}
    while True:
        await asyncio.sleep(300)
        print("events/5min: " + ", ".join(f"{k} {stats.get(k, 0) - last.get(k, 0)}" for k in ("prices.crypto", "prices.crypto.twap")), flush=True)
        last = dict(stats)
        if any(t.done() for t in tasks):
            raise SystemExit("a stream task ended")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--symbols", nargs="+", default=SYMBOLS)
    asyncio.run(main_async(ap.parse_args()))
