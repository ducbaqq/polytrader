"""`polydata paper recover RUN_DIR [--config FILE]`: rebuild a paper run's outputs from its session.

For a run whose process died after the session was closed (`session/manifest.json` exists) but before
`write_paper_run` (no `results.json`), e.g. killed for memory during the end-of-run voids build. The run's orders and
fills lived in memory and are gone; the session replay (`parity.replay`, the same code as the parity check)
reproduces them from the recorded rows. The outputs are the replay's, so there is nothing to compare them with:
`results.json` has `recovered: true` and `parity: null`, and the live process figures (lags, connections, router
counters) are absent. `log.txt` (the live run's status lines) is left as it is; the strategy's own lines from the
replay go to `log.recovered.txt`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import yaml

from polydata.bt import runs, validate
from polydata.bt.strategy import get_strategy


def recover(run_dir: Path, config: Path | None = None, *, keep_parquet: bool = False, echo=print) -> dict:
    from polydata.paper import parity
    from polydata.paper.results import _clean, paper_version

    d = Path(run_dir)
    if (d / "results.json").exists():
        raise SystemExit(f"error: {d} already has results.json; nothing to recover")
    mf = d / "session" / "manifest.json"
    if not mf.exists():
        raise SystemExit(f"error: {mf} is missing: the session was never closed, so it cannot be replayed")
    if not (d / "config.yaml").exists():
        if config is None:
            raise SystemExit(f"error: {d} has no config.yaml; pass the run's config with --config FILE")
        cfg_d = yaml.safe_load(Path(config).read_text()) or {}
        (d / "config.yaml").write_text(yaml.safe_dump(cfg_d, sort_keys=True))
    cfg, man = parity.load_run(d)
    rep = parity.replay(d)
    mk, never_opened = parity.replay_markets(d, rep)
    summary = runs.summary(rep, cfg)
    summary["verdict"] = None
    ndays = summary["n_days"]
    derived = parity.derived_results(mk, rep.orders, d / "session", man, never_opened)
    api_rows = derived.pop("api_trades.rows")
    summary.update(derived)
    bad = mk[mk["outcome_mismatch"]] if len(mk) else mk
    summary.update(
        usd_per_day=summary["pnl_usd"] / ndays if ndays else 0.0,
        rs=man.get("rs"), end_ms=man.get("end_ms"), clean_stop=man.get("clean_stop"),
        api_trades={"markets": None, "rows": api_rows}, parity=None, recovered=True,
        errors=[f"outcome mismatch {r.slug}: run settled {r.outcome} ({r.outcome_source}), Gamma says {r.gamma_outcome}"
                for r in bad.itertuples()],
    )
    summary = _clean(summary)
    prov = runs.provenance(get_strategy(cfg.strategy), cfg.params, [], "paper", validated=validate.is_validated(),
                           paper_version=paper_version(), recovered=True,
                           session_fingerprint=hashlib.sha256(mf.read_bytes()).hexdigest(),
                           elapsed_s=round(rep.elapsed_s, 1))
    (d / "provenance.json").write_text(json.dumps(prov, indent=1, sort_keys=True, default=str))
    rep.orders.to_parquet(d / "orders.parquet", index=False)
    rep.fills.to_parquet(d / "fills.parquet", index=False)
    rep.equity.to_parquet(d / "equity.parquet", index=False)
    mk.to_parquet(d / "markets.parquet", index=False)
    rep.decisions.to_parquet(d / "decisions.parquet", index=False)
    lines = list(map(str, rep.log))
    (d / "log.recovered.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
    (d / "results.json").write_text(json.dumps(summary, indent=1, sort_keys=True, allow_nan=False) + "\n")
    if not keep_parquet:
        shutil.rmtree(d / "session" / "parquet", ignore_errors=True)
    echo(f"# recovered {d}: P&L ${summary['pnl_usd']:.2f} (Polymarket outcomes ${summary['pnl_usd_gamma']:.2f}), "
         f"{summary['orders']} orders, {summary['fills']} fills, {summary['markets']} markets, "
         f"{summary['voided']} voided, outcome mismatches {summary['outcome_mismatches']}")
    return summary


__all__ = ["recover"]
