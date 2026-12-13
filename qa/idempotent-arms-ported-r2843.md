# QA · r2843 · 三条 192 臂腿补上同一道幂等门（链上 4 腿从 4×75s 超时 → 5.5s）

> 轮 r2843 · bm-c · dept:工程/研究 · 承接 r2842 的 next ①②（同一个坑的两半：面是新的，探针永远等不到它）

## 一句话

r2842 只修了四条 192 臂腿里的一条。本轮把同一道门移植到其余三条
（`etf_sign_pit_combo` / `etf_equity_alpha` / `etf_book_causal_rebuild`），并给 r2842 那条补上
缺失的 `script_digest`。checkonly 审计对这四条腿各给 75s 预算、四条全 `UNPROBED_TIMEOUT`；
现在链上一次过四腿 **5.5 秒**（4× rc0 no-op）。

## 门的三道独立事实（沿用 r2842 范式，不改判据）

| 事实 | 判据 | 不一致时 |
|---|---|---|
| 面可读 | 面文件存在且可解析 | 重算 |
| 面在面板当前 bar 上 | `staleness_note(evidence_cutoff, panel_bar())` 为 None | 重算 |
| 面由本脚本算的 | `script_digest` 存在且相等 | 重算 |

`panel_bar()` 只读 `data/daily/sh510300.csv` 尾行；读不到返回 `None`（未知），永不返回日期（r1850/r2762）。
`check()` 首次具备 **STALE + rc3** 语义（r2576：链只对「词 + 非零退出」付刷新）；`run --force` 是唯一逃生口。

## 实测（活面：面板 2026-12-11，四张面都在同一 bar）

| 腿 | run（改前） | run（改后，首次真算补 digest） | run（第二次，幂等） | check |
|---|---|---|---|---|
| etf_sign_pit_combo | 75s 超时 rc124 | 156.8s rc0 | **1.28s no-op** | rc0 1.34s |
| etf_equity_alpha | 75s 超时 rc124 | 249.9s rc0 | **1.52s no-op** | rc0 1.53s |
| etf_book_causal_rebuild | 75s 超时 rc124 | 100.1s rc0 | **1.74s no-op** | rc0 OK drift={} |
| etf_sign_cells（r2842 补 digest） | 75s 超时 rc124 | 154.8s rc0 | **1.30s no-op** | rc0（r2842 已验） |

`etf_equity_alpha` 的真算耗时 249.9s 说明审计的 75s 预算从来不可能放行它——那条 `UNPROBED_TIMEOUT`
不是探针慢，是**每次都在重算**。

链上四腿（`Tools/s6_chain_bmc.py 2843 --only=...`）：

```
0 etf_equity_alpha        1.3s no-op ... (rb1ab57459709b996)
0 etf_sign_cells          1.3s no-op ... (rc4efac62d72dbfb7)
0 etf_sign_pit_combo      1.3s no-op ... (ra521df192dfd285c)
0 etf_book_causal_rebuild 1.4s no-op ... (r4bf135a2f55edbc4)
CHAIN_RC=0 sec=5.5
```

**数字回归核对**（真算后与改前读数一致，证明门没有藏起漂移）：`etf_equity_alpha` 仍是
production 8.53% → 7.00%，penalty 1.53pp，`CALIBER_COSTS_MONEY`；`etf_book_causal_rebuild` 仍
`IRRECOVERABLE`、`drift={}`、A3/A4/A5 全 True；`etf_sign_pit_combo` 仍 `pit_combo_no_value`、gate all_ok。

## 上一轮遗留 ① 的收口（sweep 采信）

r2842 起的那张分离全量扫（16:11 起，预算 1800s）已收：

```
{"verdict": "INCOMPLETE_SWEEP", "n_checkonly": 262, "n_probed": 101, "n_red": 1, "elapsed_sec": 1800.2}
```

唯一的红是 `lane_source_truth`，且是**改前模块**的读数（扫加载在编辑之前）。本轮用**新**分类器直接对它实测：

```
rc=3
classify= SOURCE_BLOCKED        (改前 = UNEXPLAINED_RED)
moneyflow  SOURCE_DOWN  panel_tail=2026-11-20 expected=2026-12-11 log_fail=33/40
```

即 r2842 的第四种红在活面上成立；`INCOMPLETE_SWEEP` 本身（101/262）是预算事实，不是缺陷。

## 自检腿（新增 4 条/条腿：尺子读、缺失尺子=None、落后=STALE、相等/未知不 stale + --force）

- `etf_sign_pit_combo --selftest` **23/23** rc0
- `etf_equity_alpha --selftest` **11/11** rc0（原 6 腿 + 新增 L7–L11）
- `etf_book_causal_rebuild --selftest` **18/18** PASS（原 14 腿 + L11–L14）

## 未做（如实）

- 全链 580 腿本轮只跑 4 条定向腿；其余 576 腿未跑。
- 仍有一条纪律未落地：`script_digest` 缺失时门会重算一次（本轮已对四条腿补齐），但**其他任何新腿**
  照抄这道门时必须跑一次真算才能把 digest 写进面，否则永远停在「差一个事实」。
- checkonly 审计的 262 条扫描里，除这四条 192 臂腿之外的 `UNPROBED_TIMEOUT`（本轮读数 10 条）未逐一归因。
