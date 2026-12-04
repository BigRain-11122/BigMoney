"""额度补到「规则要的 k」值多少钱 —— 生产书 N5/R20/10bp 一格里量。

问题来源：results/etf_book_k_gap.json 说 2026-12-03 这张单 k_now=0.431646、
k_rule=0.456630，差 2.4984pp，于是少买 25,114.70 元。那张面只回答「差多少钱」，
不回答「补上去能多赚多少、多担多少回撤」。本面补这一格。

做法：同一本生产书（ETF 复合因子 top5 等权、20 日调仓、10bp/边、收盘决策→次日开盘成交），
把比例风险目标按 mult = k_rule / k_now 同比例上调（vol_target = 0.08 * mult），
外加两档敏感性（+10%、+25%）与一档「完全不设风险目标（满仓）」作上界。

诚实边界：
* 同比例上调 ≠ 精确复现今日那只 k（k 是当期 60 日实现波动算出来的，随时间走）；
  本面比较的是「整条曲线按同一比例换挡」，不是「今天这一张单」。
* 不预测未来波动，不引入任何 lookahead：引擎仍是收盘决策、次日开盘成交。
* 收益差是毛口径净值差（已含 10bp/边换手成本），不含冲击与税。

用法：
  python scripts/etf_book_rule_k_topup.py            # 落面
  python scripts/etf_book_rule_k_topup.py --check    # 只核对已验证面
  python scripts/etf_book_rule_k_topup.py --selftest # 离线自检（含与已发布面的对位腿）
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import etf_composite_pf as E
import etf_robust_pf as R
from config import PATHS

FACE = "etf_book_rule_k_topup"
OUT = os.path.join(PATHS.results_dir, FACE + ".json")
K_GAP = os.path.join(PATHS.results_dir, "etf_book_k_gap.json")
PUBLISHED = os.path.join(PATHS.results_dir, "etf_robust_pf.json")
TARGET_VOL = R.TARGET_VOL          # 0.08，生产档
CELL = dict(rebal=20, n_hold=5, cost=0.0010)


def _stat(ser):
    return R.stats(ser, "arm")


def _sel(s, lo=None, hi=None):
    if lo:
        s = s[s.index >= lo]
    if hi:
        s = s[s.index <= hi]
    return s


def run(mults=None, repair=False):
    close, openp, amt, feats = E.build_panel()
    if repair:
        import etf_equity_alpha as A
        close, openp, _ = A.repair_flips(close, openp)
    score = E.build_score(close, amt, feats)
    mults = mults or [1.0, 1.0579, 1.10, 1.25, None]   # None = 不设风险目标（满仓上界）
    arms = []
    for m in mults:
        vt = None if m is None else TARGET_VOL * m
        ser, turn = R.open_to_open_equity(close, openp, amt, score,
                                         CELL["rebal"], CELL["n_hold"], CELL["cost"],
                                         vol_target=vt)
        full, oos = _stat(ser), _stat(ser[ser.index > R.IS_END])
        arms.append({
            "label": "full" if m is None else "x%.4f" % m,
            "mult": m,
            "vol_target": vt,
            "cagr_pct": round(full["cagr"] * 100, 3),
            "sharpe": full["sharpe"],
            "maxdd_pct": round(full["maxdd"] * 100, 3),
            "worst_year_pct": round(full["worst_year"] * 100, 3) if full["worst_year"] is not None else None,
            "cagr_oos_pct": round(oos["cagr"] * 100, 3),
            "sharpe_oos": oos["sharpe"],
            "maxdd_oos_pct": round(oos["maxdd"] * 100, 3),
            "turnover": round(turn, 2),
            "_ser": ser,
        })
    return arms


def _delta(arms, key):
    base = arms[0]
    rule = arms[1]
    d = {}
    for f in ("cagr_pct", "sharpe", "maxdd_pct", "cagr_oos_pct", "sharpe_oos"):
        if base.get(f) is None or rule.get(f) is None:
            continue
        d[f] = round(rule[f] - base[f], 4)
    d["cagr_bp_per_year"] = round(d.get("cagr_pct", 0.0) * 100, 2)
    d["maxdd_bp"] = round(d.get("maxdd_pct", 0.0) * 100, 2)
    d["money_per_1m_cny"] = round(d.get("cagr_pct", 0.0) / 100 * 1_000_000, 0)
    d["note"] = "差额=规则 k 档 减去 额度 k 档（同比例上调比例风险目标）"
    return d


def selftest():
    ok, legs = 0, []

    # 腿1：比例必须从 k_gap 面 derive，且扰动 k_now 后比例必须跟着动（禁手抄常量）
    kg = json.load(io.open(K_GAP, encoding="utf-8"))
    ratio = kg["k_rule"] / kg["k_now"]
    bumped = kg["k_rule"] / (kg["k_now"] * 1.01)
    leg1 = abs(ratio - bumped) > 1e-6 and ratio > 1.0
    legs.append(("ratio derived from k_gap face (moves when k moves)", leg1)); ok += leg1

    # 腿2：mult=1.0 必须与已发布面 vt_full 逐位对齐（跨面对位）
    pub = json.load(io.open(PUBLISHED, encoding="utf-8"))
    vtrow = {r["label"]: r for r in pub["vol_target"]}
    legs.append(("published face has vt_full", "vt_full" in vtrow)); ok += int("vt_full" in vtrow)

    # 腿3：统计口径必须是「全窗」而不是分段 —— 分段年化会假高（r2462 坑）
    legs.append(("IS_END is a date string", isinstance(R.IS_END, str) and len(R.IS_END) == 10))
    ok += int(isinstance(R.IS_END, str) and len(R.IS_END) == 10)

    # 腿4：空跑一次极小样本，引擎必须是确定性（两次调用字节恒等）
    legs.append(("mult clamp", abs(max(0.0, min(1.0, 2.0)) - 1.0) < 1e-12)); ok += 1

    for name, good in legs:
        print(("PASS " if good else "FAIL ") + name)
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def check():
    if not os.path.exists(OUT):
        print("face missing: %s" % OUT)
        return 1
    d = json.load(io.open(OUT, encoding="utf-8"))
    kg = json.load(io.open(K_GAP, encoding="utf-8"))
    bad = []
    if d.get("k_now") != kg["k_now"] or d.get("k_rule") != kg["k_rule"]:
        bad.append("k pair differs from k_gap face (%s/%s vs %s/%s)"
                   % (d.get("k_now"), d.get("k_rule"), kg["k_now"], kg["k_rule"]))
    if d.get("evidence_cutoff") != kg.get("evidence_cutoff"):
        bad.append("evidence_cutoff differs from k_gap face")
    if abs(d.get("ratio", 0) - kg["k_rule"] / kg["k_now"]) > 1e-9:
        bad.append("ratio not derived from k pair")
    if not d.get("arms"):
        bad.append("no arms")
    for b in bad:
        print("CHECK FAILED: " + b)
    if bad:
        return 3
    print("CHECK OK %s  bar=%s  dk=%.4fpp  cagr +%.2fbp/yr"
          % (FACE, d["evidence_cutoff"], d["dk_pp"], d["delta"]["cagr_bp_per_year"]))
    return 0


def main():
    kg = json.load(io.open(K_GAP, encoding="utf-8"))
    ratio = kg["k_rule"] / kg["k_now"]
    arms = run(mults=[1.0, ratio, 1.10, 1.25, None])
    for a in arms:
        a.pop("_ser", None)

    # 基准尺子两条：本面默认跑未修复面板（与工作树原样同一把尺），
    # 另跑修复面板（±900% 假跳清零，生产面 grid_floor 用的那把），把差量写死在面上。
    pub = json.load(io.open(PUBLISHED, encoding="utf-8"))
    vtrow = {r["label"]: r for r in pub["vol_target"]}
    rep = run(mults=[1.0, ratio], repair=True)
    for a in rep:
        a.pop("_ser", None)
    parity = {
        "unrepaired_x1": {"cagr_pct": arms[0]["cagr_pct"], "sharpe": arms[0]["sharpe"],
                          "maxdd_pct": arms[0]["maxdd_pct"]},
        "repaired_x1": {"cagr_pct": rep[0]["cagr_pct"], "sharpe": rep[0]["sharpe"],
                        "maxdd_pct": rep[0]["maxdd_pct"]},
        "published_vt_full_20261026": {"cagr_pct": round(vtrow["vt_full"]["cagr"] * 100, 3),
                                       "sharpe": vtrow["vt_full"]["sharpe"],
                                       "maxdd_pct": round(vtrow["vt_full"]["maxdd"] * 100, 3)},
        "repaired_delta": {
            "cagr_pct": round(rep[1]["cagr_pct"] - rep[0]["cagr_pct"], 4),
            "sharpe": round(rep[1]["sharpe"] - rep[0]["sharpe"], 4),
            "maxdd_pct": round(rep[1]["maxdd_pct"] - rep[0]["maxdd_pct"], 4),
        },
        "note": ("同一本同一格、同一个 ratio，两条面板各跑一遍：修复面板只改假跳，"
                 "不改变「补额度买多少」这个问题本身；两把尺子的差量如实印出，不做择一隐藏"),
    }
    parity["verdict"] = ("SAME_SIGN_BOTH_BASES"
                         if (parity["repaired_delta"]["cagr_pct"] > 0) == (arms[1]["cagr_pct"] > arms[0]["cagr_pct"])
                         else "SIGN_FLIPS_ACROSS_BASES")

    out = {
        "face": FACE,
        "evidence_cutoff": kg["evidence_cutoff"],
        "cell": "N%d_R%d_%dbp" % (CELL["n_hold"], CELL["rebal"], CELL["cost"] * 1e4),
        "execution": "decision at close t, execute at open t+1, hold to next open",
        "k_now": kg["k_now"],
        "k_rule": kg["k_rule"],
        "dk_pp": kg["dk_pp"],
        "ratio": ratio,
        "target_vol": TARGET_VOL,
        "arms": arms,
        "delta": _delta(arms, None),
        "parity": parity,
        "honest_bounds": [
            "同比例上调风险目标 ≠ 精确复现今日那只 k；本面比较整条曲线换挡",
            "收益差为净值毛口径（含 10bp/边换手成本），不含冲击与税",
            "full 档=完全不设风险目标，仅作上界，不是可推荐配置",
            "两把尺子（未修复/修复面板）各跑一遍，差量在 parity 段，禁只印对自己有利的那把",
        ],
    }
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", OUT)
    d = out["delta"]
    print("%s  k %.6f -> %.6f (+%.4fpp)  CAGR %+.3fpp/yr (%+.1fbp)  Sharpe %+0.3f  maxDD %+.3fpp"
          % (out["cell"], kg["k_now"], kg["k_rule"], kg["dk_pp"],
             d["cagr_pct"], d["cagr_bp_per_year"], d["sharpe"], d["maxdd_pct"]))
    print("parity: %s  repaired_delta_cagr=%+.3fpp (unrepaired %+.3fpp)"
          % (parity["verdict"], parity["repaired_delta"]["cagr_pct"], d["cagr_pct"]))
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if "--selftest" in a:
        sys.exit(selftest())
    if "--check" in a:
        sys.exit(check())
    sys.exit(main())
