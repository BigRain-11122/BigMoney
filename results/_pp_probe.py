import io
rows=[l.strip().split(",") for l in io.open("results/etf_premium/premium_history.csv",encoding="utf-8").read().splitlines()]
head=rows[0]; body=rows[1:]
print("head:",head)
sub=[r for r in body if len(r)>1 and r[1]=="159655"]
print("n_159655:",len(sub))
for r in sub[-5:]: print(r)
print("all last 3:", body[-3:])
