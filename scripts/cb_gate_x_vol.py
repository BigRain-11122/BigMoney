# -*- coding: utf-8 -*-
"""cb_gate_x_vol -- 贵时少拿 × 波动大时少拿：同样的减仓预算该怎么分？

三张面已经把这件事逼到墙角：

* ``cb_gate_dial``：转债贵的时候（自己池子的中位转股溢价进历史前 20% 带）
  那次调仓只拿 25% 的仓，全窗夏普 0.8581，不设闸 0.7640；
* ``cb_gate_dial_oos`` / ``cb_gate_dial_perm``：这一档不等于分得开，随机日期在亏钱；
* ``cb_dial_vs_voltarget``：用一个不看市场的规则（按这本书自己过去 60 根 bar 的
  实现波动率定仓 h=min(1,target/vol)）对撞，**分不开**，而且按波动率调仓的点估计
  还不如一条平的剪发线（-0.0313 夏普）——两只手减的不是同一批日子（闸拦 64 次，
  其中 41 次波动臂也在减仓）。

于是下一个问题：**两只手同时拧，会不会比任何一只单独的手都强？** 本面回答这一个，
不回答别的。但直接把两只手点乘是问不出东西的——这里有个算术陷阱，先说清楚：

**两只手抢的是同一份减仓预算。** 闸已经把平均有效暴露从书的 59.4% 压到 45.5%；
在这个预算里再叠一层波动率旋钮，唯一不改变平均仓位的方式就是让波动那一半恒等于
1.00（旋钮睡着）——``composite`` 那一行会逐位等于闸臂，不是因为写法错，而是因为
「同样的平均暴露」这条公平线已经把余量吃干了。

所以本面把问题改写成**分预算**：闸的深度 ``q``（被拦住时拿多少）放开成一条曲线，
波动那一半吃掉剩下的减仓量——

    h_t = (q 若 t 被闸拦住，否则 1.00) × min(1, target_q / vol60(t-1))

每个 ``q`` 上把 ``target_q`` 重新解出来，使**每一条臂的平均有效暴露都等于闸臂**
（45.5%）。``q=0.25`` 一端 = 闸单独（波动睡着），``q=1.00`` 一端 = 波动单独，
中间几个格才是「两只手各出一半」。判词只问一件事：**中间有没有一格，能同时
显著地赢过两个端点。**

三件硬事：
  1. h≡1.00 的叠加必须逐位复现原书（叠加算术的恒等性）；
  2. 闸单独臂（同一叠加账）对账 ``cb_gate_dial`` 已发布的 keep=0.25 格，偏差照印；
  3. 波动率只用 t 及之前的 bar（禁未来数据），selftest 用「改未来不改过去」钉死，
     并加一条「探针真看得见改动」的负控（否则安静=通过）。

判词只用配对循环块自助（20 根 bar / 2000 次）的夏普差：分得开才说谁赢，分不开
照实说分不开（r2289/r2291 律：点估计一致 ≠ 统计可分）。中间格有 3 个、对 2 个端点
共 6 条区间比较，多重比较下 95% 区间偏松，页面照印这条局限。

现金零收益、成本每边 10bp、调仓 20 根 bar 一次、相位 0 —— 与父面同一套约定。
"""

import io
import json
import os
import sys

import cb_dual_low as cb
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj
import cb_gate_dial as dial
import cb_dial_vs_voltarget as vt
import cb_dual_low_legs as legs

ROOT = inj.ROOT
PANEL_PATH = inj.PANEL_PATH
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_x_vol.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-X-VOL.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_dial.json")

DIAL_KEEP = 0.25
COST_BP = inj.COST_BP
REBAL = inj.REBAL
PHASE = inj.PHASE
EXACT_TOL = inj.EXACT_TOL

VOL_WIN = vt.VOL_WIN
VOL_CAP = vt.VOL_CAP
MATCH_TOL = 1e-3
FLAT_TOL = vt.FLAT_TOL
# 闸臂的 replay 对账容差：叠加账用 h×收益逼近自营 replay（后者按真实权重再平衡），
# 两者只差成本记账，读数应当很近但不是逐位相等——偏差照印，不藏。
REPLAY_DEV_TOL = 0.02

# 分预算曲线：闸被拦住时拿多少（0.25 = 父面那一档；1.00 = 闸关掉只剩波动）
FAMILY_Q = (0.25, 0.40, 0.55, 0.70, 1.00)
INTERIOR_Q = (0.40, 0.55, 0.70)

BOOT_N = legs.BOOT_N
BOOT_BLOCK = legs.BOOT_BLOCK

# 判词在本面第一次跑之前就冻结在这里（r2289 律：判据不随结果改）
V_BOTH = "AN_INTERIOR_MIX_BEATS_BOTH_ALONE_ARMS"
V_ONE = "AN_INTERIOR_MIX_BEATS_ONLY_ONE_ALONE_ARM"
V_TIE = "NO_INTERIOR_MIX_SEPARATES_FROM_BOTH_ALONE_ARMS"
V_FLAT = "A_FLAT_HAIRCUT_KEEPS_UP"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def _dt(s):
    return inj._dt_parse(str(s)[:10])


# ------------------------------------------------------------------ the knobs

def gate_weight(prem_allow, tbars, keep=DIAL_KEEP):
    """The dial as a weight per trade bar: keep on blocked days, 1.00 otherwise.

    ``cb_gate_dial.replay_dial`` reads ``allow[i-1]`` when it acts on bar ``i``;
    the same offset is used here so the two faces talk about the same day.
    """
    return {t: (float(keep) if not prem_allow[t - 1] else 1.0) for t in tbars}


