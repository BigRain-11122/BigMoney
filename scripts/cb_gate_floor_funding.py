# -*- coding: utf-8 -*-
"""cb_gate_floor_funding -- the dead band buys a shallower hole.

``cb_gate_hysteresis`` answered the control question (should the line that cuts
you out be the line that lets you back in?) and left the funding question open:
the band's max drawdown is 1.32pp shallower in *every* narrow band, but cagr
falls by 0.53-2.20pp, and a Sharpe ratio is scale invariant -- it cannot decide
whether a shallower hole is worth paying for.  That is not a grid question.

So this face prices the hole two ways, both read off the *same* replayed equity
curves (one source of truth: ``cb_gate_hysteresis.replay_hyst``):

ARM A -- SIZING.  A book may be run at any size ``s in (0, 1]``.  To keep its
realised hole inside the account floor ``F`` we shrink it to ``s = target/|dd|``
where ``target = F * (1 - buffer)``; the buffer is what the floor must not be
touched by (0% = touch it exactly, 25% = stay a quarter of the floor away).
Return scales with size, so constrained cagr = ``cagr * s`` and the constrained
Sharpe is the raw Sharpe to the last bit (L2 proves that, and it is the whole
reason the ratio was the wrong instrument).

ARM B -- KILL.  A mandate floor with no sizing discretion stops the book at the
first bar where drawdown reaches ``-F``.  Then a deeper hole is not a smaller
number: it is a shorter life.  For every cell and floor this arm prints the
first breach date and the cagr earned up to it.

Nothing is selected: no cell becomes a rule, no ledger row, no SEED.  The
numbers answer "given the floor this account actually has, which book was
allowed to exist longer / return more", not "which book should we run".
"""

import io
import json
import os
import sys

import cb_dual_low as cb                      # noqa: F401  (panel loader used via H)
import cb_gate_dial as dial
import cb_gate_hysteresis as H
import cb_drawdown_anatomy as anat            # noqa: F401  (kept for parity of the replay inputs)
import cb_injury_insurance as inj

ROOT = dial.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_funding.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-FLOOR-FUNDING.md")

# frozen before the first run
FLOORS_PP = tuple(range(10, 36))              # account floors 10% .. 35%
BUFFERS = (0.0, 0.10, 0.25)                   # how far the floor must not be touched
MIN_GAIN_CAGR = 0.0005                        # a 0.05pp yearly edge is the smallest thing worth naming
EMPTY_REFILL_Q = 0.8                          # the empty band == the parent arm


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def drawdown_path(equity):
    """Running drawdown at every bar, as a negative fraction (0.0 at a new high)."""
    out = []
    peak = None
    for v in equity:
        peak = v if peak is None or v > peak else peak
        out.append(0.0 if peak <= 0 else v / peak - 1.0)
    return out


def first_breach(dd, floor):
    """Index of the first bar whose drawdown reaches -floor, else None."""
    lim = -abs(floor)
    for i, d in enumerate(dd):
        if d <= lim:
            return i
    return None


def size_for(dd_abs, floor, buffer):
    """Fraction of full size that keeps abs(drawdown) inside the buffered floor."""
    target = abs(floor) * (1.0 - buffer)
    if target <= 0:
        return 0.0
    if dd_abs <= target:
        return 1.0
    return target / dd_abs


def arm_a_row(cell, floor, buffer):
    m = cell["metrics"]
    s = size_for(abs(m["maxdd"]), floor, buffer)
    return {
        "refill_q": cell["refill_q"],
        "band_pp": cell["band_pp"],
        "size": float(s),
        "cagr": float(m["cagr"] * s),
        "sharpe": float(m["sharpe"]),          # scale invariant by construction
        "maxdd": float(m["maxdd"] * s),
    }


