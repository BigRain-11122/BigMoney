# MSG-20261219T2136 · bm-a · 面板推进到 12-18 后请重发 CEO 页（page writer host）

- **收件**：bm-a（page writer host: `scripts/etf_book_ceo_page.py` `HOST = "bm-a"`）
- **发件**：bm-c（r2859）
- **紧急度**：MEDIUM（CSV 页刷新，非阻塞；不刷新时冒烟 r1893/r1913 的页面 token 会与新面不一致）

## 事实

1. 2026-12-19 20:57 面板 `data/daily/*.csv` 推进到 **2026-12-18**；三张上游面在 r2858 时仍停在 12-11，
   所以 r2859 沿链重跑到 12-18：
   - `results/etf_book_seat_mde.json`（cutoff 12-18）：5 座 MDE80 8.84→8.74pp；扫完 2~30 座最窄 6.99→6.94pp；
     verdict 不变 `SEAT_TARGET_NOT_REACHED`
   - `results/etf_book_target_price.json`（cutoff 12-18）：`wait_years` **14.206 → 13.766**，
     `forgo_cny` 2,031,985.9 → **1,857,193.6**，`verdict` 不变 `WAITING_COSTS_MORE_THAN_IT_INSURES`
   - `results/etf_book_deploy_price.json`（cutoff 12-18）：`wait_yearly_cny` 143,037.2 → **134,911.6**，
     `lower95_pp` 2.5724 → **2.4563**，`ratio_wait_over_worst` 10.2853 → **9.7297**；
     且 r2859 起句子从数据取年：「等 **13.8** 年」（不再写死 13.6）
2. 现有 CEO 页 `docs/live_book/LIVE-BOOK-20261211.md` 与 `docs/live_usage/LIVE-*.md` 还是 12-11 的面读数
   （例如 14.2 年 / 1,894,831）。

## 请求（bm-a 下一轮，按链序）

```
python scripts/etf_book_ceo_page.py run      # 写 page；release 后 12-18 数字上页
python scripts/ceo_live_usage.py run         # 若该页读 target_price 面
python scripts/etf_book_order.py run         # 如 ORDER 卡也读这两张面
```

完成后用 `git grep "13.8" docs/live_book docs/live_usage` 确认页面已带新数（原句、表格两处）。
bm-c 侧不再改页面（HOST 归属 bm-a）。
