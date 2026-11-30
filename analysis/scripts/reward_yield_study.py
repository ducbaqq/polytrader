import json, urllib.request, concurrent.futures as cf, time, csv
R=[m for m in json.load(open("/tmp/reward_markets.json")) if m.get("rewards_config")]
def rate(m): return sum(float(c.get("rate_per_day") or 0) for c in m["rewards_config"])
def book(tok):
    for i in range(3):
        try:
            rq=urllib.request.Request("https://clob.polymarket.com/book?token_id="+tok, headers={"User-Agent":"research"})
            return json.load(urllib.request.urlopen(rq, timeout=15))
        except Exception as e:
            time.sleep(1+i)
    return None
def one(m):
    b=book(m["tokens"][0]["token_id"])
    if not b: return None
    bids=sorted(((float(x["price"]),float(x["size"])) for x in b.get("bids",[])), reverse=True)
    asks=sorted((float(x["price"]),float(x["size"])) for x in b.get("asks",[]))
    if not bids or not asks: return dict(q=m["question"][:70], rate=rate(m), ok=False)
    mid=(bids[0][0]+asks[0][0])/2; v=float(m["rewards_max_spread"])/100; mn=max(20.0,float(m["rewards_min_size"] or 0))
    S=lambda px: max(0.0,(v-abs(px-mid))/v)**2
    qb=sum(S(p)*s for p,s in bids if abs(p-mid)<v and s>=mn); qa=sum(S(p)*s for p,s in asks if abs(p-mid)<v and s>=mn)
    two_sided = not (0.10<=mid<=0.90)
    exist=min(qb,qa) if two_sided else max(min(qb,qa), max(qb,qa)/3)
    exist_hi=max(qb,qa)   # pessimistic: every competitor scores its full side
    ours=0.25*mn          # min size on both sides, half way between mid and the cutoff
    cap=mn*1.0            # bid on Yes at ~mid plus bid on No at ~1-mid
    return dict(q=m["question"][:70], slug=m["market_slug"], rate=rate(m), ok=True, mid=round(mid,4), spread=round(asks[0][0]-bids[0][0],4), v=v, min_size=mn,
                qb=round(qb,1), qa=round(qa,1), exist=round(exist,1), share=ours/(ours+exist), share_lo=ours/(ours+exist_hi), cap=cap,
                vol24=float(m.get("volume_24hr") or 0), chg1d=float(m.get("one_day_price_change") or 0), end=m.get("end_date"))
with cf.ThreadPoolExecutor(6) as ex: rows=[r for r in ex.map(one,R) if r]
ok=[r for r in rows if r["ok"]]
for r in ok: r["usd_day"]=r["share"]*r["rate"]; r["usd_day_lo"]=r["share_lo"]*r["rate"]; r["yield_day"]=r["usd_day"]/r["cap"]; r["yield_day_lo"]=r["usd_day_lo"]/r["cap"]
json.dump(ok, open("/tmp/reward_study.json","w"))
print(len(R),"rewarded,",len(ok),"with a two-sided book; total rate $/day",round(sum(r["rate"] for r in ok)))
import statistics as st
print("our share at min size, quantiles 10/50/90:", [round(x,3) for x in (st.quantiles([r["share"] for r in ok],n=10)[i] for i in (0,4,8))])
print("markets with no qualifying competitor quote:", sum(1 for r in ok if r["exist"]==0), " reward there $/day:", round(sum(r["rate"] for r in ok if r["exist"]==0)))
for label,key in (("expected","yield_day"),("pessimistic","yield_day_lo")):
    s=sorted(ok,key=lambda r:-r[key])
    for capital in (1000,5000,20000):
        c=u=n=0
        for r in s:
            if c+r["cap"]>capital: continue
            c+=r["cap"]; u+=r["usd_day" if key=="yield_day" else "usd_day_lo"]; n+=1
            if capital-c<20: break
        print(f"{label}: capital ${capital}: {n} markets, ${u:.0f}/day ({100*u/max(c,1):.2f}%/day)")
s=sorted(ok,key=lambda r:-r["yield_day"])
for r in s[:12]: print(round(r["usd_day"],2),"/day cap",r["cap"],"rate",r["rate"],"share",round(r["share"],2),"mid",r["mid"],"spr",r["spread"],"vol24",round(r["vol24"]),"chg",r["chg1d"],r["q"][:55])