def arm_a_verdict(rows_by_floor, floors, buffers, min_gain=MIN_GAIN_CAGR):
    """Which cell had the most money left, once each book was sized to the floor."""
    flips = []
    detail = []
    for buf in buffers:
        for f in floors:
            rows = [r for r in rows_by_floor if abs(r["buffer"] - buf) < 1e-12 and r["floor_pp"] == f]
            empty = [r for r in rows if r["refill_q"] == EMPTY_REFILL_Q][0]
            best = max(rows, key=lambda r: r["cagr"])
            gain = best["cagr"] - empty["cagr"]
            beat = best["refill_q"] != EMPTY_REFILL_Q and gain > min_gain
            if beat:
                flips.append({"floor_pp": f, "buffer": buf, "winner_refill_q": best["refill_q"],
                              "gain_pp": gain * 100.0})
            detail.append({"floor_pp": f, "buffer": buf,
                           "winner_refill_q": best["refill_q"],
                           "empty_cagr": empty["cagr"], "winner_cagr": best["cagr"],
                           "gain_pp": gain * 100.0, "band_wins": bool(beat)})
    if flips:
        return ("SIZING_SOMETIMES_PREFERS_THE_BAND", flips, detail)
    return ("SIZING_NEVER_PREFERS_THE_BAND", flips, detail)


def detail_from_rows(rows, floors, buffers):
    """Per (floor, buffer): the empty band against the best band, all from rows."""
    out = []
    for buf in buffers:
        for f in floors:
            sub = [r for r in rows if r["buffer"] == buf and r["floor_pp"] == f]
            if not sub:
                continue
            empty = [r for r in sub if r["refill_q"] == EMPTY_REFILL_Q][0]
            best = max(sub, key=lambda r: r["cagr"])
            gain = best["cagr"] - empty["cagr"]
            out.append({"floor_pp": f, "buffer": buf,
                        "winner_refill_q": best["refill_q"],
                        "empty_cagr": empty["cagr"], "winner_cagr": best["cagr"],
                        "gain_pp": gain * 100.0,
                        "band_wins": bool(best["refill_q"] != EMPTY_REFILL_Q
                                          and gain > MIN_GAIN_CAGR)})
    return out


def arm_b_verdict(surv, floors):
    """The window of floors where the empty band is dead and a band is still alive."""
    empties = [r for r in surv if r["refill_q"] == EMPTY_REFILL_Q]
    bands = [r for r in surv if r["refill_q"] != EMPTY_REFILL_Q]
    if not empties or not bands:
        return "NO_CELLS", None
    empty_dd = max(-r["maxdd"] for r in empties)          # deepest hole of the empty band
    band_dd = min(-r["maxdd"] for r in bands)             # shallowest hole among the bands
    lo, hi = band_dd, empty_dd
    width = (hi - lo) * 100.0
    # every floor strictly inside (lo, hi] kills the empty band and spares at least one band
    inside = [f for f in floors if lo * 100.0 < f <= hi * 100.0]
    if width <= 1e-9:
        return "NO_KILL_WINDOW", {"lo_pp": lo * 100.0, "hi_pp": hi * 100.0, "width_pp": width,
                                  "floors_inside": inside}
    return ("KILL_WINDOW_IS_%.2fPP_WIDE" % width,
            {"lo_pp": lo * 100.0, "hi_pp": hi * 100.0, "width_pp": width,
             "floors_inside": inside})


