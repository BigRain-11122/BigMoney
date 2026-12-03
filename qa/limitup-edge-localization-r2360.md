# qa · limitup_edge_localization（r2360 bm-c）

面：`results/limitup_edge_localization.json` · 脚本：`scripts/limitup_edge_localization.py` · 读者页：`research/LIMITUP_EDGE_LOCALIZATION.md`

## 这张面回答什么

census 面（`results/limitup_nextday_census.json`）只量了一个买卖窗：次日开盘买、次日收盘卖，净 -0.42%（剔除次日一字板 -0.44%）。同一批事件的平均隔夜跳空却是 +2.66%。两个数同时成立只能说明：gap 在 census 动手之前就花掉了。所以本面把每个事件拆成三个互斥的窗：

| 窗 | 定义 | 事前可得？ | 可达代理 |
|---|---|---|---|
| W0 | 当日开 → 当日收 | **否**（用当日收盘判可达） | 开盘低于涨停价 `o0 < c0` |
| W1 | 当日收 → 次日开 | 是 | 当日曾跌破涨停价 `l0 < c0` |
| W2 | 次日开 → 次日收 | 是 | 次日不是一字板 `h1 > l1` |

每窗扣两次公司单边成本（`ce_transfer.COST_X1_RATE`，13.041bp/边，与 census 同一个 import）。

## 六问

1. **标定依据**：成本取公司自己的常量（import，不抄）；"可达" 取 bar 级代理（开/收/高/低）；对照取**同一天**随机抽的非涨停股（20 万次抽样，seed 20261201），因此同日市场涨跌不会冒充本事。
2. **负控**：selftest 6/6——其中两腿是负控（面板里没有涨停事件时 `build()` 必须 SystemExit；一字板的 W1 不可达判定必须为假）。实弹已跑：`python scripts\limitup_edge_localization.py --selftest`。
3. **能力边界**："可达"不是成交模型。W1 的 +1.61% 假设在开板那一刻按涨停价附近成交；真实排队成交率与滑点这张面没有量，它给的是上限。W0 需要事前知道当日会涨停，故单独放在 `forward_looking_window` 且不参与判词。
4. **唯一判据**：`verdict` 只从"不需要前视"的窗里选（W1/W2），判据 = 可达子集净收益 > 0 且 > 2×SE 且 > 同日对照 + 2×SE。W0 无论多高都不改变 verdict。
5. **失效条件**：(a) 若 W1 对照（同日非涨停股隔夜）转正且逼近 W1，则超额消失；(b) 若成交率假设被证伪（例如开板日实际成交不足 10%），W1 的经济意义随之缩放；(c) 面板口径变化（ST 5% 板、幸存者偏差未解）会改变事件集。
6. **验证记录**：
   - `--selftest` → `selftest 6/6 legs PASS`
   - `--write-page` → 页面落地；`--check-page` → `CHECK OK: page matches the face`（首跑曾红：`generated` 时间戳进了 marker 块，已移出，见轮报告坑律）
   - 实弹读数：W1 可达子集 +1.61%（n=188,447，t=185），同日对照 -0.30%；W2 -0.44%（与 census 一致）；W0 前视 +8.99%

## 未做（下轮）

- 未接 S6 链腿、未接 `smoke_test.py` 腿（census 面本身也还没接）。
- 未写 prereg：W1 要从"描述"变成"规则"，必须先把成交率与滑点写成假设并预注册。
