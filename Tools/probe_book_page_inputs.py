"""Is the book page older than any of the faces it quotes? (r2472)

`scripts/etf_book_ceo_page.py` runs at leg ~233 of `Tools/s6_chain_bmc.py`, but sixteen
of the faces that page prints are produced LATER in the same trip (futures_sleeve,
idle_cash, positions, premium_forward, ...).  So on every trip where a bar lands, the page
a reader opens declares the new bar while those sections still carry the previous one --
the r1294 shape: a section behind the headline is not an error, but the page has no way
to catch up until the next trip, hours later.

r2223 solved the same shape for ONE face with a probe at the END of the chain that asks a
cheap question (mtimes only) and pays for a rebuild only when the answer is yes.  This is
the same probe, generalised: the page's own JSON names every artifact it quotes
(`artifact` / `path` / `receipt` keys), so the probe reads the page, walks those pointers,
and compares their mtimes against the page's.

Three rules the face keeps:
  1. only files that exist are judged -- a quoted face missing from disk is named as
     missing, never read as "older" or as a pass (r1850: an absent face is not evidence);
  2. the word STALE is printed only for "input newer than page" -- the one drift a rebuild
     repairs -- with the count and the worst lag in minutes;
  3. the page's own family (docs/live_book/) and the page itself are never inputs, so a
     rebuild cannot make the next probe red forever.

Usage:
    python Tools/probe_book_page_inputs.py check     # rc0 fresh / rc3 STALE / rc3 face missing
    python Tools/probe_book_page_inputs.py run       # rebuild the page (paid only on rc3)
    python Tools/probe_book_page_inputs.py selftest  # offline, proves rc3 is spoken
"""
import glob
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_DIR = os.path.join(ROOT, "docs", "live_book")
WRITER = os.path.join("scripts", "etf_book_ceo_page.py")
POINTER_KEYS = ("artifact", "path", "receipt", "receipts_declared")
SUFFIXES = (".json", ".csv", ".parquet", ".md")


def latest_page(page_dir=PAGE_DIR):
    """The page the reader opens: the newest LIVE-BOOK-<date>.json by name."""
    pages = sorted(glob.glob(os.path.join(page_dir, "LIVE-BOOK-*.json")))
    return pages[-1] if pages else None


def _walk(value, out):
    if isinstance(value, dict):
        for k, v in value.items():
            if k in POINTER_KEYS:
                if isinstance(v, str):
                    out.add(v)
                elif isinstance(v, list):
                    out.update(x for x in v if isinstance(x, str))
            _walk(v, out)
    elif isinstance(value, list):
        for v in value:
            _walk(v, out)


