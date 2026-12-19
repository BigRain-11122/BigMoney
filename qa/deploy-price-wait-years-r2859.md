# r2859 · 等待年数不再写死在句子里：deploy_price 从数据取年，并让 check 复算整句（连带把 12-18 面板推进这条链）

日期：2026-12-19 · 机 bm-c · 部门：工程 / 研究
上游线索：r2858「not_done (c) target_price/deploy_price 句模板仍硬写 13.6 年，而 wait_years 是 14.2」

## 缺陷（可见在 CEO 页上）

`results/etf_book_deploy_price.json` 的 `verdict.wait_years = 14.206`，同一个 JSON 里的
`sentence` 与 `research/ETF_BOOK_DEPLOY_PRICE.md` 的表格行却仍写着「等 13.6 年」。
CEO 页 `docs/live_book/LIVE-BOOK-20261211.md` 两处并排出现：

- L61 原句（来自 deploy_price）：「等 **13.6** 年换更准的尺子，每年要付 132,971 元等待费」
  而 132,971 = 1,894,831 ÷ 14.25——费用是按 14.25 年算的。
- L649 同一份额对照（来自 target_price）：「等 **14.2** 年换更准的尺子」。

原因是 `sentence` 模板和 markdown 表格行把「13.6」写成了字面量（r2858 只给它换了输入指纹门，
`check()` 只复算 verdict/scenarios，从不比对 sentence，所以整句陈旧仍 rc0）。

## 本轮改了什么

`scripts/etf_book_deploy_price.py`：

1. `sentence` 的等待年数改为 `%.1f` 取自 `wait_years`（与 target_price 句模板同法）；
   markdown 表格行「| 等 13.6 年换 5pp 尺子 |」改为 `%.1f` 取自 `rule.wait_years`。
2. `check()` 增加一项整句复算：`rec["sentence"] != redo["sentence"]` → mismatch rc1
   （此前 check 只比数值，句子换字不变仍报 0 mismatch）。
3. `selftest()`：
   - 断言计数改为实测（`counted[0]`）。**自捕**：此前打印的 `18/18` 是硬写的分母，
     脚本实际已有 35 条 leg（r2858 报告里的 deploy_price 18/18 采信的是这个陈旧标签）；
   - 新增 4 条 L15 腿：fixture 的 13.606 → 句子必须含「等 13.6 年」；把面移到
     14.206 → 句子必须含「等 14.2 年」、不得残留「13.6」、markdown 行必须是
     「| 等 14.2 年换 5pp 尺子 |」。现在 39/39。
4. 模块 docstring 不再复述 13.6 年这个会移动的数。

上游三张面（seat_mde → target_price → deploy_price）原来停在 12-11；20:57 面板 tails
推进到 2026-12-18 后三张都判 `CHECK STALE`，本轮沿链重跑至 12-18（同一条修复链重发）。

## 验证

- 改后、重跑前：`python scripts/etf_book_deploy_price.py check` → rc3
  `CHECK STALE: STALE face cutoff 2026-12-11 is older than the panel's last bar 2026-12-18;
  STALE input scripts/etf_book_deploy_price.py moved (c0957eac2980d8ea -> 29d4792a29cc6d70)`。
- `seat_mde run`（118.1s）→ `--check` rc0 checks ok（`SEAT_TARGET_NOT_REACHED`，
  5 座 MDE80 8.84→**8.74pp**、2~30 座扫完最窄 6.99→**6.94pp**，cutoff 12-18）。
- `target_price run` rc0；`check` rc0（5 target rows 0 mismatch）。
  `wait_years` 14.206 → **13.766**，`forgo_cny` 2,031,985.9 → **1,857,193.6**。
- `deploy_price run` rc0；`check` rc0（3 scenario 0 mismatch）；`--selftest` **39/39 PASS**；
  `target_price --selftest` **21/21 PASS**。
- 负控：同一份带正确 pin 的新面、仅把句子里的「13.8」改回「13.6」→ `check` rc1
  `MISMATCH sentence: receipt=...等 13.6 年... rederive=...等 13.8 年...`
  （证明 check 现在真的比整句，而不是只比数值）。
- S6 链定向三腿：`python Tools\s6_chain_bmc.py --round 2859 --only=etf_book_seat_mde,target_price_write,deploy_price_write`
  → 三腿全 rc0（各 0.8s；因重跑后面已新，仅跑 check）。
- 新句（cutoff 2026-12-18）：「…等 **13.8** 年换更准的尺子，每年要付 **134,912** 元等待费：
  是最硬的那笔年损失的 **9.7** 倍，也仍是这把尺子分不清量级的 **2.1** 倍。」
  markdown 行：「| 等 13.8 年换 5pp 尺子 | 134,912 | 1,857,194（13.766 年） |」。
- `13.6 年` 在这三张 JSON 与三张 research MD 中已零命中。

## 未做 / 交接

- CEO 页（`docs/live_book/LIVE-BOOK-*`）与 `docs/live_usage/*` 由 bm-a 写（`HOST = "bm-a"`），
  bm-c 跑 `etf_book_ceo_page.py` 是 honest no-op；已在 `fleet/inbox/` 留 MSG 通知 bm-a
  待其下一轮刷新页面，把 12-18 的 13.8 年 / 134,912 元带上页。
- 全量 580+ 腿 S6 链未跑（仅定向三腿）；全量冒烟未重跑（r2858 沿用 12-13 965/965）。
- 12-18 面板推进后，其余 pinned 在 seat_mde 上的下游面会判 STALE（这是门在正确工作），
  由后续轮按链序重发。
