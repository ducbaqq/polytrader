"""scripts/live/price_feed_export.py: capture lines -> recorder-format rtds_price hour files."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "price_feed_export", Path(__file__).resolve().parents[2] / "scripts" / "live" / "price_feed_export.py")
pfe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pfe)

H = 3_600_000
DAY0 = 1796083200000  # 2026-12-01 00:00 UTC


def line(recv, sym, points, channel="prices.crypto"):
    return json.dumps({"recv_ms": recv, "channel": channel, "type": "update", "symbol": sym, "source": "chainlink",
                       "points": points}) + "\n"


def test_parse_keeps_only_new_points_and_formats_the_row():
    last = {}
    rows = pfe.parse(line(1000, "btcusd", [[10, "59035.17"], [11, "59036.5"]]), last)
    assert [r[0] for r in rows] == [1000, 1000] and last == {"btc/usd": 11}
    assert rows[0][1] == "1000\tcrypto_prices_chainlink\tbtc/usd\t10\t59035.17\t59035170000000000000000\t\tf\n"
    assert pfe.parse(line(2000, "btcusd", [[11, "1"], [12, "2"]]), last)[0][1].split("\t")[3] == "12"  # 11 is a replay
    assert pfe.parse(line(2000, "btcusd", [[13, "2"]], channel="prices.crypto.twap"), last) == []
    assert pfe.parse("not json", last) == []


def test_export_writes_finished_hours_once(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "2026-11-30.jsonl").write_text(line(DAY0 - 500, "ethusd", [[DAY0 - 1000, "1600"]]))
    (src / "2026-12-01.jsonl").write_text(
        line(DAY0 + 100, "ethusd", [[DAY0 - 1000, "1600"], [DAY0, "1601"]])  # the first point came yesterday
        + line(DAY0 + H + 5, "btcusd", [[DAY0 + H, "59000"]])
        + line(DAY0 + 2 * H + 5, "btcusd", [[DAY0 + 2 * H, "59001"]]))
    now = DAY0 + 2 * H + 30 * 60_000  # hour 02 is still being written
    assert pfe.export_day(src, out, "2026-12-01", 0, now) == 2
    assert sorted(p.parent.name for p in out.rglob("*.zst")) == ["00", "01"]
    text = subprocess.run(["zstd", "-dc", str(out / "2026-12-01" / "00" / "rtds_price.polybolt.tsv.zst")],
                          capture_output=True, check=True).stdout.decode().splitlines()
    assert text[0].split("\t") == ["recv_ms", "topic", "symbol", "ts_ms", "value", "full_accuracy_value",
                                    "server_ts_ms", "conn"]
    assert len(text) == 2 and text[1].startswith(f"{DAY0 + 100}\tcrypto_prices_chainlink\teth/usd\t{DAY0}\t1601.0")
    assert pfe.export_day(src, out, "2026-12-01", 0, now) == 0  # existing hours are left alone
