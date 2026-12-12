# 交付分诊：91 MB 的「积压」里只有 0.6 MB 需要人看

**工具** `Tools/delivery_census_triage.py` · **面** `results/delivery_census_triage.json`
**底册** `delivery_census` @2026-12-12T10:39（r2799：800 件 / 91.1 MB 未上 origin）
**判词** `ACTIONABLE_FACES_PRESENT` — 95 件 / 0.6 MB

## 一、为什么需要这一层

r2799 的普查回答「哪些面在盘上、而 origin 没见过」，答案是 800 件。这个数字不能直接当待办：其中 30 MB 是铁律禁止触碰的 `Money02/`，36 MB 是设计上就该长大的追加台账，还有 634 件是**写手就在仓里**的派生面——重跑一次就有，逐件人工 commit 只是把「可再生」当成「会丢」。

分诊器按一条规则一个桶把它们拆开，让下一窗拿到的是一份能做完的清单。

## 二、读数

| 桶 | 件数 | 字节 | 含义 |
|---|---:|---:|---|
| NEVER_SHIP | 2 | 30.05 MB | `Money02/` 两件 parquet，铁律禁区 |
| SHARED_CODE | 3 | 1.64 MB | `smoke_test.py` / `s6_chain_bmc.py` / 一条 scripts，个人轮禁推，走登记 |
| REGENERABLE_PANEL | 15 | 2.52 MB | `data/` 面板，采集器会重拉 |
| LEDGER | 51 | 36.57 MB | `.jsonl` / `*log*` / `*ledger*` / `*marks*` 追加台账 |
| REGENERABLE_DERIVED | 634 | 15.47 MB | 有写手（字面引用 596 + 日期模板前缀 38） |
| **CANON_CANDIDATE** | **38** | **0.27 MB** | `firm/traders` 28 + `research/cells` 8 + `docs/live_usage` 2 |
| **UNCLASSIFIED** | **57** | **0.34 MB** | 全在 `results/`，写手用变量拼路径，需人看一行 |

**真正需要人处理的 = 95 件 / 0.61 MB = 全部字节的 0.7%。**

剩下的 705 件 / 86.3 MB 归三条现成的路：铁律排除（30 MB）、台账追加（36.6 MB）、写手重跑（17.1 MB）。

## 三、两条判据，以及它们各自的漏

1. **字面引用**：在 `scripts/` `Tools/` `firm/` 下每一个 `.py`（≤3 MB）里找这个文件名。
   漏：写手用 f-string 拼路径（`f"ENVELOPE-{day}-b{b}.json"`）时字面里没有完整名——首版因此把 88 件判成 UNCLASSIFIED。
2. **日期模板前缀**：取文件名里第一个数字之前的结构性词干（`ENVELOPE-` → `ENVELOPE`），要求长度 ≥6 且含 `-`/`_`，再去写手源码里找同名 token。
   漏：短词干（`NAV-`）和更复杂的拼接仍然识别不出——**它落 UNCLASSIFIED，不落 CANON**，所以失败模式是「多问人一句」，不是「静默丢面」。

加入第 2 条后 actionable 从 133 件 / 4.1 MB 降到 95 件 / 0.6 MB，救回 38 件恰好是 `ENVELOPE-*` 与 `TICKET-*` 那一族。

## 四、这张面本身不做什么

- **不删除、不移动、不 push 任何东西**。它只读 `delivery_census` 的面，写一个自己的面。
- **不判断「该不该上链」的商务问题**：`firm/traders` 的 28 件是交易员档案，`research/cells` 的 8 件是银行卡——分诊说它们「没有写手、丢了就没了」，要不要冻结成正式件是另一个决定。
- **不覆盖底册陈旧**：本轮 `delivery_census.head_sha` 比当前 HEAD 早一个 commit（`c032d3e9` vs `13ab3a16`，差的是 r2803 自己的交付提交），路径集未变，面里以 `basis.census_head_sha` 原样披露。

## 五、下一步（≤48h，首个干净窗）

1. 把 38 件 CANON 走一次定向交付：`firm/traders` 28 件 + `research/cells` 8 件 + `docs/live_usage` 2 件（CEO 页孪生）。
2. 57 件 UNCLASSIFIED 逐条看一眼写手是否真存在——存在则补进模板前缀表，不存在才升级为待修。
3. 分诊器登记为 S6 链腿 + 冒烟腿（两者都是共享面，本窗 rc3 CONTENTION 未动）。

## 六、判据口径（可复核）

- 桶序：`NEVER_SHIP > SHARED_CODE > REGENERABLE_PANEL > LEDGER > REGENERABLE_DERIVED > CANON_CANDIDATE > UNCLASSIFIED`
- 大件标记：单件 >5 MB（本轮 2 件：`lhb_detail.parquet` 29.55 MB、`post_review.jsonl` 23.06 MB）
- `check` 从 `rows` 重算每一个桶的总数与判词，与面里印出来的数逐项比对（r2789：重算要落在同一把尺上）
- 自检 32 腿：13 条分类夹具 + 铁律优先级 + 模板前缀 5 条 + 桶守恒 + 大件标记 + 判词翻转 + 篡改/谎报/走私三面 + 子命令白名单
## 七、r2805 追加：带时间戳的页面永远算「待人决定」

r2804 的下一步①已完成：38 件 CANON 全部定向交付（`283305ef81`，27 张交易员档案 + 6 张银行卡 + 4 页相位图 + 2 个 CEO 页孪生），提交后重跑 `delivery_census` 读到 `CANON_CANDIDATE 38 → 0`，actionable `95 → 57`。

