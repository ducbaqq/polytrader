"""`hour-reversal` (family `fair-value`): 5 s after a window opens, buy the side against a strong prior hour.

Journal: docs/strategies/hour-reversal.md. The score is a fixed linear rule fitted on Binance 1-minute bars
(2023-11..2025-10) and never refitted:

    score = w0 + w1 * clip(r60, +-25) / 10 + w2 * clip(r5, +-8) / 3 + w3 * clip(prem_z, +-5) / 2

- r60, r5: log return of the last closed minute's price over 60 / 5 minutes, divided by sigma, the standard
  deviation of the last 60 one-minute log returns (at least 50 of them)
- prem_z: the futures premium over spot at the last closed minute, as a z-score over the last `prem_window_min`
  minutes (at least `prem_min_periods`)

Minute closes are built from `on_binance` (futures mid) and `ctx.chainlink` (the spot reference at the minute
close). A market in `cuts` (coin -> timeframe -> [low, high]) gets one decision `entry_ms` after its window
start: score < low buys Down, score >= high buys Up. The order is a limit at the token's best ask (not
post-only), size min(`size`, shares shown at that ask), only when the token's spread is <= `max_spread`; what is
left is cancelled after `ttl_ms`. Held to settlement, one order per market.

`maker: true` is the shadow arm: a post-only bid one tick under that ask instead, cancelled after `maker_ttl_ms`.
`seed` (coin -> [[minute, futures close, spot close], ...]) preloads the minute history, so a run that starts at
midnight has its 24 hours (the daily paper script fills it, see scripts/paper/seed_minutes.py).
"""

from __future__ import annotations

import math
from collections import deque

from ..strategy import Ctx, OrderView, Strategy, register
from ..types import MarketInfo


def score_of(mins: deque, w: list[float], prem_window: int, prem_min: int) -> float | None:
    """`mins` holds (minute, futures close, spot close or None), oldest first; None when inputs are missing."""
    if len(mins) < 61:
        return None
    last = list(mins)[-61:]
    if last[-1][0] - last[0][0] != 60:  # a missing minute in the last hour
        return None
    lr = [math.log(last[i][1] / last[i - 1][1]) for i in range(1, 61)]
    mean = sum(lr) / 60
    sig = math.sqrt(sum((x - mean) ** 2 for x in lr) / 59)
    if sig <= 0:
        return None
    r60 = math.log(last[-1][1] / last[0][1]) / sig
    r5 = math.log(last[-1][1] / last[-6][1]) / sig
    prem = [f / s - 1.0 for _, f, s in list(mins)[-prem_window:] if s]
    if len(prem) < prem_min or not mins[-1][2]:
        return None
    pm = sum(prem) / len(prem)
    ps = math.sqrt(sum((x - pm) ** 2 for x in prem) / (len(prem) - 1))
    if ps <= 0:
        return None
    z = (prem[-1] - pm) / ps
    clip = lambda x, a: max(-a, min(a, x))  # noqa: E731
    return w[0] + w[1] * clip(r60, 25) / 10 + w[2] * clip(r5, 8) / 3 + w[3] * clip(z, 5) / 2


