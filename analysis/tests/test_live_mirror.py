"""scripts/live/mirror.py with a fake Polymarket client: what it sends, what it skips, when it halts, the sweep."""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location(
    "live_mirror", Path(__file__).resolve().parents[2] / "scripts" / "live" / "mirror.py")
mirror = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mirror)


class FakeClient:
    def __init__(self):
        self.cash = 50_000_000  # micro-dollars
        self.orders, self.redeemed = [], []
        self.tokens: dict[str, float] = {}
        self.fill = True
        self.raise_text: str | None = None
        self.closed = True

    async def get_balance_allowance(self, *, asset_type, asset_id=None):
        if asset_type == "COLLATERAL":
            return SimpleNamespace(balance=str(self.cash))
        return SimpleNamespace(balance=str(int(self.tokens.get(asset_id, 0) * 1e6)))

    async def place_market_order(self, *, asset_id, side, amount, max_price, order_type):
        shares = float(amount) / float(max_price)  # BUY market orders are sized in dollars
        self.orders.append((asset_id, side, float(amount), float(max_price), order_type))
        if self.raise_text:
            raise RuntimeError(self.raise_text)
        if not self.fill:
            return SimpleNamespace(status="unmatched", making_amount=0, taking_amount=0, order_id="0x0")
        usd = float(shares) * (float(max_price) - 0.01)
        self.cash -= int(usd * 1e6)
        self.tokens[asset_id] = self.tokens.get(asset_id, 0) + float(shares)
        return SimpleNamespace(status="matched", making_amount=usd, taking_amount=float(shares), order_id="0xabc")

    async def redeem_positions(self, *, condition_id):
        if not self.closed:
            raise ValueError(f"No market found for condition {condition_id}")
        self.redeemed.append(condition_id)
        self.cash += int(self.tokens.pop("UP", 0) * 1e6)  # Up wins
        self.tokens.pop("DOWN", None)

        async def wait():
            return "mined"

        return SimpleNamespace(transaction_hash="0xfeed", wait=wait)


def make(tmp_path, monkeypatch, **kw):
    monkeypatch.setattr(mirror, "LIVE_DIR", tmp_path / "live")
    monkeypatch.setattr(mirror.asyncio, "sleep", lambda s: _nosleep())
    a = argparse.Namespace(stem="t", shares=5.0, max_loss=20.0, max_tied=30.0, max_age_ms=1500, max_orders=600,
                           max_errors=3, coins=["btc"], timeframes=["5m"], dry_run=False)
    for k, v in kw.items():
        setattr(a, k, v)
    m = mirror.Mirror(a, {"TELEGRAM_CHAT_ID": "x", "TELEGRAM_BOT_TOKEN": "x"})
    m.sent = []
    m.telegram = m.sent.append
    m.client = FakeClient()
    return m


async def _nosleep():
    return None


def order(slug, token="Up", px=0.6, age=100, **kw):
    o = {"type": "order", "event": "placed", "kind": "take", "side": "BUY", "slug": slug, "token": token, "px": px,
         "size": 10.0, "order_id": 1, "budget": "all", "ms": 0, "wall_ms": mirror.now_ms() - age}
    o.update(kw)
    return o


def slug_at(offset_s: int) -> str:
    return f"btc-updown-5m-{int(time.time()) // 300 * 300 + offset_s}"


def log(m):
    return [json.loads(x) for x in (m.dir / "orders.jsonl").read_text().splitlines()]


