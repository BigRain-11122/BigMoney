import sys,json,io
sys.path.insert(0,'scripts')
import etf_book_band_ruler as B, etf_book_forward as FW
d=json.load(io.open("results/etf_book_band_ruler.json",encoding="utf-8"))
print("card last_bar:", ((d.get("panels") or {}).get("card") or {}).get("last_bar"))
print("panel keys:", list((d.get("panels") or {}).keys()))
print("panel_last_bar():", FW.panel_last_bar())
