"""Delivery census: which working-tree faces are not yet on the remote?

Why this exists
---------------
r2480 and r2531 both ended with a complete, green face that existed only on
disk: every local check passed, the card printed the number, and `origin` had
never seen the file.  Nothing in the repo could answer "is what I just computed
actually visible to the CEO?" without a human reading `git status` by eye.

This tool answers exactly that, mechanically, for the whole tree:

  * every path git reports as changed (untracked / modified / deleted),
  * split into `unshipped` (disk bytes differ from the origin blob) and
    `twins` (disk bytes are byte-identical to origin, i.e. work already landed
    by another host -- the r2793 cleanup case), and
  * the oldest unshipped face, because age is what turns a backlog into a
    delivery failure.

Ruler (r2611 / r2708 law: one ruler per comparison)
---------------------------------------------------
Text is compared after CRLF->LF normalisation (this host runs core.autocrlf=true,
so disk bytes and blob bytes legitimately differ by line endings); anything
containing a NUL byte is compared raw.  HEAD and origin are read through one
`git cat-file --batch` process, never through a PowerShell string round-trip.

Subcommands
-----------
  run         write results/delivery_census.json
  check       re-derive the verdict from that face; STALE if HEAD moved
  selftest    offline, no git required

Exit codes: 0 ok / 1 check red / 2 mechanism failure / 3 stale face on check.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join(ROOT, "results", "delivery_census.json")

# Scratch/derived roots that are not delivery faces and must not dominate the
# census.  They stay counted but are reported in their own bucket.
SCRATCH_ROOTS = (
    ".codely-cli",
    "results/_quarantine",
    "results/_smoke_",
    "results/_s6_",
    "Tools/__pycache__",
    "scripts/__pycache__",
    "__pycache__",
)


# ---------------------------------------------------------------- primitives


def norm_eol(b: bytes) -> bytes:
    """One ruler for text: CRLF->LF.  Binary (NUL present) is left untouched."""
    if b"\x00" in b:
        return b
    return b.replace(b"\r\n", b"\n")


def digest(b: bytes) -> str:
    return hashlib.sha256(norm_eol(b)).hexdigest()


def parse_status(raw: bytes) -> list[tuple[str, str]]:
    """Parse `git status --porcelain -z` into [(XY, path)].

    With -z a rename is two NUL fields ("R  new\\0old\\0"); the old path is
    consumed, not reported as a second change, or every rename would double
    count the census.
    """
    fields = raw.split(b"\0")
    out: list[tuple[str, str]] = []
    i = 0
    while i < len(fields):
        f = fields[i]
        i += 1
        if not f or len(f) < 4:
            continue
        xy = f[:2].decode("ascii", "replace")
        path = f[3:].decode("utf-8", "surrogateescape")
        if xy[0] in "RC":
            i += 1  # drop the rename source
        out.append((xy, path))
    return out


def scratch_token(path: str) -> str:
    """Scratch markers are prefixes and path segments, not only top dirs.

    Repo-root `_foo.txt` / `_probe.py` hand-written files are scratch too: they
    are never delivery faces and would otherwise own the oldest-unshipped slot.
    """
    if "/" not in path and path.startswith("_"):
        return "(root-scratch)"
    base = path.rsplit("/", 1)[-1]
    if base.startswith("_"):
        return "(underscore-scratch)"
    for s in SCRATCH_ROOTS:
        if path.startswith(s) or ("/" + s + "/") in path or path.endswith("/" + s):
            return s
    return ""


def top_root(path: str) -> str:
    parts = path.split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def bucket(path: str) -> str:
    """Report bucket: scratch token, else the two leading segments for the
    big face trees (results/etf_book_*, docs/daily_report), else the root."""
    tok = scratch_token(path)
    if tok:
        return tok
    parts = path.split("/")
    if len(parts) > 2 and parts[0] in ("results", "docs", "data", "research", "firm"):
        return parts[0] + "/" + parts[1]
    return top_root(path)


def is_scratch(path: str) -> bool:
    return bool(scratch_token(path))


# -------------------------------------------------------------------- git io


def _git(args: list[str], data: bytes | None = None) -> bytes:
    p = subprocess.run(["git"] + args, cwd=ROOT, input=data,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("git %s failed rc=%d: %s" % (
            " ".join(args), p.returncode,
            p.stderr.decode("utf-8", "replace")[:400]))
    return p.stdout


def batch_bytes(specs: list[str]) -> dict[str, bytes | None]:
    """Read many <rev>:<path> blobs through one `git cat-file --batch`.

    The request is fed with subprocess.run(input=...), not by writing to a pipe
    and then reading: a few hundred specs overflow the pipe buffer and the two
    ends wait on each other (measured this round: 332s of nothing).
    """
    if not specs:
        return {}
    payload = ("\n".join(specs) + "\n").encode("utf-8")
    p = subprocess.run(["git", "cat-file", "--batch"], cwd=ROOT, input=payload,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("git cat-file --batch rc=%d: %s" % (
            p.returncode, p.stderr.decode("utf-8", "replace")[:400]))
    buf = p.stdout
    out: dict[str, bytes | None] = {}
    pos = 0
    for spec in specs:
        nl = buf.find(b"\n", pos)
        if nl < 0:
            out[spec] = None
            continue
        header = buf[pos:nl].decode("utf-8", "replace").strip()
        pos = nl + 1
        if not header or header.endswith("missing") or header.endswith("ambiguous"):
            out[spec] = None
            continue
        try:
            _sha, _kind, size = header.split()
            size_i = int(size)
        except ValueError:
            out[spec] = None
            continue
        out[spec] = buf[pos:pos + size_i]
        pos += size_i + 1  # content + trailing newline
    return out


def rev_sha(rev: str) -> str:
    try:
        return _git(["rev-parse", rev]).decode().strip()
    except RuntimeError:
        return ""


# ------------------------------------------------------------------ the census


def build_census(now: float | None = None) -> dict:
    now = time.time() if now is None else now
    entries = parse_status(_git(["status", "--porcelain", "-z"]))
    head = rev_sha("HEAD")
    origin = rev_sha("origin/main")

    specs = []
    live = []
    for xy, path in entries:
        if xy == "??":
            live.append((xy, path))
            continue
        live.append((xy, path))
        specs.append("HEAD:" + path)
        if origin:
            specs.append("origin/main:" + path)

    blobs = batch_bytes(specs)

    rows = []
    for xy, path in live:
        full = os.path.join(ROOT, path.replace("/", os.sep))
        on_disk = os.path.isfile(full)
        size = os.path.getsize(full) if on_disk else 0
        mtime = os.path.getmtime(full) if on_disk else 0.0
        head_b = blobs.get("HEAD:" + path)
        orig_b = blobs.get("origin/main:" + path) if origin else None
        disk_d = None
        if on_disk and size <= 8 * 1024 * 1024:
            with open(full, "rb") as fh:
                disk_d = digest(fh.read())
        eq_head = (disk_d is not None and head_b is not None
                   and disk_d == digest(head_b))
        eq_origin = (disk_d is not None and orig_b is not None
                     and disk_d == digest(orig_b))
        if not on_disk:
            state = "deleted"
        elif xy == "??":
            state = "untracked"
        else:
            state = "modified"
        if state == "deleted":
            shipped = True           # nothing new to land
        elif origin and orig_b is None:
            shipped = False          # remote has never seen this path
        elif eq_origin:
            shipped = True           # already landed (twin)
        elif orig_b is None:
            shipped = False
        else:
            shipped = False
        rows.append({
            "path": path, "state": state, "bytes": size,
            "mtime": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(mtime)) if mtime else "",
            "age_hours": round((now - mtime) / 3600.0, 1) if mtime else None,
            "same_as_head": bool(eq_head), "same_as_origin": bool(eq_origin),
            "shipped": bool(shipped), "scratch": is_scratch(path),
        })

    faces = [r for r in rows if not r["scratch"]]
    unshipped = [r for r in faces if not r["shipped"]]
    twins = [r for r in faces if r["shipped"] and r["state"] != "deleted"
             and r["same_as_origin"]]
    scratch = [r for r in rows if r["scratch"]]

    by_root: dict[str, dict] = {}
    for r in unshipped:
        b = by_root.setdefault(bucket(r["path"]),
                               {"unshipped": 0, "bytes": 0, "newest": ""})
        b["unshipped"] += 1
        b["bytes"] += r["bytes"]
        if r["mtime"] > b["newest"]:
            b["newest"] = r["mtime"]

    oldest = max(unshipped, key=lambda r: r["age_hours"] or 0.0) if unshipped else None

    unshipped.sort(key=lambda r: -(r["age_hours"] or 0.0))
    stamp = ""
    if faces:
        stamp = max((r["mtime"] for r in faces), default="")

    return {
        "tool": "Tools/delivery_census.py",
        "verdict": "UNSHIPPED_FACES_PRESENT" if unshipped else "NOTHING_UNSHIPPED",
        "evidence_cutoff": stamp[:10] or time.strftime("%Y-%m-%d"),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "head_sha": head,
        "origin_ref_sha": origin,
        "counts": {
            "changed_total": len(rows),
            "faces_total": len(faces),
            "unshipped": len(unshipped),
            "twins_already_on_origin": len(twins),
            "deleted": sum(1 for r in faces if r["state"] == "deleted"),
            "scratch": len(scratch),
            "unshipped_bytes": sum(r["bytes"] for r in unshipped),
        },
        "oldest_unshipped": ({"path": oldest["path"],
                              "state": oldest["state"],
                              "age_hours": oldest["age_hours"],
                              "mtime": oldest["mtime"],
                              "bytes": oldest["bytes"]} if oldest else None),
        "by_root": dict(sorted(by_root.items(), key=lambda kv: -kv[1]["unshipped"])),
        "unshipped": unshipped,
        "twins_already_on_origin": twins,
        "method": ("git status --porcelain -z; HEAD and origin/main blobs read through "
                   "one git cat-file --batch; text compared after CRLF->LF, binaries raw; "
                   "shipped=True iff the disk bytes equal the origin blob (or the path is "
                   "deleted / the remote has no such path and nothing to land)."),
    }


# ------------------------------------------------------------------ commands


def cmd_run() -> int:
    try:
        face = build_census()
    except Exception as exc:  # noqa: BLE001 - mechanism failure is reported, not hidden
        print("DELIVERY-CENSUS MECHANISM FAILURE: %s" % exc)
        return 2
    os.makedirs(os.path.dirname(FACE), exist_ok=True)
    with open(FACE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    c = face["counts"]
    print("DELIVERY-CENSUS %s | unshipped=%d (%d bytes) | twins=%d | scratch=%d | head=%s" % (
        face["verdict"], c["unshipped"], c["unshipped_bytes"], c["twins_already_on_origin"],
        c["scratch"], face["head_sha"][:10] or "?"))
    for root, agg in list(face["by_root"].items())[:8]:
        print("  %-16s unshipped=%-4d bytes=%d" % (root, agg["unshipped"], agg["bytes"]))
    if face["oldest_unshipped"]:
        o = face["oldest_unshipped"]
        print("  oldest: %s (%s, %.1fh)" % (o["path"], o["state"], o["age_hours"] or 0.0))
    return 0


def is_ancestor(sha: str) -> bool:
    """The face is computed against a HEAD that is then committed, so the
    honest staleness question is reachability, not equality (r2766: a face
    that never says STALE can never be healed; a face that says STALE the
    moment it is committed is a red nobody can ever clear)."""
    if not sha:
        return False
    p = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                       cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode == 0


def cmd_check() -> int:
    if not os.path.isfile(FACE):
        print("DELIVERY-CENSUS CHECK: face absent")
        return 1
    with open(FACE, encoding="utf-8") as fh:
        face = json.load(fh)
    if not is_ancestor(face.get("head_sha")):
        print("DELIVERY-CENSUS CHECK: STALE face (head %s not reachable from %s)" % (
            str(face.get("head_sha"))[:10], rev_sha("HEAD")[:10]))
        return 3
    c = face.get("counts", {})
    rows = face.get("unshipped", [])
    if c.get("unshipped") != len(rows):
        print("DELIVERY-CENSUS CHECK: FAILED count %s != rows %d" % (c.get("unshipped"), len(rows)))
        return 1
    expect = "UNSHIPPED_FACES_PRESENT" if rows else "NOTHING_UNSHIPPED"
    if face.get("verdict") != expect:
        print("DELIVERY-CENSUS CHECK: FAILED verdict %s vs %s" % (face.get("verdict"), expect))
        return 1
    if any(r.get("scratch") for r in rows):
        print("DELIVERY-CENSUS CHECK: FAILED scratch path inside face rows")
        return 1
    print("DELIVERY-CENSUS CHECK OK verdict=%s unshipped=%d twins=%d" % (
        face["verdict"], len(rows), c.get("twins_already_on_origin", 0)))
    return 0


def cmd_selftest() -> int:
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    leg("L1 norm_eol CRLF==LF", norm_eol(b"a\r\nb") == b"a\nb")
    leg("L2 binary kept raw", norm_eol(b"\x00\r\n") == b"\x00\r\n")
    leg("L3 norm idempotent", norm_eol(norm_eol(b"x\r\ny")) == norm_eol(b"x\r\ny"))
    leg("L4 digest ignores line endings", digest(b"a\r\nb") == digest(b"a\nb"))
    leg("L5 digest separates bytes", digest(b"a\nb") != digest(b"a\nc"))

    parsed = parse_status(b" M a.txt\0?? b.txt\0D  c.txt\0")
    leg("L6 parse three states", parsed == [(" M", "a.txt"), ("??", "b.txt"), ("D ", "c.txt")])

    ren = parse_status(b"R  new.txt\0old.txt\0?? z.txt\0")
    leg("L7 rename drops the source", ren == [("R ", "new.txt"), ("??", "z.txt")])

    leg("L8 scratch detected", is_scratch("results/_s6_r2736.err"))
    leg("L9 face not scratch", not is_scratch("docs/daily_report/REPORT-2026-12-12.md"))
    leg("L10 bucket of docs face", bucket("docs/live_usage/LIVE.json") == "docs/live_usage")
    leg("L11 bucket of results face", bucket("results/etf_book_no_trade_band.json") == "results")
    leg("L12 bucket of scratch", bucket("results/_s6_r2736.err") == "(underscore-scratch)")
    leg("L12b root scratch", is_scratch("_dec_now.txt") and not is_scratch("docs/x.md"))

    # verdict rule, re-derived from the same predicate build_census uses
    def verdict(rows):
        return "UNSHIPPED_FACES_PRESENT" if [r for r in rows if not r["shipped"]] else "NOTHING_UNSHIPPED"

    leg("L13 zero unshipped -> NOTHING", verdict([{"shipped": True}]) == "NOTHING_UNSHIPPED")
    leg("L14 one unshipped -> PRESENT", verdict([{"shipped": True}, {"shipped": False}]) == "UNSHIPPED_FACES_PRESENT")

    bad = [n for n, ok in legs if not ok]
    for name, ok in legs:
        print("  %-36s %s" % (name, "ok" if ok else "FAIL"))
    print("DELIVERY-CENSUS SELFTEST %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    if cmd == "selftest":
        return cmd_selftest()
    print("usage: delivery_census.py run|check|selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
