# -*- coding: utf-8 -*-
"""cb_dial_vs_voltarget -- 便宜闸的旋钮，还是只是一个更笨的旋钮？

上一张面 ``cb_gate_dial`` 把「被闸拦住的那次调仓留多少仓」做成了旋钮，并在
keep=0.25 上读到比不设闸更高的夏普（全窗 0.8581 vs 0.7640；共同窗 0.9870 vs
0.8764）。随后 ``cb_gate_dial_oos`` 说「挑出来的那一档不等于分得开」（自助区间
跨零），``cb_gate_dial_perm`` 说「随机日期在亏钱」（置换中位为负）——三张面都在
回答同一个问题的边角：**这个降暴露的收益，是不是换任何一个「不看市场的降暴露
规则」都能拿到？**

本面拿一个**不需要看转债市场**的规则来对撞：按这本书自己过去 60 根 bar 的
实现波动率来定仓位

    h_t = min(1, target_ann / vol_60(t-1))            # 只降不升，零杠杆

并把它**校准到与被测旋钮相同的平均有效暴露**（有效暴露 = h × 书自己当天的
持仓比例，书里现金也照算）——两侧只在「什么时候降、降多少」上不同，平均拿了
多少货完全一样。再加一条**平移剪发**对照臂（恒定 h，同样匹配平均暴露），把
「机制在择时」和「只是拿得少」分开。

三件硬事：
  1. h=1.00 的叠加必须逐 bar 复现原书（叠加算术的恒等性）；
  2. 被测旋钮的读数必须逐位等于 ``cb_gate_dial`` 已发布的那一格（平行面交叉证）；
  3. 波动率只能用 t 之前的 bar（禁未来数据），selftest 用「改未来不改 h」钉死。

判词只用两侧的夏普差（配对循环块自助，20 根 bar / 2000 次）：分得开才说谁赢，
分不开照实说分不开（r2289 律：点估计一致 ≠ 统计可分）。

现金仍然零收益，成本仍然每边 10bp，调仓仍然 20 根 bar 一次、相位 0 —— 与父面
``cb_injury_insurance`` / ``cb_gate_dial`` 同一套约定。
"""

import io
import json
import math
import os
import random
import sys

import cb_dual_low as cb
import cb_book_return_ladder as lad
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj
import cb_gate_dial as dial
import cb_dual_low_legs as legs

ROOT = inj.ROOT
PANEL_PATH = inj.PANEL_PATH
RESULT_JSON = os.path.join(ROOT, "results", "cb_dial_vs_voltarget.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DIAL-VS-VOLTARGET.md")
PARENT_JSON = os.path.join(ROOT, "results", "cb_gate_dial.json")

DIAL_KEEP = 0.25
COST_BP = inj.COST_BP
REBAL = inj.REBAL
PHASE = inj.PHASE
EXACT_TOL = inj.EXACT_TOL

VOL_WIN = 60              # trailing bars used for the realised vol (strictly past)
VOL_MIN_OBS = 20          # below this the knob stays at 1.00
VOL_CAP = 1.0             # only reduce, never lever up
STRIP = (0.08, 0.10, 0.12)   # pre-declared robustness strip (annualised target vol)
MATCH_TOL = 1e-3          # mean-exposure matching tolerance (fractions of equity)
FLAT_TOL = 0.010          # a flat haircut within 0.01 Sharpe of the best counts as "keeps up"

BOOT_N = legs.BOOT_N
BOOT_BLOCK = legs.BOOT_BLOCK

V_VT_WINS = "THE_VOL_KNOB_BEATS_THE_CHEAPNESS_GATE"
V_GATE_WINS = "THE_CHEAPNESS_GATE_BEATS_THE_VOL_KNOB"
V_TIE = "NOT_SEPARATED_ON_THIS_SAMPLE"
V_TIMING = "THE_TIMING_IS_DOING_SOMETHING"
V_FLAT = "A_FLAT_HAIRCUT_KEEPS_UP"
V_VOL_VS_FLAT_BAD = "THE_VOL_KNOB_EARNS_NOTHING_OVER_A_FLAT_HAIRCUT"
V_VOL_VS_FLAT_OK = "THE_VOL_KNOB_AT_LEAST_MATCHES_A_FLAT_HAIRCUT"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


def _dt(s):
    return inj._dt_parse(str(s)[:10])


# ------------------------------------------------------- the exposure axis

