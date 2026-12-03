import json,io
d=json.load(io.open("results/etf_book_exposure_crowding.json",encoding="utf-8"))
db=d["drop_exposure"]
print("DROP:",{k:db[k] for k in ("n_instruments_removed","universe_before","universe_after","cagr_with","cagr_without","drag_pp","drag_fraction_of_base","sharpe_without","maxdd_without","verdict")})
print("CROWD:",json.dumps(d["crowding"],ensure_ascii=False))
print("TIME_W:",json.dumps(d["exposure_time_weight"],ensure_ascii=False))
rows=sorted(d["rebalances"],key=lambda x:-x["top_share"])[:8]
for r in rows: print(r["date"],r["top_exposure"],r["top_share"],r["n_names"],r["scale"],r["exposures"])
