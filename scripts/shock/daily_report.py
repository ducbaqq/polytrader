#!/usr/bin/env python3
"""Generate a daily summary report for the BTC Shock Trader.

Reads the paper_trades.jsonl or live_orders.jsonl log files and produces
a summary of signals, trades, P&L, win rate, and latency percentiles.

Usage:
    python daily_report.py [--date YYYY-MM-DD] [--log-dir PATH]
"""

import argparse
import json
import os
import statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path


def load_events(log_dir: Path, date: str) -> tuple[list, list]:
    """Load paper trades and settlements for a given date."""
    trades = []
    settlements = []

    for fname in ["paper_trades.jsonl", "live_orders.jsonl"]:
        fpath = log_dir / fname
        if not fpath.exists():
            continue

        with open(fpath) as f:
            for line in f:
                try:
                    ev = json.loads(line)
                    ev_date = datetime.fromtimestamp(ev["ts"] / 1000).strftime("%Y-%m-%d")
                    if ev_date != date:
                        continue

                    if ev["type"] in ("paper_fill", "live_order"):
                        if ev.get("status") == "filled" or ev["type"] == "paper_fill":
                            trades.append(ev)
                    elif ev["type"] in ("paper_settlement", "live_settlement"):
                        settlements.append(ev)
                except (json.JSONDecodeError, KeyError):
                    continue

    return trades, settlements


def load_signals(log_dir: Path, date: str) -> list:
    """Load signals from telemetry."""
    signals = []
    tpath = log_dir / "telemetry.jsonl"
    if not tpath.exists():
        return signals

    with open(tpath) as f:
        for line in f:
            try:
                ev = json.loads(line)
                if ev.get("type") != "signal":
                    continue
                ev_date = datetime.fromtimestamp(ev["ts"] / 1000).strftime("%Y-%m-%d")
                if ev_date == date:
                    signals.append(ev)
            except (json.JSONDecodeError, KeyError):
                continue

    return signals


def percentile(arr: list, p: float) -> float:
    if not arr:
        return 0.0
    arr = sorted(arr)
    idx = int(len(arr) * p)
    return arr[min(idx, len(arr) - 1)]


def generate_report(log_dir: Path, date: str) -> str:
    trades, settlements = load_events(log_dir, date)
    signals = load_signals(log_dir, date)

    # Group by slug for settlement lookup
    settlements_by_slug = {s["slug"]: s for s in settlements}

    # Compute stats
    total_cost = 0.0
    total_settlement = 0.0
    total_fees = 0.0
    wins = 0
    losses = 0
    latencies = []

    for t in trades:
        slug = t.get("slug")
        cost = t.get("cost") or (t.get("fillShares", 0) * t.get("fillPrice", 0))
        fee = t.get("fee", 0)
        total_cost += cost
        total_fees += fee

        lat = t.get("latencyMs") or (t.get("ackMs", 0) - t.get("sendMs", 0))
        if lat:
            latencies.append(lat)

        # Check settlement
        s = settlements_by_slug.get(slug)
        if s:
            outcome = s.get("outcome")
            token = t.get("token")
            shares = t.get("fillShares") or t.get("shares")
            if outcome == token:
                total_settlement += shares
                wins += 1
            else:
                losses += 1

    pnl = total_settlement - total_cost
    win_rate = wins / (wins + losses) * 100 if (wins + losses) > 0 else 0

    # Latency stats
    lat_p50 = percentile(latencies, 0.5)
    lat_p90 = percentile(latencies, 0.9)
    lat_p99 = percentile(latencies, 0.99)

    # Binance latency from signals
    bn_latencies = [s.get("binanceLatencyMs", 0) for s in signals if s.get("binanceLatencyMs")]
    bn_p50 = percentile(bn_latencies, 0.5)
    bn_p90 = percentile(bn_latencies, 0.9)

    lines = [
        f"═══════════════════════════════════════════════════",
        f"  BTC Shock Trader - Daily Report",
        f"  Date: {date}",
        f"═══════════════════════════════════════════════════",
        f"",
        f"📊 Trading Summary",
        f"  Signals detected:    {len(signals):,}",
        f"  Trades executed:     {len(trades):,}",
        f"  Resolved:            {wins + losses:,}",
        f"",
        f"📈 Performance",
        f"  Wins / Losses:       {wins} / {losses}  ({win_rate:.1f}%)",
        f"  Total cost:          ${total_cost:,.2f}",
        f"  Settlement value:    ${total_settlement:,.2f}",
        f"  Fees:                ${total_fees:,.2f}",
        f"  Net P&L:             ${pnl:,.2f}",
        f"",
        f"⏱️  Latency (ms)",
        f"  Binance event→recv:  p50={bn_p50:.0f}  p90={bn_p90:.0f}",
        f"  Order RTT:           p50={lat_p50:.0f}  p90={lat_p90:.0f}  p99={lat_p99:.0f}",
        f"",
        f"═══════════════════════════════════════════════════",
    ]

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate daily report for BTC Shock Trader")
    parser.add_argument("--date", default=datetime.utcnow().strftime("%Y-%m-%d"),
                        help="Report date (YYYY-MM-DD)")
    parser.add_argument("--log-dir", default="./data/shock",
                        help="Log directory")
    parser.add_argument("--telegram", action="store_true",
                        help="Send report via Telegram")
    args = parser.parse_args()

    log_dir = Path(args.log_dir)
    report = generate_report(log_dir, args.date)
    print(report)

    if args.telegram:
        import urllib.parse
        import urllib.request

        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if token and chat_id:
            try:
                data = urllib.parse.urlencode({
                    "chat_id": chat_id,
                    "text": report[:4000],
                }).encode()
                url = f"https://api.telegram.org/bot{token}/sendMessage"
                urllib.request.urlopen(url, data=data, timeout=20)
                print("\n[telegram] Report sent")
            except Exception as e:
                print(f"\n[telegram] Failed: {e}")


if __name__ == "__main__":
    main()