def test_sends_a_small_fak_buy_and_tracks_the_position(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    slug = slug_at(300)  # the next window: far from its end
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    asyncio.run(m.on_paper_order(order(slug)))
    assert m.client.orders == [("UP", "BUY", 3.0, 0.6, "FAK")]
    rec = log(m)[0]
    assert rec["got_shares"] == 5.0 and rec["fill_px"] == pytest.approx(0.59) and rec["paper"]["size"] == 10.0
    assert rec["resp_ms"] >= rec["send_ms"] >= rec["seen_ms"]
    p = m.state["positions"][slug]
    assert p["Up"] == 5.0 and p["cost"] == pytest.approx(2.95) and m.state["totals"]["filled"] == 1
    assert json.loads(m.state_path.read_text())["positions"][slug]["Up"] == 5.0


def test_ignores_everything_but_placed_taker_buys(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    slug = slug_at(300)
    for o in (order(slug, event="filled"), order(slug, kind="limit"), order(slug, side="SELL")):
        asyncio.run(m.on_paper_order(o))
    assert m.client.orders == [] and not (m.dir / "orders.jsonl").read_text()


def test_skips(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch, max_tied=4.0)
    slug = slug_at(300)
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    asyncio.run(m.on_paper_order(order(slug, age=5000)))
    asyncio.run(m.on_paper_order(order(slug, px=0.15)))
    asyncio.run(m.on_paper_order(order(slug, px=0.9)))  # 4.5 > max tied 4
    asyncio.run(m.on_paper_order(order(slug_at(0).replace(str(int(time.time()) // 300 * 300), "1000"))))  # long over
    assert m.client.orders == []
    assert [r["skipped"].split(" (")[0] for r in log(m)] == ["stale", "under $1", "max tied", "market ending"]


def test_unfilled_is_data_and_errors_halt(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    slug = slug_at(300)
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    m.client.fill = False
    asyncio.run(m.on_paper_order(order(slug)))
    m.client.raise_text = "no orders found to match with FAK order"
    asyncio.run(m.on_paper_order(order(slug)))
    assert m.state["totals"]["unfilled"] == 2 and m.state["halted"] is None and not m.state["positions"]
    m.client.raise_text = "401 unauthorized"
    for _ in range(3):
        asyncio.run(m.on_paper_order(order(slug)))
    assert m.state["halted"] and "order errors in a row" in m.state["halted"]["why"] and len(m.sent) == 1
    n = len(m.client.orders)
    asyncio.run(m.on_paper_order(order(slug)))
    assert len(m.client.orders) == n and log(m)[-1]["skipped"] == "halted"


def test_sweep_redeems_after_the_market_closed(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    slug = f"btc-updown-5m-{int(time.time()) // 300 * 300 - 900}"  # ended 10+ min ago
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    m.state["positions"][slug] = {"cost": 2.95, "Up": 5.0, "Down": 0.0, "tries": 0}
    m.client.tokens = {"UP": 5.0}
    m.client.closed = False
    asyncio.run(m.sweep_once())
    assert slug in m.state["positions"] and m.client.redeemed == [] and m.state["positions"][slug]["tries"] == 0
    m.client.closed = True
    asyncio.run(m.sweep_once())
    assert slug not in m.state["positions"] and m.client.redeemed == ["0xc"] and m.state["totals"]["redeemed"] == 1
    rec = json.loads((m.dir / "sweep.jsonl").read_text().splitlines()[-1])
    assert rec["done"] and rec["cash_delta"] == pytest.approx(5.0)


def test_sweep_keeps_a_position_whose_tokens_were_not_burned(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    slug = f"btc-updown-5m-{int(time.time()) // 300 * 300 - 900}"
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    m.state["positions"][slug] = {"cost": 2.95, "Up": 5.0, "Down": 0.0, "tries": 0}

    async def redeem_nothing(*, condition_id):
        async def wait():
            return "mined"
        return SimpleNamespace(transaction_hash="0x0", wait=wait)

    m.client.tokens = {"UP": 5.0}
    m.client.redeem_positions = redeem_nothing
    asyncio.run(m.sweep_once())
    assert m.state["positions"][slug]["tries"] == 1 and m.state["totals"]["redeemed"] == 0


def test_loss_limit_halts(tmp_path, monkeypatch):
    m = make(tmp_path, monkeypatch)
    m.state["start_cash"] = 80.0  # cash is 50, nothing open: down 30

    calls = {"n": 0}

    async def stop_after_one(s):
        calls["n"] += 1
        if calls["n"] >= 1:
            raise asyncio.CancelledError

    monkeypatch.setattr(mirror.asyncio, "sleep", stop_after_one)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(m.sweeper())
    assert m.state["halted"] and "loss limit" in m.state["halted"]["why"]
