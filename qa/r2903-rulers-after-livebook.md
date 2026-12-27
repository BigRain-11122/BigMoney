# r2903 · 三条独立钱尺排在活书写手之后：新 bar 到来时见证面不再空票

日期：2026-12-27 20:10–（bm-c）｜dept: 研究/工程

## 起点（r2901/r2902 留账）
- r2901 链条跑完后仍红两处，其中 `etf_book_money_face_witness` 判
  `SIGNED_MONEY_FIELD_UNWITNESSED`：三条第二声音尺
  （`etf_book_ceiling_independent_ruler` / `etf_book_kallow_independent_ruler` /
  `etf_book_thin_day_census`）还在 12-18，而票据 12-25 已推进。
- 根因：三把尺子读最新 `docs/live_book/LIVE-BOOK-*.json`，而这本活书由
  `etf_book_ceo_page`（链腿 287）写；三把尺子自己在链腿 19–21（因为 22 容量闸 / 26
  脆性面要读 census）。每次活书换代的那一趟，早段尺子看到的是上一根 bar（check 过、
  不刷新），`ceo_page` 随后写新 bar，尾段见证面在最新 bar 上找不到第二声音 → 必红。
  r2901/r2902 只能用手工 `--only` 补刷三条腿才转绿（一次性修复，不是顺序修复）。
- r2902 QA 已写：「整簇后移会连带约 30 条腿，本轮未动」。

## 本轮修法（不动早段，不搬整簇）
- 新增链腿 `etf_book_rulers_after_livebook`（脚本 `Tools/etf_book_rulers_after_livebook.py`），
  插在 `etf_book_ceo_page` 之后、`etf_book_day_delta_write` 之前（生产者之后、消费者之前）。
- 该腿把三条尺子各自的 `check` 走**链自己的 `run_leg` 契约**：check 非零且带 STALE 才付
  各自的 `run` 刷新；同 bar 漂移/不自洽保持非零原样上报（禁止把红刷成绿）。
- 早段三条腿原地保留（下游腿读 census 面不需要改），新腿在活书换代后补查一次：
  未换代=三次只读 check（本轮实测 2.1s, rc0×3, refreshed=none）；换代=自动补刷到新 bar。

## 自证
- `python Tools\etf_book_rulers_after_livebook.py --selftest` → **4/4 PASS**
  （L1 三腿次序 / L2 脚本在位且 check 在前 run 在后 / L3 STALE 付刷新回 0 /
  L4 同 bar 漂移保持红且不花刷新）。
- `python Tools\s6_chain_bmc.py --selftest` → **20/20 PASS**（含「腿名唯一 n=582」）。
- 实弹：`python Tools\s6_chain_bmc.py 2903 --only=etf_book_rulers_after_livebook` →
  **0 etf_book_rulers_after_livebook 2.1s RULERS_AFTER_LIVEBOOK 3/3 rc0 refreshed=none**。

## 未验证 / 留账
- **「活书换代那趟自动补刷」未在真新 bar 上观察**：今天 12-25 已是最新 bar，不能造未来
  数据；该分支由三条尺子的 check 代码路径（各自 evidence_cutoff 不等 → STALE rc2）与
  L3 替身腿证明，等价于 r2901 手工 `--only` 补刷的同一段代码。
- 整簇后移（22/26 等 census 消费者的次序噪声）未做，留账；本轮只消掉见证面每换一根
  bar 必红一次的根因。
- `etf_book_money_face_witness`（腿 572）与 `etf_book_signed_capital_origin`（腿 573）
  的相邻次序未动（见证面 check 的「输入面更新」判据属另一条线）。
