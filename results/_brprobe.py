import json,io
d=json.load(io.open("results/etf_book_band_ruler.json",encoding="utf-8"))
print("band_ruler keys:", {k:d[k] for k in d if k in ("asof","evidence_cutoff","session","bar","generated")})
w=json.load(io.open("results/etf_book_window_label.json",encoding="utf-8"))
print("window_label:", {k:w[k] for k in w if k in ("asof","evidence_cutoff","session","bar","generated")})
