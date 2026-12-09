"""What one day is worth, section by section -- the calibration the CEO page's warning lacks.

r2469 turned the page's bar mixing inside out: the problem stopped being "sections stuck behind
the headline" (11 -> 7) and became "24 sections read a bar *newer* than the headline". The audit
face says those must not be subtracted from the page's amounts, but it gives no scale: is one bar
worth 0.01 pp or 3 pp? This face answers exactly that and prices nothing new.

Method, deliberately indirect:

* There is no 12-04 ticket page (the book has not decided on that bar), so the 12-03 -> 12-04
  move of these sections CANNOT be measured here. Say so; never estimate it.
* What can be measured is what one *book day* does to the same fields: the two published page
  JSONs (12-02 and 12-03) are flattened and compared leaf by leaf. That is a reference magnitude
  for the confusion, not the difference itself.
* Leaves are matched under the section key on a `/` boundary -- `/cash` must not claim
  `/cash_ladder`, which is what a naive startswith does.
* Three states, because "no move" and "no comparison" are different facts: MOVED, ALL_IDENTICAL
  (every leaf under the section compared equal -- a measured zero, printed as zero, not as
  "unmeasured"), NOT_COMPARABLE (no leaf shared between the two days). Money leaves are those
  whose own name carries the `_cny` token, wherever it sits.

Usage:
    python scripts/etf_book_ahead_day_weight.py run
    python scripts/etf_book_ahead_day_weight.py check
    python scripts/etf_book_ahead_day_weight.py selftest
"""
import glob
import io
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT = os.path.join(ROOT, "results", "live_book_section_bars.json")
PAGE_DIR = os.path.join(ROOT, "docs", "live_book")
OUT = os.path.join(ROOT, "results", "etf_book_ahead_day_weight.json")
SCHEMA = "etf_book_ahead_day_weight/v1"

# A money leaf is named, not guessed: yuan fields carry `_cny` somewhere in the leaf name
# (`capacity_cny`, `one_lot_notional_cny`, `annual_cny_spot`). Testing only endswith put
# `annual_cny_spot` in the unit bucket and printed a yuan jump as a "non-money" move.
MONEY_TOKEN = "_cny"
SKIP_KEYS = ("schema", "generated", "ts", "elapsed_sec", "wall_clock", "built_at")
# The same names, but applied at every depth: a page rewrite that only moves a run stamp is
# the same input, and a check that cannot tell "rewritten" from "changed" never says STALE
# (r2611: the fingerprint and the comparison must use the same ruler).
VOLATILE_KEYS = SKIP_KEYS


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _normalise(obj):
    """Drop run stamps at every level; everything else is content."""
    if isinstance(obj, dict):
        return {k: _normalise(v) for k, v in obj.items() if k not in VOLATILE_KEYS}
    if isinstance(obj, list):
        return [_normalise(v) for v in obj]
    return obj


