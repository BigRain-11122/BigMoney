import json,io,os
for p in ("results/etf_book_swap_stack.json","results/etf_book_swap_toll.json","results/etf_book_swap_effect.json"):
    d=json.load(io.open(p,encoding="utf-8"))
    ks={k:v for k,v in d.items() if not isinstance(v,(list,dict))}
    print(p, json.dumps(ks,ensure_ascii=False)[:400])
