"""Heartbeat timestamp integrity audit -- one face that names every broken clock on the fleet.

Why this exists
---------------
``Tools/heartbeat_write.py`` guards the heartbeat face with

    def _iso_t(ts):
        return isinstance(ts, str) and "T" in ts and len(ts) >= 19

which accepts ``2026-11-30T01:43:5708:00`` (the ``+`` between the seconds and
the UTC offset was dropped by some writer) and accepts a bare
``2026-11-30T01:43:57`` with no offset at all.  Both then reach readers:

* the concatenated form raises ``ValueError`` in ``datetime.fromisoformat`` --
  any age computation that swallows the exception reports "no age", which reads
  like "fresh" (the r98 family: silence read as clean);
* the offset-less form parses into a *naive* datetime, so subtracting it from an
  aware one raises ``TypeError`` -- again at the consumer, not at the writer.

The writer's invariant is therefore one character too permissive.  This face
does not repair the writer (that is a shared file); it measures the result and
names the machine, the field and the value, so a repair round has a target and a
standing negative control.

Contract
--------
* Read-only over ``fleet/machines/*.json``.  Writes only its own result face.
* ``--strict`` (default on): an ISO field must match
  ``YYYY-MM-DDTHH:MM:SS[.ffffff](+HH:MM|Z)`` *and* parse with a non-None tzinfo.
* rc 0 = every field on every machine is clean; rc 3 = at least one broken or
  missing field (the face is still written, the verdict says what is wrong);
  rc 2 = mechanical failure (cannot list the directory, cannot parse a file).
* ``--selftest`` runs eight offline legs, two of which are the live evidence
  samples, so the guard is proven to fail on the shape it is meant to catch.
"""
import argparse
import io
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MACHINES = os.path.join(ROOT, "fleet", "machines")
OUT = os.path.join(ROOT, "results", "_heartbeat_ts_audit.bm-c.json")
TZ = timezone(timedelta(hours=8))

ISO_FIELDS = ("ts", "last_seen", "clock_read")
EPOCH_FIELD = "heartbeat_epoch_utc"
REQUIRED = ISO_FIELDS + (EPOCH_FIELD,)

# The shape the writers are supposed to emit: seconds (optional fraction) plus
# an explicit UTC offset.  This is deliberately stricter than pd/fromisoformat.
STRICT_ISO = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?([+-]\d{2}:\d{2}|Z)$")

# Writers can read the clock before the probe and write after it; two hours of
# slack keeps a slow closeout from tripping the cross-check without hiding a
# genuinely stale pair.
EPOCH_SLACK_S = 7200


def _now():
    return datetime.now(TZ)


def _parse_iso(v):
    """Return (datetime, why, severity).

    Two severities, because they cost different things:

    * ``fatal`` -- the value cannot be read as an aware instant, so every
      consumer either raises or silently drops the age (r98 family);
    * ``drift`` -- it parses fine but the offset is not written ``+HH:MM``
      (``+0800`` has been seen on this face), which is a consistency defect,
      not a broken clock.  Folding the two into one red is how a permanent red
      trains readers to ignore real ones (r1789).
    """
    if not isinstance(v, str):
        return None, "not a string (%s)" % type(v).__name__, "fatal"
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except Exception as ex:
        return None, "fromisoformat refused it: %s" % str(ex)[:80], "fatal"
    if d.tzinfo is None:
        return None, ("parsed as naive (no UTC offset) -- subtracting it from an "
                      "aware clock raises"), "fatal"
    if not STRICT_ISO.match(v):
        return d, "offset is not written +HH:MM (shape drift, still parseable)", "drift"
    return d, None, None


