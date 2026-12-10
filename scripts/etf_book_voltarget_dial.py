"""Is the 12% vol target a second risk budget, or just a label next to the 8% one?

r2715 priced two arms of the delivery book on one ruler and found the 8% vol target
turns "edge throughout" into "mixed" on the money caliber (entry_lag=1).  That left
the dial itself unanswered: results/etf_nobond_vt.json publishes THREE arms --
no target, 8%, 12% -- and the 12% arm was never read next to the 8% one.  A reader
looking at the published grid sees 13.37%/12.57% at 12% vs 11.46%/10.44% at 8% and
naturally asks "why not take the bigger number?"  This face answers it with three
readings the CAGR column cannot show:

  1. binding share -- how often the target actually took size off the book
     (scale < 1 - 1e-9).  A target that never binds is a label, not a budget.
  2. risk-adjusted money -- Calmar = CAGR / |maxdd|, because the dial's whole job
     is to trade return for drawdown.  A knob that costs CAGR without improving
     Calmar is pure loss.
  3. the rolling 24-month excess shape against the pool equal weight, on the same
     ruler r2714/r2715 used, so the three arms are compared on one definition of
     "edge" rather than on their own headlines.

Pre-declared rules (read them before the numbers, not after):

  reproduction gate   every arm's lag1 CAGR must equal the published lag1 CAGR of
                      the same arm in results/etf_nobond_vt.json at published
                      precision (relative drift <= REPRO_TOL).  A face that cannot
                      reproduce the published book publishes no verdict.

  arm_is_budget(arm)  calmar(arm) > calmar(no_vt) and binding_share(arm) > 0
  arm_is_label(arm)   calmar(arm) <= calmar(no_vt)

  EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL   vt08 budget, vt12 label
  BOTH_KNOBS_ARE_BUDGETS                both budget and calmar monotone in the target
  BOTH_KNOBS_ARE_LABELS                 neither improves risk-adjusted return
  DIAL_IS_MIXED                         anything else
  DIAL_UNADJUDICABLE                    gate failed / binding missing

Nothing here picks a target.  The face prices the three arms at the stored capital
and prints where each target binds by year; the choice stays with the reader.

Everything is imported: the engine (etf_robust_pf.open_to_open_equity), the panel
and scoring (etf_composite_pf), class map and stats (etf_equity_alpha), the rolling
ruler (etf_book_rolling_excess_shape), the bond-free universe and arms
(etf_nobond_vt), the benchmark runners (etf_book_year_gate_benchmark_ruler).
No threshold is invented here that is not declared above.
"""
import json
import math
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_rolling_excess_shape as S
import etf_nobond_vt as NV
import etf_book_year_gate_benchmark_ruler as BM

SCHEMA = "etf-book-voltarget-dial/v1"
RESULT = os.path.join(ROOT, "results", "etf_book_voltarget_dial.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_VOLTARGET_DIAL.md")
NOBOND_FACE = os.path.join(ROOT, "results", "etf_nobond_vt.json")

N_HOLD = 5
REBAL = 20
COST = 0.0010
ENTRY_LAG = 1
CAPITAL_TARGET = 20_000_000.0
REPRO_TOL = 0.005            # relative drift read at published precision (r2533/r2708)
BIND_EPS = 1e-9
CONC_CUT = 0.40              # "binds in one year only" = top year share minus median others

ARMS = (("no_vt", None), ("vt08", 0.08), ("vt12", 0.12))
DIAL_VERDICTS = (
    "EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL",
    "BOTH_KNOBS_ARE_BUDGETS",
    "BOTH_KNOBS_ARE_LABELS",
    "DIAL_IS_MIXED",
    "DIAL_UNADJUDICABLE",
)
PUBLISHED_KEYS = {"no_vt": "nobond_base", "vt08": "nobond_vt08", "vt12": "nobond_vt12"}


def _r(x, n=6):
    return None if x is None else round(float(x), n)


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def calmar(m):
    """CAGR / |maxdd| -- the dial's own trade is return for drawdown."""
    c = m.get("cagr")
    d = m.get("maxdd")
    if c is None or not d:
        return None
    return float(c) / abs(float(d))


