# QA — 开盘前七问门接进 CEO 一页纸并接上 S6 链（r2772 bm-c）

正身：`scripts/ceo_live_usage.py::_etf_preflight_face` + `## ②b 开盘前七问门` 渲染块；
`Tools/s6_chain_bmc.py` 新增腿 `etf_book_preflight`（排在 `ceo_live_usage` 之前）；
`scripts/live_usage_day_words.py` CLAIM_RULES 新增 3 条（preflight 的生成戳 + 口径散布两日期）。
产物：`docs/live_usage/LIVE-2026-12-11.md`（新增 ②b 节，10 行）+ `results/etf_book_preflight.json`（重算）
性质：**接力轮**——r2771 的下站指针写的是「把 r2768 preflight 面接进 S6 链（≤48h）」。
面本身 r2768 就建好了（`scripts/etf_book_preflight.py`，只读、7 个门、三态+UNMEASURED、selftest 17 腿），
但它**没有任何腿驱动**，于是这个「现在有没有东西坏着」的门停在 20:23，比它自己的判据面还旧一代；
CEO 页也从没显示过它。

## CEO 页现在新增的是什么（原文，2026-12-11 页面）

```
## ②b 开盘前七问门（机械化·纯读出）

- **一句话**：判词 **WARN_PASS** —— 7 个门里 **4 个过 / 2 个警告 / 0 个红 / 1 个量不了**。没有一道门挡住下单。
  - **量不了**·下单基础（这张票按哪个已执行账户定基）：还没有按已执行账户定过基（基状态 stale、基 bar 空），
    规模读的是规则 k=0.4566，不是从实盘核出来的——这一项记「量不了」，不记过。
  - **过**·准入判决（这本书收不收钱）：判词 **ADMIT**（这本书 nobond_vt08_adopted），不过项 0 条。
  - **警告**·候选漏斗（新候选过不过第一道门）：判词 **NONE_PASSES_THE_FIRST_DOOR** —— 4 个候选里
    第一道门 0 个过（当选线 3）——这一轮没有新钱进来；不是坏事，但也不记过。
  - **过**·资本装得下吗（签的钱 vs 严格上限）：判词 **FITS_AT_CURRENT_WEIGHT** ——签的这笔钱在严格上限之内，装得下。
  - **警告**·铁闸（月度刹车真的拉过吗）：判词 **IRON_MONTH_BRAKE_NEVER_FIRES_AND_TIGHTER_LINES_DEEPEN_IT**
    ——月度刹车历史上从未触发，再收紧的线只会让它更深：这道门现在是休眠的，记警告不记过。
  - **过**·欠不欠东西（该动手还是该等）：判词 **NOTHING_OWED_TODAY** ——这一版不欠任何东西，该动手不该等。
  - **过**·口径散布（各面自己的 bar 相差几天）：6 张带日期的面里最新 2026-12-11、最旧 2026-12-09，
    相差 2 天（窗口 3 天；最旧的是资本、交付臂）——这一页引用的数字不全是同一天的，差多少写在这里。
  - 出处：`results/etf_book_preflight.json`（生产者 `scripts/etf_book_preflight.py`，生成 2026-12-11T21:46:36+08:00；
    这条腿已接进 S6 链，每轮按当下的面重算，不再是手工产物）
```

## 三条不变量（自检钉死）

- **「量不了」不混进「过」**（r1850 家族）：`order_base` 是 UNMEASURED（没有已执行账户可定基），页面单独印
  「量不了」，计数行也单列 `1 个量不了`；自检断言「量不了」出现当且仅当 UNMEASURED 计数>0，且没有任何一条
  UNMEASURED 的检查被印成 `**过**·`。
- **英文判据句不照抄**（r2532）：preflight 的 `why` 是英文句子，页面侧只把它当布尔用，句子按 `state` +
  `reading` 的中文字段重建；自检取第一条长 `why` 的前 24 字符断言不在 ②b 段内出现。
- **缺面/红门都要说出来**：面缺失 → 「开盘前门未产出（缺面不读 0）」且不印判词；FAIL → 「有门是红的——
  照这张票下单之前，先把红的那道补上」（自检两条腿各钉一次）。

## 为什么每轮重跑而不是 check+refresh

preflight 是 gate 不是数据面：它的读数就是「此刻」，没有「陈旧」可言——拿一个时间戳去比另一个时间戳，
比的只是自己。只读 + 一次写（~0.1s 实测），所以整行重跑；`rc!=0` 由链如实记录、不中止，
红门由它喂的页面说出来，而不是被一条中止的链藏起来。

## 验证证据

- `python Tools/s6_chain_bmc.py --selftest` → **20/20 PASS**；腿表结构可读、腿名唯一（**554** 腿，原 553）、
  每条 per-leg budget 都指向真腿。
- `python Tools/s6_chain_bmc.py --only=etf_book_preflight` → 实弹 **0.1s rc=0**（链记录落盘）。
- `python scripts/ceo_live_usage.py --selftest` → **ALL PASS**（新增 **5 腿**，见上三条不变量）。
- `python scripts/ceo_live_usage.py check` → **OK**（页面 ≥ 它引用的 **54** 张面）。
- `python scripts/live_usage_day_words.py check` → **rc0**：191 处日期逐句对上引用的面（159 条规则，
  0 判不了，0 无规则可核）。本轮把 ②b 里两处「今天」改写成「这一版」并把 block 的一个日期锚定到
  `etf_preflight.generated`，另把口径散布的两个日期抬到可寻址字段 `etf_preflight.spread.{newest,oldest}`
  ——列表下标不是字段路径，直接印 `checks[...]` 里的日期会永远「无规则可核」。
- `python scripts/live_usage_day_words.py --selftest` → **44/44**。
- `python scripts/zh_page_prose_census.py` → `hits=6 inherited=6 **new=0**`（没有新英文散文上台）。
- `python scripts/etf_book_preflight.py` → **WARN_PASS rc=0**（面本身）。

## 自捕两条

1. 先按「出处行 + 两个日期」一起加规则，但日期在 `checks[3].reading` 里——列表下标不是字段路径，
   规则无处可寻址。正法是把页面要印的日期抬到 `spread` 这个可寻址块（本卡上面的第二条不变量）。
2. 第一版把 `_rd` 用给 `cutoff_spread` 分支，而 `spread` 已经单独在顶层——同一件事两处读，
   正是 r2771 说的「第二实现」。已改为只读 `_pf["spread"]`。

## 未做

- 全链 554 腿没有整跑（多宿主窗 + 单轮时限），只跑受影响的命名腿与新腿实弹。
- preflight 自身还没有 smoke 腿（r2763 记过同族）；它已入 S6 链，冒烟腿留下个干净窗。