@register
class HourReversal(Strategy):
    name = "hour-reversal"
    family = "fair-value"
    default_params = {
        "weights": {"btc": [0.00234, -0.08944, -0.01013, 0.06281], "eth": [0.0031, -0.12105, -0.00916, 0.05293]},
        "cuts": {"btc": {"15m": [-0.09535, 0.09706]}, "eth": {"5m": [-0.11175, 0.11399], "15m": [-0.11143, 0.1138]}},
        "entry_ms": 5000,
        "late_ms": 3000,  # no decision when the timer could not fire within this of the entry time
        "max_spread": 0.02,
        "size": 50.0,
        "ttl_ms": 3000,
        "prem_window_min": 1440,
        "prem_min_periods": 700,
        "maker": False,
        "maker_ttl_ms": 25000,
        "seed": {},
    }

    def __init__(self, params: dict | None = None):
        super().__init__(params)
        self.mins: dict[str, deque] = {}  # coin -> (minute, futures close, spot close)
        self.cur: dict[str, tuple[int, float]] = {}  # coin -> (minute, last futures mid)
        self.mkts: dict[str, MarketInfo] = {}
        self.sent: dict[int, str] = {}  # order id -> slug
        for coin, rows in (self.params["seed"] or {}).items():
            q = self.mins.setdefault(coin, deque(maxlen=max(61, self.params["prem_window_min"])))
            q.extend((int(m), float(f), float(sp) if sp else None) for m, f, sp in rows)

    def on_binance(self, ctx: Ctx, sym: str, bbo) -> None:
        if not (bbo.bid > 0 and bbo.ask > 0):
            return
        coin = sym.lower().removesuffix("usdt")
        if coin not in self.params["weights"]:
            return
        minute, mid = ctx.now // 60000, (bbo.bid + bbo.ask) / 2
        cur = self.cur.get(coin)
        if cur is not None and minute != cur[0]:
            cl = ctx.chainlink(coin)
            q = self.mins.setdefault(coin, deque(maxlen=max(61, self.params["prem_window_min"])))
            if not q or cur[0] > q[-1][0]:
                q.append((cur[0], cur[1], cl.price if cl is not None else None))
        self.cur[coin] = (minute, mid)

    def on_market_open(self, ctx: Ctx, market: MarketInfo) -> None:
        if market.timeframe not in self.params["cuts"].get(market.coin, {}):
            return
        wait = market.window_start_ms + self.params["entry_ms"] - ctx.now
        if wait < 0:
            return
        self.mkts[market.slug] = market
        ctx.set_timer(f"go:{market.slug}", wait)

    def on_timer(self, ctx: Ctx, name: str) -> None:
        if name.startswith("ttl:"):
            ctx.cancel(int(name[4:]))
            return
        m = self.mkts.pop(name[3:], None) if name.startswith("go:") else None
        if m is None:
            return
        p = self.params
        if ctx.now - (m.window_start_ms + p["entry_ms"]) > p["late_ms"]:
            return
        q = self.mins.get(m.coin)
        if not q or q[-1][0] != m.window_start_ms // 60000 - 1:  # the last closed minute must be the one before the start
            return
        s = score_of(q, p["weights"][m.coin], p["prem_window_min"], p["prem_min_periods"])
        if s is None:
            return
        lo, hi = p["cuts"][m.coin][m.timeframe]
        token = "Down" if s < lo else "Up" if s >= hi else None
        if token is None:
            return
        book = ctx.book(m.slug, 5)
        v = book.for_token(token) if book is not None else None
        if v is None or not v.asks or not v.bids or v.spread is None or v.spread > p["max_spread"] + 1e-9:
            ctx.log("signal-skip", m.slug, token, round(s, 4))
            return
        ask, shown = v.asks[0]
        n = min(p["size"], shown)
        if n < m.min_order_size:
            ctx.log("signal-skip", m.slug, token, round(s, 4))
            return
        if p["maker"]:
            oid = ctx.place(m.slug, token, "BUY", round(ask - m.tick_px / 1000.0, 6), n, post_only=True)
        else:
            oid = ctx.place(m.slug, token, "BUY", ask, n, post_only=False)
        self.sent[oid] = m.slug
        ctx.log("signal", m.slug, token, round(s, 4), ask, shown, v.bids[0][0])
        ctx.set_timer(f"ttl:{oid}", p["maker_ttl_ms"] if p["maker"] else p["ttl_ms"])

    def on_order(self, ctx: Ctx, order: OrderView) -> None:
        if order.id in self.sent and not order.is_open:
            del self.sent[order.id]

    def on_market_close(self, ctx: Ctx, market: MarketInfo) -> None:
        self.mkts.pop(market.slug, None)


__all__ = ["HourReversal", "score_of"]