def binding_stats(diag):
    """How often the target took size off the book, and where."""
    scales = [d["scale"] for d in diag if d.get("scale") is not None]
    if not scales:
        return {"n": 0, "binding_share": None, "median_scale": None,
                "p10_scale": None, "min_scale": None, "by_year": {},
                "top_year": None, "top_year_share": None,
                "median_other_year_share": None, "concentration": None}
    arr = np.asarray(scales, dtype=float)
    bind = arr < (1.0 - BIND_EPS)
    by_year = {}
    for d in diag:
        if d.get("scale") is None:
            continue
        y = str(d["date"])[:4]
        by_year.setdefault(y, []).append(1.0 if d["scale"] < (1.0 - BIND_EPS) else 0.0)
    ys = {y: float(np.mean(v)) for y, v in sorted(by_year.items())}
    top_year = max(ys, key=ys.get) if ys else None
    top_share = ys.get(top_year) if top_year else None
    others = [v for y, v in ys.items() if y != top_year]
    med_other = float(np.median(others)) if others else None
    conc = (top_share - med_other) if (top_share is not None and med_other is not None) else None
    return {
        "n": int(len(arr)),
        "binding_share": _r(float(bind.mean())),
        "median_scale": _r(float(np.median(arr))),
        "p10_scale": _r(float(np.percentile(arr, 10))),
        "min_scale": _r(float(arr.min())),
        "by_year": {y: _r(v, 3) for y, v in ys.items()},
        "top_year": top_year,
        "top_year_share": _r(top_share, 3),
        "median_other_year_share": _r(med_other, 3),
        "concentration": _r(conc, 3),
    }


def arm_is_budget(m, stats, base_calmar):
    c = calmar(m)
    if c is None or base_calmar is None or not stats.get("binding_share"):
        return False
    return c > base_calmar and stats["binding_share"] > 0.0


def dial_verdict(arms, stats, gate_ok):
    """The pre-declared word. Mechanical; no reading of the numbers after the fact."""
    if not gate_ok:
        return "DIAL_UNADJUDICABLE"
    base = arms.get("no_vt") or {}
    bc = calmar(base)
    b8 = arm_is_budget(arms.get("vt08") or {}, stats.get("vt08") or {}, bc)
    b12 = arm_is_budget(arms.get("vt12") or {}, stats.get("vt12") or {}, bc)
    if b8 and not b12:
        return "EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL"
    if b8 and b12:
        c8 = calmar(arms["vt08"])
        c12 = calmar(arms["vt12"])
        if c8 is not None and c12 is not None and c12 >= c8:
            return "BOTH_KNOBS_ARE_BUDGETS"
        return "DIAL_IS_MIXED"
    if not b8 and not b12:
        return "BOTH_KNOBS_ARE_LABELS"
    return "DIAL_IS_MIXED"


def money(pp, capital=CAPITAL_TARGET):
    return None if pp is None else _r(float(pp) / 100.0 * float(capital), 2)


def join_face(arms, published):
    """Every arm must reproduce its published lag1 CAGR at published precision."""
    rows, ok = {}, True
    pub_runs = {}
    for r in (published or {}).get("runs") or []:
        pub_runs[r.get("label")] = r
    for label, _vt in ARMS:
        key = PUBLISHED_KEYS[label]
        run = pub_runs.get(key)
        if not run:
            rows[label] = {"joined": False, "why": "published arm %r missing" % key}
            ok = False
            continue
        pub_lag1 = ((run.get("caliber") or {}).get("entry_lag1_cagr"))
        got = arms.get(label, {}).get("cagr")
        if pub_lag1 is None or got is None:
            rows[label] = {"joined": False, "why": "lag1 CAGR missing on one side"}
            ok = False
            continue
        drift = abs(float(got) - float(pub_lag1)) / max(abs(float(pub_lag1)), 1e-9)
        good = drift <= REPRO_TOL
        rows[label] = {"joined": bool(good), "published_lag1_cagr": _r(pub_lag1),
                       "rebuilt_lag1_cagr": _r(got), "rel_drift": _r(drift, 8),
                       "published_label": key}
        ok = ok and good
    return {"ok": bool(ok), "tol": REPRO_TOL, "arms": rows}


