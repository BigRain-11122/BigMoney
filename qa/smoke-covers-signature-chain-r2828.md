# QA — 签名链的两张最新面进了冒烟套件吗？（r2828）

**问题**：r2826 立了「钱字段见证面」，r2827 给上限立了「第二把不读第一个声音的尺子」。两张面都进了 S6 链，
但 **959 腿冒烟套件里一条腿都没有它们**（r2827 轮报告的「未验证」第 4 条）。于是「两条遍历不一致」或
「见证面与生产者同 bar 对不上」这两类红，只能靠谁记得去看——链会付钱，套件不会报。

**本轮做了什么**

1. `smoke_test.py` 新增两腿（插在 `etf_book_capital_yield` 腿之后，同一组签名链腿族）：
   - `the ceiling gets a second ruler that never reads the first one` →
     `python scripts/etf_book_ceiling_independent_ruler.py check`
   - `the witness counts the independent voices behind one money field` →
     `python scripts/etf_book_money_face_witness.py check`
2. 见证面本身在手时是 **STALE**（6 张输入面在它之后写过，`newest=etf_book_leverage_budget.json`，rc2）——
   按它自己的写手重出一遍：`run` rc0 → `check` **`CHECK OK verdict=SAME_BAR_MONEY_FIELDS_AGREE
   rows=11 divergences=0 witnessed=5 sole=6`**。
   **但重出之后 `git diff` 为零**：这张面没有 `generated` 字段，读数是确定性的，重写出来的字节与 HEAD 一模一样。
   所以刚才那条 STALE 是**钟**（输入的 mtime 比面新），不是**读数**（面里的数字一个都没变）。
   要修的不是这张面，是它的判据：staleness 应按输入内容指纹比（r2522/r1934 族），而不是 mtime。
3. 依赖序三腿链批（生产者 → 新尺子 → 见证面）一次跑完，rc 全 0，落链记录
   `results/_r2828bmc_s6_chain.only-etf_book_ceiling_independent_ruler-etf+3-48a2909d.json`。

**证据（逐条可复跑）**

| 腿 | 命令 | rc | 读数 |
|---|---|---|---|
| 上限第二把尺子 | `scripts/etf_book_ceiling_independent_ruler.py check` | 0 | `CHECK OK: ceiling 13,881,650 (binding 159758 on 2026-08-17) invested 5,582,325 paths will agree (diff 0.0) n_hold 5 bar 2026-12-11` |
| 问题单薄日普查 | `scripts/etf_book_thin_day_census.py check` | 0 | `CHECK OK (MATCH)` |
| 钱字段见证面 | `scripts/etf_book_money_face_witness.py check` | 0 | `CHECK OK ... rows=11 divergences=0 witnessed=5 sole=6` |

`python -m py_compile smoke_test.py` rc0。两条新腿的命令与套件里注册的命令逐字相同（同一条 check，不是另写一条）。

**这一轮之后，同一张钱字段有四个嘴**：`strict_ceiling_cny` 在
`capital_confirmation / ceiling_independent_ruler / order_capacity_gate / thin_day_census` 四张面上都是
**13,881,650**（gap 0）；`invested_notional_cap_cny` 两嘴 **5,582,325**；而 `k_allow` 仍是 **sole**
（只有 `capital_confirmation` 一个声音）——这是下一轮可接的活，不是本轮已修的事。

**未验证（如实）**

- 全量冒烟没有在本轮窗口内跑完：09:5x 起的一张 961 腿分离冒烟（`results/_smoke_r2828.out.txt`）在轮收口时仍在跑。
  下轮按 `smoke_reuse_probe` 采信它的结果；本轮只证明「两条腿各自跑绿 + 套件文件可编译」。
- 腿数从 959 变 961 是本轮的两条新增；总数以套件自己跑完时的计数为准，本文不替它数。
- 没有把 `k_allow` 的第二条独立路径做出来（r2827 的下半句里程碑仍未完成）。
- 见证面的 staleness 判据仍按 mtime；本轮只证明了「重出=零字节差」，没有动判据代码。
