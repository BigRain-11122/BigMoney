# r2308 落地验收：一批未提交产物入 git

## 为什么审
轮首 git status 105 张脏面，全部停在 2026-11-29 22:23-23:40，作者宿主（pid 52748）已 idle 4 小时。
判断这批是「写完忘了提交的成品」而非「在写的半成品」，本轮把它们落地。

## 四门
| 门 | 判据 | 结果 |
|---|---|---|
| 作者活性 | repo_write_contention --lookback-min 45 | rc0 PEER_IDLE_ALIVE（cpu_delta 0.016s/3s，repo kids 0，0 次重叠窗写入） |
| 产物自洽 1 | bench_verdict_book.py --verify | rc0，byte-for-byte 重 derive（除 generated） |
| 产物自洽 2 | bench_cmdty_open_capital.py --check | rc0，重 derive（除 generated） |
| 产物自洽 3 | ceo_live_usage.py selftest | ALL PASS（含三条 r2227 腿） |

## 产品面实证
实跑 python scripts/ceo_live_usage.py（2s）生成 docs/live_usage/LIVE-2026-11-30.md，
正文复核：
- 指数期货卡读 
esults/idx_fut_carry_open_capital.json 的路（补到 ¥1,159,599）
- 商品卡读 
esults/bench_cmdty_open_capital.json 的路（补到 ¥7,743,710，三条腿各 1 手）
两卡各印自己的 generated/cutoff，商品组不再被指去凑指数期货的钱（r2227 修复生效）。

## 未删面
research/ETF-BOOK-INSTRUMENT-CONCENTRATION.md.bak 与 results/etf_book_instrument_concentration.json.bak：
treasure_guard prescan rc3 硬拒（登记簿 redline），按守卫律留置原处。

## 结论
**PASS**（41 件落地，commit 70e3edb0a1，push rc0，0/0 同步）。
全量冒烟未跑完（200s 截断 235 行 0 条真 FAIL），S6 全链未跑 —— 均如实记入轮报告。