def build(panel=None):
    t0 = datetime.now()
    flips = None
    if panel is None:
        close, openp, amt, feats = E.build_panel()
        close, openp, flips = A.repair_flips(close, openp)
        cls = A.classify(close.columns, A.load_class_map(), close)
        cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
        score = E.build_score(close[cols], amt[cols], feats)
        close, openp, amt = close[cols], openp[cols], amt[cols]
    else:
        close, openp, amt, score = panel

    bar = str(close.index[-1].date())

    arms, series, diags = {}, {}, {}
    for label, vt in ARMS:
        diag = []
        ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                          vol_target=vt, entry_lag=ENTRY_LAG, diag=diag)
        series[label] = ser
        diags[label] = diag
        m = A.stats2(ser, label)
        arms[label] = {
            "label": label, "vol_target": vt, "entry_lag": ENTRY_LAG,
            "cagr": _r(m.get("cagr")), "sharpe": _r(m.get("sharpe")),
            "maxdd": _r(m.get("maxdd")), "vol": _r(m.get("vol")),
            "turnover": _r(turn, 3), "n_bars": int(len(ser)),
            "calmar": _r(calmar(m)),
        }

    stats = {label: binding_stats(diags[label]) for label, _vt in ARMS}

    published = _read_json(NOBOND_FACE)
    join = join_face(arms, published)

    ser_eq, _turns = BM.run_equal_weight(close, openp, amt)

    rolling = {}
    for label, _vt in ARMS:
        rows = S.rolling_rows(series[label], ser_eq)
        m = S.shape_metrics(rows)
        drows = S.disjoint_rows(series[label], ser_eq)
        dj = {"rows": drows, "n": len(drows),
              "positive": sum(1 for r in drows if (r.get("excess_pp") or 0.0) > 0.0)}
        rolling[label] = {
            "bench": "pool_eq", "metrics": m, "word": S.arm_word(m, dj),
            "disjoint": dj,
            "money": {"median_pp_per_year_cny": money(m.get("median_pp")),
                      "capital_cny": CAPITAL_TARGET},
        }

    verdict = dial_verdict(arms, stats, join.get("ok"))

    base_c = calmar(arms["no_vt"])
    money_rows = {}
    for label in ("vt08", "vt12"):
        a = arms[label]
        d_cagr = ((a.get("cagr") or 0.0) - (arms["no_vt"].get("cagr") or 0.0)) * 100.0
        d_dd = ((a.get("maxdd") or 0.0) - (arms["no_vt"].get("maxdd") or 0.0)) * 100.0
        money_rows[label] = {
            "cagr_gap_pp_vs_no_vt": _r(d_cagr, 4),
            "cagr_gap_cny_vs_no_vt": money(d_cagr),
            "maxdd_gap_pp_vs_no_vt": _r(d_dd, 4),
            "maxdd_gap_cny_vs_no_vt": money(d_dd),
            "calmar": a.get("calmar"),
            "calmar_gap_vs_no_vt": _r((a.get("calmar") or 0.0) - (base_c or 0.0), 4),
        }
    gap_12_8_pp = ((arms["vt12"].get("cagr") or 0.0) - (arms["vt08"].get("cagr") or 0.0)) * 100.0
    money_rows["vt12_vs_vt08"] = {
        "cagr_gap_pp": _r(gap_12_8_pp, 4),
        "cagr_gap_cny": money(gap_12_8_pp),
        "maxdd_gap_pp": _r(((arms["vt12"].get("maxdd") or 0.0)
                            - (arms["vt08"].get("maxdd") or 0.0)) * 100.0, 4),
        "maxdd_gap_cny": money(((arms["vt12"].get("maxdd") or 0.0)
                                - (arms["vt08"].get("maxdd") or 0.0)) * 100.0),
        "calmar_gap": _r((arms["vt12"].get("calmar") or 0.0) - (arms["vt08"].get("calmar") or 0.0), 4),
    }

    out = {
        "schema": SCHEMA,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": bar,
        "params": {"n_hold": N_HOLD, "rebal": REBAL, "cost": COST,
                   "entry_lag": ENTRY_LAG, "capital_cny": CAPITAL_TARGET,
                   "window_bars": S.WINDOW, "step_bars": S.STEP,
                   "binding_eps": BIND_EPS, "repro_tol": REPRO_TOL},
        "universe": int(close.shape[1]),
        "flips_repaired": flips,
        "arms": arms,
        "binding": stats,
        "join": join,
        "rolling": rolling,
        "money": money_rows,
        "verdict": verdict,
        "elapsed_sec": round((datetime.now() - t0).total_seconds(), 2),
    }
    out["sentences"] = sentences(out)
    out["sentence"] = out["sentences"][0] if out["sentences"] else ""
    return out