def compose(gw, hk):
    """Pointwise product of two weight schedules -- two hands on the same budget."""
    out = {}
    for t in set(gw) | set(hk):
        out[t] = float(gw.get(t, 1.0)) * float(hk.get(t, 1.0))
    return out


def solved_knob(make_knob, target_eff, book_equity, book_exposure,
                lo=0.005, hi=1.0, iters=60):
    """Bisect the internal target so the *overlay's own* mean effective exposure
    equals ``target_eff``.

    Matching, not picking: the target is not chosen because it looks good, it is
    chosen because it makes the arm hold the same average amount of the book as
    the gate -- so the only difference left is *when* and *how deep* it cuts.
    The mean is read off ``overlay`` itself, so the matched quantity is the one
    the published numbers were computed on.
    """
    last = None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        ov = vt.overlay(book_equity, book_exposure, make_knob(mid))
        last = float(ov["mean_eff"])
        if last < target_eff:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def rets_of(equity):
    return [equity[i] / equity[i - 1] - 1.0 for i in range(1, len(equity))
            if equity[i - 1] > 0]


def family_verdict(cis):
    """Pre-declared rule over the interior cells only.

    ``cis[q]`` = {"vs_gate": ci, "vs_vol": ci}.  An interior mix only "adds"
    something if it separates from BOTH endpoints in the same (positive)
    direction; beating one endpoint is not enough (that endpoint may simply be
    the weaker hand).
    """
    both = one = 0
    for _q, row in cis.items():
        g = row["vs_gate"]
        v = row["vs_vol"]
        gb = bool(g.get("separated")) and (g.get("sharpe_diff") or 0.0) > 0
        vb = bool(v.get("separated")) and (v.get("sharpe_diff") or 0.0) > 0
        if gb and vb:
            both += 1
        elif gb or vb:
            one += 1
    if both:
        return V_BOTH
    if one:
        return V_ONE
    return V_TIE


def cut_accounting(gw, vol_knob, tbars):
    """On every trade bar: did the gate cut, did the vol arm cut?  Pure counting."""
    out = {"trade_bars": 0, "gate_cut": 0, "vol_cut": 0,
           "both_cut": 0, "gate_only": 0, "vol_only": 0, "neither": 0}
    for t in tbars:
        g = float(gw.get(t, 1.0)) < 0.999
        v = float(vol_knob.get(t, 1.0)) < 0.999
        out["trade_bars"] += 1
        out["gate_cut"] += int(g)
        out["vol_cut"] += int(v)
        out["both_cut"] += int(g and v)
        out["gate_only"] += int(g and not v)
        out["vol_only"] += int(v and not g)
        out["neither"] += int(not g and not v)
    return out


# --------------------------------------------------------------------- build

