#!/usr/bin/env python3
"""Measure how long Polymarket takes to answer a marketable order, without trading.

Every --every seconds it sends a fill-and-kill BUY of $1 with a limit of 0.01 on the Up token of one market, rotating
through --series. The order cannot match (it is skipped when the best ask is below --min-ask or the market ends
within --min-left seconds), so it costs nothing; Polymarket still holds it like any taker order before answering "no orders found to match". The round trip
of that POST, minus the plain API round trip measured just before it, is the hold. One JSON line per probe in
/opt/polytrader/live/hold-probe/probes.jsonl:

  t_ms, slug, series, left_s (seconds to the market's end), best_ask, ping_ms (authenticated read just before),
  rt_ms (the order's round trip), first (the first probe of a token: ~75 ms of SDK lookups included), outcome ("no match" / "FILLED" / the error text), itode (Polymarket's taker-delay flag)

Stops by itself after --hours. If a probe ever fills, it stops at once and says so on Telegram.
Same environment and keys as mirror.py (it reuses its client setup); it never touches mirror.py's state.

  hold_probe.py [--every 15] [--hours 24] [--series btc-5m eth-5m sol-5m btc-15m eth-15m btc-1h btc-4h]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror  # noqa: E402

STEP = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}
OUT = mirror.LIVE_DIR / "hold-probe"


def current_slug(series: str, t: float) -> tuple[str, int] | None:
    coin, tf = series.split("-")
    step = STEP[tf]
    start = int(t) // step * step
    if tf in ("5m", "15m"):
        return f"{coin}-updown-{tf}-{start}", start + step
    return None  # 1h / 4h slugs are not start-stamped the same way: resolved through Gamma (see `find_market`)


async def find_market(series: str, t: float) -> tuple[str, int] | None:
    """The open market of a series: 5m/15m by arithmetic, longer ones from Gamma's event list for the series."""
    got = current_slug(series, t)
    if got:
        return got
    coin, tf = series.split("-")
    names = {"1h": f"{coin}-up-or-down-hourly", "4h": f"{coin}-up-or-down-4h"}
    url = f"https://gamma-api.polymarket.com/events?series_slug={names[tf]}&closed=false&limit=20"
    events = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(url, timeout=10)))
    best = None
    for e in events:
        m = (e.get("markets") or [{}])[0]
        end = m.get("endDate") or e.get("endDate")
        if not end or not m.get("slug"):
            continue
        end_s = int(time.mktime(time.strptime(end[:19], "%Y-%m-%dT%H:%M:%S"))) - time.timezone
        if end_s > t + 120 and (best is None or end_s < best[1]):
            best = (m["slug"], end_s)
    return best


async def market_ids(client, slug: str) -> dict:
    m = await client.get_market(slug=slug)
    v2 = getattr(m, "version", None) == "v2"
    up = m.outcomes.yes
    return {"up": str(up.position_id if v2 else up.token_id), "condition_id": str(getattr(m, "condition_id", "") or "")}


async def itode(condition_id: str) -> bool | None:
    if not condition_id:
        return None
    try:
        url = f"https://clob.polymarket.com/clob-markets/{condition_id}"
        d = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(url, timeout=10)))
        return bool(d.get("itode"))
    except Exception:  # noqa: BLE001 - the flag is extra information
        return None


async def main_async(a) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    env = mirror.load_env()
    ns = argparse.Namespace(stem="hold-probe-client", shares=0, max_loss=0, max_tied=0, max_age_ms=0, max_orders=0,
                            max_errors=0, coins=[], timeframes=[], dry_run=True)
    mirror.LIVE_DIR = OUT / "_client"
    m = mirror.Mirror(ns, env)
    await m.connect()
    client = m.client
    log = open(OUT / "probes.jsonl", "a", buffering=1)
    cache: dict[str, dict] = {}
    stop_at = time.time() + a.hours * 3600
    i = 0
    print(f"hold probe: every {a.every} s for {a.hours} h on {a.series}", flush=True)
    while time.time() < stop_at:
        series = a.series[i % len(a.series)]
        i += 1
        t = time.time()
        rec = {"t_ms": int(t * 1000), "series": series}
        try:
            found = await find_market(series, t)
            if not found:
                raise RuntimeError("no open market")
            slug, end = found
            rec.update(slug=slug, left_s=int(end - t))
            if end - t < a.min_left:
                raise RuntimeError("too close to the market's end")
            if slug not in cache:
                ids = await market_ids(client, slug)
                ids["itode"] = await itode(ids["condition_id"])
                ids["first"] = True  # the SDK reads a token's settings before its first order: ~75 ms extra
                cache[slug] = ids
                for old in [s for s in cache if s != slug and s.rsplit("-", 1)[0] == slug.rsplit("-", 1)[0]][:-2]:  # same series
                    cache.pop(old, None)
            ids = cache[slug]
            rec["itode"] = ids["itode"]
            if ids.pop("first", False):
                rec["first"] = True
            book = await client.get_order_book(asset_id=ids["up"])
            asks = sorted(float(x.price) for x in (book.asks or []))
            rec["best_ask"] = asks[0] if asks else None
            # No order of any kind before this check. (A warm-up order placed ahead of it bought 100 shares at 0.01
            # on 2026-11-29: $1 lost.)
            if not asks or asks[0] < a.min_ask:
                raise RuntimeError("no ask, or ask too low to probe safely")
            t0 = time.perf_counter()
            await client.get_balance_allowance(asset_type="COLLATERAL")
            rec["ping_ms"] = int((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            try:
                r = await client.place_market_order(asset_id=ids["up"], side="BUY", amount="1.00", max_price="0.01",
                                                    order_type="FAK")
                rec["rt_ms"] = int((time.perf_counter() - t0) * 1000)
                got = float(getattr(r, "taking_amount", 0) or 0)
                rec["outcome"] = "FILLED" if got else f"accepted {getattr(r, 'status', '')}"
                if got:
                    log.write(json.dumps(rec) + "\n")
                    m.telegram(f"hold probe FILLED {got} shares of {slug} at <= 0.01 (cost <= $1): probe stopped")
                    return 1
            except Exception as e:  # noqa: BLE001
                rec["rt_ms"] = int((time.perf_counter() - t0) * 1000)
                text = str(e)
                rec["outcome"] = "no match" if "no orders found to match" in text else f"{type(e).__name__}: {text[:120]}"
        except SystemExit:
            raise
        except Exception as e:  # noqa: BLE001
            rec["skipped"] = f"{type(e).__name__}: {str(e)[:120]}"
        log.write(json.dumps(rec) + "\n")
        await asyncio.sleep(max(1.0, a.every - (time.time() - t)))
    print("hold probe: done", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--every", type=float, default=15)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--min-ask", type=float, default=0.10, help="skip a probe when the best ask is below this (or absent)")
    ap.add_argument("--min-left", type=float, default=60, help="skip a probe this close (s) to the market's end")
    ap.add_argument("--series", nargs="+", default=["btc-5m", "eth-5m", "sol-5m", "btc-15m", "eth-15m", "btc-1h", "btc-4h"])
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
