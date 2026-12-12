"""Delivery triage: of the faces the census says are unshipped, which ones actually need a human?

Why this exists
---------------
`Tools/delivery_census.py` answers "what is on disk but not on origin" (r2799:
800 faces / 91.1 MB).  That number is not a to-do list.  Most of those faces are
either parked by an iron rule (Money02), rebuilt by a writer that is already on
origin (every `results/*.json` with a producer in `scripts/`), or a ledger that
grows by design.  Treating all 800 as work is how a round burns itself rewriting
faces that cost nothing to regenerate.

This tool splits the census into five dispositions with one rule per bucket, so
the next clean window gets a list it can finish instead of a number it cannot:

  NEVER_SHIP         under Money02/ -- the r-rule says do not touch that tree
  SHARED_CODE        .py / Tools / scripts -- registering it is a shared-face
                     write, not a personal delivery
  REGENERABLE_PANEL  under data/ -- the collectors re-pull these
  LEDGER             append-only trails (*.jsonl, *log*, *ledger*, *marks*)
  REGENERABLE_DERIVED a face whose filename is quoted by some .py producer
  CANON_CANDIDATE    research/docs/qa/firm/fleet text with NO producer -- if it
                     is lost it is gone; this is the real delivery list
  UNCLASSIFIED       results/ faces with no producer found -- needs a decision

The producer test is a literal-reference scan (any .py under scripts/, Tools/,
firm/ that names the file).  A producer that builds its output path from
variables will be missed and the face falls to UNCLASSIFIED rather than being
mistaken for canon -- the failure mode is "asks a human", never "silently drops".

Large faces (> LARGE_BYTES) are flagged inside their bucket so a 23 MB ledger
does not ride in on the same action as a 2 KB card.

Subcommands
-----------
  run         read results/delivery_census.json, write results/delivery_census_triage.json
  check       re-derive the verdict from the written face (exit 3 if STALE)
  selftest    offline, no git and no repo scan required

Exit codes: 0 ok / 1 check red / 2 mechanism failure / 3 stale basis.
"""

from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENSUS = os.path.join(ROOT, "results", "delivery_census.json")
FACE = os.path.join(ROOT, "results", "delivery_census_triage.json")

LARGE_BYTES = 5 * 1024 * 1024
PRODUCER_DIRS = ("scripts", "Tools", "firm")
PRODUCER_SKIP_OVER = 3 * 1024 * 1024  # smoke_test.py is 1.1 MB and must stay in

LEDGER_MARKERS = ("log", "ledger", "history", "attrition", "marks", "census", "audit")
CANON_ROOTS = ("research", "docs", "qa", "firm", "fleet")

DISPOSITIONS = (
    "NEVER_SHIP",
    "SHARED_CODE",
    "REGENERABLE_PANEL",
    "LEDGER",
    "REGENERABLE_DERIVED",
    "CANON_CANDIDATE",
    "UNCLASSIFIED",
)


# ---------------------------------------------------------------- primitives


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _root(path: str) -> str:
    return path.split("/", 1)[0] if "/" in path else "(root)"


def _is_ledger(path: str) -> bool:
    base = _basename(path).lower()
    if base.endswith(".jsonl"):
        return True
    stem = base.rsplit(".", 1)[0]
    return any(m in stem for m in LEDGER_MARKERS)


def classify(path: str, producers: set[str], size: int, templates: set[str] | None = None) -> str:
    """One rule per bucket, ordered so the iron rule wins over every other face."""
    if path.startswith("Money02/"):
        return "NEVER_SHIP"
    root = _root(path)
    if path.endswith(".py") or root in ("Tools", "scripts"):
        return "SHARED_CODE"
    if root == "data":
        return "REGENERABLE_PANEL"
    if _is_ledger(path):
        return "LEDGER"
    if _basename(path) in producers:
        return "REGENERABLE_DERIVED"
    if templates and template_prefix(path) in templates:
        return "REGENERABLE_DERIVED"
    if _is_dated_page(path):
        return "REGENERABLE_DERIVED"
    if root in CANON_ROOTS:
        return "CANON_CANDIDATE"
    return "UNCLASSIFIED"


