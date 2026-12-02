# 年度集中度这条线，量的是集中度还是量的是「这段起步弱」？

由 `scripts/etf_book_phase_statistic_shape.py` 生成（`check` 子命令会从同一份已发布行重算全部读数）。

**证据截断**: 2026-12-02 | **来源面**: `results/etf_book_phase_depth.json`（sha256 9c7f1f487cec…）| **样本**: 120 个相位 / 3 个起点组

## 这个问题为什么存在

供给地板一直红在同一句话上：所有候选都以 `UNADJUDICABLE_PHASE` 被拒，理由是「相位极差宽于到线的距离」。而 Y4 这条线本身是

```
top2_share = (最好的两个年度收益之和) / (全部年度收益之和)
```

分母是这本书在那一段相位里的**总收益**。总收益小，分母就小，同一个分子读出来就更「集中」。所以先要问：这条线到底在给相位排序，还是在给「这段赚得少」排序？

## 规则（跑之前冻结）

```json
{
 "inputs": "results/etf_book_phase_depth.json per-phase rows (its own 3 arms x 40 weekly starts, each row carrying top2_share and cagr_pct); no repricing in this face",
 "line": "candidate_year_gate.TOP2_SHARE_MAX, imported",
 "ratio_definition": "years_metrics.top2_share = sum(best two yearly net %) / sum(all yearly net %) -- the denominator is the book's own total return on that phase",
 "S1": "Spearman rho(top2_share, cagr_pct) over the 40 starts, permutation p by shuffling the cagr column (20000 shuffles, seed 20261202)",
 "S2": "phases with top2_share > 1.0 (only reachable when the year sum is small) reported with their own CAGR",
 "S3": "range and inter-quartile range of top2_share at depths 5/10/20/40; prefixes are nested, so range(d) is non-decreasing by construction while an IQR is not",
 "verdicts": {
  "Y4_TRACKS_WEAKNESS": "rho <= -0.60 and p < 0.01 on the adopted arm and the same sign on all arms",
  "Y4_SHAPE_NOT_ESTABLISHED": "the bar above is not met; the numbers that failed it are printed beside the verdict",
  "RANGE_GROWS_IQR_HOLDS": "range(40)/range(5) >= 2.0 on every arm and every arm's IQR ratio inside [0.5, 2.0]",
  "DISPERSION_INCONCLUSIVE": "the dispersion bar above is not met"
 },
 "frozen_before_read": true
}
```

## 读数

下面这个块由脚本渲染、由 `check` 逐字比对——手改一个数字即 rc3。

<!-- shape-face:begin -->
| arm | phases | Y4 pass | ratio median | ratio range | rho | perm p | range 5->40 | growth | IQR ratio |
|---|---|---|---|---|---|---|---|---|---|
| nobond_vt08_adopted | 40 | 5/40 | 0.7857 | 0.6091..1.7711 | -0.755 | 0.00005 | 0.1161 -> 1.162 | 10.009x | 1.291x |
| nobond_base | 40 | 8/40 | 0.8378 | 0.5615..1.9814 | -0.870 | 0.00005 | 0.2126 -> 1.4199 | 6.679x | 0.952x |
| nobond_vt08_floor_050 | 40 | 7/40 | 0.7909 | 0.5973..1.8409 | -0.786 | 0.00005 | 0.1703 -> 1.2436 | 7.302x | 0.969x |

verdict: Y4_TRACKS_WEAKNESS / RANGE_GROWS_IQR_HOLDS

| arm | ratio>1 phases | their CAGR median % | the rest % |
|---|---|---|---|
| nobond_vt08_adopted | 4 | 2.96 | 10.065 |
| nobond_base | 4 | 3.765 | 15.64 |
| nobond_vt08_floor_050 | 4 | 2.845 | 10.565 |

