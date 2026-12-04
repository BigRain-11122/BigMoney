"""Does a decision face's caveat block still describe the face it is attached to?

r2425 found `results/capital_marginal_road.json` carrying two hand-typed numbers in its
first caveat that contradict the body of the same file:

  * caveat says the ETF arm returns "11.11%" while `etf_detail.ann_pct` says 11.48;
  * caveat says the 1% ADV capacity line "holds on 4 of the last 60 sessions" while
    `capacity.etf_pass_rate_pct` says 100.0 (60 of 60).

The second one is not cosmetic: it is the sentence that says "the marginal yuan is priced
at a rate the book cannot currently execute". If the body is right, that sentence is simply
false; if the caveat is right, the face's own capacity block is wrong. Either way the face
is telling two readers two different things.

This audit decides which side is true by recomputing the capacity question from the raw
ETF panel, using no repo face for the arithmetic. It does not edit the face (this round is
under the multi-host quiet law: new files only) -- it produces the evidence a later round
needs in order to fix the sentence without arguing about whose number was right.

Two ADV conventions are computed so the answer cannot hinge on which smoothing the gate
happened to use:
  A. adv = median of the slot's last 20 close x volume values, read at that session;
  B. adv = median of the last 20 values of the 20-bar rolling median series (the gate's
     own wording), which is a less jumpy reading of the same thing.

Usage:
    python scripts/capacity_caveat_drift_audit.py run
    python scripts/capacity_caveat_drift_audit.py --check
    python scripts/capacity_caveat_drift_audit.py selftest
"""

from __future__ import annotations

import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

FACE = os.path.join(ROOT, "results", "capital_marginal_road.json")
CAPACITY_FACE = os.path.join(ROOT, "results", "etf_book_capacity_edge.json")
OUT_JSON = os.path.join(ROOT, "results", "capacity_caveat_drift_audit.json")

LINE_PCT = 1.0          # the gate's own line (frozen import in etf_book_capacity_edge)
LENS_CNY = 1000000.0    # the gate's own lens
WINDOW = 60             # the gate's own window
ADV_BARS = 20