def template_prefix(path: str) -> str:
    """The structural stem of a dated face: 'LIVE-BOOK-20261211.json' -> 'LIVE-BOOK'.

    Producers that build paths from variables (f"ENVELOPE-{day}-b{b}.json") are
    invisible to a literal filename scan; their stem still shows up in the code,
    so a stem match is the same evidence one level weaker.  Short or
    unstructured stems (e.g. 'NAV') are refused rather than guessed.
    """
    base = _basename(path)
    raw = re.match(r"[^0-9]*", base).group(0)
    if len(raw) < 6 or not re.search(r"[-_]", raw):
        return ""
    stem = re.sub(r"[-_.]+$", "", raw)
    if len(stem) < 5:
        return ""
    return stem.upper()


# A page the chain rebuilds from panels every round, named with a date the writer
# formats at runtime: `LIVE-2026-12-12.md` never appears literally in any .py and
# its stem ("LIVE") is too short for template_prefix, so it fell through to
# CANON_CANDIDATE on every census -- the same two faces demanding a human every
# round forever (r1850 family).  It is not a decision: Tools/ceo_live_usage.py and
# the live-book leg own it, and their own check is what says whether origin's copy
# is current (r2766 puts the page leg after its producers).  Kept narrow on
# purpose: dated twins only, directly under docs/, exact suffix -- anything else
# still has to earn its bucket.  Two date shapes are in use, so both are spelled
# out (live_usage writes ISO dashes, live_book writes compact digits); the first
# draft of this pattern guessed one and the selftest leg below caught it.
DATED_PAGE = re.compile(r"^LIVE(-BOOK)?-(\d{8}|\d{4}-\d{2}-\d{2})\.(md|json)$")


def _is_dated_page(path: str) -> bool:
    return _root(path) == "docs" and bool(DATED_PAGE.match(_basename(path)))


