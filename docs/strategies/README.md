# Strategy journals

One file per strategy (`docs/strategies/<strategy>.md`, named like the strategy's registry name) holds
its hypothesis, the variants tried, results with links to run folders, lessons and status. Run
artifacts themselves are not committed (they live in `data/runs/`, shared through `polydata bt
push` / `pull`); only the journals, this glossary and `docs/runs-index.csv` are.

Research catalogue of strategy ideas: [research/strategy-ideas.md](../research/strategy-ideas.md).

Status: `idea` / `testing` / `candidate` / `paper` / `live` / `abandoned`.

## Where each strategy stands

Train data so far: 2026-11-24 (10:36–24:00 UTC). Chosen on the first half (windows before 17:15 UTC),
reported on the second half unchanged. No validation day yet (first: 2026-11-26).

| Strategy | Family | Tier | Status | Result in one line |
|---|---|---|---|---|
| [mm-binance-pull](mm-binance-pull.md) | market-making | sim | abandoned (baseline kept) | −$201/day; earns +0.6¢/sh spread, loses −1.6¢/sh to adverse selection |
| [mm-side-pull](mm-side-pull.md) | market-making | sim | abandoned | H1 +$18, H2 −$116 [−240, 6]; H2 adverse flow isn't preceded by Binance moves |
| [fair-value-deviation](fair-value-deviation.md) | fair-value | screen | promoted to sim | +6.0 / +5.1¢/sh per half, CIs span 0 |
| [hour-reversal](hour-reversal.md) | fair-value | sim, paper next | testing (pre-registered 2026-12-08) | after a strong hour the next 5m/15m window leans back 4-6 pts (3 years of Binance bars, every year); the opening book prices about 40% of it; net gap 1-3 pts on ETH 5m/15m and BTC 15m; mechanics run: 72% fills, adversely selected by the hold |
| [fv-taker](fv-taker.md) | fair-value | sim | abandoned | H1 +9.6¢/sh, H2 −4.9¢/sh [−13, 4]; margin 3–4¢ positive in both halves (post hoc, re-test on validation days) |
| [endgame-maker](endgame-maker.md) | endgame | sim | abandoned (5m) | validation 11-26 +$41, 11-29 −$54 (−$84 at 100/400 ms), paper −$29 / −$3. Earlier: V2 (5m, last 120 s): H1 +2.0c/sh [-5.9, 9.1], H2 +4.3c/sh [-3.0, 10.4] (80 mkts), +2.3c at 400 ms; edge is settlement, not spread |
| [endgame-maker-tf](endgame-maker-tf.md) | endgame | sim | failing (15m flat on 3 train days, negative at real order delays; 2026-12-02) | 15m validation 11-26 +$38, 11-29 +$21 (+$4 at 400 ms). Earlier: endgame-maker on 15m/1h/4h/1d, 5 variants: 15m last 300 s +7.1c/sh train, +5.2c/sh [-3.0, 12.1] held-out 11-27 (51 mkts), -$11 at 400 ms; 1h 3-8 fills (-$5/-$12), 4h/1d no fills: samples too small; calibration gap < 2c everywhere, CIs +-5-10c |
| [underdog-maker](underdog-maker.md) | fair-value (calibration) | sim | abandoned | V1 (5m, 300-120 s left, underdog mid 0.15-0.35): H1 +4.2c/sh [-5.5, 13.8], H2 -1.8c/sh [-11.7, 7.4] (176 mkts, 42 won); about -0.7c at 400 ms; same-data idea, no persistent edge |
| [complete-set-arb](complete-set-arb.md) | complete-set-arb | screen | abandoned | the two asks never sum below 1 in 5 s snapshots (break-even ≈ 0.97–0.99 after fees) |
| [xtf-arb](xtf-arb.md) | cross-timeframe | sim | abandoned | shared settlement holds (0/626 violations); Up_A + Down_B < 1 is real but tiny (H2 +1.9¢/pair [0.5, 3.4], ≈$1–4/half at visible size); in sim the legs fill together in 13/76 entries, P&L is unhedged legs |
| [open-gap](open-gap.md) | fair-value | screen | watchlist (held-out repeat +11.6c, n=26) | the open is not stale: book mid is already past the model (gap fair-ask-fee -3c at reveal on 11-24 and 11-27); best cell +2 s/6c +12c/sh on 11-24 (n 29), +12c [-14, 32] on 11-27 (n 26), +60 s mark flat |
| [thin-markets](thin-markets.md) | cross-timeframe | screen | abandoned | 1h/4h/daily priced off the 5m/15m/1h ending with it: L-implied fair forecasts no better than the thin mid; taker m=0.07 (chosen 11-24) 11-27 −1.3¢/sh [−17.5, 12.6], 18 fills |
| [settlement-lock](settlement-lock.md) | endgame | screen | abandoned | once the average locks the outcome, nothing is offered below 0.99 |
| [prestart](prestart.md) | fair-value | screen | abandoned | pre-start books are not mispriced: asks < 0.49 are thin-coin wide books or the underdog (taker -2 to -11c/sh on 11-24, flat on 11-27); 5m bids at 0.48 fill 6-12% and only when the side is losing (win 40-48%, -8c / -2c per sh); no frozen rule positive on both days |
| [streak-ladder](streak-ladder.md) | martingale | books + outcome-only | abandoned (filtered +$2 ladder: watchlist, see journal) | bet against a 3-in-a-row, +$2 per loss: first bet wins 52-58% (books) at ask 0.61-0.66, P&L -$73 / -$52 / -$430 on 11-24 / 11-27 / 11-26 (validation); at a 0.50 stand-in +4% (first bet 53% vs 50.4%, ~1.7 sigma); peak exposure $60-196 |
| [binance-momentum](binance-momentum.md) | momentum | screen | abandoned | negative in all four half-variants, CIs span 0; the book has already repriced |
| [martingale-streak-reversal](martingale-streak-reversal.md) | martingale | screen | abandoned | outcomes are close to independent; escalation only reshapes losses |
| [sharp-wallet copy (study)](../research/wallets.md) | copy-trading | study | abandoned | wallets chosen on H1 at the 49th pct of random sets on H2; copy +0.3–0.5¢/sh, CIs span 0 |
| [adverse-flow (study)](../research/adverse-flow.md) | market-making | study | done | 26 pre-fill features, none stable H1→H2; ~2/3 of adverse is inside the 200 ms cancel latency |
| [btc-shock-alts](btc-shock-alts.md) | latency-arb | sim + real orders | abandoned | sim +$220/day on BTC assumed a 250 ms taker hold; real orders wait 0.5-2.3 s after a shock. **Real orders 2026-11-29: 38 of 132 filled, -$24.** Rerun at the real hold: BTC about -$13 over 3 days; ETH 5m +$107-136 but 0 on the validation day and -$2 real; BTC 4h/1d no edge |
| [shock-maker](shock-maker.md) | latency-arb | sim + real | abandoned; NEX (live 2026-12-14) moves the book within 100 ms of a Binance shock, see docs/research/nex-first-day.md (2026-12-01: real test 41 orders, 1 fill; real post-only orders are acknowledged 0.1-5 s after a shock, not 55 ms; 0 fills in the first 11 real orders; backtest at 1-3.5 s latency: 80% fewer fills, -$16 to +$6 over 3 days against +$55) | post-only bid on the favoured side right after a BTC shock, cancelled after 2 s. The +10¢/sh markout needs an order on the book within a few hundred ms of the shock, which the current engine does not allow |
| [sweep-catcher](sweep-catcher.md) | market-making | sim | abandoned | quotes 3 / 5 / 8c from the mid, pulled on Binance moves: markout −1.4 / −0.4 / −0.3¢/sh on train days; sweeps are informed |
| [fv-maker](fv-maker.md) | fair-value | sim | abandoned | the dead taker signals as 2-5 s post-only bids (whole window, settlement minute, opening 5 s, BTC shock on alts): 10 s markout −0.8 / −0.8 / −1.5 / −2.3¢/sh on train days; the post-only entry alone is not the edge |
| [mm-location (study)](mm-location.md) | market-making | study | done | Amsterdam at measured 40-60 ms: break-even (BTC-only +1.05¢/sh on 11-27 did not repeat on 11-29: −0.14¢); London timing halves mm-binance-pull's markout loss (−1.6 → −0.8¢/sh at 50 ms; −0.2¢ at 20 ms, CI spans 0); still not positive |

## Validation queue

**2026-11-26 (first validation day), run 2026-11-27:** endgame-maker-v2 +$41.35/day (t 0.88, FAIL, positive again: keep testing); fv-taker-m3 −$66.86 (FAIL, abandoned); mm-side-pull +$137 at 200 ms but −$140 / −$138 at 100 / 400 ms (FAIL, luck, abandoned). Details in each journal.


**2026-11-26, the configs frozen on 2026-11-27, run 2026-11-29:** btc-shock-alts-btc +$220.66/day (t 2.47, FAIL on
t only; +$215 / +$206 at 100 / 400 ms); btc-shock-alts +$70.34 (t 0.66, FAIL, −$21 at 400 ms); endgame-maker-15m
+$37.53 (t 1.09, FAIL, −$2.52 at 400 ms). Details in each journal.

**2026-11-29 (second validation day), run 2026-11-30:** endgame-maker-v2 −$54.41 (FAIL, abandoned); endgame-maker-15m +$21.19 (FAIL on size and t, positive again: stays queued). btc-shock configs not run: abandoned on the real-order test. Hold probe (3,369 probes over 19 h): BTC 5m median 0.63 s, other 5m/15m/1h 0.18-0.24 s, BTC 4h 0.02 s. Chainlink prices still arrive on RTDS without a key after the 11-30 deadline.

Fixed on 2026-11-25, before any validation data exists. Each is run **unchanged** on every validation day
(first: 2026-11-26, then every third day) from the frozen configs in `analysis/configs/validation/`, with
`--latency-sweep`. Each run is one look and goes into the strategy's journal, pass or fail.

| Config | Why it's queued | Pass on a validation day means |
|---|---|---|
| `endgame-maker-v2.yaml` | positive in both train halves (+2.0 / +4.3 ¢/sh), CIs span 0 | the run's verdict passes; at minimum ¢/sh > 0 at 200 and 400 ms |
| `fv-taker-m3.yaml` | margin 3¢ positive in both halves, but chosen after seeing both (post hoc) | as above |
| `mm-side-pull.yaml` | best per-share markout on H1; checks whether H2's quiet-evening failure repeats | as above |
| `endgame-maker-15m.yaml` | (added 2026-11-27) 15m variant, quote in the last 300 s: chosen on train 11-24, held-out train 11-27 +5.2 c/sh [−3.0, 12.1]; same mechanism as V2 | as above |
| `btc-shock-alts.yaml` | (added 2026-11-27) after a >4σ BTC move in 1 s, take the favoured side of alt 5m/15m books (margin 3c). Event study positive on both train days (11-27 held out +9.2c [+5.1, +13.4] at 50 ms; London-emulated +8.1c [+2.1, +14.1]); adversarial review found no lookahead | as above |
| `btc-shock-alts-btc.yaml` | (added 2026-11-27) the same rule on BTC's own books (control): +$124–238/day in the sim on both days; London-emulated 60 s markout +10.6c / +15.3c | as above |

```bash
cd analysis && uv run polydata update --days 2026-11-26
for c in endgame-maker-v2 endgame-maker-15m btc-shock-alts btc-shock-alts-btc; do
  uv run polydata bt run configs/validation/$c.yaml --days 2026-11-26 --latency-sweep
done
```

## Family glossary

A strategy's `family` (a class attribute) names the run folder: `data/runs/<family>/<strategy>/...`.

| Family | What it is |
|---|---|
| `market-making` | Rests bids and asks inside the book and earns the spread; pulls quotes when informed flow (Binance moves) arrives. |
| `latency-arb` | Takes stale quotes right after a Binance or Chainlink move, before the book reprices. |
| `fair-value` | Trades the gap between the market price and a model price (Binance, Chainlink, time left, volatility). |
| `endgame` | Trades the last seconds of a window, when the outcome is nearly decided. |
| `complete-set-arb` | Buys or sells Up + Down together when the pair costs less or more than $1. |
| `cross-timeframe` | Trades inconsistencies between the 5m, 15m and 1h markets of one coin. |
| `momentum` | Bets that a recent move in price or probability continues. |
| `mean-reversion` | Bets that a recent move reverses. |
| `order-flow` | Trades on public trade flow and book imbalance. |
| `copy-trading` | Follows the trades of selected wallets. |
| `martingale` | Sizes up after losses (stake escalation schemes). |
| `sanity` | Trivial strategies that test the simulator (noop, buy-and-hold-up, always-cross, join-best); no edge expected. |

## Finding runs

`data/runs/index.parquet` has one row per run (derived; rebuilt from the run folders). A mirror of
its summary columns is committed as `docs/runs-index.csv`, so runs can be found from git alone.

```bash
cd analysis
uv run polydata bt runs                          # all runs
uv run polydata bt runs --strategy mm-binance-pull --passed
uv run polydata bt runs --family market-making --tag sweep:1124-ab12
uv run polydata bt runs --search "btc 5m"        # text over id, strategy, tags, coins, days, verdict
uv run polydata bt pull                          # fetch runs made on other machines, rebuild the index
uv run polydata sql "SELECT * FROM read_parquet('../data/runs/index.parquet') ORDER BY usd_per_day DESC LIMIT 20"
```

A run folder holds `config.yaml`, `provenance.json` (git commit, simulator and strategy versions,
data fingerprint), `results.json`, `orders.parquet`, `fills.parquet`, `equity.parquet`,
`markets.parquet` and `log.txt`. The same config, strategy version, simulator version and data give
the same `results.json` bytes.

## Journal template

```markdown
# <strategy-name>

**Family:** <family> | **Status:** idea | testing | candidate | paper | live | abandoned
**Current version:** <strategy_version from the latest run's provenance.json> | **sim_version:** <from the same file>

## Hypothesis
What edge, why it should exist, and who loses money to us.

## Variants tried
Count of strategy versions and parameter sets tried so far (the trial budget): <n>.
| Version | What changed | Why |
|---|---|---|

## Results
| Run | Days | Kind | $/day | Verdict | Notes |
|---|---|---|---|---|---|
Link run folders as `data/runs/<family>/<strategy>/<run_id>`. One line per run that matters, failures included.
Never list sealed-day results except from a `--final` run (give N, the number of final looks, and the verdict).

## Lessons
What the runs taught us, including what did not work.

## Next
```