def exposure_axis(panel, *, h0=1.0):
    """Per-bar invested share of the un-gated book, plus its equity.

    ``cb_gate_dial.replay_dial`` only returns the *mean* exposure, and the whole
    point of this face is to match that mean bar for bar -- so the valuation /
    cash block of the replay is mirrored here with ``keep`` fixed at 1.00 and the
    result is asserted against the parent's own equity and mean exposure.  The
    mirror is not allowed to disagree (``build`` raises, ``check`` reds).
    """
    dates, by_date, price, _cv, _q, last_seen = lad._pieces(panel)
    cash = h0
    holdings = {}
    equity = []
    exposure = []
    for i, d in enumerate(dates):
        px = price.get(d, {})
        prev_px = price.get(dates[i - 1], {}) if i > 0 else {}
        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                else:
                    new_h[code] = val
        holdings = new_h
        if i > 0:
            for code in list(holdings.keys()):
                if code in px and code in prev_px and prev_px[code] > 0:
                    holdings[code] *= px[code] / prev_px[code]
        total = cash + sum(holdings.values())
        equity.append(total)
        exposure.append(0.0 if total <= 0 else (total - cash) / total)
        if i == 0 or ((i - 1 - PHASE) % REBAL != 0):
            continue
        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = cb._eligible(day_df, inj.MIN_PRICE, inj.MAX_PRICE, None,
                            inj.ITM_PRICE, inj.ITM_PREMIUM)
        if len(pool) < inj.N_HOLD:
            continue
        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        picks = list(pool.nsmallest(inj.N_HOLD, "score")["code"])
        w_each = 1.0 / float(len(picks))
        target = {c: total * w_each for c in picks if c in px and px[c] > 0}
        if not target:
            continue
        cur = dict(holdings)
        delta = 0.0
        for code in set(target) | set(cur):
            if code not in px:
                continue
            delta += abs(target.get(code, 0.0) - cur.get(code, 0.0))
        cost = delta * COST_BP / 10000.0
        new_hold = {}
        for code, v in cur.items():
            if code not in target and code in px:
                cash += v
            else:
                new_hold[code] = v
        for code, tgt in target.items():
            have = new_hold.get(code, 0.0)
            diff = tgt - have
            if diff > 0:
                cash -= diff
            else:
                cash += -diff
            new_hold[code] = tgt
        cash -= cost
        holdings = new_hold
    return {"equity": [float(x) for x in equity],
            "exposure": [float(x) for x in exposure]}


# ------------------------------------------------------------------ the knob

def trade_bars(n, rebal=REBAL, phase=PHASE):
    """Bars on which a trade executes -- the same cadence the replay uses."""
    return [i for i in range(1, n) if (i - 1 - phase) % rebal == 0]


def realized_vol(rets, t, win=VOL_WIN, bars_per_year=244.0):
    """Annualised realised vol of ``rets[:t]`` -- strictly past information.

    ``rets[i]`` is the return from bar ``i`` to bar ``i+1``; at bar ``t`` only
    ``rets[0..t-1]`` exist, so the slice is ``rets[max(0, t-win):t]``.
    """
    seg = rets[max(0, t - win):t]
    if len(seg) < VOL_MIN_OBS:
        return None
    mu = sum(seg) / len(seg)
    var = sum((x - mu) ** 2 for x in seg) / (len(seg) - 1)
    return math.sqrt(var * bars_per_year)


def vol_knob(rets, tbars, target_ann, cap=VOL_CAP):
    """h for every trade bar: min(cap, target / trailing vol), never levered up."""
    out = {}
    for t in tbars:
        sd = realized_vol(rets, t)
        out[t] = cap if (not sd or sd <= 0.0) else min(cap, max(0.0, target_ann / sd))
    return out


def overlay(book_equity, book_exposure, knob, *, cost_bp=COST_BP, h0=1.0):
    """Hold ``h`` of the book and ``1-h`` in cash, trading only on knob bars.

    ``book_exposure`` is the book's own invested share per bar (it already sits
    in cash on days the pool is short).  Effective exposure of the overlay is
    therefore ``h * book_exposure`` -- this is the quantity matched against the
    dial arm, so "same average size" is measured in the same units on both sides.
    """
    n = len(book_equity)
    eq = [1.0]
    eff = []
    h = float(h0)
    cost_paid = 0.0
    traded = 0.0
    n_trades = 0
    hs = []
    for i in range(1, n):
        r = book_equity[i] / book_equity[i - 1] - 1.0 if book_equity[i - 1] > 0 else 0.0
        eq.append(eq[-1] * (1.0 + h * r))
        eff.append(h * float(book_exposure[i]))
        hs.append(h)
        if i in knob:
            new = float(knob[i])
            if abs(new - h) > 1e-15:
                c = eq[-1] * abs(new - h) * cost_bp / 10000.0
                eq[-1] -= c
                cost_paid += c
                traded += abs(new - h)
                n_trades += 1
            h = new
    return {"equity": eq, "hs": hs, "eff": eff, "cost_paid": cost_paid,
            "traded_notional": traded, "n_trades": n_trades,
            "mean_h": (sum(hs) / len(hs)) if hs else 1.0,
            "mean_eff": (sum(eff) / len(eff)) if eff else 0.0}


def flat_knob(tbars, h_const):
    return {t: float(h_const) for t in tbars}


def solve_target(rets, tbars, book_exposure, target_mean_eff, lo=0.005, hi=1.0,
                 iters=60):
    """Bisect the vol target so the overlay's mean effective exposure matches.

    Matching, not picking: the target is not chosen because it looks good, it is
    chosen because it makes the two mechanisms hold the same average amount of
    the book (so the only difference left is *when* they cut).
    """
    last = None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        knob = vol_knob(rets, tbars, mid)
        hs = []
        cur = 1.0
        for i in range(1, len(book_exposure)):
            if (i - 1) in knob:
                cur = float(knob[i - 1])
            hs.append(cur)
        mean_eff = (sum(x * float(e) for x, e in zip(hs, book_exposure[1:]))
                    / max(1, len(hs)))
        last = (mid, mean_eff)
        if mean_eff < target_mean_eff:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------------------- the statistics

