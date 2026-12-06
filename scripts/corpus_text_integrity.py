"""Does the written corpus still say what someone meant? -- escape-mangled text audit.

Why this exists: r2463's pitfall (authoring markdown through a PowerShell or
`python -c` string, where backtick/backslash escapes silently eat the next
character) keeps coming back. At r2530 the smoke config legs found it in
`knowledge/METHODOLOGY_ASSETS.md` -- a 0x08 where a `\\b` landed, and two paths
printed as `esearch/...` / `esults/...` -- and nothing in the repo could answer
the only question that matters next: how much of the corpus carries the same
damage, and where?

Three deterministic signatures. None of them is style; each means a byte was
lost between the author's intent and the disk:

  control-char  a C0 byte (or DEL) that is not TAB/LF. Nobody types these into
                prose; they are what is left after an escape sequence collapsed.
  eaten-prefix  a repo path with its first letter eaten (`esearch/`, `esults/`,
                `cripts/`, ...). A reader cannot resolve a path that does not
                begin with a letter the author wrote.
  replacement   U+FFFD -- the text already lost a byte to a decode that neither
                side noticed.

Encoding first, verdict second. The first pass of this face (r2530) read every
file as UTF-8 and "found" 2.6M sites -- almost all of them the UTF-16 dumps that
PowerShell 5.1 `>` left behind (the r1012 pitfall), whose NULs are not damage but
a different encoding. So a file is decoded by its own evidence (BOM, then a NUL
census) and the dump family is reported as a separate count, never as prose
damage. A character claim about a file whose encoding you guessed is not a
measurement.

Each site also carries `has_digits`: a mangled line that prints numbers is a
candidate for a corrupted measurement, not just a cosmetic typo. That flag is
the reason this is a product face and not a lint rule.

Read-only. `run` scans tracked `*.md`/`*.txt`, prints the ledger and writes
`results/corpus_text_integrity.json`; `--json` prints the same object;
`--selftest` plants each signature (in UTF-8 and both UTF-16 flavours) and one
clean control. Repair is a content decision -- this tool names the site, it
never edits prose.

Exit 0 = corpus clean, 1 = MANGLED (sites named), 2 = mechanism failure.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "corpus_text_integrity.json")
EXTS = (".md", ".txt")
PER_FILE_CAP = 40
GLOBAL_CAP = 400

# Top-level trees whose first letter, once eaten, still looks like a word.
EATEN = re.compile(
    r"(?<![A-Za-z0-9_/\\-])(esearch|esults|cripts|ools|nowledge|leet|ocs|ata|tate|irm|uant|ive|ests|onfigs)/[A-Za-z0-9_.-]"
)
BOUNDARY = re.compile(r"[\s`'\"(\[:,|]")

# What each collapsed escape was carrying: the letter PowerShell ate.
ATE = {"0x0d": "r", "0x08": "b", "0x0c": "f", "0x0b": "v",
       "0x1b": "e", "0x07": "a", "0x00": None}
# First letter each top-level tree lost.
FIRST = {"esearch": "r", "esults": "r", "cripts": "s", "ools": "T", "nowledge": "k",
         "leet": "f", "ocs": "d", "ata": "d", "tate": "s", "irm": "f", "uant": "q",
         "ive": "l", "ests": "t", "onfigs": "c"}


def repair_of(kind, code):
    """What the site should say. Deterministic; a proposal, never an edit."""
    if kind == "control_char":
        letter = ATE.get(code)
        return "delete the %s (it ate a '\\%s')" % (code, letter) if letter else "delete the %s" % code
    if kind == "eaten_prefix":
        head = code.split("/")[0]
        return FIRST.get(head, "?") + code
    if kind == "replacement":
        return "re-read the source bytes; U+FFFD means a byte was lost"
    return ""


def decode(raw):
    """Decode by the file's own evidence. Returns (text, encoding)."""
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        enc = "utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be"
        return raw.decode(enc, "replace").lstrip("\ufeff"), enc
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace"), "utf-8-bom"
    head = raw[:4096]
    if head and head.count(b"\x00") * 5 > len(head):
        enc = "utf-16-le" if head[1:2] == b"\x00" else "utf-16-be"
        return raw.decode(enc, "replace"), enc
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        try:
            return raw.decode("gbk"), "gbk"
        except UnicodeDecodeError:
            # neither codec can read it: the U+FFFD it now carries IS the damage
            return raw.decode("utf-8", "replace"), "lossy"


