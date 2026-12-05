"""Who would double-count the ETF panel? A source-level census of data/daily consumers.

Why this file exists (r2490, inheriting r2489's section four)
-------------------------------------------------------------
`data/daily/` stores 48 instruments twice: once under the bare 6-digit code
(`512010.csv`, the core48 face, starting 2020-01-02) and once under the
exchange-prefixed name (`sh512010.csv`, the full-history wide face). None of the
48 pairs is byte-identical, so "same file twice" is not what a reader sees --
they see two different histories of the same instrument.

The production book is safe because `etf_composite_pf._dedupe` keys the panel by
instrument code and lets the prefixed (longer) name win. r2489 recorded the
hazard and left it there: *any* script that enumerates the directory and uses the
file stem as the symbol will count 48 instruments twice, and may pick the short
history for them.

This face answers the question r2489 could not: how many consumers are actually
in that shape? It is a **source-level** census (it reads code, it does not run
it), and every verdict is one of four named states:

  GLOB_DEDUPES    enumerates the directory AND carries a dedupe token -> safe
  GLOB_NO_DEDUPE  enumerates the directory AND joins files into one
                  symbol-keyed object, with no dedupe token           -> counts 48 twice
  PER_FILE_WRITER enumerates the directory but only reads/writes one
                  file at a time (a refresher never joins two)       -> safe, and says why
  SINGLE_FILE     names one path (no enumeration)                     -> safe by construction
  MENTIONS_ONLY   mentions the directory in docs/strings only         -> never reads it

First cut of this face called every enumerator exposed (62 files). That is the
"a gate that fires on everything means nothing" failure, so the cross-section
test is now explicit: an enumerator is only exposed if it joins the files into
one symbol-keyed object (DataFrame/concat/dict/setdefault/pivot). A refresher
that walks the directory to update each file in place cannot double-count.

A heuristic that cannot be checked is a rumour, so this face also carries the
measured panel facts (files / live stems / distinct instruments / twins) and a
`check` subcommand that re-derives the verdict from the live tree.

Usage
-----
    python scripts\\daily_panel_dedupe_census.py run [--json out.json]
    python scripts\\daily_panel_dedupe_census.py check
    python scripts\\daily_panel_dedupe_census.py selftest
"""
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY_DIR = os.path.join(ROOT, "data", "daily")
OUT = os.path.join(ROOT, "results", "daily_panel_dedupe_census.json")

SCAN_DIRS = ("scripts", "Tools", "firm", "live", "monitor", "Tools/fleet")

# A stem is a live instrument only if it is a 6-digit code, with or without the
# exchange prefix. data/daily also holds frozen research slices (510880_t73.csv)
# which must never enter a cross-section -- they are REFUSED, not keyed.
LIVE_STEM = re.compile(r"^(?:sh|sz)?\d{6}$")
PREFIXED = re.compile(r"^(?:sh|sz)(\d{6})$")

# Enumeration of the directory (as opposed to naming one file).
ENUM_PAT = re.compile(
    r"(?:glob(?:\.glob)?\s*\(\s*[^)\n]*daily"
    r"|listdir\s*\(\s*[^)\n]*DAILY"
    r"|iterdir\s*\(\s*\)[^\n]*daily"
    r"|os\.walk\s*\(\s*[^)\n]*daily)",
    re.IGNORECASE,
)
DEDUPE_PAT = re.compile(r"_dedupe|_stem_key|LIVE_STEM|REFUSED_MEMBERS")

# Joining the files into one symbol-keyed object. A refresher that walks the
# directory to update each file in place has none of these and cannot double-count.
JOIN_PAT = re.compile(
    r"DataFrame\s*\(|pd\.concat\s*\(|\.pivot\s*\(|setdefault\s*\(|dict\s*\(\s*\)|_dedupe\s*\("
)


def stem_key(stem):
    """512010 -> 512010, sh512010 -> 512010. Independent recompute of the production rule."""
    m = PREFIXED.match(stem)
    return m.group(1) if m else stem


def panel_census(daily_dir=None, hash_files=True):
    """Measure the panel: how many files, how many stems, how many instruments."""
    daily_dir = daily_dir or DAILY_DIR
    stems = sorted(
        os.path.basename(name)[:-4]
        for name in os.listdir(daily_dir)
        if name.lower().endswith(".csv")
    )
    live = [s for s in stems if LIVE_STEM.match(s)]
    refused = [s for s in stems if not LIVE_STEM.match(s)]
    by_code = {}
    for s in live:
        by_code.setdefault(stem_key(s), []).append(s)
    twins = []
    for code in sorted(by_code):
        names = by_code[code]
        if len(names) < 2:
            continue
        digests = set()
        if hash_files:
            for name in names:
                with open(os.path.join(daily_dir, name + ".csv"), "rb") as fh:
                    digests.add(hashlib.sha256(fh.read()).hexdigest())
        twins.append(
            {
                "code": code,
                "files": names,
                "byte_identical": (len(digests) == 1) if hash_files else None,
            }
        )
    return {
        "files": len(stems),
        "live_stems": len(live),
        "distinct_instruments": len(by_code),
        "double_counted_instruments": len(twins),
        # what a naive consumer prints vs what the panel holds
        "naive_overcount": len(live) - len(by_code),
        "twins_byte_identical": sum(1 for t in twins if t["byte_identical"] is True),
        "refused_slices": refused,
        "twins": twins,
    }


