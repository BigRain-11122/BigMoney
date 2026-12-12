# QA — r2806 交付分诊：写手形状三层（bm-c）

日期：2026-12-12 11:3x
工具：`Tools/delivery_census_triage.py`（run / check / selftest）
面：`results/delivery_census_triage.json`
卡：`research/DELIVERY-TRIAGE.md` §八 / §九

## 一、这一轮回答的问题

r2804 把 800 件未交付面分成「铁律排除 / 台账 / 写手重跑 / 人看一眼」四类后，还剩 57 件
`UNCLASSIFIED`，当时的解释是「写手用变量拼路径」。r2805 的下一步②要求逐条核对写手是否真存在。

本轮用**三层带证据的判据**回答：54 件有写手，3 件没有可量到的写手行。

| 档位 | 含义 | 命中 |
|---|---|---|
| `full_path` | 屏蔽后全路径出现在写手行 | 219 |
| `basename` | 屏蔽后文件名出现在写手行（不落在更长单词内） | 446 |
| `owning_dir` | `results/<dir>` 目录名出现在一个也在写数据的 .py | 51 |
| `twin_of` | 去掉 `.<机器/变体>` 段的主面有写手 | 10 |

## 二、实测读数（同窗，可复跑）

```
python Tools\delivery_census_triage.py selftest   -> selftest PASS 42/42 (rc0)
python Tools\delivery_census_triage.py run        -> actionable 3 / 0.0 MB
python Tools\delivery_census_triage.py check      -> CHECK OK verdict=ACTIONABLE_FACES_PRESENT actionable=3/0.0 MB (rc0)
```

- `UNCLASSIFIED`：57（0.34 MB）→ **3（0.01 MB）**；
- actionable：57 → **3**；`CANON_CANDIDATE` 维持 0；
- 桶守恒：765 件 / 85.6 MB，`check` 从 rows 重算零差异。

剩余 3 件：`results/etf_book_hysteresis.md`、`results/etf_book_atlas_toll_ladder.md`、
`results/lane_silence.bm-c.json`——各 1.8–2.5 KB，理由已写入卡 §八。

## 三、自捕（自检腿抓到的，不是事后想到的）

1. **折叠规则**：`LEGS-2026-12-11.json` → `LEGS-*-*-*.json`，只合并相邻 `*` 时永不等于写手行
   `LEGS-*.json`；改为把「分隔符相连的 `*` 段」整体折叠成一个。
2. **常量门槛量在整串上**：`.json` 的后缀本身就有 4 个字母，`NAV-2026-12-11.json` 会过
   `≥4` 检查；改为只看 stem，`NAV-*` 仍被拒（短词干不猜）。
3. **读手冒充写手**：`month_exam_readiness.py` 的 `("AGGR", ..., "AGGR-*_paper.json")` 是读手；
   行级要求「含 `=` / `return` / 写调用」才收，且形状落在更长单词内（`*LEGS-*.json`）时让位。
4. **自指污染**：分诊器自己的自检夹具引用 `AGGR-..._paper.json`，会把自己认成写手；
   写手扫描跳过本文件。

## 四、验证边界（诚实）

- 本轮**未**跑全链与全冒烟：全链 569 腿在另一进程（pid 43504，round 2806）在飞，
  为避免同树双跑（r1907）本轮只跑本工具的三条子命令；
- `shell_evidence` 是**附加面**，不参与判词；`check` 仍只从 `rows` 重算；
- `twin_of` 档的语义是「主面有写手」，不是「孪生件由同一函数写出」——证据指针指向主面写手，
  抽检时应核对孪生件是否与该写手同源；
- 未登记的下一轮候选：机器段屏蔽（`lane_silence.%s.json` vs `lane_silence.bm-c.json`）。