def _fingerprint(doc):
    """sha256 of the normalised content: stamp-only rewrites keep it, real edits move it."""
    blob = json.dumps(_normalise(doc or {}), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _inputs(prev_doc, today_doc):
    """The three documents this face is a function of, fingerprinted on content."""
    return {
        "audit": _fingerprint(_load(AUDIT)) if os.path.exists(AUDIT) else None,
        "prev_page": _fingerprint(prev_doc),
        "today_page": _fingerprint(today_doc),
    }


def flatten(obj, prefix=""):
    """{json_path: leaf_value} for a page document; containers themselves are not leaves."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not prefix and k in SKIP_KEYS:
                continue
            out.update(flatten(v, "%s/%s" % (prefix, k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(flatten(v, "%s/%d" % (prefix, i)))
    else:
        out[prefix] = obj
    return out


def is_money(path):
    """Money leaf = its own name carries the `_cny` token somewhere (not only as a suffix)."""
    leaf = str(path or "").rsplit("/", 1)[-1]
    return MONEY_TOKEN in leaf


def leaves_under(leaves, key):
    """Leaves of `key` in a flattened document, matched on a path boundary.

    `startswith("/cash")` would also take `/cash_ladder/...`; the boundary check is the whole
    reason this helper exists (the same family as the section-key false join in r2217).
    """
    head = "/" + str(key)
    return {p: v for p, v in (leaves or {}).items()
            if p == head or p.startswith(head + "/")}


def _delta(a, b):
    """Numeric difference when both sides are numbers; otherwise None (no unit invented)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(b) - float(a)
    return None


def one_day(prev_leaves, today_leaves, key):
    """How far one book day moved the leaves under `key`."""
    a = leaves_under(prev_leaves, key)
    b = leaves_under(today_leaves, key)
    shared = sorted(set(a) & set(b))
    moved = []
    identical = 0
    for p in shared:
        d = _delta(a[p], b[p])
        if d is not None and d != 0.0:
            moved.append({"path": p, "prev": a[p], "today": b[p], "delta": d})
        elif d is not None or a[p] == b[p]:
            identical += 1
    money = [m for m in moved if is_money(m["path"])]
    unit = [m for m in moved if not is_money(m["path"])]
    biggest = lambda rows: (max(rows, key=lambda x: abs(x["delta"])) if rows else None)
    if moved:
        state = "MOVED"
    elif identical:
        state = "ALL_IDENTICAL"
    else:
        state = "NOT_COMPARABLE"
    return {"state": state, "n_shared": len(shared), "n_identical": identical,
            "n_moved": len(moved), "money_day": biggest(money), "unit_day": biggest(unit),
            "n_only_prev": len(set(a) - set(b)), "n_only_today": len(set(b) - set(a))}


def build(audit, prev_doc, today_doc):
    """The face. Pure function of the audit plus the two published page documents."""
    head = (audit or {}).get("headline_bar")
    ahead_keys = list((audit or {}).get("ahead_keys") or [])
    by_key = (audit or {}).get("by_key") or {}
    pl, tl = flatten(prev_doc or {}), flatten(today_doc or {})
    rows = []
    for k in ahead_keys:
        row = {"key": k, "bar": by_key.get(k)}
        # The audit's ahead list is authoritative; the bar map only labels. A key missing from
        # by_key keeps its row (bar=None) rather than being dropped from a face a reader sees.
        row.update(one_day(pl, tl, k))
        rows.append(row)
    moved = [r for r in rows if r["state"] == "MOVED"]
    money_rows = [r for r in moved if r["money_day"]]
    unit_rows = [r for r in moved if r["unit_day"]]
    top = lambda rs, f: ({"key": max(rs, key=lambda r: abs(float(r[f]["delta"])))["key"],
                          "path": max(rs, key=lambda r: abs(float(r[f]["delta"])))[f]["path"],
                          "delta": max(rs, key=lambda r: abs(float(r[f]["delta"])))[f]["delta"]}
                         if rs else None)
    if not ahead_keys:
        verdict = "NO_AHEAD"
    elif moved:
        verdict = "AHEAD_DAY_HAS_WEIGHT"
    elif any(r["state"] == "ALL_IDENTICAL" for r in rows):
        verdict = "AHEAD_DAY_IS_FLAT"
    else:
        verdict = "AHEAD_NOT_COMPARABLE"
    return {
        "schema": SCHEMA,
        "evidence_cutoff": head,
        "headline_bar": head,
        "one_book_day": {
            "from": (today_doc or {}).get("__prev_bar__"),
            "to": None,
            "n_shared_leaves": len(set(pl) & set(tl)),
        },
        "verdict": verdict,
        "n_ahead": len(rows),
        "n_moved": len(moved),
        "n_all_identical": sum(1 for r in rows if r["state"] == "ALL_IDENTICAL"),
        "n_not_comparable": sum(1 for r in rows if r["state"] == "NOT_COMPARABLE"),
        "top_money_day": top(money_rows, "money_day"),
        "top_unit_day": top(unit_rows, "unit_day"),
        "rows": rows,
        "reading": (
            "每节读的是比页头更新的一根 bar；这里量的是**同一批字段一个账面日动多少**"
            "（12-02→12-03 两页逐叶比较），给读者一个量级；**不是** 12-03→12-04 的实际差额"
            "——那一根没有票面，本面不估它。ALL_IDENTICAL＝那天该节每个叶子都相等（量到的零），"
            "NOT_COMPARABLE＝两天没有共同的叶子（量不了，不是零）。"),
    }


def _pages():
    """(prev_doc, prev_bar, today_doc, today_bar) for the two newest published pages."""
    files = sorted(glob.glob(os.path.join(PAGE_DIR, "LIVE-BOOK-*.json")))
    files = [f for f in files if not f.endswith(".latest.json")]
    if len(files) < 2:
        return None
    return files[-2], files[-1]


def _bar_of(doc, path):
    """The page's own priced bar, read off the document (never off the file name)."""
    for k in ("priced_bar", "evidence_cutoff"):
        v = (doc or {}).get(k)
        if isinstance(v, str) and len(v) >= 10:
            return v[:10]
    t = (doc or {}).get("ticket") or {}
    for k in ("priced_bar", "evidence_cutoff"):
        v = t.get(k) if isinstance(t, dict) else None
        if isinstance(v, str) and len(v) >= 10:
            return v[:10]
    return None


def _selftest():
    ok = 0
    # 1: path boundary -- /cash must not claim /cash_ladder
    leaves = {"/cash/rate_pct": 1.0, "/cash_ladder/rung7": 9}
    assert list(leaves_under(leaves, "cash")) == ["/cash/rate_pct"]
    ok += 1
    # 2: money token anywhere in the leaf name, not only as a suffix
    assert is_money("/a/annual_cny_spot") and is_money("/a/x_cny") and not is_money("/a/pp")
    ok += 1
    # 3: a section whose leaves all compared equal is a MEASURED zero, not "unmeasured"
    r = one_day({"/q/x": 1}, {"/q/x": 1}, "q")
    assert r["state"] == "ALL_IDENTICAL" and r["n_moved"] == 0, r
    ok += 1
    # 4: a section with no shared leaf is NOT_COMPARABLE, not a zero
    r = one_day({"/q/x": 1}, {"/q/y": 2}, "q")
    assert r["state"] == "NOT_COMPARABLE" and r["n_shared"] == 0, r
    ok += 1
    # 5: moved rows keep money and unit buckets apart and pick the largest of each
    r = one_day({"/c/a_cny": 1, "/c/b_cny": 5, "/c/pp": 1.0},
                {"/c/a_cny": 2, "/c/b_cny": 900, "/c/pp": 1.7}, "c")
    assert r["money_day"]["path"] == "/c/b_cny" and r["unit_day"]["path"] == "/c/pp", r
    ok += 1
    # 6: nothing ahead -> NO_AHEAD; a clean page is green, not "not comparable"
    f = build({"headline_bar": "2026-12-03", "ahead_keys": [], "by_key": {}}, {}, {})
    assert f["verdict"] == "NO_AHEAD" and f["n_ahead"] == 0, f
    ok += 1
    # 7: a key the bar map does not label keeps its row instead of vanishing
    f = build({"headline_bar": "2026-12-03", "ahead_keys": ["ghost"], "by_key": {}},
              {"ghost": {"x": 1}}, {"ghost": {"x": 2}})
    assert len(f["rows"]) == 1 and f["rows"][0]["bar"] is None, f
    ok += 1
    # 8: verdict follows the rows -- flat when every section compared equal
    f = build({"headline_bar": "2026-12-03", "ahead_keys": ["q"], "by_key": {"q": "2026-12-04"}},
              {"q": {"x": 1}}, {"q": {"x": 1}})
    assert f["verdict"] == "AHEAD_DAY_IS_FLAT", f
    ok += 1
    # 9: the documents are flattened through lists too, and run metadata never counts as a leaf
    assert flatten({"a": [{"b": 1}], "schema": "x"}) == {"/a/0/b": 1}
    ok += 1
    # 10: two rewrites that only move run stamps are the same input (r2611) -- at every depth
    a = {"generated": "2026-12-08T10:00:00", "x": 1, "nested": {"ts": "a", "y": 2}}
    b = {"generated": "2026-12-08T15:30:00", "x": 1, "nested": {"ts": "b", "y": 2}}
    assert _fingerprint(a) == _fingerprint(b), (_fingerprint(a), _fingerprint(b))
    ok += 1
    # 11: a real content change must move the fingerprint
    c = {"generated": "2026-12-08T10:00:00", "x": 1, "nested": {"ts": "a", "y": 3}}
    assert _fingerprint(a) != _fingerprint(c)
    ok += 1
    # 12: key order is not content -- a re-serialised page keeps its fingerprint
    assert _fingerprint({"a": 1, "b": 2}) == _fingerprint({"b": 2, "a": 1})
    ok += 1
    # No hand-written denominator: the first version of this line printed "9/8 PASS" the
    # moment a leg was added, which is a report that cannot be trusted about itself.
    print("selftest %d legs PASS" % ok)
    return 0


def _pair():
    got = _pages()
    if not got:
        return None
    prev_path, today_path = got
    prev_doc, today_doc = _load(prev_path), _load(today_path)
    face = build(_load(AUDIT), prev_doc, today_doc) if os.path.exists(AUDIT) else None
    return prev_path, today_path, prev_doc, today_doc, face


def run():
    if not os.path.exists(AUDIT):
        print("REFUSE: no section-bars audit at %s -- cannot name the ahead sections"
              % os.path.relpath(AUDIT, ROOT))
        return 2
    got = _pages()
    if not got:
        print("REFUSE: fewer than two published pages in %s -- one book day is not measurable"
              % os.path.relpath(PAGE_DIR, ROOT))
        return 2
    prev_path, today_path = got
    prev_doc, today_doc = _load(prev_path), _load(today_path)
    face = build(_load(AUDIT), prev_doc, today_doc)
    face["one_book_day"] = {
        "from": _bar_of(prev_doc, prev_path),
        "to": _bar_of(today_doc, today_path),
        "from_page": os.path.relpath(prev_path, ROOT).replace(os.sep, "/"),
        "to_page": os.path.relpath(today_path, ROOT).replace(os.sep, "/"),
        "n_shared_leaves": face["one_book_day"]["n_shared_leaves"],
    }
    face["inputs"] = _inputs(prev_doc, today_doc)
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1))
    print("verdict=%s ahead=%d moved=%d all_identical=%d not_comparable=%d headline=%s"
          % (face["verdict"], face["n_ahead"], face["n_moved"], face["n_all_identical"],
             face["n_not_comparable"], face["headline_bar"]))
    tm, tu = face["top_money_day"], face["top_unit_day"]
    if tm:
        print("  biggest one-book-day money move under an ahead section: %s %+.0f"
              % (tm["path"], tm["delta"]))
    if tu:
        print("  biggest non-money move: %s %+.4g" % (tu["path"], tu["delta"]))
    print("  -> %s" % os.path.relpath(OUT, ROOT).replace(os.sep, "/"))
    return 0


