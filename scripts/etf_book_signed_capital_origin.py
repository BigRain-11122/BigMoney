#!/usr/bin/env python3
"""etf_book_signed_capital_origin.py — the signed ¥ gets a census, not a second opinion.

Why this file exists (r2832's own next milestone)
-------------------------------------------------
The witness face (r2825/r2826/r2832) asks one question of every money field: *how many
independent voices compute this number?*  That question is exactly right for a derived
quantity.  For `signed_capital_cny` it is the wrong question, and asking it can never be
answered: the signed capital is not computed anywhere, it is **declared**.  Today the same
¥1,000,000 is typed twice by hand in every signed ticket card and seven more times as a
module literal:

    CAPITAL_CNY = 1_000_000.0        (7 modules under scripts/ and Tools/)
    card["capital_cny"]              (every TICKET-*-card.json)
    card["card_capital_cny"]         (the same file, a second spot)
    card["config"]["capital_cny"]    (the same file, a third spot)

So "give it a second independent ruler" would only ever produce another reprint of the same
literal -- a green light made of one voice copied twice (r2826's complaint, one level down).
What can genuinely go wrong with a declared constant is different in kind: **the declaration
can split**.  One module says 1,000,000 while another says 500,000, or a card's own three
spots disagree, and the wallet the CEO signs silently becomes ambiguous -- with every
downstream face still agreeing with itself.

This face is that census.  It answers:

  * is there one origin, and what does the newest signed ticket declare?
  * do the card's three spots agree with each other?
  * do the module literals all parse to the same number?
  * does every published face print that number?

Independence here means something honest: the reading comes from **source text** (the
declarations) and **published faces** (the prints), and those two can only agree if nobody
edited one without the other.  That is a different vantage from the witness's, not a copy
of it.

Independence rules (same law as r2827/r2829):
  * standard library only -- no pandas, no `scripts/` imports;
  * the witness face is excluded on purpose: it echoes other faces' rows, so counting it
    would be counting the same voice twice.

FROZEN JUDGEMENT (written before the reading that follows):
  SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS   one origin, card spots agree, every literal parses
                                         to it, every printing face prints it          (rc0)
  SIGNED_CAPITAL_NO_ORIGIN               no signed ticket card on disk -- refuses rather
                                         than inventing a wallet                        (rc2)
  SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT   the origin card's own spots disagree             (rc3)
  SIGNED_CAPITAL_LITERAL_SPLIT           two module literals declare different wallets   (rc3)
  SIGNED_CAPITAL_FACE_DISAGREES          a published face prints a wallet the ticket does
                                         not declare                                   (rc3)
  SIGNED_CAPITAL_NO_REPRINTS             nothing prints it any more: the chain lost its
                                         printers, which is a regression                (rc3)

Exit codes (run/check):
  0  one origin, no split
  2  no origin (nothing to judge), or STALE -- the face was priced on another day / its
     inputs changed content since it was written (the text carries "stale" because run_leg
     only pays for that word or a missing face)
  3  a split, or the published face cannot re-derive itself (never adopt such a face)

Caliber
  * origin = the newest `results/etf_book_order/TICKET-*-card.json` by filename (the ticket
    date is in the name, so this is ordering by the signed day, not by mtime);
  * a module literal is a line that assigns `CAPITAL_CNY` a bare number -- computed values,
    CLI defaults and derived keys are not declarations and are ignored;
  * only top-level and `book.<field>` prints count as a face printing the wallet; nested
    row-level echoes belong to whoever owns those rows;
  * tolerance is half a yuan (r2697: half a yuan is the same wallet, whole-yuan publishing
    should not read as drift).
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULT = os.path.join(ROOT, "results", "etf_book_signed_capital_origin.json")
RESEARCH = os.path.join(ROOT, "research", "ETF_BOOK_SIGNED_CAPITAL_ORIGIN.md")
TICKET_DIR = os.path.join(ROOT, "results", "etf_book_order")
FACE_DIR = os.path.join(ROOT, "results")
SCAN_DIRS = ("scripts", "Tools")
SELF_FACE = "etf_book_signed_capital_origin.json"
SELF_SCRIPT = "etf_book_signed_capital_origin.py"
# The witness echoes other faces' rows; including it would count one voice twice (r2826).
DERIVED_FACES = {"etf_book_money_face_witness.json"}
FIELD = "signed_capital_cny"
EPS_CNY = 0.5

LITERAL_RE = re.compile(
    r"^[ \t]*CAPITAL_CNY[ \t]*=[ \t]*([0-9][0-9_]*(?:\.[0-9]*)?)[ \t]*(?:#.*)?$", re.M)
TICKET_RE = re.compile(r"^TICKET-(\d{4}-\d{2}-\d{2})-card\.json$")


# ---------------------------------------------------------------- readings
def scan_literals(root=ROOT):
    """Every module-level `CAPITAL_CNY = <number>` under scripts/ and Tools/."""
    out = []
    for sub in SCAN_DIRS:
        for path in sorted(glob.glob(os.path.join(root, sub, "*.py"))):
            name = os.path.basename(path)
            if name == SELF_SCRIPT:
                continue
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for m in LITERAL_RE.finditer(text):
                out.append({"module": "%s/%s" % (sub, name),
                            "value": float(m.group(1).replace("_", ""))})
    return out


def latest_ticket(root=ROOT):
    """Newest signed ticket card, ordered by the day in its filename."""
    best = None
    for path in glob.glob(os.path.join(root, "results", "etf_book_order", "TICKET-*-card.json")):
        name = os.path.basename(path)
        if not TICKET_RE.match(name):
            continue
        if best is None or name > os.path.basename(best):
            best = path
    if best is None:
        return None, None
    try:
        with open(best, encoding="utf-8") as fh:
            return best, json.load(fh)
    except (OSError, ValueError):
        return None, None


def card_arms(card):
    """The spots inside one ticket card that each restate the wallet."""
    arms = []
    if not isinstance(card, dict):
        return arms
    if "capital_cny" in card:
        arms.append(("capital_cny", card.get("capital_cny")))
    if "card_capital_cny" in card:
        arms.append(("card_capital_cny", card.get("card_capital_cny")))
    cfg = card.get("config")
    if isinstance(cfg, dict) and "capital_cny" in cfg:
        arms.append(("config.capital_cny", cfg.get("capital_cny")))
    return arms


def _walk_prints(node, path, out):
    if isinstance(node, dict):
        for k, v in node.items():
            here = k if not path else "%s.%s" % (path, k)
            if k == FIELD and not isinstance(v, (dict, list)):
                out.append((here, v))
            elif k in ("book",) and isinstance(v, dict):
                _walk_prints(v, here, out)
    return out


def scan_faces(root=ROOT):
    """Every published etf_book face that prints the wallet at top level or under `book.`."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, "results", "etf_book_*.json"))):
        name = os.path.basename(path)
        if name in (SELF_FACE,) or name in DERIVED_FACES:
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        for jpath, value in _walk_prints(data, "", []):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            out.append({"face": "results/" + name, "path": jpath, "value": float(value)})
    return out


