"""The ladder that carries 20M: does it also clear the year axis the width path fails? (r2704)

r2686 measured the YEAR axis on the width family: the only widths that reach the
20,000,000 floor (N35/N40) are refused on Y4_top2_share (~80% of the years' money
comes from two years) and deepen the only loss year as width grows.

r2702 measured a different way to the same floor: hold 12 names, blank the leg
that binds the 5%-of-ADV ceiling, let the engine fill the 12th seat, repeat. That
ladder reaches 22,944,115 at rung 6 with -0.05pp of full-window CAGR and an
unchanged drawdown -- but it never read the year axis.

Two instruments, one floor. This face runs the rung books through the SAME frozen
year gate (candidate_year_gate.year_checks / verdict, rows built by
etf_book_width_year_gate.year_rows) and prints, per rung, the gate word at that
rung's OWN ceiling. The question it answers is not "how much can the book take"
(r2702) but "when it takes 20M this way, does the year gate still refuse it".

Verdict rules are pre-declared below and read before the numbers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import candidate_year_gate as G                        # noqa: E402  the frozen year gate
import etf_book_binding_leg_swap as S                  # noqa: E402  one copy of the ruler
import etf_book_capacity_ladder as L                   # noqa: E402  the ladder's own loop pieces
import etf_book_production as P                        # noqa: E402  the card's own engine
import etf_book_width_year_gate as W                   # noqa: E402  one copy of year_rows
import face_input_gate as FIG                          # noqa: E402  bar + pin rulers

SCHEMA = "etf-book-ladder-year-axis/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_ladder_year_axis.json")
MD = os.path.join(ROOT, "research", "ETF_BOOK_LADDER_YEAR_AXIS.md")
LADDER = os.path.join(ROOT, "results", "etf_book_capacity_ladder.json")
WIDE_GATE = os.path.join(ROOT, "results", "etf_book_width_year_gate.json")

# r2852: this face stayed green while the panel walked from 12-09 to 12-11 (r2851 measured
# DRIFT on 9 keys) because its check only compared two bars it wrote itself. The bytes it
# measured on are pinned at write time; a moved byte is STALE + rc3, never "fine".
INPUTS = [
    "results/etf_book_capacity_ladder.json",
    "results/etf_book_width_year_gate.json",
    "scripts/candidate_year_gate.py",
    "scripts/etf_book_capacity_ladder.py",
    "scripts/etf_book_width_year_gate.py",
    "scripts/etf_book_binding_leg_swap.py",
    "scripts/etf_book_production.py",
]

CAPITAL_TARGET = L.CAPITAL_TARGET
MAX_RUNGS = L.MAX_RUNGS
MIN_MOVE = L.MIN_MOVE
CEIL_TOL = S.DRIFT_ABS          # one whole yuan; the ruler's own published tolerance

# Pre-declared verdict rules. Read them before the numbers, not after.
VERDICT_RULES = [
    "the rebuilt rungs do not reproduce the published ladder (ceiling or picks) -> LADDER_NOT_REPRODUCED",
    "no rung's own ceiling reaches the capital floor -> LADDER_NEVER_REACHES_THE_FLOOR",
    "the first floor-reaching rung's year word is ADMIT -> THE_LADDER_CLEARS_BOTH_AXES",
    "that word is CONDITIONAL -> THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING",
    "that word is REFUSE -> THE_LADDER_REACHES_THE_FLOOR_BUT_THE_YEARS_REFUSE_IT",
    "that word is CAPACITY_LIMITED (floor check false at its own ceiling) -> UNMEASURABLE",
]


# ---------------------------------------------------------------- helpers
def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _sha16(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except Exception:
        return None


def _fmt(v):
    return "n/a" if v is None else f"{v:,.0f}"


def join_published(rungs, published, tol=CEIL_TOL):
    """Did the rebuilt rungs reproduce the published ladder, rung for rung?

    A rebuilt book that differs from the one the ladder published is a different
    book, and any year reading on it would be a reading of something else. The
    join compares the ceiling (within the ruler's own tolerance) and the picks.
    """
    pub = [r for r in (published or {}).get("rungs") or []]
    if not pub or len(pub) != len(rungs):
        return {"ok": False, "why": "rung count differs", "compared": 0}
    for a, b in zip(rungs, pub):
        ca, cb = a.get("strict_ceiling_cny"), b.get("strict_ceiling_cny")
        if ca is None or cb is None or abs(float(ca) - float(cb)) > tol:
            return {"ok": False, "why": "ceiling rung %s" % a.get("rung"),
                    "compared": int(a.get("rung") or 0)}
        if sorted(a.get("picks") or []) != sorted(b.get("picks") or []):
            return {"ok": False, "why": "picks rung %s" % a.get("rung"),
                    "compared": int(a.get("rung") or 0)}
    return {"ok": True, "why": None, "compared": len(pub),
            "published_sha16": _sha16(LADDER),
            "max_abs_ceiling_gap_cny": max(abs(float(a["strict_ceiling_cny"])
                                              - float(b["strict_ceiling_cny"]))
                                           for a, b in zip(rungs, pub))}


def year_word(ser, ceiling_cny):
    """The frozen gate's word for one rung, at that rung's own ceiling."""
    rows = W.year_rows(ser, last_year=int(ser.index[-1].year))
    y = G.year_checks(rows, ceiling_cny)
    return {"year_rows": rows, "year_metrics": y["metrics"], "year_checks": y["checks"],
            "year_verdict": G.verdict(y)}


def failed_checks(year_checks):
    return [k for k in ("Y1_positive_years_share", "Y2_median_positive",
                        "Y3_worst_year", "Y4_top2_share") if not year_checks.get(k)]


def year_axis_verdict(rungs, join_ok, target=CAPITAL_TARGET):
    if not join_ok:
        return "LADDER_NOT_REPRODUCED"
    reaching = [r for r in rungs if (r.get("strict_ceiling_cny") or 0) >= target]
    if not reaching:
        return "LADDER_NEVER_REACHES_THE_FLOOR"
    word = reaching[0].get("year_verdict")
    if word == "ADMIT":
        return "THE_LADDER_CLEARS_BOTH_AXES"
    if word == "CONDITIONAL":
        return "THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING"
    if word == "REFUSE":
        return "THE_LADDER_REACHES_THE_FLOOR_BUT_THE_YEARS_REFUSE_IT"
    return "UNMEASURABLE"


# ---------------------------------------------------------------- build
def rebuild_ladder(panel=None, return_series=False):
    """L.build's loop, keeping each rung's equity series.

    Same ruler, same engine, same stop conditions -- the only addition is the
    series, which L.build throws away. `join_published` proves the books are the
    published ones, so this is not a second ladder.
    """
    if panel is None:
        close, openp, amt, score, cls, n_flip = P.prep_panel()
    else:
        close, openp, amt, score, cls = panel
        n_flip = None
    bar = str(close.index[-1].date())
    hist = close.notna().cumsum()
    elig = (amt >= P.E.MIN_AMT) & (hist >= P.E.MIN_HIST)

    stats_cur, diag_cur, ser_cur = L._run_arm(close, openp, amt, score)
    base_held = L.held_counter(diag_cur)

    rungs, stopped, dropped = [], "max_rungs", []
    series = []
    score_cur, prev_held, prev_stats = score, base_held, stats_cur
    base_ceiling = None

    for k in range(0, MAX_RUNGS + 1):
        masked = score_cur.where(elig)
        picks, scale, dec, fresh = S.book_in_force(close, openp, amt, score_cur, masked,
                                                   diag=diag_cur)
        weights = [(s, scale / max(1, len(picks))) for s in picks]
        ceil, miss = S.ceilings_for(weights, bar)
        arm = S.arm_reading(ceil, miss, scale, stats_cur)
        arm.update({"picks": list(picks), "decided_bar": str(dec.date()),
                    "is_decision_bar": bool(fresh), "rung": k,
                    "dropped": list(dropped),
                    "leg_dropped": dropped[-1] if k > 0 else None,
                    "leg_held_in_baseline": base_held.get(dropped[-1], 0) if k > 0 else None,
                    "leg_held_in_prev_rung": prev_held.get(dropped[-1], 0) if k > 0 else None})
        if k == 0:
            base_ceiling = arm.get("strict_ceiling_cny")
        arm["multiple_vs_base"] = (round(arm["strict_ceiling_cny"] / base_ceiling, 6)
                                   if base_ceiling and arm.get("strict_ceiling_cny") else None)
        arm["cagr_delta_pp_vs_base"] = (
            round((arm["cagr_full"] - rungs[0]["cagr_full"]) * 100.0, 6)
            if k > 0 and arm.get("cagr_full") is not None
            and rungs[0].get("cagr_full") is not None else None)
        arm.update(year_word(ser_cur, arm.get("strict_ceiling_cny")))
        rungs.append(arm)
        series.append(ser_cur)
        prev_held, prev_stats = L.held_counter(diag_cur), stats_cur

        if arm.get("names_unmeasured"):
            stopped = "unmeasured"
            break
        if k > 0 and (arm.get("multiple_vs_base") or 1.0) < MIN_MOVE:
            stopped = "stalled"
            break
        if (arm.get("strict_ceiling_cny") or 0) >= CAPITAL_TARGET:
            stopped = "target_reached"
            break
        if k >= MAX_RUNGS:
            stopped = "max_rungs"
            break
        binding = arm.get("strict_ceiling_binding")
        if not binding or binding in dropped:
            stopped = "exclusion_did_not_take"
            break
        dropped = L.next_dropped(dropped, binding)
        score_cur = score.copy()
        for s in dropped:
            if s in score_cur.columns:
                score_cur[s] = float("nan")
        stats_cur, diag_cur, ser_cur = L._run_arm(close, openp, amt, score_cur)

    return {"bar": bar, "rungs": rungs, "stopped": stopped, "n_flip": n_flip,
            "decisions": len(diag_cur), "base_held": base_held,
            "series": series if return_series else None}


def width_contrast():
    """What the width instrument said on the same axis (r2686's own words)."""
    d = _read_json(WIDE_GATE) or {}
    cells = {c.get("cell"): c for c in d.get("cells") or []}
    reaching = [c for c in cells.values()
                if (c.get("aum_5pct") or 0) >= CAPITAL_TARGET]
    return {"source_sha16": _sha16(WIDE_GATE),
            "reaching_cells": [c.get("cell") for c in reaching],
            "reaching_verdicts": {c.get("cell"): c.get("gate_verdict") for c in reaching},
            "headline": (d.get("headline") or {}).get("verdict")}


def build(panel=None):
    t0 = datetime.now()
    pub = _read_json(LADDER) or {}
    r = rebuild_ladder(panel)
    join = join_published(r["rungs"], pub)
    verdict = year_axis_verdict(r["rungs"], join["ok"])

    target = next((x for x in r["rungs"]
                   if (x.get("strict_ceiling_cny") or 0) >= CAPITAL_TARGET), None)
    base = r["rungs"][0]
    moved = []
    for x in r["rungs"][1:]:
        moved.append({
            "rung": x["rung"],
            "worst_year_pp_vs_base": round((x["year_metrics"].get("worst") or 0.0)
                                           - (base["year_metrics"].get("worst") or 0.0), 4),
            "top2_share_vs_base": round((x["year_metrics"].get("top2_share") or 0.0)
                                        - (base["year_metrics"].get("top2_share") or 0.0), 4),
        })

    payload = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": r["bar"],
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "source": {"engine": "etf_book_capacity_ladder._run_arm (the ladder's own runs)",
                   "ruler": "etf_book_binding_leg_swap.ceilings_for",
                   "year_gate": "candidate_year_gate.year_checks / verdict",
                   "year_rows": "etf_book_width_year_gate.year_rows",
                   "ladder_sha16": _sha16(LADDER),
                   "panel_flips_repaired": r["n_flip"]},
        "criteria": {"capital_floor_cny": CAPITAL_TARGET, "max_rungs": MAX_RUNGS,
                     "min_move_multiple": MIN_MOVE, "ceiling_tol_cny": CEIL_TOL,
                     "worst_year_floor_pp": G.WORST_YEAR_FLOOR_PP,
                     "top2_share_max": G.TOP2_SHARE_MAX,
                     "positive_years_share_min": G.POSITIVE_YEARS_SHARE,
                     "verdict_rules": VERDICT_RULES},
        "history": {"decisions": r["decisions"], "baseline_held": r["base_held"]},
        "join": join,
        "rungs": r["rungs"],
        "year_shift_vs_base": moved,
        "target_rung": ({"rung": target["rung"],
                         "leg": target.get("leg_dropped"),
                         "ceiling_cny": target.get("strict_ceiling_cny"),
                         "multiple_vs_base": target.get("multiple_vs_base"),
                         "year_verdict": target.get("year_verdict"),
                         "failed_checks": failed_checks(target.get("year_checks") or {}),
                         "worst_year": target.get("year_metrics", {}).get("worst"),
                         "top2_share": target.get("year_metrics", {}).get("top2_share"),
                         "cagr_delta_pp_vs_base": target.get("cagr_delta_pp_vs_base")}
                        if target else None),
        "width_contrast": width_contrast(),
        "verdict": verdict,
        "stop_reason": r["stopped"],
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 1),
    }
    payload["sentences"] = sentences(payload)
    payload["sentence"] = payload["sentences"][0]
    return payload