def scan_text(text, path):
    """Return every mangled site in `text`. Pure function: no disk, no globals."""
    sites = []
    # CRLF is a line ending; a lone CR inside a line is a collapsed escape (\r ate a letter).
    lines = text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines, 1):
        if len(sites) >= PER_FILE_CAP:
            break
        has_digits = any(c.isdigit() for c in line)
        for j, ch in enumerate(line):
            o = ord(ch)
            if (o < 32 and ch != "\t") or o == 127:
                sites.append({
                    "path": path, "line": i, "col": j + 1, "kind": "control_char",
                    "code": "0x%02x" % o, "has_digits": has_digits,
                    "excerpt": line[max(0, j - 40):j + 40].replace(ch, "<%02x>" % o),
                })
            elif ch == "\ufffd":
                sites.append({
                    "path": path, "line": i, "col": j + 1, "kind": "replacement",
                    "code": "U+FFFD", "has_digits": has_digits,
                    "excerpt": line[max(0, j - 40):j + 40],
                })
            if len(sites) >= PER_FILE_CAP:
                break
        for m in EATEN.finditer(line):
            if m.start() and not BOUNDARY.match(line[m.start() - 1]):
                continue
            sites.append({
                "path": path, "line": i, "col": m.start() + 1, "kind": "eaten_prefix",
                "code": m.group(0), "has_digits": has_digits,
                "excerpt": line[max(0, m.start() - 40):m.end() + 40],
            })
    for s in sites:
        s["repair"] = repair_of(s["kind"], s["code"])
    return sites


def tracked_files(root):
    out = subprocess.run(["git", "-C", root, "ls-files", "-z"],
                         capture_output=True, check=False)
    if out.returncode != 0:
        raise RuntimeError("git ls-files failed rc=%d" % out.returncode)
    names = [p for p in out.stdout.decode("utf-8", "replace").split("\x00") if p]
    prose, dumps = [], []
    for p in names:
        low = p.lower()
        if low.endswith(".md"):
            prose.append(p)
        elif low.endswith(".txt"):
            # console captures legitimately carry \b and \r from progress bars (r1012 family);
            # root-level `_*.txt` are scratch dumps by the same convention.
            if p.startswith(("results/", "logs/", "_")) or "/results/" in p:
                dumps.append(p)
            else:
                prose.append(p)
    return prose, dumps


def scan_file(root, rel):
    full = os.path.join(root, rel.replace("/", os.sep))
    with open(full, "rb") as fh:
        raw = fh.read()
    text, enc = decode(raw)
    hits = scan_text(text, rel)
    return enc, hits


def scan_paths(root, paths):
    sites, encodings, legacy, read_fail = [], {}, [], []
    for rel in paths:
        try:
            enc, hits = scan_file(root, rel)
        except OSError as exc:
            read_fail.append({"path": rel, "error": str(exc)})
            continue
        encodings[enc] = encodings.get(enc, 0) + 1
        if enc.startswith("utf-16"):
            legacy.append(rel)
        sites.extend(hits[:PER_FILE_CAP])
    return {"scanned": len(paths), "sites": sites, "encodings": encodings,
            "legacy_utf16": legacy, "read_fail": read_fail}


def build(root=ROOT):
    prose, dumps = tracked_files(root)
    res = scan_paths(root, prose)
    by_kind, by_digits, per_file = {}, 0, {}
    for s in res["sites"]:
        by_kind[s["kind"]] = by_kind.get(s["kind"], 0) + 1
        if s["has_digits"]:
            by_digits += 1
        per_file[s["path"]] = per_file.get(s["path"], 0) + 1
    worst = [{"path": p, "sites": n}
             for p, n in sorted(per_file.items(), key=lambda kv: -kv[1])[:10]]
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "kind": "corpus_text_integrity",
        "ext": list(EXTS),
        "files_scanned": res["scanned"],
        "files_with_hits": len(per_file),
        "encodings": res["encodings"],
        "legacy_utf16_files": len(res["legacy_utf16"]),
        "legacy_utf16_sample": res["legacy_utf16"][:10],
        "console_dumps_excluded": len(dumps),
        "sites_total": len(res["sites"]),
        "by_kind": by_kind,
        "sites_on_lines_with_digits": by_digits,
        "worst_files": worst,
        "read_fail": res["read_fail"],
        "verdict": "CLEAN" if not res["sites"] else "MANGLED",
        "sites": res["sites"][:GLOBAL_CAP],
        "sites_truncated": max(0, len(res["sites"]) - GLOBAL_CAP),
        "law": "r2463 (escape-mangled authoring) / r2530 smoke config legs",
    }


