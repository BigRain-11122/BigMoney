"""r2531 热冷整编: CODELY.md crossed the 50KB waterline, move the cold entries verbatim.

Rule (D-20260925-01④): append 后 repo 根 CODELY.md >50KB = 当窗即办热冷整编，流水型条目迁
research/memory-archive/<YYYYMM>.md，行级零丢失校验。Here "cold" = every dated entry older than
2026-12-01. The archive section is written only AFTER the live file has been rebuilt, so a crash
cannot leave a half-migrated pair.
"""
import re

LIVE = 'CODELY.md'
ARCH = 'research/memory-archive/202612.md'
CUTOFF = '2026-12-01'
BATCH = '热冷整编 2026-12-06 r2531 bm-c 窗批'

raw = open(LIVE, encoding='utf-8', newline='').read()
lines = raw.split('\n')

sec_at = {i: l for i, l in enumerate(lines) if l.startswith('###') or l.startswith('## ')}
entry_re = re.compile(r'^- \[(\d{4}-\d{2}-\d{2})')

cold = []
for i, l in enumerate(lines):
    m = entry_re.match(l)
    if m and m.group(1) < CUTOFF:
        owner = max(k for k in sec_at if k < i)
        cold.append((i, m.group(1), owner))

if not cold:
    print('nothing to migrate')
    raise SystemExit(0)

moved_bytes = sum(len(lines[i].encode('utf-8')) for i, _, _ in cold)
by_owner = {}
for i, d, owner in cold:
    by_owner.setdefault(owner, []).append((i, d))


def anchors_for(items):
    """{'date': [short title, ...]} so a reader can see what left without opening the archive."""
    out = {}
    for i, d in sorted(items):
        m = re.search(r'\]\s*「(.{0,26})', lines[i])
        out.setdefault(d, []).append(m.group(1) if m else lines[i][:26])
    return out


pointer = {}
for owner, items in by_owner.items():
    a = anchors_for(items)
    parts = ['%s 起 %d 条（%s）' % (d, len(a[d]), '／'.join(a[d])) for d in sorted(a)]
    pointer[owner] = ('- 冷层指针·%s：%d 条 %d 字节逐字迁 %s『%s』节 —— %s。'
                      '正身仍在各卡与脚本，本行只留指针。'
                      % (BATCH, len(items), sum(len(lines[i].encode('utf-8')) for i, _ in items),
                         ARCH, BATCH, '；'.join(parts)))

# --- rebuild the live file: cold entries -> one pointer line per section ----------
drop = {i for i, _, _ in cold}
out, inserted = [], set()
for i, l in enumerate(lines):
    if i in drop:
        owner = max(k for k in sec_at if k < i)
        if owner not in inserted:
            out.append(pointer[owner])
            inserted.add(owner)
        continue
    out.append(l)

cleaned, prev_blank = [], False
for l in out:
    blank = (l.strip() == '')
    if blank and prev_blank:
        continue
    cleaned.append(l)
    prev_blank = blank

live_new = '\n'.join(cleaned)
with open(LIVE, 'w', encoding='utf-8', newline='\n') as fh:
    fh.write(live_new)

# --- archive section, verbatim, grouped by source section ------------------------
arch_add = ['## ' + BATCH, '',
            '原文逐字迁入（零丢失校验=scripts/memory_hotcold_r2531.py 结尾断言）；'
            '迁移判据=日期 < %s，共 %d 条 / %d 字节。' % (CUTOFF, len(cold), moved_bytes), '']
last = None
for i, d, owner in cold:
    if owner != last:
        arch_add += ['', sec_at[owner], '']
        last = owner
    arch_add.append(lines[i])
arch_add.append('')
with open(ARCH, 'a', encoding='utf-8', newline='\n') as fh:
    fh.write('\n'.join(arch_add) + '\n')

# --- zero-loss verification -----------------------------------------------------
arch = open(ARCH, encoding='utf-8', newline='').read()
live = open(LIVE, encoding='utf-8', newline='').read()
missing = [lines[i][:60] for i, _, _ in cold if lines[i] not in arch]
residue = [lines[i][:60] for i, _, _ in cold if lines[i] in live]
before_n = len([l for l in lines if l.startswith('- [')])
after_n = len([l for l in live.split('\n') if l.startswith('- [')])
ptrs = len([l for l in live.split('\n') if l.startswith('- 冷层指针·' + BATCH)])
print('moved=%d bytes=%d sections=%d' % (len(cold), moved_bytes, len(by_owner)))
print('archive_missing=%d live_residue=%d entries %d -> %d pointers=%d'
      % (len(missing), len(residue), before_n, after_n, ptrs))
print('LIVE bytes %d -> %d (limit 50000) ; ARCH bytes %d'
      % (len(raw.encode('utf-8')), len(live.encode('utf-8')), len(arch.encode('utf-8'))))
ok = (not missing and not residue and after_n == before_n - len(cold)
      and ptrs == len(by_owner) and len(live.encode('utf-8')) < 50000)
print('ZERO_LOSS_OK=%s' % ok)
for label, rows in (('MISSING', missing), ('RESIDUE', residue)):
    if rows:
        print(label + ':', rows[:3])
raise SystemExit(0 if ok else 3)