| start | top-2 share | phase CAGR % |
|---|---|---|
| 2020-01-01 | 0.7071 | 11.480 |
| 2020-01-08 | 0.7745 | 11.220 |
| 2020-01-15 | 0.7913 | 8.230 |
| 2020-01-22 | 0.8012 | 7.180 |
| 2020-01-29 | 0.8232 | 8.340 |
| 2020-02-05 | 0.8035 | 9.810 |
| 2020-02-12 | 0.6687 | 12.000 |
| 2020-02-19 | 0.9176 | 7.070 |
| 2020-02-26 | 0.7372 | 7.350 |
| 2020-03-04 | 0.8134 | 9.800 |
| 2020-03-11 | 0.6539 | 12.430 |
| 2020-03-18 | 0.9268 | 8.030 |
| 2020-03-25 | 0.7521 | 7.860 |
| 2020-04-01 | 0.7837 | 10.320 |
| 2020-04-08 | 0.7019 | 14.150 |
| 2020-04-15 | 0.6773 | 12.450 |
| 2020-04-22 | 1.3585 | 4.420 |
| 2020-04-29 | 0.8058 | 8.750 |
| 2020-05-06 | 0.6091 | 13.000 |
| 2020-05-13 | 0.7454 | 12.350 |
| 2020-05-20 | 0.8044 | 8.540 |
| 2020-05-27 | 0.7895 | 7.170 |
| 2020-06-03 | 0.6146 | 13.040 |
| 2020-06-10 | 0.7505 | 12.410 |
| 2020-06-17 | 0.8065 | 8.620 |
| 2020-06-24 | 0.7821 | 7.040 |
| 2020-07-01 | 0.8441 | 8.540 |
| 2020-07-08 | 0.7558 | 13.540 |
| 2020-07-15 | 0.7703 | 11.300 |
| 2020-07-22 | 1.5173 | 3.110 |
| 2020-07-29 | 0.9371 | 7.660 |
| 2020-08-05 | 0.7840 | 13.120 |
| 2020-08-12 | 0.7724 | 11.410 |
| 2020-08-19 | 1.5730 | 2.810 |
| 2020-08-26 | 0.9263 | 7.860 |
| 2020-09-02 | 0.7717 | 13.550 |
| 2020-09-09 | 0.7875 | 11.310 |
| 2020-09-16 | 1.7711 | 2.440 |
| 2020-09-23 | 0.9035 | 8.200 |
| 2020-09-30 | 0.7422 | 14.440 |
<!-- shape-face:end -->

## 判词

- **Y4_TRACKS_WEAKNESS**：on 40 phases the ratio ranks them by their own return: rho=-0.755 (permutation p=0.00005, all 3 arms negative)
- **RANGE_GROWS_IQR_HOLDS**：range multiplies 10.0x/6.7x/7.3x while the IQR stays 1.29x/0.95x/0.97x -- the widening is the statistic

## 一句话

nobond_vt08_adopted: over 40 weekly starts Y4 passes 5 of them; the ratio runs 0.6091..1.7711 around a median 0.7857, and it ranks phases by how little they earned (rho=-0.755, p=0.00005) -- so the phases refused as 'concentrated' are mostly the phases that earned least. The spread that makes the gate say UNADJUDICABLE_PHASE grows 10.0x from depth 5 to 40 (0.1161 -> 1.1620) while the IQR moves 1.29x, i.e. the widening is an extreme order statistic, not instability. Y4_TRACKS_WEAKNESS / RANGE_GROWS_IQR_HOLDS.

## 这条面不能说什么

- 它不改任何闸线，也不把任何臂送进或送出「可采纳」。它只说明 `UNADJUDICABLE_PHASE` 那句话在量的东西是什么。
- 它不证明这本书安全：比率与收益同向，意味着**赚得多的相位更不容易被这条线拒**，这本身就是这条线不该单独承载采纳决定的理由，而不是「书其实没问题」的证据。
- 分母该怎么换（例如只用已完成年度、或按正收益年度之和）是一个新的预注册问题，本面没有跑，也就没有回答。
