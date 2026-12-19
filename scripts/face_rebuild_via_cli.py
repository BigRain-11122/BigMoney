"""Price the faces that r2853 could not rebuild: run each producer's own main() into a temp file.

r2851/r2853 answered "does this stale face still print today's numbers?" only for faces whose
producer exposed an in-memory build() entry.  Seven faces were parked as NO_BUILD_ENTRY because
their payload is assembled inside main() and written straight through a file handle.

This lane does not refactor those producers (they are shared faces).  It re-uses their own
entry points two ways:

  cli   -- the producer already accepts --out=<path>; run it and diff against the published face
  shim  -- the producer has no --out; import it under a patched open/json.dump, discard every
           write that would land inside the repo, capture the payload, diff against the face

Both modes leave the tree byte-identical; nothing under results/ is written except this lane's
own face.  diff/strip/cutoff come from harm_face_dry_refresh (r2853) -- imported, not copied.

usage:
  python scripts/face_rebuild_via_cli.py run [--faces=cli|shim|all] [--timeout=600]
  python scripts/face_rebuild_via_cli.py check     # honour r1934: same ruler, or say STALE
  python scripts/face_rebuild_via_cli.py selftest
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "results", "face_rebuild_via_cli.json")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
import harm_face_dry_refresh as H  # noqa: E402  diff_payload / _strip / _cutoff (r2853)

# name -> (producer, mode).  A face is one dict payload written by one script.
FACES = {
    "etf_book_resid_repair": ("scripts/etf_book_resid_repair.py", "cli"),
    "etf_book_class_weight_by_width": ("scripts/etf_book_class_weight_by_width.py", "cli"),
    "etf_book_commodity_floor_attribution":
        ("scripts/etf_book_commodity_floor_attribution.py", "cli"),
    "etf_book_seat_mde": ("scripts/etf_book_seat_mde.py", "shim"),
    "etf_book_width_vol_tradeoff": ("scripts/etf_book_width_vol_tradeoff.py", "shim"),
    "etf_book_capacity_ruler_matrix": ("scripts/etf_book_capacity_ruler_matrix.py", "shim"),
    "etf_book_capacity_production_fills":
        ("scripts/etf_book_capacity_production_fills.py", "shim"),
}

# Runs the producer with every repo write discarded; prints a marker line with what it caught.
SHIM = r'''
import builtins, io, json, os, pathlib, sys, importlib.util
producer, target_rel, root = sys.argv[1], sys.argv[2].replace("\\", "/"), os.path.abspath(sys.argv[3])
out_path = os.path.abspath(sys.argv[4])  # read before sys.argv is handed to the producer's main()
root_n = root.replace("\\", "/").rstrip("/")
real_open, real_dump = builtins.open, json.dump
captured, discarded = {}, []

class _Cap(io.StringIO):
    def __init__(self, name):
        super().__init__()
        self.name = name

def _norm(p):
    try:
        return os.path.abspath(str(p)).replace("\\", "/")
    except Exception:
        return ""

def _writable(mode):
    return any(c in mode for c in "wax+")

def fake_open(file, mode="r", *a, **k):
    if isinstance(file, (str, bytes, os.PathLike)) and _writable(mode):
        n = _norm(file)
        if n.startswith(root_n + "/"):
            rel = n[len(root_n) + 1:]
            if rel == target_rel:
                return _Cap(n)
            if "_rebuild_tmp" not in rel:
                discarded.append(rel)
                return _Cap(n)
    return real_open(file, mode, *a, **k)

def fake_dump(obj, fp=None, **k):
    if isinstance(fp, _Cap):
        if _norm(fp.name).endswith("/" + target_rel):
            captured["payload"] = obj
        return
    if fp is None:
        return real_dump(obj, **k)
    return real_dump(obj, fp, **k)

def fake_write_text(self, data, *a, **k):
    rel = _norm(self)
    if rel.startswith(root_n + "/"):
        r = rel[len(root_n) + 1:]
        if r == target_rel:
            try:
                captured["payload"] = json.loads(data)
            except Exception:
                captured["raw"] = str(data)[:2000]
            return len(str(data))
        discarded.append(r)
        return len(str(data))
    return _real_write_text(self, data, *a, **k)

_real_write_text = pathlib.Path.write_text
builtins.open = fake_open
io.open = fake_open
json.dump = fake_dump
pathlib.Path.write_text = fake_write_text

spec = importlib.util.spec_from_file_location("_shimmed_producer", producer)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
sys.argv = [producer, "run"]
rc = 0
err = None
try:
    import inspect
    try:
        params = inspect.signature(mod.main).parameters.values()
        wants_argv = any(p.default is p.empty and p.kind in (
            p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in params)
    except (TypeError, ValueError):
        wants_argv = False
    out = mod.main(sys.argv) if wants_argv else mod.main()
    if isinstance(out, int):
        rc = out
except SystemExit as e:
    rc = 0 if e.code is None else int(e.code)
except BaseException as e:  # noqa: BLE001 - reported, never swallowed silently
    import traceback
    err = traceback.format_exc(limit=6)[-1200:]

sys.stdout.write("\n__SHIM__" + json.dumps(
    {"has_payload": "payload" in captured, "rc": rc, "discarded": discarded[-8:], "err": err}) + "\n")
if "payload" in captured:
    with real_open(out_path, "w", encoding="utf-8") as fh:
        json.dump(captured["payload"], fh, ensure_ascii=False)
'''


def sha16(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def payload_of(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def moved_scalars(old, fresh):
    """Top-level scalars whose value moved: [published, fresh].  "Changed" is not "how much"."""
    if not isinstance(old, dict) or not isinstance(fresh, dict):
        return {}
    out = {}
    for key in sorted(set(old) & set(fresh)):
        a, b = old[key], fresh[key]
        if (isinstance(a, (int, float, str, bool)) and isinstance(b, (int, float, str, bool))
                and a != b):
            out[key] = [a, b]
    return out


def classify(mode, produced, changed, published_present=True):
    """Verdict for one face. Pure so selftest can pin every branch."""
    if not published_present:
        return "NO_PUBLISHED_FACE"
    if produced is None:
        return "REBUILD_FAILED"
    return "DRIFT" if changed else "NO_DRIFT"


def rebuild_one(name, spec, timeout, tmpdir):
    producer, mode = spec
    face_rel = "results/%s.json" % name
    published_path = os.path.join(ROOT, face_rel)
    published_present = os.path.exists(published_path)
    published = payload_of(published_path) if published_present else None
    pub_before = sha16(published_path) if published_present else "missing"
    captured = os.path.join(tmpdir, name + ".json")
    started = time.time()
    rc, err = None, None
    if mode == "cli":
        cmd = [sys.executable, producer, "run", "--out=" + captured]
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout)
        rc = proc.returncode
        tail = (proc.stderr or proc.stdout).decode("utf-8", "replace")[-600:]
        if not os.path.exists(captured):
            err = "no --out file written; tail=" + tail
    else:
        driver = os.path.join(tmpdir, "_shim_driver.py")
        with open(driver, "w", encoding="utf-8") as fh:
            fh.write(SHIM)
        proc = subprocess.run(
            [sys.executable, driver, producer, face_rel, ROOT, captured],
            cwd=ROOT, capture_output=True, timeout=timeout)
        out = proc.stdout.decode("utf-8", "replace")
        marker = out.rsplit("__SHIM__", 1)[-1].strip() if "__SHIM__" in out else "{}"
        try:
            meta = json.loads(marker)
        except ValueError:
            meta = {"err": out[-600:]}
        rc, err = meta.get("rc"), meta.get("err")
        if not os.path.exists(captured) and not err:
            err = "shim captured no payload; rc=%s discarded=%s" % (rc, meta.get("discarded"))
    fresh = payload_of(captured) if os.path.exists(captured) else None
    changed = H.diff_payload(published, fresh) if fresh is not None else None
    # A lane that prices a face must never rewrite it: if the producer got through, say so loudly.
    pub_after = sha16(published_path) if published_present else "missing"
    if pub_after != pub_before:
        err = "PUBLISHED FACE WAS MODIFIED by %s (%s -> %s)" % (name, pub_before, pub_after)
        fresh, changed = None, None
    return {
        "face": name,
        "mode": mode,
        "producer": producer,
        "published": published_present,
        "rc": rc,
        "secs": round(time.time() - started, 1),
        "verdict": classify(mode, fresh, changed, published_present),
        "changed_keys": changed,
        "moved_scalars": moved_scalars(published, fresh) if fresh is not None else {},
        "cutoff_published": H._cutoff(published),
        "cutoff_fresh": H._cutoff(fresh),
        # r1934: the two things this reading depends on, so check() can reopen the same ruler.
        "producer_sha16": sha16(os.path.join(ROOT, producer)),
        "published_sha16": sha16(published_path) if published_present else "missing",
        "published_untouched": pub_after == pub_before,
        "error": err,
    }


def run(which="all", timeout=600, only=None):
    names = [n for n, (_, m) in FACES.items() if which == "all" or m == which]
    if only:
        wanted = [n.strip() for n in only.split(",") if n.strip()]
        unknown = [n for n in wanted if n not in FACES]
        if unknown:
            print("unknown face(s): %s" % ", ".join(unknown))
            return 2
        names = wanted
    rows, t0 = [], time.time()
    with tempfile.TemporaryDirectory(prefix="face_rebuild_") as tmpdir:
        for name in names:
            try:
                rows.append(rebuild_one(name, FACES[name], timeout, tmpdir))
            except subprocess.TimeoutExpired:
                rows.append({"face": name, "mode": FACES[name][1],
                             "verdict": "REBUILD_FAILED", "error": "timeout %ss" % timeout,
                             "secs": timeout})
    # A partial lane (cli then shim) must not erase what the other lane measured: merge by face.
    merged = {}
    if os.path.exists(FACE):
        try:
            for row in payload_of(FACE).get("rows", []):
                if row.get("face") in FACES:
                    merged[row["face"]] = row
        except ValueError:
            merged = {}
    for row in rows:
        merged[row["face"]] = row
    rows = [merged[n] for n in FACES if n in merged]
    out = {
        "kind": "face_rebuild_via_cli",
        "script": "scripts/face_rebuild_via_cli.py",
        "question": ("r2853 parked seven faces as NO_BUILD_ENTRY; can their own entry points be "
                     "run into a temp file and diffed against what readers see today?"),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "lane": which if not only else "only:" + only,
        "n_faces": len(rows),
        "n_drift": sum(1 for r in rows if r["verdict"] == "DRIFT"),
        "n_no_drift": sum(1 for r in rows if r["verdict"] == "NO_DRIFT"),
        "n_failed": sum(1 for r in rows if r["verdict"] in ("REBUILD_FAILED", "NO_PUBLISHED_FACE")),
        "elapsed_sec": round(time.time() - t0, 1),
        "rows": rows,
    }
    with open(FACE, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    for r in rows:
        print("%-44s %-13s %-6s %5ss %s" % (
            r["face"], r["verdict"], r.get("mode"), r.get("secs"),
            (r.get("changed_keys") or [])[:6]))
    print("verdict drift=%d no_drift=%d failed=%d elapsed=%.1fs -> %s" % (
        out["n_drift"], out["n_no_drift"], out["n_failed"], out["elapsed_sec"],
        os.path.relpath(FACE, ROOT)))
    return 0 if out["n_failed"] == 0 else 1


def check(path=FACE):
    """The lane is a measurement of two moving objects: the producer and the published face.
    If either moved, the reading is stale -- same ruler, reopened (r1934)."""
    if not os.path.exists(path):
        print("STALE face missing %s" % path)
        return 3
    face = payload_of(path)
    stale = []
    for row in face.get("rows", []):
        name = row["face"]
        producer = os.path.join(ROOT, row.get("producer", ""))
        if not row.get("producer") or not os.path.exists(producer):
            stale.append("%s: producer missing" % name)
            continue
        if sha16(producer) != row.get("producer_sha16"):
            stale.append("%s: producer changed" % name)
            continue
        pub = os.path.join(ROOT, "results", name + ".json")
        cur = sha16(pub) if os.path.exists(pub) else "missing"
        if cur != row.get("published_sha16"):
            stale.append("%s: published face changed (%s -> %s)"
                         % (name, row.get("published_sha16"), cur))
    print(("STALE inputs moved: " + "; ".join(stale)) if stale
          else "CHECK_OK faces=%d drift=%d no_drift=%d"
          % (face.get("n_faces", 0), face.get("n_drift", 0), face.get("n_no_drift", 0)))
    return 3 if stale else 0


def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    a = {"cagr": 0.12, "asof": "2026-12-01"}
    leg("L1 same payload -> no change", H.diff_payload(a, dict(a)) == [])
    leg("L2 moved reading -> key named",
        H.diff_payload(a, {"cagr": 0.11, "asof": "2026-12-01"}) == ["cagr"])
    leg("L3 wall-clock key dropped",
        H.diff_payload({"x": 1, "generated": "a"}, {"x": 1, "generated": "b"}) == [])
    leg("L4 new key counts", H.diff_payload({"x": 1}, {"x": 1, "y": 2}) == ["y"])
    leg("L5 scalar root compares", H.diff_payload(1, 2) == ["<root>"])
    leg("L6 non-dict equal -> None (r2853 ruler's no-change word)", H.diff_payload([1, 2], [1, 2]) is None)
    leg("L7 classify drift", classify("cli", {}, ["cagr"]) == "DRIFT")
    leg("L8 classify no drift", classify("cli", {}, []) == "NO_DRIFT")
    leg("L9 failed rebuild never reads as clean", classify("cli", None, None) == "REBUILD_FAILED")
    leg("L10 missing published face is its own word",
        classify("shim", {}, [], False) == "NO_PUBLISHED_FACE")
    leg("L11 every face points at a real producer",
        all(os.path.exists(os.path.join(ROOT, p)) for p, _ in FACES.values()))
    leg("L12 every face has a published file on disk",
        all(os.path.exists(os.path.join(ROOT, "results", n + ".json")) for n in FACES))
    leg("L13 cli faces are the ones with --out in their usage",
        all("--out" in open(os.path.join(ROOT, p), encoding="utf-8").read()
            for p, m in FACES.values() if m == "cli"))
    leg("L14 shim never assumed for a face that already declares --out",
        all("--out=" not in open(os.path.join(ROOT, p), encoding="utf-8").read()
            for p, m in FACES.values() if m == "shim"))
    leg("L15 cutoff reads only scalar fields",
        H._cutoff({"evidence_cutoff": {"a": 1}}) is None and H._cutoff({"asof": "d"}) == "d")
    leg("L16 unknown subcommand exits 2", main(["x"]) == 2)
    leg("L17 moved scalars carry both sides, lists ignored",
        moved_scalars({"a": 1, "b": [1]}, {"a": 2, "b": [2]}) == {"a": [1, 2]})
    bad = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print("%-52s %s" % (n, "ok" if ok else "FAIL"))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if not argv else 2
    cmd, args = argv[0], argv[1:]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd != "run":
        print("unknown command %r (run|check|selftest)" % cmd)
        return 2
    which, timeout, only = "all", 600, None
    for a in args:
        if a.startswith("--faces="):
            which = a.split("=", 1)[1]
        elif a.startswith("--timeout="):
            timeout = int(float(a.split("=", 1)[1]))
        elif a.startswith("--only="):
            only = a.split("=", 1)[1]
    if which not in ("all", "cli", "shim"):
        print("--faces must be all|cli|shim")
        return 2
    return run(which, timeout, only)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
