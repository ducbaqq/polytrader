#!/usr/bin/env python3
"""Turn the PolyBolt Chainlink capture (price_feed.py) into recorder-format raw files, so `polydata build` sees
the Chainlink prices again after Polymarket switched the RTDS price topics off (2026-11-30 13:48:56 UTC).

Reads `<src>/<UTC day>.jsonl` and writes one file per finished hour:

  <out>/<day>/<HH>/rtds_price.polybolt.tsv.zst

with the recorder's `rtds_price` columns (recv_ms, topic, symbol, ts_ms, value, full_accuracy_value, server_ts_ms,
conn). topic is `crypto_prices_chainlink`, symbol `btc/usd`, conn `f`, server_ts_ms empty. recv_ms is the receive
time on the capture host (Amsterdam), not the recorder's (Singapore): see docs/RECORDER.md. Only points newer than
the last one of the same symbol are written (a re-subscribe replays two minutes of history). Hours that already have
a file are skipped; the hour being written by the capture is never exported. Standard library plus the `zstd` tool.

  price_feed_export.py [--src /opt/polytrader/live/price-feed] [--out /opt/polytrader/live/price-feed-raw]
                       [--days 2026-11-30 ...] [--after-ms 1796046536000]

On the droplet a timer runs it hourly and copies <out> to the bucket's raw/ prefix (price-feed-export.sh).
"""
from __future__ import annotations

import argparse
import calendar
import json
import subprocess
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

HEADER = "recv_ms\ttopic\tsymbol\tts_ms\tvalue\tfull_accuracy_value\tserver_ts_ms\tconn\n"
RTDS_END_MS = 1796046536000  # 2026-11-30 13:48:56 UTC: the recorder's own rtds_price rows stop here


def parse(line: str, last_ts: dict) -> list[tuple[int, str]]:
    """(recv_ms, TSV row) for the new Chainlink points of one capture line; updates last_ts[symbol]."""
    try:
        m = json.loads(line)
    except ValueError:
        return []
    if not isinstance(m, dict) or m.get("channel") != "prices.crypto" or not m.get("symbol") or not m.get("recv_ms"):
        return []
    sym = str(m["symbol"])
    symbol = f"{sym[:-3]}/usd" if sym.endswith("usd") else sym
    recv = int(m["recv_ms"])
    out = []
    for p in m.get("points") or []:
        try:
            ts, v = int(p[0]), Decimal(str(p[1]))
        except (TypeError, ValueError, IndexError, InvalidOperation):
            continue
        if ts <= last_ts.get(symbol, 0):
            continue
        last_ts[symbol] = ts
        out.append((recv, f"{recv}\tcrypto_prices_chainlink\t{symbol}\t{ts}\t{float(v)!r}\t{int(v * 10**18)}\t\tf\n"))
    return out


def tail_ts(path: Path, last_ts: dict, lines: int = 2000) -> None:
    """Seed last_ts from the end of the previous day's file (no duplicates across midnight)."""
    if not path.exists():
        return
    with open(path, "rb") as f:
        f.seek(0, 2)
        start = max(0, f.tell() - 600 * lines)
        f.seek(start)
        for ln in f.read().decode("utf-8", "replace").splitlines()[1 if start else 0:]:  # a cut first line is dropped
            parse(ln, last_ts)


def export_day(src: Path, out: Path, day: str, after_ms: int, now_ms: int) -> int:
    path = src / f"{day}.jsonl"
    if not path.exists():
        return 0
    last_ts: dict[str, int] = {}
    prev = time.strftime("%Y-%m-%d", time.gmtime(calendar.timegm(time.strptime(day, "%Y-%m-%d")) - 86400))
    tail_ts(src / f"{prev}.jsonl", last_ts)
    hours: dict[int, list[str]] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            for recv, row in parse(ln, last_ts):
                if recv > after_ms:
                    hours.setdefault(recv // 3_600_000, []).append(row)
    written = 0
    for h, rows in sorted(hours.items()):
        if (h + 1) * 3_600_000 > now_ms - 60_000:
            continue  # the hour is not finished
        d = time.strftime("%Y-%m-%d", time.gmtime(h * 3600))
        dest = out / d / f"{h % 24:02d}" / "rtds_price.polybolt.tsv.zst"
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        with open(tmp, "wb") as fh:
            subprocess.run(["zstd", "-q", "-c"], input=(HEADER + "".join(rows)).encode(), stdout=fh, check=True)
        tmp.replace(dest)
        written += 1
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default="/opt/polytrader/live/price-feed")
    ap.add_argument("--out", default="/opt/polytrader/live/price-feed-raw")
    ap.add_argument("--days", nargs="*", help="UTC days (default: yesterday and today)")
    ap.add_argument("--after-ms", type=int, default=RTDS_END_MS, help="skip rows received at or before this time")
    a = ap.parse_args()
    now = time.time()
    days = a.days or [time.strftime("%Y-%m-%d", time.gmtime(now - 86400)), time.strftime("%Y-%m-%d", time.gmtime(now))]
    n = sum(export_day(Path(a.src), Path(a.out), d, a.after_ms, int(now * 1000)) for d in days)
    print(f"price-feed export: {n} hour file(s) written for {' '.join(days)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
