#!/usr/bin/env python3
"""Capture other venues next to our recorder (read-only, public endpoints, no keys). Started 2026-11-30.

Why: (1) market making loses to flow that Binance does not announce: Coinbase / OKX / Bybit tops of book show whether
another venue leads; (2) Kalshi lists the same 15-minute Up/Down and hourly "above" questions as Polymarket: price
gaps between the venues; (3) Polymarket's hourly/daily "Bitcoin above K" ladders against Deribit option prices.

Streams (one folder each under --out, hourly gzip files `<UTC day>T<hour>-<process start>.jsonl.gz`, one line = `recv_ms<TAB>payload`):
  cex_coinbase, cex_okx, cex_bybit   websocket top of book, BTC and ETH, raw messages
  kalshi_markets (60 s), kalshi_book (every --poll s): 15-minute series and the hourly ladder near the money
  pm_ladder_meta (5 min), pm_ladder_book (every --poll s): Polymarket "<coin> above on <date/hour>" ladders
      and the 1h Up/Down of the same hours (slug <coin>-updown-1h-<start>, the Up token's book)
  deribit_options (60 s): book summary of all BTC and ETH options (bid, ask, mark IV, underlying)
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
KALSHI_15M = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M", "KXDOGE15M", "KXBNB15M", "KXHYPE15M", "KXZEC15M"]
KALSHI_LADDERS = ["KXBTCD", "KXETHD"]
UA = {"User-Agent": "research-capture", "Accept": "application/json"}


class Out:
    def __init__(self, root: Path):
        self.root, self.files, self.n = root, {}, {}
        self.run = int(time.time())  # in every file name: a restart never appends to a gzip stream cut off mid-way

    def write(self, stream: str, payload) -> None:
        now = time.time()
        key = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H")
        cur = self.files.get(stream)
        if cur is None or cur[0] != key:
            if cur:
                cur[1].close()
            d = self.root / stream
            d.mkdir(parents=True, exist_ok=True)
            cur = self.files[stream] = (key, gzip.open(d / f"{key}-{self.run}.jsonl.gz", "at", compresslevel=4))
        s = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
        cur[1].write(f"{int(now * 1000)}\t{s}\n")
        self.n[stream] = self.n.get(stream, 0) + 1

    def flush(self) -> None:
        for _, fh in self.files.values():
            fh.flush()


def get(url: str, data: bytes | None = None, timeout: float = 10):
    h = dict(UA)
    if data is not None:
        h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
        return json.load(r)


async def aget(url: str, data: bytes | None = None):
    return await asyncio.to_thread(get, url, data)


async def ws_loop(out: Out, stream: str, url: str, subs: list, ping: str | None, ping_s: float) -> None:
    import websockets

    while True:
        try:
            async with websockets.connect(url, ping_interval=20, max_size=2**22) as ws:
                for s in subs:
                    await ws.send(json.dumps(s))
                out.write(stream, {"event": "open"})
                last = time.time()
                while True:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=ping_s)
                        out.write(stream, msg if isinstance(msg, str) else msg.decode("utf-8", "replace"))
                    except asyncio.TimeoutError:
                        pass
                    if ping and time.time() - last > ping_s:
                        await ws.send(ping)
                        last = time.time()
        except Exception as e:  # noqa: BLE001 - reconnect on anything
            out.write(stream, {"event": "closed", "error": f"{type(e).__name__}: {e}"[:200]})
            await asyncio.sleep(3)


async def kalshi(out: Out, poll: float) -> None:
    tickers: list[str] = []
    ref: dict[str, float] = {}  # "BTC" / "ETH" -> a recent spot (the current 15-minute market's strike)
    listed = 0.0
    while True:
        try:
            if time.time() - listed > 60:
                new = []
                for s in KALSHI_15M + KALSHI_LADDERS:
                    d = await aget(f"{KALSHI}/markets?series_ticker={s}&status=open&limit=200")
                    ms = d.get("markets", [])
                    out.write("kalshi_markets", {"series": s, "markets": ms})
                    if s in KALSHI_LADDERS and ms:  # the next two expiries, the 12 strikes nearest the spot
                        spot = ref.get(s[2:5])
                        for c in sorted({m["close_time"] for m in ms})[:2]:
                            grp = [m for m in ms if m["close_time"] == c and m.get("floor_strike") is not None]
                            if spot is None and grp:
                                spot = sorted(float(m["floor_strike"]) for m in grp)[len(grp) // 2]
                            grp.sort(key=lambda m: abs(float(m["floor_strike"]) - spot))
                            new += [m["ticker"] for m in grp[:12]]
                    else:
                        new += [m["ticker"] for m in ms[:2]]
                        if ms and ms[0].get("floor_strike") is not None:
                            ref[s[2:5]] = float(ms[0]["floor_strike"])  # the 15-minute market's strike ~ spot
                    await asyncio.sleep(0.15)
                tickers, listed = new, time.time()
            t0 = time.time()
            for t in tickers:
                try:
                    out.write("kalshi_book", {"ticker": t, "book": (await aget(f"{KALSHI}/markets/{t}/orderbook?depth=5"))})
                except Exception as e:  # noqa: BLE001
                    out.write("kalshi_book", {"ticker": t, "error": f"{type(e).__name__}: {e}"[:120]})
                await asyncio.sleep(0.12)
            await asyncio.sleep(max(0.5, poll - (time.time() - t0)))
        except Exception as e:  # noqa: BLE001
            out.write("kalshi_markets", {"error": f"{type(e).__name__}: {e}"[:200]})
            await asyncio.sleep(10)


def ladder_slugs(now: datetime) -> list[str]:
    """Polymarket ladder event slugs: the next 3 hourly ("...-2pm-et") and today's + tomorrow's daily, BTC and ETH."""
    out = []
    et = now - timedelta(hours=5)  # ET in winter
    for coin in ("bitcoin", "ethereum"):
        for h in range(1, 4):
            t = (et + timedelta(hours=h)).replace(minute=0, second=0, microsecond=0)
            hh = t.hour % 12 or 12
            out.append(f"{coin}-above-on-{t.strftime('%B').lower()}-{t.day}-{t.year}-{hh}{'am' if t.hour < 12 else 'pm'}-et")
        for dd in range(0, 2):
            t = et + timedelta(days=dd)
            out.append(f"{coin}-above-on-{t.strftime('%B').lower()}-{t.day}-{t.year}")
    return out


async def pm_ladders(out: Out, poll: float) -> None:
    tokens: dict[str, dict] = {}
    listed = 0.0
    while True:
        try:
            if time.time() - listed > 300:
                tokens = {}
                for slug in ladder_slugs(datetime.now(timezone.utc)):
                    try:
                        ev = await aget(f"https://gamma-api.polymarket.com/events?slug={urllib.parse.quote(slug)}")
                    except Exception:  # noqa: BLE001
                        continue
                    for e in ev or []:
                        ms = [{"slug": m.get("slug"), "question": m.get("question"), "tokens": m.get("clobTokenIds"),
                               "end": m.get("endDate"), "closed": m.get("closed"), "group": m.get("groupItemTitle"),
                               "fee": m.get("feeSchedule") or m.get("takerBaseFee")} for m in e.get("markets", [])]
                        out.write("pm_ladder_meta", {"event": slug, "markets": ms})
                        for m in ms:
                            if m["tokens"] and not m["closed"]:
                                tokens[json.loads(m["tokens"])[0]] = {"slug": m["slug"]}
                hr = int(time.time()) // 3600 * 3600  # the 1h Up/Down of this and the next hour (same hour as a ladder)
                for coin in ("btc", "eth"):
                    for h in (hr, hr + 3600):
                        slug = f"{coin}-updown-1h-{h}"
                        try:
                            ev = await aget(f"https://gamma-api.polymarket.com/events?slug={slug}")
                            m = ev[0]["markets"][0]
                            ups = json.loads(m["clobTokenIds"])
                            out.write("pm_ladder_meta", {"event": slug, "markets": [{"slug": slug, "tokens": m["clobTokenIds"],
                                                                                    "end": m.get("endDate")}]})
                            tokens[ups[0]] = {"slug": slug}
                        except Exception:  # noqa: BLE001
                            pass
                listed = time.time()
            t0 = time.time()
            ids = list(tokens)
            for i in range(0, len(ids), 50):
                body = json.dumps([{"token_id": t} for t in ids[i:i + 50]]).encode()
                books = await aget("https://clob.polymarket.com/books", body)
                for b in books or []:
                    out.write("pm_ladder_book", {"slug": tokens.get(b.get("asset_id"), {}).get("slug"), "ts": b.get("timestamp"),
                                                 "bids": sorted(b.get("bids", []), key=lambda x: -float(x["price"]))[:5],
                                                 "asks": sorted(b.get("asks", []), key=lambda x: float(x["price"]))[:5]})
            await asyncio.sleep(max(0.5, poll - (time.time() - t0)))
        except Exception as e:  # noqa: BLE001
            out.write("pm_ladder_meta", {"error": f"{type(e).__name__}: {e}"[:200]})
            await asyncio.sleep(10)


async def deribit(out: Out) -> None:
    while True:
        for cur in ("BTC", "ETH"):
            try:
                d = await aget(f"https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={cur}&kind=option")
                rows = [[x["instrument_name"], x.get("bid_price"), x.get("ask_price"), x.get("mark_price"), x.get("mark_iv"),
                         x.get("underlying_price"), x.get("open_interest")] for x in d.get("result", [])]
                out.write("deribit_options", {"currency": cur, "rows": rows})
            except Exception as e:  # noqa: BLE001
                out.write("deribit_options", {"currency": cur, "error": f"{type(e).__name__}: {e}"[:200]})
        await asyncio.sleep(60)


async def main_async(a) -> None:
    out = Out(Path(a.out))
    tasks = [
        ws_loop(out, "cex_coinbase", "wss://ws-feed.exchange.coinbase.com",
                [{"type": "subscribe", "product_ids": ["BTC-USD", "ETH-USD"], "channels": ["ticker"]}], None, 30),
        ws_loop(out, "cex_okx", "wss://ws.okx.com:8443/ws/v5/public",
                [{"op": "subscribe", "args": [{"channel": "bbo-tbt", "instId": i} for i in
                                              ("BTC-USDT", "ETH-USDT", "BTC-USDT-SWAP", "ETH-USDT-SWAP")]}], "ping", 20),
        ws_loop(out, "cex_bybit", "wss://stream.bybit.com/v5/public/linear",
                [{"op": "subscribe", "args": ["orderbook.1.BTCUSDT", "orderbook.1.ETHUSDT"]}], '{"op":"ping"}', 20),
        kalshi(out, a.poll), pm_ladders(out, a.poll), deribit(out),
    ]

    async def stats():
        last = {}
        n = 0
        while True:
            await asyncio.sleep(15)
            out.flush()
            n += 1
            if n % 20:
                continue
            print("rows/5min: " + ", ".join(f"{k} {v - last.get(k, 0)}" for k, v in sorted(out.n.items())), flush=True)
            last = dict(out.n)

    await asyncio.gather(*tasks, stats())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="/opt/polytrader/live/venues")
    ap.add_argument("--poll", type=float, default=5.0)
    asyncio.run(main_async(ap.parse_args()))
