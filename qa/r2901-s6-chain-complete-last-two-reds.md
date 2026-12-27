# r2901 · S6 chain 2876 收尾：581/581 完成，最后两条红当场治愈

日期：2026-12-27 17:20–17:32（bm-c）
正身：
- scripts/etf_book_capital_confirmation.py（STALE → rc 3）
- results/etf_book_capital_confirmation.json（2026-12-25）
- results/etf_book_preflight.json（PASS · gap 1 天）
- results/etf_book_money_face_witness.json（CHECK OK · 7 witnessed / 6 sole）
- results/etf_book_ceiling_independent_ruler.json / etf_book_kallow_independent_ruler.json / etf_book_thin_day_census.json / etf_book_ceiling_binding_quality.json / etf_book_ceiling_print_fragility.json（全部 2026-12-25）

## 起点
切片 r2900d/e 把 S6 链 round 2876 跑完：581/581，`verdict=COMPLETE_WITH_RED`，剩 2 条非零：
- `etf_book_preflight` rc=1（`cutoff_spread` FAIL：newest 2026-12-26 vs oldest 2026-12-11，gap 15 天；oldest_faces=capital）
- `etf_book_money_face_witness` rc=4（`SIGNED_MONEY_FIELD_UNWITNESSED` rows=14 signed_unwitnessed=1）

## 红 1：check 印了 STALE 却 return 0
`etf_book_capital_confirmation.py check()` 打出 `STALE: ticket bar 2026-12-25, face saw 2026-12-11` 后 `return 0`。
链的 `run_leg` 只在「文本含 STALE **且** rc != 0」时才付刷新（r2766 / r2522 同族），所以这一面永远停在 2026-12-11，preflight 的 cutoff_spread 永久红。
修法：STALE 分支 `return 3`。改后：
- `check` → `STALE ...` rc=3（触发链刷新）
- `run` → `verdict FITS_AT_CURRENT_WEIGHT bar 2026-12-25 ceiling 13881650.0 cap 5582325.0 k_now 0.402137 cross CUTOFF_DIFFERS`
- `check` → `CHECK OK (CUTOFF_DIFFERS)` rc=0
- `selftest` → 33/33 PASS
- `etf_book_preflight.py` → **PASS** rc=0（cutoff_spread: newest 2026-12-26, oldest 2026-12-25, gap 1 天）

## 红 2：第二个声音停在 12-18（链腿顺序）
witness 在最新 bar（2026-12-25）上判签字钱字段只有一张面在印（`signed_capital_cny` / `strict_ceiling_cny` / `invested_notional_cap_cny`）。
第二声音（`etf_book_ceiling_independent_ruler`、`etf_book_kallow_independent_ruler`、`etf_book_thin_day_census`）面停在 2026-12-18。
原因：它们在链上排 **腿 18–20**，而票据写手 `etf_book_order` 排 **腿 204**；续跑链按 12-26 19:31 的 done 记录跳过它们，而票据 12-27 12:40 已从 12-18 推进到 12-25 → 三张独立尺落后一根 bar。
三个 check 均诚实 STALE rc≠0（`STALE: face priced on 2026-12-18, inputs now at 2026-12-25` 等）。
修法：`python Tools/s6_chain_bmc.py 2901 --only=etf_book_ceiling_independent_ruler,etf_book_kallow_independent_ruler,etf_book_thin_day_census,etf_book_ceiling_binding_quality,etf_book_ceiling_print_fragility` → 5/5 rc0 并各付刷新。
结果：
- witness `run` → `check` → **CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE rows=13 divergences=0 witnessed=7 sole=6**
- 读数一致：strict_ceiling 13,881,650（4 面 AGREE）· invested 5,582,325（2 面 AGREE）· k_allow 5.582325 ≈ 5.582325013（gap 1.3e-08）

## 复验
`python Tools/s6_chain_bmc.py 2901 --only=etf_book_preflight,etf_book_money_face_witness` → 2/2 rc=0。
守卫：pool_dualrun ZERO-DRIFT（751 · streak 51）· compute_audit rc0 FLAG:pool_starvation,supply_floor（calendar）· py_watermark rc0 insufficient_history n=1 · attrition_ledger_guard scan CLEAN（4 账本）。

## 未验证
- 15:30 的 70 条冒烟红未在本轮复筛（17:31:43 已分离起全量冒烟 r2901，等结果）
- 链的**下一次完整 pass** 未跑；本轮只跑 --only 7 腿
- 腿顺序缺陷未在链定义里修（三条独立尺仍在 etf_book_order 之前）——下一轮候选
