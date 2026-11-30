"""Which published faces no longer agree with the tree -- asked of the faces themselves.

r2331 changed the panel boundary: `etf_composite_pf.build_panel()` now refuses any file
stem that is not a live six-digit code, so the dated slice `510880_t73.csv` stopped
entering the cross-section. That is one edit to one shared module, and 202 committed
scripts import it. The round could only say the chain's five legs had been re-derived and
that "faces with their own parity legs will name themselves on the next check" -- which is
a promise, not a measurement, and nobody had ever run that promise as a family.

This face keeps the promise instead of restating it. It does not guess staleness from
mtimes (r1311's neighbour: a face can be rewritten and still be right, and a face can sit
untouched and be wrong). It asks each consumer's OWN `check` subcommand -- the one piece of
code that knows what that face was derived from -- and classifies the answer by that
script's own words:

  ok       rc 0                     the face still reproduces from what is on disk
  stale    rc 3 + STALE / face missing   the input moved; this face needs a re-derive
  failed   rc 3 without those words  a real defect in that script, not data drift
  timeout  the check did not answer inside the frozen per-script budget
  no_check the script imports the panel but has no check branch at all (a gap, counted)

The r1850 distinction is load-bearing: only "STALE" and "face missing" may be read as
drift, because that is the contract `Tools/s6_chain_bmc.py` pays a re-derive on. An rc3
that says anything else is reported as a defect and never sent to the refresher.

What this face cannot do, printed on the face rather than left for a reader to assume:
a face whose consumer list is clean is NOT proven fresh -- `check` only proves the face
agrees with its inputs as that script understands them, and 123 importers have no check
branch to ask. The coverage numbers are published for exactly that reason.

Usage:
    python scripts/panel_consumer_staleness.py run       # ~2-7 min, one subprocess per face
    python scripts/panel_consumer_staleness.py check     # cheap: is this census still about this tree
    python scripts/panel_consumer_staleness.py selftest
"""
from __future__ import annotations

import concurrent.futures as futures
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
DAILY = os.path.join(ROOT, "data", "daily")
OUT_JSON = os.path.join(ROOT, "results", "panel_consumer_staleness.json")
OUT_MD = os.path.join(ROOT, "results", "panel_consumer_staleness.md")
PANEL_MODULE = os.path.join(ROOT, "scripts", "etf_composite_pf.py")

PANEL_TOKEN = "etf_composite_pf"
# a script can be asked for a check verdict three ways in this tree; all three are opt-in
CHECK_MARKERS = (
    re.compile(r"""==\s*["']check["']"""),
    re.compile(r"""["']check["']\s+in\s"""),
    re.compile(r"""choices\s*=\s*\[[^\]]*["']check["']"""),
)
# r1850: these are the only two phrasings the chain is allowed to pay a re-derive on
DRIFT_WORDS = ("stale", "face missing")
PER_CHECK_SEC = 45          # frozen: a check that needs longer is not a cheap check
MAX_TOTAL_SEC = 480         # frozen: the family walk gives up and prints its coverage
WORKERS = 6
SCHEMA = "panel_consumer_staleness/v1"


# ------------------------------------------------------------------ discovery

def scan_dir(path=SCRIPTS):
    """Committed scripts that import the panel builder, split by whether they can be asked."""
    out = []
    for name in sorted(os.listdir(path)):
        if not name.endswith(".py") or name.startswith("_"):
            continue
        if name == os.path.basename(__file__):      # a census that judges itself is noise
            continue
        p = os.path.join(path, name)
        try:
            text = io.open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if PANEL_TOKEN not in text:
            continue
        asked = any(m.search(text) for m in CHECK_MARKERS)
        out.append({"script": "scripts/" + name, "with_check": asked})
    return out


def chain_mentions(path=None):
    """Script paths the chain names at all. Writer-vs-reader is Tools/chain_writer_audit.py's
    question, not this one: here it only separates 'a leg names this script' from 'nothing
    in the chain has ever heard of it'."""
    path = path or os.path.join(ROOT, "Tools", "s6_chain_bmc.py")
    try:
        text = io.open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return set()
    return set(re.findall(r"scripts/([A-Za-z0-9_\-]+)\.py", text))