def audit_machine(path):
    """Return one row: what this machine's heartbeat says and what is broken."""
    name = os.path.basename(path)[:-5]
    try:
        rel = os.path.relpath(path, ROOT).replace("\\", "/")
    except ValueError:
        # selftest fixtures live on another mount; relpath refuses across drives
        rel = path.replace("\\", "/")
    row = {"machine": name, "path": rel,
           "status": "CLEAN", "problems": [], "fields": {}}
    try:
        with io.open(path, encoding="utf-8") as fh:
            hb = json.load(fh)
    except Exception as ex:
        row["status"] = "UNREADABLE"
        row["problems"].append({"field": "*", "value": None,
                                "why": "cannot parse file: %s" % str(ex)[:120]})
        return row
    if not isinstance(hb, dict):
        row["status"] = "UNREADABLE"
        row["problems"].append({"field": "*", "value": None, "why": "top level is not an object"})
        return row

    stamped = {}
    for f in REQUIRED:
        if f not in hb:
            row["problems"].append({"field": f, "value": None, "why": "missing"})
            continue
        v = hb[f]
        row["fields"][f] = v if not isinstance(v, str) or len(v) <= 40 else v[:40] + "..."
        if f == EPOCH_FIELD:
            if isinstance(v, bool) or not isinstance(v, int):
                row["problems"].append({
                    "field": f, "value": v,
                    "why": "must be a JSON int (R170/R178); got %s" % type(v).__name__})
            else:
                stamped[f] = v
            continue
        d, why, sev = _parse_iso(v)
        if why:
            row["problems"].append({"field": f, "value": v, "why": why, "severity": sev})
        else:
            stamped[f] = d

    # Cross-check: the wall clock and the epoch are the same instant.
    if "ts" in stamped and EPOCH_FIELD in stamped:
        try:
            ts = stamped["ts"]
            ep = datetime.fromtimestamp(stamped[EPOCH_FIELD], tz=timezone.utc)
            delta = abs((ts - ep).total_seconds())
            row["ts_minus_epoch_s"] = int(delta)
            if delta > EPOCH_SLACK_S:
                row["problems"].append({
                    "field": "ts~%s" % EPOCH_FIELD,
                    "value": "%s vs %s" % (row["fields"].get("ts"), row["fields"].get(EPOCH_FIELD)),
                    "why": "wall clock and epoch differ by %d s (> %d s)" % (delta, EPOCH_SLACK_S)})
        except Exception as ex:
            row["problems"].append({"field": "ts~" + EPOCH_FIELD, "value": None,
                                    "why": "cannot compare: %s" % str(ex)[:80]})

    # Age is informational: a silent machine is a fleet fact, not a format bug.
    if isinstance(stamped.get("ts"), datetime):
        row["age_min"] = int((_now() - stamped["ts"]).total_seconds() // 60)

    if any(p["why"] == "missing" for p in row["problems"]) and \
            not any(p["why"] != "missing" for p in row["problems"]):
        row["status"] = "INCOMPLETE"
    elif any(p.get("severity") == "fatal" or p["why"] != "missing" and p.get("severity") is None
             for p in row["problems"]):
        row["status"] = "BROKEN"
    elif row["problems"]:
        row["status"] = "DRIFTED"
    return row


def build(machines_dir=MACHINES):
    faces = []
    try:
        names = sorted(n for n in os.listdir(machines_dir) if n.endswith(".json"))
    except Exception as ex:
        return {"verdict": "AUDIT_FAILED", "error": str(ex)[:160]}, 2
    for n in names:
        faces.append(audit_machine(os.path.join(machines_dir, n)))

    broken = [f for f in faces if f["status"] == "BROKEN"]
    incomplete = [f for f in faces if f["status"] == "INCOMPLETE"]
    drifted = [f for f in faces if f["status"] == "DRIFTED"]
    unreadable = [f for f in faces if f["status"] == "UNREADABLE"]
    verdict = "ALL_CLEAN"
    if unreadable:
        verdict = "MACHINES_UNREADABLE"
    elif broken:
        verdict = "BROKEN_TIMESTAMPS"
    elif incomplete:
        verdict = "FIELDS_MISSING"
    elif drifted:
        verdict = "FORMAT_DRIFT"

    face = {
        "generated": _now().isoformat(timespec="seconds"),
        "evidence_cutoff": _now().strftime("%Y-%m-%d"),
        "machine": "bm-c",
        "verdict": verdict,
        "machines_scanned": len(faces),
        "counts": {"clean": len(faces) - len(broken) - len(incomplete) - len(drifted) - len(unreadable),
                   "broken": len(broken), "incomplete": len(incomplete),
                   "drifted": len(drifted), "unreadable": len(unreadable)},
        "faces": faces,
        "guard_hole": {
            "where": "Tools/heartbeat_write.py::_iso_t",
            "rule_now": "isinstance(ts,str) and 'T' in ts and len(ts)>=19",
            "passes_but_should_not": [
                "2026-11-30T01:43:5708:00  (offset sign dropped -> fromisoformat ValueError)",
                "2026-11-30T01:43:57        (no offset -> naive datetime -> TypeError on subtraction)"],
            "suggested_rule": "STRICT_ISO from Tools/heartbeat_ts_audit.py (offset required, tzinfo non-None)",
        },
    }
    return face, (0 if verdict == "ALL_CLEAN" else 3)


def _write(face):
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, OUT)