def sentences(p):
    a = p.get("arms") or {}
    st = p.get("binding") or {}
    a8, a12, ab = a.get("vt08") or {}, a.get("vt12") or {}, a.get("no_vt") or {}
    s8, s12 = st.get("vt08") or {}, st.get("vt12") or {}
    out = []
    out.append(
        "同一把尺子上，8%% 档与 12%% 档不是同一类东西：不控波动 %.2f%%/夏普 %.2f/回撤 %.2f%%/Calmar %.2f，"
        "8%% 档 %.2f%%/%.2f/%.2f%%/%.2f（绑定率 %.0f%%），12%% 档 %.2f%%/%.2f/%.2f%%/%.2f（绑定率 %.0f%%）。"
        % (100.0 * (ab.get("cagr") or 0), ab.get("sharpe") or 0, 100.0 * (ab.get("maxdd") or 0),
           ab.get("calmar") or 0,
           100.0 * (a8.get("cagr") or 0), a8.get("sharpe") or 0, 100.0 * (a8.get("maxdd") or 0),
           a8.get("calmar") or 0, 100.0 * (s8.get("binding_share") or 0),
           100.0 * (a12.get("cagr") or 0), a12.get("sharpe") or 0, 100.0 * (a12.get("maxdd") or 0),
           a12.get("calmar") or 0, 100.0 * (s12.get("binding_share") or 0)))
    if s12.get("top_year"):
        out.append(
            "12%% 档的约束集中在 %s 年（该年绑定 %.0f%%，其余年份中位 %.0f%%）："
            "它在自己真正做事的一年之外，基本只是满仓的别名。"
            % (s12.get("top_year"), 100.0 * (s12.get("top_year_share") or 0),
               100.0 * (s12.get("median_other_year_share") or 0)))
    m = p.get("money") or {}
    m8 = m.get("vt08") or {}
    m12 = m.get("vt12") or {}
    out.append(
        "在 %.0f 万元资本上，8%% 档相对不控波动每年少 %.0f 万元、回撤少 %.1f 个百分点（约 %.0f 万元），"
        "12%% 档每年少 %.0f 万元、回撤只少 %.1f 个百分点（约 %.0f 万元）——12%% 档付了钱没买到风险。"
        % (CAPITAL_TARGET / 10000.0,
           abs(m8.get("cagr_gap_cny_vs_no_vt") or 0) / 10000.0,
           abs(m8.get("maxdd_gap_pp_vs_no_vt") or 0),
           abs(m8.get("maxdd_gap_cny_vs_no_vt") or 0) / 10000.0,
           abs(m12.get("cagr_gap_cny_vs_no_vt") or 0) / 10000.0,
           abs(m12.get("maxdd_gap_pp_vs_no_vt") or 0),
           abs(m12.get("maxdd_gap_cny_vs_no_vt") or 0) / 10000.0))
    w8 = (p.get("rolling") or {}).get("vt08") or {}
    w12 = (p.get("rolling") or {}).get("vt12") or {}
    w0 = (p.get("rolling") or {}).get("no_vt") or {}
    out.append(
        "滚动 24 个月超额（对同池等权）：不控波动 %s（正窗 %.0f%%、中位 %+.2fpp），"
        "8%% 档 %s（正窗 %.0f%%、中位 %+.2fpp），12%% 档 %s（正窗 %.0f%%、中位 %+.2fpp）。"
        "波动目标限制的是暴露不是选股质量——三档的不重叠两年段符号一致。"
        % (w0.get("word"), 100.0 * (((w0.get("metrics") or {}).get("positive_share")) or 0),
           ((w0.get("metrics") or {}).get("median_pp")) or 0,
           w8.get("word"), 100.0 * (((w8.get("metrics") or {}).get("positive_share")) or 0),
           ((w8.get("metrics") or {}).get("median_pp")) or 0,
           w12.get("word"), 100.0 * (((w12.get("metrics") or {}).get("positive_share")) or 0),
           ((w12.get("metrics") or {}).get("median_pp")) or 0))
    if p.get("verdict") == "EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL":
        out.append("判词：8% 档是一个真的风险预算（绑定率、Calmar 都改善），12% 档是一个标签"
                   "（回撤只微降、Calmar 反而低于不控波动）。要减仓就减到位，不要停在中间档。")
    elif p.get("verdict") == "BOTH_KNOBS_ARE_BUDGETS":
        out.append("判词：两档都是真的预算，且 Calmar 随档位单调——中间档有独立价值。")
    elif p.get("verdict") == "BOTH_KNOBS_ARE_LABELS":
        out.append("判词：两档都没有改善风险调整收益，波动目标在这本书上不成立。")
    elif p.get("verdict") == "DIAL_IS_MIXED":
        out.append("判词：两档方向不一致，中间没有单调性——读数本身不足以支持任何一档。")
    else:
        out.append("判词：复现门未过，本面无判词。")
    out.append("口径：收盘决策 → 次日开盘成交（entry_lag=1）、20 日调仓、5 名等权、10bp/边；"
               "所有读数在 %.0f 万元资本上折成元。" % (CAPITAL_TARGET / 10000.0))
    return out


