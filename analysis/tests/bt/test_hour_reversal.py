"""`hour-reversal` score and decision through a fake ctx (no engine)."""

from __future__ import annotations

from collections import deque

from test_engine import T0, minfo

from polydata.bt.strategies.hour_reversal import score_of
from polydata.bt.strategy import BookView, get_strategy
from polydata.bt.types import Bbo, ChainlinkTick

W = [0.0, -0.1, 0.0, 0.05]


def minutes(n=300, drift=0.0, last_hour=0.0):
    """n minutes of futures closes with small alternating noise; `last_hour` adds a per-minute drift at the end."""
    out, px = deque(), 100.0
    for i in range(n):
        px *= 1 + (0.0002 if i % 2 else -0.0002) + drift + (last_hour if i >= n - 60 else 0.0)
        out.append((i, px, px / (1.0005 + 0.0001 * (i % 3))))
    return out


def test_score_needs_a_full_hour_and_premium_history():
    assert score_of(deque(list(minutes(40))), W, 1440, 30) is None
    assert score_of(minutes(300), W, 1440, 700) is None  # premium history too short
    gap = deque(x for x in minutes(300) if x[0] != 280)
    assert score_of(gap, W, 1440, 100) is None  # a missing minute in the last hour


def test_score_sign_is_against_the_last_hour():
    up = score_of(minutes(300, last_hour=0.0003), W, 1440, 100)
    down = score_of(minutes(300, last_hour=-0.0003), W, 1440, 100)
    assert up < 0 < down


class Ctx:
    def __init__(self, m, now):
        self.m, self.now, self.placed, self.timers, self.logs = m, now, [], {}, []
        self.bids, self.asks = [(0.49, 100)], [(0.50, 30)]

    def chainlink(self, coin):
        return ChainlinkTick(self.now, self.now, coin, 100.0)

    def book(self, slug, depth=5):
        return BookView(self.bids, self.asks)

    def place(self, slug, token, side, price, size, post_only=True):
        self.placed.append((token, side, price, size, post_only))
        return len(self.placed)

    def cancel(self, oid):
        self.placed.append(("cancel", oid))

    def set_timer(self, name, ms):
        self.timers[name] = self.now + ms

    def log(self, *a):
        self.logs.append(a)


def run(last_hour, tf="15m", coin="eth", spread_ask=0.50):
    ws = (T0 // 60000) * 60000
    m = minfo(ws, tf, coin=coin) if coin != "btc" else minfo(ws, tf)
    s = get_strategy("hour-reversal")({"prem_min_periods": 100, "cuts": {m.coin: {tf: [-0.05, 0.05]}}, "weights": {m.coin: W}})
    q = minutes(300, last_hour=last_hour)
    base = ws // 60000 - 300
    s.mins[m.coin] = deque((base + i, f, sp) for i, f, sp in q)
    c = Ctx(m, ws - 1000)
    c.asks = [(spread_ask, 30)]
    s.on_market_open(c, m)
    assert c.timers[f"go:{m.slug}"] == ws + 5000
    c.now = ws + 5000
    s.on_timer(c, f"go:{m.slug}")
    return s, c


def test_buys_down_after_a_strong_up_hour_and_up_after_a_down_hour():
    _, c = run(0.0003)
    assert c.placed == [("Down", "BUY", 0.51, 50.0, False)]  # Down ask = 1 - Up bid 0.49; 100 shown, size 50
    assert "ttl:1" in c.timers
    _, c = run(-0.0003)
    assert c.placed == [("Up", "BUY", 0.50, 30, False)]  # capped at the 30 shares shown


def test_no_order_without_signal_or_with_a_wide_spread():
    _, c = run(0.0)
    assert c.placed == []
    _, c = run(-0.0003, spread_ask=0.53)
    assert c.placed == [] and c.logs[0][0] == "signal-skip"


def test_minute_bars_from_binance_ticks():
    s = get_strategy("hour-reversal")()
    c = Ctx(None, 60000 * 10 + 5)
    s.on_binance(c, "ETHUSDT", Bbo(c.now, "ETHUSDT", 99.0, 101.0, 1, 1))
    c.now = 60000 * 11 + 1
    s.on_binance(c, "ETHUSDT", Bbo(c.now, "ETHUSDT", 100.0, 102.0, 1, 1))
    assert list(s.mins["eth"]) == [(10, 100.0, 100.0)]
    s.on_binance(c, "SOLUSDT", Bbo(c.now, "SOLUSDT", 1.0, 2.0, 1, 1))
    assert "sol" not in s.cur


def test_seed_preloads_minutes():
    s = get_strategy("hour-reversal")({"seed": {"eth": [[1, 100.0, 99.9], [2, 100.1, None]]}})
    assert list(s.mins["eth"]) == [(1, 100.0, 99.9), (2, 100.1, None)]
    c = Ctx(None, 60000 * 2 + 5)
    s.on_binance(c, "ETHUSDT", Bbo(c.now, "ETHUSDT", 99.0, 101.0, 1, 1))
    c.now = 60000 * 3 + 1
    s.on_binance(c, "ETHUSDT", Bbo(c.now, "ETHUSDT", 99.0, 101.0, 1, 1))
    assert len(s.mins["eth"]) == 2  # minute 2 is already there: not added twice


def test_maker_arm_bids_one_tick_under_the_ask():
    ws = (T0 // 60000) * 60000
    m = minfo(ws, "15m", coin="eth")
    s = get_strategy("hour-reversal")({"prem_min_periods": 100, "cuts": {"eth": {"15m": [-0.05, 0.05]}}, "weights": {"eth": W}, "maker": True})
    s.mins["eth"] = deque((ws // 60000 - 300 + i, f, sp) for i, f, sp in minutes(300, last_hour=-0.0003))
    c = Ctx(m, ws - 1000)
    s.on_market_open(c, m)
    c.now = ws + 5000
    s.on_timer(c, f"go:{m.slug}")
    assert c.placed == [("Up", "BUY", 0.49, 30, True)] and c.timers["ttl:1"] == c.now + 25000
