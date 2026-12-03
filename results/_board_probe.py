import json,io,glob
for p in ("results/etf_premium/PREMIUM-SUBSCRIPTION.json","results/etf_premium/premium_latest.json"):
    try:
        d=json.load(io.open(p,encoding="utf-8"))
    except Exception as e:
        print(p,"ERR",e); continue
    keys=[k for k in d if k in ("session","board_session","evidence_cutoff","generated","asof")]
    print(p,{k:d[k] for k in keys})
    if "legs" in d: print("  n_legs",len(d["legs"]),"first",d["legs"][0] if d["legs"] else None)