def check():
    """Re-derive and compare. Drift in the INPUTS is STALE (the chain pays to re-run);
    different numbers from the same inputs is a real defect and must not say STALE -- a chain
    leg only re-runs when its output mentions STALE or a missing face (r1850/r1934).
    """
    if not os.path.exists(OUT):
        print("face missing: %s" % os.path.relpath(OUT, ROOT).replace(os.sep, "/"))
        return 3
    got = _pages()
    if not got or not os.path.exists(AUDIT):
        print("STALE: an input is gone (audit %s, pages %s)"
              % (os.path.relpath(AUDIT, ROOT), os.path.relpath(PAGE_DIR, ROOT)))
        return 3
    prev_path, today_path = got
    prev_doc, today_doc = _load(prev_path), _load(today_path)
    cur = build(_load(AUDIT), prev_doc, today_doc)
    cur["one_book_day"] = {"from": _bar_of(prev_doc, prev_path),
                           "to": _bar_of(today_doc, today_path),
                           "from_page": os.path.relpath(prev_path, ROOT).replace(os.sep, "/"),
                           "to_page": os.path.relpath(today_path, ROOT).replace(os.sep, "/"),
                           "n_shared_leaves": cur["one_book_day"]["n_shared_leaves"]}
    cur["inputs"] = _inputs(prev_doc, today_doc)
    pub = _load(OUT)
    if pub == cur:
        print("OK: %s re-derives (%s, ahead=%d)"
              % (os.path.relpath(OUT, ROOT).replace(os.sep, "/"), cur["verdict"],
                 cur["n_ahead"]))
        return 0
    # A page rewritten under the same bar moves the leaves without moving the cutoff: that is
    # the input changing, so the chain must be paid to re-run (r1850). Stamp-only rewrites do
    # not reach this branch -- the fingerprint ignores them.
    pub_inputs, cur_inputs = pub.get("inputs"), cur.get("inputs")
    if pub_inputs is not None and pub_inputs != cur_inputs:
        print("STALE: input content moved (audit %s->%s, today page %s->%s)"
              % ((pub_inputs or {}).get("audit"), (cur_inputs or {}).get("audit"),
                 (pub_inputs or {}).get("today_page"), (cur_inputs or {}).get("today_page")))
        return 3
    moved = ((pub.get("one_book_day") or {}).get("to") != (cur.get("one_book_day") or {}).get("to")
             or pub.get("evidence_cutoff") != cur.get("evidence_cutoff")
             or pub.get("n_ahead") != cur.get("n_ahead"))
    if moved:
        print("STALE: inputs advanced (published %s / one day to %s -> now %s / %s)"
              % (pub.get("evidence_cutoff"), (pub.get("one_book_day") or {}).get("to"),
                 cur.get("evidence_cutoff"), (cur.get("one_book_day") or {}).get("to")))
        return 3
    print("CHECK FAILED: same inputs, published numbers do not re-derive")
    return 3


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return _selftest()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    print("usage: etf_book_ahead_day_weight.py [run|check|selftest]")
    return 1


if __name__ == "__main__":
    sys.exit(main())