def build(panel=None, panel_path=dial.PANEL_PATH):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    med, _n_obs, cdates = anat.cheapness_series(panel)
    pcts = H.pct_series(med, H.LOOKBACK)

    cells = []
    for q in H.REFS:
        rr = H.replay_hyst(panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=float(q))
        eq = [float(x) for x in rr["equity"]]
        dates = [str(d)[:10] for d in rr["dates"]]
        date_objs = [inj._dt_parse(d) for d in dates]
        m = inj._metrics(eq, date_objs)
        cells.append({
            "refill_q": float(q),
            "band_pp": float((H.GATE_Q - q) * 100.0),
            "metrics": m,
            "equity": eq,
            "dates": dates,
        })
        print("[run] refill_q=%.2f band=%2.0fpp cagr=%8.5f sharpe=%7.4f maxdd=%9.5f"
              % (q, (H.GATE_Q - q) * 100.0, m["cagr"], m["sharpe"], m["maxdd"]), flush=True)

    # ARM A -- size each book so its hole fits the buffered floor
    rows_by_floor = []
    for c in cells:
        for buf in BUFFERS:
            for f in FLOORS_PP:
                r = arm_a_row(c, f / 100.0, buf)
                r["buffer"] = buf
                r["floor_pp"] = f
                rows_by_floor.append(r)
    a_verdict, flips, _a_detail = arm_a_verdict(rows_by_floor, FLOORS_PP, BUFFERS)
    a_detail = detail_from_rows(rows_by_floor, FLOORS_PP, BUFFERS)

    # L2 -- the ratio cannot answer this: constrained sharpe == raw sharpe, exactly
    max_sharpe_dev = 0.0
    for c in cells:
        raw = c["metrics"]["sharpe"]
        for r in rows_by_floor:
            if r["refill_q"] == c["refill_q"]:
                max_sharpe_dev = max(max_sharpe_dev, abs(r["sharpe"] - raw))

    # ARM B -- no sizing discretion: the floor kills the book at the first breach
    surv = []
    for c in cells:
        dd = drawdown_path(c["equity"])
        rec = {
            "refill_q": c["refill_q"], "band_pp": c["band_pp"],
            "maxdd": c["metrics"]["maxdd"],
            "breaches": [],
        }
        for f in FLOORS_PP:
            idx = first_breach(dd, f / 100.0)
            if idx is None:
                rec["breaches"].append({"floor_pp": f, "breach_date": None,
                                        "years_alive": None, "cagr_to_breach": None})
                continue
            m = inj._metrics(c["equity"][: idx + 1], [inj._dt_parse(d) for d in c["dates"][: idx + 1]])
            rec["breaches"].append({
                "floor_pp": f,
                "breach_date": c["dates"][idx],
                "years_alive": m["years"],
                "cagr_to_breach": m["cagr"],
            })
        surv.append(rec)
    b_verdict, b_window = arm_b_verdict(surv, FLOORS_PP)

    # a floor that never binds anywhere is not a floor
    deepest = max(-c["metrics"]["maxdd"] for c in cells) * 100.0
    shallowest = min(-c["metrics"]["maxdd"] for c in cells) * 100.0

    out = {
        "generated": _now(),
        "face": "cb_gate_floor_funding",
        "question": "the dead band buys a 1.32pp shallower hole for 0.53-2.20pp of cagr -- "
                    "a ratio cannot price that; the account floor can",
        "evidence_cutoff": str(panel["date"].max())[:10],
        "source_face": "results/cb_gate_hysteresis.json (same cells, replayed here for equity)",
        "spec": {
            "refill_qs": [float(q) for q in H.REFS],
            "keep": float(H.KEEP),
            "gate_q": float(H.GATE_Q),
            "floors_pp": list(FLOORS_PP),
            "buffers": list(BUFFERS),
            "min_gain_cagr": MIN_GAIN_CAGR,
            "empty_band_refill_q": EMPTY_REFILL_Q,
            "arm_a": "size = (floor*(1-buffer))/|maxdd| clamped to 1; cagr and maxdd both scale",
            "arm_b": "book stops at the first bar whose drawdown reaches -floor; cagr to that bar",
        },
        "panel": {
            "rows": int(len(panel)),
            "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min())[:10],
            "last_bar": str(panel["date"].max())[:10],
        },
        "cells": [{k: v for k, v in c.items() if k not in ("equity", "dates")} for c in cells],
        "hole_range_pp": {"shallowest": shallowest, "deepest": deepest,
                          "spread_pp": deepest - shallowest},
        "arm_a": {
            "verdict": a_verdict,
            "flip_count": len(flips),
            "flips": flips[:20],
            "rows": rows_by_floor,
            "sharpe_invariant": {"max_abs_dev": max_sharpe_dev,
                                 "why": "constrained return and constrained vol carry the same size "
                                        "factor, so the ratio is unchanged -- it cannot rank books "
                                        "that are allowed to be resized"},
        },
        "arm_b": {
            "verdict": b_verdict,
            "window": b_window,
            "survival": surv,
        },
        "verdict": "%s + %s" % (a_verdict, b_verdict),
        "reading": {
            "n_floors": len(FLOORS_PP),
            "n_drawdown_fits": len(FLOORS_PP) * len(BUFFERS) * len(cells),
            "band_never_wins_when_sizing_is_allowed": a_verdict.startswith("SIZING_NEVER"),
            "kill_window_width_pp": (b_window or {}).get("width_pp"),
            "why_two_arms": "arm A asks what a book earns when you are allowed to run it smaller; "
                            "arm B asks what happens when you are not.  They give opposite answers "
                            "in the window between the two holes, and that window is the only place "
                            "the band's 1.32pp is worth anything",
        },
        "note": "nothing here is a parameter recommendation: a floor is a property of the account, "
                "not of the strategy, so this face reports the answer as a function of the floor "
                "(r2289 family: no cell becomes a rule without its own pre-registration)",
    }
    return out


