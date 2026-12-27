# r2904 · 见证面排到它的生产者之后（读全族面的读者不能站在写手前面）

日期：2026-12-27 20:35–21:00（bm-c）｜dept: 数据/工程

## 起点（r2903 留账 + 本轮实弹）
- r2903 QA 最后一行留账：`etf_book_money_face_witness`（原腿 572）与
  `etf_book_signed_capital_origin`（原腿 573）的相邻次序未动。
- 本轮实弹：`s6_chain_resume.py reds` 探针 5 分钟无输出被工具超时取消（孤儿面=0），
  期间它已按契约付了几张 `etf_book_*` 面的刷新（cash_caliber_band / idle_cash /
  lot_floor / ih_tail_ci / ih_hedge，20:41–20:43）→ 随后
  `python scripts\etf_book_money_face_witness.py check` 直接
  **STALE: 5 input face(s) written after this one (newest=etf_book_cash_caliber_band.json) rc2**。
- 根因（r2766 族：消费者排在生产者之前）：
  - witness 的 check 用 `results/etf_book_*.json` 全族 glob 做 mtime 输入比较
    （`etf_book_money_face_witness.py` L525–532：任一输入面比自己的面新 → STALE rc2）；
  - 链表里它原本紧贴在 `etf_book_signed_capital_origin` **之前**，而后者写自己的
    `results/etf_book_signed_capital_origin.json`（同样是 `etf_book_*.json`）；
  - 于是只要这张 census 面刷新一次，witness 下一次 check 必被自己的输入面推成 STALE
    ——「读者在写手前」的固定倒置，不是偶发。

## 本轮修法
- `Tools/s6_chain_bmc.py`：把 `etf_book_money_face_witness` 腿整块（含注释）移到
  `etf_book_signed_capital_origin` 之后，并补 r2904 注记（读者排在它读的全族面写手之后）。
- 其余不动：witness 仍是 CEO 页之前的最后一个 etf_book 读者；signed_capital_origin 的
  check/run 命令、腿名、超时一律未改。

## 自证
- `python Tools\s6_chain_bmc.py --selftest` → **20/20 PASS**（含腿名唯一 n=582）。
- 顺序断言：`LEGS` 索引 `etf_book_signed_capital_origin=575` < `etf_book_money_face_witness=576`。
- 实弹：`python Tools\s6_chain_bmc.py --round 2904 --only=etf_book_signed_capital_origin,etf_book_money_face_witness`
  → **0 signed_capital_origin 1.2s CHECK OK（1,000,000 元，一个原点，11 处声明，3 张印面）**
  + **0 money_face_witness 0.1s CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE rows=12 divergences=0 witnessed=6 sole=6**。
- 补跑：`etf_book_money_face_witness.py run` 刷到最新输入（20:52）后 check rc0；
  历史同步：`s6_chain_resume.py run --round 2876` 把唯一 pending 腿
  `etf_book_rulers_after_livebook`（2.1s rc0）补完 → round 2876 **582/582 COMPLETE_WITH_RED**
  （resident_red=18 为 journal 冻结的历史 rc，r2525 口径不随修后翻转）。

## 未验证 / 留账
- 「下一次全链（非 --only）真跑到这两腿时顺序生效」由表序 + `--only` 实弹等价证明；
  全链下一趟（新 bar 到来）再验一次。
- `s6_chain_resume.py reds --round 2876 --max-legs 30` 本轮被 5 分钟无输出超时取消：
  它按契约会付红腿自己的 refresh，单腿可到分钟级，**前台调用会撞工具静默窗**；
  下次该类长探针一律 pythonw/分离方式跑，不在前台直接调。
- 18 个 resident_red 的现行三态（HEALED / STILL_RED / BLOCKED_SOURCE）本轮未全量重探，
  留待分离式 reds 跑完后收账。
