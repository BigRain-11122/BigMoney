# QA · 面代际普查（r2583 bm-c）

**判定：PASS（新面自检 18/18 + check 幂等；普查本身是 ADVISORY，不阻断任何产线）**

## 1. 本轮产品

| 件 | 路径 | 说明 |
| --- | --- | --- |
| 工具 | `Tools/face_panel_generation_census.py` | 一条命令回答「还有多少张产品面停在旧面板上，是哪几张」 |
| 面（json） | `results/face_panel_generation_census.json` | 机器可读：每张带戳面的代际、定价日、落盘时刻 |
| 页（md） | `research/FACE-PANEL-GENERATION-CENSUS.md` | 人读一页：活代际 + 代际分布 + 落后清单 |
| 自检 | `--selftest` 18 腿 | 离线、零树写 |

## 2. 为什么需要它（r2582 的血）

r2582 的 addendum 写下了下一轮的点名主轴：「把还停在 12-04 的那一族逐面重出版」。那条指令是对的，
但执行方式是**逐腿考古**——49 条冒烟红里一条条读 `STALE` 词、一条条找写手，前后两轮才推进了 14 张面。
而**每张面本来就写着 `panel.digest`**（r1249 立的规矩），只是从来没有人把它们一次性读回来。

本工具把这件事变成一次扫描：**29 张带戳面 / 5 个代际 / 16 张落后**。

## 3. 本轮实测读数（修前快照，2026-12-07T20:2x）

| 代际 | 面数 | evidence_cutoff | 活代 |
| --- | --- | --- | --- |
| `c706a3f31a238b60` | 13 | 2026-12-07 | **是** |
| `88a32646bfc409ac` | 13 | 2026-12-04 | |
| `58302d9ca988c138` | 1 | 2026-11-06 | |
| `612e4257cd37fe8c` | 1 | 2026-11-27 | |
| `8bc3c01d40b856ad` | 1 | 2026-12-02 | |

### 3.1 一个只有这张普查才看得见的发现

`results/etf_book_forward/LEDGER.json` 的**落盘时刻是 2026-12-07T09:23:59**（今天上午刚跑过），
但它写着**12-04 的代际** `88a32646`。`results/etf_book_derisk_rule/DERISK-RULE.json` 同型：
落盘 2026-12-07T16:54:20，代际仍是 12-04。

**「mtime 新」和「代际新」是两件事**（r1788 / r2386 同族：重跑那条腿读的还是同一行）。
任何只看文件新旧的新鲜度闸，都会把这两张面判成"刚更新过、没问题"；只有把 `panel.digest`
和活面板对齐，才看得见它们其实仍然钉在旧代上。

## 4. 验证证据（可复跑）

```
python Tools/face_panel_generation_census.py --selftest   # 18/18 PASS, rc0
python Tools/face_panel_generation_census.py run           # GENERATIONS_DIVERGE, rc0
python Tools/face_panel_generation_census.py --check       # CHECK OK（渲染幂等，rc0）
```

自检覆盖的 18 条腿里有四条是**反例**，防的是"普查自己骗自己"：

* **L3** 零张带戳面 → `NO_STAMPS`，不是"一个代际、全绿"；
* **L4** 活代际读不到 → `LIVE_GENERATION_UNKNOWN`，不冒充通过（r98/E318：读不到 ≠ 查过没事）；
* **L8** 一张面没有 `panel.digest` → 不进带戳集，计数进 `unstamped_faces`（本机 13,591 张），**不猜**；
* **L13** 落后清单可截断，但 `laggards_total` 恒为真值（30 张面 / 只印 5 行时总数仍是 30）。

另有三条形态腿（L5/L6/L7）钉死本仓真实存在三种写法：`panel.digest`、`panel_digest` 为 dict、
`panel_digest` 为裸串；以及四种定价日拼写（`evidence_cutoff` / `as_of` / `asof` / `last_bar`）。
L9 钉死渲染里**不许有墙钟**——否则 `--check` 每跑一次都是漂移（r2386 同族）。

## 5. 边界（如实）

1. **它是普查不是门**：停在旧代不等于错。月度书、冻结裁定、只在月末重算的裁决，法定就该停在旧代。
   判它对不对是那张面自己的 `check`（r1852：生产者已判过，读者不许重判）。
2. **活代际只认一个读者**：`etf_book_forward.panel_stamp`（r1249）。本工具不实现第二份摘要；
   读不到时退到"多数兜底"并在 `live.source` 里**明写 `majority_fallback`**，不静默晋升。
3. **46 张面 json 解析失败**（`n_unreadable=46`）——它们是转录/半写件/UTF-16 伪二进制族，
   不在带戳集里，也不被当成"没问题"。
4. **未接** S6 链腿与冒烟腿（本轮只交面与工具；接线留下轮，且当前链 510 腿只跑到 29）。

## 6. 本轮据此清掉的落后族

见轮报告：`etf_book_phase_atlas`（10 张）、`etf_book_forward`、`etf_book_derisk_rule`、
`etf_class_label_audit`、`etf_book_seasoning`、`ths_panel_landing` 六家写手由分离驱动
`results/_r2583_laggards.py` 逐面重出版，日志 `results/_r2583_laggards.log`。
