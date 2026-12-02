# QA · DIVLOWVOL 前向实绩加「低波半区」第二把尺子（r2387, bm-c）

**日期**：2026-12-02 17:2x-17:4x
**部门**：研究 + 工程
**改动面**：`scripts/divlowvol_live_track.py`（+ `utils`级新函数 `_daily_vol` / `lowvol_half_bench`）、
`scripts/ceo_live_usage.py`（裁 track 装配 4 字段 + 渲染一行）

## 为什么要做

r2386 交付的上一代读数：20 只 −0.18% vs 全市场等权 −0.96% → 超额 **+0.78pp**。
页面只印这一条，读者只能读成「股息率排序有本事」。但这条超额里有多少是
「低波这个风格这一周跌得少」，页面回答不了——尺子太远。r2386 自己把这一项
写进了下轮指针。

## 做了什么

1. `lowvol_half_bench(panel, as_of, entry, cutoff, dates)`：
   - 在**名单日**（`as_of`，只用 ≤ as_of 的 bar）按过去 60 根 bar 的日收益标准差
     给全池打分，取中位数以下的一半；
   - 这一半里在 entry / cutoff 都有价的等权，得到「低波风格同窗收益」。
   - 没有未来数据：筛选用的是名单日前的窗口，价格用的是与名单相同的 entry/cutoff。
2. `style_benchmark` + `style_excess_pp` 进面；AWAITING 面同样带这两键（值为 None，
   并写明为什么没有），`_payload` 把成员可变的两把尺子一起排除在字节核外（面板在长）。
3. `cmd_check` 增 `STYLE_PANEL_MOVED` 提示行（采集器仍在写入时点名，不静默放过）。
4. `render_md` 在「一句话」下增加一行风格读法，并明写：全市场那条量「持有任何东西」，
   低波那条量「低波这个风格」，两者之差才是股息率排序的贡献；窗口 <10 根时追加
   「这不是选股能力的判决」。
5. `ceo_live_usage.py`：`_divlowvol_track` / `_previous_divlowvol_track` 多带
   `style_n/style_ret_pct/style_excess_pp/style_why`，新增 `_divlowvol_style_line()`
   在三条前向实绩分支后各印一行。读不到时印「不拿全市场尺子冒充风格尺子」。

## 实测读数（上一代 11-27 → 11-30→12-01，2 个交易日）

| 尺子 | 可筛 | 可定价 | 同窗收益 |
|---|---|---|---|
| 名单 20 只（发布权重等权） | — | 20 | **−0.1782%** |
| 全市场等权 | — | 5213 | −0.9604% → 超额 +0.7821pp |
| **低波半区等权**（60 日波动率中位以下） | 5220 | 2609 | **−0.3056%** → 风格超额 **+0.1274pp** |

结论口径：+0.78pp 的超额里约 +0.65pp 来自「低波风格这一窗跑赢全市场」，
股息率排序自身贡献 +0.13pp。窗口 2 天，两数只说明「这段哪一类跌得少」，不是判决。

## 验证

- `divlowvol_live_track.py selftest` **22/22 PASS**（新增 4 腿：筛选正确 / 同窗定价 /
  名单日后价格改动不影响中位数（无未来泄漏）/ 不可测时印「不可测」不借尺子）
- `run` + `check`（上一代面）rc0；`run` + `check`（当前代 AWAITING 面）rc0
- S6 链 `--only=divlowvol_live_track,divlowvol_live_track_check` **2/2 rc0**（12.9s / 13.0s）
- `divlowvol_panel_freshness.py check` rc0 panel=source=2026-12-01
- `divlowvol_rebalance_gap.py check` rc0 `WINDOW_NOT_OPEN`（一根 bar 不当「延误免费」）
- `ceo_live_usage.py selftest` **ALL PASS**；重建页 `docs/live_usage/LIVE-2026-12-02.md`
  含低波半区读数行

## 顺带修的既存红（非本轮引入，已用 HEAD 版本复现确认）

`ceo_live_usage.py` 两条 r1826 腿（缺面 / 异 session 容量面「今天不印数」）长期假红：
断言用整页子串 `"{:.4f}%".format(reading_today_pct) not in md`，而同一个 0.2118%
被 at-size 那一节合法印出（r2208「整页子串不是判据」同族）。
正法：加 `_section_between(md, head, span=4)`，两条断言改判「容量那一行及其后续 3 行」。
自检由 FAIL 两条 → ALL PASS。

## 未做（如实）

- 全量冒烟未跑（~950s，本轮只跑两个脚本 selftest）。
- 全量 S6 链（446 腿）未跑，只跑 2 腿。
- 12-02 收盘个股 bar 未落（astock_daily 停在 12-01，bm-b 车道），
  所以新一代（12-01 名单）的第一次读数仍要等第一根可成交 bar——本轮不造数。
- 换手成本仍未扣在这两张页上（judged 面有），属后续接线。
- 归档面 `tracks/TRACK-2026-10-19.json` 由旧代码生成，无 style 键；历史面冻结不改写。