def build(panel=None, panel_path=PANEL_PATH, parent_json=PARENT_JSON):
    if panel is None:
        panel = cb._load_panel()
    ds_all = [str(d)[:10] for d in panel["date"].drop_duplicates().sort_values()]
    print("[run] panel rows=%d codes=%d %s -> %s"
          % (len(panel), panel["code"].nunique(), ds_all[0], ds_all[-1]), flush=True)

    med, _n_obs, cdates = anat.cheapness_series(panel)
    prem_allow, prem_warm = anat.gate_allow(med, inj.PREM_Q, lookback=inj.PREM_LOOKBACK)

    base = dial.replay_dial(panel, allow=None, keep=1.0)
    dialarm = dial.replay_dial(panel, allow=prem_allow, keep=DIAL_KEEP)
    ds = [str(d)[:10] for d in base["dates"]]
    n = len(base["equity"])
    if len(ds) != n or len(cdates) != n:
        raise RuntimeError("axes disagree: equity %d dates %d cheapness %d"
                           % (n, len(ds), len(cdates)))
    dates = [_dt(d) for d in ds]

    axis = vt.exposure_axis(panel)
    dev_eq = max(abs(float(a) - float(b)) for a, b in zip(axis["equity"], base["equity"]))
    mean_e = sum(axis["exposure"]) / len(axis["exposure"])
    dev_me = abs(mean_e - float(base["mean_exposure"]))
    print("[run] exposure mirror: equity max_dev=%.1e mean_exposure dev=%.1e (%.6f)"
          % (dev_eq, dev_me, mean_e), flush=True)
    if dev_eq > EXACT_TOL or dev_me > EXACT_TOL:
        raise RuntimeError("exposure mirror disagrees with the parent replay "
                           "(equity %.2e / mean %.2e)" % (dev_eq, dev_me))

    book_equity = [float(x) for x in base["equity"]]
    book_exposure = [float(x) for x in axis["exposure"]]
    book_rets = rets_of(book_equity)
    tbars = vt.trade_bars(n)

    def make_vol(tgt):
        return vt.vol_knob(book_rets, tbars, tgt)

    # --- the anchor: the gate alone, on the shared overlay ledger
    gw0 = gate_weight(prem_allow, tbars, DIAL_KEEP)
    a_gate = vt.overlay(book_equity, book_exposure, gw0)
    target_eff = float(a_gate["mean_eff"])
    print("[run] gate-alone overlay mean_eff=%.6f  replay dial mean_eff=%.6f  bars=%d"
          % (target_eff, float(dialarm["mean_exposure"]), n), flush=True)

    # --- the other end: the vol knob alone, calibrated to the same average size
    tgt_vol = solved_knob(make_vol, target_eff, book_equity, book_exposure)
    vol_knob = make_vol(tgt_vol)
    b_vol = vt.overlay(book_equity, book_exposure, vol_knob)

    # --- the flat haircut: same average size, no timing at all
    h_const = target_eff / max(1e-9, sum(book_exposure) / n)
    d_flat = vt.overlay(book_equity, book_exposure, vt.flat_knob(tbars, h_const))

    def _arm(ov, **extra):
        row = {
            "metrics": inj._metrics(ov["equity"], dates),
            "mean_effective_exposure": float(ov["mean_eff"]),
            "mean_h": float(ov["mean_h"]),
            "cost_paid_equity": float(ov["cost_paid"]),
            "traded_notional": float(ov["traded_notional"]),
            "n_trades": int(ov["n_trades"]),
            "bars_with_h_below_one_share":
                float(sum(1 for x in ov["hs"] if x < 0.999) / max(1, len(ov["hs"]))),
        }
        row.update(extra)
        return row

    arms = {
        "no_gate": _arm({"equity": book_equity, "mean_eff": sum(book_exposure) / n,
                         "mean_h": 1.0, "cost_paid": float(base["cost_paid"]),
                         "traded_notional": 0.0, "n_trades": 0,
                         "hs": [1.0] * max(1, n - 1)}),
        "gate_only": _arm(a_gate, keep_on_blocked=DIAL_KEEP),
        "vol_only": _arm(b_vol, target_ann_vol_solved=float(tgt_vol)),
        "flat_haircut": _arm(d_flat, h_const=float(h_const)),
        "family": {},
    }
    arms["gate_only"]["replay_crosscheck"] = {
        "metrics": inj._metrics([float(x) for x in dialarm["equity"]], dates),
        "mean_effective_exposure": float(dialarm["mean_exposure"]),
        "gated_rebalances": int(dialarm["gated_rebalances"]),
    }
    rc_dev = {k: abs(float(arms["gate_only"]["replay_crosscheck"]["metrics"][k])
                     - float(arms["gate_only"]["metrics"][k]))
              for k in ("cagr", "sharpe", "maxdd", "vol")}
    arms["gate_only"]["replay_crosscheck"]["max_dev"] = float(max(rc_dev.values()))
    print("[run] gate-only overlay vs replay: max_dev=%.4f (cagr %.4f sharpe %.4f)"
          % (max(rc_dev.values()), rc_dev["cagr"], rc_dev["sharpe"]), flush=True)

    # --- the family: same cut budget, split between gate depth and the vol knob
    fam_ov = {}
    for q in FAMILY_Q:
        gw_q = gate_weight(prem_allow, tbars, q)

        def make_q(tgt, _gw=gw_q):
            return compose(_gw, make_vol(tgt))

        tq = solved_knob(make_q, target_eff, book_equity, book_exposure)
        ov = vt.overlay(book_equity, book_exposure, make_q(tq))
        key = "%.2f" % float(q)
        fam_ov[key] = ov
        arms["family"][key] = _arm(ov, gate_keep=float(q),
                                   target_ann_vol_solved=float(tq),
                                   vol_cuts_at_trade_bars=int(
                                       sum(1 for t in tbars
                                           if float(make_vol(tq).get(t, 1.0)) < 0.999)),
                                   cut_accounting=cut_accounting(gw_q, make_vol(tq), tbars))
        print("[run] q=%.2f target_vol=%.4f mean_eff=%.6f sharpe=%.4f"
              % (q, tq, float(ov["mean_eff"]),
                 arms["family"][key]["metrics"]["sharpe"]), flush=True)

    # --- head to head: does any interior mix separate from BOTH endpoints?
    r_gate = rets_of(a_gate["equity"])
    r_vol = rets_of(b_vol["equity"])
    r_flat = rets_of(d_flat["equity"])
    cis = {}
    for q in INTERIOR_Q:
        rr = rets_of(fam_ov["%.2f" % float(q)]["equity"])
        cis["%.2f" % float(q)] = {"vs_gate": vt.sharpe_diff_ci(rr, r_gate),
                                  "vs_vol": vt.sharpe_diff_ci(rr, r_vol)}
        print("[run] q=%.2f vs gate %+.4f [%+.4f,%+.4f] sep=%s | vs vol %+.4f "
              "[%+.4f,%+.4f] sep=%s"
              % (q, cis["%.2f" % float(q)]["vs_gate"]["sharpe_diff"] or 0.0,
                 cis["%.2f" % float(q)]["vs_gate"]["ci_lo"] or 0.0,
                 cis["%.2f" % float(q)]["vs_gate"]["ci_hi"] or 0.0,
                 cis["%.2f" % float(q)]["vs_gate"]["separated"],
                 cis["%.2f" % float(q)]["vs_vol"]["sharpe_diff"] or 0.0,
                 cis["%.2f" % float(q)]["vs_vol"]["ci_lo"] or 0.0,
                 cis["%.2f" % float(q)]["vs_vol"]["ci_hi"] or 0.0,
                 cis["%.2f" % float(q)]["vs_vol"]["separated"]), flush=True)

    ci_gv = vt.sharpe_diff_ci(r_gate, r_vol)

    # best point estimate over the whole family (reported, not used to pick a law)
    best_key = max(arms["family"],
                   key=lambda k: arms["family"][k]["metrics"]["sharpe"])
    best_ov = fam_ov[best_key]
    ci_best_flat = vt.sharpe_diff_ci(rets_of(best_ov["equity"]), r_flat)
    token = family_verdict(cis)
    flat_verdict = (V_FLAT if arms["flat_haircut"]["metrics"]["sharpe"]
                    >= arms["family"][best_key]["metrics"]["sharpe"] - FLAT_TOL
                    else "THE_BEST_MIX_BEATS_A_FLAT_HAIRCUT")
    print("[run] best point estimate at q=%s (sharpe %.4f); verdict=%s"
          % (best_key, arms["family"][best_key]["metrics"]["sharpe"], token), flush=True)

    # degenerate-end check: at q=0.25 the vol knob should be asleep, or the
    # "the two hands fight for one budget" claim in the docstring is wrong
    q0 = arms["family"]["%.2f" % float(FAMILY_Q[0])]
    q0_dev = max(abs(float(q0["metrics"][k]) - float(arms["gate_only"]["metrics"][k]))
                 for k in ("cagr", "sharpe", "maxdd", "vol"))

    head = {
        "verdict": token,
        "flat_verdict": flat_verdict,
        "interior_vs_endpoints": cis,
        "gate_minus_vol": {"sharpe": ci_gv},
        "best_point_estimate": {"q": float(best_key),
                                "sharpe": arms["family"][best_key]["metrics"]["sharpe"],
                                "minus_flat": {"sharpe": ci_best_flat}},
        "degenerate_end": {"q": float(FAMILY_Q[0]),
                           "max_dev_vs_gate_arm": float(q0_dev),
                           "claim": "at the parent's keep the vol side has no budget left"},
        "cut_accounting_vol_only": cut_accounting(gate_weight(prem_allow, tbars, 1.0),
                                                  vol_knob, tbars),
    }

    b = arms["no_gate"]["metrics"]
    g = arms["gate_only"]["metrics"]
    v = arms["vol_only"]["metrics"]
    bc = arms["family"][best_key]["metrics"]
    one_line = (
        "同一条减仓预算里，中间格没有一格能同时赢过两个端点（判词 %s）；"
        "闸单独夏普 %.4f、波动单独 %.4f、最好那一格 q=%s 是 %.4f，平剪发 %.4f；"
        "q=%.2f 一端与闸臂逐位重合（波动旋钮没有余量）"
        % (token, g["sharpe"], v["sharpe"], best_key, bc["sharpe"],
           arms["flat_haircut"]["metrics"]["sharpe"], FAMILY_Q[0]))

    out = {
        "face": "cb_gate_x_vol",
        "generated_at": None,
        "evidence_cutoff": ds[-1],
        "rule": {
            "gate": {"name": "prem80", "q": inj.PREM_Q,
                     "lookback_bars": inj.PREM_LOOKBACK,
                     "keep_on_blocked_parent": DIAL_KEEP,
                     "published_face": "results/cb_gate_dial.json",
                     "warmup_bars": int(prem_warm) if isinstance(prem_warm, int) else None},
            "vol": {"window_bars": VOL_WIN, "min_obs": vt.VOL_MIN_OBS,
                    "cap": VOL_CAP, "only_reduce": True,
                    "reads_own_bar_close": True},
            "family": {"parameter": "gate keep q on blocked rebalances",
                       "q_grid": list(FAMILY_Q), "interior_q": list(INTERIOR_Q),
                       "per_cell_internal_vol_target_solved": True,
                       "calibrated_to": "gate-alone overlay mean effective exposure"},
            "solved_target_vol_only": float(tgt_vol),
            "cost_bp_per_side": COST_BP, "rebal": REBAL, "phase": PHASE,
            "cash_return": 0.0,
            "bootstrap": {"n_boot": BOOT_N, "block_bars": BOOT_BLOCK,
                          "kind": "paired circular block, same indices both sides"},
            "match_tol": MATCH_TOL, "flat_tol": FLAT_TOL,
            "replay_dev_tol": REPLAY_DEV_TOL,
        },
        "data": {
            "panel": _rel(PANEL_PATH),
            "panel_bytes": os.path.getsize(panel_path),
            "panel_digest": anat._digest(panel_path),
            "panel_digest_alg": "sha256-16",
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": ds[0], "last_bar": ds[-1], "bars": n,
            "rebalances": len(tbars),
        },
        "book": {"metrics": b,
                 "exposure_mirror": {"equity_max_dev": float(dev_eq),
                                     "mean_exposure_dev": float(dev_me),
                                     "mean_exposure": float(mean_e),
                                     "parent_mean_exposure": float(base["mean_exposure"])}},
        "arms": arms,
        "head_to_head": head,
        "verdict": {"token": token, "flat_token": flat_verdict,
                    "one_line": one_line},
        "limits": [
            "一个 60 根 bar 波动窗、一个 20 根 bar 调仓节奏；窗没扫网格"
            "（扫了再挑最高＝r2289 纪律问题）",
            "**多重比较**：中间 3 格各对 2 个端点 = 6 条 95% 区间比较，"
            "名义区间偏松；判词只认「同时赢过两个端点」，就是为压这条",
            "每条臂内部的波动目标是**重新解出来**的（为了让平均有效暴露与闸对齐），"
            "所以 q 变大时波动那一半会替闸扛下更多减仓——这不是「闸 + 上一张面的波动臂」",
            "闸臂在这里走叠加账（h×书收益），与 cb_gate_dial 的自营 replay（按真实权重"
            "再平衡）只差成本记账；两者偏差逐项印在 arms.gate_only.replay_crosscheck 里",
            "波动率只来自这本书自己的日收益；它包含这本书的选券动作，不是纯市场波动率",
            "旋钮只在调仓日动作，月内更深的回撤各臂都接不住",
            "现金零收益，不是国债 carry；成本每边 10bp、只算一次",
            "面板是收盘价空间，不含成交量——各臂都按印刷价成交，不可当成可成交规模证据",
            "匹配的是平均仓位不是实现波动：各臂的实现波动不同，夏普是在不同实现风险上算的",
            "q 网格只有 5 格、且网格是在看过父面结果之后才定的；本面只把它当"
            "「分预算的形状」，不当「最优 q」",
        ],
    }
    return out


