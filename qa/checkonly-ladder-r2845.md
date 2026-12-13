# QA · r2845 · 那条「谁也探不到」的腿，其实是 70 秒的腿

> 轮 r2845 · bm-c · dept:工程/研究 · 一道修（同族：r2381「我没等够」被印成「它永远好不了」，r1850「自检只重算自己」，r2840 的预算梯子）

## 一句话

check-only 审计每轮都印 **8 条腿 UNPROBED_TIMEOUT（"TIMEOUT after 75s"）**，读起来像「这 8 条腿谁也没法探」。
实测这 8 条腿**全部跑得完**，耗时分佈是 **64.2 / 65.3 / 65.9 / 68.3 / 70.1 / 77.7 / 97.2 / 105.7 秒**——
也就是说 75 秒这道墙**正好切在合法检查的中间**：3 条被直接切死，另 5 条是掷硬币。
更糟的是那道「75 → 150 → 300」的爬升**从来没爬过 75**：`_cap = min(_tb, max(PROBE_CAP, prev*2))`，
而这些腿在链上的声明预算是 900 秒，于是 `min(900, 150)` 仍被 `_tb` 与首级墙共同压回原值——梯子的天花板就是切它的那把刀。
本轮的修法：首级墙按实测抬到 **120s**（仍是「一条腿不许吃掉整轮」的护栏），爬升改成真爬（120→240→480→900），
并把「法子在跑」从复用改成**再爬一级**（无总预算时旧版会永远复读昨天的墙）。

## 实测（8 条超时腿，单腿独占机器、无总预算上限）

| 腿 | rc | 秒 | 第一行 |
|---|---|---|---|
| `etf_sign_stability` | 0 | **64.2** | `panel 5300 bars x 1659 symbols, cutoff 2026-12-11 (28.0s)` |
| `etf_book_width_null_production` | 0 | **65.3** | `real n=3 cagr=0.1495` |
| `etf_book_spanning` | 0 | **65.9** | `{` |
| `etf_book_width_positive_control` | 0 | **68.3** | `oracle n=3 cagr=4.4627 sharpe=4.446` |
| `etf_sign_pit` | 0 | **70.1** | `{` |
| `etf_book_volgate` | 0 | **77.7** | `{"verdict": "REFUSE_AS_OVERLAY", "excess_pp": {...}}` |
| `premium_subscription_write` | 0 | **97.2** | `rebuild: leg 159209: published None, its price panel ends 2026-12-11` |
| `reader_text_audit` | 0 | **105.7** | `files 16925  hits 1135  verdict PASS` |

8/8 rc0、8/8 有判词。**没有一条是「探不到的腿」**；75 秒的读数描述的是读者，不是脚本（r2381 原话）。

## 修 ① · 爬升必须能越过切它的那道墙

`scripts/chain_contract_word_audit.py`（两个审计面共用的单源）：

```python
PROBE_CAP = 120          # was 75 -- 75 sit inside the measured spread of legitimate checks
MAX_PROBE_ATTEMPTS = 4   # 120 -> 240 -> 480 -> 900, then the wall is the answer

def ladder_budget(declared, attempts, base=None):
    base = float(PROBE_CAP if base is None else base)
    rung = base * (2 ** max(0, int(attempts)))
    return max(1.0, min(float(declared or base), rung))
```

旧的写法 `min(_tb, max(PROBE_CAP, prev_budget * 2))` 在 `_tb == PROBE_CAP` 时恒等于 `_tb`，
即**第 n 级与第 1 级相同**；现在第 n 级是 `PROBE_CAP × 2^n`，只受腿自己声明的预算封顶。

## 修 ② · 「上次超时」不是「这次别探」

两处复用门都要求「还有两倍余量 + 总预算存在」才重探。于是**不带总预算**跑一遍 `run`，
旧的超时行会被原样复读，面永远停在昨天；带总预算时又因为修①爬不动。改成：

- 梯子没爬满（`attempts < MAX_PROBE_ATTEMPTS - 1`）且有余量 → **重探**（无预算也重探）；
- 爬满了 → 复用，并把 `first_line` 印成 `TIMEOUT after 240s (attempt 3 of 4)`——**墙本身成为答案**。

顺带把 `secs`（本次探测真实耗时）写进面与进度，让「差 0.1 秒撞墙」和「挂死」不再是同一句话。

## 修 ③ · 写者面里那段永远到不了的爬升代码

`chain_contract_word_audit.py` 的循环里有一段**无条件复用**（`if _prev and cmd == …: continue`），
它排在爬升逻辑之前，所以写者面的梯子**一行都执行不到**（死代码）。本轮删除该早退，
让写者面与 check-only 面走**同一条**复用/爬升规则（单源律：两面不许对同一张链表说两套话）。

## 自检

| 面 | 腿数 | 结果 |
|---|---|---|
| `scripts/chain_contract_word_audit.py --selftest` | 14/14 | 新增 `l3c`：梯子 `[120,240,480,900,900]`、不越过腿自己的预算（`declared=60 → 60`）、不命名的腿回落 120 |
| `scripts/chain_contract_checkonly_audit.py --selftest` | 29/29 | 新增 3 腿：同一条梯子；一条缓存里的超时**不带总预算也会被重探**（fixture：缓存写 `attempts=0/budget=75`，重跑后该腿读成 `DEFECT_RED` 而不是复读 `UNPROBED_TIMEOUT`） |

## 这张卡不声称什么

- **不声称 8 条腿全绿**：它声称的是「它们都跑得完、耗时 64–106 秒」；每条腿的判词以全扫落盘为准。
  本轮的全扫（120s 首级）分离启动在 `results/_checkonly_sweep_r2845.out.txt`，落到面里才作数（r2445：不按转录判活）。
- **不声称抬墙是免费的**：首级 75 → 120s 的代价是单条慢腿最多多花 45s；换来的是「一条慢腿被读成探不到」这一类假红消失。
  真正的护栏仍在：`MAX_PROBE_ATTEMPTS=4` 之后复用，且整轮 `--budget-sec` 仍是总闸。
- **不声称修好了那 5 条脚本改了而面没重生的腿**：`--check` 现报 STALE 正是 r2766 要的行为（链付 `run`），不是缺陷。
