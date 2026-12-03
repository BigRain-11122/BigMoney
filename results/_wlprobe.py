import sys
sys.path.insert(0,'scripts')
import etf_book_window_label as W
print("ledger_bar:", W._ledger_bar())
try:
    import etf_book_order as O
    print("ledger_dates tail:", (O.ledger_dates() or [])[-3:])
except Exception as e:
    print("O err", e)
doc=W.read_published()
print("status:", doc.get("status"), "cut:", (doc.get("inputs") or {}).get("evidence_cutoff"), "ticket:", (doc.get("inputs") or {}).get("ticket_artifact"))