def verdict_of(origin, arms, literals, faces):
    if origin is None:
        return "SIGNED_CAPITAL_NO_ORIGIN"
    if not arms:
        return "SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT"
    if any(abs(float(v) - origin) > EPS_CNY for _n, v in arms if v is not None):
        return "SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT"
    if len(arms) != sum(1 for _n, v in arms if v is not None):
        return "SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT"
    values = {round(float(l["value"]), 6) for l in literals}
    if any(abs(v - origin) > EPS_CNY for v in values):
        return "SIGNED_CAPITAL_LITERAL_SPLIT"
    if any(abs(f["value"] - origin) > EPS_CNY for f in faces):
        return "SIGNED_CAPITAL_FACE_DISAGREES"
    if not faces:
        return "SIGNED_CAPITAL_NO_REPRINTS"
    return "SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS"


def build(root=ROOT):
    ticket_path, card = latest_ticket(root)
    origin = None
    bar = None
    if isinstance(card, dict):
        origin = card.get("capital_cny")
        origin = float(origin) if isinstance(origin, (int, float)) else None
        bar = card.get("asof_bar")
    arms = card_arms(card) if card else []
    literals = scan_literals(root)
    faces = scan_faces(root)
    distinct = sorted({round(float(l["value"]), 6) for l in literals})
    disagreeing = [f for f in faces if origin is not None
                   and abs(f["value"] - origin) > EPS_CNY]
    verdict = verdict_of(origin, arms, literals, faces)
    return {
        "face": "results/" + SELF_FACE,
        "script": "scripts/" + SELF_SCRIPT,
        "evidence_cutoff": bar,
        "question": "CEO 签字的那笔本金，是不是全世界只有一处在声明、其余都是忠实复述？",
        "criterion": (
            "本金不是算出来的，是声明的。所以它的独立性在**声明处**计量，不在计算处："
            "一张票卡里的每一个位置、每一处模块字面量、每一张印它的面，必须都是同一个数。"
            "对它要求「两条独立算法给出同一答案」是范畴错误——那只会得到同一个字面量被抄两遍。"),
        "why_sole_is_not_a_defect": (
            "见证面把 signed_capital_cny 的三行标成 SOLE（同一 bar 上只有一个印者）。"
            "对派生量那是缺陷；对声明量那不是——它的独立性由本面在源码与票卡层计量。"),
        "origin": {"path": os.path.relpath(ticket_path, root).replace("\\", "/")
                   if ticket_path else None,
                   "bar": bar, "value": origin},
        "card_arms": [{"arm": n, "value": (float(v) if isinstance(v, (int, float)) else v)}
                      for n, v in arms],
        "n_card_arms": len(arms),
        "literals": {"n_declarations": len(literals),
                     "distinct_values": distinct,
                     "modules": sorted({l["module"] for l in literals})},
        "faces": {"n_printers": len(faces),
                  "n_agreeing": len(faces) - len(disagreeing),
                  "disagreeing": disagreeing,
                  "rows": faces},
        "n_independent_declaration_sites": len(literals) + len(arms),
        "verdict": verdict,
    }


