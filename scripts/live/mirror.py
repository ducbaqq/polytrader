#!/usr/bin/env python3
"""Real-order mirror of a paper run (small size), with a redeem sweep and hard stops.

It does not decide anything. A paper run started with `publish_orders: true` appends its simulated orders to
`<run>/live_orders.jsonl`; this process tails that file and, for every simulated taker BUY, sends a real
fill-and-kill BUY of `--shares` x limit price dollars with the same limit price through Polymarket's SDK. Each attempt is logged
next to the simulated order it copies, so real fills can be compared with the simulator's (fill or not, price,
timing). Every minute it redeems resolved markets it holds shares in (gasless, through the relayer) and checks the
stops.

Stops (no new orders; the sweep keeps redeeming; one Telegram message):
- loss: start cash - (cash + cost of unredeemed positions) > --max-loss
- --max-errors consecutive order errors (exceptions, not "no match")
- a `HALT` file in the state directory (`touch` it to stop by hand)
Per order: skipped when the simulated order is older than --max-age-ms, when the cost would take the unredeemed cost
above --max-tied, when shares x price is under Polymarket's $1 minimum, or after --max-orders orders in a UTC day.

Runs outside the `polydata` package on purpose: the paper runner never places real orders. Needs the unified SDK
(`polymarket-client`) and, in /opt/polytrader/.env: POLYMARKET_PRIVATE_KEY, POLYMARKET_PROXY, POLYMARKET_API_KEY,
POLYMARKET_API_SECRET, POLYMARKET_API_PASSPHRASE, RELAYER_API_KEY, RELAYER_API_KEY_ADDRESS, TELEGRAM_BOT_TOKEN,
TELEGRAM_CHAT_ID. Prints no secrets.

  mirror.py --stem btc-shock-live [--shares 5] [--max-loss 20] [--max-tied 30] [--dry-run]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

ENV_FILE = Path(os.environ.get("POLYTRADER_ENV", "/opt/polytrader/.env"))
PAPER_STATE = Path(os.environ.get("PAPER_STATE_DIR", "/opt/polytrader/paper/state"))
LIVE_DIR = Path(os.environ.get("LIVE_DIR", "/opt/polytrader/live"))
TF_SECONDS = {"5m": 300, "15m": 900, "1h": 3600}
SWEEP_EVERY_S = 60
REDEEM_AFTER_S = 60  # first redeem attempt this long after a market's end (it is refused until Polymarket closes it)
MIN_NOTIONAL = 1.0
WARM_EVERY_S = 2  # an idle HTTPS connection to the CLOB goes cold: the first order after a pause took 0.3-1.2 s


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def load_env() -> dict:
    return dict(line.strip().split("=", 1) for line in ENV_FILE.read_text().splitlines()
                if "=" in line and not line.startswith("#"))


def slug_times(slug: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"[a-z]+-updown-(\w+)-(\d+)", slug)
    if not m or m.group(1) not in TF_SECONDS:
        return None
    start = int(m.group(2))
    return start, start + TF_SECONDS[m.group(1)]


class Mirror:
    def __init__(self, a, env: dict):
        self.a, self.env = a, env
        self.dir = LIVE_DIR / a.stem
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.state = {"start_cash": None, "positions": {}, "orders_day": "", "orders_today": 0, "halted": None,
                      "totals": {"sent": 0, "filled": 0, "unfilled": 0, "errors": 0, "skipped": 0, "redeemed": 0}}
        if self.state_path.exists():
            self.state.update(json.loads(self.state_path.read_text()))
        self.client = None
        self.markets: dict[str, dict] = {}  # slug -> {up, down, condition_id, asset_type, end}
        self.cash: float | None = None
        self.err_streak = 0
        self.resting = 0.0  # dollars in --maker orders now resting (counted against --max-tied)
        self.warm_ms: list[int] = []
        self.tasks: set[asyncio.Task] = set()
        self.orders_log = open(self.dir / "orders.jsonl", "a", buffering=1)
        self.sweep_log = open(self.dir / "sweep.jsonl", "a", buffering=1)

    # ---------------------------------------------------------------- helpers
    def save(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1))
        tmp.replace(self.state_path)

    def say(self, msg: str) -> None:
        print(time.strftime("%H:%M:%S", time.gmtime()), msg, flush=True)

    def telegram(self, text: str) -> None:
        try:
            data = urllib.parse.urlencode({"chat_id": self.env["TELEGRAM_CHAT_ID"],
                                           "text": f"[live mirror {self.a.stem}] {text}"[:4000]}).encode()
            url = f"https://api.telegram.org/bot{self.env['TELEGRAM_BOT_TOKEN']}/sendMessage"
            with urllib.request.urlopen(url, data=data, timeout=20):
                pass
        except Exception as e:  # noqa: BLE001 - an alert that fails must not stop the sweep
            self.say(f"telegram failed: {type(e).__name__}")

    def halt(self, why: str) -> None:
        if self.state["halted"]:
            return
        self.state["halted"] = {"why": why, "at": time.strftime("%FT%TZ", time.gmtime())}
        self.save()
        self.say(f"HALTED: {why}")
        self.telegram(f"HALTED, no new orders (the redeem sweep keeps running): {why}")

    def open_cost(self) -> float:
        return sum(p["cost"] for p in self.state["positions"].values())

    def scrub(self, x, n: int = 300) -> str:
        s = str(x)
        for k in ("POLYMARKET_PROXY", "POLYMARKET_FUNDER", "RELAYER_API_KEY_ADDRESS"):
            if self.env.get(k):
                s = s.replace(self.env[k], f"<{k.lower()}>")
        return s[:n]

    # ---------------------------------------------------------------- Polymarket
    async def connect(self) -> None:
        from polymarket import AsyncSecureClient
        from polymarket.auth import RelayerApiKey
        from polymarket.models.clob.api_key import ApiKeyCreds

        env = self.env
        vals = {"key": env["POLYMARKET_API_KEY"], "secret": env["POLYMARKET_API_SECRET"],
                "passphrase": env["POLYMARKET_API_PASSPHRASE"]}
        names = list(getattr(ApiKeyCreds, "model_fields", {})) or ["key", "secret", "passphrase"]
        creds = ApiKeyCreds(**{n: vals[k] for n in names for k in vals if k in n.lower()})
        self.client = await AsyncSecureClient.create(
            private_key=env["POLYMARKET_PRIVATE_KEY"], wallet=env["POLYMARKET_PROXY"], credentials=creds,
            api_key=RelayerApiKey(key=env["RELAYER_API_KEY"], address=env["RELAYER_API_KEY_ADDRESS"]))

    async def get_cash(self) -> float:
        b = Decimal(str((await self.client.get_balance_allowance(asset_type="COLLATERAL")).balance))
        return float(b / Decimal(10**6) if b > 10**4 else b)

    async def token_balance(self, mk: dict, name: str) -> float:
        b = await self.client.get_balance_allowance(asset_type=mk["asset_type"], asset_id=mk[name])
        return float(Decimal(str(b.balance)) / Decimal(10**6))

    async def market(self, slug: str) -> dict | None:
        if slug in self.markets:
            return self.markets[slug]
        times = slug_times(slug)
        if times is None:
            return None
        m = await self.client.get_market(slug=slug)
        v2 = getattr(m, "version", None) == "v2"
        up, down = m.outcomes.yes, m.outcomes.no
        url = f"https://gamma-api.polymarket.com/events?slug={slug}"
        gm = (await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(url, timeout=10))))[0]["markets"][0]
        if str(up.token_id) != str(json.loads(gm["clobTokenIds"])[0]):
            raise RuntimeError(f"{slug}: the SDK's first outcome is not Gamma's Up token")
        self.markets[slug] = {"up": str(up.position_id if v2 else up.token_id),
                              "down": str(down.position_id if v2 else down.token_id),
                              "condition_id": gm["conditionId"], "asset_type": "CONDITIONAL-V2" if v2 else "CONDITIONAL",
                              "end": times[1]}
        return self.markets[slug]

    async def prefetch(self) -> None:
        """Keep the ids of the current and next window of every traded series cached, so an order needs no lookup."""
        while True:
            t = int(time.time())
            for coin in self.a.coins:
                for tf in self.a.timeframes:
                    step = TF_SECONDS[tf]
                    for start in (t // step * step, t // step * step + step):
                        slug = f"{coin}-updown-{tf}-{start}"
                        if slug not in self.markets:
                            try:
                                await self.market(slug)
                            except Exception as e:  # noqa: BLE001 - not listed yet: the next pass retries
                                self.say(f"prefetch {slug}: {type(e).__name__}: {self.scrub(e, 120)}")
            if getattr(self.a, "maker", False) and not self.a.dry_run:
                # the SDK reads a token's settings over HTTP before its first order and keeps them 10 minutes: load
                # them ahead of time (signing a throwaway order locally; nothing is posted)
                for slug, mk in list(self.markets.items()):
                    if mk["end"] > t and t - mk.get("warmed", 0) > 420:
                        try:
                            for tok in (mk["up"], mk["down"]):
                                await self.client.create_limit_order(asset_id=tok, price="0.5", size="5", side="BUY",
                                                                     post_only=True)
                            mk["warmed"] = t
                        except Exception as e:  # noqa: BLE001 - the order itself will load them if this failed
                            self.say(f"pre-load {slug}: {type(e).__name__}: {self.scrub(e, 120)}")
            for slug in [s for s, m in self.markets.items() if m["end"] < t - 3600 and s not in self.state["positions"]]:
                del self.markets[slug]
            await asyncio.sleep(20)

    async def warm(self) -> None:
        """Keep the connection the orders use open: one cheap authenticated read every WARM_EVERY_S. Its round trip
        (shown in the status line) is also the best live estimate of how long an order takes to arrive."""
        while True:
            t0 = time.perf_counter()
            try:
                await self.client.get_balance_allowance(asset_type="COLLATERAL")
                self.warm_ms.append(int((time.perf_counter() - t0) * 1000))
            except Exception:  # noqa: BLE001 - the sweeper reports API trouble; this only keeps the socket open
                self.warm_ms.append(-1)
            await asyncio.sleep(WARM_EVERY_S)

    # ---------------------------------------------------------------- orders
    def skip_reason(self, o: dict, age: int, shares: float, px: float) -> str | None:
        st = self.state
        if st["halted"]:
            return "halted"
        if (self.dir / "HALT").exists():
            self.halt("HALT file present")
            return "halted"
        if age > self.a.max_age_ms:
            return f"stale ({age} ms)"
        if shares * px < MIN_NOTIONAL:
            return "under $1"
        if self.open_cost() + self.resting + shares * px > self.a.max_tied:
            return "max tied"
        if st["orders_today"] >= self.a.max_orders:
            return "daily order cap"
        times = slug_times(o["slug"])
        if times is None or time.time() > times[1] - 2:
            return "market ending"
        return None

    async def on_paper_maker(self, o: dict) -> None:
        """--maker: copy a simulated post-only BUY as a real post-only BUY of --shares at the same price, cancel it
        --ttl-ms after sending (the paper strategy's own lifetime), then read how much of it was matched."""
        if o.get("event") != "placed" or not o.get("post_only") or o.get("side") != "BUY":
            return
        t_seen = now_ms()
        age = t_seen - int(o["wall_ms"])
        px, shares = float(o["px"]), float(self.a.shares)
        day = time.strftime("%F", time.gmtime())
        if self.state["orders_day"] != day:
            self.state["orders_day"], self.state["orders_today"] = day, 0
        rec = {"paper": {k: o.get(k) for k in ("order_id", "budget", "slug", "token", "px", "size", "ms", "wall_ms")},
               "seen_ms": t_seen, "age_ms": age, "shares": shares, "maker": True}
        why = self.skip_reason(o, age, shares, px)
        if why is None:
            try:
                mk = self.markets.get(o["slug"]) or await self.market(o["slug"])
            except Exception as e:  # noqa: BLE001
                mk, why = None, f"market lookup failed: {type(e).__name__}"
            if mk is None and why is None:
                why = "unknown market"
        if why is not None:
            rec["skipped"] = why
            self.state["totals"]["skipped"] += 1
            self.orders_log.write(json.dumps(rec) + "\n")
            return
        asset = mk["up"] if o["token"] == "Up" else mk["down"]
        self.state["orders_today"] += 1
        self.state["totals"]["sent"] += 1
        rec["send_ms"] = now_ms()
        if self.a.dry_run:
            rec["dry_run"] = True
            self.orders_log.write(json.dumps(rec) + "\n")
            return
        oid, got = None, 0.0
        self.resting += shares * px
        try:
            try:
                # sign first (uses the SDK's per-token settings, pre-loaded by `prefetch`), then post: the two times
                # are logged apart, so a slow answer can be told from a slow lookup on our side
                signed = await self.client.create_limit_order(asset_id=asset, price=str(px), size=str(shares),
                                                              side="BUY", post_only=True)
                rec["signed_ms"] = now_ms()
                r = await self.client.post_order(signed)
                rec["resp_ms"] = now_ms()
                rec["resp_type"] = type(r).__name__
                rec["message"] = self.scrub(getattr(r, "message", "") or getattr(r, "error", "") or "", 200)
                rec["place_status"] = str(getattr(r, "status", ""))
                if type(r).__name__ == "AcceptedOrder":
                    oid = str(getattr(r, "order_id", "") or getattr(r, "id", "") or "")
                    rec["order_id"] = oid[:18]
                self.err_streak = 0
            except Exception as e:  # noqa: BLE001
                rec["resp_ms"] = now_ms()
                rec["error"] = f"{type(e).__name__}: {self.scrub(e, 240)}"
                if "crosses book" in rec["error"].lower():
                    rec["crossed"] = True  # the ask came down to our price before the order arrived: a measurement
                    self.err_streak = 0
                else:
                    self.state["totals"]["errors"] += 1
                    self.err_streak += 1
                    if self.err_streak >= self.a.max_errors:
                        self.halt(f"{self.err_streak} order errors in a row, last: {rec['error'][:160]}")
            if oid:
                await asyncio.sleep(max(0.0, (rec["send_ms"] + getattr(self.a, "ttl_ms", 2000) - now_ms()) / 1000))
                rec["cancel_ms"] = now_ms()
                cancelled = False
                for attempt in range(4):  # an order left resting is the one thing this mode must never do
                    try:
                        await self.client.cancel_order(order_id=oid)
                        cancelled = True
                        break
                    except Exception as e:  # noqa: BLE001
                        rec["cancel_error"] = f"{type(e).__name__}: {self.scrub(e, 160)}"
                        if any(x in rec["cancel_error"].lower() for x in ("not found", "already", "matched", "canceled")):
                            cancelled = True  # nothing left to cancel (fully filled)
                            break
                        await asyncio.sleep(0.25 * (attempt + 1))
                rec["cancel_done_ms"] = now_ms()
                # Right after a cancel the order can still read LIVE, or "not found" (2026-12-01): ask again a few
                # times, and if it never settles take the truth from the token balance.
                settled = False
                for attempt in range(4):
                    try:
                        st = await self.client.get_order(order_id=oid)
                        got = float(getattr(st, "size_matched", 0) or 0)
                        rec["status"] = str(getattr(st, "status", ""))
                        rec.pop("status_error", None)
                        if "LIVE" not in rec["status"].upper():
                            settled = True
                            break
                    except Exception as e:  # noqa: BLE001
                        rec["status_error"] = f"{type(e).__name__}: {self.scrub(e, 160)}"
                    await asyncio.sleep(0.4)
                rec["status_tries"] = attempt + 1
                if not settled:
                    try:
                        held = await self.token_balance(mk, "up" if o["token"] == "Up" else "down")
                        known = self.state["positions"].get(o["slug"], {}).get(o["token"], 0.0)
                        got = max(0.0, min(shares, held - known))
                        rec["from_balance"] = True
                    except Exception as e:  # noqa: BLE001
                        rec["balance_error"] = f"{type(e).__name__}: {self.scrub(e, 160)}"
                        got = shares if not cancelled else got  # unknown: assume the worst for the loss stop
                if not cancelled:
                    self.halt(f"could not cancel order {oid[:18]} in {o['slug']} (resting BUY {shares} at {px})")
        finally:
            self.resting -= shares * px
        rec.update(got_shares=got, usd=got * px, fill_px=px if got else None)
        if got > 0:
            self.state["totals"]["filled"] += 1
            p = self.state["positions"].setdefault(o["slug"], {"cost": 0.0, "Up": 0.0, "Down": 0.0, "tries": 0})
            p["cost"] += got * px
            p[o["token"]] += got
        else:
            self.state["totals"]["unfilled"] += 1
        self.orders_log.write(json.dumps(rec) + "\n")
        self.save()

    async def on_paper_order(self, o: dict) -> None:
        if getattr(self.a, "maker", False):
            return await self.on_paper_maker(o)
        if o.get("event") != "placed" or o.get("kind") != "take" or o.get("side") != "BUY":
            return
        t_seen = now_ms()
        age = t_seen - int(o["wall_ms"])
        px, shares = float(o["px"]), float(self.a.shares)
        day = time.strftime("%F", time.gmtime())
        if self.state["orders_day"] != day:
            self.state["orders_day"], self.state["orders_today"] = day, 0
        rec = {"paper": {k: o.get(k) for k in ("order_id", "budget", "slug", "token", "px", "size", "ms", "wall_ms")},
               "seen_ms": t_seen, "age_ms": age, "shares": shares}
        why = self.skip_reason(o, age, shares, px)
        if why is None:
            try:
                mk = self.markets.get(o["slug"]) or await self.market(o["slug"])
            except Exception as e:  # noqa: BLE001
                mk, why = None, f"market lookup failed: {type(e).__name__}"
            if mk is None and why is None:
                why = "unknown market"
        if why is not None:
            rec["skipped"] = why
            self.state["totals"]["skipped"] += 1
            self.orders_log.write(json.dumps(rec) + "\n")
            return
        asset = mk["up"] if o["token"] == "Up" else mk["down"]
        self.state["orders_today"] += 1
        self.state["totals"]["sent"] += 1
        rec["send_ms"] = now_ms()
        if self.a.dry_run:
            rec["dry_run"] = True
            self.orders_log.write(json.dumps(rec) + "\n")
            return
        try:
            # the SDK takes a BUY market order in dollars: spend shares x limit price, never above the limit
            r = await self.client.place_market_order(asset_id=asset, side="BUY", amount=f"{shares * px:.2f}",
                                                     max_price=str(px), order_type="FAK")
            rec["resp_ms"] = now_ms()
            rec["resp_type"] = type(r).__name__
            rec["status"] = str(getattr(r, "status", ""))
            usd = float(getattr(r, "making_amount", 0) or 0)
            got = float(getattr(r, "taking_amount", 0) or 0)
            rec.update(usd=usd, got_shares=got, fill_px=(usd / got if got else None),
                       message=self.scrub(getattr(r, "message", "") or getattr(r, "error", "") or "", 200),
                       order_id=str(getattr(r, "order_id", ""))[:18])
            self.err_streak = 0
            if got > 0:
                self.state["totals"]["filled"] += 1
                p = self.state["positions"].setdefault(o["slug"], {"cost": 0.0, "Up": 0.0, "Down": 0.0, "tries": 0})
                p["cost"] += usd
                p[o["token"]] += got
            else:
                self.state["totals"]["unfilled"] += 1
        except Exception as e:  # noqa: BLE001 - logged and counted; a streak halts
            rec["resp_ms"] = now_ms()
            rec["error"] = f"{type(e).__name__}: {self.scrub(e, 240)}"
            text = rec["error"].lower()
            if any(s in text for s in ("no match", "not enough liquidity", "fully filled", "no orders found", "couldn't be fully filled")):
                self.state["totals"]["unfilled"] += 1  # the price was gone: this is the measurement, not a fault
                rec["unfilled"] = True
                self.err_streak = 0
            else:
                self.state["totals"]["errors"] += 1
                self.err_streak += 1
                if self.err_streak >= self.a.max_errors:
                    self.halt(f"{self.err_streak} order errors in a row, last: {rec['error'][:160]}")
        self.orders_log.write(json.dumps(rec) + "\n")
        self.save()

    # ---------------------------------------------------------------- sweep
    async def sweep_once(self) -> None:
        t = time.time()
        for slug, p in list(self.state["positions"].items()):
            times = slug_times(slug)
            if times is None or t < times[1] + REDEEM_AFTER_S:
                continue
            rec = {"t": int(t), "slug": slug, "cost": round(p["cost"], 4), "Up": p["Up"], "Down": p["Down"],
                   "after_end_s": int(t - times[1])}
            try:
                mk = await self.market(slug)
                cash0 = await self.get_cash()
                h = await self.client.redeem_positions(condition_id=mk["condition_id"])
                await h.wait()
                await asyncio.sleep(4)
                left = (await self.token_balance(mk, "up"), await self.token_balance(mk, "down"))
                cash1 = await self.get_cash()
                rec.update(tx=str(getattr(h, "transaction_hash", ""))[:14], tokens_left=left,
                           cash_delta=round(cash1 - cash0, 4))
                if left[0] == 0 and left[1] == 0:
                    rec["done"] = True
                    del self.state["positions"][slug]
                    self.state["totals"]["redeemed"] += 1
                else:
                    p["tries"] += 1
            except Exception as e:  # noqa: BLE001
                msg = f"{type(e).__name__}: {self.scrub(e, 200)}"
                rec["error"] = msg
                if "No market found" in msg:
                    rec["waiting"] = True  # Polymarket has not closed the market yet (about 5 min after its end)
                else:
                    p["tries"] += 1
            if p.get("tries", 0) >= 10 and slug in self.state["positions"]:
                self.halt(f"redeem of {slug} failed 10 times: {rec.get('error', rec.get('tokens_left'))}")
            if not rec.get("waiting") or rec["after_end_s"] > 900:
                self.sweep_log.write(json.dumps(rec) + "\n")
            if rec.get("waiting") and rec["after_end_s"] > 1800:
                p["tries"] += 1
            self.save()

    async def sweeper(self) -> None:
        while True:
            try:
                await self.sweep_once()
                self.cash = await self.get_cash()
                if self.state["start_cash"] is None:
                    self.state["start_cash"] = self.cash
                loss = self.state["start_cash"] - (self.cash + self.open_cost())
                if loss > self.a.max_loss:
                    self.halt(f"loss limit: down ${loss:.2f} from the start (limit ${self.a.max_loss:.0f})")
                tt = self.state["totals"]
                self.say(f"cash {self.cash:.2f} tied {self.open_cost():.2f} pnl {-loss:+.2f} | sent {tt['sent']} "
                         f"filled {tt['filled']} unfilled {tt['unfilled']} errors {tt['errors']} skipped {tt['skipped']} "
                         f"redeemed {tt['redeemed']} open {len(self.state['positions'])}"
                         + self.warm_summary()
                         + (" | HALTED" if self.state["halted"] else ""))
                self.save()
            except Exception as e:  # noqa: BLE001 - the loop must survive an API blip
                self.say(f"sweep error: {type(e).__name__}: {self.scrub(e, 200)}")
            await asyncio.sleep(SWEEP_EVERY_S)

    def warm_summary(self) -> str:
        w, self.warm_ms = sorted(x for x in self.warm_ms if x >= 0), []
        return f" | api ms p50 {w[len(w) // 2]} max {w[-1]} (n {len(w)})" if w else " | api: no successful ping"

    # ---------------------------------------------------------------- tail
    def paper_file(self) -> Path | None:
        try:
            m = re.search(r"\brunning (\S+)", (PAPER_STATE / f"{self.a.stem}.status").read_text())
        except OSError:
            return None
        return Path(m.group(1)) / "live_orders.jsonl" if m else None

    async def tail(self) -> None:
        cur, f, buf = None, None, ""
        while True:
            path = self.paper_file()
            if path != cur:
                if f:
                    f.close()
                cur, f, buf = path, None, ""
                self.say(f"following {cur}")
            if f is None and cur is not None and cur.exists():
                f = open(cur)
                f.seek(0, os.SEEK_END)  # never act on orders from before this process started
            if f is not None:
                chunk = f.read()
                if chunk:
                    buf += chunk
                    *lines, buf = buf.split("\n")
                    for line in lines:
                        if not line.strip():
                            continue
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        if o.get("type") == "order":
                            task = asyncio.ensure_future(self.on_paper_order(o))
                            self.tasks.add(task)
                            task.add_done_callback(self.tasks.discard)
                    continue
            await asyncio.sleep(0.005)

    async def run(self) -> None:
        await self.connect()
        self.cash = await self.get_cash()
        if self.state["start_cash"] is None:
            self.state["start_cash"] = self.cash
            self.save()
        self.say(f"started: cash {self.cash:.2f}, start cash {self.state['start_cash']:.2f}, shares {self.a.shares}, "
                 f"max loss {self.a.max_loss}, max tied {self.a.max_tied}, dry_run {self.a.dry_run}"
                 + (f" | HALTED earlier: {self.state['halted']['why']}" if self.state["halted"] else ""))
        self.telegram(f"started: cash ${self.cash:.2f}, {self.a.shares} shares per order, loss limit ${self.a.max_loss:.0f}"
                      + (" (still HALTED)" if self.state["halted"] else ""))
        await asyncio.gather(self.prefetch(), self.sweeper(), self.tail(), self.warm())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stem", required=True, help="the paper run's config stem (its status file names the run folder)")
    ap.add_argument("--shares", type=float, default=5)
    ap.add_argument("--max-loss", type=float, default=20)
    ap.add_argument("--max-tied", type=float, default=30)
    ap.add_argument("--max-age-ms", type=int, default=1500)
    ap.add_argument("--max-orders", type=int, default=600, help="per UTC day")
    ap.add_argument("--max-errors", type=int, default=5)
    ap.add_argument("--coins", nargs="+", default=["btc", "eth"])
    ap.add_argument("--timeframes", nargs="+", default=["5m", "15m"])
    ap.add_argument("--dry-run", action="store_true", help="log what would be sent; place nothing")
    ap.add_argument("--maker", action="store_true",
                    help="copy the paper run's post-only BUYs as real post-only BUYs (cancelled after --ttl-ms) "
                         "instead of its taker orders")
    ap.add_argument("--ttl-ms", type=int, default=2000, help="--maker: cancel the resting order this long after sending")
    ap.add_argument("--reset-halt", action="store_true", help="clear a halt (after you fixed its cause) and exit")
    a = ap.parse_args()
    m = Mirror(a, load_env())
    if a.reset_halt:
        m.state["halted"] = None
        m.save()
        print("halt cleared")
        return 0
    asyncio.run(m.run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