def module_digest(path=PANEL_MODULE):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ------------------------------------------------------------------ the tier-1 panel

def daily_lane_tail(path=DAILY):
    """The lane's own frontier: max last-bar across the price files named like instruments.

    Read from the files, never from a face that this census might be asked to judge.
    """
    pat = re.compile(r"^((?:sh|sz)?\d{6})\.csv$")
    tail, n = "", 0
    for name in os.listdir(path):
        if not pat.match(name):
            continue
        n += 1
        p = os.path.join(path, name)
        try:
            with open(p, "rb") as f:
                f.seek(0, os.SEEK_END)
                back = min(f.tell(), 4096)
                f.seek(-back, os.SEEK_END)
                chunk = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        for line in reversed(chunk.splitlines()):
            d = line.split(",")[0].strip()
            if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                tail = max(tail, d)
                break
    return tail, n


# ------------------------------------------------------------------ one consumer

def classify(rc, text):
    """rc 0 = the face reproduces; rc!=0 with a contract word = drift; anything else is a
    face that failed without telling the chain why (r1850: the chain pays a re-derive only
    on 'STALE' / 'face missing', so an unlabeled failure is never healed)."""
    low = (text or "").lower()
    word = next((w for w in DRIFT_WORDS if w in low), "")
    if rc == 0:
        return ("stale" if word else "ok"), word
    return ("stale" if word else "unlabeled"), word


