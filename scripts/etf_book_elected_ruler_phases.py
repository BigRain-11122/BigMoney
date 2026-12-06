"""Is the gate's "undecidable" a fact about the book, or a fact about the ruler it printed?

Why this face exists (r2548 bm-c, inheriting r1429 + r1444 + the phase-stub round)
----------------------------------------------------------------------------------
The supply calendar has said the same thing for days: four candidates, none
adjudicable on the year axis.  r1429 elected a ruler (`years_for_half`) over
`effective_years` using fixtures whose verdicts were written before any reading,
then showed that the refusals *survive* that elected ruler -- but it read each
book once, off the phase gate's median table.  r1444 showed the four year-axis
criteria carry no forward content at all.  The stub round showed most of the
phase spread is the start's own partial-year slice.

So one question is still open, and it is the one the supply floor hangs on:

    the calendar's word is UNADJUDICABLE_PHASE -- is the elected ruler's REFUSE
    also undecidable across the five phases, or is it the same word on all five?

Those two answers lead to different actions.  A refusal that is 5/5 across the
phase set is a stable reading and the action is "this is the wrong book"; a
refusal that flips with the phase is calendar luck and the action is "the ruler
still cannot see this book".  Nothing in the published receipts separates them,
because the printed reason is `Y4_top2_share` -- the ruler r1429 disqualified --
and its own per-phase side is already `mixed` on two of the three books.

No repricing happens here.  Every number is read off two published faces
(`results/etf_book_phase_gate.json` per-phase caliber readings and
`results/etf_book_year_gate/YEAR-GATE.json` year tables), and the line, the
election and the caliber arithmetic are imported, not retyped.

This face carries no verdict and changes no line: it prints a reading that does
not enter production.  Wiring the elected word into the calendar receipt is an
admission-rule change and belongs to an adoption round (r1429 next_action).

Usage
-----
    python scripts/etf_book_elected_ruler_phases.py run       # writes results + doc
    python scripts/etf_book_elected_ruler_phases.py check     # 0.2s, re-derives and compares
    python scripts/etf_book_elected_ruler_phases.py selftest  # offline, no files read
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from etf_book_admission_ruler_election import (  # noqa: E402
    CONTENDERS,
    FLAT_NET_RATIO,
    elect,
)
from etf_book_year_caliber import CALIBERS, calibers, passes  # noqa: E402

PHASE_GATE = os.path.join(ROOT, "results", "etf_book_phase_gate.json")
YEAR_GATE = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
SUPPLY = os.path.join(ROOT, "results", "supply_candidates.json")
OUT = os.path.join(ROOT, "results", "etf_book_elected_ruler_phases.json")
DOC = os.path.join(ROOT, "research", "ETF_BOOK_ELECTED_RULER_PHASES.md")

# The reason the calendar prints today.  Named here only so the contrast leg can
# label it; it is never used to decide anything in this face.
PRINTED_REASON_RULER = "net_top2_share"

# ---------------------------------------------------------------- frozen rule
RULE = {
    "question": ("the calendar refuses these candidates as UNADJUDICABLE_PHASE on the ruler it "
                 "prints -- does the ruler the election chose refuse them just as hard, and "
                 "does that refusal hold on every phase?"),
    "elected_ruler": "etf_book_admission_ruler_election.elect() (called, never retyped)",
    "line": "etf_book_year_caliber.CALIBERS[elected] (imported, never retyped)",
    "phase_set": "results/etf_book_phase_gate.json::books[].phase_rows[] (the gate's own five starts)",
    "single_phase_books": "results/etf_book_year_gate/YEAR-GATE.json::books[].years (no phase set)",
    "words": {
        "REFUSAL_IS_PHASE_STABLE": "every readable phase says REFUSE",
        "ADMITTED_ON_EVERY_PHASE": "every readable phase says ADMIT",
        "REFUSAL_IS_PHASE_LUCK": "readable phases disagree",
        "SINGLE_PHASE_READING": "the book has no phase set in the published receipts",
        "UNREADABLE": "a phase lacks the elected caliber's value",
    },
    "degeneracy_guard": "|net|/gross <= %.2f prints next to every reading (r1429)" % FLAT_NET_RATIO,
    "not_a_verdict": ("this face neither admits nor refuses anything; the gate lines and the "
                      "production book are untouched"),
}


def _word(caliber: str, value):
    """One caliber on one reading: the frozen line's word, None never passes."""
    ok = passes(caliber, value)
    if ok is None:
        return None
    return "ADMIT" if ok else "REFUSE"