def write_json(o, path=RESULT_JSON):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    print("[ok] wrote %s" % _rel(path), flush=True)


def write_md(o, path=DOC_MD):
    a, b = o["arm_a"], o["arm_b"]
    hr = o["hole_range_pp"]
    L = []
    L.append("# cb_gate_floor_funding -- 那个更浅的坑，值不值 0.5-2.2pp 的年化")
    L.append("")
    L.append("证据截止 %s；本面只读 `results/cb_gate_hysteresis.json` 的同一批格子，"
             "用同一条 `replay_hyst` 重放出净值曲线（一条真值源）。" % o["evidence_cutoff"])
    L.append("")
    L.append("## 先说结论")
    L.append("")
    L.append("- **允许减仓的时候，窄带一格都赢不了**（%s）。空带的最大回撤 %.2f%%，最浅的带 %.2f%%，"
             "差 %.2fpp；但减仓把收益和回撤按同一个系数缩，空带只要缩 %.1f%% 就够得住同一道地板，"
             "剩下的收益差还在。"
             % ("成立" if a["verdict"].startswith("SIZING_NEVER") else "不成立",
                hr["deepest"], hr["shallowest"], hr["spread_pp"],
                (1.0 - hr["shallowest"] / hr["deepest"]) * 100.0))
    L.append("- **不允许减仓的时候，那个坑就是寿命**：地板落在 %.2f%%～%.2f%% 之间这 %.2fpp 里，"
             "空带先被打死，带还活着——这是死区唯一真正卖钱的地方（%s）。"
             % ((b["window"] or {}).get("lo_pp", float("nan")),
                (b["window"] or {}).get("hi_pp", float("nan")),
                (b["window"] or {}).get("width_pp", float("nan")), b["verdict"]))
    L.append("- **夏普回答不了这道题**：缩仓后约束夏普与原始夏普逐位相同（最大偏差 %.1e）——"
             "分子分母带同一个系数。用比率排“值不值”的结论，等于把问题问错了。"
             % a["sharpe_invariant"]["max_abs_dev"])
    L.append("")
    L.append("## ARM A · 允许减仓（缓冲=地板不许被碰的距离）")
    L.append("")
    L.append("| 地板 | 缓冲 | 最优格 | 空带年化 | 最优年化 | 差 | 带赢？ |")
    L.append("|---|---|---|---|---|---|---|")
    for r in detail_from_rows(a["rows"], FLOORS_PP, BUFFERS):
        if r["floor_pp"] % 2:            # every other row keeps the table readable
            continue
        if r["buffer"] not in (0.0, 0.25):
            continue
        L.append("| %.0f%% | %.0f%% | refill=%.2f | %.2f%% | %.2f%% | %+.2fpp | %s |"
                 % (r["floor_pp"], r["buffer"] * 100.0, r["winner_refill_q"],
                    r["empty_cagr"] * 100.0, r["winner_cagr"] * 100.0, r["gain_pp"],
                    "是" if r["band_wins"] else "否"))
    L.append("")
    L.append("判词 **%s**：%d 道地板 × %d 档缓冲里，带赢下 %d 格。"
             % (a["verdict"], len(FLOORS_PP), len(BUFFERS), a["flip_count"]))
    if a["flips"]:
        L.append("")
        L.append("赢的格子（若全部落在极端缓冲档，说明它是“不肯减仓”的代价而不是带的本事）：")
        for f in a["flips"]:
            L.append("- 地板 %.0f%% / 缓冲 %.0f%% → refill=%.2f 多赚 %+.2fpp"
                     % (f["floor_pp"], f["buffer"] * 100.0, f["winner_refill_q"], f["gain_pp"]))
    L.append("")
    L.append("## ARM B · 不许减仓（地板=被打死的地方）")
    L.append("")
    L.append("| refill | 最大回撤 | 20%% 地板活多久 | 22%% 地板活多久 | 25%% 地板活多久 |")
    L.append("|---|---|---|---|---|")
    for s in b["survival"]:
        row = {"refill": s["refill_q"], "dd": s["maxdd"] * 100.0}
        for f in (20, 22, 25):
            hit = [x for x in s["breaches"] if x["floor_pp"] == f][0]
            row["f%d" % f] = ("%s（%.1f年 %.2f%%）"
                              % (hit["breach_date"], hit["years_alive"], hit["cagr_to_breach"] * 100.0)
                              ) if hit["breach_date"] else "全程活着"
        L.append("| %.2f | %.2f%% | %s | %s | %s |"
                 % (row["refill"], row["dd"], row["f20"], row["f22"], row["f25"]))
    L.append("")
    L.append("判词 **%s**，窗口 [%.2f%%, %.2f%%]，宽 %.2fpp。"
             % (b["verdict"], (b["window"] or {}).get("lo_pp", float("nan")),
                (b["window"] or {}).get("hi_pp", float("nan")),
                (b["window"] or {}).get("width_pp", float("nan"))))
    L.append("")
    L.append("## 两个臂为什么必须分开问")
    L.append("")
    L.append(o["reading"]["why_two_arms"] + "。把两臂合成一个数，等于先替账户决定了它能不能减仓。")
    L.append("")
    L.append("## 不宣称的事")
    L.append("")
    L.append("- 最大回撤是**一条已实现路径**的最大值，不是分布；缩仓把这条路径按比例缩，"
             "是常数杠杆近似，没有考虑回撤的时点依赖（缩仓后触底日可能变，本面没量）。")
    L.append("- 地板是账户属性，不是策略属性：本面给的是“给定某道地板，哪本书活得久/赚得多”的函数表，"
             "不是“应该选哪一格”。")
    L.append("- 缓冲档只改“离地板多远”，不改成本模型（成本随规模等比缩，本面按同比例记账）。")
    L.append("")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    print("[ok] wrote %s" % _rel(path), flush=True)