def quoted_inputs(page, root=ROOT):
    """Repo-relative files the page JSON names, excluding the page's own family.

    Returns (existing, missing) as two sorted lists of normalised repo-relative paths."""
    try:
        with open(page, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:                                            # noqa: BLE001
        return [], []
    raw = set()
    _walk(doc, raw)
    page_abs = os.path.abspath(page)
    existing, missing = [], []
    for p in raw:
        q = p.replace("\\", "/").strip()
        if not q or not q.lower().endswith(SUFFIXES):
            continue
        if q.startswith("./"):
            q = q[2:]
        if q.startswith("docs/live_book/"):
            continue
        # some sections print the resolved absolute path (r1781: the field carries what the
        # reader can open); whether it is relative or absolute, judge the file it names.
        abs_p = q if os.path.isabs(q) else os.path.join(root, *q.split("/"))
        if os.path.isabs(q):
            q = os.path.relpath(abs_p, root).replace("\\", "/")
        if os.path.abspath(abs_p) == page_abs:
            continue
        (existing if os.path.exists(abs_p) else missing).append(q)
    return sorted(set(existing)), sorted(set(missing))


def judge(page, root=ROOT):
    """(rc, lines). rc0 fresh, rc3 STALE or face missing."""
    if not page or not os.path.exists(page):
        return 3, ["face missing: no book page to judge (%s)" % (page or PAGE_DIR)]
    page_abs = os.path.join(root, *page.split("/")) if not os.path.isabs(page) else page
    pm = os.path.getmtime(page_abs)
    existing, missing = quoted_inputs(page_abs, root)
    newer = []
    for q in existing:
        m = os.path.getmtime(os.path.join(root, *q.split("/")))
        if m > pm:
            newer.append((m - pm, q))
    newer.sort(reverse=True)
    name = os.path.basename(page_abs)
    miss = ("; %d quoted face(s) missing from disk (%s) -- absent is not fresh"
            % (len(missing), ", ".join(missing[:4]) + ("…" if len(missing) > 4 else ""))
            if missing else "")
    if newer:
        worst = newer[0]
        return 3, ["STALE: %s is older than %d of the %d faces it quotes -- worst %s by "
                   "%.1f min%s"
                   % (name, len(newer), len(existing), worst[1], worst[0] / 60.0, miss)]
    if not existing:
        return 3, ["face missing: %s names no quoted artifact on disk (cannot be judged fresh)%s"
                   % (name, miss)]
    margin = min(os.path.getmtime(os.path.join(root, *q.split("/"))) for q in existing)
    return 0, ["OK %s is at least as new as all %d faces it quotes (widest margin %.1f min)%s"
               % (name, len(existing), (pm - margin) / 60.0, miss)]


def check(page=None):
    rc, lines = judge(page or latest_page())
    for ln in lines:
        print(ln)
    return rc


def writer_command(rc, lines):
    """Which half of the writer this drift needs (pure, so a selftest can ask it).

    r2522: `run` is the NEW-BAR writer and returns 0 without writing whenever the bar
    already has its page -- so on 2026-12-06 the probe paid 40s, the writer printed
    `no new bar ... nothing written`, and the page stayed older than 29 of the 68 faces
    it quotes. Both halves were right on their own and together they made an
    unhealable red. The writer's own `rebuild` mode rewrites THAT pricing day's page
    in place (no date moves, no reader-day invented), which is exactly the repair
    "an input is newer than the page" asks for.
    """
    txt = " ".join(lines or [])
    if rc == 3 and "STALE" in txt:
        return "rebuild"          # page exists for its own day, an input moved later
    return "run"                  # no page yet (or unreadable): the normal writer


def run():
    page = latest_page()
    rc, lines = judge(page) if page else (3, ["face missing: no book page"])
    cmd = writer_command(rc, lines)
    r = subprocess.run([sys.executable, WRITER, cmd], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900)
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    print("%s (%s): %s" % (WRITER, cmd, tail[0][:180]))
    if r.returncode != 0:
        return r.returncode
    # a writer that returns 0 without writing is exactly the r2522 hole: say what is
    # true now, and let the exit code carry it so the next trip does not trust a 0.
    rc2, lines2 = judge(latest_page())
    print(lines2[0] if lines2 else "")
    return 0 if rc2 == 0 else 3


def selftest():
    legs = []

    def _t(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    with tempfile.TemporaryDirectory() as td:
        pdir = os.path.join(td, "docs", "live_book")
        rdir = os.path.join(td, "results")
        os.makedirs(pdir)
        os.makedirs(rdir)
        page = os.path.join(pdir, "LIVE-BOOK-2026-12-04.json")
        a = os.path.join(rdir, "a.json")
        b = os.path.join(rdir, "b.json")
        for p in (a, b):
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("{}")
        with open(page, "w", encoding="utf-8") as fh:
            json.dump({"priced_bar": "2026-12-04",
                       "sec_a": {"artifact": "results/a.json"},
                       "sec_b": {"path": "results\\b.json"},
                       "sources": {"ticket": "results/b.json"}},
                      fh)
        os.utime(a, (1000, 1000))
        os.utime(b, (1000, 1000))
        os.utime(page, (2000, 2000))

        rc, lines = judge(page, td)
        _t("all inputs older -> rc0", rc == 0, "%s" % lines[:1])
        _t("backslash pointer resolves (b counted, not missing)",
           "missing" not in " ".join(lines), "%s" % lines[:1])

        os.utime(b, (2600, 2600))
        rc, lines = judge(page, td)
        txt = " ".join(lines)
        _t("one newer input -> rc3", rc == 3, txt[:120])
        _t("says STALE", "STALE" in txt, txt[:120])
        _t("names the newer face", "results/b.json" in txt, txt[:160])
        _t("counts 1 of 2", "older than 1 of the 2" in txt, txt[:160])

        os.utime(page, (2600, 2600))
        rc, lines = judge(page, td)
        _t("equal mtimes are not stale (strict >)", rc == 0, "%s" % lines[:1])

        rc, lines = judge(os.path.join(pdir, "LIVE-BOOK-2099-01-01.json"), td)
        _t("missing page -> rc3 face missing",
           rc == 3 and "face missing" in " ".join(lines), "%s" % lines[:1])

        with open(page, "w", encoding="utf-8") as fh:
            json.dump({"sec": {"artifact": "results/gone.json"}}, fh)
        os.utime(page, (2000, 2000))
        rc, lines = judge(page, td)
        _t("quoted face absent from disk -> rc3, says missing, not stale",
           rc == 3 and "face missing" in " ".join(lines)
           and "STALE" not in " ".join(lines), "%s" % lines[:1])

        with open(page, "w", encoding="utf-8") as fh:
            json.dump({"me": {"artifact": "docs/live_book/LIVE-BOOK-2026-12-04.json"},
                       "sec_a": {"artifact": "results/a.json"}}, fh)
        os.utime(page, (2000, 2000))
        exist, miss = quoted_inputs(page, td)
        _t("own family is not an input", exist == ["results/a.json"], "%s %s" % (exist, miss))

        with open(page, "w", encoding="utf-8") as fh:
            json.dump({"sec": {"artifact": "results/a.json"},
                       "ok": True}, fh)
        os.utime(page, (2000, 2000))
        rc, _ = judge(page, td)
        _t("a page naming one on-disk input is judgeable", rc == 0, "rc=%d" % rc)

    # r2522: the repair path must be chosen from the drift, not hard-coded -- calling
    # `run` on a stale page is a writer that returns 0 without writing (measured).
    _t("stale drift chooses the in-place rebuild",
       writer_command(3, ["STALE: LIVE-BOOK-20261204.json is older than 29 ..."]) == "rebuild",
       writer_command(3, ["STALE: x"]))
    _t("a missing page uses the new-bar writer",
       writer_command(3, ["face missing: no book page to judge"]) == "run",
       writer_command(3, ["face missing"]))
    _t("a fresh page needs no writer at all",
       writer_command(0, ["OK ... at least as new"]) == "run",
       writer_command(0, ["OK"]))

    bad = [n for n, ok, _ in legs if not ok]
    for n, ok, d in legs:
        print("%s %s %s" % ("PASS" if ok else "FAIL", n, d))
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 2


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "check").lower()
    if cmd == "check":
        return check()
    if cmd == "run":
        return run()
    if cmd == "selftest":
        return selftest()
    print("usage: probe_book_page_inputs.py [check|run|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
