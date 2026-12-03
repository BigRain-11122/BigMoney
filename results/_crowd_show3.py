import json,io
d=json.load(io.open("results/etf_book_exposure_crowding.json",encoding="utf-8"))
print("BY_TOP:",json.dumps(d.get("corr_by_top_exposure"),ensure_ascii=False,indent=1))
