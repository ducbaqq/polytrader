#!/usr/bin/env python3
"""Time a resting (post-only) order on the live exchange, without trading (user OK 2026-12-15, after the NEX switch).

Every --every seconds: a post-only BUY of --size shares at 0.01 on the Up token of one market, rotating through
--series, then a cancel as soon as the answer is back. It is sent only when the best bid is at least --min-bid, so
the order rests far below the market and cannot match unless the price falls to 0.01 within the few hundred
milliseconds it lives (worst case --size x 0.01 = $0.05). One JSON line per probe in
/opt/polytrader/live/hold-probe/post_probes.jsonl:

  t_ms, series, slug, left_s, best_bid, ping_ms (authenticated read just before), sign_ms (local signing),
  place_ms (post -> answer), cancel_ms (cancel -> answer), status, matched (shares; anything above 0 stops the probe)

An order that cannot be cancelled after four tries, or any fill, stops the probe with a Telegram message.

  post_probe.py [--every 5] [--hours 2] [--series btc-5m eth-5m btc-15m eth-15m]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hold_probe as hp  # noqa: E402
import mirror  # noqa: E402

PRICE = "0.01"


async def cancel(client, oid: str, rec: dict) -> bool:
    for attempt in range(4):
        try:
            await client.cancel_order(order_id=oid)
            return True
        except Exception as e:  # noqa: BLE001
            rec["cancel_error"] = f"{type(e).__name__}: {str(e)[:160]}"
            if any(x in rec["cancel_error"].lower() for x in ("not found", "already", "matched", "canceled")):
                return True
            await asyncio.sleep(0.25 * (attempt + 1))
    return False


async def main_async(a) -> int:
    hp.OUT.mkdir(parents=True, exist_ok=True)
    env = mirror.load_env()
    ns = argparse.Namespace(stem="post-probe-client", shares=0, max_loss=0, max_tied=0, max_age_ms=0, max_orders=0,
                            max_errors=0, coins=[], timeframes=[], dry_run=True)
    mirror.LIVE_DIR = hp.OUT / "_client"
    m = mirror.Mirror(ns, env)
    await m.connect()
    client = m.client
    log = open(hp.OUT / "post_probes.jsonl", "a", buffering=1)
    cache: dict[str, dict] = {}
    stop_at = time.time() + a.hours * 3600
    i = errors = 0
    print(f"post probe: every {a.every} s for {a.hours} h on {a.series}, {a.size} shares at {PRICE}", flush=True)
    while time.time() < stop_at:
        series = a.series[i % len(a.series)]
        i += 1
        t = time.time()
        rec = {"t_ms": int(t * 1000), "series": series}
        oid = None
        try:
            found = await hp.find_market(series, t)
            if not found:
                raise RuntimeError("no open market")
            slug, end = found
            rec.update(slug=slug, left_s=int(end - t))
            if end - t < a.min_left:
                raise RuntimeError("too close to the market's end")
            if slug not in cache:
                cache[slug] = await hp.market_ids(client, slug)
                # the SDK reads a token's settings before its first order: load them now (signed locally, not posted)
                await client.create_limit_order(asset_id=cache[slug]["up"], price=PRICE, size=str(a.size), side="BUY",
                                                post_only=True)
                for old in [s for s in cache if s != slug and s.rsplit("-", 1)[0] == slug.rsplit("-", 1)[0]][:-2]:
                    cache.pop(old, None)
            up = cache[slug]["up"]
            book = await client.get_order_book(asset_id=up)
            bids = sorted((float(x.price) for x in (book.bids or [])), reverse=True)
            rec["best_bid"] = bids[0] if bids else None
            if not bids or bids[0] < a.min_bid:  # no order of any kind before this check
                raise RuntimeError("no bid, or bid too low to probe safely")
            t0 = time.perf_counter()
            await client.get_balance_allowance(asset_type="COLLATERAL")
            t1 = time.perf_counter()
            signed = await client.create_limit_order(asset_id=up, price=PRICE, size=str(a.size), side="BUY", post_only=True)
            t2 = time.perf_counter()
            r = await client.post_order(signed)
            t3 = time.perf_counter()
            rec.update(ping_ms=round((t1 - t0) * 1e3, 1), sign_ms=round((t2 - t1) * 1e3, 1), place_ms=round((t3 - t2) * 1e3, 1),
                       resp_type=type(r).__name__, status=str(getattr(r, "status", "")))
            oid = str(getattr(r, "order_id", "") or getattr(r, "id", "") or "")
            if not oid:
                rec["message"] = str(getattr(r, "message", "") or getattr(r, "error", "") or "")[:200]
                raise RuntimeError("order not accepted")
            t4 = time.perf_counter()
            done = await cancel(client, oid, rec)
            rec["cancel_ms"] = round((time.perf_counter() - t4) * 1e3, 1)
            if not done:
                log.write(json.dumps(rec) + "\n")
                m.telegram(f"post probe: order {oid[:18]} on {slug} could not be cancelled (5 shares at 0.01): probe stopped")
                return 1
            if i % 20 == 1 or "cancel_error" in rec:  # now and then, and after an odd cancel, confirm nothing matched
                st = await client.get_order(order_id=oid)
                rec["matched"] = float(getattr(st, "size_matched", 0) or 0)
                if rec["matched"]:
                    log.write(json.dumps(rec) + "\n")
                    m.telegram(f"post probe FILLED {rec['matched']} shares of {slug} at 0.01: probe stopped")
                    return 1
            errors = 0
        except Exception as e:  # noqa: BLE001
            rec["skipped"] = f"{type(e).__name__}: {str(e)[:160]}"
            if not any(x in rec["skipped"] for x in ("probe safely", "no open market", "too close")):
                errors += 1
            if oid:  # accepted but something failed afterwards: never leave it resting
                await cancel(client, oid, rec)
            if errors >= 5:
                log.write(json.dumps(rec) + "\n")
                print(f"post probe: 5 errors in a row, last: {rec['skipped']}", flush=True)
                return 1
        log.write(json.dumps(rec) + "\n")
        await asyncio.sleep(max(1.0, a.every - (time.time() - t)))
    print("post probe: done", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--every", type=float, default=5)
    ap.add_argument("--hours", type=float, default=2)
    ap.add_argument("--size", type=float, default=5, help="shares (the market minimum)")
    ap.add_argument("--min-bid", type=float, default=0.10, help="skip a probe when the best bid is below this (or absent)")
    ap.add_argument("--min-left", type=float, default=60, help="skip a probe this close (s) to the market's end")
    ap.add_argument("--series", nargs="+", default=["btc-5m", "eth-5m", "btc-15m", "eth-15m"])
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