def naming_line(text):
    """The sentence a reader needs. Drift wording first; otherwise the last thing the
    process actually said, so a defect is never reported as a blank (r2226 family)."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    for line in lines:
        low = line.lower()
        if any(w in low for w in DRIFT_WORDS):
            return line[:200]
    for line in reversed(lines):
        if not line.startswith("Traceback") and "File \"" not in line:
            return line[:200]
    return lines[-1][:200] if lines else ""


def _decode(raw):
    """A child's stdout is encoded with ITS console code page, not ours. Windows children
    print GBK, so decoding UTF-8 only turns a Chinese drift sentence into mojibake -- and
    a mojibake sentence cannot be read by a person or matched by a word (r2226's cousin)."""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def ask(script, budget_left, chain_set=()):
    """Run one consumer's own check. Returns a record; never raises."""
    t0 = time.time()
    rec = {"script": script, "rc": None, "sec": 0.0, "bucket": "", "word": "", "line": "",
           "named_by_chain": os.path.basename(script)[:-3] in chain_set}
    if budget_left <= 0:
        rec.update(bucket="not_covered", word="budget", line="family walk hit MAX_TOTAL_SEC")
        return rec
    try:
        p = subprocess.run([sys.executable, script, "check"], cwd=ROOT,
                           capture_output=True, timeout=min(PER_CHECK_SEC, budget_left))
        out = _decode(p.stdout or b"") + "\n" + _decode(p.stderr or b"")
        bucket, word = classify(p.returncode, out)
        rec.update(rc=p.returncode, bucket=bucket, word=word, line=naming_line(out))
    except subprocess.TimeoutExpired:
        rec.update(bucket="timeout", word="timeout",
                   line="no answer in %ds (a check that costs a run)" % PER_CHECK_SEC)
    except Exception as e:                      # noqa: BLE001 - a crash is a finding, not a stop
        rec.update(bucket="unlabeled", word="exception",
                   line=("%s: %s" % (type(e).__name__, e))[:200])
    rec["sec"] = round(time.time() - t0, 1)
    return rec


# ------------------------------------------------------------------ derive

def derive():
    consumers = scan_dir()
    asked = [c["script"] for c in consumers if c["with_check"]]
    tail, n_files = daily_lane_tail()
    chain_set = chain_mentions()
    started = time.time()
    rows = []
    with futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {}
        for s in asked:
            left = MAX_TOTAL_SEC - (time.time() - started)
            futs[ex.submit(ask, s, left, chain_set)] = s
        for f in futures.as_completed(futs):
            rows.append(f.result())
    rows.sort(key=lambda r: r["script"])

    buckets = {}
    for r in rows:
        buckets[r["bucket"]] = buckets.get(r["bucket"], 0) + 1

    stale = [r for r in rows if r["bucket"] == "stale"]
    unlabeled = [r for r in rows if r["bucket"] == "unlabeled"]
    slow = [r for r in rows if r["bucket"] in ("timeout", "not_covered")]
    if unlabeled:
        verdict = "UNLABELED_DRIFT_OR_DEFECT:%d" % len(unlabeled)
    elif stale:
        verdict = "NEEDS_REDERIVE:%d" % len(stale)
    elif slow:
        verdict = "INCOMPLETE_COVERAGE"
    else:
        verdict = "ALL_ASKED_FACES_AGREE"

    face = {
        "schema": SCHEMA,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "generated_epoch": int(time.time()),
        "evidence_cutoff": tail,
        "daily_lane_tail": tail,
        "n_daily_files": n_files,
        "panel_module": {"path": "scripts/etf_composite_pf.py", "sha256": module_digest()},
        "coverage": {
            "consumers_scanned": len(consumers),
            "consumers_with_check": len(asked),
            "consumers_without_check": len(consumers) - len(asked),
            "asked_and_answered": sum(1 for r in rows if r["bucket"] in ("ok", "stale", "unlabeled")),
            "stale_named_by_a_chain_leg": sum(1 for r in stale if r["named_by_chain"]),
            "unlabeled_named_by_a_chain_leg": sum(1 for r in unlabeled if r["named_by_chain"]),
            "elapsed_sec": round(time.time() - started, 1),
            "per_check_budget_sec": PER_CHECK_SEC,
            "total_budget_sec": MAX_TOTAL_SEC,
        },
        "buckets": buckets,
        "stale": stale,
        "unlabeled": unlabeled,
        "timeout": slow,
        "not_asked": [c["script"] for c in consumers if not c["with_check"]],
        "how_to_heal": "for each stale row: `python <script> run` (no arguments beyond run); "
                       "for each unlabeled row the check must be made to say STALE first, "
                       "otherwise Tools/s6_chain_bmc.py run_leg will never pay the re-derive (r1850)",
        "limits": [
            "a consumer with no check branch cannot be judged here at all (counted as consumers_without_check)",
            "check proves a face agrees with its inputs as that script understands them; it does not prove the science",
            "only rc3 carrying 'STALE' or 'face missing' is read as drift (r1850); other rc3 is printed as unlabeled, not as a defect verdict",
            "named_by_chain only means the chain text mentions that script; whether it is named as a reader or a writer is Tools/chain_writer_audit.py's question",
            "budget-capped entries are printed as timeout/not_covered rather than dropped silently",
        ],
        "verdict": verdict,
    }
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    render_md(face)
    return face


def render_md(face):
    lines = ["<!-- marker:panel_consumer_staleness -->", "",
             "# Panel consumers, asked whether they still agree with the tree", "",
             "- generated: %s" % face["generated"],
             "- evidence_cutoff (daily lane tail): %s across %d files"
             % (face["evidence_cutoff"], face["n_daily_files"]),
             "- panel module sha256: `%s`" % face["panel_module"]["sha256"][:16],
             "- verdict: **%s**" % face["verdict"], "",
             "## Coverage", "",
             "| consumers that import the panel | %d |" % face["coverage"]["consumers_scanned"],
             "|---|---|",
             "| ... and expose a `check` | %d |" % face["coverage"]["consumers_with_check"],
             "| ... answered | %d |" % face["coverage"]["asked_and_answered"],
             "| ... with no `check` to ask | %d |" % face["coverage"]["consumers_without_check"],
             "| elapsed | %.1fs |" % face["coverage"]["elapsed_sec"], "",
             "## Buckets", ""]
    for k in sorted(face["buckets"]):
        lines.append("- **%s**: %d" % (k, face["buckets"][k]))
    for title, key in (("Needs a re-derive (rc3 + STALE/face missing)", "stale"),
                       ("Failed without saying why (rc3, no contract word) -- the chain will never heal these", "unlabeled"),
                       ("No answer inside the budget", "timeout")):
        rows = face[key]
        lines += ["", "### %s -- %d" % (title, len(rows)), ""]
        if not rows:
            lines.append("_none_")
            continue
        for r in rows:
            lines.append("- `%s` rc=%s %ss chain-named=%s -- %s"
                         % (r["script"], r["rc"], r["sec"],
                            "yes" if r.get("named_by_chain") else "no",
                            r["line"] or r["word"]))
    lines += ["", "## What this face does not prove", ""]
    for lim in face["limits"]:
        lines.append("- %s" % lim)
    lines.append("")
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ------------------------------------------------------------------ check (cheap)

def _frame(path=None):
    path = path or OUT_JSON
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def check(path=None, scripts_dir=None, daily_dir=None):
    """Is this census still about this tree? Cheap and deliberately so.

    Cheap means it cannot re-run 79 subprocesses. It asks the two things that are free:
    did the panel module change under the census, and did the lane advance past the tail
    the census was taken on. A consumer that changed its own script is caught too. What
    it cannot see -- a face that went stale without any of those three moving -- is
    printed as the face's own limit rather than pretended away (r1935).
    """
    try:
        face = _frame(path)
    except Exception as e:                       # noqa: BLE001
        print("STALE: face missing or unreadable (%s)" % e)
        return 3
    problems = []
    want = face.get("panel_module", {}).get("sha256", "")
    try:
        if module_digest(os.path.join(ROOT, "scripts", "etf_composite_pf.py")) != want:
            problems.append("the panel module changed under this census")
    except OSError as e:
        problems.append("panel module unreadable (%s)" % e)
    tail, _ = daily_lane_tail(daily_dir or DAILY)
    if tail != face.get("daily_lane_tail"):
        problems.append("daily lane moved: census says %s, disk says %s"
                        % (face.get("daily_lane_tail"), tail))
    sd = scripts_dir or SCRIPTS
    stamp = face.get("generated_epoch", 0)
    newer = []
    for c in scan_dir(sd):
        try:
            if os.path.getmtime(os.path.join(ROOT, c["script"])) > stamp + 1:
                newer.append(c["script"])
        except OSError:
            continue
    if newer:
        problems.append("%d consumer script(s) changed after this census: %s"
                        % (len(newer), ", ".join(newer[:3])))

    counts = face.get("buckets") or {}
    listed = (len(face.get("stale") or []) + len(face.get("unlabeled") or [])
              + len(face.get("timeout") or []))
    if listed != sum(v for k, v in counts.items() if k != "ok"):
        problems.append("face lists %d non-ok rows but its bucket table says %d"
                        % (listed, sum(v for k, v in counts.items() if k != "ok")))

    if problems:
        print("STALE: " + "; ".join(problems))
        return 3
    print("CHECK OK: %s -- %d asked, %d stale, %d unlabeled, lane tail %s"
          % (face.get("verdict", "?"),
             (face.get("coverage") or {}).get("consumers_with_check", 0),
             len(face.get("stale") or []), len(face.get("unlabeled") or []),
             face.get("daily_lane_tail")))
    return 0


# ------------------------------------------------------------------ selftest

def selftest():
    fails, legs = [], 0
    def leg(name, ok):
        nonlocal legs
        legs += 1
        if not ok:
            fails.append(name)

    leg("stale words + rc3 read as drift",
        classify(3, "STALE: panel 2026-11-27 behind daily lane 2026-11-30")[0] == "stale")
    leg("face missing also reads as drift",
        classify(3, "face missing: results/x.json")[0] == "stale")
    leg("an unrelated rc3 is unlabeled, never drift",
        classify(3, "KeyError: 'k_now'")[0] == "unlabeled")
    leg("rc0 with no drift word is ok", classify(0, "CHECK OK 13/13")[0] == "ok")
    leg("a drift word beats rc0 (do not read a stale face as clean)",
        classify(0, "STALE: inputs moved")[0] == "stale")
    leg("naming_line quotes the drift sentence",
        "STALE" in naming_line("noise\nSTALE: x moved\nmore"))
    leg("an unlabeled failure quotes its last real line, never a blank or a traceback frame",
        naming_line("Traceback (most recent call last):\n  File \"x.py\", line 3\n"
                    "SystemExit: 1") == "SystemExit: 1")
    leg("a GBK child sentence survives decoding (mojibake would hide the drift)",
        "陈旧面" in _decode("陈旧面：先跑 run".encode("gbk")))

    # discovery: only scripts that import the panel, and only those that can be asked
    tmp = os.path.join(ROOT, "results", "_selftest_consumers")
    try:
        os.makedirs(tmp, exist_ok=True)
        io.open(os.path.join(tmp, "asks.py"), "w", encoding="utf-8").write(
            "import etf_composite_pf\nif sys.argv[1] == 'check': pass\n")
        io.open(os.path.join(tmp, "silent.py"), "w", encoding="utf-8").write(
            "import etf_composite_pf\nprint('run only')\n")
        io.open(os.path.join(tmp, "other.py"), "w", encoding="utf-8").write(
            "import nothing\n")
        found = {c["script"]: c["with_check"] for c in scan_dir(tmp)}
        leg("discovery keeps the panel importer that can be asked",
            found.get("scripts/asks.py") is True)
        leg("discovery keeps the silent importer, flagged as not askable",
            found.get("scripts/silent.py") is False)
        leg("discovery drops a script that does not import the panel",
            "scripts/other.py" not in found)

        # check(): a self-consistent face passes, a moved tail fails, a lying bucket table fails
        face = {"schema": SCHEMA, "generated_epoch": int(time.time()),
                "panel_module": {"sha256": module_digest()},
                "daily_lane_tail": daily_lane_tail()[0],
                "buckets": {"ok": 1, "stale": 1}, "stale": [{"script": "x"}],
                "unlabeled": [], "timeout": []}
        fp = os.path.join(tmp, "face.json")
        json.dump(face, io.open(fp, "w", encoding="utf-8"))
        leg("check passes a face that still describes this tree",
            check(fp, scripts_dir=tmp) == 0)
        bad = dict(face); bad["daily_lane_tail"] = "1999-01-01"
        json.dump(bad, io.open(fp, "w", encoding="utf-8"))
        leg("check goes STALE when the lane moved past the tail it was taken on",
            check(fp, scripts_dir=tmp) == 3)
        bad2 = dict(face); bad2["buckets"] = {"ok": 1, "stale": 0}
        json.dump(bad2, io.open(fp, "w", encoding="utf-8"))
        leg("check fails a face whose bucket table contradicts its own rows",
            check(fp, scripts_dir=tmp) == 3)
        bad3 = dict(face); bad3["panel_module"] = {"sha256": "0" * 64}
        json.dump(bad3, io.open(fp, "w", encoding="utf-8"))
        leg("check goes STALE when the panel module changed under the census",
            check(fp, scripts_dir=tmp) == 3)
    finally:
        for name in ("asks.py", "silent.py", "other.py", "face.json"):
            p = os.path.join(tmp, name)
            if os.path.exists(p):
                os.remove(p)
        if os.path.isdir(tmp) and not os.listdir(tmp):
            os.rmdir(tmp)

    for name in fails:
        print("[FAIL] %s" % name)
    print("selftest: %d/%d PASS" % (legs - len(fails), legs))
    return 0 if not fails else 1


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="selftest", choices=["run", "check", "selftest"])
    a = ap.parse_args(argv)
    if a.cmd == "run":
        face = derive()
        c = face["coverage"]
        print("RUN OK cutoff=%s consumers=%d asked=%d ok=%d stale=%d unlabeled=%d slow=%d verdict=%s (%.1fs)"
              % (face["evidence_cutoff"], c["consumers_scanned"], c["consumers_with_check"],
                 face["buckets"].get("ok", 0), len(face["stale"]), len(face["unlabeled"]),
                 len(face["timeout"]), face["verdict"], c["elapsed_sec"]))
        for r in face["stale"]:
            print("  STALE %s (%ss) chain-named=%s -- %s"
                  % (r["script"], r["sec"], "yes" if r["named_by_chain"] else "no", r["line"]))
        for r in face["unlabeled"]:
            print("  UNLABELED %s rc=%s chain-named=%s -- %s"
                  % (r["script"], r["rc"], "yes" if r["named_by_chain"] else "no", r["line"]))
        return 0
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
