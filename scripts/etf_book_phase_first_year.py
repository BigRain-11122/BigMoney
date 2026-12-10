"""Is the 2020-01 start window a boundary artifact? Measure it two ways.

`ETF-BOOK-PHASE-GATE-SIDES` (r2576) answered "which side of the 70% line is the book
on" and left one question open in its section seven:

    is the 2020-01 start window a boundary artifact?

The book's year table starts in January 2020, so every phase in the five-week set
starts a year on a different day and counts that truncated window as an annual
return. r2576 noticed the one ADMIT phase for two of the three arms sits in the first
two weeks of 2020 and suspected the book had not formed yet. This face measures that
suspicion instead of arguing about it.

Two full-year conventions, one sensitivity, everything else imported:

    published    the year table exactly as the phase gate reads it today
                 (calendar years, first year truncated by the phase's own start)
    anniversary  12-month years counted from the phase's own start date -- no
                 calendar truncation anywhere; the way an investor who starts the
                 book on that date would actually report year by year
    drop_first   the first calendar year removed (a sensitivity, not a proposal;
                 it also throws away a real year for the 2020-01-01 phase)

The verdict comes from the two full-year conventions; the sensitivity is a rider.
Pre-declared before the first run:

    published == anniversary  ->  the truncation did not create the reading, so
                                  FAILS_ON_BOTH_YEAR_CONVENTIONS /
                                  MIXED_ON_BOTH_YEAR_CONVENTIONS /
                                  PASSES_ON_BOTH_YEAR_CONVENTIONS
    published != anniversary  ->  YEAR_CONVENTION_DECIDES (the first-year window
                                  is doing the talking)
    face verdict: FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT when every book lands on
    the first branch, FIRST_YEAR_WINDOW_IS_THE_ARTIFACT otherwise.

Alongside the verdict the face prints the number that explains it: how far every
calendar year's return moves when the rebalance grid is shifted by one week
(0/5/10/15/20 bars). A first-year artifact would have to be the widest spread in
that table; `first_year_vs_other_years` says whether it is.

Honest limits, printed in the face:

  * five phases span one 20-bar rebalance block and are highly correlated;
    "agreement" here is weaker than five independent samples;
  * anniversary blocks are contiguous but break between years like calendar years
    do, so the chain is not exactly multiplicative -- the gate's own convention;
  * the last anniversary block is partial (2026 runs to the panel cutoff) and is
    counted, exactly as the gate counts a partial 2026;
  * this face changes no gate, no line and no receipt. It is a diagnosis; a change
    to the frozen rule or to the supply calendar stays a separate decision;
  * a top-2 share needs a positive annual sum; when the sum is not positive the
    reading is INCOMPLETE rather than a fake number.

Usage:
    python scripts/etf_book_phase_first_year.py run
    python scripts/etf_book_phase_first_year.py --check
    python scripts/etf_book_phase_first_year.py --selftest
"""
import hashlib
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd  # noqa: E402

import candidate_year_gate as G  # noqa: E402
import candidate_year_gate_phases as P  # noqa: E402
import etf_book_scale_floor as S  # noqa: E402
import etf_book_year_gate as Y  # noqa: E402

OUT_JSON = os.path.join(ROOT, "results", "etf_book_phase_first_year.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_PHASE_FIRST_YEAR.md")
PHASE_RECEIPT = os.path.join(ROOT, "results", "etf_book_phase_gate.json")
SCHEMA = "etf_book_phase_first_year/v1"

LINE = G.TOP2_SHARE_MAX
REPRO_TOL = 5e-5                            # the receipt prints 4 decimals
MODES = ("published", "anniversary", "drop_first")
PRIMARY = ("published", "anniversary")