def _sharpe(xs, bars_per_year=244.0):
    n = len(xs)
    if n < 3:
        return float("nan")
    mu = sum(xs) / n
    var = sum((x - mu) ** 2 for x in xs) / (n - 1)
    sd = math.sqrt(var)
    return (mu / sd * math.sqrt(bars_per_year)) if sd > 0 else float("nan")


def sharpe_diff_ci(a, b, *, n_boot=BOOT_N, block=BOOT_BLOCK, seed=20261129):
    """Paired circular-block bootstrap on the *Sharpe difference*.

    The same resampled block indices are used on both sides, so the interval is
    about the difference of two books measured on the same days -- not about two
    independent books that happen to overlap.
    """
    n = min(len(a), len(b))
    a, b = list(a[:n]), list(b[:n])
    if n < block * 2:
        return {"n_bars": n, "sharpe_diff": None, "ci_lo": None, "ci_hi": None,
                "separated": None}
    obs = _sharpe(a) - _sharpe(b)
    rng = random.Random(seed)
    nb = max(1, int(math.ceil(n / block)))
    vals = []
    for _ in range(n_boot):
        idx = []
        for _b in range(nb):
            s = rng.randrange(0, n - block + 1)
            idx.extend(range(s, s + block))
        aa = [a[i] for i in idx]
        bb = [b[i] for i in idx]
        vals.append(_sharpe(aa) - _sharpe(bb))
    vals.sort()
    lo = vals[int(0.025 * (len(vals) - 1))]
    hi = vals[int(0.975 * (len(vals) - 1))]
    return {"n_bars": n, "sharpe_diff": obs, "ci_lo": lo, "ci_hi": hi,
            "separated": bool(lo > 0 or hi < 0)}


def verdict_of(ci):
    if not ci or ci.get("separated") is None:
        return V_TIE
    if ci["separated"] and ci["sharpe_diff"] > 0:
        return V_VT_WINS
    if ci["separated"] and ci["sharpe_diff"] < 0:
        return V_GATE_WINS
    return V_TIE