def zh_page(o):
    L = []
    L.append("# 签发本金：一份声明，多处复述（r2833）")
    L.append("")
    L.append("**问题**：%s" % o["question"])
    L.append("")
    o_ = o["origin"]
    val = o_.get("value")
    L.append("**答案**：`%s` — %s" % (o["verdict"],
             ("本金 **%s 元**，票卡 %s（%s）" % (format(val, ",.0f"),
                                                os.path.basename(o_.get("path") or "—"),
                                                o_.get("bar")))
             if val is not None else "盘上没有签发票卡，拒绝编造本金"))
    L.append("")
    L.append("## 三个臂")
    L.append("")
    L.append("| 臂 | 读数 |")
    L.append("|---|---|")
    arms = o["card_arms"]
    L.append("| 票卡自身 %d 处 | %s |" % (len(arms), " / ".join(
        "%s=%s" % (a["arm"], format(float(a["value"]), ",.0f")
                   if isinstance(a["value"], (int, float)) else a["value"]) for a in arms) or "—"))
    lit = o["literals"]
    L.append("| 模块字面量 %d 处 | %s |" % (lit["n_declarations"],
             "、".join(format(v, ",.0f") for v in lit["distinct_values"]) or "—"))
    f = o["faces"]
    L.append("| 印它的面 %d 张 | %d 张一致、%d 张不一致 |"
             % (f["n_printers"], f["n_agreeing"], len(f["disagreeing"])))
    L.append("")
    L.append("## 为什么「单嘴」对本金不是缺陷")
    L.append("")
    L.append(o["why_sole_is_not_a_defect"])
    L.append("")
    L.append("本面在**声明层**数出 **%d 个独立声明点**（票卡 %d + 模块 %d）；"
             "这些点若彼此一致，本金就只有一个值。"
             % (o["n_independent_declaration_sites"], len(arms), lit["n_declarations"]))
    L.append("")
    L.append("真正的风险不是「少一个算法」，是**声明劈叉**：某一处被改成别的数，"
             "其余各面仍各自自洽，而 CEO 签字所依的钱包悄悄变了。本面就是为这个风险存在的。")
    L.append("")
    L.append("## 判据（先写判词，后看读数）")
    L.append("")
    L.append("```")
    L.append(o["criterion"])
    L.append("```")
    L.append("")
    if f["disagreeing"]:
        L.append("## 不一致的印者")
        L.append("")
        for d in f["disagreeing"]:
            L.append("- `%s` → `%s` = %s" % (d["face"], d["path"], d["value"]))
        L.append("")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- run