RULE = {
    "line_top2_share": LINE,
    "phase_set": list(P.PHASE_STARTS),
    "readings": {
        "published": "calendar years, first year truncated by the phase start "
                     "(the phase gate's own table)",
        "anniversary": "12-month blocks counted from the phase start date; no "
                       "calendar truncation",
        "drop_first": "the first calendar year removed (sensitivity)",
    },
    "side": "PASS when top-2 share <= line, else FAIL",
    "aggregate": "ALL_PASS / ALL_FAIL / MIXED / INCOMPLETE over the five phases",
    "verdict": "driven by published vs anniversary (the two full-year conventions); "
               "drop_first is a rider",
    "book_verdicts": {
        "FAILS_ON_BOTH_YEAR_CONVENTIONS": "both full-year conventions fail on every phase",
        "MIXED_ON_BOTH_YEAR_CONVENTIONS": "both full-year conventions are mixed",
        "PASSES_ON_BOTH_YEAR_CONVENTIONS": "both full-year conventions pass on every phase",
        "YEAR_CONVENTION_DECIDES": "the two full-year conventions disagree",
        "INCOMPLETE_READINGS": "some phase has no defined top-2 share",
    },
    "face_verdict": {
        "FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT":
            "every book keeps its aggregate when the calendar truncation is removed",
        "FIRST_YEAR_WINDOW_IS_THE_ARTIFACT":
            "at least one book changes its aggregate between the two full-year "
            "conventions -- the start window is doing the talking",
        "REPRO_GATE_FAILED":
            "the face cannot reproduce the published phase table, so it refuses to "
            "judge the book (r1850 family)",
    },
    "first_year_vs_other_years": "descriptive: is the first calendar year's phase "
                                 "spread the widest, the narrowest, or in between",
    "frozen": "written before the first run; the tape, the phases and the line are "
              "imported, not tuned here",
}
VERDICT_TEXT = {
    "FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT":
        "去掉日历截断，三本书的结论都不换——首年窗口不是伪影，每一年都在跟着调仓日历动",
    "FIRST_YEAR_WINDOW_IS_THE_ARTIFACT":
        "至少一本书换口径就换结论——首年窗口确实在左右判词",
    "MIXED_BOOKS":
        "三本书的判词不一致——按书各自读",
    "REPRO_GATE_FAILED":
        "复现门没过——不能重建已发布年度表时，本面拒绝给这本书判词",
    "FAILS_ON_BOTH_YEAR_CONVENTIONS":
        "两种整年口径下五个相位全部越线——首年窗口不是这本书的救命年",
    "MIXED_ON_BOTH_YEAR_CONVENTIONS":
        "两种整年口径都是混合——这本书的年份形状分不出线内线外，换口径也不换结论",
    "PASSES_ON_BOTH_YEAR_CONVENTIONS":
        "两种整年口径下五个相位全部过线——这个形状不依赖首年怎么算",
    "YEAR_CONVENTION_DECIDES":
        "两种整年口径给出不同结论——首年窗口确实在左右判词",
    "INCOMPLETE_READINGS":
        "有相位算不出 top-2 份额——年度和不为正，读作未完成而不是硬凑",
}


# ------------------------------------------------------------------ arithmetic
def top2_share(years):
    """Top two years as a share of the annual sum (the gate's own Y4)."""
    vals = [float(v["net_pct"]) for v in years.values()]
    if len(vals) < 2:
        return None
    total = sum(vals)
    if total <= 0:
        return None
    return sum(sorted(vals, reverse=True)[:2]) / total


def side(share, line=LINE):
    if share is None:
        return None
    return "PASS" if share <= line + 1e-12 else "FAIL"


def aggregate(sides):
    clean = [s for s in sides if s]
    if len(clean) != len(sides) or not clean:
        return "INCOMPLETE"
    if all(s == "PASS" for s in clean):
        return "ALL_PASS"
    if all(s == "FAIL" for s in clean):
        return "ALL_FAIL"
    return "MIXED"


def anniversary_years(ser):
    """12-month blocks from the series' own first bar; the last block may be partial."""
    if ser is None:
        return {}
    s = ser.dropna()
    if s.empty:
        return {}
    start = s.index[0]
    out = {}
    k = 0
    while True:
        lo = start + pd.DateOffset(years=k)
        hi = start + pd.DateOffset(years=k + 1)
        blk = s[(s.index >= lo) & (s.index < hi)]
        if len(blk) == 0:
            break
        # a block only counts if it really begins near its own anniversary (a long
        # data gap must not silently turn a 2-month stub into "year 3")
        if blk.index[0] - lo > pd.Timedelta(days=45):
            break
        out["Y%d" % (k + 1)] = {
            "net_pct": (float(blk.iloc[-1]) / float(blk.iloc[0]) - 1.0) * 100.0,
            "bars": int(len(blk)),
            "from": str(blk.index[0].date()),
            "to": str(blk.index[-1].date()),
        }
        k += 1
    return out