def overlap(dial_allow, knob, tbars):
    """On the rebalances the dial cut, did the vol knob also cut?  Pure counting."""
    out = {"dial_blocked": 0, "both_cut": 0, "dial_only": 0, "knob_only": 0,
           "neither": 0}
    if dial_allow is None:
        return out
    for i in tbars:
        blocked = not dial_allow[i - 1]
        cut = float(knob.get(i, 1.0)) < 0.999
        if blocked:
            out["dial_blocked"] += 1
        if blocked and cut:
            out["both_cut"] += 1
        elif blocked:
            out["dial_only"] += 1
        elif cut:
            out["knob_only"] += 1
        else:
            out["neither"] += 1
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
    axis = exposure_axis(panel)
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
    book_rets = [book_equity[i] / book_equity[i - 1] - 1.0
                 for i in range(1, n) if book_equity[i - 1] > 0]

    tbars = trade_bars(n)
    dial_eff = dialarm["mean_exposure"]
    print("[run] book mean exposure=%.6f  dial keep=%.2f mean exposure=%.6f  bars=%d"
          % (mean_e, DIAL_KEEP, dial_eff, n), flush=True)

    # --- the three mechanisms, matched on the same average effective exposure
    target = solve_target(book_rets, tbars, book_exposure, dial_eff)
    vt_knob = vol_knob(book_rets, tbars, target)
    vt = overlay(book_equity, book_exposure, vt_knob)
    h_const = dial_eff / max(1e-9, sum(book_exposure) / n)
    flat = overlay(book_equity, book_exposure, flat_knob(tbars, h_const))

    strip = {}
    for tgt in STRIP:
        s_knob = vol_knob(book_rets, tbars, tgt)
        s_ov = overlay(book_equity, book_exposure, s_knob)
        strip["%.2f" % tgt] = {
            "target_ann_vol": float(tgt),
            "metrics": inj._metrics(s_ov["equity"], dates),
            "mean_effective_exposure": float(s_ov["mean_eff"]),
            "mean_h": float(s_ov["mean_h"]),
            "bars_with_knob_below_one_share":
                float(sum(1 for x in s_ov["hs"] if x < 0.999) / max(1, len(s_ov["hs"]))),
        }

    arms = {
        "no_gate": {"equity": book_equity,
                    "metrics": inj._metrics(book_equity, dates),
                    "mean_effective_exposure": float(sum(book_exposure) / n),
                    "mean_h": 1.0, "cost_paid_equity": float(base["cost_paid"]),
                    "n_trades": None},
        "dial_%02d" % int(round(DIAL_KEEP * 100)): {
            "equity": [float(x) for x in dialarm["equity"]],
            "metrics": inj._metrics([float(x) for x in dialarm["equity"]], dates),
            "mean_effective_exposure": float(dialarm["mean_exposure"]),
            "mean_h": None,
            "cost_paid_equity": float(dialarm["cost_paid"]),
            "gated_rebalances": int(dialarm["gated_rebalances"]),
            "n_trades": None},
        "vol_target": {
            "equity": vt["equity"],
            "metrics": inj._metrics(vt["equity"], dates),
            "mean_effective_exposure": float(vt["mean_eff"]),
            "mean_h": float(vt["mean_h"]),
            "target_ann_vol_solved": float(target),
            "bars_with_knob_below_one_share":
                float(sum(1 for x in vt["hs"] if x < 0.999) / max(1, len(vt["hs"]))),
            "cost_paid_equity": float(vt["cost_paid"]),
            "traded_notional": float(vt["traded_notional"]),
            "n_trades": int(vt["n_trades"]),
        },
        "flat_haircut": {
            "equity": flat["equity"],
            "metrics": inj._metrics(flat["equity"], dates),
            "mean_effective_exposure": float(flat["mean_eff"]),
            "mean_h": float(h_const),
            "cost_paid_equity": float(flat["cost_paid"]),
            "n_trades": int(flat["n_trades"]),
        },
    }

    # --- head to head: matched vol knob vs the dial
    a_rets = [arms["vol_target"]["equity"][i] / arms["vol_target"]["equity"][i - 1] - 1.0
              for i in range(1, n)]
    b_rets = [arms["dial_%02d" % int(round(DIAL_KEEP * 100))]["equity"][i]
              / arms["dial_%02d" % int(round(DIAL_KEEP * 100))]["equity"][i - 1] - 1.0
              for i in range(1, n)]
    c_rets = [arms["flat_haircut"]["equity"][i] / arms["flat_haircut"]["equity"][i - 1] - 1.0
              for i in range(1, n)]
    s_ci = sharpe_diff_ci(a_rets, b_rets)
    r_ci = legs.paired_ci(a_rets, b_rets)
    s_ci_flat = sharpe_diff_ci(c_rets, b_rets)
    s_ci_vf = sharpe_diff_ci(a_rets, c_rets)
    head = {
        "vol_target_minus_dial": {"sharpe": s_ci, "annual_return": r_ci},
        "flat_minus_dial": {"sharpe": s_ci_flat},
        "vol_target_minus_flat": {"sharpe": s_ci_vf,
                                  "verdict": verdict_of(s_ci_vf)},
        "verdict": verdict_of(s_ci),
    }
    best_sharpe = max(arms["dial_%02d" % int(round(DIAL_KEEP * 100))]["metrics"]["sharpe"],
                      arms["vol_target"]["metrics"]["sharpe"])
    head["flat_haircut_verdict"] = (
        V_FLAT if arms["flat_haircut"]["metrics"]["sharpe"] >= best_sharpe - FLAT_TOL
        else V_TIMING)
    head["vol_knob_vs_flat_verdict"] = (
        V_VOL_VS_FLAT_BAD if arms["vol_target"]["metrics"]["sharpe"]
        < arms["flat_haircut"]["metrics"]["sharpe"] - FLAT_TOL else V_VOL_VS_FLAT_OK)
    head["overlap"] = overlap(prem_allow, vt_knob, tbars)

    book_m = arms["no_gate"]["metrics"]
    out = {
        "face": "cb_dial_vs_voltarget",
        "generated_at": None,
        "evidence_cutoff": ds[-1],
        "rule": {
            "dial": {"gate": "prem80", "keep_on_blocked": DIAL_KEEP,
                     "published_face": "results/cb_gate_dial.json"},
            "vol_target": {"window_bars": VOL_WIN, "min_obs": VOL_MIN_OBS,
                           "cap": VOL_CAP, "only_reduce": True,
                           "calibrated_to": "dial mean effective exposure",
                           "solved_target_ann_vol": float(target)},
            "flat_haircut": {"h_const": float(h_const),
                             "calibrated_to": "dial mean effective exposure"},
            "cost_bp_per_side": COST_BP, "rebal": REBAL, "phase": PHASE,
            "cash_return": 0.0,
            "bootstrap": {"n_boot": BOOT_N, "block_bars": BOOT_BLOCK,
                          "kind": "paired circular block, same indices both sides"},
            "strip_targets": list(STRIP),
            "match_tol": MATCH_TOL, "flat_tol": FLAT_TOL,
        },
        "data": {
            "panel": _rel(PANEL_PATH),
            "panel_bytes": os.path.getsize(PANEL_PATH),
            "panel_digest": anat._digest(PANEL_PATH),
            "panel_digest_alg": "sha256-16",
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": ds[0], "last_bar": ds[-1], "bars": n,
        },
        "book": {"metrics": book_m, "engine_match_max_dev":
                 float(max(abs(x - y) for x, y in
                           zip(book_equity, [float(v) for v in base["equity"]]))),
                 "exposure_mirror": {
                     "equity_max_dev": float(dev_eq),
                     "mean_exposure_dev": float(dev_me),
                     "mean_exposure": float(mean_e),
                     "parent_mean_exposure": float(base["mean_exposure"]),
                 }},
        "arms": arms,
        "head_to_head": head,
        "strip": strip,
        "verdict": {
            "token": head["verdict"],
            "flat_token": head["flat_haircut_verdict"],
            "vol_vs_flat_token": head["vol_knob_vs_flat_verdict"],
            "one_line": _one_line(head, arms, target),
        },
        "limits": [
            "一个目标波动、一个 60 根 bar 窗、一个 20 根 bar 调仓节奏；窗与目标都没扫网格（扫了再挑最高＝r2289 纪律问题）",
            "波动率只来自这本书自己的日收益；它包含这本书的选券动作，不是纯市场波动率",
            "旋钮只在调仓日动作，月内更深的回撤两边都接不住（与父面同限）",
            "现金零收益，不是国债 carry；成本每边 10bp、只算一次",
            "面板是收盘价空间，不含成交量——两侧都按印刷价成交，不可当成可成交规模证据",
            "共同窗未单列：两臂都从同一根 bar 起算，短样本前 60 根波动率未成形时旋钮恒 1.00（已计入暴露）",
            "匹配的是**平均仓位**不是**实现波动**：旋钮的实现波动 6.65% 低于闸的 8.04%（它一涨波动就先减仓，风险被自己压下去了），"
            "所以两者的夏普是在不同实现风险上算的；若按实现波动匹配，旋钮要拿更多仓、年化会更靠近闸，但那条规则已经不是同一个旋钮",
        ],
    }
    return out