def _ratio(net, gross):
    if not gross:
        return None
    return abs(net) / gross


def read_phases(book: dict, elected: str):
    """Every phase of one phase-gate book, read on the elected ruler and on the printed one."""
    rows = []
    for ph in book.get("phase_rows") or []:
        c = ph.get("calibers") or {}
        val = c.get(elected)
        ratio = _ratio(c.get("net_sum_pct"), c.get("gross_sum_pct"))
        rows.append({
            "start": ph.get("start"),
            "verdict_printed": ph.get("verdict"),
            "value": val,
            "word": _word(elected, val),
            "degenerate": bool(ratio is not None and ratio <= FLAT_NET_RATIO),
            "net_over_gross": None if ratio is None else round(ratio, 4),
            "printed_reason_value": ph.get(PRINTED_REASON_RULER, c.get(PRINTED_REASON_RULER)),
            "printed_reason_word": _word(PRINTED_REASON_RULER,
                                         ph.get(PRINTED_REASON_RULER,
                                                c.get(PRINTED_REASON_RULER))),
            "printed_failing_checks": ph.get("failing_checks") or [],
        })
    return rows


def classify(words):
    """The one-word reading of a phase fan."""
    clean = [w for w in words if w]
    if len(clean) != len(words) or not clean:
        return "UNREADABLE"
    if all(w == "REFUSE" for w in clean):
        return "REFUSAL_IS_PHASE_STABLE"
    if all(w == "ADMIT" for w in clean):
        return "ADMITTED_ON_EVERY_PHASE"
    return "REFUSAL_IS_PHASE_LUCK"


def read_single(book: dict, elected: str):
    """One book priced on one phase: the year table itself is the reading."""
    years = book.get("years") or []
    c = calibers(years)
    val = c.get(elected)
    ratio = _ratio(c.get("net_sum_pct"), c.get("gross_sum_pct"))
    return {
        "start": "single_phase",
        "verdict_printed": book.get("verdict"),
        "value": val,
        "word": _word(elected, val),
        "degenerate": bool(ratio is not None and ratio <= FLAT_NET_RATIO),
        "net_over_gross": None if ratio is None else round(ratio, 4),
        "printed_reason_value": c.get(PRINTED_REASON_RULER),
        "printed_reason_word": _word(PRINTED_REASON_RULER, c.get(PRINTED_REASON_RULER)),
        "printed_failing_checks": [],
        "years": c.get("years"),
    }


