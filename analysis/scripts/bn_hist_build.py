"""Binance public history zips -> parquet (1m bars per market type, funding rates)."""
import glob, io, sys, zipfile
from pathlib import Path
import pandas as pd
D = Path(sys.argv[1]); out = D / "parquet"; out.mkdir(exist_ok=True)
KC = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore"]
def read(z, names=None):
    with zipfile.ZipFile(z) as f:
        raw = f.read(f.namelist()[0])
    head = raw[:1].isalpha()
    return pd.read_csv(io.BytesIO(raw), header=0 if head else None, names=None if head else names)
for kind, pat in [("fut", "futures/um/monthly/klines/*/1m/*.zip"), ("spot", "spot/monthly/klines/*/1m/*.zip")]:
    for symdir in sorted(glob.glob(str(D / pat.rsplit("/", 3)[0] / "*"))):
        sym = Path(symdir).name; parts = []
        for z in sorted(glob.glob(symdir + "/1m/*.zip")):
            try:
                d = read(z, KC)
            except Exception as e:
                print("bad", z, e); continue
            d.columns = KC[:len(d.columns)]
            t = d.open_time.astype("int64"); t = t.where(t < 10**14, t // 1000)
            parts.append(pd.DataFrame({"t": t, "o": d.open, "h": d.high, "l": d.low, "c": d.close, "qv": d.quote_volume, "n": d.trades, "tbq": d.taker_buy_quote}).astype({"o": "float32", "h": "float32", "l": "float32", "c": "float64", "qv": "float32", "tbq": "float32", "n": "int32"}))
        if parts:
            df = pd.concat(parts).drop_duplicates("t").sort_values("t"); df.insert(0, "sym", sym)
            (out / kind).mkdir(exist_ok=True); df.to_parquet(out / kind / f"{sym}.parquet", index=False)
            print(kind, sym, len(df), pd.to_datetime(df.t.iloc[0], unit="ms"), pd.to_datetime(df.t.iloc[-1], unit="ms"), flush=True)
parts = []
for z in sorted(glob.glob(str(D / "futures/um/monthly/fundingRate/*/*.zip"))):
    d = read(z, ["calc_time", "funding_interval_hours", "last_funding_rate"]); d.columns = ["t", "interval_h", "rate"][:len(d.columns)]
    d.insert(0, "sym", Path(z).parent.name); parts.append(d)
f = pd.concat(parts).sort_values(["sym", "t"]); f.to_parquet(out / "funding.parquet", index=False)
print("funding", len(f), f.groupby("sym").size().to_dict())
