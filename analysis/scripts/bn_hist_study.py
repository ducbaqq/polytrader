"""Binance history, first pass of ideas 2-4. Usage: bn_study.py DIR design|holdout
design = 2023-11..2025-10, holdout = 2025-11..2026-10. Costs: futures taker 5 bps + 1 bp slippage per side; spot 10 bps."""
import glob, itertools, sys
from pathlib import Path
import numpy as np, pandas as pd
D = Path(sys.argv[1]) / "parquet"; PERIOD = sys.argv[2]
lo, hi = ("2023-11-01", "2025-11-01") if PERIOD == "design" else ("2025-11-01", "2026-11-01")
def hourly(kind):
    out = {}
    for p in sorted(glob.glob(str(D / kind / "*.parquet"))):
        d = pd.read_parquet(p, columns=["t", "c"]); s = pd.Series(d.c.values, index=pd.to_datetime(d.t, unit="ms"))
        out[Path(p).stem.replace("USDT", "")] = s.resample("1h").last()
    return pd.DataFrame(out)
F = hourly("fut"); F = F.drop(columns=[c for c in ["HYPE"] if c in F])
Fp = F[(F.index >= lo) & (F.index < hi)]
ann = lambda r, per: (r.mean() * per, r.mean() / r.std() * np.sqrt(per) if r.std() > 0 else np.nan)
print(f"== {PERIOD} {lo}..{hi}, {Fp.shape[1]} coins")

# ---- 2. funding carry (short perp, long spot), always on and conditional
fu = pd.read_parquet(D / "funding.parquet"); fu["ts"] = pd.to_datetime(fu.t, unit="ms").dt.floor("h"); fu["c"] = fu.sym.str.replace("USDT", "")
R = fu.pivot_table(index="ts", columns="c", values="rate").drop(columns=["HYPE"], errors="ignore")
Rp = R[(R.index >= lo) & (R.index < hi)]; yrs = (pd.Timestamp(hi) - pd.Timestamp(lo)).days / 365
print("2. funding, always-on, % per year by coin:", (Rp.sum() / yrs * 100).round(1).sort_values(ascending=False).to_dict())
print("   average of 19 coins %/yr:", round(Rp.sum().mean() / yrs * 100, 2), "| BTC+ETH:", round(Rp[["BTC", "ETH"]].sum().mean() / yrs * 100, 2), "(entry+exit cost once: 0.32%)")
for thr in (0.0, 0.0001, 0.0002):   # hold a coin while its trailing 3-day mean funding (per 8h-equivalent event) > thr; 0.32% per switch round trip
    trail = R.rolling(9, min_periods=9).mean().shift(1); on = (trail > thr)[(R.index >= lo) & (R.index < hi)]
    gross = (Rp * on).sum(); switches = on.astype(int).diff().abs().sum() / 2; net = gross - switches * 0.0032
    print(f"   conditional thr {thr*100:.2f}%/event: gross {gross.mean()/yrs*100:.2f}%/yr, net {net.mean()/yrs*100:.2f}%/yr per coin slot, time on {on.mean().mean()*100:.0f}%, switches/coin/yr {switches.mean()/yrs:.1f}")

# ---- 3. trend: time-series and cross-sectional momentum on daily closes (00:00 UTC), cost 6 bps per unit turnover
Dly = F.resample("1D").last(); ret = Dly.pct_change()
vol = ret.rolling(30).std().shift(1)
for n in (3, 7, 14, 28):
    sig = np.sign(Dly.pct_change(n)).shift(1); w = (sig * (0.02 / vol)).clip(-3, 3) / F.shape[1]   # 2% daily vol target per coin
    pnl = (w * ret).sum(axis=1) - w.diff().abs().sum(axis=1) * 0.0006
    p = pnl[(pnl.index >= lo) & (pnl.index < hi)]; a, sh = ann(p, 365)
    print(f"3a. time-series momentum {n}d: {a*100:.1f}%/yr (portfolio at 2% daily vol per coin), Sharpe {sh:.2f}")
for n in (7, 28):
    rk = Dly.pct_change(n).rank(axis=1, pct=True); w = ((rk > 0.75).astype(float) - (rk < 0.25).astype(float)) / 5
    w = w[w.index.day_of_week == 0].reindex(w.index).ffill().shift(1)   # weekly rebalance on Monday
    pnl = (w * ret).sum(axis=1) - w.diff().abs().sum(axis=1) * 0.0006
    p = pnl[(pnl.index >= lo) & (pnl.index < hi)]; a, sh = ann(p, 365)
    print(f"3b. cross-sectional momentum {n}d (long top 5, short bottom 5, weekly): {a*100:.1f}%/yr gross exposure 2x, Sharpe {sh:.2f}")
bh = ret[(ret.index >= lo) & (ret.index < hi)].mean(axis=1); a, sh = ann(bh, 365); print(f"    (buy and hold equal weight: {a*100:.1f}%/yr, Sharpe {sh:.2f})")

# ---- 4. pairs: hourly log-ratio z-score (7-day window), enter |z|>2, exit at 0, stop at |z|>4; 24 bps per round trip (4 legs)
L = np.log(F)
def pair(a, b, lo, hi, win=168, zin=2.0, zstop=4.0):
    s = L[a] - L[b]; z = ((s - s.rolling(win).mean()) / s.rolling(win).std()).shift(1)
    pos = np.zeros(len(s)); cur = 0; zv = z.values
    for i in range(len(s)):
        v = zv[i]
        if np.isnan(v): cur = 0
        elif cur == 0 and abs(v) > zin and abs(v) < zstop: cur = -np.sign(v)
        elif cur != 0 and (v * cur >= 0 or abs(v) > zstop): cur = 0
        pos[i] = cur
    pos = pd.Series(pos, index=s.index); pnl = pos * s.diff() - pos.diff().abs() * 0.0012   # 12 bps per entry or exit (2 legs x 6 bps)
    p = pnl[(pnl.index >= lo) & (pnl.index < hi)]; trades = (pos.diff().abs()[(pos.index >= lo) & (pos.index < hi)] > 0).sum() / 2
    return p.sum(), (p.mean() / p.std() * np.sqrt(8760) if p.std() > 0 else np.nan), trades
rows = [(a, b, *pair(a, b, lo, hi)) for a, b in itertools.combinations(F.columns, 2)]
P = pd.DataFrame(rows, columns=["a", "b", "ret", "sharpe", "trades"]); P["pair"] = P.a + "/" + P.b
print(f"4. pairs, all {len(P)}: mean total return {P.ret.mean()*100:.1f}% over the period, median Sharpe {P.sharpe.median():.2f}, share positive {(P.ret>0).mean()*100:.0f}%, trades/pair {P.trades.mean():.0f}")
print("   top 10 by Sharpe:", P.sort_values("sharpe", ascending=False).head(10)[["pair", "sharpe", "ret"]].round(2).values.tolist())
P.to_csv(Path(sys.argv[1]) / f"pairs_{PERIOD}.csv", index=False)
if PERIOD == "holdout" and (Path(sys.argv[1]) / "pairs_design.csv").exists():
    Dn = pd.read_csv(Path(sys.argv[1]) / "pairs_design.csv"); top = Dn.sort_values("sharpe", ascending=False).head(10).pair
    h = P[P.pair.isin(top)]; print(f"   design top-10 pairs on holdout: mean return {h.ret.mean()*100:.1f}%, mean Sharpe {h.sharpe.mean():.2f}, positive {(h.ret>0).sum()}/10")