# ---------------------------------------------------------------- render
def sentences(p):
    v = p.get("verdict")
    if v == "LADDER_NOT_REPRODUCED":
        return ["重跑出来的梯子和已发布的那张对不上（%s），这一面不给年度读数——它量的会是另一本书。"
                % (p.get("join") or {}).get("why")]
    if v == "LADDER_NEVER_REACHES_THE_FLOOR":
        return ["梯子走完也没有一级把自己的容量抬到 %s：这本书靠换腿到不了地板。"
                % _fmt(p["criteria"]["capital_floor_cny"])]
    tr = p.get("target_rung") or {}
    first_word = tr.get("year_verdict")
    base = (p.get("rungs") or [{}])[0]
    wc = p.get("width_contrast") or {}
    out = ["第 %d 级把自己的容量抬到 %s（%.2fx，年化相对基线 %+.2fpp），同一把冻结年门在它自己的容量上给的词是 %s。"
           % (tr.get("rung") or 0, _fmt(tr.get("ceiling_cny")),
              tr.get("multiple_vs_base") or 0.0, tr.get("cagr_delta_pp_vs_base") or 0.0,
              first_word)]
    if v == "THE_LADDER_REACHES_THE_FLOOR_BUT_THE_YEARS_REFUSE_IT":
        fails = "、".join(tr.get("failed_checks") or [])
        out.append("失败的是 %s：最差年 %+.2fpp（线 %.1f），前两年占比 %.1f%%（线 %.0f%%）。"
                   "宽度那条路在同一条轴上也是被 Y4 拒的——换腿把容量抬过地板，没有把年份这条轴治好。"
                   % (fails, tr.get("worst_year") or 0.0, G.WORST_YEAR_FLOOR_PP,
                      (tr.get("top2_share") or 0.0) * 100.0, G.TOP2_SHARE_MAX * 100.0))
    elif v == "THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING":
        fails = "、".join(tr.get("failed_checks") or [])
        out.append("只差一项 %s：最差年 %+.2fpp（线 %.1f），前两年占比 %.1f%%（线 %.0f%%）。"
                   "但这一项在基线书上就已经失败（%.1f%%）——换腿只把它挪了 %+.2fpp，"
                   "Y4 是这段收益历史的性质，不是容量或腿位的性质。"
                   % (fails, tr.get("worst_year") or 0.0, G.WORST_YEAR_FLOOR_PP,
                      (tr.get("top2_share") or 0.0) * 100.0, G.TOP2_SHARE_MAX * 100.0,
                      ((base.get("year_metrics") or {}).get("top2_share") or 0.0) * 100.0,
                      (((tr.get("top2_share") or 0.0)
                        - ((base.get("year_metrics") or {}).get("top2_share") or 0.0)) * 100.0)))
    elif v == "THE_LADDER_CLEARS_BOTH_AXES":
        out.append("容量与年份两条轴在这条路上同时过线：这是宽度那条路做不到的。")
    shift = [x for x in p.get("year_shift_vs_base") or []
             if x["rung"] == tr.get("rung")]
    if shift:
        s = shift[0]
        out.append("和基线书相比，这一级最差年 %+.2fpp、前两年占比 %+.1fpp；基线书自己的年词是 %s。"
                   % (s["worst_year_pp_vs_base"], s["top2_share_vs_base"] * 100.0,
                      base.get("year_verdict")))
    if wc.get("reaching_cells"):
        out.append("宽度面那边：够到地板的格子 %s，年词 %s。"
                   % ("、".join(wc["reaching_cells"]),
                      "、".join("%s=%s" % (k, vv) for k, vv in
                                (wc.get("reaching_verdicts") or {}).items())))
    return out