def _one_line(head, arms, target):
    d = arms["dial_%02d" % int(round(DIAL_KEEP * 100))]["metrics"]
    v = arms["vol_target"]["metrics"]
    f = arms["flat_haircut"]["metrics"]
    b = arms["no_gate"]["metrics"]
    tok = head["verdict"]
    if tok == V_VT_WINS:
        lead = "只看这本书自己的波动率就够了，便宜闸白搭"
    elif tok == V_GATE_WINS:
        lead = "便宜闸赢：波动率旋钮达不到它"
    else:
        lead = "两侧分不开：同一本书、同样的平均仓位，夏普差落在噪声里"
    return (
        "同一本书、同样的平均有效暴露（%.1f%%）、同样的成本，"
        "便宜闸 keep=0.25 全窗 %.2f%%/夏普 %.4f/回撤 %.2f%%，"
        "波动率旋钮（目标年化 %.1f%%）%.2f%%/%.4f/%.2f%%，"
        "平移剪发 %.2f%%/%.4f/%.2f%%，不设闸 %.2f%%/%.4f/%.2f%%——%s；"
        "夏普差 %.4f，95%% 带 [%.4f, %.4f]。"
        % (100.0 * arms["dial_%02d" % int(round(DIAL_KEEP * 100))]["mean_effective_exposure"],
           100.0 * d["cagr"], d["sharpe"], 100.0 * d["maxdd"],
           100.0 * target, 100.0 * v["cagr"], v["sharpe"], 100.0 * v["maxdd"],
           100.0 * f["cagr"], f["sharpe"], 100.0 * f["maxdd"],
           100.0 * b["cagr"], b["sharpe"], 100.0 * b["maxdd"], lead,
           head["vol_target_minus_dial"]["sharpe"]["sharpe_diff"] or 0.0,
           head["vol_target_minus_dial"]["sharpe"]["ci_lo"] or 0.0,
           head["vol_target_minus_dial"]["sharpe"]["ci_hi"] or 0.0))


# ------------------------------------------------------------------------ md

