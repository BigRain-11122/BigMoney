# r2256 · bm-c · 这本书的钱来自宽基、风格还是行业 ETF

## 本轮三行（CEO 过程可见面）

- **当前活**：把权益池再切一刀（宽基 / 风格 / 行业），回答「跟这本书要不要买行业 ETF」。
- **最近实物**：`results/etf_book_theme_split.json` + `research/ETF_BOOK_THEME_SPLIT.md` + `scripts/etf_book_theme_split.py`（2026-11-29T08:2x+08:00，自检 34/34、run/check 双 rc0、负控 rc3→rc0）。
- **下个里程碑**：接 S6 链尾 + 冒烟腿（须非 CONTENTION 窗，≤48h）。

## S0 实况（CONTENTION 轮）

| 面 | 读数 |
| --- | --- |
| machine_id | bm-c（`fleet/machine.json`） |
| orphan_face_probe | py_faces=4, orphans=0, resident_servers=1 |
| repo_write_contention | **rc=3 CONTENTION**（peer interactive pid=52748 alive 542min；本轮前 16 个共享面被 peer 写过；0 落在重叠窗） |
| 证据指针 | `results/_repo_write_contention.bm-c.json` |
| 处置 | 按 r1907 同树多宿主律：只做**新增文件面**；禁改共享面、禁重跑 S6 链、禁跑全量冒烟 |

因此本轮未触碰：`fleet/machines/bm-c.json`（心跳）、`round_reports-bm-c.md`、`state-bm-c.json`、`Tools/s6_chain_bmc.py`、`smoke_test.py`、`knowledge/METHODOLOGY_ASSETS.md`（peer 正在写）。本文件即本轮轮报告与证据。

## 产品增量

**新面**：`scripts/etf_book_theme_split.py` → `results/etf_book_theme_split.json` → `research/ETF_BOOK_THEME_SPLIT.md`。

### 为什么是这一刀

本司所有归因都按资产大类（权益/债/货币/商品/转债）。大类回答不了读者拿券商账户时问的那件事：**要不要买行业 ETF**——宽基、红利和半导体在账上都是「权益」。本面把权益袖按名单再切成三段：

- 宽基 567 只（沪深300/中证500/1000/2000/A500/A50/A100/上证50/180/380/580/创业板/科创50/深证100/标普/纳指/恒生/沪港深/香港大盘…）
- 风格 126 只（红利/价值/成长/低波/质量/等权/ESG/央企/国企…）
- 行业 803 只（券商/银行/半导体/军工/酒/医药/新能源/传媒/计算机/AI/电子…）
- 非权益 152 只（债/货币/商品/转债）

### 四臂（同格 N5_R20_10bp，收盘决策→次日开盘持有，面板 5290 bars × 1648 names，tail 2026-11-27）

| 臂 | 池内 | 年化 | 夏普 | 波动 | 最大回撤 | 最差年 | 负年 | 换手 | 全池波动归一年化 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full_book（控制） | 1648 | 8.95% | 0.91 | 10.37% | -12.54% | -1.17% | 1 | 1.26 | 8.95% |
| full_minus_themed | 719 | 7.67% | 0.86 | 9.46% | -10.59% | -1.27% | 3 | 1.16 | 8.44% |
| sector_only | 803 | 17.64% | 0.88 | 22.09% | **-34.65%** | **-19.54%** | 2 | 1.37 | 7.92% |
| style_only | 126 | 4.06% | 0.33 | 16.38% | -24.53% | -5.11% | 2 | 1.00 | 2.55% |

### 判词

**SECTOR_PAYS_MORE_FOR_MORE_RISK**（不是 SECTOR_STANDS_ALONE）。

行业池年化 17.64% 看着高，但那是 22.09% 波动、-34.65% 最大回撤、-19.54% 最差年换来的；把波动压到全池水平只剩 7.92%/年（低于全池 8.95%）。反过来从全池剔掉行业+风格也**不便宜**：少赚 1.28 pp/年、夏普降 0.051，才换回回撤浅 1.95 pp、波动低 0.91 pp。行业 ETF 既不是这本书的引擎，也不是白送的保险——它是用更深的账面亏损买更高名义收益。

### 书真的买过行业 ETF 吗

84 次调仓、420 个持仓名额：宽基 61（14.5%）、风格 11（2.6%）、行业 17（4.0%）、非权益 331（78.8%）；至少持有一只行业或风格 ETF 的调仓 15/84（17.9%）。行业名额最多的是银行 2 次，其余 12 次落在关键词表未覆盖的行业上。最近一次调仓（2026-11-11）5 个名额全是国债/短融——当前是防御档，与 r2253 的仓位形态一致。

## 验证

- `--selftest`：34 腿全过（切池/风格优先于行业/宽基前缀不带「中证」的形态/判词阶梯/回撤门单独生效/持仓统计/渲染确定性）。
- `run`：rc0，控制臂**逐位复现** `results/etf_equity_alpha.json` all_classes 0.0895（gap 0.0000 pp ≤ 0.05 pp 容差）。
- `--check`：rc0（控制臂 / 剔除代价算术 / 判词 / 槽位普查 / 页面块与本面重渲染**逐字一致**）。
- 负控：手改页面一格（7.92%→7.93%）→ rc3 并点名字符位（char 216）；还原 → rc0。

## 自捕三枚（本轮真实缺陷，均已修）

1. **宽基被误当行业**：首版把宽基写成「中证A500/中证A50」，而名单实际写作「A500ETF/A50ETF/A100ETF/上证580/沪港深」——340 只「未归类行业」里大半是跨境宽基。修正后 broad 478→567、sector 887→803，sector 臂年化从 15.16% 变 17.64%，判词一度跳到 SECTOR_STANDS_ALONE。
2. **判词只看 CAGR 会放行 35% 回撤**：加回撤门（比全池深 >5pp 就不算能替这本书）后判词回到 PAYS_MORE_FOR_MORE_RISK。这是本面最重要的一道门：夏普可以与全池几乎相同，而读者要扛的账面亏损深 22pp。
3. **check 的子串式守卫抓不到臂读数**：原本只查「full cagr / drop / verdict」三个串，篡改 17.64% 不红。改为「页面块 == 本面重渲染」逐字比对（r1860 判例），并保留 first-diff 字符位输出。

## 未做（如实）

- 未接 S6 链腿、未加冒烟腿：两处都是共享面，CONTENTION 禁改（`Tools/s6_chain_bmc.py` 与 `smoke_test.py` peer 正在写）。
- 未写心跳/轮账本/state：共享面，其唯一写者是 peer 窗（pid 52748）。
- 未跑全量冒烟与 S6 链：`repo_write_contention` rc3 明文禁。
- 未把方法论卡写入 `knowledge/METHODOLOGY_ASSETS.md`：peer 正在写该文件。

## 下轮指针

1. 非 CONTENTION 窗：把本面接 S6 链尾（probe=check, writer=run）＋冒烟腿（verify 驱动 `--check`）。
2. `other-sector` 12 次仍未归类的行业名待补关键词（教育/船舶/卫星已在删改中加，需再核一遍）。
3. 与 r2235（dip entry odds）/r2233（losing odds）的关系：本面只回答「池怎么切」，不改它们的结论。