def selftest():
    import tempfile
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    def mk(files):
        d = tempfile.mkdtemp(prefix="hbts_")
        for fn, body in files.items():
            with io.open(os.path.join(d, fn), "w", encoding="utf-8") as fh:
                json.dump(body, fh, ensure_ascii=False)
        return d

    good = {"ts": "2026-11-30T01:43:57+08:00", "last_seen": "2026-11-30T01:43:57+08:00",
            "clock_read": "2026-11-30T01:43:57+08:00", "heartbeat_epoch_utc": 1795974237}
    f, rc = build(mk({"bm-x.json": dict(good)}))
    leg("L1 a well-formed heartbeat is CLEAN", f["verdict"] == "ALL_CLEAN" and rc == 0, f["verdict"])

    bad = dict(good, ts="2026-11-30T01:43:5708:00")
    f, rc = build(mk({"bm-x.json": bad}))
    leg("L2 the live evidence sample (dropped '+') is BROKEN",
        f["verdict"] == "BROKEN_TIMESTAMPS" and rc == 3, f["verdict"])

    naive = dict(good, clock_read="2026-11-30T01:43:57")
    f, rc = build(mk({"bm-x.json": naive}))
    leg("L3 an offset-less clock is BROKEN (naive -> TypeError downstream)",
        f["verdict"] == "BROKEN_TIMESTAMPS" and rc == 3, f["verdict"])

    strep = dict(good, heartbeat_epoch_utc="1795974237")
    f, rc = build(mk({"bm-x.json": strep}))
    leg("L4 an epoch written as a string is BROKEN", f["verdict"] == "BROKEN_TIMESTAMPS", f["verdict"])

    nosep = dict(good, ts="2026-11-30T00:41:22+0800")
    f, rc = build(mk({"bm-x.json": nosep}))
    leg("L4b an offset written +0800 is DRIFT not BROKEN (it still parses)",
        f["verdict"] == "FORMAT_DRIFT" and f["faces"][0]["status"] == "DRIFTED", f["verdict"])

    drift = dict(good, heartbeat_epoch_utc=1795974237 - 10 * 86400)
    f, rc = build(mk({"bm-x.json": drift}))
    leg("L5 a clock 10 days off its epoch is named",
        any(p["field"].startswith("ts~") for p in f["faces"][0]["problems"]), f["verdict"])

    miss = {k: v for k, v in good.items() if k != "last_seen"}
    f, rc = build(mk({"bm-x.json": miss}))
    leg("L6 a missing field is INCOMPLETE not CLEAN", f["verdict"] == "FIELDS_MISSING", f["verdict"])

    empty = tempfile.mkdtemp(prefix="hbts_empty_")
    f, rc = build(empty)
    leg("L7 an empty directory does not crash and reports CLEAN", f["verdict"] == "ALL_CLEAN", f["verdict"])

    before = io.open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else None
    build(mk({"bm-x.json": dict(good)}))
    after = io.open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else None
    leg("L8 build() is read-only (never writes the result face)", before == after)

    width = max(len(n) for n, _, _ in legs)
    for n, ok, detail in legs:
        print("PASS %-*s | %s" % (width, n, detail) if ok else "FAIL %-*s | %s" % (width, n, detail))
    passed = sum(1 for _, ok, _ in legs if ok)
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--write", action="store_true", help="write results/_heartbeat_ts_audit.bm-c.json")
    ap.add_argument("--json", action="store_true", help="print the face")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    face, rc = build()
    if a.write:
        _write(face)
    if a.json:
        print(json.dumps(face, ensure_ascii=False, indent=1))
    else:
        print("heartbeat-ts-audit %s machines=%d clean=%d broken=%d incomplete=%d drifted=%d unreadable=%d"
              % (face["verdict"], face["machines_scanned"], face["counts"]["clean"],
                 face["counts"]["broken"], face["counts"]["incomplete"],
                 face["counts"]["drifted"], face["counts"]["unreadable"]))
        for f in face["faces"]:
            if f["status"] != "CLEAN":
                for p in f["problems"]:
                    print("  %s %s = %r : %s" % (f["machine"], p["field"], p["value"], p["why"]))
    return rc


if __name__ == "__main__":
    sys.exit(main())