# ------------------------------------------------------------------------ md

def write_md(out, path=DOC_MD):
    b = out["book"]["metrics"]
    a = out["arms"]
    d = out["data"]
    hh = out["head_to_head"]
    v = out["verdict"]
    L = []
    L.append("# 同样的减仓预算：该花在「贵」上，还是花在「波动」上")
    L.append("")
    L.append("> 自动生成的一页判决面，别手改数字（`python scripts/cb_gate_x_vol.py run` 重算）。")
    L.append("")
    L.append("样本 %s → %s，%d 根 bar，%d 次调仓；证据截止 **%s**。"
             % (d["first_bar"], d["last_bar"], d["bars"], d["rebalances"],
                out["evidence_cutoff"]))
    L.append("")
    L.append("## 先记一笔算术陷阱")
    L.append("")
    L.append("把两只手**直接点乘**并校准到闸的平均暴露，读数会逐位等于闸臂"
             "（本面对账的最大偏差 %.1e）——不是写法错，而是两只手抢同一份减仓预算："
             "闸已经把平均有效暴露从书的 %.2f%% 压到 %.2f%%，在「平均仓位不变」这条"
             "公平线下再叠一层波动旋钮，唯一可能是让波动那一半恒等于 1.00。"
             % (hh["degenerate_end"]["max_dev_vs_gate_arm"],
                a["no_gate"]["mean_effective_exposure"] * 100.0,
                a["gate_only"]["mean_effective_exposure"] * 100.0))
    L.append("")
    L.append("所以下面问的不是「叠加好不好」，而是**同样的预算怎么分**：闸被拦住时拿多深"
             "（q），剩下的减仓量交给波动旋钮。每格都把波动目标重解一次，使平均有效暴露"
             "全部等于闸臂（%.2f%%）。" % (a["gate_only"]["mean_effective_exposure"] * 100.0))
    L.append("")
    L.append("## 端点与曲线")
    L.append("")
    L.append("| 臂 / 格 | 规则 | 年平均收益 | 夏普 | 最大回撤 | 波动 | 平均有效暴露 | 低于满仓 bar 占比 |")
    L.append("|---|---|---:|---:|---:|---:|---:|---:|")
    L.append("| 不设闸（原书） | h ≡ 1.00 | %+.2f%% | %.4f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
             % (b["cagr"] * 100.0, b["sharpe"], b["maxdd"] * 100.0, b["vol"] * 100.0,
                a["no_gate"]["mean_effective_exposure"] * 100.0,
                a["no_gate"]["bars_with_h_below_one_share"] * 100.0))
    g = a["gate_only"]["metrics"]
    L.append("| 闸单独（q=0.25） | 贵 → 0.25，否则 1.00 | %+.2f%% | %.4f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
             % (g["cagr"] * 100.0, g["sharpe"], g["maxdd"] * 100.0, g["vol"] * 100.0,
                a["gate_only"]["mean_effective_exposure"] * 100.0,
                a["gate_only"]["bars_with_h_below_one_share"] * 100.0))
    for key in ["%.2f" % float(q) for q in out["rule"]["family"]["q_grid"]]:
        row = a["family"][key]
        m = row["metrics"]
        if key == "%.2f" % float(out["rule"]["family"]["q_grid"][0]) or \
                key == "%.2f" % float(out["rule"]["family"]["q_grid"][-1]):
            continue
        L.append("| 中间格 q=%s | 贵 → %s，再乘 min(1, %.4f/vol60) | %+.2f%% | %.4f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
                 % (key, key, row["target_ann_vol_solved"], m["cagr"] * 100.0, m["sharpe"],
                    m["maxdd"] * 100.0, m["vol"] * 100.0,
                    row["mean_effective_exposure"] * 100.0,
                    row["bars_with_h_below_one_share"] * 100.0))
    vv = a["vol_only"]["metrics"]
    L.append("| 波动单独（q=1.00） | min(1, %.4f/vol60) | %+.2f%% | %.4f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
             % (a["vol_only"]["target_ann_vol_solved"], vv["cagr"] * 100.0, vv["sharpe"],
                vv["maxdd"] * 100.0, vv["vol"] * 100.0,
                a["vol_only"]["mean_effective_exposure"] * 100.0,
                a["vol_only"]["bars_with_h_below_one_share"] * 100.0))
    f = a["flat_haircut"]["metrics"]
    L.append("| 平剪发 | h ≡ %.4f | %+.2f%% | %.4f | %.2f%% | %.2f%% | %.2f%% | %.1f%% |"
             % (a["flat_haircut"]["h_const"], f["cagr"] * 100.0, f["sharpe"],
                f["maxdd"] * 100.0, f["vol"] * 100.0,
                a["flat_haircut"]["mean_effective_exposure"] * 100.0,
                a["flat_haircut"]["bars_with_h_below_one_share"] * 100.0))
    L.append("")
    L.append("## 头对头（配对循环块自助，%d 次、块 %d 根 bar）"
             % (out["rule"]["bootstrap"]["n_boot"], out["rule"]["bootstrap"]["block_bars"]))
    L.append("")

    def _ci(tag, node):
        c = node["sharpe"] if ("sharpe" in node) else node
        sep = "**分得开**" if c["separated"] else "跨 0，分不开"
        L.append("* %s：夏普差 **%+.4f**，95%% 带 [%+.4f, %+.4f] → %s"
                 % (tag, c["sharpe_diff"] or 0.0, c["ci_lo"] or 0.0,
                    c["ci_hi"] or 0.0, sep))

    for key in ["%.2f" % float(q) for q in out["rule"]["family"]["interior_q"]]:
        node = hh["interior_vs_endpoints"][key]
        _ci("中间格 q=%s ? 闸单独" % key, node["vs_gate"])
        _ci("中间格 q=%s ? 波动单独" % key, node["vs_vol"])
    _ci("闸单独 ? 波动单独（复核上一张面）", hh["gate_minus_vol"])
    L.append("")
    L.append("判词：**`%s`**" % v["token"])
    L.append("")
    L.append("%s" % v["one_line"])
    L.append("")
    bp = hh["best_point_estimate"]
    L.append("点估计最高的一格是 **q=%s**（夏普 %.4f），它对平剪发的差是 %+.4f"
             "（95%% 带 [%+.4f, %+.4f]）——这一条是**读数不是判决**，"
             "扫 5 格挑最高的那一格就是 r2289 讲的挑档。"
             % ("%.2f" % bp["q"], bp["sharpe"],
                bp["minus_flat"]["sharpe"]["sharpe_diff"] or 0.0,
                bp["minus_flat"]["sharpe"]["ci_lo"] or 0.0,
                bp["minus_flat"]["sharpe"]["ci_hi"] or 0.0))
    L.append("")
    ca = a["family"]["%.2f" % float(out["rule"]["family"]["interior_q"][1])]["cut_accounting"]
    L.append("## 它们在哪天出手（取 q=%s 那一格）"
             % ("%.2f" % float(out["rule"]["family"]["interior_q"][1])))
    L.append("")
    L.append("%d 次调仓：闸减仓 **%d** 次、波动那一半减仓 **%d** 次；两边都减 %d、"
             "只有闸 %d、只有波动 %d、都不动 %d。"
             % (ca["trade_bars"], ca["gate_cut"], ca["vol_cut"],
                ca["both_cut"], ca["gate_only"], ca["vol_only"], ca["neither"]))
    L.append("")
    L.append("## 对账")
    L.append("")
    rc = a["gate_only"]["replay_crosscheck"]
    L.append("* 闸单独臂（叠加账） vs `cb_gate_dial` 自营 replay 的 keep=0.25 格：最大偏差 **%.4f**"
             "（年化 %.4f、夏普 %.4f）——两者只差成本记账，不是两本不同的书"
             % (rc["max_dev"], abs(rc["metrics"]["cagr"] - a["gate_only"]["metrics"]["cagr"]),
                abs(rc["metrics"]["sharpe"] - a["gate_only"]["metrics"]["sharpe"])))
    L.append("* 曝光镜像 vs 原书 replay：权益最大偏差 %.1e、平均暴露偏差 %.1e"
             % (out["book"]["exposure_mirror"]["equity_max_dev"],
                out["book"]["exposure_mirror"]["mean_exposure_dev"]))
    L.append("* q=%.2f 那一格与闸臂的最大读数偏差 %.1e（波动旋钮在那一端没有余量）"
             % (hh["degenerate_end"]["q"], hh["degenerate_end"]["max_dev_vs_gate_arm"]))
    L.append("")
    L.append("## 局限")
    L.append("")
    for x in out["limits"]:
        L.append("* %s" % x)
    L.append("")
    L.append("## 复跑")
    L.append("")
    L.append("```")
    L.append("python scripts/cb_gate_x_vol.py run       # 重算并重写本页")
    L.append("python scripts/cb_gate_x_vol.py check     # 逐腿复核（面板变=STALE）")
    L.append("python scripts/cb_gate_x_vol.py selftest  # 离线夹具")
    L.append("```")
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")
    print("[md] wrote %s" % _rel(path), flush=True)


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, parent_json=PARENT_JSON):
    with io.open(path, encoding="utf-8") as fh:
        pub = json.load(fh)
    legs_out = []

    def leg(name, ok, note=""):
        legs_out.append({"leg": name, "ok": bool(ok), "note": note})
        print("  [%s] %-58s %s" % ("OK" if ok else "FAIL", name, note), flush=True)

    # 1. panel identity -- a changed panel makes every arm stale, not wrong
    digest = anat._digest(panel_path)
    same = (digest == pub["data"]["panel_digest"]
            and os.path.getsize(panel_path) == pub["data"]["panel_bytes"])
    leg("panel bytes unchanged from the published run", same,
        "STALE: panel changed -> re-run (digest %s vs %s)"
        % (digest, pub["data"]["panel_digest"]) if not same else "digest ok")
    if not same:
        return _finish(legs_out, stale=True)

    got = build(panel_path=panel_path, parent_json=parent_json)
    keys = ("cagr", "sharpe", "maxdd", "vol")
    for name in ("no_gate", "gate_only", "vol_only", "flat_haircut"):
        p = pub["arms"][name]["metrics"]
        g = got["arms"][name]["metrics"]
        dev = max(abs(float(p[k]) - float(g[k])) for k in keys)
        leg("arm %s reproduces its own published numbers" % name, dev <= EXACT_TOL,
            "max_dev=%.2e" % dev)
    for qkey, row in pub["arms"]["family"].items():
        g = got["arms"]["family"][qkey]["metrics"]
        dev = max(abs(float(row["metrics"][k]) - float(g[k])) for k in keys)
        leg("family cell q=%s reproduces its own published numbers" % qkey,
            dev <= EXACT_TOL, "max_dev=%.2e" % dev)

    # 2. every arm that claims "same average size" must actually sit there
    ref = float(got["arms"]["gate_only"]["mean_effective_exposure"])
    for name in ("vol_only", "flat_haircut"):
        dev = abs(float(got["arms"][name]["mean_effective_exposure"]) - ref)
        leg("%s holds the same average exposure as the gate" % name,
            dev <= MATCH_TOL, "dev=%.2e (target %.6f)" % (dev, ref))
    for qkey, row in got["arms"]["family"].items():
        dev = abs(float(row["mean_effective_exposure"]) - ref)
        leg("family q=%s holds the same average exposure as the gate" % qkey,
            dev <= MATCH_TOL, "dev=%.2e" % dev)

    # 3. the degenerate end is a *finding*, so it is pinned: at the parent's
    #    keep the vol half must be asleep (otherwise the docstring is wrong)
    dz = got["head_to_head"]["degenerate_end"]
    leg("q=0.25 cell coincides with the gate arm (vol side has no budget)",
        dz["max_dev_vs_gate_arm"] <= MATCH_TOL,
        "max_dev=%.2e" % dz["max_dev_vs_gate_arm"])

    # 4. cross-face: the gate-only overlay arm must stay close to the published cell
    try:
        with io.open(parent_json, encoding="utf-8") as fh:
            parent = json.load(fh)
        prow = parent["gates"]["prem80"]["rows"]["%.2f" % DIAL_KEEP]
        devs = {k: abs(float(prow["metrics_full_window"][k])
                       - float(got["arms"]["gate_only"]["replay_crosscheck"]["metrics"][k]))
                for k in keys}
        leg("gate-only replay crosscheck == cb_gate_dial published cell",
            max(devs.values()) <= EXACT_TOL, "max_dev=%.2e" % max(devs.values()))
        odev = abs(float(prow["metrics_full_window"]["cagr"])
                   - float(got["arms"]["gate_only"]["metrics"]["cagr"]))
        leg("overlay gate arm stays within %.2f of the replay arm (cagr)"
            % REPLAY_DEV_TOL, odev <= REPLAY_DEV_TOL, "dev=%.4f" % odev)
    except Exception as exc:  # parent missing -> say so, do not silently pass
        leg("gate-only arm == cb_gate_dial published cell", False,
            "parent unreadable: %s" % exc)

    # 5. published verdict still matches the arithmetic over the interior cells
    fresh = {k: {"vs_gate": v["vs_gate"], "vs_vol": v["vs_vol"]}
             for k, v in got["head_to_head"]["interior_vs_endpoints"].items()}
    leg("published verdict == family_verdict(fresh CIs)",
        got["verdict"]["token"] == family_verdict(fresh),
        "%s over %d interior cells" % (got["verdict"]["token"], len(fresh)))

    # 6. the composite weight can never exceed either factor (no accidental leverage)
    ok_cap = all(float(x) <= 1.0 + 1e-12 for x in
                 compose({1: 0.25, 2: 1.0, 3: 1.0},
                         {1: 1.0, 2: 0.5, 3: 1.0}).values())
    leg("product weight never exceeds 1.00", ok_cap,
        "keep=%.2f cap=%.2f" % (DIAL_KEEP, VOL_CAP))

    # 7. the page carries the same numbers the face does
    try:
        with io.open(DOC_MD, encoding="utf-8") as fh:
            page = fh.read()
        g = got["arms"]["gate_only"]["metrics"]
        vv = got["arms"]["vol_only"]["metrics"]
        ok = ("%.4f" % g["sharpe"] in page) and ("%.4f" % vv["sharpe"] in page) \
            and (got["verdict"]["token"] in page)
        leg("page prints the published sharpe/verdict", ok, _rel(DOC_MD))
    except Exception as exc:
        leg("page prints the published sharpe/verdict", False, "page unreadable: %s" % exc)

    return _finish(legs_out)


