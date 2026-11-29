"""`polydata paper recover`: a run that died after its session was closed gets its outputs back from the replay."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bt"))

from test_fakefeed import fake_run  # noqa: E402

from polydata import cli as polydata_cli  # noqa: E402

OUTPUTS = ["results.json", "provenance.json", "orders.parquet", "fills.parquet", "equity.parquet", "markets.parquet",
           "decisions.parquet"]


def _recover(d: Path, monkeypatch, *extra: str) -> None:
    monkeypatch.setenv("PYTHONHASHSEED", "0")  # no re-exec
    polydata_cli.main(["paper", "recover", str(d), *extra])


def test_recover_matches_the_finished_run(tmp_path, monkeypatch):
    cfg, d, run, feed, vc = fake_run(tmp_path, monkeypatch)
    want = json.loads((d / "results.json").read_text())
    tables = {n: pd.read_parquet(d / n) for n in OUTPUTS if n.endswith(".parquet")}
    with pytest.raises(SystemExit, match="already has results.json"):
        _recover(d, monkeypatch)
    config = tmp_path / "the-config.yaml"
    config.write_text((d / "config.yaml").read_text())
    for n in [*OUTPUTS, "config.yaml"]:  # what a run killed before `write_paper_run` leaves: log.txt and the session
        (d / n).unlink()
    with pytest.raises(SystemExit, match="--config"):
        _recover(d, monkeypatch)
    _recover(d, monkeypatch, "--config", str(config))
    got = json.loads((d / "results.json").read_text())
    assert got["recovered"] is True and got["parity"] is None
    for k in ("pnl_usd", "pnl_usd_gamma", "orders", "fills", "markets", "voided", "admitted", "unresolved",
              "outcome_mismatches", "rs", "end_ms", "clean_stop"):
        assert got[k] == want[k], k
    assert want["fills"] > 5
    for n, df in tables.items():
        pd.testing.assert_frame_equal(pd.read_parquet(d / n), df, check_dtype=False)
    assert not (d / "session" / "parquet").exists()


def test_recover_needs_a_closed_session(tmp_path, monkeypatch):
    cfg, d, run, feed, vc = fake_run(tmp_path, monkeypatch)
    (d / "results.json").unlink()
    (d / "session" / "manifest.json").unlink()
    with pytest.raises(SystemExit, match="never closed"):
        _recover(d, monkeypatch)
