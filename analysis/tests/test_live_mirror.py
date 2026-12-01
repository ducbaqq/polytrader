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


# ------------------------------------------------------------------------------------------ --maker
class MakerClient(FakeClient):
    """Resting orders: `matched` shares of each accepted order are filled before the cancel."""

    def __init__(self, matched=0.0, reject=None, cancel_fails=0):
        super().__init__()
        self.matched, self.reject, self.cancel_fails = matched, reject, cancel_fails
        self.limits, self.cancels = [], []

    async def create_limit_order(self, *, asset_id, price, size, side, post_only):
        return (asset_id, float(price), float(size), side, post_only)

    async def post_order(self, signed):
        self.limits.append(signed)
        if self.reject:
            raise RuntimeError(self.reject)
        return type("AcceptedOrder", (), {"order_id": "0xord", "message": ""})()

    async def cancel_order(self, *, order_id):
        self.cancels.append(order_id)
        if self.cancel_fails > 0:
            self.cancel_fails -= 1
            raise RuntimeError("503 service unavailable")
        return SimpleNamespace()

    async def get_order(self, *, order_id):
        return SimpleNamespace(size_matched=str(self.matched), status="CANCELED")


def maker(tmp_path, monkeypatch, client, **kw):
    m = make(tmp_path, monkeypatch, maker=True, ttl_ms=2000, **kw)
    m.client = client
    slug = slug_at(300)
    m.markets[slug] = {"up": "UP", "down": "DOWN", "condition_id": "0xc", "asset_type": "CONDITIONAL", "end": 0}
    return m, slug


def test_maker_posts_cancels_and_books_the_matched_shares(tmp_path, monkeypatch):
    m, slug = maker(tmp_path, monkeypatch, MakerClient(matched=3.0))
    asyncio.run(m.on_paper_order(order(slug, token="Down", px=0.42, kind="limit", post_only=True)))
    assert m.client.limits == [("DOWN", 0.42, 5.0, "BUY", True)] and m.client.cancels == ["0xord"]
    rec = log(m)[0]
    assert rec["maker"] and rec["got_shares"] == 3.0 and rec["fill_px"] == 0.42
    p = m.state["positions"][slug]
    assert p["Down"] == 3.0 and p["cost"] == pytest.approx(1.26) and m.resting == 0.0
    assert m.state["totals"]["filled"] == 1 and not m.state["halted"]


def test_maker_ignores_taker_orders_and_counts_unfilled(tmp_path, monkeypatch):
    m, slug = maker(tmp_path, monkeypatch, MakerClient(matched=0.0))
    asyncio.run(m.on_paper_order(order(slug)))  # a taker order: not this mode's business
    assert m.client.limits == []
    asyncio.run(m.on_paper_order(order(slug, kind="limit", post_only=True)))
    assert m.state["totals"]["unfilled"] == 1 and slug not in m.state["positions"]


def test_maker_crossing_rejection_is_a_measurement_not_an_error(tmp_path, monkeypatch):
    m, slug = maker(tmp_path, monkeypatch, MakerClient(reject="invalid post-only order: order crosses book"))
    for _ in range(5):
        asyncio.run(m.on_paper_order(order(slug, kind="limit", post_only=True)))
    assert not m.state["halted"] and m.state["totals"]["errors"] == 0 and log(m)[0]["crossed"]


def test_maker_halts_when_the_cancel_never_succeeds(tmp_path, monkeypatch):
    m, slug = maker(tmp_path, monkeypatch, MakerClient(matched=0.0, cancel_fails=99))
    asyncio.run(m.on_paper_order(order(slug, kind="limit", post_only=True)))
    assert len(m.client.cancels) == 4 and m.state["halted"] and "could not cancel" in m.state["halted"]["why"]
    asyncio.run(m.on_paper_order(order(slug, kind="limit", post_only=True)))
    assert len(m.client.limits) == 1  # halted: nothing more is sent


def test_maker_counts_resting_orders_against_max_tied(tmp_path, monkeypatch):
    m, slug = maker(tmp_path, monkeypatch, MakerClient(), max_tied=4.0)
    m.resting = 2.0
    asyncio.run(m.on_paper_order(order(slug, kind="limit", post_only=True, px=0.6)))  # 2.0 + 3.0 > 4.0
    assert m.client.limits == [] and log(m)[0]["skipped"] == "max tied"
