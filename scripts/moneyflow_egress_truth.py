"""Moneyflow egress truth -- which way out of this machine can reach the source.

Why this exists (r2503, bm-c)
-----------------------------
r2493 built `lane_source_truth.py`, which answers "is the lane behind?" and
prints SOURCE_DOWN when the last run's terminal verbs are network failures.
That verdict closes the retry question but leaves the actionable one open:

    can THIS machine reach the moneyflow source at all, on any endpoint
    family, through any egress it owns?

The frozen digest DIGEST-20260925-moneyflow-daykline-dead was written against
a PATH-level block: `fflow/daykline` refused while `clist` rank stayed alive on
the same host family (r1027). Measured 2026-12-06, every family on both hosts
refuses this IP -- so the block has escalated from path-level to egress-level,
and no amount of re-running the collector can move the panel. That distinction
decides whether the lane's red is a code defect (fixable here) or a network
fact (needs a different egress, i.e. a decision nobody on this box can make).

What this face measures (all of it, or it says UNMEASURABLE)
-----------------------------------------------------------
  matrix   endpoints x egresses, each cell OK/refused with its verb
  egress   local egress inventory: direct, plus every candidate proxy port
           that is actually LISTENING (a closed port is not a candidate -- it
           is a missing exit, and the face says so rather than trying it)
  gap      panel tail vs the official expected complete-bar date, and how many
           sessions that is, read from `results/lane_source_truth.json` when
           that face is present (never re-derived here: one ruler, r2386)

Verdicts
  EGRESS_AVAILABLE        at least one cell answered -- repair is possible on
                          the named egress; the collector should be pointed
                          there and re-run
  PATH_LEVEL_BLOCK        some families answer, others refuse: the digest's
                          claim still holds, retry only the dead family
  EGRESS_LEVEL_BLOCK      every cell on every egress refused: no local retry
                          pays; the lane needs a different network egress
  UNMEASURABLE            no cell could be classified (no candidates / probe
                          crashed): prints why, never OK

`EGRESS_LEVEL_BLOCK` is deliberately not spelled STALE, for the same reason
lane_source_truth prints SOURCE_DOWN: a chain leg that re-runs a closed source
pays a network round trip to learn nothing (r1850/r1853 family).

Zero writes outside the face. Exit 0 = measured (any verdict), 2 = mechanism
failure (probe could not run at all), 3 = published face disagrees with a
re-derivation from its own matrix.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
OUT = os.path.join(RES, "moneyflow_egress_truth.json")
LANE_TRUTH = os.path.join(RES, "lane_source_truth.json")

UA = {"User-Agent": "Mozilla/5.0"}
PROXY_CANDIDATES = (7890, 7891, 7897, 10808, 10809, 1080)
PROBE_TIMEOUT = 20

# (family, host) -> url. Two hosts x three families is the whole source surface
# this collector has ever used; adding a family means editing this table, not
# the classifier (the classifier must not learn per-URL special cases).
FFLOW_FIELDS1 = "f1,f2,f3,f7"
FFLOW_FIELDS2 = "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"


def _clist(host):
    return ("https://%s.eastmoney.com/api/qt/clist/get"
            "?pn=1&pz=2&po=1&np=1&fltt=2&invt=2&fid=f62&fs=m:0+t:6&fields=f12,f14,f62"
            % host)


def _daykline(host):
    return ("https://%s.eastmoney.com/api/qt/stock/fflow/daykline/get"
            "?lmt=0&klt=101&secid=0.000001&fields1=%s&fields2=%s"
            % (host, FFLOW_FIELDS1, FFLOW_FIELDS2))


def _stockget(host):
    return ("https://%s.eastmoney.com/api/qt/stock/get"
            "?secid=1.510300&fields=f43,f57,f58" % host)


def endpoints():
    """The source surface, as (family, host, url) rows."""
    rows = []
    for host in ("push2", "push2his"):
        rows.append(("clist_rank", host, _clist(host)))
        rows.append(("fflow_daykline", host, _daykline(host)))
        rows.append(("stock_get", host, _stockget(host)))
    return rows


# ------------------------------------------------------------------ egress
def listening_ports(ports=PROXY_CANDIDATES):
    """Ports in the candidate list that are actually accepting connections.

    A port that nobody listens on is not an egress; it must never appear as a
    failed attempt (r2503: the first version of this probe paid 2s per dead
    port and then reported a proxy refusal that no operator could act on).
    """
    live = []
    for p in ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.25)
        try:
            if s.connect_ex(("127.0.0.1", p)) == 0:
                live.append(p)
        finally:
            s.close()
    return live


def build_opener(port):
    if port is None:
        # An explicit empty ProxyHandler: "direct" must not silently inherit a
        # system proxy, or the matrix would measure something it did not name.
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = "http://127.0.0.1:%d" % port
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": url, "https": url}))


def probe_cell(opener, url, timeout=PROBE_TIMEOUT):
    """One cell -> {ok, ms, bytes, verb}. Never raises: a refusal is a reading."""
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers=UA)
        body = opener.open(req, timeout=timeout).read()
        return {"ok": True, "ms": round((time.time() - t0) * 1000.0, 1),
                "bytes": len(body), "verb": "OK"}
    except Exception as exc:  # noqa: BLE001 -- the verb IS the measurement
        return {"ok": False, "ms": round((time.time() - t0) * 1000.0, 1),
                "bytes": 0, "verb": "%s: %s" % (type(exc).__name__, str(exc)[:120])}


def probe_matrix(cells, egresses, opener_for=build_opener,
                 cell_probe=probe_cell):
    """{(family,host,egress): cell}. Deterministic order, no concurrency.

    Serial on purpose: the source is refusing this IP, and a parallel burst is
    exactly what makes an IP-level block look like a path-level one.
    """
    out = {}
    for (family, host, url) in cells:
        for eg in egresses:
            key = "%s|%s|%s" % (family, host, eg)
            out[key] = cell_probe(opener_for(None if eg == "direct" else eg), url)
    return out


# --------------------------------------------------------------- classifier
def classify(matrix, egresses):
    """Verdict + the families that still answer. Pure: no I/O, no clock.

    The three-way split is the whole point: a single "source down" flag cannot
    tell an operator whether to patch a URL or to change networks.
    """
    if not matrix:
        return "UNMEASURABLE", [], "no cells were probed"
    alive_families = sorted({k.split("|")[0] for k, v in matrix.items() if v.get("ok")})
    dead_cells = [k for k, v in matrix.items() if not v.get("ok")]
    if not dead_cells:
        return "EGRESS_AVAILABLE", alive_families, "every probed cell answered"
    if alive_families:
        return ("PATH_LEVEL_BLOCK", alive_families,
                "%d of %d cells answered -- some families are alive, the dead ones "
                "are a path problem" % (len(matrix) - len(dead_cells), len(matrix)))
    # Every cell dead. "Every egress" has to be true of the egress inventory
    # too: with no proxy listening there was only ever one way out.
    return ("EGRESS_LEVEL_BLOCK", [],
            "every cell on %d egress(es) (%s) refused: no local retry pays"
            % (len(egresses), ", ".join(egresses)))


def digest_claim_holds(alive_families):
    """The frozen digest said: daykline dead, clist rank alive (r1027).

    Returns (holds, sentence). It holds only if clist answers AND daykline does
    not; an all-dead matrix escalates the block beyond what the digest describes,
    and an all-alive matrix retires it.
    """
    alive = set(alive_families)
    clist = "clist_rank" in alive
    dayk = "fflow_daykline" in alive
    if clist and not dayk:
        return True, "path-level block as frozen in DIGEST-20260925 (clist alive, daykline dead)"
    if not alive:
        return False, ("ESCALATED: DIGEST-20260925 describes a path-level block, but every "
                       "family on every egress refuses this host")
    if dayk:
        return False, ("RETIRED: daykline answers again, so DIGEST-20260925's dead-face "
                       "claim no longer describes this host")
    return False, "neither clist nor daykline answers; the digest's split does not apply"


# ------------------------------------------------------------------- gap
def read_gap(path=LANE_TRUTH):
    """Panel tail vs official expected date, read from the lane truth face.

    This face does not re-derive the ruler (r2386: one measurement, one owner).
    Absent face -> (None, None, "lane_source_truth face missing").
    """
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            payload = json.load(f)
    except Exception as exc:  # noqa: BLE001
        return None, None, "lane_source_truth unreadable: %s" % type(exc).__name__
    # Shape is {"rows": [{lane, panel: {tail}, expected, verdict, why}]} -- the
    # lane truth face's own schema, not a guess at it (the first version read
    # "lanes" and silently degraded to "row absent" on a face that was there).
    for lane in payload.get("rows") or []:
        if lane.get("lane") == "moneyflow":
            tail = (lane.get("panel") or {}).get("tail")
            return (tail, lane.get("expected"),
                    lane.get("why") or lane.get("verdict"))
    return None, None, "moneyflow row absent from lane_source_truth"


def read_digest_pointer():
    """Name the frozen digest this face is judged against, if it is on disk."""
    for path in (os.path.join(ROOT, "research", "digests",
                              "DIGEST-20260925-moneyflow-daykline-dead.md"),):
        if os.path.exists(path):
            return os.path.relpath(path, ROOT).replace("\\", "/")
    return None


def build_payload(now=None, matrix=None, egresses=None, gap=None, digest=None):
    now = now or dt.datetime.now()
    matrix = matrix or {}
    egresses = egresses or ["direct"]
    verdict, alive, why = classify(matrix, egresses)
    holds, sentence = digest_claim_holds(alive)
    tail, expected, gap_why = gap if gap else (None, None, None)
    return {
        "generated": now.isoformat(timespec="seconds"),
        "machine": _machine_id(),
        "verdict": verdict,
        "why": why,
        "egresses": egresses,
        "alive_families": alive,
        "digest_claim": {"pointer": digest, "holds": holds, "reading": sentence},
        "panel": {"tail": tail, "expected": expected, "why": gap_why},
        "matrix": matrix,
        "rule": ("a cell is OK only if bytes came back; a closed local port is never "
                 "listed as a failed egress (r2503); the panel ruler is read from "
                 "results/lane_source_truth.json, not re-derived (r2386)"),
    }


def _machine_id():
    try:
        with open(os.path.join(ROOT, "fleet", "machine.json"), "r",
                  encoding="utf-8-sig") as f:
            return str(json.load(f).get("machine_id") or "")
    except Exception:  # noqa: BLE001
        return ""


# ------------------------------------------------------------------- check
STALE_AFTER_H = 12.0


def staleness(face, now=None, max_age_h=STALE_AFTER_H):
    """(stale, reason). A matrix is a reading taken at a moment, not a truth.

    r2475 family: a gate that can only re-check its own arithmetic never says
    "my reading is old". While the panel is behind the official date, a matrix
    older than `max_age_h` is STALE -- the block may have lifted and the lane
    would sit red on yesterday's evidence. When the panel is already current the
    age does not matter (nothing to repair), and the gate says so.
    """
    now = now or dt.datetime.now()
    tail = (face.get("panel") or {}).get("tail")
    expected = (face.get("panel") or {}).get("expected")
    behind = bool(tail and expected and str(tail) < str(expected))
    try:
        stamped = dt.datetime.fromisoformat(str(face.get("generated")))
    except Exception:  # noqa: BLE001
        return True, "STALE: face carries no readable generated stamp"
    age_h = (now - stamped).total_seconds() / 3600.0
    if not behind:
        return False, "panel is current (tail %s); matrix age %.1fh does not matter" % (tail, age_h)
    if age_h > max_age_h:
        return True, ("STALE: egress matrix from %s is %.1fh old while the panel is "
                      "%.0f session(s) behind -- re-probe the source"
                      % (face.get("generated"), age_h, _sessions_between(tail, expected)))
    return False, "matrix is %.1fh old (< %.0fh) and the panel is behind: reading is current" % (age_h, max_age_h)


def _sessions_between(tail, expected):
    """Calendar-day distance as a floor; the official session count is the lane
    truth face's number and is not re-derived here (r2386)."""
    try:
        return float((dt.date.fromisoformat(str(expected)) - dt.date.fromisoformat(str(tail))).days)
    except Exception:  # noqa: BLE001
        return 0.0


