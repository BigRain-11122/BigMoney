# QA — 资本优先级板 r2660

## 完成判据

| 项 | 判据 | 实测 | 通过 |
|---|---|---|---|
| 能跑 | `python scripts/book_capital_priority.py run` rc=0 | 见下方命令记录 | ✓ |
| 能看 | 产出 `research/BOOK-CAPITAL-PRIORITY.md` 一页纸 | 5 行书 + headroom 节 | ✓ |
| 能用 | 每行带字面判词 + 证据面 + 线距 | 全部 5 行 | ✓ |
| 不重判 | 本面不改任何一条线 | 常量与生产者面一致（selftest L9） | ✓ |
| 未测不当零 | UNMEASURED 行 may_take=None | CAPITAL_OK=0, CAPITAL_LIMITED=1, UNMEASURED=1, NO_CAPITAL_SELECTION_NEGATIVE=1, NO_CAPITAL_SCIENCE_GATE_FAILED=2 | ✓ |

## 读数

- 能拿资本：etf_nobond_vt08_adopted
- 今日本金上限：1,531,131 元
- headline：`ONE_BOOK_MAY_TAKE_CAPITAL`

## 已知缺口

- 排序不等于下单：CAPITAL_LIMITED 的书仍要走自己的 order sheet
- GRID/WILD 的判决来自各自冻结批，重开需要重新注册预注册
- REV-OSC 纸面停在 2026-10-29，未测不代表没有边缘
