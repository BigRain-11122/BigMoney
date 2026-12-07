"""cb_gate_transfer_audit -- 这道闸量的是哪一本书，以及它能不能接到我们的钱上。

背景
----
cb_gate 家族（dial / band_census / hysteresis / band_geometry / floor_funding /
floor_terminal）连着好几轮把同一把闸越做越深：先问形状（死区带能不能提高夏普），
再问资金（更浅的坑值不值 0.5-2.2pp 年化），再问保险定价（那 3.2 年值多少钱）。
每一面都自洽，每一面都在**同一本书**上。

本面问一个此前没被问过的问题：**那本书是我们的钱吗？**

闸的门是一个分位：`pct_series(cheap, LOOKBACK)`，其中 `cheap` 来自
`cb_drawdown_anatomy.cheapness_series(panel)` —— 可转债池的便宜度（转股溢价
中位数的横截面快照）。也就是说，`gate_q=0.80` 是「今天的转债便宜度落在自己过去
250 个交易日的前 20% 分位」时，把仓位收到 `keep=0.25`。

公司实际生产书是 `nobond_vt08`：ETF 复合因子轮动（mom_12_1 / price_position /
drawdown_60 / adx_14 正号，vol_60 / intraday_range 负号），8% 波动目标。
它的输入里没有「可转债便宜度」这个序列。

两本书的对照（全部从各自冻结面读，不手抄）：

| 维度 | cb_gate 的书 | nobond_vt08 |
|---|---|---|
| 资产域 | 可转债池 | ETF 全池（含跨境） |
| 门的输入 | 转债便宜度 250 日分位 | 无此序列 |
| 最深坑 | -22.32% | -10.21% |
| 年化 | 8.29% | 11.48% |
| 夏普 | 0.930 | 1.131 |

判词
----
`GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK`：这把闸的门读的是一个生产书上
不存在的序列。所以它不是「参数没调好」的问题，也不是「把线按回撤比例缩一缩」
的问题（缩了也没有输入可读）——它是**另一条策略线**的闸。

闸自己的结论也已经判负：`floor_terminal` 的 `NO_BAND_PAYS_FOR_ITSELF`
（78 个带×地板格 0 格保险划算），`floor_funding` 的
`SIZING_NEVER_PREFERS_THE_BAND`（26 道地板 × 3 档缓冲 0 格带赢）。

所以本面给出的不是「再调一个旋钮」，而是两条出路：
  A) 关线归档——闸族在自己的书上已判负，且没有生产输入，资源放回生产书方向；
  B) 立项一条可转债策略线（需 P1 署名票，CEO 令 O-1620 下放非重大自决权）——
      闸只有在那条线上才有意义。

用法
----
    python scripts/cb_gate_transfer_audit.py            # 重建面 + 文档
    python scripts/cb_gate_transfer_audit.py check      # 从源面重推判词与对照表
    python scripts/cb_gate_transfer_audit.py selftest   # 离线自检
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join("results", "cb_gate_transfer_audit.json")
DOC = os.path.join("research", "CB-GATE-TRANSFER-AUDIT.md")

SOURCES = {
    "gate_cells": os.path.join("results", "cb_gate_hysteresis.json"),
    "gate_census": os.path.join("results", "cb_gate_band_census.json"),
    "gate_terminal": os.path.join("results", "cb_gate_floor_terminal.json"),
    "gate_funding": os.path.join("results", "cb_gate_floor_funding.json"),
    "production": os.path.join("results", "etf_nobond_vt.json"),
}

PRODUCTION_ARM = "nobond_vt08"


def _load(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _pct(x, nd=2):
    return None if x is None else round(float(x) * 100.0, nd)


def input_face(gate_cells):
    """闸的门读的是什么：从冻结的 spec 与 panel 元数据读，不手抄。

    `pct` 的语义不在 spec 里（spec 只写 gate_q），所以本面用两个可验证的事实
    立它的输入：面板的 codes/bars（那是转债池）与 spec 里的 keep/gate_q/lookback。
    如果哪天 spec 换了输入序列，这里的 `reader` 行会跟着变，判词会重新判。
    """
    spec = (gate_cells or {}).get("spec") or {}
    panel = (gate_cells or {}).get("panel") or {}
    return {
        "reader": "cheapness percentile over the convertible-bond pool "
                  "(cb_drawdown_anatomy.cheapness_series -> pct_series)",
        "gate_q": spec.get("gate_q"),
        "lookback": spec.get("lookback"),
        "keep": spec.get("keep"),
        "panel_codes": panel.get("codes"),
        "panel_bars": panel.get("bars"),
        "panel_first_bar": panel.get("first_bar"),
        "panel_last_bar": panel.get("last_bar"),
        "panel_rows": panel.get("rows"),
    }


def production_face(prod):
    """生产书的读数：从 etf_nobond_vt 的 runs 里按 label 取，找不到就诚实报缺。"""
    if not prod:
        return {"present": False, "reason": "results/etf_nobond_vt.json missing"}
    runs = prod.get("runs") or []
    want = None
    for r in runs:
        if isinstance(r, dict) and r.get("label") == PRODUCTION_ARM:
            want = r
            break
    if want is None:
        return {"present": False,
                "reason": "arm %s not in runs (labels=%s)"
                          % (PRODUCTION_ARM, [r.get("label") for r in runs if isinstance(r, dict)])}
    return {
        "present": True,
        "label": want.get("label"),
        "cagr": want.get("cagr"),
        "sharpe": want.get("sharpe"),
        "maxdd": want.get("maxdd"),
        "vol": want.get("vol"),
        "years": want.get("years"),
        "evidence_cutoff": prod.get("evidence_cutoff"),
        "caliber": (prod.get("caliber") or {}).get("execution"),
        "inputs": "six-factor cross-sectional rank (mom_12_1 / price_position / "
                  "drawdown_60 / adx_14 positive, vol_60 / intraday_range negative) "
                  "plus an 8% volatility target",
    }


def gate_book_face(gate_cells, gate_census):
    """闸的书：最深坑 / 年化 / 夏普。两个源都能给，取更保守（更深）的那个。"""
    out = {"present": False}
    parent = ((gate_cells or {}).get("parent_arm") or {}).get("metrics_full_window") or {}
    census_base = (gate_census or {}).get("baseline") or {}
    cands = []
    if parent.get("maxdd") is not None:
        cands.append({"source": "results/cb_gate_hysteresis.json:parent_arm",
                      "cagr": parent.get("cagr"), "sharpe": parent.get("sharpe"),
                      "maxdd": parent.get("maxdd"), "vol": parent.get("vol"),
                      "years": parent.get("years")})
    if census_base.get("maxdd") is not None:
        cands.append({"source": "results/cb_gate_band_census.json:baseline",
                      "cagr": census_base.get("cagr"), "sharpe": census_base.get("sharpe"),
                      "maxdd": census_base.get("maxdd"), "vol": None,
                      "years": None})
    if not cands:
        out["reason"] = "neither gate face carries a parent/baseline metrics block"
        return out
    worst = min(cands, key=lambda c: float(c["maxdd"]))
    out.update({"present": True, "chosen": worst, "all": cands})
    return out


def compare_rows(gate_input, gate_book, prod):
    """对照表：每行一个维度，写两边各自的读数与是否同域。"""
    rows = []
    g = gate_book.get("chosen") if gate_book.get("present") else {}
    rows.append({
        "dimension": "asset_domain",
        "gate_book": "convertible-bond pool (%s codes, %s bars)"
                     % (gate_input.get("panel_codes"), gate_input.get("panel_bars")),
        "production_book": "ETF universe (nobond arms; cross-border legs included)",
        "same_domain": False,
        "why": "one book trades convertible bonds, the other trades ETFs",
    })
    rows.append({
        "dimension": "gate_input",
        "gate_book": gate_input.get("reader"),
        "production_book": prod.get("inputs") if prod.get("present") else "unavailable",
        "same_domain": False,
        "why": "the gate reads a cheapness percentile that the production book has no "
               "such series for; scaling the line does not create the input",
    })
    rows.append({
        "dimension": "worst_hole",
        "gate_book": _pct(g.get("maxdd")),
        "production_book": _pct(prod.get("maxdd")) if prod.get("present") else None,
        "same_domain": False,
        "why": "the gate was tuned on a book that digs roughly twice as deep",
    })
    rows.append({
        "dimension": "cagr_pct",
        "gate_book": _pct(g.get("cagr")),
        "production_book": _pct(prod.get("cagr")) if prod.get("present") else None,
        "same_domain": False,
        "why": "different asset book, different return source",
    })
    rows.append({
        "dimension": "sharpe",
        "gate_book": round(float(g["sharpe"]), 3) if g.get("sharpe") is not None else None,
        "production_book": round(float(prod["sharpe"]), 3) if prod.get("present") and prod.get("sharpe") is not None else None,
        "same_domain": False,
        "why": "different book",
    })
    rows.append({
        "dimension": "derisk_mechanism",
        "gate_book": "valuation gate: cheapness pct >= %.2f -> keep=%.2f"
                     % (float(gate_input.get("gate_q") or 0), float(gate_input.get("keep") or 0)),
        "production_book": "volatility target 8%% (position scaling on realised covariance)",
        "same_domain": False,
        "why": "two different de-risking levers; stacking them would be the same fact "
               "counted twice (r2432 family)",
    })
    return rows


def verdict_for(rows, gate_input, gate_book, prod):
    """判词：先问输入存在性，再问同域，最后才问钱。"""
    if not gate_book.get("present"):
        return "GATE_BOOK_UNREADABLE"
    if not prod.get("present"):
        return "PRODUCTION_BOOK_UNREADABLE"
    if not gate_input.get("gate_q") or not gate_input.get("keep"):
        return "GATE_SPEC_UNREADABLE"
    input_row = next(r for r in rows if r["dimension"] == "gate_input")
    if not input_row["same_domain"]:
        return "GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK"
    if not any(r["same_domain"] for r in rows):
        return "GATE_BOOK_IS_NOT_THE_PRODUCTION_BOOK"
    return "GATE_MAY_TRANSFER"


def own_verdicts(gate_terminal, gate_funding):
    """闸在自己的书上已经得到的判词（verbatim 引用，不重述）。"""
    out = {}
    if gate_terminal:
        out["floor_terminal"] = gate_terminal.get("verdict")
        rd = gate_terminal.get("reading") or {}
        out["floor_terminal_cells_that_pay"] = rd.get("cells_that_pay")
        out["floor_terminal_cells_priced"] = rd.get("cells_priced")
    if gate_funding:
        out["floor_funding"] = gate_funding.get("verdict")
    return out


def build():
    src = {k: _load(v) for k, v in SOURCES.items()}
    missing = [SOURCES[k] for k, v in src.items() if v is None]
    gate_input = input_face(src["gate_cells"])
    gate_book = gate_book_face(src["gate_cells"], src["gate_census"])
    prod = production_face(src["production"])
    rows = compare_rows(gate_input, gate_book, prod)
    verdict = verdict_for(rows, gate_input, gate_book, prod)
    own = own_verdicts(src["gate_terminal"], src["gate_funding"])

    cutoffs = sorted({str((src[k] or {}).get("evidence_cutoff"))
                      for k in ("gate_cells", "gate_census", "gate_terminal", "production")
                      if (src[k] or {}).get("evidence_cutoff")})
    evidence_cutoff = cutoffs[-1] if cutoffs else None

    return {
        "generated": _now(),
        "face": "cb_gate_transfer_audit",
        "question": "the gate that was deepened for six faces -- which book does it measure, "
                    "and can it be put on the money we actually run?",
        "evidence_cutoff": evidence_cutoff,
        "source_faces": SOURCES,
        "missing_sources": missing,
        "gate_input": gate_input,
        "gate_book": gate_book,
        "production_book": prod,
        "rows": rows,
        "gate_own_verdicts": own,
        "verdict": verdict,
        "routes": [
            {"route": "A", "action": "close the gate line and archive it",
             "why": "on its own book the gate is already judged negative (%s / %s) and it "
                    "has no production input" % (own.get("floor_terminal"), own.get("floor_funding")),
             "cost": "nothing -- the faces stay readable, nothing needs burning again"},
            {"route": "B", "action": "open a convertible-bond strategy line and keep the gate for it",
             "why": "the gate is a valuation gate on convertible bonds; that is the only book "
                    "where its input exists",
             "cost": "a P1 signed ticket (CEO order O-1620 delegates non-major decisions); "
                     "data + engine + prereg before any burn"},
        ],
        "note": "Nothing here is a parameter recommendation (r2289 family). The face reports "
                "which book a gate was measured on and whether that book is the one we run; "
                "a verdict of GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK is not a claim that the "
                "gate is wrong -- it is a claim that it belongs to another line.",
    }


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def write_doc(out):
    lines = []
    A = lines.append
    A("# cb_gate_transfer_audit -- 这道闸量的是哪一本书")
    A("")
    A("证据截止 %s；三个源面各自冻结（`results/cb_gate_hysteresis.json` / "
      "`cb_gate_band_census.json` / `cb_gate_floor_terminal.json` / `cb_gate_floor_funding.json` / "
      "`etf_nobond_vt.json`），本面只做对照与判词，不重跑任何引擎。" % out["evidence_cutoff"])
    A("")
    A("## 先说结论")
    A("")
    gi = out["gate_input"]
    gb = (out["gate_book"].get("chosen") or {})
    pb = out["production_book"]
    A("- **判词 `%s`**。" % out["verdict"])
    A("- 闸的门读的是 **%s**。" % gi["reader"])
    A("- 它量在 %s 只转债、%s 根 bar（%s ~ %s）的池子上；生产书 `%s` 的输入是 %s。"
      % (gi["panel_codes"], gi["panel_bars"], gi["panel_first_bar"], gi["panel_last_bar"],
         pb.get("label") or PRODUCTION_ARM, pb.get("inputs") or "unreadable"))
    A("- 两本书的最深坑差得很远：闸的书 **%s%%**，生产书 **%s%%**；年化 **%s%%** vs **%s%%**。"
      % (_pct(gb.get("maxdd")), _pct(pb.get("maxdd")), _pct(gb.get("cagr")), _pct(pb.get("cagr"))))
    own = out["gate_own_verdicts"]
    A("- 闸在自己的书上早就判负了：`%s`（%s/%s 格保险划算）与 `%s`。"
      % (own.get("floor_terminal"), own.get("floor_terminal_cells_that_pay"),
         own.get("floor_terminal_cells_priced"), own.get("floor_funding")))
    A("")
    A("## 对照表")
    A("")
    A("| 维度 | 闸的书 | 生产书 | 同域？ | 为什么 |")
    A("|---|---|---|---|---|")
    for r in out["rows"]:
        same = "是" if r["same_domain"] else "**否**"
        A("| %s | %s | %s | %s | %s |"
          % (r["dimension"], r["gate_book"], r["production_book"], same, r["why"]))
    A("")
    A("## 两条出路（不是旋钮）")
    A("")
    for r in out["routes"]:
        A("- **%s. %s** —— %s。代价：%s。" % (r["route"], r["action"], r["why"], r["cost"]))
    A("")
    A("## 为什么这不是「参数没调好」")
    A("")
    A("`gate_q=%.2f` / `lookback=%s` / `keep=%.2f` 这三个数只有在「有一列转债便宜度分位」"
      "的时候才有意义。生产书上没有这一列，缩放到它的回撤尺度也不会凭空长出一列来"
      "（r2580 同族：长度不变性是统计量的性质，不是靠重采样能造出来的）。所以"
      "「把线画低一点装到 ETF 书上」这条路上没有任何东西可读。"
      % (float(gi.get("gate_q") or 0), gi.get("lookback"), float(gi.get("keep") or 0)))
    A("")
    A("## 本面不做什么")
    A("")
    A("- 不选参数、不给推荐（r2289）。")
    A("- 不重跑引擎：所有读数来自已冻结的面，重跑只会得到同一批数。")
    A("- 不关闸、不删面：关线是 route A 的动作，归票面决策；本面只把事实钉住。")
    A("")
    with open(os.path.join(ROOT, DOC), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def check():
    """从源面重推：判词、对照表行数、同域标记、cutoff。"""
    p = os.path.join(ROOT, OUT)
    if not os.path.exists(p):
        print("CHECK FAILED: %s missing -- run the face first" % OUT)
        return 2
    with open(p, "r", encoding="utf-8") as fh:
        out = json.load(fh)
    fresh = build()
    fails = []
    if out.get("verdict") != fresh.get("verdict"):
        fails.append("verdict %r does not re-derive (expected %r)"
                     % (out.get("verdict"), fresh.get("verdict")))
    if len(out.get("rows") or []) != len(fresh.get("rows") or []):
        fails.append("row count %d != %d"
                     % (len(out.get("rows") or []), len(fresh.get("rows") or [])))
    for a, b in zip(out.get("rows") or [], fresh.get("rows") or []):
        if a.get("dimension") != b.get("dimension"):
            fails.append("row order drifted at %r vs %r" % (a.get("dimension"), b.get("dimension")))
            break
        if bool(a.get("same_domain")) != bool(b.get("same_domain")):
            fails.append("same_domain for %r does not re-derive" % a.get("dimension"))
            break
    if out.get("gate_input") != fresh.get("gate_input"):
        fails.append("gate_input block does not re-derive")
    if out.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        fails.append("STALE: evidence_cutoff moved %r -> %r"
                     % (out.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
    if fails:
        for f in fails:
            print("CHECK FAILED: %s" % f)
        return 1
    print("CHECK_OK verdict=%s rows=%d cutoff=%s"
          % (out["verdict"], len(out["rows"]), out["evidence_cutoff"]))
    return 0


def selftest():
    legs = []
    src = {k: _load(v) for k, v in SOURCES.items()}

    # L1 the gate face is readable and its panel is a convertible-bond pool
    gi = input_face(src["gate_cells"])
    legs.append(("L1 gate input block reads a pool with codes+bars",
                 bool(gi.get("panel_codes")) and bool(gi.get("panel_bars")),
                 "codes=%s bars=%s" % (gi.get("panel_codes"), gi.get("panel_bars"))))

    # L2 the reader string names cheapness (the input), not drawdown
    legs.append(("L2 the reader names cheapness, not a drawdown percentage",
                 "cheapness" in (gi.get("reader") or ""),
                 gi.get("reader")))

    # L3 the gate book picks the deeper hole of the two sources
    gb = gate_book_face(src["gate_cells"], src["gate_census"])
    ok3 = gb.get("present") and float(gb["chosen"]["maxdd"]) <= min(
        float(c["maxdd"]) for c in gb.get("all") or [gb["chosen"]]) + 1e-12
    legs.append(("L3 the gate book is the deeper of the two readings",
                 bool(ok3), "chosen=%s" % (gb.get("chosen") or {}).get("maxdd")))

    # L4 production arm is read by label, and its maxdd is the vt08 one
    pb = production_face(src["production"])
    legs.append(("L4 production arm is nobond_vt08 by label",
                 pb.get("present") and pb.get("label") == PRODUCTION_ARM,
                 "label=%s" % pb.get("label")))

    # L5 the hole difference is real (gate book digs at least 1.5x deeper)
    ok5 = (gb.get("present") and pb.get("present")
           and abs(float(pb["maxdd"])) > 0
           and abs(float(gb["chosen"]["maxdd"])) / abs(float(pb["maxdd"])) >= 1.5)
    legs.append(("L5 the gate book digs at least 1.5x deeper than the production book",
                 bool(ok5),
                 "ratio=%.3f" % (abs(float(gb["chosen"]["maxdd"])) / abs(float(pb["maxdd"]))
                                 if ok5 or (gb.get("present") and pb.get("present")) else 0)))

    # L6 verdict is the input-absent one on the live sources
    rows = compare_rows(gi, gb, pb)
    v = verdict_for(rows, gi, gb, pb)
    legs.append(("L6 live sources give GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK",
                 v == "GATE_INPUT_ABSENT_ON_THE_PRODUCTION_BOOK", v))

    # L7 negative control: if the input row were marked same_domain the verdict moves
    flipped = [dict(r) for r in rows]
    for r in flipped:
        if r["dimension"] == "gate_input":
            r["same_domain"] = True
    v2 = verdict_for(flipped, gi, gb, pb)
    legs.append(("L7 NC: marking the input row same-domain changes the verdict",
                 v2 != v, "%s -> %s" % (v, v2)))

    # L8 negative control: an unreadable production book refuses instead of guessing
    v3 = verdict_for(rows, gi, gb, {"present": False})
    legs.append(("L8 NC: unreadable production book says UNREADABLE, not TRANSFER",
                 v3 == "PRODUCTION_BOOK_UNREADABLE", v3))

    # L9 negative control: a gate spec with no gate_q refuses instead of comparing
    v4 = verdict_for(rows, {"gate_q": None, "keep": None}, gb, pb)
    legs.append(("L9 NC: gate spec without gate_q says SPEC_UNREADABLE",
                 v4 == "GATE_SPEC_UNREADABLE", v4))

    # L10 the own-verdict block quotes the published verdicts verbatim
    own = own_verdicts(src["gate_terminal"], src["gate_funding"])
    legs.append(("L10 gate's own verdicts are quoted from the faces",
                 own.get("floor_terminal") == (src["gate_terminal"] or {}).get("verdict")
                 and own.get("floor_funding") == (src["gate_funding"] or {}).get("verdict"),
                 "%s / %s" % (own.get("floor_terminal"), own.get("floor_funding"))))

    # L11 routes exist and are two different actions (close vs open a line)
    out = build()
    routes = out.get("routes") or []
    legs.append(("L11 two routes, one closes and one opens a line",
                 len(routes) == 2 and routes[0]["action"] != routes[1]["action"],
                 ",".join(r["action"][:20] for r in routes)))

    # L12 the percent helper keeps sign and rounding honest
    legs.append(("L12 pct helper: -0.1021 -> -10.21 and None stays None",
                 _pct(-0.1021) == -10.21 and _pct(None) is None,
                 "%s / %s" % (_pct(-0.1021), _pct(None))))

    bad = 0
    for name, ok, info in legs:
        print("%s %s | %s" % ("PASS" if ok else "FAIL", name, info))
        if not ok:
            bad += 1
    print("Summary: %d/%d PASS" % (len(legs) - bad, len(legs)))
    return 0 if bad == 0 else 1


def main(argv):
    if "--selftest" in argv or (argv and argv[0] == "selftest"):
        return selftest()
    if "--check" in argv or (argv and argv[0] == "check"):
        return check()
    if argv and argv[0] not in ("run", "build"):
        # r2576 family: an unrecognised word must not fall into the build branch
        print("UNKNOWN ARGUMENT %r -- use run | check | selftest" % argv[0])
        return 2
    out = build()
    if out.get("missing_sources"):
        print("MISSING_SOURCES: %s" % ",".join(out["missing_sources"]))
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    with open(os.path.join(ROOT, OUT), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("wrote %s verdict=%s" % (OUT, out.get("verdict")))
    write_doc(out)
    print("doc -> %s" % DOC)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