def load(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------ claim extraction

def _num(pattern, text):
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def claims_from(face):
    """Each caveat sentence that asserts a number is checked against the body."""
    caveats = face.get("caveats") or []
    body_ann = ((face.get("etf_detail") or {}).get("ann_pct"))
    body_rate = ((face.get("capacity") or {}).get("etf_pass_rate_pct"))
    body_sessions = ((face.get("capacity") or {}).get("etf_sessions_measured"))
    out = []
    for i, text in enumerate(caveats):
        row = {"index": i, "excerpt": text[:180], "checks": []}
        # Only the sentence that attributes a rate to the ETF book is in scope: a bare
        # percentage elsewhere in the block ("8%-vol-budget", "1% ADV") is a different
        # quantity and reading it as the arm's return is exactly the phantom claim this
        # audit would otherwise manufacture (caught by this parser's own selftest).
        pct = _num(r"The ETF book's ([0-9]+(?:\.[0-9]+)?)%", text)
        # r2448: the sentence now describes whichever side of the line the book is on, so all
        # three phrasings the face can print are accepted; the old one stays parseable because a
        # stale face from any other machine must still be caught.
        m = re.search(r"(?:holds|fits|fitting) on(?: only)? ([0-9]+) of (?:the last )?([0-9]+) sessions",
                      text)
        if pct is not None and body_ann is not None:
            row["checks"].append({"claim": "etf anniversary rate printed in prose",
                                  "claimed_pct": pct, "body_pct": float(body_ann),
                                  "agrees": abs(pct - float(body_ann)) < 0.005})
        if m is not None:
            held, of = int(m.group(1)), int(m.group(2))
            row["checks"].append({"claim": "capacity line pass count",
                                  "claimed_passes": held, "claimed_sessions": of,
                                  "body_pass_rate_pct": body_rate,
                                  "body_sessions": body_sessions,
                                  "body_passes": (round(float(body_rate)) * int(body_sessions) / 100.0
                                                  if body_rate is not None and body_sessions else None)})
        if row["checks"]:
            out.append(row)
    return out


def verdict_from(doc):
    """Re-derive the verdict from the published rows alone.

    r2453: run() and check() must read the same predicate, or the check becomes a second
    opinion about the same face (r1360 family). Everything here comes from what a reader
    can see -- the parsed claims and the recompute counts -- never from the in-memory
    numbers that produced the file, so a hand-edited verdict is convictable.
    """
    rec = doc.get("capacity_recompute") or {}
    a = rec.get("convention_A") or {}
    claim_rate, claim_ann = None, None
    for cl in doc.get("claims") or []:
        for c in cl.get("checks") or []:
            if c.get("claim") == "capacity line pass count":
                claim_rate = c
            elif str(c.get("claim", "")).startswith("etf anniversary"):
                claim_ann = c
    if claim_rate is None:
        return "NO_DISPUTED_CLAIM_FOUND"
    passes_a, measurable = a.get("passes"), a.get("measurable")
    if passes_a is None or measurable is None:
        return "CAVEAT_AND_BODY_DISAGREE_NEITHER_CONFIRMED"
    if passes_a > int(claim_rate["claimed_passes"]) * 3:
        return "CAVEAT_IS_STALE_THE_BODY_IS_RIGHT"
    if (int(claim_rate["claimed_passes"]) == passes_a
            and int(claim_rate["claimed_sessions"]) == measurable
            and (claim_ann is None or claim_ann.get("agrees"))):
        return "CAVEAT_AGREES_WITH_BODY_AND_RECOMPUTE"
    return "CAVEAT_AND_BODY_DISAGREE_NEITHER_CONFIRMED"


# ------------------------------------------------------ independent recompute

def build_series():
    import etf_composite_pf as E
    close, _open, amt, _feats = E.build_panel()
    return close, amt


def adv_at(series, sym, d, mode):
    if sym not in series.columns:
        return None
    s = series[sym].loc[:d].dropna()
    if mode == "B":
        s = s.rolling(ADV_BARS).median().dropna()
    if len(s) < ADV_BARS:
        return None
    v = float(s.tail(ADV_BARS).median())
    if v != v or v <= 0:
        return None
    return v


def recompute(picks, close, amt, sessions):
    rows = []
    for d in sessions:
        worst, binding = None, None
        for sym in picks:
            a = adv_at(amt, sym, d, "A")
            if a is None:
                continue
            share = (LENS_CNY / len(picks)) / a
            if worst is None or share > worst:
                worst, binding = share, sym
        rows.append({"bar": str(d)[:10], "reading_pct": None if worst is None else round(worst * 100, 4),
                     "binding": binding, "passes": None if worst is None else (worst * 100 <= LINE_PCT)})
    return rows


def recompute_b(picks, amt, sessions):
    out = []
    for d in sessions:
        worst, binding = None, None
        for sym in picks:
            a = adv_at(amt, sym, d, "B")
            if a is None:
                continue
            share = (LENS_CNY / len(picks)) / a
            if worst is None or share > worst:
                worst, binding = share, sym
        out.append(None if worst is None else (worst * 100 <= LINE_PCT))
    return out


def run():
    face = load(FACE)
    cap = load(CAPACITY_FACE)
    claims = claims_from(face)

    picks = list(cap.get("picks") or [])
    cap_sessions = cap.get("sessions") or []
    sessions = [r["bar"] for r in cap_sessions][-WINDOW:]

    close, amt = build_series()
    # the window must end where the capacity face's window ends, not on "today"
    if sessions:
        amt = amt.loc[:sessions[-1]]
        close = close.loc[:sessions[-1]]

    rec_a = recompute(picks, close, amt, sessions)
    flags_b = recompute_b(picks, amt, sessions)
    measurable = [r for r in rec_a if r["passes"] is not None]
    passes_a = sum(1 for r in measurable if r["passes"])
    passes_b = sum(1 for f in flags_b if f is True)
    n_b = sum(1 for f in flags_b if f is not None)

    face_passes = ((cap.get("summary") or {}).get("n_passes"))
    face_sessions = ((cap.get("summary") or {}).get("n_sessions"))

    claim_rate = next((c for cl in claims for c in cl["checks"]
                       if c["claim"] == "capacity line pass count"), None)
    claim_ann = next((c for cl in claims for c in cl["checks"]
                      if c["claim"].startswith("etf anniversary")), None)

    # r2448: the audit needs a branch that *confirms* a caveat instead of only convicting one --
    # otherwise a fixed face reads "neither confirmed", which is a red on a face that tells one
    # story (r1282: a guard that cannot say yes cannot be trusted to say no). Both the convicting
    # and confirming predicates now live in verdict_from so the check reads the same ruler.

    doc = {
        "artifact": "capacity_caveat_drift_audit",
        "generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": cap.get("evidence_cutoff"),
        "question": ("a decision face prints a caveat whose numbers contradict its own body; "
                     "recompute the disputed one from the raw panel so the fix is not a matter of opinion"),
        "face": "results/capital_marginal_road.json",
        "source_face": "results/etf_book_capacity_edge.json",
        "claims": claims,
        "capacity_recompute": {
            "lens_cny": LENS_CNY,
            "line_pct": LINE_PCT,
            "window_sessions": len(sessions),
            "window_span": [sessions[0], sessions[-1]] if sessions else [],
            "picks": picks,
            "convention_A": {"adv": "median of slot's last 20 close x volume",
                             "measurable": len(measurable), "passes": passes_a,
                             "pass_rate_pct": round(100.0 * passes_a / len(measurable), 2) if measurable else None,
                             "fail_bars": [r["bar"] for r in measurable if not r["passes"]],
                             "worst_reading_pct": max((r["reading_pct"] for r in measurable), default=None)},
            "convention_B": {"adv": "median of last 20 values of the 20-bar rolling median",
                             "measurable": n_b, "passes": passes_b,
                             "pass_rate_pct": round(100.0 * passes_b / n_b, 2) if n_b else None},
            "face_summary": {"n_passes": face_passes, "n_sessions": face_sessions},
        },
        "verdict": None,
        "sentence": "",
    }

    # r2453: the verdict is derived from the rows that go into the file (verdict_from), so the
    # sentence chosen below and the word the check re-derives can never disagree.
    doc["verdict"] = verdict_from(doc)
    if doc["verdict"] == "CAVEAT_IS_STALE_THE_BODY_IS_RIGHT":
        doc["sentence"] = (
            "The caveat says the 1% ADV line holds on {} of {} sessions; recomputing the same trade "
            "from the raw panel gives {}/{} (convention A) and {}/{} (convention B), and the capacity "
            "face's own summary says {}/{} -- so the body is right and the caveat sentence is stale. "
            "The decision it argues ('the marginal yuan is priced at a rate the book cannot currently "
            "execute') is not supported: at the 1,000,000 CNY lens the line never bound in the window."
        ).format(claim_rate["claimed_passes"], claim_rate["claimed_sessions"],
                 passes_a, len(measurable), passes_b, n_b,
                 face_passes, face_sessions)
    elif doc["verdict"] == "CAVEAT_AGREES_WITH_BODY_AND_RECOMPUTE":
        doc["sentence"] = (
            "The caveat's sentence and the face's own body print the same number ({} of {} "
            "sessions), and recomputing the same trade from the raw panel reproduces it: {}/{} "
            "(convention A) and {}/{} (convention B). Nothing here is left to opinion; the "
            "audit would convict the sentence again the moment it stopped matching."
        ).format(claim_rate["claimed_passes"], claim_rate["claimed_sessions"],
                 passes_a, len(measurable), passes_b, n_b)
    elif doc["verdict"] == "CAVEAT_AND_BODY_DISAGREE_NEITHER_CONFIRMED":
        doc["sentence"] = ("Independent recompute does not reproduce the caveat's pass count "
                           "either; the face needs a re-derive, not a sentence edit.")
    else:
        doc["sentence"] = "No caveat sentence carries a number this audit knows how to check."

    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(json.dumps({"verdict": doc["verdict"],
                      "A": doc["capacity_recompute"]["convention_A"]["pass_rate_pct"],
                      "B": doc["capacity_recompute"]["convention_B"]["pass_rate_pct"],
                      "face": face_passes, "of": face_sessions}, ensure_ascii=False))
    return 0


def check(path=None):
    """Is the published audit still a reading of the faces it names?

    r2453 (r1850 word discipline): two movements, kept apart so the chain can act on one
    without ever acting on the other.

      * STALE (rc3)  -- an input moved: the caveat sentence was reworded, or the capacity
                        face's cutoff / window / picks changed since the audit ran. The chain
                        is allowed to pay the re-derive.
      * CHECK FAILED (rc2) -- the same inputs, a different answer: the file's own arithmetic
                        or its verdict no longer follows from its rows. Paying a rebuild here
                        would only launder the disagreement (r1345's trap).

    Deliberately cheap: it reads two JSON faces and re-runs the parser, never the raw panel.
    """
    p = path or OUT_JSON
    if not os.path.exists(p):
        print("STALE: face missing -> %s" % p)
        return 3
    doc = load(p)
    try:
        cap = load(CAPACITY_FACE)
        face = load(FACE)
    except Exception as exc:
        print("STALE: an upstream face cannot be read (%s)" % exc)
        return 3

    rec = doc.get("capacity_recompute") or {}
    sessions = [r["bar"] for r in (cap.get("sessions") or [])][-WINDOW:]
    span = [sessions[0], sessions[-1]] if sessions else []
    if list(rec.get("picks") or []) != list(cap.get("picks") or []):
        print("STALE: the capacity face's picks moved since this audit ran (%r -> %r)"
              % (rec.get("picks"), cap.get("picks")))
        return 3
    if list(rec.get("window_span") or []) != span:
        print("STALE: the capacity face's window moved since this audit ran (%r -> %r)"
              % (rec.get("window_span"), span))
        return 3
    if doc.get("evidence_cutoff") != cap.get("evidence_cutoff"):
        print("STALE: the capacity face's cutoff moved since this audit ran (%r -> %r)"
              % (doc.get("evidence_cutoff"), cap.get("evidence_cutoff")))
        return 3
    claims_now = claims_from(face)
    if claims_now != (doc.get("claims") or []):
        print("STALE: the caveat sentences changed since this audit ran (%d rows on disk -> %d now)"
              % (len(doc.get("claims") or []), len(claims_now)))
        return 3

    a = rec.get("convention_A") or {}
    b = rec.get("convention_B") or {}
    for name, blk in (("A", a), ("B", b)):
        passes, meas = blk.get("passes"), blk.get("measurable")
        if passes is None or not meas:
            print("CHECK FAILED: convention %s has no counts (%r passes / %r measurable)"
                  % (name, passes, meas))
            return 2
        want_rate = round(100.0 * passes / meas, 2)
        if blk.get("pass_rate_pct") != want_rate:
            print("CHECK FAILED: convention %s pass_rate %r != %r (%r of %r)"
                  % (name, blk.get("pass_rate_pct"), want_rate, passes, meas))
            return 2

    want = verdict_from(doc)
    if doc.get("verdict") != want:
        print("CHECK FAILED: verdict %r, re-derived %r from the published rows"
              % (doc.get("verdict"), want))
        return 2
    print("CHECK OK verdict=%s A=%s/%s B=%s/%s cutoff=%s"
          % (doc.get("verdict"), a.get("passes"), a.get("measurable"),
             b.get("passes"), b.get("measurable"), doc.get("evidence_cutoff")))
    return 0


def selftest():
    """The parser must find both disputed claims, and must not invent ones."""
    face = load(FACE)
    claims = claims_from(face)
    flat = [c for cl in claims for c in cl["checks"]]
    kinds = sorted(c["claim"] for c in flat)
    ok = True
    if not any(k == "capacity line pass count" for k in kinds):
        print("FAIL: parser missed the capacity pass-count claim"); ok = False
    if not any(k.startswith("etf anniversary") for k in kinds):
        print("FAIL: parser missed the annuity claim"); ok = False
    # r2448: this used to assert the claim read "4" -- i.e. it pinned the defect, so a repaired
    # face failed its own audit. The property is "the caveat describes the face it is attached
    # to", not "the caveat is wrong": every number the parser finds must agree with the body.
    for c in flat:
        if c["claim"] == "capacity line pass count":
            if c.get("body_passes") is None or int(c["claimed_passes"]) != int(round(c["body_passes"])):
                print("FAIL: caveat pass count", c["claimed_passes"], "vs body", c["body_passes"])
                ok = False
        elif c["claim"].startswith("etf anniversary"):
            if not c.get("agrees"):
                print("FAIL: caveat rate", c["claimed_pct"], "vs body", c["body_pct"]); ok = False
    # positive control: the old stale phrasing must still be read as a claim (4 of the last 60),
    # so a face from a machine that never got this fix is still convicted
    stale = claims_from({"caveats": ["The 1% ADV line holds on 4 of the last 60 sessions."],
                         "etf_detail": {"ann_pct": 11.48},
                         "capacity": {"etf_pass_rate_pct": 100.0, "etf_sessions_measured": 60}})
    stale_rate = next((c for cl in stale for c in cl["checks"]
                       if c["claim"] == "capacity line pass count"), None)
    if stale_rate is None or stale_rate.get("claimed_passes") != 4 or stale_rate.get("claimed_sessions") != 60:
        print("FAIL: parser no longer reads the stale phrasing", stale_rate); ok = False
    fixed = claims_from({"caveats": ["It fits on 60 of 60 sessions and leaves 3,451,432 CNY of headroom."],
                         "etf_detail": {"ann_pct": 11.48},
                         "capacity": {"etf_pass_rate_pct": 100.0, "etf_sessions_measured": 60}})
    fixed_rate = next((c for cl in fixed for c in cl["checks"]
                       if c["claim"] == "capacity line pass count"), None)
    if fixed_rate is None or fixed_rate.get("claimed_passes") != 60:
        print("FAIL: parser does not read the repaired phrasing", fixed_rate); ok = False
    # negative control: a face whose caveats carry no numbers must yield no claims, and a
    # percentage that is not the arm's return must not be read as one
    if claims_from({"caveats": ["nothing numeric here"], "etf_detail": {}, "capacity": {}}):
        print("FAIL: parser invented a claim from clean prose"); ok = False
    if claims_from({"caveats": ["the 8%-vol-budget rung and the 1% ADV line"],
                    "etf_detail": {"ann_pct": 11.48}, "capacity": {}}):
        print("FAIL: parser read an unrelated percentage as the arm's return"); ok = False
    # and it must find exactly the two disputed numbers on the real face
    if len(flat) != 2:
        print("FAIL: expected 2 disputed numbers, got", len(flat), kinds); ok = False
    # ---- check(): behaviour legs, driven through the real check(), not a copy of its predicate
    # (r1934: a new guard must be proven to speak, and its two reds must be distinguishable --
    # a rebuild is allowed on STALE and never on CHECK FAILED).
    import copy as _copy
    import tempfile

    def _run_check(doc_or_path):
        if isinstance(doc_or_path, str):
            target, tmp = doc_or_path, None
        else:
            fd, tmp = tempfile.mkstemp(suffix=".json")
            os.close(fd)
            with io.open(tmp, "w", encoding="utf-8") as f:
                json.dump(doc_or_path, f)
            target = tmp
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            rc = check(target)
        finally:
            sys.stdout = old
            if tmp:
                os.remove(tmp)
        return rc, buf.getvalue()

    # missing face is STALE, never a pass
    rc, out = _run_check(os.path.join(tempfile.gettempdir(), "_no_such_caveat_audit.json"))
    if rc != 3 or "STALE" not in out:
        print("FAIL: a missing face was not called STALE (rc=%d) %s" % (rc, out.strip())); ok = False

    cap_p = load(CAPACITY_FACE)
    sess = [r["bar"] for r in (cap_p.get("sessions") or [])][-WINDOW:]
    live_claims = claims_from(load(FACE))
    live_rate = next((c for x in live_claims for c in x["checks"]
                      if c["claim"] == "capacity line pass count"), None)
    if not live_rate or not int(live_rate["claimed_sessions"]):
        print("selftest: live caveat carries no pass-count claim -- check legs skipped")
    else:
        claimed = int(live_rate["claimed_passes"])
        measured = int(live_rate["claimed_sessions"])

        def _probe():
            rate = round(100.0 * claimed / measured, 2)
            return {
                "artifact": "capacity_caveat_drift_audit",
                "evidence_cutoff": cap_p.get("evidence_cutoff"),
                "claims": live_claims,
                "capacity_recompute": {
                    "lens_cny": LENS_CNY, "line_pct": LINE_PCT,
                    "window_sessions": len(sess),
                    "window_span": [sess[0], sess[-1]] if sess else [],
                    "picks": list(cap_p.get("picks") or []),
                    "convention_A": {"adv": "probe", "measurable": measured, "passes": claimed,
                                     "pass_rate_pct": rate, "fail_bars": [],
                                     "worst_reading_pct": None},
                    "convention_B": {"adv": "probe", "measurable": measured, "passes": claimed,
                                     "pass_rate_pct": rate},
                    "face_summary": {"n_passes": None, "n_sessions": None},
                },
                "verdict": None, "sentence": "",
            }

        base = _probe()
        base["verdict"] = verdict_from(base)
        rc, out = _run_check(base)
        if rc != 0:
            print("FAIL: a consistent probe doc was rejected by check (rc=%d) %s"
                  % (rc, out.strip())); ok = False

        other = ("NO_DISPUTED_CLAIM_FOUND" if base["verdict"] != "NO_DISPUTED_CLAIM_FOUND"
                 else "CAVEAT_IS_STALE_THE_BODY_IS_RIGHT")
        bad = _copy.deepcopy(base); bad["verdict"] = other
        rc, out = _run_check(bad)
        if rc != 2 or "CHECK FAILED" not in out:
            print("FAIL: an edited verdict was not convicted (rc=%d) %s" % (rc, out.strip())); ok = False

        bad2 = _copy.deepcopy(base)
        bad2["capacity_recompute"]["convention_A"]["pass_rate_pct"] = 12.34
        rc, out = _run_check(bad2)
        if rc != 2 or "CHECK FAILED" not in out:
            print("FAIL: an inconsistent pass_rate was not convicted (rc=%d) %s"
                  % (rc, out.strip())); ok = False

        moved = _copy.deepcopy(base)
        moved["capacity_recompute"]["picks"] = list(base["capacity_recompute"]["picks"]) + ["__probe__"]
        rc, out = _run_check(moved)
        if rc != 3 or "STALE" not in out:
            print("FAIL: moved picks were not called STALE (rc=%d) %s" % (rc, out.strip())); ok = False

        moved2 = _copy.deepcopy(base)
        moved2["claims"] = []
        rc, out = _run_check(moved2)
        if rc != 3 or "STALE" not in out:
            print("FAIL: moved caveat sentences were not called STALE (rc=%d) %s"
                  % (rc, out.strip())); ok = False

    print("selftest", "PASS" if ok else "FAIL", len(flat), "checks")
    return 0 if ok else 1


def main():
    argv = sys.argv[1:]
    if "--selftest" in argv or "selftest" in argv:
        return selftest()
    if "--check" in argv or "check" in argv:
        return check()
    return run()


if __name__ == "__main__":
    sys.exit(main())