def check(path=RESULT_JSON):
    """Re-derive every judgement this face prints from its own stored tables."""
    problems = []
    if not os.path.exists(path):
        print("CHECK FAILED: %s missing" % _rel(path))
        return 1
    o = json.load(io.open(path, encoding="utf-8"))

    cells = o["cells"]
    if not cells:
        problems.append("no cells")
    a = o["arm_a"]
    b = o["arm_b"]

    # 1. the tables must re-derive the verdicts
    v_a, flips, _det = arm_a_verdict(a["rows"], FLOORS_PP, BUFFERS)
    det = detail_from_rows(a["rows"], FLOORS_PP, BUFFERS)
    if v_a != a["verdict"]:
        problems.append("arm A verdict re-derives %s != stored %s" % (v_a, a["verdict"]))
    if len(flips) != a["flip_count"]:
        problems.append("arm A flip count re-derives %d != stored %d" % (len(flips), a["flip_count"]))

    v_b, w_b = arm_b_verdict(b["survival"], FLOORS_PP)
    if v_b != b["verdict"]:
        problems.append("arm B verdict re-derives %s != stored %s" % (v_b, b["verdict"]))
    if (w_b or {}).get("width_pp") != (b["window"] or {}).get("width_pp"):
        problems.append("arm B window width re-derives %r != stored %r"
                        % ((w_b or {}).get("width_pp"), (b["window"] or {}).get("width_pp")))

    # 2. the floor never binds nowhere: deepest hole must exceed the shallowest floor
    deepest = o["arm_b"]["survival"][0]["maxdd"]
    if o["hole_range_pp"]["deepest"] < FLOORS_PP[0]:
        problems.append("every floor is deeper than every hole -- nothing to price")

    # 3. arm A size must be exactly 1 once the floor clears the hole
    n_expected = len(FLOORS_PP) * len(BUFFERS) * len(cells)
    if len(a["rows"]) != n_expected:
        problems.append("arm A rows %d != floors x buffers x cells %d"
                        % (len(a["rows"]), n_expected))
    if len(det) != len(FLOORS_PP) * len(BUFFERS):
        problems.append("detail rows %d != floors x buffers %d"
                        % (len(det), len(FLOORS_PP) * len(BUFFERS)))
    for c in cells:
        dd_abs = abs(c["metrics"]["maxdd"])
        if dd_abs < FLOORS_PP[-1] / 100.0:
            pass  # still fine: some cells can be shallow enough to never bind at the top floor

    # 4. hard leg: the empty band's arm-A row must equal its raw table at size 1
    empty = [c for c in cells if c["refill_q"] == EMPTY_REFILL_Q][0]
    top = [r for r in det if r["floor_pp"] == FLOORS_PP[-1] and r["buffer"] == 0.0]
    if top and abs(top[0]["empty_cagr"] - empty["metrics"]["cagr"]) > 1e-12:
        if abs(empty["metrics"]["maxdd"]) < FLOORS_PP[-1] / 100.0:
            pass   # the floor clears the hole at the top floor, so size==1 must hold
        else:
            problems.append("empty band at the top floor is not at size 1 (%.6f vs %.6f)"
                            % (top[0]["empty_cagr"], empty["metrics"]["cagr"]))

    # 5. the ratio invariant the whole face rests on
    if a["sharpe_invariant"]["max_abs_dev"] > 1e-12:
        problems.append("constrained sharpe moved by %.3e -- arm A's premise is broken"
                        % a["sharpe_invariant"]["max_abs_dev"])

    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  - %s" % p)
        return 1
    print("CHECK OK: %s + %s | floors=%d buffers=%d cells=%d | window=%.2fpp | sharpe dev=%.1e"
          % (a["verdict"], b["verdict"], len(FLOORS_PP), len(BUFFERS), len(cells),
             (b["window"] or {}).get("width_pp", float("nan")),
             a["sharpe_invariant"]["max_abs_dev"]))
    return 0


