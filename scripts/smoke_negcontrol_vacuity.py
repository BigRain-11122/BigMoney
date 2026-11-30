#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""smoke_negcontrol_vacuity -- two negative controls in the suite answer [] and still read as "nothing wrong".

WHY THIS FILE EXISTS
--------------------
The 2026-11-30T06:33 suite run left six red, two of them the answer-book controls:

    product: the answer-book predicate speaks when a blocker moves        negative control: []
    product: the answer-book predicate speaks when a price is dropped    negative control: []

Both call `ceo_page_answer_book_problems(face_override=...)` and assert the returned
problem list is non-empty.  It comes back empty for two *different* reasons, neither of
which is "the predicate is broken":

  (A) THE PAIR IS OUT OF GENERATION.  The predicate documents a short-circuit: when the
      page's `answer_book.generated` differs from the book's own `generated`, the only
      thing still verifiable is that the section stamps the generation it quoted -- so it
      returns right there.  The book is rebuilt at the tail of the chain, after the page,
      so in a live tree the page is a trip behind most of the time and the harness never
      reaches the check it meant to exercise.  Measured today: page quotes
      2026-11-30T03:27:24+08:00, book is 2026-11-30T06:22:29+08:00.

  (B) THE CARD IS NO LONGER LIVE.  The control overrides `to_order` only, keeping the
      book's `rows`; the loop skips any card with no `disposition == "CANDIDATE"` row
      (`if not live: continue`).  A control anchored to a live face's current verdict rots
      the moment the face re-adjudicates -- and it rots *silently*, because the assertion
      is "len(...) >= 1".  This does NOT bite today (measured: basis_timing_size 1 row /
      1 candidate, census_commodity 14 rows / 2 candidates), so the face measures the rot
      path instead of asserting it: the same control is re-run with the rows replaced by
      an empty list, and the question asked is whether the sentence it wants still
      appears.  It must not -- and the probe prints whatever else leaked out, because a
      control satisfied by a problem about *the orderable count* is exactly the weakness
      this face is about (the suite's first control asserts only "len >= 1").

WHAT IT MEASURES
----------------
  1. runs the two published controls, verbatim as the suite passes them;
  2. names the cause for each silence from the two published files (stamp mismatch,
     live-row count) instead of guessing;
  3. runs the corrected controls -- same sentences, plus the book generation the page
     actually quotes and an explicit CANDIDATE row for the card under test -- and asks
     for the *specific* sentence that control is supposed to provoke;
  4. prints the patch the owner of smoke_test.py can apply in one step (this face is a
     measurement, not an edit: smoke_test.py is another host's working face this round).

2026-11-30 r2315: THE PATCH WAS APPLIED.  Both controls now pass the generation the page
stamped plus their own CANDIDATE row, and assert the sentence they mean instead of
"len >= 1".  This face therefore reads the suite's own call shape (fix_fingerprint) and
runs the published controls that way: a control that carries the fix and still speaks is
PUBLISHED_CONTROLS_SPEAK, and if the fix is ever removed the face goes back to
VACUOUS_AND_FIX_SPEAKS -- so the regression is red here, not silently green.

verdicts
  VACUOUS_AND_FIX_SPEAKS   both published controls silent, both corrected ones speak
  PUBLISHED_CONTROLS_SPEAK both already speak -- nothing to fix, keep the suite as is
  FIX_ALSO_SILENT          a corrected control is silent too: the defect is deeper
  CHECK_FAILED             a corrected control spoke for a different reason than asked
  UNREADABLE               a face this needs is missing (never treated as zero)

exit 0 = measured          exit 3 = STALE (suite no longer carries these controls)
exit 4 = CHECK FAILED      exit 2 = mechanism (cannot import the predicate)

usage
  python scripts/smoke_negcontrol_vacuity.py            # measure + write face
  python scripts/smoke_negcontrol_vacuity.py check      # rc0/3/4, no write
  python scripts/smoke_negcontrol_vacuity.py selftest    # offline, no repo faces
"""
from __future__ import print_function

import datetime
import importlib.util
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join("results", "smoke_negcontrol_vacuity.json")
SUITE = "smoke_test.py"
BOOK = os.path.join("results", "bench_verdict_book.json")
PAGE_MD = os.path.join("docs", "live_usage", "LIVE-latest.md")
PAGE_JSON = os.path.join("docs", "live_usage", "LIVE-latest.json")

# The two controls exactly as smoke_test.py passes them today.  Each carries the
# sentence it must provoke: ">= 1 problem" is not an assertion, it is a coin flip on
# whatever the page happens to print (r2312-c2).
PUBLISHED = [
    {
        "card": "basis_timing_size",
        "what": "可下单条件",
        "text": "成本按声明的 bp 计。今天卡在：券商专线没通",
        # must survive verbatim in smoke_test.py, else this face is STALE (r1311)
        "fingerprint": "今天卡在：券商专线没通",
        # r2315: the patch this face prescribed has been applied.  A control is only
        # "published as written" when the suite passes its own CANDIDATE row (the shape
        # that keeps it reachable); the fingerprint below is what that looks like in the
        # suite text, so this face keeps measuring the live call, not a stale copy of it.
        "fix_fingerprint": '"rows": [{"id": "basis_timing_size", "disposition": "CANDIDATE"}]',
        "expect": ("does not say", "券商专线没通"),
        "leg_name": "product: the answer-book predicate speaks when a blocker moves",
    },
    {
        "card": "census_commodity",
        "what": "脸级判词",
        "text": ("这张卡自己的证据面判 **CENSUS_LEANS_POSITIVE**。"
                 "复验的价：要 5 年数据才拉进目标分辨率→在计划窗内，值得一次复验"),
        "fingerprint": "复验的价：要 5 年数据才拉进目标分辨率",
        "fix_fingerprint": '"id": "census_commodity", "disposition": "CANDIDATE"',
        "expect": ("drops its price", "值得一次复验"),
        "leg_name": "product: the answer-book predicate speaks when a price is dropped from the page",
    },
]

BASE_MONEY = 1_000_000.0  # the reference account every card is priced against


def _p(root, path):
    return path if os.path.isabs(path) else os.path.join(root, path)


def read_json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_predicate(root):
    path = os.path.join(root, SUITE)
    spec = importlib.util.spec_from_file_location("smoke_test_under_probe", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ceo_page_answer_book_problems


def speaks(problems, expect):
    """Did the predicate answer with the sentence this control asked for?

    Both halves are required: the sentence's own words AND the object it names.  A control
    that only checks "something was said" would call a different defect a pass (r2312-c2).
    """
    for p in problems or []:
        text = str(p)
        if all(word in text for word in expect):
            return True
    return False


def suite_still_carries(fingerprint, suite_text):
    return fingerprint in suite_text


def control_run(pred, card, what, text, extra):
    """Call the live predicate with the control's override plus whatever makes it reachable."""
    override = {"to_order": {card: [{"what": what, "text": text}]}}
    override.update(extra or {})
    try:
        return list(pred(face_override=override) or []), None
    except Exception as exc:  # the predicate is another script's face; never crash the probe
        return [], repr(exc)[:200]


def compute(root=None):
    root = root or ROOT
    for path, name in ((_p(root, BOOK), "results/bench_verdict_book.json"),
                       (_p(root, PAGE_JSON), "docs/live_usage/LIVE-latest.json"),
                       (_p(root, PAGE_MD), "docs/live_usage/LIVE-latest.md")):
        if not os.path.exists(path):
            return {"verdict": "UNREADABLE", "missing": name}
    book = read_json(_p(root, BOOK))
    page = read_json(_p(root, PAGE_JSON))
    with io.open(_p(root, PAGE_MD), encoding="utf-8") as fh:
        md = fh.read()
    with io.open(os.path.join(root, SUITE), encoding="utf-8") as fh:
        suite_text = fh.read()

    pred = load_predicate(root)
    ab = page.get("answer_book") or {}
    page_gen = ab.get("generated")
    book_gen = book.get("generated")
    rows = book.get("rows") or []

    rows_out = []
    for ctl in PUBLISHED:
        card = ctl["card"]
        carried = suite_still_carries(ctl["fingerprint"], suite_text)
        # r2315: if the suite already passes the generation + its own CANDIDATE row, that
        # IS the published shape -- run it that way, or this face keeps charging the old
        # defect against a fixed suite (and would call a working control vacuous forever).
        carried_fix = suite_still_carries(ctl.get("fix_fingerprint") or "", suite_text)
        published, pub_exc = control_run(
            pred, card, ctl["what"], ctl["text"],
            {"generated": page_gen or book_gen,
             "rows": [{"id": card, "disposition": "CANDIDATE"}]} if carried_fix else None)
        live_n = sum(1 for r in rows if r.get("id") == card and r.get("disposition") == "CANDIDATE")
        total_n = sum(1 for r in rows if r.get("id") == card)
        cause = []
        # r2315: a cause for a silence that did not happen reads as a second verdict on
        # the same line -- only name why the control was quiet when it was quiet.
        if not published:
            if page_gen and book_gen and page_gen != book_gen:
                cause.append("generation short-circuit: page quotes %s, book is %s"
                             % (page_gen, book_gen))
            if live_n == 0:
                cause.append("no CANDIDATE row for %s in the book (%d rows, all other dispositions)"
                             % (card, total_n))
        fixed, fix_exc = control_run(
            pred, card, ctl["what"], ctl["text"],
            {"generated": page_gen or book_gen,
             "rows": [{"id": card, "disposition": "CANDIDATE"}]})
        # (B) demonstrated, not asserted: with no CANDIDATE row the same control is silent
        # even when the generation matches, so the skip path is real and the published
        # control's silence could become B's kind of silence at any re-adjudication.
        rot, rot_exc = control_run(pred, card, ctl["what"], ctl["text"],
                                   {"generated": page_gen or book_gen, "rows": []})
        rows_out.append({
            "card": card,
            "leg": ctl["leg_name"],
            "suite_still_carries": carried,
            "suite_carries_fix": carried_fix,
            "published_problems": published,
            "published_silent": not published,
            "published_exception": pub_exc,
            "silence_cause": cause,
            "book_rows_for_card": total_n,
            "book_candidate_rows_for_card": live_n,
            "silent_without_candidate_rows": not rot,
            "expected_sentence_survives_without_candidate_rows": speaks(rot, ctl["expect"]),
            "rot_probe_problems": rot,
            "rot_probe_exception": rot_exc,
            "corrected_problems": fixed,
            "corrected_speaks": speaks(fixed, ctl["expect"]),
            "corrected_exception": fix_exc,
            "expected_sentence": list(ctl["expect"]),
        })

    silent = [r for r in rows_out if r["published_silent"]]
    if not all(r["suite_still_carries"] for r in rows_out):
        verdict = "STALE"
    elif not silent:
        verdict = "PUBLISHED_CONTROLS_SPEAK"
    elif any(not r["corrected_speaks"] for r in silent):
        deeper = [r for r in silent if not r["corrected_speaks"]]
        verdict = "CHECK_FAILED" if all(r["corrected_problems"] for r in deeper) else "FIX_ALSO_SILENT"
    else:
        verdict = "VACUOUS_AND_FIX_SPEAKS"

    return {
        "verdict": verdict,
        "evidence_cutoff": str(book.get("generated") or "")[:10],
        "page_generation": page_gen,
        "book_generation": book_gen,
        "generation_mismatch": bool(page_gen and book_gen and page_gen != book_gen),
        "page_prints_its_own_stamp": bool(page_gen and page_gen in md),
        "base_money": BASE_MONEY,
        "controls": rows_out,
        "patch": PATCH_TEXT,
    }


PATCH_TEXT = (
    "# in smoke_test.py, both controls gain the book generation the page actually quotes\n"
    "# plus their own CANDIDATE row, so they cannot rot with a live face's verdict:\n"
    "_pg = (json.load(open(os.path.join(PATHS.root,'docs','live_usage','LIVE-latest.json'),\n"
    "                      encoding='utf-8')).get('answer_book') or {}).get('generated')\n"
    "_neg105 = ceo_page_answer_book_problems(face_override={\n"
    "    'generated': _pg,\n"
    "    'rows': [{'id': 'basis_timing_size', 'disposition': 'CANDIDATE'}],\n"
    "    'to_order': {'basis_timing_size': [{'what': '可下单条件',\n"
    "                  'text': '成本按声明的 bp 计。今天卡在：券商专线没通'}]}})\n"
    "check('product: the answer-book predicate speaks when a blocker moves',\n"
    "      any('does not say' in p and '券商专线没通' in p for p in _neg105),\n"
    "      'negative control: %r' % (_neg105,))\n"
)


def write_face(doc, root=None):
    root = root or ROOT
    path = os.path.join(root, FACE)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return path


def rc_for(verdict):
    return {"VACUOUS_AND_FIX_SPEAKS": 0, "PUBLISHED_CONTROLS_SPEAK": 0,
            "FIX_ALSO_SILENT": 4, "CHECK_FAILED": 4,
            "STALE": 3, "UNREADABLE": 3}.get(verdict, 4)


def run():
    doc = compute()
    if doc.get("verdict") == "UNREADABLE":
        print(json.dumps({"face": FACE, "verdict": "UNREADABLE",
                          "missing": doc.get("missing")}, ensure_ascii=False))
        return 3
    doc["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    write_face(doc)
    short = [{"card": c["card"], "published_silent": c["published_silent"],
              "cause": c["silence_cause"], "corrected_speaks": c["corrected_speaks"]}
             for c in doc["controls"]]
    print(json.dumps({"face": FACE, "verdict": doc["verdict"],
                      "page_generation": doc["page_generation"],
                      "book_generation": doc["book_generation"],
                      "controls": short}, ensure_ascii=False))
    return rc_for(doc["verdict"])


def check():
    """Re-derive and compare with the published face.

    Two drift answers and only two: the face is missing, or the verdict it published is no
    longer the verdict its own inputs support.  Saying STALE is what makes a chain leg pay
    for a rewrite (r1850); a check that only re-reads itself can never say it is old.
    """
    path = os.path.join(ROOT, FACE)
    if not os.path.exists(path):
        print(json.dumps({"verdict": "STALE", "why": "face missing: %s" % FACE},
                         ensure_ascii=False))
        return 3
    published = read_json(path)
    doc = compute()
    verdict = doc.get("verdict")
    if verdict == "UNREADABLE":
        print(json.dumps({"verdict": "STALE",
                          "why": "a face it needs is missing: %s" % doc.get("missing")},
                         ensure_ascii=False))
        return 3
    if delivered_verdict(published) != verdict:
        print(json.dumps({"verdict": "STALE", "why": "verdict moved since the face was written",
                          "published": delivered_verdict(published), "now": verdict},
                         ensure_ascii=False))
        return 3
    if verdict in ("FIX_ALSO_SILENT", "CHECK_FAILED"):
        print(json.dumps({"verdict": verdict,
                          "why": "the corrected control does not answer the sentence it asks for",
                          "controls": [{"card": c["card"],
                                        "corrected_problems": c["corrected_problems"]}
                                       for c in doc["controls"]]}, ensure_ascii=False))
        return 4
    silent = [c["card"] for c in doc["controls"] if c["published_silent"]]
    print(json.dumps({"verdict": verdict, "silent_published_controls": silent,
                      "page_generation": doc["page_generation"],
                      "book_generation": doc["book_generation"]}, ensure_ascii=False))
    return 0


def delivered_verdict(face):
    return face.get("verdict")


# ---------------------------------------------------------------------------
# selftest: offline, no repo faces.  Its own negative controls, per r1861: a
# guard that cannot be shown to go red is not a guard.
# ---------------------------------------------------------------------------
def selftest():
    legs = []

    def leg(name, ok, detail=""):
        legs.append({"leg": name, "pass": bool(ok), "detail": detail})

    # 1-2 the matcher: both halves required
    leg("matcher accepts the real blocker sentence",
        speaks(["section does not say '券商专线没通' is what blocks basis_timing_size"],
               ("does not say", "券商专线没通")))
    leg("matcher rejects a sentence about another object",
        not speaks(["section does not say '券商专线没通' is what blocks other_card"],
                   ("does not say", "别的卡")))
    leg("matcher rejects a problem that never names the object",
        not speaks(["section quotes the obstacle for census_commodity but drops its price"],
                   ("drops its price", "值得一次复验")))
    leg("matcher is not satisfied by an empty list",
        not speaks([], ("does not say", "券商专线没通")))

    # 3 "len(...) >= 1" would have called a different sentence a pass
    leg("ordering of a foreign problem is not a pass",
        not speaks(["section does not name the live question census_commodity"],
                   ("does not say", "券商专线没通")))

    # 4 the frozen expectations are the ones the suite actually asks for
    leg("two controls are frozen with distinct expectations",
        len(PUBLISHED) == 2 and all(len(c["expect"]) == 2 for c in PUBLISHED))
    leg("every control fingerprints its own sentence",
        all(c["fingerprint"] in c["text"] for c in PUBLISHED))

    # 5 the fingerprint test itself can fail
    leg("fingerprint test fails on a rewritten suite",
        not suite_still_carries("今天卡在：券商专线没通",
                                "今天卡在：券商专线（已改）"))
    leg("fingerprint test passes on the real sentence",
        suite_still_carries("今天卡在：券商专线没通",
                            "text='成本按声明的 bp 计。今天卡在：券商专线没通'"))

    # 5b r2315: the fix fingerprint must not match the pre-fix shape, and it must match
    #    the suite as it stands -- otherwise this face silently goes back to charging a
    #    defect that no longer exists (or claims a fix that was never written).
    _pre_fix = ('_neg105 = ceo_page_answer_book_problems(face_override={\n'
                '            "to_order": {"basis_timing_size": [\n')
    leg("fix fingerprint does not match the pre-fix call",
        not any(suite_still_carries(c["fix_fingerprint"], _pre_fix) for c in PUBLISHED))
    _suite_path = os.path.join(ROOT, SUITE)
    _suite_text = ""
    if os.path.exists(_suite_path):
        with io.open(_suite_path, encoding="utf-8") as fh:
            _suite_text = fh.read()
    leg("the suite on disk carries the fix this face prescribed",
        bool(_suite_text) and all(suite_still_carries(c["fix_fingerprint"], _suite_text)
                                  for c in PUBLISHED),
        "smoke_test.py missing" if not _suite_text else "")

    # 6 the verdict -> rc contract is pinned (an unpinned rc is how exit=2 shows up as a red)
    leg("verdict to rc contract", rc_for("VACUOUS_AND_FIX_SPEAKS") == 0
        and rc_for("PUBLISHED_CONTROLS_SPEAK") == 0
        and rc_for("FIX_ALSO_SILENT") == 4
        and rc_for("STALE") == 3)
    leg("money base is the reference account", BASE_MONEY == 1_000_000.0)

    # 7 control_run never raises when the predicate raises
    def _boom(face_override=None):
        raise RuntimeError("predicate blew up")
    out, exc = control_run(_boom, "x", "y", "z", None)
    leg("a predicate that raises is reported, not propagated", out == [] and exc is not None)

    # 8 both spellings of the subcommand work (the suite calls selftest one way and
    #   legs another; a usage error must not read as a failed contract)
    leg("both 'selftest' and '--selftest' are accepted", _cmd_of(["--selftest"]) == "selftest"
        and _cmd_of(["selftest"]) == "selftest" and _cmd_of([]) == "run")

    ok = sum(1 for l in legs if l["pass"])
    print(json.dumps({"legs": len(legs), "passed": ok,
                      "failed": [l["leg"] for l in legs if not l["pass"]]},
                     ensure_ascii=False))
    return 0 if ok == len(legs) else 1


def _cmd_of(argv):
    cmd = argv[0] if argv else "run"
    return "selftest" if cmd in ("selftest", "--selftest") else cmd


def main(argv):
    cmd = _cmd_of(argv[1:])
    if cmd == "selftest":
        return selftest()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    print("usage: smoke_negcontrol_vacuity.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
