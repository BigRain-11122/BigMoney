import json,io
d=json.load(io.open("results/etf_book_exposure_crowding.json",encoding="utf-8"))
print("BY_PACK:",json.dumps(d["corr_by_pack"],ensure_ascii=False))
