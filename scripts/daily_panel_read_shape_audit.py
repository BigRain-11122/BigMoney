"""Which face of data/daily does each consumer actually see -- 48 instruments, or 1,676?

Why this file exists (r2491, answering r2490's open question)
------------------------------------------------------------
r2490 counted 42 consumers that enumerate `data/daily/` without a dedupe token
and called them "exposed". It also left its own limitation on the record: *"the
42 do not dedupe IN THEIR OWN FILE -- live/paper.py goes through PATHS.daily_dir,
so how many are really exposed is unverified until the shared loader is read."*

Reading the shared loader answers it, and the answer reverses the framing:

  config/settings.py  PATHS.daily_dir is a path string. It dedupes nothing.
  live/paper.py:172   the loop keeps `f[:-4].isdigit()` -- i.e. only BARE 6-digit
                      names. That is a guard, not a dedupe.
  knowledge/panel_gate.py:124  canonically keys stems and refuses twins.

And the panel's shape is not "48 instruments stored twice". It is:

    1,725 csv files
    1,724 live stems        = 48 bare 6-digit + 1,676 exchange-prefixed
    1,676 distinct instruments
        48 twins            (the same instrument under a bare and a prefixed name)
    1 frozen research slice (510880_t73.csv)

So `f[:-4].isdigit()` does NOT double-count -- it selects the **48-instrument
core48 face** and turns its back on 1,628 of the 1,676 instruments (2.9%). A
naive `glob("*.csv")` does the opposite: it sees all 1,724 live stems plus the
frozen slice, so a stem-keyed reader counts 48 instruments twice and names the
slice `510880_t73` as an instrument.

Both are silent: the code runs, the numbers print, no exception. The only thing
that differs is which face of the panel the answer describes. This face measures
that, per file, by **executing each file's own guard expression** against the
real directory listing (not by reading it and guessing), and it prints the
universe each site would see.

States (per enumeration site, then per file = worst site):

  BARE_DIGIT    keeps only bare 6-digit stems          -> 48 instruments
  CANONICAL     canonicalizes / prefers the longer name -> 1,676 instruments
  TWIN_AWARE    keys bare and prefixed under one code   -> 1,676 instruments
  NO_GUARD      takes every .csv                        -> 1,725 stems
                                                          (48 dupes + 1 frozen slice)
  UNMEASURABLE  guard exists but cannot be evaluated    -> None, never 0

Usage
-----
    python scripts\\daily_panel_read_shape_audit.py run [--json out.json]
    python scripts\\daily_panel_read_shape_audit.py check
    python scripts\\daily_panel_read_shape_audit.py selftest
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY_DIR = os.path.join(ROOT, "data", "daily")
OUT = os.path.join(ROOT, "results", "daily_panel_read_shape_audit.json")
R2490 = os.path.join(ROOT, "results", "daily_panel_dedupe_census.json")

SCAN_DIRS = ("scripts", "Tools", "firm", "live", "monitor")

LIVE_STEM = re.compile(r"^(?:sh|sz)?\d{6}$")
PREFIXED = re.compile(r"^(?:sh|sz)(\d{6})$")

# An enumeration of the directory (as opposed to naming one file).
ENUM_LINE = re.compile(
    r"(?:glob(?:\.glob)?\s*\(|listdir\s*\(|iterdir\s*\(|os\.walk\s*\()", re.IGNORECASE
)

# A path that resolves to data/daily (and not to data/astock_daily or data/options/daily).
DAILY_PATH = re.compile(
    r"(?:PATHS\.daily_dir"
    r"|(?<![\w.])daily_dir(?![\w])"
    r"|[\"']data[\"']\s*,\s*[\"']daily[\"']"
    r"|data[\\/]+daily(?![\w])"
    r"|[\"']daily[\"']\s*[,)]"
    r")"
)
ASSIGN = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*(.+)$")

# Guards that act on a filename or its stem.
GUARD_EXPR = re.compile(
    r"(?:"
    r"[A-Za-z_]\w*(?:\[:-4\])?\.isdigit\(\)(?:\s+and\s+len\([^)]*\)\s*==\s*6)?"
    r"|[A-Za-z_]\w*\[:-4\]\.isdigit\(\)"
    r"|[A-Za-z_]\w*\.startswith\(\s*\(?\s*[\"'][a-z]{2}[\"']"
    r")"
)
CANON_TOKEN = re.compile(
    r"canonical_symbol|canonical|stem_key|serving_file|_dedupe|LIVE_STEM|twin"
)


def _first_bar(path):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            next(fh, None)
            for line in fh:
                if line.strip():
                    return line.split(",")[0].strip()
    except OSError:
        return None
    return None


def twin_history(daily_dir, twins):
    """Which face of a twin is the shorter history -- measured, not assumed."""
    shorter = 0
    worst = 0.0
    samples = []
    for code in sorted(twins):
        names = twins[code]
        bare = [n for n in names if n.isdigit()]
        pref = [n for n in names if not n.isdigit()]
        if not bare or not pref:
            continue
        fb = _first_bar(os.path.join(daily_dir, bare[0] + ".csv"))
        fp = _first_bar(os.path.join(daily_dir, pref[0] + ".csv"))
        if not fb or not fp or fb <= fp:
            continue
        shorter += 1
        years = (int(fb[:4]) - int(fp[:4])) + (int(fb[5:7]) - int(fp[5:7])) / 12.0
        worst = max(worst, years)
        if len(samples) < 3:
            samples.append({"code": code, "bare_first": fb, "prefixed_first": fp,
                            "years_lost": round(years, 2)})
    return {"bare_is_the_shorter_face": shorter, "twins": len(twins),
            "worst_years_lost": round(worst, 2), "samples": samples}


def panel_faces(daily_dir=None):
    """Measure which face each reading rule lands on. Independent recompute."""
    daily_dir = daily_dir or DAILY_DIR
    stems = sorted(
        os.path.basename(n)[:-4]
        for n in os.listdir(daily_dir)
        if n.lower().endswith(".csv")
    )
    live = [s for s in stems if LIVE_STEM.match(s)]
    bare = [s for s in live if s.isdigit()]
    prefixed = [s for s in live if PREFIXED.match(s)]
    by_code = {}
    for s in live:
        m = PREFIXED.match(s)
        by_code.setdefault(m.group(1) if m else s, []).append(s)
    twins = {k: v for k, v in by_code.items() if len(v) > 1}
    frozen = [s for s in stems if not LIVE_STEM.match(s)]
    hist = twin_history(daily_dir, twins)
    return {
        "files": len(stems),
        "live_stems": len(live),
        "bare_6digit": len(bare),
        "prefixed": len(prefixed),
        "distinct_instruments": len(by_code),
        "twins": len(twins),
        "frozen_slices": frozen,
        "phantom_symbols_under_no_guard": sorted(list(twins) + frozen),
        "twin_history": hist,
    }


def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def daily_aliases(text):
    """Names bound to the data/daily directory, by closure over assignments.

    `os.listdir(DAILY)` says nothing on its own; `DAILY = os.path.join(ROOT,
    "data", "daily")` is what makes it a site. Resolving the alias is what keeps
    this face from reporting every directory enumeration in the repo (r2490's
    first-cut failure, repeated here once and caught by the eyeball).
    """
    aliases = {"daily_dir"}  # the conventional parameter name
    lines = text.splitlines()
    changed = True
    while changed:
        changed = False
        for line in lines:
            m = ASSIGN.match(line)
            if not m:
                continue
            name, rhs = m.group(1), m.group(2)
            if name in aliases:
                continue
            if DAILY_PATH.search(rhs):
                aliases.add(name)
                changed = True
                continue
            if name in ("d", "f", "x", "i", "p", "s", "n"):
                continue  # loop variables: too common to follow a chain through
            # follow a chain only when the alias is the *whole* path or the first
            # argument of a path constructor -- not whenever its name appears
            for a in aliases:
                if rhs.strip() == a or re.match(
                    rf"^\s*(?:os\.path\.join|os\.path\.abspath|Path|pathlib\.Path|str)\s*\(\s*{re.escape(a)}\s*[,)]",
                    rhs,
                ):
                    aliases.add(name)
                    changed = True
                    break
    return aliases


def extract_sites(text):
    """Every enumeration of data/daily plus the guard it applies in the next lines."""
    lines = text.splitlines()
    aliases = daily_aliases(text)
    sites = []
    for i, line in enumerate(lines):
        if not ENUM_LINE.search(line):
            continue
        # the enumerated target must be data/daily itself, not a sibling directory
        if not (DAILY_PATH.search(line) or any(
            re.search(rf"(?<![\w.]){re.escape(a)}(?![\w])", line) for a in aliases
        )):
            continue
        window = "\n".join(lines[i + 1: i + 10])
        guard = None
        for k, nxt in enumerate(lines[i + 1: i + 9], start=1):
            m = GUARD_EXPR.search(nxt)
            if m:
                guard = {"expr": m.group(0), "line": i + 1 + k}
                break
        canon = bool(CANON_TOKEN.search(window))
        pref = bool(re.search(r"startswith\(\s*\(?\s*[\"'][a-z]{2}[\"']", window))
        digit = bool(re.search(r"isdigit\(\)", window))
        # a site that never opens a file cannot mis-price a bar: it counts paths
        opens = bool(re.search(r"read_csv|io\.open|open\(|csv\.reader|readlines", window))
        if canon:
            kind = "CANONICAL"
        elif pref and digit:
            kind = "TWIN_AWARE"
        elif guard is not None:
            kind = "BARE_DIGIT" if "isdigit" in guard["expr"] else "PREFIX_ONLY"
        else:
            kind = "NO_GUARD"
        sites.append(
            {
                "line": i + 1,
                "source_line": line.strip()[:160],
                "guard_expr": guard["expr"] if guard else None,
                "kind": kind,
                "opens_files": opens,
            }
        )
    return sites


def eval_guard(expr, name):
    """Execute the file's own guard expression on one real filename.

    A guard we cannot evaluate returns None (unmeasurable), never 0 -- 'we could
    not tell' must not print as 'it filters everything out'.
    """
    if not expr:
        return True
    stem = name[:-4] if name.lower().endswith(".csv") else name
    env = {"f": name, "fn": name, "name": name, "stem": stem, "file": name}
    try:
        return bool(eval(expr, {"__builtins__": {}}, env))  # noqa: S307 - repo-internal guard text
    except Exception:
        return None


def site_universe(site, names):
    """How many stems this site would see, measured on the real directory."""
    if site["kind"] in ("CANONICAL", "TWIN_AWARE"):
        return len({(PREFIXED.match(n[:-4]).group(1) if PREFIXED.match(n[:-4]) else n[:-4])
                    for n in names if LIVE_STEM.match(n[:-4])})
    if site["kind"] == "NO_GUARD":
        return len(names)
    kept = 0
    unknown = 0
    for n in names:
        ok = eval_guard(site["guard_expr"], n)
        if ok is None:
            unknown += 1
        elif ok:
            kept += 1
    if unknown:
        return None
    return kept


def classify_file(path, names):
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    sites = extract_sites(text)
    if not sites:
        return None
    for s in sites:
        s["universe"] = site_universe(s, names)
    measured = [s for s in sites if s["universe"] is not None]
    worst = max(measured, key=lambda s: s["universe"]) if measured else None
    return {
        "path": os.path.relpath(path, ROOT).replace("\\", "/"),
        "sites": sites,
        "worst_universe": worst["universe"] if worst else None,
        "worst_kind": worst["kind"] if worst else "UNMEASURABLE",
        "worst_opens_files": worst["opens_files"] if worst else None,
    }


def build(root=None):
    root = root or ROOT
    daily = os.path.join(root, "data", "daily")
    faces = panel_faces(daily)
    names = sorted(n for n in os.listdir(daily) if n.lower().endswith(".csv"))
    rows = []
    for sub in SCAN_DIRS:
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if not name.endswith(".py"):
                continue
            try:
                row = classify_file(os.path.join(base, name), names)
            except OSError as exc:
                rows.append({"path": f"{sub}/{name}", "error": str(exc),
                             "worst_kind": "UNREADABLE", "worst_universe": None})
                continue
            if row:
                rows.append(row)

    bare = faces["bare_6digit"]
    distinct = faces["distinct_instruments"]
    files_n = faces["files"]
    for row in rows:
        u = row.get("worst_universe")
        row["opens_files"] = row.pop("worst_opens_files", None)
        if u is None:
            row["face"] = "UNMEASURABLE"
        elif u <= bare:
            row["face"] = "CORE48_ONLY"
        elif u >= files_n:
            # a site that never opens a file cannot mis-price a bar; say so instead
            # of calling a path counter "exposed"
            row["face"] = ("ALL_FILES_INCL_PHANTOMS" if row["opens_files"]
                           else "COUNTS_PATHS_ONLY")
        else:
            row["face"] = "DEDUPED_FULL"

    buckets = {}
    for row in rows:
        buckets[row["face"]] = buckets.get(row["face"], 0) + 1

    r2490_exposed = []
    if os.path.exists(R2490):
        with io.open(R2490, encoding="utf-8") as fh:
            r2490_exposed = sorted(json.load(fh).get("consumers", {}).get("exposed", []))
    by_path = {r["path"]: r for r in rows}
    split = {"CORE48_ONLY": [], "DEDUPED_FULL": [], "ALL_FILES_INCL_PHANTOMS": [],
             "COUNTS_PATHS_ONLY": [], "UNMEASURABLE": [], "NOT_FOUND": []}
    for p in r2490_exposed:
        row = by_path.get(p)
        if row is None:
            split["NOT_FOUND"].append(p)
        else:
            split.setdefault(row["face"], []).append(p)

    return {
        "face": "daily_panel_read_shape_audit",
        "round": 2497,
        "machine": "bm-c",
        "method": ("per-site guard extraction + execution of the file's own guard "
                   "expression against the real 1725-file listing; face measured on disk"),
        "panel": faces,
        "r2490_exposed_count": len(r2490_exposed),
        "r2490_split": {k: sorted(v) for k, v in split.items()},
        "counts": buckets,
        "rows": sorted(rows, key=lambda r: (r["face"], r["path"])),
        "verdict_rule": {
            "CORE48_ONLY": f"keeps <= {bare} stems -> sees the core48 face, not the {distinct}-instrument panel",
            "DEDUPED_FULL": f"canonicalizes or twin-keys -> sees all {distinct} instruments once",
            "ALL_FILES_INCL_PHANTOMS": (f"no guard -> {files_n} stems: {faces['twins']} instruments "
                                        f"counted twice + frozen slice(s) named as instruments"),
            "COUNTS_PATHS_ONLY": ("no guard but the site never opens a file -> counts paths, "
                                  "cannot mis-price a bar (still prints 1725, not 1676)"),
            "UNMEASURABLE": "guard text present but not evaluable -> None, never 0",
        },
        "faces_named": {
            "core48": "bare 6-digit files, history from 2020-01-02",
            "wide": "exchange-prefixed files, full history back to listing",
            "frozen": "research slices such as 510880_t73.csv -- never an instrument",
        },
        # what a no-guard site hands to its symbol loop, measured on the real listing
        "phantom_evidence": {
            "stems_seen": faces["files"],
            "distinct_after_canonical": faces["distinct_instruments"],
            "overcount": faces["files"] - faces["distinct_instruments"],
            "named_as_symbols_but_not_instruments": faces["phantom_symbols_under_no_guard"][:5],
            "phantom_count": len(faces["phantom_symbols_under_no_guard"]),
            "core48_share_of_panel_pct": round(100.0 * faces["bare_6digit"]
                                               / faces["distinct_instruments"], 2),
        },
    }


def write(path=OUT):
    data = build()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return data


def _face_map(data):
    return {r["path"]: r.get("face") for r in data.get("rows", [])
            if isinstance(r, dict) and r.get("path")}


def check(path=OUT):
    """Re-derive from the live tree and answer three ways, not two.

    r2496 left this leg permanently red: two sibling faces were added after
    publication, the per-file verdicts did not move at all, and this check
    called that CHECK FAILED. That is the r1934/r1850 family again -- a drift
    the check refuses to name STALE never gets rewritten by the chain.

      * same path, different verdict     -> CHECK FAILED (rc4): a real defect
      * sites added / vanished, or panel moved -> STALE (rc3): the face is
        older than the tree, and a rewrite is the fix (not a code change)
    """
    if not os.path.exists(path):
        print(f"STALE: face missing at {path}")
        return 3
    with io.open(path, encoding="utf-8") as fh:
        pub = json.load(fh)
    live = build()
    pub_map, live_map = _face_map(pub), _face_map(live)
    flipped = sorted(p for p in set(pub_map) & set(live_map) if pub_map[p] != live_map[p])
    added = sorted(set(live_map) - set(pub_map))
    gone = sorted(set(pub_map) - set(live_map))
    if flipped:
        for p in flipped:
            print(f"CHECK FAILED: verdict flipped {p}: "
                  f"published={pub_map[p]} live={live_map[p]}")
        return 4
    if added or gone or pub.get("panel") != live.get("panel"):
        bits = []
        if added:
            bits.append(f"{len(added)} new site(s): {', '.join(added[:5])}")
        if gone:
            bits.append(f"{len(gone)} vanished: {', '.join(gone[:5])}")
        if pub.get("panel") != live.get("panel"):
            bits.append("panel moved")
        print(f"STALE: published r{pub.get('round')} face no longer describes the tree -- "
              + "; ".join(bits))
        return 3
    p = live["panel"]
    print(f"CHECK_OK face={live['face']} files={p['files']} live_stems={p['live_stems']} "
          f"bare={p['bare_6digit']} prefixed={p['prefixed']} distinct={p['distinct_instruments']} "
          f"core48_only={live['counts'].get('CORE48_ONLY', 0)} "
          f"full={live['counts'].get('DEDUPED_FULL', 0)} "
          f"all_files={live['counts'].get('ALL_FILES_INCL_PHANTOMS', 0)}")
    return 0


def selftest():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as exc:
            legs.append((name, False, str(exc)))

    names = ["512010.csv", "sh512010.csv", "510300.csv", "510880_t73.csv", "sz159915.csv"]

    def t_digit():
        sites = extract_sites('for f in sorted(os.listdir(PATHS.daily_dir)):\n'
                             '    if not (f.endswith(".csv") and f[:-4].isdigit()):\n'
                             '        continue\n')
        assert len(sites) == 1, sites
        assert sites[0]["kind"] == "BARE_DIGIT", sites[0]
        u = site_universe(sites[0], names)
        assert u == 2, u  # 512010 + 510300

    def t_no_guard():
        sites = extract_sites('names = sorted(os.listdir("data/daily"))\nfor f in names:\n'
                              '    pass\n')
        assert sites and sites[0]["kind"] == "NO_GUARD", sites
        assert site_universe(sites[0], names) == len(names)

    def t_canonical():
        sites = extract_sites('for f in sorted(os.listdir(PATHS.daily_dir)):\n'
                              '    stem = f[:-4]\n'
                              '    code = stem_key(stem)\n')
        assert sites[0]["kind"] == "CANONICAL", sites[0]
        assert site_universe(sites[0], names) == 3, site_universe(sites[0], names)

    def t_twin_aware():
        sites = extract_sites('for f in sorted(os.listdir(PATHS.daily_dir)):\n'
                              '    stem = f[:-4]\n'
                              '    if stem.isdigit() and len(stem) == 6:\n'
                              '        files.setdefault(stem, {})["bare"] = f\n'
                              '    elif stem.startswith(("sh", "sz")) and stem[2:].isdigit():\n'
                              '        pass\n')
        assert sites[0]["kind"] == "TWIN_AWARE", sites[0]

    def t_unmeasurable():
        assert eval_guard("f[[:-4].isdigit()", "512010.csv") is None
        assert eval_guard(None, "512010.csv") is True

    def t_no_site():
        assert extract_sites('x = "see data/daily for details"\n') == []

    def t_sibling_dir_is_not_a_site():
        # the failure this face was born with: enumerating another directory that
        # merely mentions 'daily' in its name or nearby must not be a site
        snippet = ('MINUTE = os.path.join("data", "minute_feed")\n'
                   'DAILY = os.path.join("data", "daily")\n'
                   'codes = sorted(os.path.basename(p)[:-4] for p in glob.glob("data/minute_feed/*.csv"))\n'
                   'for f in sorted(os.listdir(MINUTE)):\n'
                   '    pass\n')
        assert extract_sites(snippet) == [], extract_sites(snippet)
        astock = ('PER = os.path.join("data", "astock_daily", "per")\n'
                  'files = sorted(os.listdir(PER))\n')
        assert extract_sites(astock) == []

    def t_alias_resolution():
        snippet = ('D = os.path.join(ROOT, "data", "daily")\n'
                   'for f in sorted(os.listdir(D)):\n'
                   '    if not f[:-4].isdigit():\n'
                   '        continue\n')
        sites = extract_sites(snippet)
        assert len(sites) == 1 and sites[0]["kind"] == "BARE_DIGIT", sites

    def t_panel_arithmetic():
        p = panel_faces()
        assert p["bare_6digit"] + p["prefixed"] == p["live_stems"], p
        assert p["distinct_instruments"] == p["live_stems"] - p["twins"], p
        assert p["files"] >= p["live_stems"], p

    def t_frozen_is_phantom():
        p = panel_faces()
        ph = p["phantom_symbols_under_no_guard"]
        assert p["frozen_slices"], p["frozen_slices"]
        for s in p["frozen_slices"]:
            assert s in ph, (s, ph[:5])

    def t_worst_site_wins():
        row = classify_file(os.path.join(ROOT, "live", "paper.py"), names)
        assert row is not None
        assert row["worst_kind"] in ("BARE_DIGIT", "NO_GUARD"), row["worst_kind"]

    def _check_against(mutate):
        import contextlib
        import io as _io
        import tempfile
        d = build()
        mutate(d)
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        buf = _io.StringIO()
        try:
            with io.open(path, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            with contextlib.redirect_stdout(buf):
                rc = check(path)
        finally:
            os.unlink(path)
        return rc, buf.getvalue()

    def t_check_verdict_flip_is_failed():
        def flip(d):
            for r in d["rows"]:
                if r["path"] == "live/paper.py":
                    r["face"] = "DEDUPED_FULL" if r["face"] != "DEDUPED_FULL" else "CORE48_ONLY"
        rc, out = _check_against(flip)
        assert rc == 4, (rc, out)
        assert "CHECK FAILED" in out and "STALE" not in out, out

    def t_check_new_site_is_stale():
        # the r2496 failure mode: a sibling face appears, every published
        # verdict still holds, and the check must ask for a rewrite, not a fix
        def drop_one(d):
            d["rows"] = [r for r in d["rows"] if r["path"] != "live/paper.py"]
            d["counts"] = build()["counts"]  # counts alone must not decide
        rc, out = _check_against(drop_one)
        assert rc == 3, (rc, out)
        assert "STALE" in out and "CHECK FAILED" not in out, out

    def t_check_missing_face_is_stale():
        import tempfile
        rc = check(os.path.join(tempfile.gettempdir(), "no-such-face-r2497.json"))
        assert rc == 3, rc

    for name, fn in [
        ("bare-digit guard keeps only bare 6-digit stems", t_digit),
        ("no guard sees every csv", t_no_guard),
        ("canonicalize maps twins to one instrument", t_canonical),
        ("bare+prefix twin keying is not a digit filter", t_twin_aware),
        ("unevaluable guard is None, never 0", t_unmeasurable),
        ("a mention of data/daily is not an enumeration", t_no_site),
        ("a sibling directory is not data/daily", t_sibling_dir_is_not_a_site),
        ("an alias bound to data/daily is a site", t_alias_resolution),
        ("panel arithmetic: bare+prefixed=live, live-twins=distinct", t_panel_arithmetic),
        ("frozen slices are named phantoms, not instruments", t_frozen_is_phantom),
        ("file verdict is the worst site, not the best", t_worst_site_wins),
        ("a flipped verdict is CHECK FAILED, not STALE", t_check_verdict_flip_is_failed),
        ("a new site is STALE, not CHECK FAILED", t_check_new_site_is_stale),
        ("a missing face is STALE, not a silent pass", t_check_missing_face_is_stale),
    ]:
        leg(name, fn)

    ok = sum(1 for _, passed, _ in legs if passed)
    for name, passed, err in legs:
        print(("PASS " if passed else "FAIL ") + name + (f"  [{err}]" if err else ""))
    print(f"selftest {ok}/{len(legs)}")
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        out = OUT
        for i, a in enumerate(argv):
            if a == "--json" and i + 1 < len(argv):
                out = argv[i + 1]
        data = write(out)
        p = data["panel"]
        print(f"files={p['files']} live_stems={p['live_stems']} bare={p['bare_6digit']} "
              f"prefixed={p['prefixed']} distinct={p['distinct_instruments']} twins={p['twins']}")
        print(f"counts={data['counts']}")
        for k, v in data["r2490_split"].items():
            print(f"  r2490_exposed -> {k}: {len(v)}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
