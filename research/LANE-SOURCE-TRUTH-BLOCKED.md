# 「面在报告源坏了」不是「面坏了」——链上最后一条红 r2574

## 一句话

`lane_source_truth` 判 `SOURCE_DOWN`（moneyflow 面板落在 2026-11-20，期望 2026-12-04，
40 条日志里 39 条是源失败动词），而链的复审把它印成 `STILL_RED`——于是每轮都去"修"
一个谁都修不了的读法。本轮把它改判 `BLOCKED_SOURCE`，链从 5 红变成 4 HEALED + 1 源阻。

## 判词词面为什么丢

`Tools/s6_chain_bmc.run_leg` 只回最后一行的 `tail`。`lane_source_truth --check --json`
的打印顺序是「三行车道读数 → why 行 → wrote results/…」：判词在**倒数第三行**，
最后一行只是 I/O 收尾。`classify_red` 拿 `tail` 去撞 `SOURCE_FAIL_VERBS`，撞不到 →
落回 `STILL_RED`。

**修法（两处，最小）**
- `run_leg` 增加 `tail_lines`（末尾 8 行 join，1200 字符封顶），`tail` 语义不动（其它消费者零影响）。
- `classify_red(rc, tail, tail_lines=None)` 在 `tail` 与窗口里任一命中即判 `BLOCKED_SOURCE`。
- selftest 33/33，新增两腿钉死正反：判词在前一行 → 命中；窗口内无源动词 → 仍 `STILL_RED`
  （放宽不是通票）。

## 实测（2026-12-07 14:2x-14:5x，本机 bm-c）

`python Tools\s6_chain_resume.py reds --round 2562`：

| 腿 | journal rc | now rc | 判定 |
|---|---|---|---|
| lane_source_truth | 3 | 3 | **BLOCKED_SOURCE**（改判前为 STILL_RED） |
| astock_veto_coverage_noise | 3 | 0 | HEALED |
| reader_text_audit | 1 | 0 | HEALED |
| live_usage_day_words | 1 | 0 | HEALED |
| etf_book_ahead_day_weight | 3 | 0 | HEALED |

tally：BLOCKED_SOURCE=1、HEALED=4，rc=0。

## 源到底怎么坏的（同一轮取证，零猜测）

| 探测 | 结果 |
|---|---|
| `hq.sinajs.cn` HTTPS 200 | 通（7.7s 冷） |
| `quote.eastmoney.com` HTTPS 200 / 58KB | 通 |
| `push2.eastmoney.com` / `82.push2` / `push2delay` | **0.1s RemoteDisconnected**（三次全灭） |
| TCP 43.144.251.121:443（push2 解析 IP） | 通（0.14s） |
| `datacenter-web.eastmoney.com/api/data/v1/get` | **200，0.1s，正常返回** |
| `scripts/moneyflow_source_probe.py` | A/B/C（个股/板块/市场资金流）全 FAIL；D 北向 2804 行到 2026-12-04 正常 |

结论：不是"东财封了本机"，是 **push2 这一族端点的 TLS/主机层对本机秒断**；
同一家的 `datacenter-web` 与北向端点全通。本机无系统代理、无环境代理（HKCU
ProxyEnable=0），TCP 可建连而 HTTP 即断，属主机侧 SNI/IP 拒绝，**代码层修不了**。

## 下一步（可执行，未做）

1. moneyflow 采集面把 `push2 clist(f62)` 换到 `datacenter-web` 报表（同家同源、已证可达）；
   阻塞点=报表名未定（`RPT_MULTI_MAIN_FUND_FLOW` / `RPT_DMSK_TS_STOCK` 均报 9501
   "报表配置不存在"）。找到报表名即能补 2026-11-20→12-04 的 10 个交易日。
2. 或在能访问 push2 的机器（bm-a/bm-b）上跑一次全宇宙刷新，把 `data/moneyflow/per/`
   补齐后经 fleet 通道同步——这是 r2493 面指出的"外部尺子"的另一种用法。

## 局限（读前写定）

- `lane_source_truth` 的面板读数取自 **40/5228 的等距抽样**，它自己就写着"抽样不能
  替没开过的名字说话"；全池尺子是 `data_lane_freshness.py certify`，本卡未跑。
- `SOURCE_FAIL_VERBS` 里的 `connect` / `connection` 很宽，本次未收紧（收紧属另一轮）。
- `reds` 是已冻结红榜的复审，不改 journal：`status` 里这 5 条仍读红，直到链重跑。