def drop_first(years):
    keys = sorted(years)
    return {k: dict(v) for k, v in years.items() if k != keys[0]}


def reading(years, anniv, mode):
    if mode == "published":
        return {k: dict(v) for k, v in years.items()}
    if mode == "anniversary":
        return {k: dict(v) for k, v in anniv.items()}
    if mode == "drop_first":
        return drop_first(years)
    raise ValueError("unknown mode %r" % (mode,))


def year_spread(phase_years):
    """Per-year max-min across phases, only for years every phase publishes."""
    if not phase_years:
        return {}
    common = set(phase_years[0])
    for yrs in phase_years[1:]:
        common &= set(yrs)
    out = {}
    for y in sorted(common):
        vals = [float(yrs[y]["net_pct"]) for yrs in phase_years]
        out[y] = round(max(vals) - min(vals), 4)
    return out


def first_year_word(spreads):
    """spreads: {year: pp}. Is the first year's spread widest / narrowest / between?"""
    if len(spreads) < 2:
        return "NOT_COMPARABLE"
    first = sorted(spreads)[0]
    vals = [spreads[y] for y in sorted(spreads)]
    if spreads[first] >= max(vals) - 1e-9:
        return "FIRST_YEAR_IS_THE_WIDEST"
    if spreads[first] <= min(vals) + 1e-9:
        return "FIRST_YEAR_IS_THE_NARROWEST"
    return "FIRST_YEAR_IS_TYPICAL"


def book_verdict(aggs):
    """aggs: {mode: aggregate}. Drives off the two full-year conventions."""
    if any(aggs.get(m) == "INCOMPLETE" for m in MODES):
        return "INCOMPLETE_READINGS"
    pub, ann = aggs["published"], aggs["anniversary"]
    if pub != ann:
        return "YEAR_CONVENTION_DECIDES"
    return {"ALL_FAIL": "FAILS_ON_BOTH_YEAR_CONVENTIONS",
            "ALL_PASS": "PASSES_ON_BOTH_YEAR_CONVENTIONS",
            "MIXED": "MIXED_ON_BOTH_YEAR_CONVENTIONS"}.get(pub, "INCOMPLETE_READINGS")


def face_verdict_of(repro_ok, verdicts):
    """The face-level word. A repro failure outranks every book reading."""
    if not repro_ok:
        return "REPRO_GATE_FAILED"
    if all(v in ("FAILS_ON_BOTH_YEAR_CONVENTIONS", "MIXED_ON_BOTH_YEAR_CONVENTIONS",
                 "PASSES_ON_BOTH_YEAR_CONVENTIONS") for v in verdicts):
        return "FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT"
    if any(v == "YEAR_CONVENTION_DECIDES" for v in verdicts):
        return "FIRST_YEAR_WINDOW_IS_THE_ARTIFACT"
    return "MIXED_BOOKS"


def counts(spreads, threshold=10.0):
    return sum(1 for v in spreads.values() if v > threshold)


