#!/usr/bin/env python3
"""Does the taker hold apply to the "<coin> above K" ladders? A few unmatchable timing probes (user OK 2026-11-30).

Same probe as hold_probe.py ($1 FAK BUY at max price 0.01, sent only when the best ask is >= 0.10, so it cannot
match), on the Yes token of the near-the-money strike of the current hourly and the next daily BTC ladder, alternating
with btc-5m (held) and btc-4h (no hold) as controls. Stops at once if anything fills.
Output: /opt/polytrader/live/hold-probe/ladder_probes.jsonl
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import hold_probe as hp
import mirror


def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research"}), timeout=10))


def ladder_slugs() -> dict[str, str]:
    et = datetime.now(timezone.utc) - timedelta(hours=5)
    t = et.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    hh = t.hour % 12 or 12
    d = et + timedelta(days=1 if et.hour >= 11 else 0)
    return {"ladder-1h": f"bitcoin-above-on-{t.strftime('%B').lower()}-{t.day}-{t.year}-{hh}{'am' if t.hour < 12 else 'pm'}-et",
            "ladder-1d": f"bitcoin-above-on-{d.strftime('%B').lower()}-{d.day}-{d.year}"}


async def ladder_market(client, event_slug: str) -> dict | None:
    """The strike whose Yes ask is nearest 0.5 (and >= 0.10): {slug, up, condition_id, itode, best_ask}."""
    ev = await asyncio.to_thread(get, f"https://gamma-api.polymarket.com/events?slug={event_slug}")
    best = None
    for m in (ev[0]["markets"] if ev else []):
        if m.get("closed"):
            continue
        ids = await hp.market_ids(client, m["slug"])
        book = await client.get_order_book(asset_id=ids["up"])
        asks = sorted(float(x.price) for x in (book.asks or []))
        if asks and 0.15 <= asks[0] <= 0.9 and (best is None or abs(asks[0] - 0.5) < abs(best["best_ask"] - 0.5)):
            best = {"slug": m["slug"], **ids, "best_ask": asks[0], "end": m.get("endDate")}
    if best:
        best["itode"] = await hp.itode(best["condition_id"])
    return best


async def probe(client, ids: dict, rec: dict, min_ask: float) -> bool:
    book = await client.get_order_book(asset_id=ids["up"])
    asks = sorted(float(x.price) for x in (book.asks or []))
    rec["best_ask"] = asks[0] if asks else None
    if not asks or asks[0] < min_ask:
        rec["outcome"] = "skipped: no ask, or ask too low to probe safely"
        return False
    t0 = time.perf_counter()
    await client.get_balance_allowance(asset_type="COLLATERAL")
    rec["ping_ms"] = int((time.perf_counter() - t0) * 1000)
    t0 = time.perf_counter()
    try:
        r = await client.place_market_order(asset_id=ids["up"], side="BUY", amount="1.00", max_price="0.01", order_type="FAK")
        rec["rt_ms"] = int((time.perf_counter() - t0) * 1000)
        got = float(getattr(r, "taking_amount", 0) or 0)
        rec["outcome"] = "FILLED" if got else f"accepted {getattr(r, 'status', '')}"
        return bool(got)
    except Exception as e:  # noqa: BLE001 - "no match" is the expected answer
        rec["rt_ms"] = int((time.perf_counter() - t0) * 1000)
        rec["outcome"] = (str(e) or type(e).__name__)[:80]
        return False


async def main_async(a) -> int:
    hp.OUT.mkdir(parents=True, exist_ok=True)
    ns = argparse.Namespace(stem="ladder-probe-client", shares=0, max_loss=0, max_tied=0, max_age_ms=0, max_orders=0,
                            max_errors=0, coins=[], timeframes=[], dry_run=True)
    mirror.LIVE_DIR = hp.OUT / "_client"
    m = mirror.Mirror(ns, mirror.load_env())
    await m.connect()
    client = m.client
    log = open(hp.OUT / "ladder_probes.jsonl", "a", buffering=1)
    targets: dict[str, dict] = {}
    for name, ev in ladder_slugs().items():
        mk = await ladder_market(client, ev)
        print(name, ev, "->", mk and (mk["slug"], mk["best_ask"], "itode", mk["itode"]), flush=True)
        if mk:
            targets[name] = mk
    for series in ("btc-5m", "btc-4h"):
        targets[series] = {}
    for i in range(a.rounds):
        for name in list(targets):
            rec = {"t_ms": int(time.time() * 1000), "series": name, "round": i}
            try:
                if name.startswith("btc-"):
                    slug, end = await hp.find_market(name, time.time())
                    if end - time.time() < 60:
                        continue
                    if targets[name].get("slug") != slug:
                        targets[name] = {"slug": slug, **(await hp.market_ids(client, slug)), "first": True}
                ids = targets[name]
                rec["slug"] = ids["slug"]
                rec["first"] = bool(ids.pop("first", i == 0))
                if await probe(client, ids, rec, a.min_ask):
                    log.write(json.dumps(rec) + "\n")
                    m.telegram(f"ladder probe FILLED on {ids['slug']} (cost <= $1): stopped")
                    return 1
            except Exception as e:  # noqa: BLE001
                rec["outcome"] = f"error {type(e).__name__}: {e}"[:120]
            log.write(json.dumps(rec) + "\n")
            await asyncio.sleep(a.every)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rounds", type=int, default=15)
    ap.add_argument("--every", type=float, default=3.0)
    ap.add_argument("--min-ask", type=float, default=0.10)
    raise SystemExit(asyncio.run(main_async(ap.parse_args())))
