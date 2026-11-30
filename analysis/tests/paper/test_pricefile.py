import asyncio
import json

from polydata.paper.feeds.pricefile import NAME, PriceFileFeed, parse_line


def line(sym="btcusd", pts=((1000, "59035.5"),), channel="prices.crypto", recv=1500):
    return json.dumps({"recv_ms": recv, "channel": channel, "type": "update", "symbol": sym, "points": [list(p) for p in pts]})


def test_parse_line_maps_to_rtds_rows_and_dedupes():
    last = {}
    rows = parse_line(line(pts=((1000, "59035.5"), (2000, "59036.25"))), last)
    assert [r[0] for r in rows] == ["rtds_price", "rtds_price"]
    assert rows[0][1] == ("crypto_prices_chainlink", "btc/usd", "1000", "59035.5", str(590355 * 10**17), "1500", "f")
    assert parse_line(line(pts=((2000, "59036.25"),)), last) == []  # a snapshot repeating a point
    assert parse_line(line(channel="prices.crypto.twap", pts=((3000, "1"),)), last) == []
    assert parse_line("not json", last) == [] and parse_line(json.dumps({"type": "gap"}), last) == []


def test_feed_tails_new_rows_and_reports_stale(tmp_path, monkeypatch):
    f = tmp_path / "2026-11-30.jsonl"
    f.write_text(line(pts=((500, "1.0"),)) + "\n")  # written before the feed started: skipped
    now = [10_000]
    got, events = [], []
    feed = PriceFileFeed(tmp_path, got.extend, lambda k, s, d: events.append((k, s)), lambda: now[0])
    monkeypatch.setattr(feed, "_path", lambda: f)

    async def go():
        t = asyncio.create_task(feed.run())
        await asyncio.sleep(0.1)
        with open(f, "a") as fh:
            fh.write(line(sym="ethusd", pts=((1000, "3000.5"),)) + "\n")
        await asyncio.sleep(0.1)
        now[0] += 6_000
        await asyncio.sleep(0.1)
        feed.stop()
        await t

    asyncio.run(go())
    assert [r[1][1] for r in got] == ["eth/usd"]
    assert events == [("ws_open", NAME), ("ws_stale", NAME), ("ws_close", NAME)]
