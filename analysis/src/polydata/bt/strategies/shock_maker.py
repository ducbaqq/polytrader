"""shock-maker: btc-shock-alts' trigger and fair value, entered with a resting (post-only) bid instead of a take.

Polymarket holds marketable orders 0.2-3 s after a shock, so the taker version cannot reach the stale quote
(docs/strategies/btc-shock-alts.md). Post-only orders are not held. On a shock, for each eligible market, bid for
the favoured token at `min(best ask - 1 tick, fair_side - margin)`, only if that is at or above the best bid; cancel
whatever is unfilled `ttl_ms` later. One order per market at a time. Journal: docs/strategies/shock-maker.md.
"""

from __future__ import annotations

import math

from ..strategy import Ctx, register
from .btc_shock_alts import DEPTH, BtcShockAlts


@register
class ShockMaker(BtcShockAlts):
    name = "shock-maker"
    family = "latency-arb"
    default_params = {**BtcShockAlts.default_params, "trade_coins": ["btc", "eth"], "ttl_ms": 2000}

    def __init__(self, params: dict | None = None):
        super().__init__(params)
        self.live: dict[str, int] = {}  # slug -> resting order id

    def on_shock(self, ctx: Ctx, d: int, r_btc: float, btc_pre: float) -> None:
        p = self.params
        for m in ctx.markets():
            if m.coin not in p["trade_coins"] or m.timeframe not in p["timeframes"] or m.slug in self.live:
                continue
            if ctx.now < m.window_start_ms or (m.window_end_ms - ctx.now) / 1000.0 <= p["min_tau_s"]:
                continue
            book = ctx.book(m.slug, DEPTH)
            if book is None or book.spread is None or book.spread > p["max_spread"] + 1e-9:
                continue
            if not p["min_mid"] <= book.mid <= 1 - p["min_mid"]:
                continue
            f = self.fair(ctx, m, r_btc)
            if f is None:
                continue
            token = "Up" if d > 0 else "Down"
            fs = f if d > 0 else 1.0 - f
            v = book.for_token(token)
            if not v.asks or not v.bids:
                continue
            tick = m.tick_px / 1000.0
            cap = math.floor((fs - p["margin"]) / tick + 1e-9) * tick  # makers pay no fee
            px = round(min(v.asks[0][0] - tick, cap), 6)
            if px < v.bids[0][0] - 1e-9 or not 0 < px < 1 or p["size"] < m.min_order_size:
                continue
            self.live[m.slug] = ctx.place(m.slug, token, "BUY", px, p["size"], post_only=True)
            ctx.set_timer(f"ttl:{m.slug}", p["ttl_ms"])

    def on_timer(self, ctx: Ctx, name: str) -> None:
        if name.startswith("ttl:"):
            oid = self.live.pop(name[4:], None)
            if oid is not None:
                ctx.cancel(oid)


__all__ = ["ShockMaker"]