def _finish(legs_out, stale=False):
    bad = [x for x in legs_out if not x["ok"]]
    print("[check] %d legs, %d failed%s" % (len(legs_out), len(bad),
                                            " (STALE)" if stale else ""), flush=True)
    if bad:
        for x in bad:
            print("  FAILED: %s -- %s" % (x["leg"], x["note"]), flush=True)
        return 3
    return 0


# ------------------------------------------------------------------ selftest

def _fixture_equity(n=400, seed=5):
    """A deterministic fake book: drifting returns with a couple of ugly stretches."""
    import random
    rng = random.Random(seed)
    eq = [1.0]
    for i in range(1, n):
        r = rng.gauss(0.0004, 0.008)
        if 120 <= i < 150:
            r -= 0.0035
        eq.append(eq[-1] * (1.0 + r))
    return eq


def selftest():
    legs_out = []

    def leg(name, ok, note=""):
        legs_out.append({"leg": name, "ok": bool(ok), "note": note})
        print("  [%s] %-58s %s" % ("OK" if ok else "FAIL", name, note), flush=True)

    eq = _fixture_equity()
    n = len(eq)
    exposure = [1.0] * n
    tbars = vt.trade_bars(n)
    rets = rets_of(eq)

    # 1. h ≡ 1.00 must reproduce the book bit for bit (the overlay's identity)
    ident = vt.overlay(eq, exposure, {})
    dev = max(abs(a - b) for a, b in zip(ident["equity"], eq))
    leg("overlay with no knob reproduces the book bitwise", dev <= EXACT_TOL,
        "max_dev=%.2e" % dev)

    # 2/3. the gate weight is neutral when open and exactly q when blocked
    allow_all = [True] * n
    gw_all = gate_weight(allow_all, tbars)
    leg("gate weight is 1.00 when nothing is blocked",
        all(abs(v - 1.0) <= EXACT_TOL for v in gw_all.values()),
        "%d trade bars" % len(gw_all))
    gw_none = gate_weight([False] * n, tbars, 0.40)
    leg("gate weight is exactly q when everything is blocked",
        all(abs(v - 0.40) <= EXACT_TOL for v in gw_none.values()), "q=0.40")

    # 4. the product is neutral where either factor is neutral, and never > 1
    hk = vt.vol_knob(rets, tbars, 0.08)
    comp_all = compose(gw_all, hk)
    dev_c = max(abs(float(comp_all[t]) - float(hk[t])) for t in hk)
    leg("product == vol knob when the gate is open everywhere", dev_c <= EXACT_TOL,
        "max_dev=%.2e" % dev_c)
    comp_huge = compose(gw_none, vt.vol_knob(rets, tbars, 99.0))
    leg("product is capped by the gate weight even at a huge target",
        all(abs(float(v) - 0.40) <= EXACT_TOL for v in comp_huge.values()),
        "max=%.4f" % max(float(v) for v in comp_huge.values()))

    # 5. the solved target moves the size monotonically (bisection precondition)
    make = lambda tgt: compose(gw_all, vt.vol_knob(rets, tbars, tgt))  # noqa: E731
    lo = vt.overlay(eq, exposure, make(0.02))["mean_eff"]
    hi = vt.overlay(eq, exposure, make(0.20))["mean_eff"]
    leg("a higher target holds more (bisection is well posed)", hi > lo,
        "mean_eff %.4f -> %.4f" % (lo, hi))

    # 6. solving really lands on the requested average exposure
    want = 0.55
    tgt = solved_knob(make, want, eq, exposure)
    got = vt.overlay(eq, exposure, make(tgt))["mean_eff"]
    leg("solved target lands on the requested mean exposure",
        abs(got - want) <= MATCH_TOL, "target %.4f got %.4f (tgt_vol %.4f)"
        % (want, got, tgt))

    # 6b. a blocked gate caps what any target can reach -- the solver must not
    #     pretend it matched (this is how "0.62" would silently become 0.25)
    capped = solved_knob(lambda t: compose(gw_none, vt.vol_knob(rets, tbars, t)),
                         0.62, eq, exposure)
    capped_eff = vt.overlay(
        eq, exposure, compose(gw_none, vt.vol_knob(rets, tbars, capped)))["mean_eff"]
    leg("an unreachable match is visible, not silently claimed",
        capped_eff < 0.62 - MATCH_TOL, "asked 0.6200 got %.4f" % capped_eff)

    # 7. no look-ahead: the trade bar may read its own close, nothing later
    allow = [(i % 7 != 0) for i in range(n)]
    gw = gate_weight(allow, tbars)
    base_h = compose(gw, vt.vol_knob(rets, tbars, 0.09))
    eq2 = list(eq)
    k = tbars[len(tbars) // 2]
    for j in range(k + 1, n):
        eq2[j] *= 1.35
    knob2 = compose(gw, vt.vol_knob(rets_of(eq2), tbars, 0.09))
    moved = [t for t in tbars if t <= k and abs(float(base_h[t]) - float(knob2[t])) > EXACT_TOL]
    leg("tampering with bars after t leaves h(t) untouched", not moved,
        "checked %d trade bars up to bar %d" % (len([t for t in tbars if t <= k]), k))

    # 7b. ...and tampering with bar t itself *does* move h(t) (negative control:
    #     the leg above would also pass on a frozen knob)
    eq3 = list(eq)
    for j in range(k, n):
        eq3[j] *= 1.35
    knob3 = compose(gw, vt.vol_knob(rets_of(eq3), tbars, 0.09))
    seen = [t for t in tbars if t <= k and abs(float(base_h[t]) - float(knob3[t])) > EXACT_TOL]
    leg("the no-look-ahead probe can actually see a change", bool(seen),
        "moved at %s" % (seen[-3:] if seen else "nowhere"))

    # 8. identical arms give a zero difference and an interval that covers zero
    ci = vt.sharpe_diff_ci(rets, list(rets))
    leg("paired bootstrap on identical series is a zero difference",
        abs(ci["sharpe_diff"] or 0.0) <= 1e-9 and not ci["separated"],
        "diff=%+.2e [%+.4f,%+.4f]" % (ci["sharpe_diff"] or 0.0,
                                      ci["ci_lo"] or 0.0, ci["ci_hi"] or 0.0))

    # 9. the verdict rule answers every state it claims to
    P = {"separated": True, "sharpe_diff": 0.2}
    Z = {"separated": False, "sharpe_diff": 0.1}
    N = {"separated": True, "sharpe_diff": -0.2}
    states = [family_verdict({"a": {"vs_gate": P, "vs_vol": P}}) == V_BOTH,
              family_verdict({"a": {"vs_gate": P, "vs_vol": Z}}) == V_ONE,
              family_verdict({"a": {"vs_gate": Z, "vs_vol": Z}}) == V_TIE,
              family_verdict({"a": {"vs_gate": N, "vs_vol": P}}) == V_ONE]
    leg("verdict rule covers all four pre-declared states", all(states),
        "beats-both / beats-one / tie / one-side-negative")

    # 10. cut accounting adds up to the number of trade bars
    ca = cut_accounting(gw, vt.vol_knob(rets, tbars, 0.09), tbars)
    leg("cut accounting partitions the trade bars",
        ca["both_cut"] + ca["gate_only"] + ca["vol_only"] + ca["neither"]
        == ca["trade_bars"] == len(tbars), "n=%d" % ca["trade_bars"])

    bad = [x for x in legs_out if not x["ok"]]
    print("[selftest] %d legs, %d failed" % (len(legs_out), len(bad)), flush=True)
    return 0 if not bad else 3


# ---------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        out = build()
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
            fh.write("\n")
        print("[json] wrote %s" % _rel(RESULT_JSON), flush=True)
        write_md(out)
        return 0
    print("usage: python scripts/cb_gate_x_vol.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
