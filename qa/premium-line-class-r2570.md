# QA — 溢价换腿线的按类标定（r2570）

面：`scripts/etf_book_premium_line_class.py` · 结果：`results/etf_book_premium_line_class.json` · 研究件：`research/ETF_BOOK_PREMIUM_LINE_CLASS.md`

## 一、验收清单（本司 QA charter 面）

| 项 | 判据 | 实测 |
|---|---|---|
| 能跑 | `run` rc0 并落 JSON | rc0，`results/etf_book_premium_line_class.json` 落盘（36s，含一次性面板构建） |
| 自检 | `--selftest` 全过 | **23/23 PASS** |
| 可复算 | `--check` 重算与已发布面逐字段相等 | rc0 `ok=true problems=[]` |
| 口径 | 一条阈值参数变，其余零改动 | 引擎/票据/双胞胎规则/成本全未触碰；只把「3.0pp 绝对线」换成「类内 p95」 |
| 单位 | 票据溢价是**百分数**、面板是**分数**，两者不得混比 | 自检 L2 双向钉死（7.2 vs 0.03 的混比会让所有腿都成「未超标」） |
| 类切 | 用仓内既有分类器，不重造 | `scripts.etf_asset_class.classify` import |
| 无网络 | 纯本地读盘 | 零网络、零 LLM、零 GPU |
| 判词来源 | 判词与钱数全部从数据 derive，禁手抄 | `ruler_verdict` / `today_verdict` / `cny_argued_by_the_disagreement` 皆运行时计算 |

## 二、自捕与修法（本窗实录）

1. **单位陷阱（先手钉住）**：票据面 `premium_pct` 是 `7.208563`（百分数），面板 `premium_adj` 是 `0.072`（分数）。首版函数签名里两者都叫 `premium`，若直接比较，所有腿都会被判「未超标」而面会**假绿**。修法：比较前一律 `> line_pp`（同为百分数），并加 L2 双断言（溢价必须 >0.5 且 > 3.0pp 才可能被点名），把单位钉在自检里而不是注释里。
2. **第二读数用了错的价格源**：首版自有历史读数去 48 只的面板里找 159655（它不在里面）→ 返回 `NOT_IN_PANEL`，静默丢掉了独立校验。修法：改用弧线自己的定价面板（`etf_composite_pf.build_panel`，import 不重实现），并对「无净值史」早退加 L10（不构建面板，保持自检 <1s）。
3. **未标定类不得静默放行**：若某类样本不足，`flagged_calibrated` 必须是 `None`（UNCALIBRATED）而不是 `False`——`False` 会让「没有线」看起来像「量过且没超标」，正是 r1850 族「0 冒充成功」。L7 钉死：未标定类的腿不能把 `today_verdict` 拉成 NOISE。

## 三、判词

- 尺子面：**CLASS_LINE_MISMATCH**（跨境类线 7.64pp 距 3.0pp 4.64pp；债 -2.69pp）
- 当班面：**TODAY_FLAG_IS_CLASS_NOISE**（159655 7.21pp < 跨境类线 7.64pp；争的钱 6,210.21 元）
- 独立第二读数同向：159655 自有历史 p95 = 7.98pp，31.9% 的交易日越过 3.0pp

## 四、不宣称的面

- 不宣称换腿应做或不应做（换腿的期望值归 `etf_book_premium_choice`）
- 不宣称溢价会回归（归 `etf_book_premium_persistence`）
- 不宣称 159655 的净值分母已证（上游判 `STRETCHED_ON_UNPROVEN_NAV`，本面沿用其读数并复述该缺陷）
- 不宣称类线是「正确阈值」：只宣称「一条绝对线在四个类里代表四个不同的尾部概率」，这是可复核的算术