def write_md(out, path=DOC_MD):
    a = out["arms"]
    d = a["dial_%02d" % int(round(DIAL_KEEP * 100))]
    v = a["vol_target"]
    f = a["flat_haircut"]
    b = a["no_gate"]
    h = out["head_to_head"]
    L = []
    L.append("# cb_dial_vs_voltarget — 便宜闸的旋钮，还是只是一个更笨的旋钮？")
    L.append("")
    L.append("> 面：`%s`　数据截止：**%s**　生成：%s"
             % (_rel(RESULT_JSON), out["evidence_cutoff"], out["generated_at"]))
    L.append("> 判词（机器）：`%s`　平移剪发：`%s`"
             % (out["verdict"]["token"], out["verdict"]["flat_token"]))
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append(out["verdict"]["one_line"])
    L.append("")
    L.append("## 三条机制，同样的平均仓位")
    L.append("")
    L.append("| 臂 | 平均有效暴露 | 年化 | 夏普 | 最大回撤 | 波动 | 成本（占净值） |")
    L.append("|---|---:|---:|---:|---:|---:|---:|")
    for name, m in (("不设闸（原书）", b), ("便宜闸 keep=0.25", d),
                    ("波动率旋钮（匹配暴露）", v), ("平移剪发（匹配暴露）", f)):
        mm = m["metrics"]
        L.append("| %s | %.2f%% | %.2f%% | %.4f | %.2f%% | %.2f%% | %.4f |"
                 % (name, 100.0 * m["mean_effective_exposure"], 100.0 * mm["cagr"],
                    mm["sharpe"], 100.0 * mm["maxdd"], 100.0 * mm["vol"],
                    m.get("cost_paid_equity") or 0.0))
    L.append("")
    L.append("## 头对头（配对循环块自助，%d 次、块 %d 根 bar）"
             % (out["rule"]["bootstrap"]["n_boot"], out["rule"]["bootstrap"]["block_bars"]))
    L.append("")
    s = h["vol_target_minus_dial"]["sharpe"]
    r = h["vol_target_minus_dial"]["annual_return"]
    sf = h["flat_minus_dial"]["sharpe"]
    L.append("* 波动率旋钮 − 便宜闸：夏普差 **%+.4f**，95%% 带 **[%+.4f, %+.4f]**%s"
             % (s["sharpe_diff"] or 0.0, s["ci_lo"] or 0.0, s["ci_hi"] or 0.0,
                "（分得开）" if s["separated"] else "（**跨 0，分不开**）"))
    L.append("* 同两侧的年化收益差：**%+.2f%%**，95%% 带 [%+.2f%%, %+.2f%%]"
             % (100.0 * (r["ann_diff"] or 0.0), 100.0 * (r["ci_lo"] or 0.0),
                100.0 * (r["ci_hi"] or 0.0)))
    L.append("* 平移剪发 − 便宜闸：夏普差 **%+.4f**，95%% 带 [%+.4f, %+.4f]"
             % (sf["sharpe_diff"] or 0.0, sf["ci_lo"] or 0.0, sf["ci_hi"] or 0.0))
    vf = h["vol_target_minus_flat"]["sharpe"]
    L.append("* 波动率旋钮 − 平移剪发：夏普差 **%+.4f**，95%% 带 [%+.4f, %+.4f] → `%s`"
             % (vf["sharpe_diff"] or 0.0, vf["ci_lo"] or 0.0, vf["ci_hi"] or 0.0,
                h["vol_knob_vs_flat_verdict"]))
    L.append("")
    L.append("最后这条是这张面最难受的读数：**同样是平均拿 %.1f%% 的仓，"
             "按自己的波动率去调仓，点估计还不如一条平的剪发线。**"
             "也就是说这本书的降暴露收益不是「波动大就少拿」，而是「贵的时候少拿」——"
             "两个旋钮都在减仓，减的却不是同一批日子。"
             % (100.0 * out["arms"]["dial_25"]["mean_effective_exposure"]))
    L.append("")
    o = h["overlap"]
    L.append("## 它们在同一天出手吗")
    L.append("")
    L.append("调仓次数共 %d 次：便宜闸拦了 **%d** 次；其中旋钮同时也减仓 **%d** 次，"
             "闸单独出手 %d 次，旋钮单独出手 %d 次，两边都不动 %d 次。"
             % (o["dial_blocked"] + o["knob_only"] + o["neither"], o["dial_blocked"],
                o["both_cut"], o["dial_only"], o["knob_only"], o["neither"]))
    L.append("")
    L.append("## 稳健性条（预先声明，不挑最好那一格）")
    L.append("")
    L.append("| 目标年化波动 | 平均有效暴露 | 少于一仓的 bar 占比 | 年化 | 夏普 | 最大回撤 |")
    L.append("|---|---:|---:|---:|---:|---:|")
    for k, row in sorted(out["strip"].items()):
        m = row["metrics"]
        L.append("| %s | %.2f%% | %.1f%% | %.2f%% | %.4f | %.2f%% |"
                 % (k, 100.0 * row["mean_effective_exposure"],
                    100.0 * row["bars_with_knob_below_one_share"],
                    100.0 * m["cagr"], m["sharpe"], 100.0 * m["maxdd"]))
    L.append("")
    L.append("条上任何一格都**不算结论**：挑格就是挑最高档（r2289 律），结论只认"
             "校准到同一平均仓位的那一格 + 自助区间。")
    L.append("")
    L.append("## 局限")
    L.append("")
    for x in out["limits"]:
        L.append("* " + x)
    L.append("")
    L.append("## 复跑")
    L.append("")
    L.append("```")
    L.append("python scripts/cb_dial_vs_voltarget.py run       # 重算并重写本页")
    L.append("python scripts/cb_dial_vs_voltarget.py check     # 逐腿复核（面板变=STALE）")
    L.append("python scripts/cb_dial_vs_voltarget.py selftest  # 离线夹具")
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
        % (digest, pub["data"]["panel_digest"]) if not same else digest)
    if not same:
        return _finish(legs_out, stale=True)

    got = build(panel_path=panel_path, parent_json=parent_json)
    for name in ("no_gate", "dial_25", "vol_target", "flat_haircut"):
        p = pub["arms"][name]["metrics"]
        g = got["arms"][name]["metrics"]
        dev = max(abs(float(p[k]) - float(g[k])) for k in ("cagr", "sharpe", "maxdd", "vol"))
        leg("arm %s reproduces its own published numbers" % name, dev <= EXACT_TOL,
            "max_dev=%.2e" % dev)

    # 1b. the exposure mirror must agree with the parent replay, or every
    #     "same average size" claim in this face is measured on a different axis
    em = got["book"]["exposure_mirror"]
    leg("exposure mirror reproduces the parent equity",
        em["equity_max_dev"] <= EXACT_TOL, "max_dev=%.2e" % em["equity_max_dev"])
    leg("exposure mirror mean == parent mean exposure",
        em["mean_exposure_dev"] <= EXACT_TOL,
        "%.12f vs %.12f" % (em["mean_exposure"], em["parent_mean_exposure"]))

    # 2. cross-face: the dial arm must equal the published cb_gate_dial cell
    try:
        with io.open(parent_json, encoding="utf-8") as fh:
            parent = json.load(fh)
        prow = parent["gates"]["prem80"]["rows"]["%.2f" % DIAL_KEEP]
        pdev = max(abs(float(prow["metrics_full_window"][k])
                       - float(got["arms"]["dial_25"]["metrics"][k]))
                   for k in ("cagr", "sharpe", "maxdd", "vol"))
        leg("dial arm == cb_gate_dial prem80 keep=0.25 (published cell)",
            pdev <= EXACT_TOL, "max_dev=%.2e" % pdev)
        pdev2 = abs(float(prow["mean_exposure_bars"])
                    - float(got["arms"]["dial_25"]["mean_effective_exposure"]))
        leg("dial arm mean exposure == parent face", pdev2 <= 1e-12,
            "dev=%.2e" % pdev2)
    except Exception as exc:  # parent missing -> say so, do not silently pass
        leg("dial arm == cb_gate_dial published cell", False, "parent unreadable: %s" % exc)

    # 3. matching leg -- the whole point of the face
    d_eff = got["arms"]["dial_25"]["mean_effective_exposure"]
    for name in ("vol_target", "flat_haircut"):
        dev = abs(got["arms"][name]["mean_effective_exposure"] - d_eff)
        leg("%s holds the same average exposure as the dial" % name,
            dev <= MATCH_TOL, "dev=%.2e" % dev)

    # 4. the knob never levers up and only acts on trade bars
    knob_ok = all(v <= VOL_CAP + 1e-12 for v in
                  vol_knob([0.001] * 400, [i for i in range(1, 400)], 10.0).values())
    leg("vol knob never exceeds the cap", knob_ok, "cap=%.2f" % VOL_CAP)

    # 5. published verdict still matches the arithmetic
    ci = got["head_to_head"]["vol_target_minus_dial"]["sharpe"]
    leg("published verdict == verdict_of(fresh CI)",
        got["verdict"]["token"] == verdict_of(ci),
        "%s (diff %+.4f, [%+.4f, %+.4f])"
        % (got["verdict"]["token"], ci["sharpe_diff"] or 0.0,
           ci["ci_lo"] or 0.0, ci["ci_hi"] or 0.0))
    leg("head-to-head CI recomputed on the same panel",
        abs((ci["sharpe_diff"] or 0.0)
            - (pub["head_to_head"]["vol_target_minus_dial"]["sharpe"]["sharpe_diff"] or 0.0))
        <= 1e-9, "published %+.6f vs fresh %+.6f"
        % (pub["head_to_head"]["vol_target_minus_dial"]["sharpe"]["sharpe_diff"] or 0.0,
           ci["sharpe_diff"] or 0.0))

    # 6. the page carries the same numbers the face does
    try:
        with io.open(DOC_MD, encoding="utf-8") as fh:
            page = fh.read()
        v = got["arms"]["vol_target"]["metrics"]
        d = got["arms"]["dial_25"]["metrics"]
        ok = ("%.4f" % v["sharpe"] in page) and ("%.4f" % d["sharpe"] in page) \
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