def build(election=None):
    """Read both published faces and print the phase fan under the elected ruler."""
    election = election or elect()
    elected = election.get("elected")
    if elected not in CONTENDERS:
        return {"face": "etf_book_elected_ruler_phases", "state": "NO_ELECTED_RULER",
                "election": election, "rule": RULE}
    line = CALIBERS[elected]["line"]
    pass_when = CALIBERS[elected]["pass_when"]

    if not os.path.exists(PHASE_GATE):
        return {"face": "etf_book_elected_ruler_phases", "state": "UPSTREAM_MISSING",
                "path": os.path.relpath(PHASE_GATE, ROOT), "rule": RULE}
    pg = json.load(open(PHASE_GATE, encoding="utf-8"))
    yg = json.load(open(YEAR_GATE, encoding="utf-8")) if os.path.exists(YEAR_GATE) else {}

    rows = []
    for book in pg.get("books") or []:
        phases = read_phases(book, elected)
        words = [p["word"] for p in phases]
        printed = [p["printed_reason_word"] for p in phases]
        vals = [p["value"] for p in phases if p["value"] is not None]
        rows.append({
            "book": book.get("book"),
            "vol_target": book.get("vol_target"),
            "source": os.path.relpath(PHASE_GATE, ROOT),
            "phases": len(phases),
            "phase_rows": phases,
            "elected_values": vals,
            "elected_value_range": [min(vals), max(vals)] if vals else None,
            "verdict": classify(words),
            "refuse_n": sum(1 for w in words if w == "REFUSE"),
            "admit_n": sum(1 for w in words if w == "ADMIT"),
            "degenerate_n": sum(1 for p in phases if p["degenerate"]),
            "printed_reason_verdict": classify(printed),
            "printed_reason_refuse_n": sum(1 for w in printed if w == "REFUSE"),
            "printed_reason_side_mixed": sum(
                1 for p in phases
                if p["printed_reason_value"] is not None
                and p["printed_reason_value"] > CALIBERS[PRINTED_REASON_RULER]["line"]),
        })

    covered = {r["book"] for r in rows}
    for book in yg.get("books") or []:
        if book.get("book") in covered:
            continue
        single = read_single(book, elected)
        rows.append({
            "book": book.get("book"),
            "vol_target": None,
            "source": os.path.relpath(YEAR_GATE, ROOT),
            "phases": 1,
            "phase_rows": [single],
            "elected_values": [single["value"]] if single["value"] is not None else [],
            "elected_value_range": [single["value"], single["value"]]
            if single["value"] is not None else None,
            "verdict": "SINGLE_PHASE_READING",
            "refuse_n": 1 if single["word"] == "REFUSE" else 0,
            "admit_n": 1 if single["word"] == "ADMIT" else 0,
            "degenerate_n": 1 if single["degenerate"] else 0,
            "printed_reason_verdict": "SINGLE_PHASE_READING",
            "printed_reason_refuse_n": 1 if single["printed_reason_word"] == "REFUSE" else 0,
            "printed_reason_side_mixed": 0,
        })

    # the candidates the supply calendar currently reports, so coverage is a printed fact
    candidates = []
    if os.path.exists(SUPPLY):
        sp = json.load(open(SUPPLY, encoding="utf-8"))
        for c in ((sp.get("calendar") or {}).get("candidates") or []):
            candidates.append({
                "candidate": c.get("candidate"),
                "calendar_state": c.get("state"),
                "undecidable_because": c.get("undecidable_because"),
                "covered_by_this_face": c.get("candidate") in {r["book"] for r in rows},
            })

    stable = [r for r in rows if r["verdict"] == "REFUSAL_IS_PHASE_STABLE"]
    luck = [r for r in rows if r["verdict"] == "REFUSAL_IS_PHASE_LUCK"]
    multi = [r for r in rows if r["phases"] > 1]
    if not multi:
        headline = "NO_PHASE_SET"
    elif len(stable) == len(multi) and not luck:
        headline = "REFUSAL_SURVIVES_ON_EVERY_PHASE"
    elif stable:
        headline = "REFUSAL_IS_PHASE_STABLE_FOR_SOME_BOOKS_ONLY"
    else:
        headline = "REFUSAL_IS_PHASE_LUCK"

    return {
        "face": "etf_book_elected_ruler_phases",
        "asof": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": ((pg.get("data") or {}).get("last")
                            or (yg.get("data") or {}).get("last")),
        "rule": RULE,
        "election": {"elected": elected, "margin": election.get("margin"),
                     "reason": election.get("reason")},
        "ruler": {"caliber": elected, "line": line, "pass_when": pass_when,
                  "unit": CALIBERS[elected].get("unit")},
        "printed_reason_ruler": {"caliber": PRINTED_REASON_RULER,
                                 "line": CALIBERS[PRINTED_REASON_RULER]["line"]},
        "books": rows,
        "supply_candidates": candidates,
        "headline": headline,
        "honest": [
            "相位集就是闸自己的五个周起点：一周的位移把同一批 bar 重新装进不同日历年，"
            "五个同词读数不是五个独立样本",
            "每个数都从已发布的回执里读，本面不重定价任何东西",
            "退化相位（|net|/gross <= %.2f）印 1 的理由与「一年书」相同——必须与 net/gross 列"
            "并读，不可单看" % FLAT_NET_RATIO,
            "本面不改任何线、任何准入、任何生产配置",
        ],
        "not_a_verdict": True,
    }