但交付完立刻出现第二个问题：`ceo_live_usage` 腿在同一个窗里把页面重新生成了一次，页头的「自动生成 <墙钟>」变了 1 行，于是 **同一对页面又变回 unshipped**，下一轮分诊会再把它们数成 2 件 CANON ——这是 r1850 家族：不是没人修，是每轮都会长回来两张面，永远要人看一眼。

判据修正（`classify` 新增一条，排在模板前缀之后、CANON_ROOTS 之前）：

- `docs/` 下、文件名恰为 `LIVE-<日期>.(md|json)` 或 `LIVE-BOOK-<日期>.(md|json)` → `REGENERABLE_DERIVED`；
- 两类日期形态都在用（`live_usage` 写 `2026-12-12`，`live_book` 写 `20261211`），首版正则只写了 8 位数字，**自检腿当场判负**（r2784：规则照真行写，不照脑补的行形写）；
- 不成立的两条近邻仍然要人看：`LIVE-2026-12-12-EXTRA.md`（后缀不精确）与 `research/LIVE-2026-12-12.md`（不在 `docs/`）。

为什么它不该算「待人决定」：页面内容 100% 由面板派生，写手是已登记的链腿，页面是否落后由**腿自己的 check** 回答（r2766 要求页面腿排在生产它的腿之后）。分诊要回答的是「哪张面缺人做决定」，不是「哪张面比底册旧」。

效果（同窗实测）：普查 765 件 / 85.6 MB，`CANON_CANDIDATE` 仍 **0**，actionable 仍 **57 / 0.3 MB**——交付完之后重新生成页面，不会再凭空长出 2 件待决。自检 32 → **36 腿**。

## 八、r2806 追加：57 件「说不清」里 54 件有写手，只是路径是拼出来的

r2804 的下一步②已完成。上一轮把 57 件留在 `UNCLASSIFIED` 的理由是「写手用变量拼路径，字面扫描看不见」，而短词干（`AGGR`/`PROS`/`LEGS`）又被 `template_prefix` 的「≥5 字符」门槛拒掉。这一轮给分诊器加了三层**带证据指针**的形状判据，全部只认「能量到写手」的证据：

| 档位 | 判据 | 本轮命中 | 例子 |
|---|---|---|---|
| `full_path` | 屏蔽后的全路径出现在写手行里 | 219 | `results/grid_paper/GRID-<code>_paper.json`（docstring 全路径） |
| `basename` | 屏蔽后的文件名出现在写手行里（且不落在更长单词内） | 446 | `LEGS-*.json` ← `os.path.join(OUT_DIR, "LEGS-%s.json" % ...)` |
| `owning_dir` | `results/<dir>` 的目录名出现在一个**也在写数据**的 .py 里 | 51 | `aggr_paper` ← `AGGR_DIR = os.path.join(PATHS.results_dir, "aggr_paper")` |
| `twin_of` | 去掉 `.<机器/变体>` 段后的主面有写手 | 10 | `heat_update_status.bm-c.json` ← `update_heat.py:42` |

屏蔽规则（`mask_shape`）：`{...}` / `%s` / `<...>` / `[A-Z]{2,}\d+` / 数字段 → `*`，分隔符相连的多个 `*` 折叠成一个。三处是自检当场抓到的错，不是想出来的：

1. **折叠不能只合并相邻 `*`**：`LEGS-2026-12-11.json` 屏蔽成 `LEGS-*-*-*.json`，只合并 `**` 时它永远不会等于写手行里的 `LEGS-*.json`——第一版就是这样，自检量到 `LEGS-*-*-*.json` 才暴露；
2. **`≥4 字母` 不能在整串上量**：`.json` 后缀本身就有四个字母，`NAV-2026-12-11.json` 会因此过门；改成只看 stem（`NAV-*` → 拒），短词干仍然被拒而不是猜；
3. **读手会冒充写手**：`scripts/month_exam_readiness.py` 里有一行 `("AGGR", ..., "AGGR-*_paper.json")`，如果只看「文件里出现过 json.dump」就把它当写手，AGGR 全族的证据会指向一个只读的检查器。行级收紧为「含 `=` 或 `return` 或写调用」，并且当形状落在更长单词内部（`TILT3LEGS-%s.json` → `*LEGS-*.json`）时让位给真正的 `LEGS-%s.json` 行。另有一处自指：分诊器自己的自检夹具里引用了 `AGGR-..._paper.json`，不跳过本文件就会「自己给自己作证」。

效果（同窗实测，`check` 从 rows 重算零差异）：actionable **57 → 3 件 / 0.01 MB**，`UNCLASSIFIED` 7 → **3**，自检 **36 → 42 腿**。

剩下的 3 件是真正需要人看一眼的，而且各自只有 1.8–2.5 KB：

- `results/etf_book_hysteresis.md` / `results/etf_book_atlas_toll_ladder.md`：同名写手只写了 `.json`，`.md` 孪生没有找到写手行（不是「写手不存在」，是「这条路径没有一处被写成字符串」）；
- `results/lane_silence.bm-c.json`：写手写的是 `lane_silence.%s.json % mid`，屏蔽后是 `lane_silence.*.json`，与面名 `lane_silence.bm-c.json` 仍差一段机器名——这是「机器段屏蔽」的候选，留给下一轮，本轮不猜。

## 九、判据口径补充（r2806 起）

- 写手扫描只读 `scripts/`、`Tools/`、`firm/` 下 ≤3 MB 的 .py，且文件内必须至少有一处写调用（`json.dump` / `write_text` / `.write(` / `open(..., "w")`）；
- 分诊器自身文件永远不参与写手扫描（自指污染）；
- 每一条 `shell_evidence` 都带 `file:line`，下一轮抽检只需抽 1 个族成员，不必逐件看；
- `check` 仍然只从 `rows` 重算桶与判词，证据字段是附加面，不参与判词。
