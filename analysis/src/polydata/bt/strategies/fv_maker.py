"""fv-maker: the fair-value signals that failed as takers, entered with short post-only bids.

Polymarket holds marketable orders (0.2-3 s), so a taker never reaches a stale quote; post-only orders are not held
(docs/strategies/shock-maker.md). Every `check_ms`, for each market of `timeframes` inside the time band, compute the
model fair value (`ctx.fair_value`: Binance + Chainlink, the observed part of the 60 s settlement average in the last
minute) and, for a token whose fair value is at least `margin` above a price we can post,
bid `min(best ask - 1 tick, fair - margin)` if that is at or above the best bid; cancel it `ttl_ms` later.
`both` posts on Up and Down in the same check when both qualify (a wide book), else only the larger edge.
One order per market and token at a time; `max_fills` fills per market.

Three uses, by params (docs/strategies/fv-maker.md):
- whole window:   min_tau_s 60, max_tau_s large           (fv-taker's signal)
- settlement:     min_tau_s 3,  max_tau_s 60, small margin (settlement-lock's signal)
- opening:        open_s 5: only in the first seconds after the window start, `both`  (open-gap's signal)
"""

from __future__ import annotations

import math

from ..strategy import Ctx, OrderView, Strategy, register
from ..types import MarketInfo

DEPTH = 5


@register
class FvMaker(Strategy):
    name = "fv-maker"
    family = "fair-value"
    default_params = {
        "margin": 0.03,
        "ttl_ms": 2000,
        "min_tau_s": 60,
        "max_tau_s": 100000,
        "open_s": 0,          # > 0: only while now < window_start + open_s
        "both": False,
        "timeframes": ["5m", "15m"],
        "size": 10.0,
        "max_fills": 1,
        "check_ms": 500,
        "max_spread": 0.10,
    }

    def __init__(self, params: dict | None = None):
        super().__init__(params)
        self.mkts: dict[str, MarketInfo] = {}
        self.live: dict[tuple[str, str], int] = {}  # (slug, token) -> order id
        self.fills: dict[str, int] = {}
        self.ids: dict[int, tuple[str, str]] = {}

    def on_market_open(self, ctx: Ctx, market: MarketInfo) -> None:
        if market.timeframe not in self.params["timeframes"]:
            return
        self.mkts[market.slug] = market
        self.fills[market.slug] = 0
        ctx.set_timer(f"chk:{market.slug}", max(0, market.window_start_ms - ctx.now))

    def on_market_close(self, ctx: Ctx, market: MarketInfo) -> None:
        self.mkts.pop(market.slug, None)
        self.fills.pop(market.slug, None)

    def on_order(self, ctx: Ctx, order: OrderView) -> None:
        key = self.ids.get(order.id)
        if key is None:
            return
        if order.filled > 0 and not order.is_open:
            self.fills[key[0]] = self.fills.get(key[0], 0) + 1
        if not order.is_open:
            self.ids.pop(order.id, None)
            if self.live.get(key) == order.id:
                del self.live[key]

    def on_timer(self, ctx: Ctx, name: str) -> None:
        if name.startswith("ttl:"):
            slug, token = name[4:].rsplit("|", 1)
            oid = self.live.get((slug, token))
            if oid is not None:
                ctx.cancel(oid)
            return
        m = self.mkts.get(name[4:]) if name.startswith("chk:") else None
        if m is None:
            return
        p = self.params
        tau = (m.window_end_ms - ctx.now) / 1000.0
        if tau <= p["min_tau_s"] or self.fills.get(m.slug, 0) >= p["max_fills"]:
            return
        if p["open_s"] and ctx.now >= m.window_start_ms + p["open_s"] * 1000:
            return
        if tau <= p["max_tau_s"] and ctx.now >= m.window_start_ms:
            self._quote(ctx, m)
        ctx.set_timer(name, p["check_ms"])

    def _quote(self, ctx: Ctx, m: MarketInfo) -> None:
        p = self.params
        fair = ctx.fair_value(m.slug)
        book = ctx.book(m.slug, DEPTH)
        if fair is None or book is None:
            return
        tick = m.tick_px / 1000.0
        cands = []
        for token, f in (("Up", fair), ("Down", 1.0 - fair)):
            if (m.slug, token) in self.live:
                continue
            v = book.for_token(token)
            if not v.asks or not v.bids or v.spread is None or v.spread > p["max_spread"] + 1e-9:
                continue
            cap = math.floor((f - p["margin"]) / tick + 1e-9) * tick
            px = round(min(v.asks[0][0] - tick, cap), 6)
            if px < v.bids[0][0] - 1e-9 or not 0 < px < 1:
                continue
            cands.append((f - px, token, px))
        if not cands or p["size"] < m.min_order_size:
            return
        cands.sort(reverse=True)
        for _, token, px in (cands if p["both"] else cands[:1]):
            oid = ctx.place(m.slug, token, "BUY", px, p["size"], post_only=True)
            self.live[(m.slug, token)] = oid
            self.ids[oid] = (m.slug, token)
            ctx.set_timer(f"ttl:{m.slug}|{token}", p["ttl_ms"])


__all__ = ["FvMaker"]