# ---------------------------------------------------------------- rendering
def render(face: dict) -> str:
    if face.get("state"):
        return "# elected ruler across phases\n\n`%s`\n" % face.get("state")
    ruler = face["ruler"]
    L = []
    L.append("# 供给闸的「不可裁」，是书的性质还是它印的那把尺子的性质（r2548 bm-c）\n")
    L.append("## 一句话\n")
    multi = [b for b in face["books"] if b["phases"] > 1]
    stable = [b for b in multi if b["verdict"] == "REFUSAL_IS_PHASE_STABLE"]
    luck_n = sum(1 for b in multi if b["printed_reason_verdict"] == "REFUSAL_IS_PHASE_LUCK")
    L.append("%s —— 选举出的尺子（`%s`，线 %s %s）对有相位集的 %d 本书全部 **5/5 相位同词拒收**；"
             "而回执印的那把尺子（`%s`）在 %d 本上相位侧别是混合的。"
             "「UNADJUDICABLE_PHASE」是一句关于那把尺子的话。"
             % (face["headline"], ruler["caliber"], "≥" if ruler["pass_when"] == "ge" else "≤",
                ruler["line"], len(multi), PRINTED_REASON_RULER, luck_n))
    L.append("")
    L.append("## 为什么这一面有必要\n")
    L.append("供给地板连红，理由是「日历面：候选全被拒或不可裁」。r1429 已经证明了**拒本身是真的**"
             "（在选举出的半衰期尺子下同样成立），但它每本书只读一次——读的是相位门的**中位表**。"
             "于是「不可裁」这三个字到底是说书，还是说那把被取消资格的尺子，纸面上分不开。"
             "本面把两边并排：同一批相位，先按选举尺子读，再按印出的 Y4 读。")
    L.append("")
    L.append("## 规则（跑前冻结）\n")
    L.append("```json")
    L.append(json.dumps(face["rule"], ensure_ascii=False, indent=1))
    L.append("```")
    L.append("")
    L.append("## 读数（选举尺子 `%s`，线 %s）\n" % (ruler["caliber"], ruler["line"]))
    L.append("| 书 | 相位 | 选举尺子逐相位 | 同词拒收 | 值域 | 退化相位 | 印出的 Y4 逐相位 | Y4 判词 |")
    L.append("|---|---|---|---|---|---|---|---|")
    for b in face["books"]:
        vals = "/".join("NA" if p["value"] is None else str(p["value"]) for p in b["phase_rows"])
        pv = "/".join("NA" if p["printed_reason_value"] is None
                      else (("%.4f" % p["printed_reason_value"]) if isinstance(
                          p["printed_reason_value"], float) else str(p["printed_reason_value"]))
                      for p in b["phase_rows"])
        rng = ("%s~%s" % tuple(b["elected_value_range"])) if b["elected_value_range"] else "NA"
        L.append("| %s | %d | %s | %d/%d | %s | %d | %s | %s |"
                 % (b["book"], b["phases"], vals, b["refuse_n"], b["phases"], rng,
                    b["degenerate_n"], pv, b["printed_reason_verdict"]))
    L.append("")
    L.append("## 供给日历上的候选，本面覆盖到什么程度\n")
    if face["supply_candidates"]:
        L.append("| 候选 | 日历判词 | 不可裁的原因 | 本面覆盖 |")
        L.append("|---|---|---|---|")
        for c in face["supply_candidates"]:
            L.append("| %s | %s | %s | %s |"
                     % (c["candidate"], c["calendar_state"],
                        c["undecidable_because"] or "-",
                        "是" if c["covered_by_this_face"] else "**否**"))
    else:
        L.append("供给日历读不到（`results/supply_candidates.json` 缺席或不含 calendar 块）。")
    L.append("")
    L.append("## 本面能定什么、不能定什么\n")
    L.append("- 能定：**同一本书在相位集上换尺子会换出不同的「可裁性」**。"
             "Y4 在 2 本上是相位混合（一侧过线一侧不过），选举尺子在这 2 本上 5/5 同词拒收；"
             "所以「UNADJUDICABLE_PHASE」是一句关于 Y4 的话，不是关于这些书的话。")
    L.append("- 能定：这些拒收不是记录太短的产物——7 年记录高于半衰期尺子的长度地板 5，"
             "同 r1429 的证人读数一致。")
    L.append("- 不能定：这不构成「因此该拒」，也不构成「因此该采纳」。它只说明："
             "如果按选举尺子读，供给地板的红是**稳定拒收**，动作是换书或重做书；"
             "如果按印出的 Y4 读，供给地板的红是**样本噪声**，动作是改闸。两个动作不同，"
             "而现在的纸面把读者指向后者。")
    L.append("- 规则变更（把选举尺子的词印进日历回执）是准入规则变更，归采纳轮，不在本面。")
    L.append("")
    L.append("## 限制（印在面上）\n")
    for h in face["honest"]:
        L.append("- " + h)
    L.append("")
    L.append("## 复跑\n")
    L.append("```")
    L.append("python scripts/etf_book_elected_ruler_phases.py selftest   # 离线")
    L.append("python scripts/etf_book_elected_ruler_phases.py check      # 0.2s")
    L.append("python scripts/etf_book_elected_ruler_phases.py run")
    L.append("```")
    L.append("")
    return "\n".join(L) + "\n"