def render_md(p):
    lines = ["# ETF 书：换腿抬到 2,000 万之后，年份这条轴过不过（r2704）", "",
             "数据截面 %s ｜ 判词 **%s** ｜ 停止原因 `%s`"
             % (p.get("evidence_cutoff"), p.get("verdict"), p.get("stop_reason")), ""]
    for s in p.get("sentences") or []:
        lines.append(s)
        lines.append("")
    lines += ["## 每一级：容量与年份两把尺子并排", "",
              "| 级 | 本级卡腿 | 容量上限（元） | 倍数 | 全窗年化 | 最差年 | 前两年占比 | 年词 | 失败项 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in p.get("rungs") or []:
        m = r.get("year_metrics") or {}
        lines.append("| %s | %s | %s | %.2f | %.4f | %s | %s | %s | %s |"
                     % (r.get("rung"), r.get("leg_dropped") or "—",
                        _fmt(r.get("strict_ceiling_cny")), r.get("multiple_vs_base") or 0.0,
                        r.get("cagr_full") or 0.0,
                        ("%+.2f" % m["worst"]) if m.get("worst") is not None else "n/a",
                        ("%.1f%%" % (m["top2_share"] * 100.0)) if m.get("top2_share") is not None else "n/a",
                        r.get("year_verdict"), "、".join(failed_checks(r.get("year_checks") or {})) or "—"))
    lines += ["", "## 逐年（每一级都是同一引擎、同一把尺子；丢腿顺序由尺子决定）", ""]
    years = sorted({row["year"] for r in p.get("rungs") or [] for row in r.get("year_rows") or []})
    if years:
        lines.append("| 级 | " + " | ".join(years) + " |")
        lines.append("|---|" + "---|" * len(years))
        for r in p.get("rungs") or []:
            by = {row["year"]: row for row in r.get("year_rows") or []}
            cells = []
            for y in years:
                row = by.get(y)
                if not row:
                    cells.append("—")
                else:
                    cells.append("%+.2f%s" % (row["net_pct"], "*" if row["partial"] else ""))
            lines.append("| %s | %s |" % (r.get("rung"), " | ".join(cells)))
        lines += ["", "`*` = 未过完的年份（年门按原口径把它算进 Y3/Y4，全年版另列）。"]
    tr = p.get("target_rung")
    if tr:
        lines += ["", "## 够到地板的那一级", "",
                  "- 第 **%s** 级：容量 **%s**（%.2fx），丢的腿是 %s，年化相对基线 **%+.2fpp**。"
                  % (tr["rung"], _fmt(tr["ceiling_cny"]), tr["multiple_vs_base"] or 0.0,
                     tr.get("leg") or "—", tr.get("cagr_delta_pp_vs_base") or 0.0),
                  "- 年门（同一把冻结尺子）：**%s**，失败项 %s；最差年 **%s**，前两年占比 **%s**。"
                  % (tr["year_verdict"], "、".join(tr.get("failed_checks") or []) or "无",
                     ("%+.2f" % tr["worst_year"]) if tr.get("worst_year") is not None else "n/a",
                     ("%.1f%%" % (tr["top2_share"] * 100.0)) if tr.get("top2_share") is not None else "n/a")]
    wc = p.get("width_contrast") or {}
    if wc.get("reaching_cells"):
        lines += ["", "## 对照：宽度那条路（r2686 的原话）", "",
                  "- 够到地板的格子：%s；年词：%s。"
                  % ("、".join(wc["reaching_cells"]),
                     "、".join("%s=%s" % (k, v) for k, v in (wc.get("reaching_verdicts") or {}).items()))]
    lines += ["", "## 口径与复跑", "",
              "- 引擎=梯子自己的 `_run_arm`（收盘决策→次日开盘成交，10bp 每边，8% 波动目标只降不升）；",
              "- 容量=5% × 每只腿 120 日最薄成交额（`etf_book_binding_leg_swap.ceilings_for`）；",
              "- 年门=`candidate_year_gate` 冻结判据（Y1 正年占比、Y2 中位年、Y3 最差年 ≥ %.1fpp、Y4 前两年占比 ≤ %.0f%%、C1 容量 ≥ 地板）；"
              % (G.WORST_YEAR_FLOOR_PP, G.TOP2_SHARE_MAX * 100.0),
              "- 年词是**年份轴自己的词**，不是准入裁决（r2688 勘正：`decision_block` 的否决尺是 S1/A1/K1，"
              "Y1–Y4 列在 `diagnostics_have_no_veto`）。这里引用它，是因为宽度那条路也是在同一把尺子上被拒的——"
              "两条路要在同一把尺子上比。",
              "- 复跑：`python scripts/etf_book_ladder_year_axis.py run`；自检 `selftest`；核对 `check`。", ""]
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


# ---------------------------------------------------------------- check
def check_payload(p, ladder=None):
    errs = []
    if p.get("schema") != SCHEMA:
        errs.append("schema")
    rungs = p.get("rungs") or []
    if not rungs:
        errs.append("rungs missing")
        return errs
    # the verdict must recompute from the rows this payload prints
    if year_axis_verdict(rungs, bool((p.get("join") or {}).get("ok"))) != p.get("verdict"):
        errs.append("verdict does not recompute")
    # each rung's year word must recompute from its own stored rows
    for r in rungs:
        y = G.year_checks(r.get("year_rows") or [], r.get("strict_ceiling_cny"))
        if y["checks"] != (r.get("year_checks") or {}):
            errs.append("rung %s checks" % r.get("rung"))
        if G.verdict(y) != r.get("year_verdict"):
            errs.append("rung %s verdict" % r.get("rung"))
    # the join must still hold against the published ladder on disk
    pub = ladder if ladder is not None else _read_json(LADDER)
    j = join_published(rungs, pub)
    if (j.get("ok"), j.get("compared")) != ((p.get("join") or {}).get("ok"),
                                            (p.get("join") or {}).get("compared")):
        errs.append("join drifted")
    # r2852: this used to compare our panel bar against the ladder's *decision* date
    # (rung0.decided_bar), which only coincides on a rebalance day -- refreshing the ladder
    # upstream turned the coincidence off and read as a failed check for a face that had
    # just been priced on the same panel (r1934: two rulers, one comparison).
    if pub:
        ladder_bar = pub.get("evidence_cutoff") or (pub.get("rungs") or [{}])[0].get("decided_bar")
        if str(p.get("evidence_cutoff")) != str(ladder_bar):
            errs.append("cutoff vs ladder")
    return errs


def run():
    p = build()
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    print("verdict", p["verdict"], "| rungs", len(p["rungs"]),
          "| join", (p.get("join") or {}).get("ok"), "| %.1fs" % p["elapsed_sec"])
    return 0


def render_from_file():
    """Re-render the page/JSON sentences without re-running the panel (seconds, not a minute)."""
    p = _read_json(RESULT)
    if not p:
        print("no result face to render")
        return 1
    p["sentences"] = sentences(p)
    p["sentence"] = p["sentences"][0]
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    render_md(p)
    print(p["sentence"])
    return 0


def check():
    p = _read_json(RESULT)
    if not p:
        print("CHECK FAILED: no result face")
        return 1
    stale = FIG.stale_reasons(p, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    errs = check_payload(p)
    if errs:
        print("CHECK FAILED: " + "; ".join(errs))
        return 1
    tr = p.get("target_rung") or {}
    print("CHECK OK rungs=%d target_rung=%s year_verdict=%s verdict=%s"
          % (len(p.get("rungs") or []), tr.get("rung"), tr.get("year_verdict"), p.get("verdict")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    def leg(ok, msg):
        nonlocal legs
        legs += 1
        if not ok:
            raise AssertionError("L%d %s" % (legs, msg))

    # L1 verdict words map one-to-one onto the reaching rung's own year word
    def rung(k, ceil, word):
        return {"rung": k, "strict_ceiling_cny": ceil, "picks": ["a"],
                "year_verdict": word, "year_checks": {}, "year_rows": []}
    leg(year_axis_verdict([rung(0, 1.0, "CAPACITY_LIMITED"),
                           rung(1, 25_000_000.0, "ADMIT")], True)
        == "THE_LADDER_CLEARS_BOTH_AXES", "ADMIT")
    leg(year_axis_verdict([rung(0, 1.0, "CAPACITY_LIMITED"),
                           rung(1, 25_000_000.0, "CONDITIONAL")], True)
        == "THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING", "CONDITIONAL")
    leg(year_axis_verdict([rung(0, 1.0, "CAPACITY_LIMITED"),
                           rung(1, 25_000_000.0, "REFUSE")], True)
        == "THE_LADDER_REACHES_THE_FLOOR_BUT_THE_YEARS_REFUSE_IT", "REFUSE")
    # L2 a rung below the floor cannot be the reaching rung even if its word is ADMIT
    leg(year_axis_verdict([rung(0, 19_999_999.0, "ADMIT")], True)
        == "LADDER_NEVER_REACHES_THE_FLOOR", "below floor")
    # L3 a failed join is its own word, never a year verdict
    leg(year_axis_verdict([rung(0, 25_000_000.0, "ADMIT")], False) == "LADDER_NOT_REPRODUCED",
        "join")
    # L4 the exact capital floor counts as reaching it (the ladder uses >=)
    leg(year_axis_verdict([rung(0, 20_000_000.0, "CONDITIONAL")], True)
        == "THE_LADDER_REACHES_THE_FLOOR_WITH_ONE_YEAR_CHECK_FAILING", "exact floor")
    # L5 the join tolerates the ruler's one-yuan rounding and nothing more
    pub = {"rungs": [{"strict_ceiling_cny": 1_000_000.0, "picks": ["a"], "rung": 0}]}
    leg(join_published([dict(rung(0, 1_000_001.0, "ADMIT"))], pub)["ok"], "1 yuan gap passes")
    leg(not join_published([dict(rung(0, 1_000_002.0, "ADMIT"))], pub)["ok"], "2 yuan gap fails")
    # L6 picks are part of the join: same ceiling on a different book is not the ladder
    leg(not join_published([{"rung": 0, "strict_ceiling_cny": 1_000_000.0, "picks": ["b"],
                             "year_verdict": "ADMIT"}], pub)["ok"], "picks")
    # L7 failed_checks names only the failed four, never the capacity column
    leg(failed_checks({"Y1_positive_years_share": True, "Y2_median_positive": True,
                       "Y3_worst_year": False, "Y4_top2_share": True,
                       "C1_capacity": False}) == ["Y3_worst_year"], "failed list")
    # L8 the year word on a synthetic curve follows the frozen gate, not a local copy
    import numpy as np
    import pandas as pd
    idx = pd.date_range("2020-01-01", "2023-12-31", freq="B")
    flat = pd.Series(np.linspace(1.0, 1.5, len(idx)), index=idx)
    w = year_word(flat, 25_000_000.0)
    leg(w["year_verdict"] == "ADMIT", "flat 4-year ADMIT: %s" % w["year_verdict"])
    leg(w["year_checks"]["C1_capacity"] is True, "capacity column checked")
    # L9 the same curve below the floor reads CAPACITY_LIMITED (not a year refusal)
    leg(year_word(flat, 1.0)["year_verdict"] == "CAPACITY_LIMITED", "capacity limited")
    # L10 a -20% year trips Y3 and refuses even when the book still ends up (the
    # gate's own ladder, not a local copy): 4 positive years cannot outvote Y3
    pieces, level = [], 1.0
    for year, ret in ((2020, 0.10), (2021, -0.20), (2022, 0.06), (2023, 0.06), (2024, 0.06)):
        days = pd.date_range("%d-01-01" % year, "%d-12-31" % year, freq="B")
        end = level * (1.0 + ret)
        pieces.append(pd.Series(np.linspace(level, end, len(days)), index=days))
        level = end
    crash = pd.concat(pieces)
    w2 = year_word(crash, 25_000_000.0)
    leg(w2["year_checks"]["Y3_worst_year"] is False, "Y3 trips on -20%%")
    leg(w2["year_verdict"] == "REFUSE", "REFUSE with one -20%% year: %s" % w2["year_verdict"])

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=("run", "check", "selftest", "render"))
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "render":
        return render_from_file()
    return run()


if __name__ == "__main__":
    sys.exit(main())