def check(face_path=OUT, now=None, max_age_h=STALE_AFTER_H):
    """Self-consistency gate: re-derive the verdict from the published matrix.

    It cannot re-probe (that is a network round trip per leg and the source is
    closed), so it asserts the *reading*: the stored verdict must equal the
    classifier applied to the stored matrix, the digest sentence must follow
    from the stored alive set, and the matrix must not be empty. A hand-edited
    verdict, a matrix that lost its keys, or an empty probe all fail here.
    """
    try:
        with open(face_path, "r", encoding="utf-8-sig") as f:
            face = json.load(f)
    except Exception as exc:  # noqa: BLE001
        print("CHECK FAILED: face unreadable (%s)" % type(exc).__name__)
        return 3
    problems = []
    matrix = face.get("matrix") or {}
    egresses = face.get("egresses") or ["direct"]
    if not matrix:
        problems.append("matrix is empty: an unmeasured probe is not a verdict")
    verdict, alive, _why = classify(matrix, egresses)
    if face.get("verdict") != verdict:
        problems.append("verdict %r != re-derived %r from the stored matrix"
                        % (face.get("verdict"), verdict))
    if sorted(face.get("alive_families") or []) != alive:
        problems.append("alive_families %r != re-derived %r"
                        % (face.get("alive_families"), alive))
    holds, sentence = digest_claim_holds(alive)
    stored = (face.get("digest_claim") or {})
    if bool(stored.get("holds")) != holds:
        problems.append("digest_claim.holds %r != re-derived %r"
                        % (stored.get("holds"), holds))
    for key, cell in matrix.items():
        if not isinstance(cell, dict) or "ok" not in cell or "verb" not in cell:
            problems.append("cell %s is not a reading" % key)
    stale, stale_why = staleness(face, now=now, max_age_h=max_age_h)
    if problems:
        print("CHECK FAILED (%d):" % len(problems))
        for p in problems:
            print("  - " + p)
        return 3
    if stale:
        print("CHECK " + stale_why)
        return 3
    print("check OK: verdict=%s alive=%s digest_holds=%s (%d cells) | %s"
          % (verdict, alive or "-", holds, len(matrix), stale_why))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = []

    def leg(name, cond, detail=""):
        ok.append(bool(cond))
        print("%-72s %s%s" % (name, "PASS" if cond else "FAIL",
                              "" if cond else "  <- " + str(detail)))

    allok = {"clist_rank|push2|direct": {"ok": True, "verb": "OK"},
             "fflow_daykline|push2|direct": {"ok": True, "verb": "OK"}}
    v, a, w = classify(allok, ["direct"])
    leg("all cells answer -> EGRESS_AVAILABLE", v == "EGRESS_AVAILABLE", v)
    leg("all-answer names both families", a == ["clist_rank", "fflow_daykline"], a)

    split = {"clist_rank|push2|direct": {"ok": True, "verb": "OK"},
             "fflow_daykline|push2|direct": {"ok": False, "verb": "RemoteDisconnected"}}
    v, a, _w = classify(split, ["direct"])
    leg("one family alive, one dead -> PATH_LEVEL_BLOCK", v == "PATH_LEVEL_BLOCK", v)
    leg("path-level names the alive family only", a == ["clist_rank"], a)
    leg("path-level block is what the frozen digest claims",
        digest_claim_holds(a)[0] is True)

    dead = {"clist_rank|push2|direct": {"ok": False, "verb": "RemoteDisconnected"},
            "fflow_daykline|push2|direct": {"ok": False, "verb": "TimeoutError"}}
    v, a, w = classify(dead, ["direct"])
    leg("all cells dead -> EGRESS_LEVEL_BLOCK", v == "EGRESS_LEVEL_BLOCK", v)
    leg("egress-level block has no alive families", a == [], a)
    leg("egress-level block ESCALATES the digest claim",
        digest_claim_holds(a)[0] is False and "ESCALATED" in digest_claim_holds(a)[1])
    leg("egress-level sentence counts the egresses it tried", "1 egress" in w, w)

    v2, _a2, _w2 = classify({}, ["direct"])
    leg("empty matrix -> UNMEASURABLE, never OK", v2 == "UNMEASURABLE", v2)

    dayk = {"fflow_daykline|push2|direct": {"ok": True, "verb": "OK"}}
    leg("daykline answering RETIRES the frozen digest",
        digest_claim_holds(["fflow_daykline"])[1].startswith("RETIRED"))

    # negative control on the classifier itself: flipping one cell must flip the
    # verdict, otherwise the leg above would pass on a constant.
    flipped = dict(dead)
    flipped["stock_get|push2|direct"] = {"ok": True, "verb": "OK"}
    leg("negative control: one live cell changes the verdict",
        classify(flipped, ["direct"])[0] == "PATH_LEVEL_BLOCK")

    # payload shape: the ruler is carried, not re-derived.
    payload = build_payload(matrix=dead, egresses=["direct"],
                            gap=("2026-11-20", "2026-12-04", "10 sessions behind"),
                            digest="research/digests/x.md")
    leg("payload carries the panel gap it did not measure", payload["panel"]["tail"] == "2026-11-20")
    leg("payload names the digest it judged", payload["digest_claim"]["pointer"].endswith(".md"))
    leg("payload verdict matches the classifier", payload["verdict"] == "EGRESS_LEVEL_BLOCK")

    # an unreadable gap face must degrade to None, not to a fake date
    tail, expected, why = read_gap(os.path.join(RES, "_r2503_no_such_face.json"))
    leg("missing lane-truth face -> (None,None,reason)", tail is None and expected is None and bool(why))

    # the reader must parse the lane truth face's real schema (rows/panel.tail),
    # not a shape this file guessed; a reader that silently degrades to "absent"
    # would hide the ten missing sessions behind a parser mismatch.
    import tempfile
    tmp = os.path.join(tempfile.gettempdir(), "_r2503_lane_truth_shape.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"expected": "2026-12-04",
                   "rows": [{"lane": "astock_daily", "panel": {"tail": "2026-12-04"}},
                            {"lane": "moneyflow", "panel": {"tail": "2026-11-20"},
                             "expected": "2026-12-04", "verdict": "SOURCE_DOWN",
                             "why": "panel tail 2026-11-20 < expected 2026-12-04"}]}, f)
    t2, e2, w2 = read_gap(tmp)
    leg("real lane-truth schema parses (rows/panel.tail)",
        (t2, e2) == ("2026-11-20", "2026-12-04"), (t2, e2))
    leg("real lane-truth row carries its own reason", "2026-11-20" in (w2 or ""), w2)
    os.remove(tmp)

    # the gate must be able to say "my reading is old" (r2475 family), and must
    # NOT say it when the panel is already current (that would pay a probe for
    # nothing, r1850).
    now = dt.datetime(2026, 12, 6, 12, 0, 0)
    old_behind = {"generated": "2026-12-05T00:00:00",
                  "panel": {"tail": "2026-11-20", "expected": "2026-12-04"}}
    young_behind = {"generated": "2026-12-06T09:00:00",
                    "panel": {"tail": "2026-11-20", "expected": "2026-12-04"}}
    old_current = {"generated": "2026-12-01T00:00:00",
                   "panel": {"tail": "2026-12-04", "expected": "2026-12-04"}}
    leg("old matrix + panel behind -> STALE", staleness(old_behind, now=now)[0] is True)
    leg("STALE sentence names the age and the distance",
        "36.0h" in staleness(old_behind, now=now)[1])
    leg("young matrix + panel behind -> not stale (reading is current)",
        staleness(young_behind, now=now)[0] is False)
    leg("old matrix + panel current -> not stale (nothing to repair)",
        staleness(old_current, now=now)[0] is False)
    leg("no generated stamp -> STALE (a reading without a clock is not a reading)",
        staleness({"panel": {}}, now=now)[0] is True)

    print("\n%d/%d legs pass" % (sum(ok), len(ok)))
    return 0 if all(ok) else 1


# -------------------------------------------------------------------- main
def run(out_path=OUT):
    egresses = ["direct"] + ["port:%d" % p for p in listening_ports()]
    cells = endpoints()
    matrix = probe_matrix(cells, egresses)
    payload = build_payload(matrix=matrix, egresses=egresses,
                           gap=read_gap(), digest=read_digest_pointer())
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("verdict=%s" % payload["verdict"])
    print("why: %s" % payload["why"])
    print("digest: %s" % payload["digest_claim"]["reading"])
    print("panel: tail=%s expected=%s (%s)"
          % (payload["panel"]["tail"], payload["panel"]["expected"], payload["panel"]["why"]))
    for key in sorted(matrix):
        print("  %-42s %s %6.1fms %s"
              % (key, "OK  " if matrix[key]["ok"] else "FAIL",
                 matrix[key]["ms"], matrix[key]["verb"][:70]))
    print("wrote %s" % os.path.relpath(out_path, ROOT).replace("\\", "/"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run")
    ap.add_argument("--json", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.check or a.cmd == "check":
        return check(a.json or OUT)
    try:
        return run(a.json or OUT)
    except Exception as exc:  # noqa: BLE001
        print("mechanism failure: %s: %s" % (type(exc).__name__, exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