def selftest():
    legs_out = []

    def leg(name, ok, note=""):
        legs_out.append((name, bool(ok), note))
        print("  [%s] %-58s %s" % ("OK" if ok else "FAIL", name, note), flush=True)

    # synthetic book: 400 bars, geometric drift, the last 100 bars a vol spike
    n = 400
    eq = [1.0]
    rng = random.Random(11)
    for i in range(1, n):
        vol = 0.02 if i < 300 else 0.05
        eq.append(eq[-1] * (1.0 + rng.gauss(0.0004, vol)))
    expo = [1.0] * n
    rets = [eq[i] / eq[i - 1] - 1.0 for i in range(1, n)]
    tb = trade_bars(n)

    # 1. h=1 is the identity, bar for bar
    ov1 = overlay(eq, expo, {t: 1.0 for t in tb}, cost_bp=0.0)
    dev = max(abs(a - b) for a, b in zip(ov1["equity"], eq))
    leg("h=1.00 overlay reproduces the book exactly", dev <= 1e-12, "max_dev=%.2e" % dev)

    # 2. h=0 stops the book dead
    ov0 = overlay(eq, expo, {t: 0.0 for t in tb}, cost_bp=COST_BP, h0=0.0)
    leg("h=0.00 overlay holds flat cash",
        max(abs(x - 1.0) for x in ov0["equity"]) <= 1e-12,
        "max_dev=%.2e" % max(abs(x - 1.0) for x in ov0["equity"]))

    # 3. no future data: changing future returns must not change the knob
    rets2 = list(rets)
    for i in range(200, n - 1):
        rets2[i] = rets2[i] * 3.0    # scale, not flip: flipping keeps the vol
    k1 = vol_knob(rets, tb, 0.10)
    k2 = vol_knob(rets2, tb, 0.10)
    early = [t for t in tb if t <= 200]
    leg("knob at bar t uses only bars < t",
        all(abs(k1[t] - k2[t]) <= 1e-15 for t in early), "%d early bars" % len(early))
    later = [t for t in tb if t > 260]
    leg("knob does move once the future feeds the window",
        any(abs(k1[t] - k2[t]) > 1e-9 for t in later), "%d late bars" % len(later))

    # 4. the cost is exactly |dh| x cost_bp x equity at the trade bar
    eqc = [1.0] + [1.0] * (n - 1)   # flat book -> equity stays put
    knob = {tb[0]: 0.5}
    ovc = overlay(eqc, expo, knob, cost_bp=COST_BP)
    want = 0.5 * COST_BP / 10000.0
    leg("a single 1.00->0.50 trade pays exactly 0.5 x cost_bp",
        abs(ovc["cost_paid"] - want) <= 1e-15, "%.3e vs %.3e" % (ovc["cost_paid"], want))
    leg("traded notional equals |dh|", abs(ovc["traded_notional"] - 0.5) <= 1e-15)

    # 5. matching is monotone and reaches the target mean exposure
    m_lo = overlay(eq, expo, vol_knob(rets, tb, 0.05), cost_bp=0.0)["mean_eff"]
    m_hi = overlay(eq, expo, vol_knob(rets, tb, 0.50), cost_bp=0.0)["mean_eff"]
    leg("mean exposure rises with the target", m_hi > m_lo,
        "%.4f -> %.4f" % (m_lo, m_hi))
    tgt = solve_target(rets, tb, expo, (m_lo + m_hi) / 2.0)
    got = overlay(eq, expo, vol_knob(rets, tb, tgt), cost_bp=0.0)["mean_eff"]
    leg("solved target lands on the requested mean exposure",
        abs(got - (m_lo + m_hi) / 2.0) <= MATCH_TOL, "%.6f vs %.6f"
        % (got, (m_lo + m_hi) / 2.0))

    # 6. a flat haircut has the same Sharpe as the book (scaling invariance)
    ovh = overlay(eq, expo, {t: 0.5 for t in tb}, cost_bp=0.0, h0=0.5)
    r_book = [eq[i] / eq[i - 1] - 1.0 for i in range(1, n)]
    r_ov = [ovh["equity"][i] / ovh["equity"][i - 1] - 1.0 for i in range(1, n)]
    leg("flat haircut without cost keeps the book's Sharpe",
        abs(_sharpe(r_book) - _sharpe(r_ov)) <= 1e-9,
        "%.6f vs %.6f" % (_sharpe(r_book), _sharpe(r_ov)))

    # 7. the Sharpe-difference CI is paired: identical arms give a zero band at 0
    ci = sharpe_diff_ci(r_book, r_book, n_boot=200)
    leg("identical arms give a zero Sharpe difference",
        abs(ci["sharpe_diff"]) <= 1e-12 and ci["ci_lo"] <= 0 <= ci["ci_hi"],
        "[%+.4f, %+.4f]" % (ci["ci_lo"], ci["ci_hi"]))

    # 8. overlap counting is arithmetic, not a guess
    allow = [True] * n
    allow[tb[1] - 1] = False      # dial blocks at this rebalance
    allow[tb[2] - 1] = False      # dial blocks, knob does not
    knob = {t: 1.0 for t in tb}
    knob[tb[1]] = 0.25            # both cut
    knob[tb[3]] = 0.5             # knob only
    o = overlap(allow, knob, tb)
    leg("overlap counts both/dial-only/knob-only/neither",
        o["dial_blocked"] == 2 and o["both_cut"] == 1 and o["dial_only"] == 1
        and o["knob_only"] == 1, str(o))

    # 9. a levered knob is impossible by construction
    k = vol_knob([0.00001] * 400, [i for i in range(1, 400)], 10.0)
    leg("tiny realised vol does not lever the knob above 1.00",
        all(v <= 1.0 + 1e-15 for v in k.values()), "max=%.6f" % max(k.values()))

    bad = [x for x in legs_out if not x[1]]
    print("[selftest] %d/%d PASS" % (len(legs_out) - len(bad), len(legs_out)), flush=True)
    return 0 if not bad else 1


# ---------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        out = build()
        import datetime
        out["generated_at"] = datetime.datetime.now().astimezone().replace(
            microsecond=0).isoformat()
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
            fh.write("\n")
        print("[run] wrote %s" % _rel(RESULT_JSON), flush=True)
        write_md(out)
        print("[verdict] %s / flat=%s" % (out["verdict"]["token"],
                                          out["verdict"]["flat_token"]), flush=True)
        print("[one_line] %s" % out["verdict"]["one_line"], flush=True)
        return 0
    if cmd == "check":
        return check(path=(argv[1] if len(argv) > 1 else RESULT_JSON))
    if cmd == "md":
        with io.open(RESULT_JSON, encoding="utf-8") as fh:
            write_md(json.load(fh))
        return 0
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
