"""A face that cannot say "my input was rewritten" stays green through every rebase (r1311/r1850).

Three published faces -- `etf_book_width_gate_headroom`, `etf_book_ladder_year_axis`,
`etf_book_voltarget_dial` -- were re-derived in memory on 2026-12-13 (r2851) and all three
came back DRIFT: the readers were holding numbers priced on the 2026-12-09 panel while the
panel itself already stood on 2026-12-11. Their `check()` bodies only re-add their own
arithmetic, so they agree with themselves and never print STALE (r1935: a self-recompute is
not an observation of the world).

This module gives such a face two independent rulers, both cheap enough to run every pass:

  bar ruler   the face's `evidence_cutoff` against the panel's own last bar. Same ruler the
              production card uses (`etf_equity_alpha.panel_bar` / `staleness_note`), imported
              rather than copied so there is one definition in the repo.
  pin ruler   a `inputs_digest` map recorded when the face was written: the sha16 of the
              producer script and of every face/file it read. A rebase that swaps the code,
              or a writer that moves an upstream face under the reader, changes the bytes and
              nothing else -- the business bar stays honestly equal, which is why the bar
              ruler alone cannot see it (r1589/r1590).

Both rulers answer "I could not check" as STALE, never as fine (r98/E318: unreadable and
clean must not print the same word). A face written before this module existed has no pin
map; that is reported as `NO_INPUT_FINGERPRINT`, which is the truth, and the chain pays one
rebuild to fix it.

Usage inside a producer:

    import face_input_gate as FIG
    INPUTS = ["results/etf_capacity_frontier_wide.json", "scripts/etf_equity_alpha.py"]
    # in the writer
    out["inputs_digest"] = FIG.pins(INPUTS, script=__file__)
    # at the very top of check()
    reasons = FIG.stale_reasons(face, INPUTS, script=__file__)
    if reasons:
        print("CHECK STALE: " + "; ".join(reasons))
        return 3

    python scripts/face_input_gate.py selftest
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

try:
    import etf_equity_alpha as A          # panel_bar / staleness_note: one copy in the repo
except Exception:                          # noqa: BLE001  a missing pandas is UNREADABLE, not a pass
    A = None

PIN_KEY = "inputs_digest"
_UNSET = object()      # "caller did not hand me a panel" is not the same as "there is no panel"
SENTENCE_NO_PIN = ("NO_INPUT_FINGERPRINT: the face has no %s -- it can only ask whether its "
                   "own arithmetic still adds up (r1311)" % PIN_KEY)


def sha16(path, root=None):
    """sha16 of a file's bytes, or None when it cannot be read. None is not 'unchanged'."""
    p = path if os.path.isabs(path) else os.path.join(root or ROOT, path)
    try:
        with open(p, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    except OSError:
        return None


def _rel(path, root=None):
    p = path if os.path.isabs(path) else os.path.join(root or ROOT, path)
    try:
        return os.path.relpath(p, root or ROOT).replace("\\", "/")
    except ValueError:
        return str(path)


def pins(paths, script=None, root=None):
    """{repo-relative path: sha16} for everything the face measured on.

    The producer script itself is always pinned: a rebase that swaps the code under the
    writer is exactly the r1589 defect, and the business bar cannot see it. A path that
    cannot be read is recorded as None so the next `check` says UNREADABLE instead of fine.
    """
    root = root or ROOT
    todo = list(paths or [])
    if script is not None:
        todo.append(script)
    out = {}
    for p in todo:
        out[_rel(p, root)] = sha16(p, root)
    return dict(sorted(out.items()))


def panel_bar():
    """The panel's last bar, or None when it cannot be read."""
    if A is None:
        return None
    return A.panel_bar()


def stale_reasons(face, paths=None, script=None, root=None, panel=_UNSET):
    """Every independent reason this face cannot claim to be current. Empty list = current.

    `paths` is the declared input list the producer passes at write time; the pin map is
    also re-checked key by key, so a face that pinned something the caller forgot to declare
    still gets its ruler (and a face that pinned nothing gets named).
    """
    if not isinstance(face, dict):
        return ["UNREADABLE face payload"]
    reasons = []
    root = root or ROOT

    # ---- bar ruler ------------------------------------------------------------
    cutoff = None
    for k in ("evidence_cutoff", "cutoff", "asof"):
        if k in face and not isinstance(face[k], (dict, list)):
            cutoff = face[k]
            break
    pb = panel_bar() if panel is _UNSET else panel
    if pb is None:
        reasons.append("UNREADABLE panel bar (no probe file) -- 'not stale' must not be the default (r98)")
    elif cutoff is None:
        reasons.append("UNREADABLE face cutoff")
    elif str(pb) > str(cutoff):
        reasons.append("STALE face cutoff %s is older than the panel's last bar %s" % (cutoff, pb))

    # ---- pin ruler ------------------------------------------------------------
    recorded = face.get(PIN_KEY)
    if not isinstance(recorded, dict) or not recorded:
        reasons.append(SENTENCE_NO_PIN)
        return reasons
    want = pins(paths or [], script=script, root=root)
    for rel, got in want.items():
        old = recorded.get(rel, "<not pinned>")
        if got is None:
            reasons.append("UNREADABLE input %s" % rel)
        elif old == "<not pinned>":
            reasons.append("UNPINNED input %s (written before it was pinned)" % rel)
        elif old != got:
            reasons.append("STALE input %s moved (%s -> %s)" % (rel, old, got))
    for rel in sorted(set(recorded) - set(want)):
        # a pin the caller no longer declares: still checked, never silently dropped
        got = sha16(rel, root)
        if got is None:
            reasons.append("UNREADABLE input %s (pinned, now missing)" % rel)
        elif recorded[rel] != got:
            reasons.append("STALE input %s moved (%s -> %s)" % (rel, recorded[rel], got))
    return reasons


def selftest():
    fails = []

    def ok(name, cond):
        if not cond:
            fails.append(name)
            print("FAIL", name)
        else:
            print("ok  ", name)

    tmp = tempfile.mkdtemp(prefix="fig_")
    a = os.path.join(tmp, "a.json")
    with open(a, "w", encoding="utf-8") as fh:
        json.dump({"v": 1}, fh)
    face = {"evidence_cutoff": "2026-12-11", PIN_KEY: pins([a], root=tmp)}
    same = stale_reasons(face, [a], root=tmp, panel="2026-12-11")
    ok("L1 same bytes, same bar -> current", same == [])

    moved = stale_reasons(face, [a], root=tmp, panel="2026-12-12")
    ok("L2 a panel bar past the face is STALE", any("older than the panel" in r for r in moved))

    with open(a, "w", encoding="utf-8") as fh:
        json.dump({"v": 2}, fh)
    byt = stale_reasons(face, [a], root=tmp, panel="2026-12-11")
    ok("L3 same bar, changed bytes -> STALE on the pin", any("moved" in r for r in byt))
    ok("L3b the pin reason names the file", any("a.json" in r for r in byt))

    ok("L4 no pin map -> NO_INPUT_FINGERPRINT, never OK",
       any("NO_INPUT_FINGERPRINT" in r for r in
           stale_reasons({"evidence_cutoff": "2026-12-11"}, [a], root=tmp, panel="2026-12-11")))

    gone = os.path.join(tmp, "gone.json")
    ok("L5 a pinned input that vanished is UNREADABLE, not unchanged",
       any("UNREADABLE" in r for r in
           stale_reasons({"evidence_cutoff": "2026-12-11", PIN_KEY: {gone: "deadbeef"}},
                         [gone], root=tmp, panel="2026-12-11")))

    ok("L6 an unreadable panel bar is never 'fine'",
       any("UNREADABLE panel" in r for r in
           stale_reasons(face, [a], root=tmp, panel=None) or []))
    ok("L6b face without cutoff is UNREADABLE",
       any("UNREADABLE face cutoff" in r for r in
           stale_reasons({PIN_KEY: pins([a], root=tmp)}, [a], root=tmp, panel="2026-12-11")))

    extra = os.path.join(tmp, "extra.json")
    with open(extra, "w", encoding="utf-8") as fh:
        json.dump({"v": 3}, fh)
    f2 = {"evidence_cutoff": "2026-12-11", PIN_KEY: pins([a], root=tmp)}
    ok("L7 a pin the caller stopped declaring is still checked",
       any("extra.json" in r for r in
           stale_reasons(dict(f2, **{PIN_KEY: dict(f2[PIN_KEY], **{_rel(extra, tmp): "0000"})}),
                         [a], root=tmp, panel="2026-12-11")))
    ok("L8 a non-dict payload is UNREADABLE", stale_reasons(None) == ["UNREADABLE face payload"])

    print("SELFTEST", "PASS" if not fails else "FAIL", "%d/%d" % (8 - len(fails), 8))
    return 0 if not fails else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "selftest":
        return selftest()
    print("unknown command %r" % argv[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
