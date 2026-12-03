import re, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
src = open('Tools/s6_chain_bmc.py', encoding='utf-8').read()
m = re.findall(r'Leg\(\s*["\']([A-Za-z0-9_\-]+)', src)
print("legs", len(m))
keys = ['year_gate','liquidity','year_line','derisk','late_sheet','calendar_distance','swap','seat_mde','year_concentration','holder_patience']
for k in keys:
    hits = [x for x in m if k in x]
    print(k, '->', hits[:8])
