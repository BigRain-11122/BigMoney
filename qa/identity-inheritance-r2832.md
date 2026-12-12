# r2832 — 把「同一本书」的两个名字合成一个（phantom SOLE 行的根）

## 现象

见证面 `results/etf_book_money_face_witness.json`（r2826 建）印 **6 个 witnessed / 5 个 sole**。
其中两张最要紧的面——`strict_ceiling_cny`（CEO 签字所依的上限）与
`invested_notional_cap_cny`——在 **book-keys 分组**里各只有一张面在印，被记成 `SOLE`。

同一时刻，**同一根 bar（2026-12-11）**、同一本书（k_now 0.402137、钱包 1,000,000）上，
同一批数字在另一个分组（`n_hold=5` + `tail_sessions=120|pct=0.05`）里有 **5～6 张面**印着。
也就是说：`SOLE` 不是事实，是**分组切错了**。

## 根因

见证面用 `_book_key()` 给每一面归组，规则是「优先显式名 → 否则 n_hold → 否则按 book 字典的
键集」。`scripts/etf_book_capital_yield.py` 的 `book` 字典只有一组财务键（signed_nav_cny、
k_now、equity_yield…），没有 `n_hold`；它的 `caliber` 也只有说明文字，没有
`tail_sessions`/`pct`（见证面只认 `CALIBER_ID_KEYS` 这三个定义估算器的键）。

于是这一面单独成了一组 `book-keys:...`，组内每个字段只有它自己 → 每行都记 `SOLE`。
它读的输入正是 `results/etf_book_capital_confirmation.json`（那里面有 `n_hold: 5` 与
`caliber.tail_sessions: 120 / pct: 0.05`），所以「它描述的是哪本书」在它自己的输入里本来就写着，
只是它没有转述。

## 正法

`build()` 里让这一面**转述它输入面的身份**（不是复制数字）：

- `book.n_hold` ← `cap["book"]["n_hold"]`（存在才写，绝不写 `None` 占位）
- `caliber.tail_sessions` / `caliber.pct` ← `cap["caliber"]` 同名键（存在才写）

数值一字不动：`capacity` 两个数、`ladder`、`targets`、`book_yield_at_k_now`、
`signed_capital_yield`、`verdict` 与改前逐键相等（本轮实测；证据=改前 HEAD 面逐键 diff，
只有 `book`/`caliber` 两键与既有的 bar/inputs/generated 漂移不同）。

## 证据

- 自检 `python scripts/etf_book_capital_yield.py selftest` → **45/45 PASS**（39 → 45，新增 6 腿：
  L16 继承 n_hold / tail / pct、无输入时不写占位、身份不影响任何数字）。
- `run` rc0，`check` rc0（MATCH）；cross_check MATCH。
- 见证面 `run` rc0 → `check` **CHECK OK SAME_BAR_MONEY_FIELDS_AGREE rows=9 divergences=0 witnessed=6 sole=3**。
  - `strict_ceiling_cny` 6 张嘴 `[13881650 ×6]` gap 0（capital_confirmation, **capital_yield**,
    ceiling_independent_ruler, kallow_independent_ruler, order_capacity_gate, thin_day_census）
  - `invested_notional_cap_cny` 3 张嘴 `[5582325 ×3]` gap 0
  - 行数 11 → 9，`sole` 5 → 3：消失的两行是 phantom（book-keys 组只此一面）；
    剩下 3 行是 `signed_capital_cny` 在三个真实不同分组里的单面印，照旧如实记单面。
- 链：`Tools/s6_chain_bmc.py --selftest` 20/20（n=577 腿）；
  `--only=etf_book_capital_yield,etf_book_money_face_witness` 两腿实弹 **0.1s / 0.2s 全 rc0**。

## 未做 / 未证（如实）

- 这只修了「同一本书的两个标签」这一族；`signed_capital_cny` 仍有三行单面印（三张面各说各的口径），
  它们是真的单嘴，不是分组错——要补第二声音得各配独立面。
- `_book_key()` 的「按键集兜底」仍然存在：任何不写 `n_hold`/名字的面依旧会自成一组。
  本轮没有改见证面的判据（改判据等于把尺子放松），改的是生产者的自我描述。
- 全量 963 腿冒烟本轮未重跑（S1 红项=`witness STALE`，已由写手重画治愈并 `check` rc0；
  全量回归下一轮采信）。