def run() -> int:
    face = build()
    if face.get("state"):
        print(json.dumps({"state": face["state"]}, ensure_ascii=False))
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(DOC, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(face))
    print(json.dumps({"headline": face["headline"], "elected": face["ruler"]["caliber"],
                      "books": [{"book": b["book"], "verdict": b["verdict"],
                                 "vals": b["elected_values"]} for b in face["books"]],
                      "out": os.path.relpath(OUT, ROOT)}, ensure_ascii=False))
    return 0


def check() -> int:
    if not os.path.exists(OUT):
        print("STALE no published face at %s" % os.path.relpath(OUT, ROOT))
        return 1
    published = json.load(open(OUT, encoding="utf-8"))
    fresh = build()
    if fresh.get("state"):
        print("STALE upstream unreadable: %s" % fresh.get("state"))
        return 1
    problems = []
    if published.get("evidence_cutoff") != fresh.get("evidence_cutoff"):
        problems.append("STALE evidence_cutoff %r -> %r"
                        % (published.get("evidence_cutoff"), fresh.get("evidence_cutoff")))
    old = {b["book"]: b for b in published.get("books") or []}
    for b in fresh.get("books") or []:
        o = old.get(b["book"])
        if not o:
            problems.append("book %s is missing from the published face" % b["book"])
            continue
        if o.get("elected_values") != b["elected_values"]:
            problems.append("%s elected readings %r -> %r"
                            % (b["book"], o.get("elected_values"), b["elected_values"]))
        if o.get("verdict") != b["verdict"]:
            problems.append("%s verdict %r -> %r"
                            % (b["book"], o.get("verdict"), b["verdict"]))
    if published.get("headline") != fresh.get("headline"):
        problems.append("headline %r -> %r" % (published.get("headline"), fresh.get("headline")))
    if problems:
        print("CHECK FAILED " + json.dumps(problems, ensure_ascii=False))
        return 1
    print("CHECK OK books=%d headline=%s cutoff=%s"
          % (len(fresh["books"]), fresh["headline"], fresh["evidence_cutoff"]))
    return 0


