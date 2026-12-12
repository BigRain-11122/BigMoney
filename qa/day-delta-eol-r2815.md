# 日页的指纹把「换行符」当成「页动过」· r2815 bm-c（2026-12-12 14:4x 窗）

> 正身：`scripts/etf_book_day_delta.py`（selftest 48/48，新增 L22/L22b/L22c/L22d）
> + `results/etf_book_day_delta.json` + `research/ETF_BOOK_DAY_DELTA.md`（面重定）
> + 提交 `6049a29b48`（补交 2814 漏交的日页三件）
> 前因：冒烟 r2814 唯一红腿 `product: etf_book_day_delta (published verdict still re-derives)`

## 一句话

这一轮把同一条红拆成**两个**缺陷：一个是**投递**（面上了链、它读的日页没上链），
另一个是**尺子**（把 CRLF/LF 当内容差）。只修第一个，冒烟在本机绿、在别人的 clone 上照样红。

## 缺陷一：面上了链，输入没上链（r1032「定向 add 漏带自有链面」第二实弹）

| 事实 | 数 |
|---|---|
| 12-11 日页 09:02 落盘版（HEAD 里那一份） | 808,860B |
| 12-11 日页 13:27 写手重写版（工作树，未提交） | 825,230B（+915 行：`asof 13:02`、`phase_dependent`、`instrument` 新节） |
| r2814 提交的 `results/etf_book_day_delta.json` | 记的 `inputs.today` = 825,230B / `8f48fc07…` |

即：面按**新**页定价，HEAD 里只有**旧**页。本机工作树两份都在，check 绿；换一台 clone，
面手里的 825,230B 那份页根本不存在 → 必红。修法=`git add` 日页三件（json/md/latest.json）
+ 提交 6049a29b48，使 HEAD 自洽（`git show HEAD:<page>` 字节恒等面的 `inputs.today`）。

## 缺陷二：换行符不是内容（r2815 尺子修正）

本机 `core.autocrlf=true`（`~/.gitconfig`），`git checkout-index` 实测：

```
today clone 863972 bytes crlf=38742 norm=825230
prev  clone 872706 bytes crlf=39175 norm=833531
```

同一张页，全新检出比面记的指纹多 38,742 字节——**没人编辑过它**，只是 smudge。
裸字节尺会把「克隆」读成「页动过」，于是链每轮付一次重算，红永远好不了。

修法（两处）：

1. `page_identity()` 同时记 `norm_bytes`／`norm_sha256`（CRLF→LF 归一后）。
2. `check_published()` 在裸字节不等时，接受两种「同一张页」：面自己记的 `norm_sha256`
   相等；**或**磁盘归一后的 sha 等于面记的 `sha256`（旧面只有裸 sha 也照样适用，不必重写）。

归一化不是放行门：`L22d` 钉死「CRLF 页上真改一个数仍然 STALE」。

## 实弹证据

| 判据 | 结果 |
|---|---|
| `--selftest` | 48/48 PASS（44 → 48，新增 4 腿） |
| `--check`（本机 LF 工作树） | `check OK: verdict=DATA_ADVANCED moved=11117 unexplained=0` rc0 |
| `--check`（全新检出 CRLF 副本） | `check OK … moved=11117 unexplained=0` rc0（修前必 STALE） |
| HEAD 页字节 vs 面指纹 | 825,230B / `8f48fc07cbe33dc0` 恒等 |
| 冒烟全链 | 本轮 detached 重跑（`results/_smoke_r2815.out.txt`），见轮报告 |

## 诚实边界

- `core.autocrlf=true` 是本机全局配置；他机若为 `false`/`input`，页一律 LF，本修复对它们
  是**零行为变化**（裸字节先比，仍相等）。
- 归一化只处理 `\r\n → \n`；单独的 `\r`（老 Mac 形态）不在射程内，本仓无此类页。
- 日页 12-12 尚未落盘，面按 (12-11, 12-10) 定价属预期；日页换代时本面仍按 `STALE` 叫重算。
