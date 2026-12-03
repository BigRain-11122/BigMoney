import json,io
d=json.load(io.open("results/etf_book_band_ruler.json",encoding="utf-8"))
print("card last_bar:", ((d.get("panels") or {}).get("card") or {}).get("last_bar"))
w=json.load(io.open("results/etf_book_window_label.json",encoding="utf-8"))
print("wl cut:", (w.get("inputs") or {}).get("evidence_cutoff"), "ticket:", (w.get("inputs") or {}).get("ticket_artifact"))