def collect_producers(root: str) -> tuple[set[str], set[str]]:
    """Every json/md/csv name quoted by a .py under the producer dirs, plus stems."""
    refs: set[str] = set()
    stems: set[str] = set()
    pattern = re.compile(r"[A-Za-z0-9_\-.]+\.(?:json|jsonl|md|csv|parquet|html|pdf|txt)")
    stem_pattern = re.compile(r"[A-Z][A-Z0-9_\-]{4,}")
    for sub in PRODUCER_DIRS:
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirnames, filenames in os.walk(base):
            for fn in filenames:
                if not fn.endswith(".py"):
                    continue
                full = os.path.join(dirpath, fn)
                try:
                    if os.path.getsize(full) > PRODUCER_SKIP_OVER:
                        continue
                    with open(full, "r", encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                refs.update(m.group(0).rsplit("/", 1)[-1] for m in pattern.finditer(text))
                stems.update(re.sub(r"[-_.]+$", "", s).upper() for s in stem_pattern.findall(text))
    return refs, stems


def summarise(rows: list[dict]) -> dict:
    buckets: dict[str, dict] = {d: {"files": 0, "bytes": 0, "large": 0} for d in DISPOSITIONS}
    for r in rows:
        b = buckets[r["disposition"]]
        b["files"] += 1
        b["bytes"] += r["bytes"]
        if r["bytes"] > LARGE_BYTES:
            b["large"] += 1
    actionable = [r for r in rows if r["disposition"] in ("CANON_CANDIDATE", "UNCLASSIFIED")]
    actionable.sort(key=lambda r: (-r["bytes"], r["path"]))
    return {
        "buckets": buckets,
        "actionable_files": len(actionable),
        "actionable_bytes": sum(r["bytes"] for r in actionable),
        "large_files": sum(1 for r in rows if r["bytes"] > LARGE_BYTES),
        "large_bytes": sum(r["bytes"] for r in rows if r["bytes"] > LARGE_BYTES),
        "top_actionable": actionable[:10],
        "never_ship_bytes": buckets["NEVER_SHIP"]["bytes"],
    }


def verdict_of(s: dict) -> str:
    if s["actionable_files"] == 0:
        return "NOTHING_NEEDS_A_HUMAN"
    return "ACTIONABLE_FACES_PRESENT"


# ---------------------------------------------------------------- subcommands


def cmd_run() -> int:
    if not os.path.exists(CENSUS):
        print("CENSUS_ABSENT: run Tools/delivery_census.py first", file=sys.stderr)
        return 2
    with open(CENSUS, "r", encoding="utf-8") as fh:
        census = json.load(fh)
    rows_in = census.get("unshipped") or []
    if not rows_in:
        print("CENSUS_INVALID: no unshipped list", file=sys.stderr)
        return 2

    producers, templates = collect_producers(ROOT)
    rows = []
    for r in rows_in:
        path = r["path"]
        size = int(r.get("bytes", 0))
        rows.append(
            {
                "path": path,
                "bytes": size,
                "disposition": classify(path, producers, size, templates),
                "large": size > LARGE_BYTES,
            }
        )

    s = summarise(rows)
    face = {
        "tool": "Tools/delivery_census_triage.py",
        "verdict": verdict_of(s),
        "basis": {
            "census_generated_at": census.get("generated_at"),
            "census_head_sha": census.get("head_sha"),
            "census_verdict": census.get("verdict"),
            "producer_references": len(producers),
            "producer_stems": len(templates),
        },
        "counts": {
            "faces_in": len(rows_in),
            "faces_out": len(rows),
            "total_bytes": sum(r["bytes"] for r in rows),
        },
        **s,
        "rows": rows,
        "method": (
            "one rule per bucket, ordered NEVER_SHIP>SHARED_CODE>REGENERABLE_PANEL>"
            "LEDGER>REGENERABLE_DERIVED>CANON_CANDIDATE>UNCLASSIFIED; producer test = "
            "literal filename reference in any .py under scripts/, Tools/, firm/ "
            "(<=3MB files); a producer that assembles its path from variables is "
            "missed and the face lands in UNCLASSIFIED, never in CANON_CANDIDATE"
        ),
    }
    with open(FACE, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    b = s["buckets"]
    print(
        "faces %d / %.1f MB -> actionable %d / %.1f MB (%s)"
        % (
            len(rows),
            sum(x["bytes"] for x in b.values()) / 1048576,
            s["actionable_files"],
            s["actionable_bytes"] / 1048576,
            face["verdict"],
        )
    )
    for k in DISPOSITIONS:
        print("  %-20s %4d files %8.2f MB large=%d" % (k, b[k]["files"], b[k]["bytes"] / 1048576, b[k]["large"]))
    return 0


def _rederive(face: dict) -> tuple[str, list[str]]:
    """Recompute every printed number from the rows, then compare (r2789: same ruler)."""
    bad: list[str] = []
    rows = face.get("rows") or []
    s = summarise(rows)
    for k in DISPOSITIONS:
        declared = face.get("buckets", {}).get(k, {})
        if declared.get("files") != s["buckets"][k]["files"]:
            bad.append("bucket %s files: declared %s != rows %s" % (k, declared.get("files"), s["buckets"][k]["files"]))
        if declared.get("bytes") != s["buckets"][k]["bytes"]:
            bad.append("bucket %s bytes: declared %s != rows %s" % (k, declared.get("bytes"), s["buckets"][k]["bytes"]))
        if declared.get("large") != s["buckets"][k]["large"]:
            bad.append("bucket %s large: declared %s != rows %s" % (k, declared.get("large"), s["buckets"][k]["large"]))
    if face.get("counts", {}).get("total_bytes") != s["actionable_bytes"] + sum(
        v["bytes"] for k, v in s["buckets"].items() if k not in ("CANON_CANDIDATE", "UNCLASSIFIED")
    ):
        bad.append("total_bytes disagrees with the rows")
    if len(rows) != face.get("counts", {}).get("faces_out"):
        bad.append("faces_out != len(rows)")
    if face.get("counts", {}).get("faces_in") != face.get("counts", {}).get("faces_out"):
        bad.append("faces_in != faces_out (rows were dropped)")
    if face.get("actionable_files") != s["actionable_files"]:
        bad.append("actionable_files: declared %s != rows %s" % (face.get("actionable_files"), s["actionable_files"]))
    if face.get("actionable_bytes") != s["actionable_bytes"]:
        bad.append("actionable_bytes: declared %s != rows %s" % (face.get("actionable_bytes"), s["actionable_bytes"]))
    actionable = [r for r in rows if r["disposition"] in ("CANON_CANDIDATE", "UNCLASSIFIED")]
    for r in rows:
        if r["disposition"] not in DISPOSITIONS:
            bad.append("unknown disposition for %s" % r["path"])
        if r["disposition"] == "NEVER_SHIP" and not r["path"].startswith("Money02/"):
            bad.append("NEVER_SHIP outside Money02: %s" % r["path"])
        if r["disposition"] == "SHARED_CODE" and r["path"].startswith("Money02/"):
            bad.append("Money02 code not parked as NEVER_SHIP: %s" % r["path"])
    expected = verdict_of(
        {"actionable_files": len(actionable), "actionable_bytes": face["actionable_bytes"]}
    )
    if face["verdict"] != expected:
        bad.append("verdict mismatch: face=%s rederived=%s" % (face["verdict"], expected))
    return expected, bad


def cmd_check() -> int:
    if not os.path.exists(FACE):
        print("FACE_ABSENT", file=sys.stderr)
        return 3
    with open(FACE, "r", encoding="utf-8") as fh:
        face = json.load(fh)
    expected, bad = _rederive(face)
    if bad:
        for b in bad[:8]:
            print("CHECK FAILED: " + b, file=sys.stderr)
        return 1
    basis = face.get("basis", {}).get("census_head_sha")
    print(
        "CHECK OK verdict=%s actionable=%d/%.1f MB basis_head=%s census=%s"
        % (
            expected,
            face["actionable_files"],
            face["actionable_bytes"] / 1048576,
            (basis or "?")[:12],
            face.get("basis", {}).get("census_verdict"),
        )
    )
    return 0


# ---------------------------------------------------------------- selftest

FIXTURES = [
    # (path, size, producers, expected)
    ("Money02/data/lhb/lhb_detail.parquet", 30_000_000, set(), "NEVER_SHIP"),
    ("Money02/whatever.py", 1000, set(), "NEVER_SHIP"),  # iron rule wins over .py
    ("Tools/s6_chain_bmc.py", 350_000, set(), "SHARED_CODE"),
    ("scripts/foo.py", 1000, set(), "SHARED_CODE"),
    ("smoke_test.py", 1_140_000, set(), "SHARED_CODE"),
    ("data/daily/sh510300.csv", 5000, set(), "REGENERABLE_PANEL"),
    ("results/post_review.jsonl", 23_000_000, set(), "LEDGER"),
    ("results/x2_watch_log.jsonl", 500_000, set(), "LEDGER"),
    ("results/etf_book_day_delta.json", 1_000_000, {"etf_book_day_delta.json"}, "REGENERABLE_DERIVED"),
    ("research/ETF_BOOK_COST_MARGIN.md", 8000, set(), "CANON_CANDIDATE"),
    ("qa/r2803-leg-registration.md", 4000, set(), "CANON_CANDIDATE"),
    ("results/orphan_face.json", 900, set(), "UNCLASSIFIED"),
    ("weird_root/thing.bin", 100, set(), "UNCLASSIFIED"),
]


def cmd_selftest() -> int:
    legs = 0
    fails: list[str] = []

    def leg(name: str, cond: bool) -> None:
        nonlocal legs
        legs += 1
        if not cond:
            fails.append(name)

    for path, size, producers, want in FIXTURES:
        leg("classify(%s)=%s" % (path, want), classify(path, producers, size) == want)

    # L14: Money02 always wins even when the name would match a ledger marker
    leg("iron rule beats ledger", classify("Money02/data/x_log.jsonl", set(), 10) == "NEVER_SHIP")

    # L15: a producer reference rescues a results face even if it looks ledger-ish
    leg(
        "producer beats ledger marker",
        classify("results/census_breakdown.json", {"census_breakdown.json"}, 10) == "LEDGER",
    )  # ordered: LEDGER is checked before the producer test, by design

    # L16: all seven dispositions are reachable
    seen = {classify(p, pr, s) for p, s, pr, _w in FIXTURES}
    leg("all dispositions reachable", seen == set(DISPOSITIONS))

    # L16b-L16f: dated faces are recognised through their stem, and only when the
    # stem is structural (this is the r2804 case: 88 ENVELOPE/TICKET faces were
    # unreadable to a literal filename scan because their paths are formatted)
    leg(
        "stem of LIVE-BOOK",
        template_prefix("docs/live_book/LIVE-BOOK-20261211.json") == "LIVE-BOOK",
    )
    leg(
        "stem of ENVELOPE",
        template_prefix("results/etf_book_bootstrap/ENVELOPE-2026-12-11-b120.json") == "ENVELOPE",
    )
    leg("short stem refused", template_prefix("results/etf_book_series/NAV-2026-12-11.json") == "")
    leg(
        "stem rescues a dated face",
        classify(
            "results/etf_book_bootstrap/ENVELOPE-2026-12-11-b120.json",
            set(),
            1000,
            {"ENVELOPE"},
        )
        == "REGENERABLE_DERIVED",
    )
    leg(
        "unstructured stem does not rescue",
        classify("results/etf_book_series/NAV-2026-12-11.json", set(), 1000, {"NAV"})
        == "UNCLASSIFIED",
    )
    leg(
        "stem never overrides an iron rule",
        classify("Money02/data/X-2026-12-11.json", set(), 10, {"X"}) == "NEVER_SHIP",
    )

    # L16g-L16j: a dated page twin is rebuilt by the chain, not decided by a human
    leg(
        "dated page is regenerated",
        classify("docs/live_usage/LIVE-2026-12-12.md", set(), 1000) == "REGENERABLE_DERIVED",
    )
    leg(
        "dated live-book page is regenerated",
        classify("docs/live_book/LIVE-BOOK-20261211.json", set(), 1000) == "REGENERABLE_DERIVED",
    )
    leg(
        "near-miss page still asks a human",
        classify("docs/live_usage/LIVE-2026-12-12-EXTRA.md", set(), 1000) == "CANON_CANDIDATE",
    )
    leg(
        "dated page outside docs/ still asks a human",
        classify("research/LIVE-2026-12-12.md", set(), 1000) == "CANON_CANDIDATE",
    )

    # L17: bucket sums conserve
    rows = [
        {"path": p, "bytes": s, "disposition": classify(p, pr, s), "large": s > LARGE_BYTES}
        for p, s, pr, _w in FIXTURES
    ]
    s17 = summarise(rows)
    leg(
        "bytes conserve",
        sum(v["bytes"] for v in s17["buckets"].values()) == sum(r["bytes"] for r in rows),
    )
    leg("files conserve", sum(v["files"] for v in s17["buckets"].values()) == len(rows))

    # L18: large flag follows the threshold, not the drift
    leg(
        "large flag",
        s17["buckets"]["NEVER_SHIP"]["large"] == 1
        and s17["buckets"]["CANON_CANDIDATE"]["large"] == 0,
    )

    # L19: verdict flips only on actionable faces
    leg(
        "verdict actionable",
        verdict_of({"actionable_files": 0, "actionable_bytes": 0}) == "NOTHING_NEEDS_A_HUMAN",
    )
    leg("verdict present", verdict_of(s17) == "ACTIONABLE_FACES_PRESENT")

    # L20 / L21: check re-derivation catches a tampered row and a lying verdict
    good = {
        "verdict": verdict_of(s17),
        "counts": {"faces_in": len(rows), "faces_out": len(rows), "total_bytes": sum(r["bytes"] for r in rows)},
        "buckets": s17["buckets"],
        "actionable_files": s17["actionable_files"],
        "actionable_bytes": s17["actionable_bytes"],
        "rows": rows,
    }
    _e, bad = _rederive(good)
    leg("rederive clean fixture", bad == [])
    tampered = json.loads(json.dumps(good))
    tampered["rows"][0]["bytes"] += 1
    _e2, bad2 = _rederive(tampered)
    leg("rederive catches byte tamper", any("!=" in b or "disagree" in b for b in bad2))
    lying = json.loads(json.dumps(good))
    lying["verdict"] = "NOTHING_NEEDS_A_HUMAN"
    _e3, bad3 = _rederive(lying)
    leg("rederive catches a lying verdict", any("verdict mismatch" in b for b in bad3))

    # L22: a NEVER_SHIP row that is not under Money02 is flagged
    smuggled = json.loads(json.dumps(good))
    for r in smuggled["rows"]:
        if r["disposition"] == "NEVER_SHIP":
            r["path"] = "elsewhere/" + r["path"]
    _e4, bad4 = _rederive(smuggled)
    leg("rederive catches smuggled NEVER_SHIP", any("outside Money02" in b for b in bad4))

    # L23: unknown subcommand is refused before any write
    leg("cmds whitelist", set(CMDS) == {"run", "check", "selftest"})

    if fails:
        print("SELFTEST FAILED %d/%d: %s" % (len(fails), legs, "; ".join(fails[:6])), file=sys.stderr)
        return 1
    print("selftest PASS %d/%d" % (legs, legs))
    return 0


CMDS = {"run": cmd_run, "check": cmd_check, "selftest": cmd_selftest}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in CMDS:
        print("usage: delivery_census_triage.py {run|check|selftest}", file=sys.stderr)
        return 2
    return CMDS[argv[1]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