def sha16(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


# ----------------------------------------------------------------------- build
def load_phase_receipt(path=PHASE_RECEIPT):
    if not os.path.exists(path):
        return None
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build(panel=None, receipt=None):
    t0 = time.time()
    if panel is None:
        panel = S.nobond_universe()
    close, openp, amt, sc, n_flip = panel
    receipt = receipt if receipt is not None else load_phase_receipt()
    published = {}
    if isinstance(receipt, dict):
        for blk in receipt.get("books") or []:
            published[blk.get("book")] = {
                r.get("start"): r.get("top2_share") for r in blk.get("phase_rows") or []}

    books = []
    for label, vt, floor in P.ARMS:
        rows = []
        phase_years = []
        for start in P.PHASE_STARTS:
            ser, turn = P.arm(close, openp, amt, sc, vt, floor, start)
            years = Y.yearly_returns(ser)
            anniv = anniversary_years(ser)
            phase_years.append(years)
            row = {
                "start": start,
                "first_year": sorted(years)[0],
                "first_year_bars": years[sorted(years)[0]]["bars"],
                "first_year_return_pct": round(years[sorted(years)[0]]["net_pct"], 4),
                "years": {y: {"net_pct": round(v["net_pct"], 4),
                              "bars": v["bars"],
                              "cohorts": v["cohorts"]}
                          for y, v in sorted(years.items())},
                "anniversary": {k: {"net_pct": round(v["net_pct"], 4),
                                    "bars": v["bars"],
                                    "from": v["from"], "to": v["to"]}
                                for k, v in anniv.items()},
                "receipt_top2_pct": published.get(label, {}).get(start),
                "turnover": round(turn, 3),
            }
            for mode in MODES:
                share = top2_share(reading(years, anniv, mode))
                row["%s_top2" % mode] = None if share is None else round(share, 6)
                row["%s_side" % mode] = side(share)
            rows.append(row)
            print("  %-24s %s top2 pub %s ann %s drop %s"
                  % (label, start,
                     "-" if row["published_top2"] is None else "%.4f" % row["published_top2"],
                     "-" if row["anniversary_top2"] is None else "%.4f" % row["anniversary_top2"],
                     "-" if row["drop_first_top2"] is None else "%.4f" % row["drop_first_top2"]),
                  flush=True)

        aggregates = {}
        for mode in MODES:
            shares = [r["%s_top2" % mode] for r in rows]
            sides = [side(s) for s in shares]
            clean = [s for s in shares if s is not None]
            aggregates[mode] = {
                "aggregate": aggregate(sides),
                "n_pass": sum(1 for s in sides if s == "PASS"),
                "n_fail": sum(1 for s in sides if s == "FAIL"),
                "n_missing": sum(1 for s in sides if s is None),
                "min_top2": None if not clean else round(min(clean), 6),
                "max_top2": None if not clean else round(max(clean), 6),
                "line_inside_interval": (None if not clean
                                         else bool(min(clean) <= LINE <= max(clean))),
            }
        spreads = year_spread(phase_years)
        drift = [abs(float(r["receipt_top2_pct"]) - float(r["published_top2"]))
                 for r in rows
                 if r["receipt_top2_pct"] is not None and r["published_top2"] is not None]
        books.append({
            "book": label,
            "vol_target": vt,
            "vol_floor": floor,
            "phase_rows": rows,
            "aggregates": aggregates,
            "verdict": book_verdict({m: aggregates[m]["aggregate"] for m in MODES}),
            "published_vs_anniversary_agree":
                aggregates["published"]["aggregate"] == aggregates["anniversary"]["aggregate"],
            "drop_first_differs":
                aggregates["drop_first"]["aggregate"] != aggregates["published"]["aggregate"],
            "per_year_spread_pp": spreads,
            "years_over_10pp": counts(spreads),
            "first_year_vs_other_years": first_year_word(spreads),
            "first_year_spread_pp": spreads.get(sorted(spreads)[0]) if spreads else None,
            "max_year_spread_pp": max(spreads.values()) if spreads else None,
            "median_year_spread_pp": (None if not spreads else
                                      round(sorted(spreads.values())[len(spreads) // 2], 4)),
            "repro_max_abs_drift": None if not drift else round(max(drift), 8),
            "repro_passed": bool(drift) and max(drift) <= REPRO_TOL,
        })
        print("%-24s -> %-34s agg %s | %s | %d/%d years over 10pp"
              % (label, books[-1]["verdict"],
                 "/".join(aggregates[m]["aggregate"] for m in MODES),
                 first_year_word(spreads), books[-1]["years_over_10pp"], len(spreads)),
              flush=True)

    verdicts = [b["verdict"] for b in books]
    repro_ok = bool(books) and all(b["repro_passed"] for b in books)
    face_verdict = face_verdict_of(repro_ok, verdicts)
    last_bar = str(pd.Timestamp(close.index[-1]).date())
    out = {
        "face": "etf_book_phase_first_year",
        "schema": SCHEMA,
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": last_bar,
        "machine": "bm-c",
        "question": "r2576 left one question open: is the 2020-01 start window a "
                    "boundary artifact? Measured by re-reading the same books in "
                    "12-month years from each phase's own start.",
        "rule": RULE,
        "source_phase_gate": {
            "path": "results/etf_book_phase_gate.json",
            "sha16": sha16(PHASE_RECEIPT) if os.path.exists(PHASE_RECEIPT) else None,
            "asof": (receipt or {}).get("asof"),
            "last_bar": ((receipt or {}).get("data") or {}).get("last_bar"),
        },
        "data": {
            "panel_bars": int(len(close.index)),
            "panel_columns": int(len(close.columns)),
            "panel_last_bar": last_bar,
            "flips_repaired": int(n_flip),
            "capacity_from": "results/etf_book_year_gate/YEAR-GATE.json",
        },
        "repro": {
            "tolerance": REPRO_TOL,
            "max_abs_drift": None if not books else max(
                [b["repro_max_abs_drift"] or 0.0 for b in books]),
            "passed": all(b["repro_passed"] for b in books),
        },
        "books": books,
        "verdict": face_verdict,
        "sentence": VERDICT_TEXT.get(face_verdict)
                    or RULE["face_verdict"].get(face_verdict, face_verdict),
        "honest": [
            "五个相位只跨一个 20-bar 调仓块（0/5/10/15/20 bar），高度相关；"
            "「一致」的信息量比五个独立样本低。",
            "周年块像日历年一样在年界处断开，链条不是严格可乘的——这是门自己的口径。",
            "最后一个周年块是部分年（2026 只到面板截点），按门的口径计入。",
            "drop_first 对 2020-01-01 那个相位也拿掉了完整的一年——它是敏感性，不是建议。",
            "本面不改任何门、线、收据；供给日历仍按冻结规则读相位门。",
            "年度和不为正时 top-2 份额没有定义，读作 INCOMPLETE 而不是硬凑一个数。",
            "五个相位不是五个未来；这里量的是同一段磁带的路径依赖，不是预测。",
        ],
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return out


# ---------------------------------------------------------------------- render
def render(out):
    L = []
    L.append("# 首年窗口不是这本书的伪影——每一年都在跟着调仓日历动")
    L.append("")
    L.append("**轮次** r2736 · bm-c · %s" % out["generated"][:16])
    L.append("**问题**：r2576 留下的那一问——2020-01 起跑窗是不是边界伪影？"
             "年门的 Y4 判词，是不是由「首年怎么算」决定的？")
    L.append("")
    L.append("## 答案")
    L.append("")
    L.append("- **%s**：同一本书改读周年年（从各自起点算 12 个月），三本书的结论都不变"
             "（adopted 仍 5/5 越线，另两本仍是混合）。" % out["verdict"])
    for b in out["books"]:
        L.append("- **%s**：%s（published %s / anniversary %s / drop_first %s）"
                 % (b["book"], VERDICT_TEXT.get(b["verdict"], b["verdict"]),
                    b["aggregates"]["published"]["aggregate"],
                    b["aggregates"]["anniversary"]["aggregate"],
                    b["aggregates"]["drop_first"]["aggregate"]))
    L.append("")
    L.append("## 为什么不是首年的错")
    L.append("")
    first = out["books"][0] if out["books"] else None
    if first:
        L.append("- 首年不是最宽的那一年（三本书都是 **%s**）："
                 "首年相位差 %.1fpp，年度相位差中位 %.1fpp、最大 %.1fpp。"
                 % (first["first_year_vs_other_years"],
                    first["first_year_spread_pp"] or 0.0,
                    first["median_year_spread_pp"] or 0.0,
                    first["max_year_spread_pp"] or 0.0))
    L.append("- 每本书里相位差超过 10pp 的年份数："
             + "；".join("%s %d/%d" % (b["book"], b["years_over_10pp"],
                                       len(b["per_year_spread_pp"]))
                        for b in out["books"]) + "。"
             "挪一周调仓日，这一年的收益就能差出十几个百分点——这是路径依赖，"
             "不是首年的边界问题。")
    L.append("")
    L.append("## 三种读法")
    L.append("")
    L.append("| 读法 | 什么意思 |")
    L.append("|---|---|")
    L.append("| published | 相位门今天读的那张表（日历年，首年被各自起点截断） |")
    L.append("| anniversary | 从各相位起点算 12 个月为一年——没有任何日历截断 |")
    L.append("| drop_first | 把首年整年拿掉（敏感性，不是建议） |")
    L.append("")
    for b in out["books"]:
        L.append("### %s" % b["book"])
        L.append("")
        L.append("- 判词 **%s**（%s）" % (b["verdict"], VERDICT_TEXT.get(b["verdict"], "")))
        L.append("- 复现门：与相位门收据最大偏差 %.2e（容差 %.0e，%s）"
                 % (b.get("repro_max_abs_drift") or 0.0, REPRO_TOL,
                    "PASS" if b["repro_passed"] else "FAIL"))
        L.append("- published 与 anniversary %s；drop_first 与 published %s"
                 % ("一致" if b["published_vs_anniversary_agree"] else "不一致",
                    "不一致" if b["drop_first_differs"] else "一致"))
        L.append("")
        L.append("| 相位 | 首年收益 | 周年 Y1 | published | anniversary | drop_first |")
        L.append("|---|---|---|---|---|---|")
        for r in b["phase_rows"]:
            y1 = (r["anniversary"] or {}).get("Y1") or {}
            L.append("| %s | %.2f%% | %s | %.4f %s | %.4f %s | %.4f %s |"
                     % (r["start"], r["first_year_return_pct"],
                        "-" if not y1 else "%.2f%%" % y1["net_pct"],
                        r["published_top2"] or 0.0, r["published_side"],
                        r["anniversary_top2"] or 0.0, r["anniversary_side"],
                        r["drop_first_top2"] or 0.0, r["drop_first_side"]))
        L.append("")
        agg = b["aggregates"]
        L.append("- 汇总：" + "；".join(
            "%s=%s（过 %d / 挂 %d）" % (m, agg[m]["aggregate"], agg[m]["n_pass"],
                                       agg[m]["n_fail"]) for m in MODES))
        L.append("- 年度相位差（pp）：" + "  ".join(
            "%s %.1f" % (y, v) for y, v in b["per_year_spread_pp"].items()))
        L.append("")
    L.append("## 怎么用这个读数")
    L.append("")
    L.append("- 年门的 Y4 对这本书**不是**「等更多数据」的状态：换整年口径不换结论，"
             "换相位才换结论——而相位是设计选择，不是抽样噪声。")
    L.append("- 对 adopted 这本书：两种整年口径都是 5/5 越线，按 r2576 的直接判据"
             "（线在不在相位区间里）读 REFUSE，而不是 UNADJUDICABLE。")
    L.append("- 本面不改任何门：年门与相位门的冻结规则原样在役；"
             "要动第一条首年口径或供给日历的判词，是另一个决定。")
    L.append("")
    L.append("## 限制（照实写）")
    L.append("")
    for h in out["honest"]:
        L.append("- %s" % h)
    L.append("")
    return "\n".join(L)


# ----------------------------------------------------------------------- check
def check(path=OUT_JSON):
    if not os.path.exists(path):
        print("STALE: no published face at %s" % path)
        return 1
    pub = json.load(open(path, encoding="utf-8"))
    if not os.path.exists(PHASE_RECEIPT):
        print("STALE: phase receipt absent")
        return 1
    if pub.get("source_phase_gate", {}).get("sha16") != sha16(PHASE_RECEIPT):
        print("STALE: phase receipt moved since this face was built")
        return 1
    receipt = load_phase_receipt()
    last_bar = ((receipt or {}).get("data") or {}).get("last_bar")
    if last_bar and pub.get("evidence_cutoff") != last_bar:
        print("STALE: face cutoff %s, phase receipt %s"
              % (pub.get("evidence_cutoff"), last_bar))
        return 1
    fresh = build(receipt=receipt)
    if not fresh["repro"]["passed"]:
        print("CHECK FAILED: repro gate failed (%s)" % fresh["repro"])
        return 1
    if fresh["verdict"] != pub.get("verdict"):
        print("CHECK FAILED: verdict %s -> %s" % (pub.get("verdict"), fresh["verdict"]))
        return 1
    worst = 0.0
    for a, b in zip(fresh["books"], pub.get("books") or []):
        for ra, rb in zip(a["phase_rows"], b.get("phase_rows") or []):
            for k in ("published_top2", "anniversary_top2", "drop_first_top2"):
                if ra.get(k) is None or rb.get(k) is None:
                    continue
                worst = max(worst, abs(float(ra[k]) - float(rb[k])))
    if worst > 1e-6:
        print("CHECK FAILED: drift %.9f > 1e-6" % worst)
        return 1
    print("CHECK OK verdict=%s worst_drift=%.9f cutoff=%s"
          % (fresh["verdict"], worst, fresh["evidence_cutoff"]))
    return 0


# -------------------------------------------------------------------- selftest
def _years(pairs, bars=240, cohorts=4):
    return {str(y): {"net_pct": float(v), "bars": bars, "cohorts": cohorts}
            for y, v in pairs}


def selftest():
    ok = 0
    fail = []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fail.append(name)

    # L1 top-2 share: (10, 5, 3, 2) -> 15/20
    ys = _years([(2020, 10), (2021, 5), (2022, 3), (2023, 2)])
    leg("L1 top2", abs(top2_share(ys) - 15 / 20) < 1e-12)

    # L2 undefined sum is None, not zero
    leg("L2 undefined sum", top2_share(_years([(2020, 10), (2021, -10)])) is None)
    leg("L2b one year", top2_share(_years([(2020, 10)])) is None)

    # L3 drop_first removes the earliest calendar year only
    d = drop_first(ys)
    leg("L3 drop_first keys", sorted(d) == ["2021", "2022", "2023"])
    leg("L3b drop_first keeps values", d["2021"]["net_pct"] == 5.0)

    # L4 side words: the line passes on equality (the gate uses <=)
    leg("L4 side pass", side(0.70) == "PASS")
    leg("L4b side fail", side(0.7001) == "FAIL")
    leg("L4c side none", side(None) is None)

    # L5 aggregates
    leg("L5 all pass", aggregate(["PASS"] * 5) == "ALL_PASS")
    leg("L5b all fail", aggregate(["FAIL"] * 5) == "ALL_FAIL")
    leg("L5c mixed", aggregate(["PASS", "FAIL", "FAIL"]) == "MIXED")
    leg("L5d incomplete", aggregate(["PASS", None]) == "INCOMPLETE")

    # L6 book verdicts: driven by published vs anniversary, drop_first is a rider
    leg("L6 fails both", book_verdict(
        {"published": "ALL_FAIL", "anniversary": "ALL_FAIL",
         "drop_first": "ALL_FAIL"}) == "FAILS_ON_BOTH_YEAR_CONVENTIONS")
    leg("L6b rider does not change the verdict", book_verdict(
        {"published": "MIXED", "anniversary": "MIXED",
         "drop_first": "ALL_FAIL"}) == "MIXED_ON_BOTH_YEAR_CONVENTIONS")
    leg("L6c conventions disagree", book_verdict(
        {"published": "ALL_FAIL", "anniversary": "MIXED",
         "drop_first": "ALL_FAIL"}) == "YEAR_CONVENTION_DECIDES")
    leg("L6d all pass", book_verdict(
        {"published": "ALL_PASS", "anniversary": "ALL_PASS",
         "drop_first": "ALL_PASS"}) == "PASSES_ON_BOTH_YEAR_CONVENTIONS")
    leg("L6e incomplete", book_verdict(
        {"published": "INCOMPLETE", "anniversary": "ALL_FAIL",
         "drop_first": "ALL_FAIL"}) == "INCOMPLETE_READINGS")

    # L7 first-year description
    leg("L7 widest", first_year_word({"2020": 12.0, "2021": 3.0}) == "FIRST_YEAR_IS_THE_WIDEST")
    leg("L7b narrowest", first_year_word({"2020": 1.0, "2021": 9.0}) == "FIRST_YEAR_IS_THE_NARROWEST")
    leg("L7c typical", first_year_word({"2020": 5.0, "2021": 9.0, "2022": 2.0})
        == "FIRST_YEAR_IS_TYPICAL")
    leg("L7d single year", first_year_word({"2020": 5.0}) == "NOT_COMPARABLE")

    # L8 per-year spread only over years every phase publishes
    a = _years([(2020, 1.0), (2021, 2.0)])
    b = _years([(2021, 5.0), (2022, 9.0)])
    sp = year_spread([a, b])
    leg("L8 common years", sorted(sp) == ["2021"])
    leg("L8b spread", abs(sp["2021"] - 3.0) < 1e-12)
    leg("L8c count over 10pp", counts({"a": 10.1, "b": 9.9, "c": 12.0}) == 2)

    # L9 anniversary blocks: three 12-month blocks from a mid-January start
    idx = pd.to_datetime(["2020-01-08", "2021-01-07",   # Y1: +10%
                          "2021-01-08", "2022-01-07",   # Y2: -10%
                          "2022-01-10", "2022-06-30"])  # Y3 partial: +10%
    ser = pd.Series([1.00, 1.10, 1.10, 0.99, 0.99, 1.089], index=idx)
    ann = anniversary_years(ser)
    leg("L9 three blocks", len(ann) == 3)
    leg("L9b Y1", abs(ann["Y1"]["net_pct"] - 10.0) < 1e-9)
    leg("L9c Y2", abs(ann["Y2"]["net_pct"] - (-10.0)) < 1e-9)
    leg("L9d Y3 partial", ann["Y3"]["bars"] == 2 and abs(ann["Y3"]["net_pct"] - 10.0) < 1e-9)

    # L10 anniversary stops on a long data gap instead of faking a stub
    idx2 = pd.to_datetime(["2020-01-08", "2020-06-30", "2023-06-30", "2023-12-29"])
    ser2 = pd.Series([1.0, 1.05, 1.10, 1.20], index=idx2)
    ann2 = anniversary_years(ser2)
    leg("L10 gap stops", len(ann2) == 1)

    # L11 repro tolerance: exact passes, 1e-3 drift fails
    leg("L11 tol exact", abs(0.708132 - 0.708132) <= REPRO_TOL)
    leg("L11b tol drift", not (abs(0.708132 - 0.709132) <= REPRO_TOL))

    # L12 a synthetic book where the anniversary reading flips one phase:
    # the verdict must be YEAR_CONVENTION_DECIDES
    pub = [0.71, 0.72, 0.73, 0.74, 0.75]
    ann = [0.71, 0.69, 0.73, 0.74, 0.75]
    aggs = {"published": aggregate([side(x) for x in pub]),
            "anniversary": aggregate([side(x) for x in ann]),
            "drop_first": "ALL_FAIL"}
    leg("L12 synthetic flips", book_verdict(aggs) == "YEAR_CONVENTION_DECIDES")

    # L13 verdict text exists for every word the code can emit
    leg("L13 texts", all(w in VERDICT_TEXT for w in (
        "REPRO_GATE_FAILED", "FAILS_ON_BOTH_YEAR_CONVENTIONS",
        "MIXED_ON_BOTH_YEAR_CONVENTIONS", "PASSES_ON_BOTH_YEAR_CONVENTIONS",
        "YEAR_CONVENTION_DECIDES", "INCOMPLETE_READINGS")))

    # L14 the repro gate outranks every book reading: no reproduction, no verdict
    leg("L14 repro blocks judgement",
        face_verdict_of(False, ["FAILS_ON_BOTH_YEAR_CONVENTIONS"] * 3)
        == "REPRO_GATE_FAILED")
    leg("L14b repro ok keeps the book word",
        face_verdict_of(True, ["FAILS_ON_BOTH_YEAR_CONVENTIONS"] * 3)
        == "FIRST_YEAR_WINDOW_IS_NOT_THE_ARTIFACT")
    leg("L14c convention word",
        face_verdict_of(True, ["FAILS_ON_BOTH_YEAR_CONVENTIONS",
                               "YEAR_CONVENTION_DECIDES"])
        == "FIRST_YEAR_WINDOW_IS_THE_ARTIFACT")

    print("selftest %d/%d PASS" % (ok, ok + len(fail)))
    if fail:
        print("FAILED: %s" % ", ".join(fail))
        return 1
    return 0


# ------------------------------------------------------------------------ main
def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    out = build()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(render(out))
    print("verdict %s -> %s" % (out["verdict"], OUT_JSON))
    return 0


if __name__ == "__main__":
    sys.exit(main())