def run():
    o = build()
    os.makedirs(os.path.dirname(RESULT), exist_ok=True)
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(RESEARCH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(zh_page(o))
    print("%s origin=%s arms=%d literals=%d faces=%d disagreers=%d"
          % (o["verdict"],
             format(o["origin"]["value"], ",.0f") if o["origin"]["value"] is not None else None,
             o["n_card_arms"], o["literals"]["n_declarations"], o["faces"]["n_printers"],
             len(o["faces"]["disagreeing"])), flush=True)
    print("saved", os.path.relpath(RESULT, ROOT), os.path.relpath(RESEARCH, ROOT), flush=True)
    if o["verdict"] == "SIGNED_CAPITAL_NO_ORIGIN":
        return 2
    if o["verdict"] != "SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS":
        return 3
    return 0


# ---------------------------------------------------------------- check
def check():
    if not os.path.exists(RESULT):
        print("FATAL no face at %s" % os.path.relpath(RESULT, ROOT), flush=True)
        return 2
    try:
        with open(RESULT, encoding="utf-8") as fh:
            pub = json.load(fh)
    except (OSError, ValueError) as exc:
        print("FATAL unreadable face: %s" % exc, flush=True)
        return 2

    now = build()
    # r2522: the cutoff moving is not a disagreement -- the inputs changed day, so every row
    # below is expected to differ.  Same cutoff with different numbers is the real failure.
    if str(now.get("evidence_cutoff")) != str(pub.get("evidence_cutoff")):
        print("STALE: face priced on %s, ticket now at %s"
              % (pub.get("evidence_cutoff"), now.get("evidence_cutoff")), flush=True)
        return 2

    if now["verdict"] != pub.get("verdict"):
        print("CHECK FAILED: published verdict=%r re-derived=%r"
              % (pub.get("verdict"), now["verdict"]), flush=True)
        return 3

    po = (pub.get("origin") or {}).get("value")
    no = (now.get("origin") or {}).get("value")
    if (po is None) != (no is None) or (po is not None and abs(float(po) - float(no)) > EPS_CNY):
        print("CHECK FAILED: origin published %s re-derived %s" % (po, no), flush=True)
        return 3

    pl = (pub.get("literals") or {})
    nl = now["literals"]
    if pl.get("n_declarations") != nl["n_declarations"] \
            or [round(float(v), 6) for v in (pl.get("distinct_values") or [])] \
            != [round(float(v), 6) for v in nl["distinct_values"]]:
        print("CHECK FAILED: declarations published %s/%s re-derived %s/%s"
              % (pl.get("n_declarations"), pl.get("distinct_values"),
                 nl["n_declarations"], nl["distinct_values"]), flush=True)
        return 3

    pf = (pub.get("faces") or {})
    nf = now["faces"]
    if pf.get("n_printers") != nf["n_printers"]:
        print("CHECK FAILED: printers published %s re-derived %s"
              % (pf.get("n_printers"), nf["n_printers"]), flush=True)
        return 3

    if now["verdict"] != "SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS":
        print("CHECK FAILED: %s (origin %s) — refuse to adopt a split wallet"
              % (now["verdict"], no), flush=True)
        return 3

    print("CHECK OK: signed capital %s 元, one origin (%s), %d declaration sites, "
          "%d printing faces, 0 disagreers, bar %s"
          % (format(no, ",.0f"), os.path.basename((now["origin"] or {}).get("path") or "—"),
             now["n_independent_declaration_sites"], nf["n_printers"],
             now.get("evidence_cutoff")), flush=True)
    return 0


# ---------------------------------------------------------------- selftest
def _lit(mod, v):
    return {"module": mod, "value": float(v)}


def _face(name, path, v):
    return {"face": "results/" + name, "path": path, "value": float(v)}


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # L1 the literal reader keeps the digits (1_000_000.0 is one million, not 1)
    m = LITERAL_RE.search("CAPITAL_CNY = 1_000_000.0\n")
    leg("L1 字面量读数", m is not None and float(m.group(1).replace("_", "")) == 1_000_000.0)

    # L2 a commented assignment still parses
    m2 = LITERAL_RE.search("    CAPITAL_CNY = 500_000  # half the wallet\n")
    leg("L2 行尾注释不挡", m2 is not None and float(m2.group(1).replace("_", "")) == 500_000.0)

    # L3 a computed assignment is not a declaration
    leg("L3 非字面量不算声明", LITERAL_RE.search("CAPITAL_CNY = NAV * 2\n") is None)

    good_arms = [("capital_cny", 1_000_000.0), ("card_capital_cny", 1_000_000.0),
                 ("config.capital_cny", 1_000_000.0)]
    lits = [_lit("scripts/a.py", 1_000_000.0), _lit("scripts/b.py", 1_000_000.0)]
    faces = [_face("etf_book_x.json", "signed_capital_cny", 1_000_000.0)]

    # L4 the green word exists and is reachable
    leg("L4 绿词可达",
        verdict_of(1_000_000.0, good_arms, lits, faces) == "SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS")

    # L5 no ticket is a refusal, not a zero wallet
    leg("L5 无源头拒发", verdict_of(None, [], [], []) == "SIGNED_CAPITAL_NO_ORIGIN")

    # L6 the card disagreeing with itself is its own verdict
    bad_arms = [("capital_cny", 1_000_000.0), ("card_capital_cny", 500_000.0)]
    leg("L6 票卡内部劈叉",
        verdict_of(1_000_000.0, bad_arms, lits, faces) == "SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT")

    # L7 a missing arm is a split, not a pass (absence is not agreement)
    leg("L7 缺一处也算劈叉",
        verdict_of(1_000_000.0, [("capital_cny", 1_000_000.0), ("config.capital_cny", None)],
                   lits, faces) == "SIGNED_CAPITAL_CARD_INTERNALLY_SPLIT")

    # L8 the real bug this face exists for: one module declares a different wallet
    split_lits = lits + [_lit("scripts/c.py", 500_000.0)]
    leg("L8 字面量劈叉红灯可达",
        verdict_of(1_000_000.0, good_arms, split_lits, faces) == "SIGNED_CAPITAL_LITERAL_SPLIT")

    # L9 a face printing another wallet is caught
    leg("L9 印者不一致红灯可达",
        verdict_of(1_000_000.0, good_arms, lits,
                   [_face("etf_book_y.json", "signed_capital_cny", 2_000_000.0)])
        == "SIGNED_CAPITAL_FACE_DISAGREES")

    # L10 losing every printer is a regression, not a pass
    leg("L10 无印者算回归",
        verdict_of(1_000_000.0, good_arms, lits, []) == "SIGNED_CAPITAL_NO_REPRINTS")

    # L11 half a yuan is the same wallet (r2697)
    leg("L11 半个元同钱包",
        verdict_of(1_000_000.0, good_arms, lits,
                   [_face("etf_book_z.json", "signed_capital_cny", 1_000_000.4)])
        == "SIGNED_CAPITAL_ONE_ORIGIN_N_REPRINTS")

    # L12 the page states the answer, the count and the money itself (a page that prints the
    # verdict but not the number cannot be read by the person who signed it)
    o = build()
    page = zh_page(o)
    leg("L12 页含判词、声明点数与本金",
        o["verdict"] in page and "独立声明点" in page
        and format(o["origin"]["value"], ",.0f") in page)

    # L13 build() on this repo reads at least one of each (a face that read nothing would
    # still print a green word -- that is the failure this leg pins)
    leg("L13 真仓至少各一读数",
        o["origin"]["value"] is not None and o["n_card_arms"] >= 1
        and o["literals"]["n_declarations"] >= 1 and o["faces"]["n_printers"] >= 1)

    # L14 the witness face must NOT be counted as a printer (it echoes other faces)
    leg("L14 见证面不计入印者",
        all(DERIVED_FACES.isdisjoint({os.path.basename(f["face"])}) for f in o["faces"]["rows"]))

    ok = sum(1 for _n, c in legs if c)
    for n, c in legs:
        print("  [%s] %s" % ("PASS" if c else "FAIL", n), flush=True)
    print("SELFTEST %d/%d %s" % (ok, len(legs), "PASS" if ok == len(legs) else "FAIL"),
          flush=True)
    return 0 if ok == len(legs) else 1


# ---------------------------------------------------------------- entry
def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").strip().lower()
    if cmd not in ("run", "check", "selftest"):
        print("usage: %s [run|check|selftest]" % os.path.basename(argv[0]), flush=True)
        return 2
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