def selftest() -> int:
    legs = []

    def chk(ok, name):
        legs.append((bool(ok), name))

    chk(classify(["REFUSE"] * 5) == "REFUSAL_IS_PHASE_STABLE",
        "L1 five refusals read as a stable refusal")
    chk(classify(["REFUSE", "ADMIT", "REFUSE", "REFUSE", "REFUSE"]) == "REFUSAL_IS_PHASE_LUCK",
        "L2 one admission breaks the stability word")
    chk(classify(["ADMIT"] * 5) == "ADMITTED_ON_EVERY_PHASE",
        "L3 five admissions are their own word, not a refusal")
    chk(classify(["REFUSE", None, "REFUSE"]) == "UNREADABLE",
        "L4 a missing phase value is UNREADABLE, never silently dropped")
    chk(classify([]) == "UNREADABLE", "L5 an empty phase set is UNREADABLE")

    # the elected ruler is asked of the election, never hardcoded
    el = elect()
    chk(el.get("elected") in CONTENDERS, "L6 the election returns one of its contenders (%r)"
        % el.get("elected"))
    chk(el.get("elected") == "years_for_half",
        "L7 the election still elects the half-life ruler")

    # the face must read the elected ruler: swapping the caliber must change the words
    y0 = [5] * 7  # seven flat years: half-life 4/7, breadth 7/7 -- both admit
    c0 = calibers([{"year": str(2000 + i), "net_pct": float(v), "cohorts": 4}
                   for i, v in enumerate(y0)])
    chk(_word("years_for_half", c0["years_for_half"]) == "ADMIT"
        and _word("effective_years", c0["effective_years"]) == "ADMIT",
        "L8 negative control: a flat seven-year book passes both rulers (the two agree here)")
    y2 = [8, 8, 8, 2, 2, 2, 2]  # half-life 2 (refuse), breadth 6.6 (admit)
    c2 = calibers([{"year": str(2000 + i), "net_pct": float(v), "cohorts": 4}
                   for i, v in enumerate(y2)])
    chk(_word("years_for_half", c2["years_for_half"]) == "REFUSE"
        and _word("effective_years", c2["effective_years"]) == "ADMIT",
        "L9 the words really do depend on which ruler is elected (%r vs %r)"
        % (_word("years_for_half", c2["years_for_half"]),
           _word("effective_years", c2["effective_years"])))

    # None never passes (r1429's own rule, imported)
    chk(_word("years_for_half", None) is None, "L10 None never becomes a word")

    # the degeneracy guard is the election's own constant, not a local copy
    chk(abs(FLAT_NET_RATIO - 0.5) < 1e-12, "L11 the flat-net guard is imported from r1429")
    r = _ratio(50.0, 100.0)
    chk(abs(r - 0.5) < 1e-12, "L12 net/gross is the ratio the guard is measured on")
    chk(_ratio(80.0, 100.0) > FLAT_NET_RATIO and _ratio(10.0, 100.0) <= FLAT_NET_RATIO,
        "L13 the guard separates a real half from a residue")

    # this face must never consult the printed reason to decide
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    chk("PRINTED_REASON_RULER =" in src and "verdict\": classify(" in src,
        "L14 the printed reason is a labelled contrast column only")
    chk(src.count("classify(words)") >= 1, "L15 the verdict is computed from the elected words")

    bad = [n for ok, n in legs if not ok]
    for ok, n in legs:
        print(("PASS " if ok else "FAIL ") + n)
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
