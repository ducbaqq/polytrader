"""`publish_orders`: the live order feed (`live_orders.jsonl`) carries every order event and fill of the run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bt"))

from test_fakefeed import fake_run  # noqa: E402

from polydata.paper.runner import PaperOpts  # noqa: E402


def test_live_orders_file_matches_the_run(tmp_path, monkeypatch):
    cfg, d, run, feed, vc = fake_run(tmp_path, monkeypatch, PaperOpts(tick_ms=50, duration_s=20 * 60, publish_orders=True))
    rows = [json.loads(line) for line in (d / "live_orders.jsonl").read_text().splitlines()]
    orders, fills = pd.read_parquet(d / "orders.parquet"), pd.read_parquet(d / "fills.parquet")
    pub_o = [r for r in rows if r["type"] == "order"]
    pub_f = [r for r in rows if r["type"] == "fill"]
    assert len(fills) > 5 and len(pub_f) == len(fills) and len(pub_o) == len(orders)
    assert [(r["order_id"], r["event"], r["slug"]) for r in pub_o] == list(
        zip(orders.order_id.astype(int), orders.event, orders.slug))
    placed = [r for r in pub_o if r["event"] == "placed"]
    assert placed and all(r["wall_ms"] >= r["ms"] and r["px"] is not None and r["size"] > 0 for r in placed)
    assert abs(sum(r["size"] for r in pub_f) - float(fills["size"].sum())) < 1e-9


def test_no_file_by_default(tmp_path, monkeypatch):
    cfg, d, run, feed, vc = fake_run(tmp_path, monkeypatch)
    assert not (d / "live_orders.jsonl").exists()
