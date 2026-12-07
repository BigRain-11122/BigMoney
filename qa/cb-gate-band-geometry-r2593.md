# QA — cb_gate_band_geometry (r2593 bm-c)

**判词 `SHAPE_ADDS_BEYOND_LEVEL_IN_MOST_CELLS` · refill `FAST_REFILL_WINS_IN_MOST_KEEPS` · 证据 cutoff 2026-12-07 · 12 格（4 keep × 3 refill）**

## 一、本件交付什么

`scripts/cb_gate_band_geometry.py` + `results/cb_gate_band_geometry.json` + `research/CB-GATE-BAND-GEOMETRY.md`。

r2591 的判词是「按过去选 (q,L) 格的走查一次也没赢过随机抽格 → 父面那一格该读作『暴露形状恰好合适』」。
本面把那句话变成可判的检验：**闸臂的暴露路径，扣掉「同样平均暴露的恒定仓位书」之后还剩多少**。

- 形状（shape）= 择时：贵时减仓、便宜时回补；
- 水平（level）= 平均而言就是少拿一点同样的书。

level 控制是**一本真书**（同选券器、同 20 日调仓钟、同 10bp/边成本、恒定目标权重 = 闸臂实测平均暴露），
不是父面那条 keep=1→0 的直线。第二根轴是回补节奏 refill：R=1（父面现役，开口即满仓）/ R=3（每次推 1/4 幅度）/ R=0（单向门）。

**钱的那一行**：现役闸（keep=0.25, refill=1）比「一直拿 63% 同一个十券组合」多 **+0.1014 夏普 / +1.52pp 年化**，
但最大回撤深 1.34pp、累计成本多付 5.45pp；而**单向门三格与恒定书的差是 1e-5 量级**（最大 +0.000015）——
**闸挣到的钱全在「回来」那一段**，只减不加等于买了一本暴露更低的普通书。回补越慢，留下的增益越少（R=1 > R=3，四个 keep 全同向）。

## 二、验证（全部在本轮实跑）

| 腿 | 命令 | 结果 |
|---|---|---|
| 离线自检 | `python scripts/cb_gate_band_geometry.py selftest` | **9/9 PASS** |
| 生成 | `... run` | rc0 269.4s，写 `results/cb_gate_band_geometry.json` + `research/CB-GATE-BAND-GEOMETRY.md` |
| 同码恒等（硬腿） | 自检 L1 + `check` | refill=1 与 `cb_gate_dial.replay_dial` **max dev 0.00e+00**（tol 1e-12）→ 新写手不是分叉 |
| 复检 | `... check` | **CHECK_OK**：refill=1 复现父面书、12/12 配对、判词与 shape 块从存量格重推一致、面板尾 2026-12-07 |
| 抓假（判词被手改） | 复制面改 `verdict=..._EVERY_CELL` 后 `check <副本>` | **CHECK FAILED: verdict ... does not re-derive from its cells (expected ..._MOST_CELLS)** rc1 |
| 抓旧（日期被改） | 复制面改 `evidence_cutoff=2026-12-04` 后 `check <副本>` | **STALE: published tail 2026-12-04, panel tail 2026-12-07** rc1 |
| 确定性 | 独立重跑两次 `run` | 12 格读数与判词逐位相同（第二次 273.1s / 第三次 269.4s，只有 elapsed 不同） |

两张篡改夹具跑完即入 `results/_quarantine/20261208-0510_r2593_geometry_tamper_fixtures/`（treasure_guard prescan rc0 零命中），
`results/` 不残留可被误读的假面。

## 三、自捕（本轮自己抓到并修掉）

1. **回补语义写成了几何收敛**——首版 `w += (1-w)/R`，从 0.25 出发读 0.50 / 0.667 / 0.778，永远到不了 1.00，
   于是「R=3 三个调仓回到满仓」这句话是假的，而且 R=1 只是恰好退化正确。自检 L0 当场判负，
   改成 `w += (1-keep)/R`（等幅步进、封顶 1）后 0.50 / 0.75 / 1.00 精确落位、R=1 与父面恒等。
2. **退化臂把 NaN 写进了面**——keep=0.00 × refill=0 是全现金书，夏普无定义；首版 `json.dump` 写出裸 `NaN`（非法 JSON），
   且判词计数把 NaN 当「没赢」混进分母。已改为非有限值一律 `None` + 单列 `degenerate_cells`，并从判词分母剔除。
3. **判词门槛用 `> 0` 等于让浮点噪声投票**——单向门三格实测 +3e-6 / +1e-5 / +1.5e-5，`> 0` 会把它们判成「有增益」，
   于是首版判词跳成 `..._IN_EVERY_CELL`（12/12）。冻结 `SHAPE_MIN_GAIN=0.005` 后才回到诚实的 8/11，
   并把「与水平控制等价」的三格逐个印在面上（自检 L6 把门槛两侧都钉死）。
4. **check 只重算了一格、没重算判词**——首版 `check` 只能抓数字漂移，抓不到「判词被手改」。
   已把判词规则抽成 `verdict_for()/refill_verdict_for()` 纯函数，写手与 check 共用同一份代码，并实跑抓假腿证明它会说话（r1850）。
5. **文档里写死自检腿数**（r2146 判例）——首版印「离线夹具 6 腿」而当时已 9 腿，已改成由自检自己印数。

## 四、本面不说什么

不签参数推荐、不进试验台账、不写 SEED、不动父面旋钮；12 格共用同一份面板（不是 12 次独立检验）；
收盘价空间、现金零收益、无冲击模型——与父面同口径，不是可成交收益。恒定书与闸臂的差别只剩权重路径，
所以本面量不出「换一个选券器」的价值。
