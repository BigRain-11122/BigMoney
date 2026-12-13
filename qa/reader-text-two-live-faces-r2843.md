# QA · r2843 · 两处读者面文本缺陷治在出生地，普查从 FAIL 转 PASS

> 轮 r2843 · bm-c · dept:工程/研究 · 两道修（同族：r1320「读者面会原样印出 %%」+ r1934「一把尺子」）

## 一句话

`reader_text_audit` 报了 1140 处文本缺陷，其中 **live-face 只有 2 处**——那是真的会印给读者的：
`results/etf_book_vol_estimator_floor.json` 的问题句印成 **`the shipped 8%% vol target`**，
`results/delivery_census_triage.json` 的方法句印成 **`(f-string/%s/<...>`**。两处都在生成器的普通字符串里
（没有任何 `%` 运算），所以 `%%` 与 `%s` 原样落盘。修在出生地 → 重跑两个生成器 → 普查 **FAIL → PASS**（rc 0）。
顺带修掉 checkonly 审计的缓存键：它量的是「脚本 + 链」，但判词是**分类器**给的，分类器换代词表后旧朗读数仍被采信（r2842 加的
`SOURCE_WORDS` 因此整一天没落地）。

## 修 ① · 两处 live-face 文本缺陷

| 面 | 出生地 | 原文 | 修法 |
|---|---|---|---|
| `results/etf_book_vol_estimator_floor.json` | `scripts/etf_book_vol_estimator_floor.py:637` | `"the shipped 8%% vol target ..."` | 普通字符串 → `8%` |
| `results/delivery_census_triage.json` | `Tools/delivery_census_triage.py:399` | `"(f-string/%s/<...>/digit runs -> '*' ...)"` | 读者面不印 printf 形状 → `f-string/printf-token/<...>` |

两处都不是格式化模板（enclosing string 没有任何 `%` 运算），所以这不是「漏填参数」而是「写成了模板却当正文用」——
正是 r1320 那一类。判据零放宽：**没有**去动普查面的词表或容差。

**实测**：

```
# 修前
files 16924  hits 1140  verdict FAIL
  live-face          2

# 修后（两个生成器各自重跑，面重生）
files 16924  hits 1138  verdict PASS      rc 0
  （live-face 桶消失；closed-round-evidence 303 / code-string 46 / contract-template 154
    / frozen-evidence 382 / pool-record 100 / self-census 153 全部原样）
```

两个生成器的判词与读数都没变（不许「修文案顺手改答案」）：

- `etf_book_vol_estimator_floor`：`FLOOR_CAN_DROP`，`identity=True`，`c1=True`，236.2s（与 r2783 在册一致）
- `delivery_census_triage`：`ACTIONABLE_FACES_PRESENT`，faces 765 / 85.6 MB，actionable 3 / 0.0 MB，10.1s（与上一版一致）

自检：`delivery_census_triage selftest` **42/42**；`etf_book_vol_estimator_floor --selftest` **12/12**。

## 修 ② · 分类器的朗读数不能比分类器活得久

**病灶**：`results/_checkonly_audit_progress.json` 的复用键只有 `chain_sha256` + 每条腿的
`check_cmd` + `script_digest` + `budget`。判词是 `classify_checkonly(rc, text)` 给的，而分类器换代
（r2842 加了 `SOURCE_WORDS`）不在键里。实锚：`lane_source_truth` 今天实探已经返回
**`SOURCE_BLOCKED`**，可面里仍是 `UNEXPLAINED_RED`——一条**已经有名字的红**顶着旧名字挂了一天。

**正法**：新增 `classifier_fingerprint()` = sha256(契约词表 + drift 词表 + source 词表 + `classify_checkonly` 源码)，
写进 progress 顶层 `classifier_sha256`，并在 `_load_progress` 里比对；不匹配 = 全部旧读数作废、重探。
面里也公布 `classifier_sha256`，读者能看出这张面是哪把尺子量的。

**自检**（`--selftest` **26/26**，新增 3 腿）：

| 腿 | 钉死的事 |
|---|---|
| same ruler reuses every unchanged leg's reading | 同一把尺子：没动过的脚本复用（1 resumed / 2 probed），动过的重探 |
| the progress face publishes the ruler it was read with | progress 顶层必须带 `classifier_sha256` 且等于当前指纹 |
| a different ruler re-probes every leg instead of trusting old words | 换尺子：`resumed=0`，两条腿全部重探 |

## 这张卡不主张什么

- `--check` 现在是 `INCOMPLETE_SWEEP`（rc 1）：不是新缺陷，是**本卡修 ② 的即时效果**——旧朗读数按新尺作废，
  面覆盖从 262 条退回到已探子集。重扫归下一轮（本轮有另一条分离扫在用改前模块跑，见轮报告）。
- 普查面里 1138 处 hits 没变少（closed-round-evidence / frozen-evidence / pool-record 属历史证据，按设计不改写）。
  本卡只主张：**会到读者眼前的 2 处已经治在出生地**。
- 未做：另外三条 192 臂腿（`etf_sign_pit_combo` / `etf_equity_alpha` / `etf_book_causal_rebuild`）的幂等门仍空着（r2842 遗留）。

## 复现

```
python scripts/reader_text_audit.py run          # rc 0 = 活面无缺陷（修前 rc 1）
python scripts/chain_contract_checkonly_audit.py --selftest   # 26/26
python Tools/delivery_census_triage.py selftest              # 42/42
python scripts/etf_book_vol_estimator_floor.py --selftest    # 12/12
```