def selftest():
    legs = []
    ok = True

    def leg(name, cond, detail=""):
        nonlocal ok
        legs.append({"leg": name, "ok": bool(cond), "detail": detail})
        ok = ok and bool(cond)

    leg("clean prose has no sites",
        scan_text("Results live in results/x.json; the note is research/y.md.\n", "a.md") == [])

    hits = scan_text("value = 1.5\bpp after the cut\n", "a.md")
    leg("0x08 is named as control_char",
        any(h["kind"] == "control_char" and h["code"] == "0x08" for h in hits), hits)

    hits = scan_text("see esearch/BOOK-MIX-RESID-ETF.md and esults/book_mix.json\n", "b.md")
    leg("eaten prefix found twice",
        sum(1 for h in hits if h["kind"] == "eaten_prefix") == 2, hits)
    leg("eaten site keeps the truncated token",
        all(h["code"].startswith(("esearch/", "esults/")) for h in hits), hits)

    leg("a normal path is not an eaten prefix",
        scan_text("research/a.md results/b.json scripts/c.py Tools/d.py\n", "c.md") == [])

    leg("U+FFFD is named as replacement",
        any(h["kind"] == "replacement" for h in scan_text("price \ufffd 1.2\n", "d.md")))

    leg("digit flag separates money lines from prose",
        all(h["has_digits"] for h in scan_text("sharpe 1.13\b267\n", "e.md")) and
        not any(h["has_digits"] for h in scan_text("note\bes only\n", "f.md")))

    leg("lone CR inside a line is damage, CRLF is not",
        any(h["code"] == "0x0d" for h in scan_text("esults ate the r\rhere\n", "g.md")) and
        scan_text("line one\r\nline two\r\n", "h.md") == [])

    leg("UTF-16LE with BOM decodes as text, not NULs",
        decode("note about results/x.json\n".encode("utf-16")) ==
        ("note about results/x.json\n", "utf-16-le"))
    leg("BOM-less UTF-16 is caught by the NUL census",
        decode("plain prose\n".encode("utf-16-le"))[1] == "utf-16-le")
    leg("a UTF-16 file's real control char is still named",
        any(h["kind"] == "control_char" and h["code"] == "0x08"
            for h in scan_text(decode("a\bb\n".encode("utf-16-le"))[0], "i.md")))

    with tempfile.TemporaryDirectory() as tmp:
        sub = os.path.join(tmp, "prose")
        os.makedirs(sub)
        with open(os.path.join(sub, "bad.md"), "w", encoding="utf-8") as fh:
            fh.write("read cripts/x.py\n")
        with open(os.path.join(sub, "good.md"), "w", encoding="utf-8") as fh:
            fh.write("read scripts/x.py\n")
        with open(os.path.join(sub, "dump.txt"), "wb") as fh:
            fh.write(os.path.join(tmp, "x").encode("utf-16-le"))
        res = scan_paths(tmp, ["prose/bad.md", "prose/good.md", "prose/dump.txt",
                               "prose/missing.md"])
        leg("tree walk survives a missing file and names the bad file",
            len({s["path"] for s in res["sites"] if s["path"].endswith("bad.md")}) == 1
            and len(res["read_fail"]) == 1, res)
        leg("a UTF-16 dump with clean text yields no prose damage",
            not [s for s in res["sites"] if s["path"].endswith("dump.txt")], res)

    print(json.dumps({"ok": ok, "legs": legs, "n_legs": len(legs),
                      "passed": sum(1 for x in legs if x["ok"])}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv):
    if "--selftest" in argv:
        return selftest()
    try:
        data = build()
    except Exception as exc:  # mechanism failure: name it, never fake a verdict
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
    if "--json" in argv:
        print(json.dumps({k: v for k, v in data.items() if k != "sites"},
                         ensure_ascii=False))
    else:
        print("%s: %d files scanned, %d carry mangled text, %d sites (%s); "
              "%d of them sit on lines that print numbers"
              % (data["verdict"], data["files_scanned"], data["files_with_hits"],
                 data["sites_total"], data["by_kind"], data["sites_on_lines_with_digits"]))
        print("encodings: %s | legacy UTF-16 dumps: %d"
              % (data["encodings"], data["legacy_utf16_files"]))
        for w in data["worst_files"]:
            print("  %-60s %d" % (w["path"], w["sites"]))
        for s in data["sites"][:12]:
            print("  %s:%d:%d %s %s | %s"
                  % (s["path"], s["line"], s["col"], s["kind"], s["code"],
                     s["excerpt"][:120]))
        print("face -> results/corpus_text_integrity.json")
    return 0 if data["verdict"] == "CLEAN" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