def classify_source(text):
    """Five-state verdict for one file's relationship to data/daily."""
    if "daily" not in text.lower():
        return None
    if not ENUM_PAT.search(text):
        if re.search(r"daily[^\n]{0,40}[\"'](?:\w+)?\d{6}\.csv|daily[^\n]{0,40}os\.path\.join", text):
            return "SINGLE_FILE"
        return "MENTIONS_ONLY"
    if DEDUPE_PAT.search(text):
        return "GLOB_DEDUPES"
    if JOIN_PAT.search(text):
        return "GLOB_NO_DEDUPE"
    return "PER_FILE_WRITER"


def scan_consumers(root=None):
    root = root or ROOT
    rows = []
    for sub in SCAN_DIRS:
        base = os.path.join(root, *sub.split("/"))
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(base, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError as exc:  # unreadable is a state, not a pass
                rows.append({"path": os.path.relpath(path, root).replace("\\", "/"),
                             "verdict": "UNREADABLE", "error": str(exc)})
                continue
            verdict = classify_source(text)
            if verdict is None:
                continue
            rows.append(
                {
                    "path": os.path.relpath(path, root).replace("\\", "/"),
                    "verdict": verdict,
                    "carries_dedupe_token": bool(DEDUPE_PAT.search(text)),
                }
            )
    counts = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    return {
        "scanned_dirs": [d for d in SCAN_DIRS if os.path.isdir(os.path.join(root, *d.split("/")))],
        "files_mentioning_daily": len(rows),
        "counts": counts,
        "exposed": sorted(r["path"] for r in rows if r["verdict"] == "GLOB_NO_DEDUPE"),
        "rows": sorted(rows, key=lambda r: (r["verdict"], r["path"])),
    }


def build():
    return {
        "face": "daily_panel_dedupe_census",
        "round": 2490,
        "machine": "bm-c",
        "method": "source-level census (reads code, does not run it); panel facts measured on disk",
        "panel": panel_census(),
        "consumers": scan_consumers(),
        "verdict_rule": {
            "GLOB_DEDUPES": "enumerates data/daily and carries a dedupe token -> safe",
            "GLOB_NO_DEDUPE": "enumerates data/daily and joins files into one symbol-keyed object, no dedupe token -> counts 48 instruments twice",
            "PER_FILE_WRITER": "enumerates data/daily but only reads/writes one file at a time -> cannot double-count",
            "SINGLE_FILE": "names one path -> safe by construction",
            "MENTIONS_ONLY": "mentions the directory in text only -> never reads it",
        },
    }


def write():
    payload = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    p, c = payload["panel"], payload["consumers"]
    print(
        "panel: %d files / %d live stems / %d instruments / %d twins (%d byte-identical) / %d refused"
        % (p["files"], p["live_stems"], p["distinct_instruments"],
           p["double_counted_instruments"], p["twins_byte_identical"], len(p["refused_slices"]))
    )
    print("consumers: %s" % json.dumps(c["counts"], ensure_ascii=False, sort_keys=True))
    for path in c["exposed"]:
        print("  EXPOSED %s" % path)
    print("-> %s" % OUT)
    return 0


def check():
    """Re-derive from the live tree and compare with the published face."""
    if not os.path.exists(OUT):
        print("CHECK FAILED: face missing at %s" % OUT)
        return 3
    with open(OUT, encoding="utf-8") as fh:
        published = json.load(fh)
    fresh = build()
    bad = []

    def cmp(what, a, b):
        if a != b:
            bad.append("%s published=%r fresh=%r" % (what, a, b))

    for key in ("files", "live_stems", "distinct_instruments",
                "double_counted_instruments", "naive_overcount",
                "twins_byte_identical", "refused_slices"):
        cmp("panel." + key, published["panel"][key], fresh["panel"][key])
    cmp("consumers.counts", published["consumers"]["counts"], fresh["consumers"]["counts"])
    cmp("consumers.exposed", published["consumers"]["exposed"], fresh["consumers"]["exposed"])
    if bad:
        print("CHECK FAILED (%d)" % len(bad))
        for line in bad:
            print("  " + line)
        return 1
    print(
        "CHECK_OK files=%d instruments=%d twins=%d exposed=%d"
        % (fresh["panel"]["files"], fresh["panel"]["distinct_instruments"],
           fresh["panel"]["double_counted_instruments"], len(fresh["consumers"]["exposed"]))
    )
    return 0


def selftest():
    import tempfile

    ok = True

    def leg(name, cond, detail=""):
        nonlocal ok
        print("  %-52s %s%s" % (name, "PASS" if cond else "FAIL", "" if cond else "  " + detail))
        ok = ok and bool(cond)

    # ---- panel census on a synthetic directory
    tmp = tempfile.mkdtemp(prefix="dpdc_")
    try:
        for name, body in (
            ("512010.csv", "a\n"), ("sh512010.csv", "b\n"),
            ("510300.csv", "c\n"), ("sh510300.csv", "c\n"),
            ("510880_t73.csv", "d\n"),
        ):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        census = panel_census(tmp)
        leg("files counted as stems", census["files"] == 5, str(census["files"]))
        leg("frozen slice refused, not keyed", census["refused_slices"] == ["510880_t73"],
            str(census["refused_slices"]))
        leg("live stems", census["live_stems"] == 4, str(census["live_stems"]))
        leg("distinct instruments (twins collapse)", census["distinct_instruments"] == 2,
            str(census["distinct_instruments"]))
        leg("naive overcount = 4 - 2", census["naive_overcount"] == 2, str(census["naive_overcount"]))
        leg("byte-identical twins are named as such", census["twins_byte_identical"] == 1,
            str(census["twins_byte_identical"]))
        twin = [t for t in census["twins"] if t["code"] == "512010"][0]
        leg("a differing twin is not called identical", twin["byte_identical"] is False,
            str(twin))
    finally:
        for name in os.listdir(tmp):
            os.remove(os.path.join(tmp, name))
        os.rmdir(tmp)

    # ---- classifier: the four verdicts must be reachable, and the negative control
    # (a file that DOES dedupe must not be reported as exposed) must bite.
    cases = {
        "glob_no_dedupe": "p=glob.glob(os.path.join('data','daily','*.csv'))\nfor f in p: panel[os.path.basename(f)]=1\nclose=pd.DataFrame(panel)",
        "glob_dedupes": "p=glob.glob(os.path.join('data','daily','*.csv'))\nfor s in p:\n    out[_stem_key(s)]=s",
        "single_file": "p = os.path.join('data','daily','510300.csv')\n",
        "mentions_only": "# the data/daily panel is refreshed elsewhere\n",
        "per_file_writer": "for p in glob.glob(os.path.join('data','daily','*.csv')):\n    df.to_csv(p)\n",
    }
    want = {
        "glob_no_dedupe": "GLOB_NO_DEDUPE",
        "glob_dedupes": "GLOB_DEDUPES",
        "single_file": "SINGLE_FILE",
        "mentions_only": "MENTIONS_ONLY",
        "per_file_writer": "PER_FILE_WRITER",
    }
    for name, text in cases.items():
        got = classify_source(text)
        leg("classifier: %s" % name, got == want[name], "got %r" % got)
    leg("classifier: file with no mention is not a row", classify_source("print(1)\n") is None,
        repr(classify_source("print(1)\n")))
    # listdir form must also be seen as enumeration (either enumerator state, never
    # the "names one path" state -- that is what a missed listdir would look like).
    got_listdir = classify_source("for n in os.listdir(DAILY_DIR):\n    pass\n")
    leg("classifier: listdir(DAILY_DIR) enumerates",
        got_listdir in ("GLOB_NO_DEDUPE", "PER_FILE_WRITER"), repr(got_listdir))

    # ---- scan over a synthetic tree
    root = tempfile.mkdtemp(prefix="dpdc_root_")
    try:
        os.makedirs(os.path.join(root, "scripts"))
        with open(os.path.join(root, "scripts", "a.py"), "w", encoding="utf-8") as fh:
            fh.write("for p in glob.glob(os.path.join('data','daily','*.csv')):\n"
                     "    panel[os.path.basename(p)] = pd.read_csv(p)\n"
                     "close = pd.DataFrame(panel)\n")
        with open(os.path.join(root, "scripts", "b.py"), "w", encoding="utf-8") as fh:
            fh.write("x = glob.glob(os.path.join('data','daily','*.csv'))\nfor s in x: _dedupe(s)\n")
        got = scan_consumers(root)
        leg("scan: both files mention the panel", got["files_mentioning_daily"] == 2,
            str(got["files_mentioning_daily"]))
        leg("scan: exactly one is exposed", got["exposed"] == ["scripts/a.py"], str(got["exposed"]))
    finally:
        for name in os.listdir(os.path.join(root, "scripts")):
            os.remove(os.path.join(root, "scripts", name))
        os.rmdir(os.path.join(root, "scripts"))
        os.rmdir(root)

    print("selftest: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return write()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("unknown command %r (run|check|selftest)" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
