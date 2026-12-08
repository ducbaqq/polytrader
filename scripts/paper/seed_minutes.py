#!/usr/bin/env python3
"""Pre-run hook for hour-reversal: write a copy of the config with the last 24 h of minute closes in `params.seed`.

Usage: seed_minutes.py <config.yaml> <out.yaml>. Futures closes come from Binance's public 1-minute klines, spot from
the local Chainlink capture (`POLYDATA_PRICE_FEED_DIR`, the same source the run reads live). Public data only.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

COINS = ("btc", "eth")


def futures(coin: str) -> dict[int, float]:
    url = f"https://fapi.binance.com/fapi/v1/klines?symbol={coin.upper()}USDT&interval=1m&limit=1500"
    rows = json.load(urllib.request.urlopen(url, timeout=20))
    now = int(time.time() * 1000)
    return {int(r[0]) // 60000: float(r[4]) for r in rows if int(r[6]) < now}  # closed minutes only


def chainlink(feed_dir: Path) -> dict[str, dict[int, float]]:
    out: dict[str, dict[int, float]] = {c: {} for c in COINS}
    today = datetime.now(timezone.utc).date()
    for day in (today - timedelta(days=1), today):
        f = feed_dir / f"{day}.jsonl"
        if not f.exists():
            continue
        with f.open() as fh:
            for line in fh:
                if '"channel":"prices.crypto"' not in line:
                    continue
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                coin = str(m.get("symbol", ""))[:-3]
                if coin in out:
                    for ts, v in m.get("points") or []:
                        out[coin][int(ts) // 60000] = float(v)  # the last point of each minute wins
    return out


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    text = open(src).read()
    cfg = yaml.safe_load(text)
    cl = chainlink(Path(os.environ.get("POLYDATA_PRICE_FEED_DIR", "/opt/polytrader/live/price-feed")))
    seed = {}
    for coin in COINS:
        fut = futures(coin)
        mins = sorted(fut)[-1440:]
        seed[coin] = [[m, fut[m], cl[coin].get(m)] for m in mins]
        print(f"[seed] {coin}: {len(mins)} minutes, {sum(1 for r in seed[coin] if r[2])} with a Chainlink close")
    cfg.setdefault("params", {})["seed"] = seed
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    with open(dst, "w") as fh:
        fh.write(text.split("\nstrategy:")[0] + "\n")  # keep the header comments
        yaml.safe_dump(cfg, fh, default_flow_style=None, width=200)


if __name__ == "__main__":
    main()
