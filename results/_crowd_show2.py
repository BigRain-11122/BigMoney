import json,io
d=json.load(io.open("results/etf_book_exposure_crowding.json",encoding="utf-8"))
print("CORR:",json.dumps(d["correlation"],ensure_ascii=False))
rs=sorted(d["corr_rebalances"],key=lambda x:-x["mean_pairwise_corr"])[:5]
for r in rs: print(" highest",r)
rs=sorted(d["corr_rebalances"],key=lambda x:x["mean_pairwise_corr"])[:5]
for r in rs: print(" lowest",r)
