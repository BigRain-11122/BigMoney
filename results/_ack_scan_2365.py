import json,glob,os
st=json.load(open('state-bm-c.json',encoding='utf-8'))
ack=set(st.get('orders_ack') or [])
names=[os.path.basename(p)[:-3] for p in glob.glob('fleet/orders/O-*.md')]
un=[n for n in names if n not in ack and n+'.md' not in ack]
print('orders_total',len(names),'acked',len(ack),'unacked',len(un))
print('UNACKED',un)