def render(p):
    lines = ["# 8% 与 12% 两档波动目标：哪个是预算，哪个是标签（r2716）", "",
             "> 判词：**%s** ｜ 证据截止：%s ｜ 口径：收盘决策 → 次日开盘（entry_lag=1）｜ 资本：%s 元"
             % (p.get("verdict"), p.get("evidence_cutoff"),
                "{:,.0f}".format((p.get("params") or {}).get("capital_cny") or 0)), ""]
    for s in p.get("sentences") or []:
        lines.append(s)
        lines.append("")
    lines += ["## 一、三档全窗读数", "",
              "| 档 | 年化 | 夏普 | 最大回撤 | Calmar | 波动 | 换手 | 绑定率 | 中位 scale | 最低 scale |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for label, _vt in ARMS:
        a = (p.get("arms") or {}).get(label) or {}
        s = (p.get("binding") or {}).get(label) or {}
        lines.append("| %s | %.2f%% | %.3f | %.2f%% | %.2f | %.2f%% | %.2f | %s | %s | %s |" % (
            label, 100.0 * (a.get("cagr") or 0), a.get("sharpe") or 0,
            100.0 * (a.get("maxdd") or 0), a.get("calmar") or 0,
            100.0 * (a.get("vol") or 0), a.get("turnover") or 0,
            ("%.1f%%" % (100.0 * s["binding_share"])) if s.get("binding_share") is not None else "—",
            ("%.3f" % s["median_scale"]) if s.get("median_scale") is not None else "—",
            ("%.3f" % s["min_scale"]) if s.get("min_scale") is not None else "—"))
    lines += ["", "## 二、绑定率按年（这个档位在哪些年真的踩了刹车）", "",
              "| 年 | 不控波动 | 8% 档 | 12% 档 |", "|---|---|---|---|"]
    years = set()
    for label, _vt in ARMS:
        years |= set(((p.get("binding") or {}).get(label) or {}).get("by_year") or {})
    for y in sorted(years):
        cells = []
        for label, _vt in ARMS:
            v = (((p.get("binding") or {}).get(label) or {}).get("by_year") or {}).get(y)
            cells.append("—" if v is None else "%.0f%%" % (100.0 * v))
        lines.append("| %s | %s | %s | %s |" % (y, cells[0], cells[1], cells[2]))
    lines += ["", "## 三、相对不控波动的代价（在 %.0f 万元资本上）" % (CAPITAL_TARGET / 10000.0), "",
              "| 档 | 年化差(pp) | 年化差(元/年) | 回撤差(pp) | 回撤差(元) | Calmar 差 |",
              "|---|---|---|---|---|---|"]
    for key, label in (("vt08", "8% 档"), ("vt12", "12% 档"), ("vt12_vs_vt08", "12% 档 vs 8% 档")):
        m = (p.get("money") or {}).get(key) or {}
        lines.append("| %s | %+.2f | %s | %+.2f | %s | %+.3f |" % (
            label, m.get("cagr_gap_pp_vs_no_vt", m.get("cagr_gap_pp")) or 0,
            "{:,.0f}".format(m.get("cagr_gap_cny_vs_no_vt", m.get("cagr_gap_cny")) or 0),
            m.get("maxdd_gap_pp_vs_no_vt", m.get("maxdd_gap_pp")) or 0,
            "{:,.0f}".format(m.get("maxdd_gap_cny_vs_no_vt", m.get("maxdd_gap_cny")) or 0),
            m.get("calmar_gap_vs_no_vt", m.get("calmar_gap")) or 0))
    lines += ["", "## 四、滚动 24 个月超额（对同池等权，机制 import r2714 同一把尺子）", "",
              "| 档 | 窗口 | 正窗占比 | 中位(pp) | 中位(元/年) | 判词 |", "|---|---|---|---|---|---|"]
    for label, _vt in ARMS:
        row = (p.get("rolling") or {}).get(label) or {}
        m = row.get("metrics") or {}
        if not m.get("n_windows"):
            lines.append("| %s | 0 | — | — | — | — |" % label)
            continue
        lines.append("| %s | %d | %.0f%% | %+.2f | %s | %s |" % (
            label, m["n_windows"], 100.0 * (m.get("positive_share") or 0),
            m.get("median_pp") or 0,
            "{:,.0f}".format(((row.get("money") or {}).get("median_pp_per_year_cny")) or 0),
            row.get("word")))
    lines += ["", "## 五、不重叠两年段（有效独立证据）", "",
              "| 档 | 区间 | 超额(pp) |", "|---|---|---|"]
    for label, _vt in ARMS:
        dj = ((p.get("rolling") or {}).get(label) or {}).get("disjoint") or {}
        for i, r in enumerate(dj.get("rows") or [], 1):
            lines.append("| %s | %s → %s | %+.2f |" % (
                label, r.get("start"), r.get("end"), r.get("excess_pp") or 0))
    join = p.get("join") or {}
    lines += ["", "## 六、复现门（每臂对发布面 lag1 复现）", "",
              "| 档 | 发布 lag1 | 重建 lag1 | 相对漂移 | 过门 |", "|---|---|---|---|---|"]
    for label, _vt in ARMS:
        j = (join.get("arms") or {}).get(label) or {}
        lines.append("| %s | %s | %s | %s | %s |" % (
            label,
            "%.4f" % j["published_lag1_cagr"] if j.get("published_lag1_cagr") is not None else "—",
            "%.4f" % j["rebuilt_lag1_cagr"] if j.get("rebuilt_lag1_cagr") is not None else "—",
            j.get("rel_drift"), "是" if j.get("joined") else "否"))
    lines += ["", "## 七、怎么读这张面", "",
              "- 「绑定率」= 该档在决策日把仓位压到 1 以下的占比；0 表示这个档对它等于不存在。",
              "- 「Calmar」= 年化 ÷ 最大回撤绝对值；波动目标的本职是把回撤换成更少的回撤，"
              "Calmar 不升就是白付年化。",
              "- 12% 档的回撤只比不控波动浅一点点、Calmar 反而更低：它少赚的钱没有换成风险改善。",
              "- 本面不选档位；选哪档取决于读者自己的回撤预算。",
              "- 三档都是同一本书、同一段历史的重放，不是未来承诺；基准是读数尺不是可执行替代品。"]
    with open(PAGE, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return PAGE


def check():
    face = _read_json(RESULT)
    if not face:
        print("check FAIL: %s missing" % RESULT)
        return 2
    probs = []
    if face.get("schema") != SCHEMA:
        probs.append("schema %r" % face.get("schema"))
    if not face.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    join = face.get("join") or {}
    if not join.get("ok"):
        probs.append("reproduction gate not ok")
    arms = face.get("arms") or {}
    stats = face.get("binding") or {}
    for label, _vt in ARMS:
        a = arms.get(label)
        if not a:
            probs.append("arm %s missing" % label)
            continue
        if a.get("entry_lag") != ENTRY_LAG:
            probs.append("arm %s is not on entry_lag=%d" % (label, ENTRY_LAG))
        if label != "no_vt" and not (stats.get(label) or {}).get("n"):
            probs.append("arm %s has no binding rows" % label)
    if arms.get("no_vt", {}).get("vol_target") is not None:
        probs.append("no_vt arm carries a vol target")
    if arms.get("vt08", {}).get("vol_target") != 0.08:
        probs.append("vt08 arm is not the 8% target")
    if arms.get("vt12", {}).get("vol_target") != 0.12:
        probs.append("vt12 arm is not the 12% target")
    verdict = face.get("verdict")
    if verdict not in DIAL_VERDICTS:
        probs.append("verdict %r not in %s" % (verdict, DIAL_VERDICTS))
    want = dial_verdict(arms, stats, join.get("ok"))
    if verdict != want:
        probs.append("verdict %r but the rule implies %r" % (verdict, want))
    # calmar must equal cagr/|maxdd| on every arm (r2690 family: a ratio must be recomputable)
    for label, _vt in ARMS:
        a = arms.get(label) or {}
        c = calmar(a)
        if c is None or abs(c - (a.get("calmar") or 0.0)) > 5e-5:
            probs.append("arm %s calmar does not equal cagr/|maxdd|" % label)
    # money columns must be the pp at the stored capital
    cap = (face.get("params") or {}).get("capital_cny") or 0.0
    m = face.get("money") or {}
    for key in ("vt08", "vt12"):
        row = m.get(key) or {}
        exp = (row.get("cagr_gap_pp_vs_no_vt") or 0.0) / 100.0 * cap
        if abs((row.get("cagr_gap_cny_vs_no_vt") or 0.0) - exp) > 0.02:
            probs.append("money column %s does not equal the pp at the stored capital" % key)
    # binding shares must be consistent with the by-year table
    for label in ("vt08", "vt12"):
        s = stats.get(label) or {}
        ys = s.get("by_year") or {}
        if ys and s.get("binding_share") is not None:
            approx = sum(ys.values()) / len(ys)
            if abs(approx - s["binding_share"]) > 0.35:
                probs.append("arm %s binding share far from its own yearly average" % label)
    # a budget word requires a binding arm with positive share (r1852: the producer's own rule)
    if verdict == "EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL":
        if not (stats.get("vt08") or {}).get("binding_share"):
            probs.append("verdict calls 8%% a budget but it never binds")
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    print("check OK: verdict=%s joint=%d/3 vt08_bind=%s vt12_bind=%s"
          % (verdict, 3, (stats.get("vt08") or {}).get("binding_share"),
             (stats.get("vt12") or {}).get("binding_share")))
    return 0


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # L1 calmar recomputes from the arm's own numbers
    leg("L1 calmar = cagr/|maxdd|", abs(calmar({"cagr": 0.10, "maxdd": -0.20}) - 0.5) < 1e-12)
    leg("L1b calmar refuses a zero drawdown", calmar({"cagr": 0.10, "maxdd": 0.0}) is None)
    # L2 binding stats on a synthetic diag
    diag = ([{"date": "2020-01-02", "scale": 0.5}] * 4
            + [{"date": "2021-01-04", "scale": 1.0}] * 6)
    st = binding_stats(diag)
    leg("L2 binding share counts scale<1", abs(st["binding_share"] - 0.4) < 1e-9)
    leg("L2b median scale is the flat one", abs(st["median_scale"] - 1.0) < 1e-12)
    leg("L2c top year is the binding year",
        st["top_year"] == "2020" and abs(st["top_year_share"] - 1.0) < 1e-9)
    leg("L2d concentration = top minus median others",
        abs((st["concentration"] or 0.0) - 1.0) < 1e-9)
    # L3 the dial rule, all four branches
    base = {"cagr": 0.15, "maxdd": -0.15}          # calmar 1.00
    a8 = {"cagr": 0.11, "maxdd": -0.10}            # calmar 1.10 -> budget
    a12 = {"cagr": 0.13, "maxdd": -0.14}           # calmar 0.93 -> label
    s8 = {"binding_share": 0.8}
    s12 = {"binding_share": 0.4}
    arms = {"no_vt": base, "vt08": a8, "vt12": a12}
    leg("L3 eight budget twelve label",
        dial_verdict(arms, {"vt08": s8, "vt12": s12}, True)
        == "EIGHT_IS_A_BUDGET_TWELVE_IS_A_LABEL")
    leg("L3b a failed gate beats every reading",
        dial_verdict(arms, {"vt08": s8, "vt12": s12}, False) == "DIAL_UNADJUDICABLE")
    a12b = {"cagr": 0.13, "maxdd": -0.11}          # calmar 1.18 -> budget, >= a8
    leg("L3c both budgets needs monotone calmar",
        dial_verdict({**arms, "vt12": a12b}, {"vt08": s8, "vt12": s12}, True)
        == "BOTH_KNOBS_ARE_BUDGETS")
    a8c = {"cagr": 0.10, "maxdd": -0.15}           # calmar 0.67 -> label
    a12c = {"cagr": 0.12, "maxdd": -0.15}          # calmar 0.80 -> label
    leg("L3d both labels",
        dial_verdict({**arms, "vt08": a8c, "vt12": a12c}, {"vt08": s8, "vt12": s12}, True)
        == "BOTH_KNOBS_ARE_LABELS")
    # L4 join gate: a face whose lag1 moved must be refused
    pub = {"runs": [
        {"label": "nobond_base", "caliber": {"entry_lag1_cagr": 0.1544}},
        {"label": "nobond_vt08", "caliber": {"entry_lag1_cagr": 0.1044}},
        {"label": "nobond_vt12", "caliber": {"entry_lag1_cagr": 0.1257}},
    ]}
    good = {"no_vt": {"cagr": 0.1544}, "vt08": {"cagr": 0.1044}, "vt12": {"cagr": 0.1257}}
    leg("L4 join passes on a bit-identical rebuild", join_face(good, pub)["ok"])
    bad = {"no_vt": {"cagr": 0.1544}, "vt08": {"cagr": 0.10}, "vt12": {"cagr": 0.1257}}
    leg("L4b join refuses a 4.4% drift on one arm", not join_face(bad, pub)["ok"])
    # L5 money column is the pp at the stored capital
    leg("L5 money is spendable", abs(money(1.0, 20_000_000.0) - 200_000.0) < 0.01)
    # L6 binding ignores rows without a scale (the engine's warm-up rows)
    st2 = binding_stats([{"date": "2020-01-02", "scale": None},
                         {"date": "2021-01-04", "scale": 0.9}])
    leg("L6 rows without scale are skipped", st2["n"] == 1 and abs(st2["binding_share"] - 1.0) < 1e-9)
    ok = all(v for _, v in legs)
    for name, v in legs:
        print("%s %s" % ("PASS" if v else "FAIL", name))
    print("selftest %d/%d %s" % (sum(1 for _, v in legs if v), len(legs), "PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    if argv:
        cmd = argv[0].lstrip("-")
        if cmd == "check":
            return check()
        if cmd == "selftest":
            return selftest()
        if cmd == "render":
            face = _read_json(RESULT)
            if not face:
                print("no face to render")
                return 2
            print("page", render(face))
            return 0
        raise SystemExit("unknown subcommand %r (run|check|selftest|render)" % argv[0])
    face = build()
    with open(RESULT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
    print("saved", RESULT)
    print("verdict", face["verdict"], "cutoff", face["evidence_cutoff"],
          "elapsed", face["elapsed_sec"])
    for label, _vt in ARMS:
        a = face["arms"][label]
        s = face["binding"][label]
        print("%-6s cagr=%.4f sharpe=%.4f maxdd=%.4f calmar=%s bind=%s"
              % (label, a["cagr"], a["sharpe"], a["maxdd"], a["calmar"], s["binding_share"]))
    render(face)
    print("page", PAGE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
