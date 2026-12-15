# CLAUDE.md

Guidelines for AI assistants working on this codebase.

## Layout

- `src/recorder/`: market data recorder (TypeScript). Runs as the `polytrader-recorder` systemd service on
  the droplet. Every change affects live data collection, so keep it backward compatible and record format
  changes in `docs/RECORDER.md` (streams/columns + the data quality log).
- `analysis/`: `polydata` Python package (uv). Mirrors the Spaces bucket, builds Parquet and exposes
  DuckDB views. Column types live in `analysis/src/polydata/schema.py`; update it whenever the recorder
  adds a stream or column.
- `analysis/src/polydata/paper/`: paper runner (live feeds, simulated fills; guide `docs/PAPER.md`).
- `scripts/live/`: the real-order mirror of a paper run (runs on the paper droplet, own Python environment).
- `scripts/recorder/`: droplet scripts (`verify.py` data checks, `archive.sh` hourly Spaces upload).

## Rules

- **The repo is public.** Never commit secrets, IPs, hostnames or bucket credentials. They belong in
  `.env` (see `.env.example`).
- **Backtests must not look ahead.** Join on `recv_ms` (our receive time) with `ASOF JOIN`, not on
  exchange timestamps, and check the data quality log in `docs/RECORDER.md` for affected periods.
- Recorder TSV columns may only be **appended** (the analysis build fills missing columns with NULL for
  older files). Never reorder or rename them.
- Test SQL against real data before committing, e.g. `cd analysis && uv run polydata sql "..."`.
- After changing `analysis/`, run `cd analysis && uv run pytest`.
- After changing `src/recorder/`, run `npm run build`. Deploy steps are in `docs/RECORDER.md#operations`.

- **The paper runner never places real orders** (no keys, signing or order endpoints). Trust a paper result only after `polydata paper replay` parity passes.
- **Real orders come only from `scripts/live/`** (guide `scripts/live/README.md`): `mirror.py` copies a paper run's simulated orders at small size, with a loss limit and other stops (`--maker`: its post-only orders, cancelled after 2 s); `hold_probe.py` and `ladder_probe.py` send unmatchable timing probes; `post_probe.py` times a minimum-size post-only bid at 0.01, cancelled at once; `reward_quote.py` keeps one minimum-size resting quote in one market for the liquidity-reward test. `nex_probe.py` times orders on the NEX sandbox (test money only). Each new use of real orders needs the user's explicit OK. Never add order placement to the `polydata` package, never loosen a stop or raise the size without the user's explicit OK, and keep `configs/paper/btc-shock-live.yaml` frozen while the test runs.

## Backtester (`analysis/src/polydata/bt/`, `screen.py`)

Guide: `docs/BACKTESTER.md`. Journals: `docs/strategies/`.

- **Never tune on, or read, sealed days** (every third day from 2026-11-25; hidden in the views). Reading them
  needs `include_sealed=True` with a purpose and is logged as a look.
- **`--final` only after `bt validate` passes for the current `sim_version`**, and at most once per
  (strategy version, sim version, data). Each final run is a look that raises the bar for every strategy.
- **Every run that matters gets a line** in its strategy journal (`docs/strategies/<strategy>.md`), including
  failures and the variant count.
- **Run folders live under `data/runs`** (gitignored) and are shared with `polydata bt push`. Commit only
  journals, the glossary and `docs/runs-index.csv`.
- **A change to `bt/` simulator files, `bt/strategies/sanity.py`, `fees.py` or the data layer (`views.py`,
  `build.py`, `schema.py`) changes `sim_version`**, so re-run `bt validate` before trusting results or using
  `--final`.
- **Strategies use only `ctx`** and the handler arguments: no DuckDB, files, clocks or global state, so the same
  class can run in the live runner.
- A screen can only reject or promote; only a simulator run can pass.
