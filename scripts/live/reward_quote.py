#!/usr/bin/env python3
"""Liquidity-reward test: keep one minimum-size post-only bid on each outcome of ONE market, inside its reward band.

Purpose (docs/research/liquidity-rewards.md): read what Polymarket actually pays for a two-sided quote in a market
nobody else quotes. Real orders, resting only (post-only, never marketable). Same keys and client as mirror.py.

Each `--interval` s: read the book, take the midpoint of the best bid and ask that are not ours, and keep
  a bid for Yes at mid - d and a bid for No at (1 - mid) - d,   d = --frac x the market's reward max spread,
replacing an order when its target moved by a tick or more. A bid for No at q is an ask for Yes at 1 - q.

Stops (cancel everything, Telegram, exit): --hours elapsed, a `HALT` file in the state folder, 5 errors in a row, or
spent more than --max-usd. A side that got filled (holding >= half the size) is not quoted again; the other side
stays (if it fills too, the pair is worth $1 and cost less). Nothing is ever sold or bought at the market.

  reward_quote.py --slug <market slug> [--size 20] [--frac 0.5] [--hours 24] [--max-usd 25] [--dry-run]
State and log: /opt/polytrader/live/reward-quote/<slug>/log.jsonl
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import signal
import time
from decimal import Decimal
from pathlib import Path

import mirror

ROOT = Path("/opt/polytrader/live/reward-quote")


def f(x) -> float:
    return float(Decimal(str(x)))


def targets(bids, asks, ours: dict, v: float, frac: float, tick: float):
    """(yes_bid, no_bid, mid) from the Yes book [(px, size)], leaving out our own resting sizes; None if no mid."""
    def best(levels, own_px, top):
        for px, sz in sorted(levels, reverse=top):
            if own_px is not None and abs(px - own_px) < 1e-9:
                sz -= ours.get("rem", {}).get(own_px, 0.0)
            if sz > 1e-6:
                return px
        return None
    bb = best(bids, ours.get("yes"), True)
    ba = best(asks, None if ours.get("no") is None else round(1 - ours["no"], 6), False)
    if bb is None or ba is None or ba <= bb:
        return None
    mid = (bb + ba) / 2
    d = frac * v
    fl = lambda x: round(math.floor(x / tick + 1e-9) * tick, 6)  # noqa: E731
    y, n = fl(mid - d), fl((1 - mid) - d)
    if not (0 < y < 1 and 0 < n < 1) or y >= ba or (1 - n) <= bb:
        return None
    return y, n, mid


class Quoter:
    def __init__(self, a, env):
        self.a, self.env = a, env
        self.dir = ROOT / a.slug
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = open(self.dir / "log.jsonl", "a", buffering=1)
        ns = argparse.Namespace(stem="reward-quote-client", shares=0, max_loss=0, max_tied=0, max_age_ms=0,
                                max_orders=0, max_errors=0, coins=[], timeframes=[], dry_run=True)
        mirror.LIVE_DIR = self.dir / "_client"
        self.m = mirror.Mirror(ns, env)
        self.orders: dict[str, dict] = {}  # side ("yes" | "no") -> {id, px}
        self.stop = False

    def write(self, **kw) -> None:
        self.log.write(json.dumps({"t": int(time.time()), **kw}, default=str) + "\n")

    async def setup(self) -> None:
        await self.m.connect()
        c = self.c = self.m.client
        mk = await c.get_market(slug=self.a.slug)
        v2 = getattr(mk, "version", None) == "v2"
        y, n = mk.outcomes.yes, mk.outcomes.no
        self.tok = {"yes": str(y.token_id), "no": str(n.token_id)}
        self.asset = {"yes": str(y.position_id if v2 else y.token_id), "no": str(n.position_id if v2 else n.token_id)}
        self.asset_type = "CONDITIONAL-V2" if v2 else "CONDITIONAL"
        rw = None
        async for page in c.list_reward_markets(page_size=100, query=self.a.slug.replace("-", " ")[:40]):
            for it in getattr(page, "items", page):
                if it.market_slug == self.a.slug:
                    rw = it
            break
        self.v = (self.a.max_spread if self.a.max_spread else f(rw.rewards_max_spread)) / 100.0
        self.min_size = self.a.min_size if self.a.min_size else f(rw.rewards_min_size)
        if self.a.size < self.min_size:
            raise SystemExit(f"--size {self.a.size} is below the market's reward minimum {self.min_size}")
        self.cash0 = await self.m.get_cash()
        self.write(event="start", slug=self.a.slug, v=self.v, min_size=self.min_size, size=self.a.size, cash=self.cash0,
                   dry=self.a.dry_run)
        print(f"reward quote {self.a.slug}: band +-{self.v:.3f}, min size {self.min_size}, size {self.a.size}, "
              f"cash ${self.cash0:.2f}{' (dry run)' if self.a.dry_run else ''}", flush=True)

    async def held(self, side: str) -> float:
        b = await self.c.get_balance_allowance(asset_type=self.asset_type, asset_id=self.asset[side])
        return float(Decimal(str(b.balance)) / Decimal(10**6))

    async def cancel(self, side: str) -> None:
        o = self.orders.pop(side, None)
        if o and not self.a.dry_run:
            try:
                await self.c.cancel_order(order_id=o["id"])
            except Exception as e:  # noqa: BLE001 - already filled or gone
                self.write(event="cancel_error", side=side, error=f"{type(e).__name__}: {e}"[:200])

    async def cancel_all(self) -> None:
        for s in list(self.orders):
            await self.cancel(s)

    async def step(self) -> None:
        book = await self.c.get_order_book(token_id=self.tok["yes"])
        tick = f(getattr(book, "tick_size", None) or 0.01)
        bids = [(f(x.price), f(x.size)) for x in book.bids]
        asks = [(f(x.price), f(x.size)) for x in book.asks]
        raw_bids, raw_asks = list(bids), list(asks)
        rem = {}
        if "yes" in self.orders:
            rem[self.orders["yes"]["px"]] = self.a.size
        ours = {"yes": self.orders.get("yes", {}).get("px"), "no": self.orders.get("no", {}).get("px"), "rem": rem}
        if "no" in self.orders:  # our No bid shows as a Yes ask at 1 - px
            asks = [(px, sz - (self.a.size if abs(px - (1 - self.orders["no"]["px"])) < 1e-9 else 0)) for px, sz in asks]
            asks = [(px, sz) for px, sz in asks if sz > 1e-6]
            ours["no"] = None
        t = targets(bids, asks, ours, self.v, self.a.frac, tick)
        # Polymarket scores against the book's own midpoint, ours included. An order whose distance from that
        # midpoint is still between 0.25 and 0.8 of the band stays where it is: re-centring on every move of the
        # other quotes made another bot and this one chase each other (2026-11-30).
        keep = set()
        if raw_bids and raw_asks:
            amid = (max(raw_bids)[0] + min(raw_asks)[0]) / 2
            for side in ("yes", "no"):
                o = self.orders.get(side)
                if o:
                    dist = amid - o["px"] if side == "yes" else (1 - o["px"]) - amid
                    if 0.25 * self.v <= dist <= 0.8 * self.v:
                        keep.add(side)
        have = {s: await self.held(s) for s in ("yes", "no")}
        cash = await self.m.get_cash()
        spent = self.cash0 - cash
        self.write(event="tick", mid=t and t[2], target=t and t[:2], have=have, cash=cash,
                   orders={s: o["px"] for s, o in self.orders.items()}, keep=sorted(keep),
                   book=[raw_bids and max(raw_bids)[0], raw_asks and min(raw_asks)[0]])
        if spent > self.a.max_usd:
            raise SystemExit(f"spent ${spent:.2f}, over --max-usd {self.a.max_usd}")
        for i, side in enumerate(("yes", "no")):
            if have[side] >= self.a.size / 2:  # filled: this side is done
                if side in self.orders:
                    await self.cancel(side)
                if not getattr(self, f"told_{side}", False):
                    setattr(self, f"told_{side}", True)
                    self.m.telegram(f"reward test {self.a.slug}: {side.upper()} bid filled ({have[side]:.0f} shares). "
                                    f"That side is no longer quoted.")
                continue
            if t is None:
                if side not in keep:
                    await self.cancel(side)
                continue
            if side in keep:
                continue
            px = t[i]
            other = self.orders.get("no" if side == "yes" else "yes")
            if other:  # never cross our own kept order on the other outcome (Polymarket rejects it: 12-01 05:39 stop)
                px = min(px, round(1 - other["px"] - tick, 6))
            cur = self.orders.get(side)
            if cur and abs(cur["px"] - px) < tick - 1e-9:
                continue
            await self.cancel(side)
            if self.a.dry_run:
                self.orders[side] = {"id": "dry", "px": px}
                continue
            r = await self.c.place_limit_order(asset_id=self.asset[side], price=str(px), size=str(self.a.size),
                                               side="BUY", post_only=True)
            oid = getattr(r, "order_id", None) or getattr(r, "id", None)
            self.write(event="place", side=side, px=px, resp=type(r).__name__, order_id=oid,
                       msg=str(getattr(r, "message", "") or getattr(r, "error", ""))[:200])
            if oid and type(r).__name__ == "AcceptedOrder":
                self.orders[side] = {"id": str(oid), "px": px}

    async def scoring(self) -> None:
        for side, o in self.orders.items():
            if o["id"] == "dry":
                continue
            try:
                s = await self.c.get_order_scoring(order_id=o["id"])
                self.write(event="scoring", side=side, px=o["px"], scoring=str(s)[:120])
            except Exception as e:  # noqa: BLE001
                self.write(event="scoring_error", error=f"{type(e).__name__}: {e}"[:200])

    async def run(self) -> int:
        await self.setup()
        end, errs, n, why = time.time() + self.a.hours * 3600, 0, 0, "time is up"
        try:
            while time.time() < end and not self.stop:
                if (self.dir / "HALT").exists():
                    why = "HALT file"
                    break
                try:
                    await self.step()
                    errs = 0
                    if n % 20 == 1:
                        await self.scoring()
                except SystemExit as e:
                    why = str(e)
                    break
                except Exception as e:  # noqa: BLE001
                    errs += 1
                    self.write(event="error", error=f"{type(e).__name__}: {e}"[:300])
                    print(f"error {errs}: {type(e).__name__}: {str(e)[:200]}", flush=True)
                    if errs >= 5:
                        why = "5 errors in a row"
                        break
                n += 1
                await asyncio.sleep(self.a.interval)
            if self.stop:
                why = "stopped (signal)"
        finally:
            await self.cancel_all()
            have = {s: await self.held(s) for s in ("yes", "no")}
            cash = await self.m.get_cash()
            self.write(event="stop", why=why, have=have, cash=cash)
            self.m.telegram(f"reward test {self.a.slug} ended: {why}. Cash ${cash:.2f} (start ${self.cash0:.2f}), "
                            f"holding Yes {have['yes']:.0f} / No {have['no']:.0f}. Orders cancelled.")
            print(f"stopped: {why}; cash {cash:.2f}, holding {have}", flush=True)
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--slug", required=True)
    ap.add_argument("--size", type=float, default=20)
    ap.add_argument("--frac", type=float, default=0.5)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--interval", type=float, default=30)
    ap.add_argument("--max-usd", type=float, default=25)
    ap.add_argument("--max-spread", type=float, default=0, help="reward max spread in cents (default: from the API)")
    ap.add_argument("--min-size", type=float, default=0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    q = Quoter(a, mirror.load_env())
    loop = asyncio.new_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: setattr(q, "stop", True))
    return loop.run_until_complete(q.run())


if __name__ == "__main__":
    raise SystemExit(main())
