# 语料文本完整性：谁写的字还在，谁的字节在路上丢了

**面** `scripts/corpus_text_integrity.py`（selftest 13/13）｜**产物** `results/corpus_text_integrity.json`｜**轮** r2530 · 2026-12-06
**口径** 只读；散文语料 = 全部 tracked `*.md` + 非 `results/`、`logs/`、根级 `_*.txt` 的散文 `.txt`（5,234 个文件）；控制台转储（含进度条的 `\b`/`\r` 属正常）单列不计。

## 一、为什么要有这个面

r2463 的坑（用 PowerShell 或 `python -c` 的字符串写 markdown，反引号/反斜杠转义把下一个字符吃掉）反复复发。r2530 的冒烟 config 腿在 `knowledge/METHODOLOGY_ASSETS.md` 抓到它：一个 0x08（`\b` 落的），两个路径印成 `esearch/…`、`esults/…`。仓里没有任何件能回答下一步唯一要紧的问题——**这病在语料里扩散到什么程度、在哪些面上**。

这不是排版洁癖。eaten 的路径读者解析不了，被吃掉的数字可能是被污染的量。

## 二、先编码、后判词（第一版被打回的地方）

第一版把每个文件都当 UTF-8 读，报出 **2,662,023 个命中**——那不是语料的病，是我解码器的病：其中绝大多数是 PowerShell 5.1 `>` 留下的 UTF-16 转储（r1012 家族），NUL 字节不是损坏而是另一种编码。按文件自己的证据解码（BOM → NUL 普查 → UTF-8 → GBK → 都不过才算丢字节）之后，同一批文件只剩 211 个命中。**你猜了编码，你对这个文件说的每一句就不算测量。**

## 三、读数（cutoff = 本轮 HEAD 956e78c902 的工作树）

| 项 | 数 |
|---|---|
| 散文文件扫描 | 5,234（UTF-8 5,213 / UTF-8-BOM 19 / UTF-16 2） |
| 含损坏的文件 | 23 |
| 损坏站点 | 211（control_char 74 · eaten_prefix 49 · replacement 88） |
| 落在「会印数字的那一行」的站点 | **194 / 211** |
| 控制台转储（单列、不计） | 3,223 个；其中 legacy UTF-16 2 个 |

**活正典面**（排除 `results/`、`logs/`、历史 round_reports 与备份）仍有 **12 个文件 / 36 个站点**：

| 站点 | 文件 | 类型 |
|---|---|---|
| 8 | `research/ETF_BOOK_PREMIUM_FORWARD.md` | control 7 + eaten 1 |
| 5 | `fleet/orders/O-20261114-2325-bm-c.md` | control 3 + eaten 2 |
| 5 | `knowledge/METHODOLOGY_ASSETS.md` | replacement 1 + eaten 3 + control 1 |
| 4 | `research/HANDOVER.md` | control 2 + eaten 2 |
| 2 ×6 | `research/pit-git-parse.md`、`research/pit-lineage.md`、`research/ETF_BOOK_START_GRID.md`、`research/ETF_BREADTH_SWEEP.md`、`qa/landing-uncommitted-batch-r2308.md`、`fleet/orders/O-20261003-1210-bm-c.md` | eaten / replacement |
| 1 ×2 | `qa/etf-book-y4-denominator-r2394.md`、`research/memory-archive/202611.md` | control |

## 四、根因只有一个，而且很具体

不是随机乱码，是**PowerShell 双引号字符串里的 Windows 相对路径**：

```
"…\frozen_criteria"  → 0x0c + "rozen_criteria"   （\f = 换页）
"…\book_mix_resid_etf" → 0x08 + "ook_mix_resid_etf" （\b = 退格）
"…\etf_book_admit_cost_ladder" → 0x1b + "tf_book_…"  （\e = ESC）
"research\LHB_INST_IC_VERDICT.md" → 0x0d + "esearch/…"（\r = 回车）
```

实测样本：`fleet/orders/O-20261114-2325-bm-c.md` L120 `（<0c>rozen_criteria 字段）`、L133 `esearch/LHB_INST_IC_VERDICT.md`、L134 `（<0c>etch 断点续拉`；`research/HANDOVER.md` L134 `＋ <1b>tf_book_capacity_at_size`；`research/ETF_BOOK_PREMIUM_FORWARD.md` L66-68 一整段 `\forward` 变成 `<0c>wd_*` 六个字段名；`knowledge/METHODOLOGY_ASSETS.md` L18874 的 `<08>ook_mix_resid_etf` 与 r2530 冒烟红是同一处。

`\t` 会被吞成真正的 TAB 而不留控制符——这类站点在肉眼上与「缩进」无法区分，是这套检测里唯一需要多看一眼的一族。

**连带的红**：r2530 冒烟 6 红里的 2 条（control character / eaten path prefix）以本面为同一根因；本面把它们从「三条已知」扩到「23 个文件 211 站点，其中 36 个还活在正典面上」。

## 五、修法（本轮的边界）

工具对每个站点给出 `repair` 建议，且是确定性的：

- control_char → 按 `\r→r`、`\b→b`、`\f→f`、`\v→v`、`\e→e`、`\a→a` 补回被吃的字母并删掉控制符；
- eaten_prefix → 头字母词典补回（`esearch→research`、`esults→results`、`cripts→scripts`、`ools→Tools`、`nowledge→knowledge`、`leet→fleet`、`ocs→docs`、`ata/tate→data/state` 等）；
- replacement → 只能回源重读，工具不给猜测。

**本轮没有修任何一行**：损坏全部落在共享面（knowledge/、research/、fleet/orders/、qa/），而本轮 `repo_write_contention.py` 判 rc=3 CONTENTION（两个 peer 宿主活、peer-only 共享面写入），按 r1907/r1927 同树多宿主律只做新增文件落地。修文是内容决策 + 共享面动作，留给下一个干净窗；本面把「修哪些、改成什么」落成机器可读清单。

## 六、写作律（防止再生产）

1. 文档里写仓内路径：**一律正斜杠**，或整串放进单引号/here-string。
2. 需要反斜杠原文时不要在 PowerShell 双引号里拼——先把内容写成文件，再用 python `newline=''` 搬运（r2423 同一处方）。
3. 任何新面写完后跑一次本工具的自检口径（`python scripts/corpus_text_integrity.py`）；rc=1 时把站点名写进那份面的报告，而不是「看起来没问题」。

## 七、未做（如实）

- 未接 S6 链腿、未接冒烟腿：`Tools/s6_chain_bmc.py` 与 `smoke_test.py` 都是 peer 写的共享面，本轮 CONTENTION 禁改（r1282 孤儿面风险登记在案，下一干净轮补线）。
- 未做 `--fix`：权力边界不在本工具，且本轮无共享面写入权。
- `replacement` 88 站点集中在历史 `round_reports*.md`（混合编码残留），本面只点名归族、未逐行判定真伪。
- 未在本轮重跑全量冒烟（约 950s），所以不宣称红数变化。
