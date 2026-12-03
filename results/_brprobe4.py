import sys,json,io
sys.path.insert(0,'scripts')
import etf_book_band_ruler as B
d=B.read_published()
print("published panels:", json.dumps(d.get("panels"), ensure_ascii=False)[:300])
raw=json.load(io.open("results/etf_book_band_ruler.json",encoding="utf-8"))
print("raw panels:", json.dumps(raw.get("panels"), ensure_ascii=False)[:300])