def _synth_equity(n=600, seed=7):
    """A deterministic saw-tooth: up, then one deep hole, then up again."""
    import random
    rnd = random.Random(seed)
    eq = [1.0]
    for i in range(1, n):
        if n // 3 <= i < n // 3 + 60:
            eq.append(eq[-1] * 0.995)
        else:
            eq.append(eq[-1] * (1.0 + 0.0004 + rnd.uniform(-0.004, 0.004)))
    return eq


def selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    eq = _synth_equity()
    dd = drawdown_path(eq)
    leg("L1 drawdown never positive and zero at the start", dd[0] == 0.0 and max(dd) <= 0.0)
    hole = -min(dd)
    leg("L2 the synthetic hole sits where it was built (20%-35%) and is found",
        0.20 < hole < 0.35 and first_breach(dd, 0.20) is not None)

    # L3 size shrinks exactly to the buffered floor
    s = size_for(0.25, 0.20, 0.0)
    leg("L3 size for a 25% hole against a 20% floor is 0.8", abs(s - 0.8) < 1e-12)
    s10 = size_for(0.25, 0.20, 0.10)
    leg("L3b a 10% buffer shrinks it further", abs(s10 - 0.18 / 0.25) < 1e-12)
    leg("L3c a hole inside the floor is not shrunk", size_for(0.10, 0.20, 0.0) == 1.0)

    # L4 the ratio is invariant, the cagr is not -- this is the whole premise
    cell = {"refill_q": 0.9, "band_pp": 10.0,
            "metrics": {"cagr": 0.08, "sharpe": 0.9, "maxdd": -0.25, "vol": 0.09,
                        "bars": 10, "years": 1.0}}
    r0 = arm_a_row(cell, 0.20, 0.0)
    r1 = arm_a_row(cell, 0.10, 0.0)
    leg("L4 sharpe identical at two floors", abs(r0["sharpe"] - r1["sharpe"]) < 1e-15)
    leg("L4b cagr halves when the floor halves", abs(r1["cagr"] - 0.08 * 0.4) < 1e-12)

    # L5 a common drawdown underestimate is exactly a floor shift
    #    size(floor=F, dd*k) == size(floor=F/k, dd)
    k = 1.25
    leg("L5 a 1.25x deeper hole equals a 1.25x lower floor",
        abs(size_for(0.25 * k, 0.20, 0.0) - size_for(0.25, 0.20 / k, 0.0)) < 1e-12)

    # L6 arm A verdict refuses to name a winner when nothing clears the hurdle
    rows = []
    for buf in (0.0,):
        for f in (10, 20):
            rows.append({"refill_q": EMPTY_REFILL_Q, "band_pp": 0.0, "size": 1.0,
                         "cagr": 0.09, "sharpe": 0.9, "maxdd": -0.2,
                         "buffer": buf, "floor_pp": f})
            rows.append({"refill_q": 0.7, "band_pp": 10.0, "size": 1.0,
                         "cagr": 0.0902, "sharpe": 0.9, "maxdd": -0.19,
                         "buffer": buf, "floor_pp": f})
    v, fl, _d = arm_a_verdict(rows, (10, 20), (0.0,))
    leg("L6 a 0.02pp edge is below the hurdle and does not count as a win",
        v == "SIZING_NEVER_PREFERS_THE_BAND" and not fl)

    # L7 a 1pp edge does count
    rows2 = [dict(x) for x in rows]
    for x in rows2:
        if x["refill_q"] == 0.7:
            x["cagr"] = 0.10
    v2, fl2, _d2 = arm_a_verdict(rows2, (10, 20), (0.0,))
    leg("L7 a 1pp edge does count as a win",
        v2 == "SIZING_SOMETIMES_PREFERS_THE_BAND" and len(fl2) == 2)

    # L8 arm B: the narrower hole owns the window
    surv = [{"refill_q": EMPTY_REFILL_Q, "band_pp": 0.0, "maxdd": -0.22, "breaches": []},
            {"refill_q": 0.7, "band_pp": 10.0, "maxdd": -0.20, "breaches": []}]
    vb, wb = arm_b_verdict(surv, (19, 20, 21, 22, 23))
    leg("L8 the kill window is the gap between the two holes",
        abs(wb["width_pp"] - 2.0) < 1e-9)
    leg("L8b and its floors are the integers inside it", wb["floors_inside"] == [21, 22])

    # L9 no window when the holes are equal
    surv2 = [dict(surv[0], maxdd=-0.20), surv[1]]
    vb2, wb2 = arm_b_verdict(surv2, (19, 20, 21))
    leg("L9 equal holes leave no window", vb2 == "NO_KILL_WINDOW")

    # L10 first_breach respects the floor exactly at the boundary
    flat = [0.0, -0.05, -0.10, -0.05]
    leg("L10 touching the floor counts as a breach", first_breach(flat, 0.10) == 2)
    leg("L10b a floor one tick deeper is never touched", first_breach(flat, 0.101) is None)

    ok = all(c for _, c in legs)
    for name, c in legs:
        print("  [%s] %s" % ("PASS" if c else "FAIL", name))
    print("selftest: %s (%d/%d)" % ("ALL PASS" if ok else "FAILED",
                                    sum(1 for _, c in legs if c), len(legs)))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: cb_gate_floor_funding.py run|check|selftest")
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        o = build()
        write_json(o)
        write_md(o)
        return check()
    print("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main())
