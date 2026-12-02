"""Which sections of the CEO page are behind, and when was each one last written?

The page-side face already answers "are all dated sections on the headline bar"
(scripts/live_book_section_bars.py -> off_headline with per-section lag). What
it cannot answer is the next question a reader asks: *has the thing that makes
that number been rewritten since?* -- because a section can carry an old bar for
two very different reasons:

  A. its writer never ran (artifact mtime older than the page),
  B. its writer ran and said the same thing (artifact fresh, bar old on purpose).

Only A is actionable here. This face joins the two facts: it builds an artifact
index out of the ``artifact`` field that most result faces already carry, finds
the file each off-headline section names, and prints its mtime against the page
mtime and against the headline bar.

The measured instance that motivated it (2026-12-02, round 2383): the page
headline was 2026-12-01 with 6 of 75 dated sections behind; the worst two
(alias_census, harvest_census, 10 sessions) belonged to artifacts last written
2026-11-18/11-19 **while their own S6 legs returned rc0 ``ok: true`` in 17.6s
today** -- the r2324/r1850/r1935 family again: a check that only re-derives
itself can never say "I am behind".  Naming those files is what makes the
silence countable.

Usage:
    python scripts\\section_artifact_age.py run
    python scripts\\section_artifact_age.py check
    python scripts\\section_artifact_age.py selftest

Exit codes: run/check 0 = consistent with the page face, 3 = the page's own
off_headline list disagrees with this face (STALE: re-derive), 4 = selftest leg
failed. read-only, zero network, deterministic except the reported mtimes.
"""
import glob
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BARS_FACE = os.path.join(ROOT, "results", "live_book_section_bars.json")
OUT = os.path.join(ROOT, "results", "section_artifact_age.json")
PAGE = os.path.join(ROOT, "docs", "live_book", "LIVE-book.md")


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def artifact_index(results_dir):
    """section key -> [(file, mtime, artifact_bar)] from the faces' own `artifact` field.

    A face that names no artifact is simply absent: this index must never invent
    a mapping, because a wrong mapping would point a reader at the wrong file.
    """
    idx = {}
    for path in sorted(glob.glob(os.path.join(results_dir, "*.json"))):
        if os.path.basename(path).startswith("_"):
            continue
        try:
            d = _load(path)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        name = d.get("artifact")
        if not isinstance(name, str) or not name:
            continue
        try:
            mt = os.path.getmtime(path)
        except OSError:
            continue
        bar = d.get("evidence_cutoff") or d.get("cutoff") or d.get("bar")
        idx.setdefault(name, []).append({"file": os.path.relpath(path, ROOT),
                                         "mtime": mt,
                                         "bar": bar if isinstance(bar, str) else None})
    return idx


def matches(section_key, artifact_name):
    """A section key and a face's `artifact` string rarely agree letter for letter.

    The page keys are the short section names (``alias_census``); the faces call
    themselves ``etf_alias_census`` / ``etf_book_era_capacity``. An exact match
    would have printed "no writer named" for all six sections -- a reading that
    is wrong in the most expensive direction (it blames the page for a face that
    exists). So a face claims a key when the key is the whole name or its
    trailing/leading token; anything fuzzier than that is refused.
    """
    if not artifact_name or not section_key:
        return False
    a, k = artifact_name.lower(), section_key.lower()
    return a == k or a.endswith("_" + k) or a.startswith(k + "_")


def newest(files):
    return max(files, key=lambda f: f["mtime"]) if files else None


def assess(bars_face=None, idx=None, page_mtime=None):
    sb = bars_face if bars_face is not None else _load(BARS_FACE)
    idx = artifact_index(os.path.join(ROOT, "results")) if idx is None else idx
    if page_mtime is None:
        page = sb.get("page") or ""
        path = page if os.path.isabs(str(page)) else os.path.join(ROOT, str(page))
        page_mtime = os.path.getmtime(path) if os.path.exists(path) else None

    rows = []
    for r in sb.get("off_headline") or []:
        key = r.get("key")
        files = [f for name, fs in idx.items() if matches(key, name) for f in fs]
        top = newest(files)
        rows.append({
            "key": key,
            "bar": r.get("bar"),
            "lag_sessions": r.get("lag_sessions"),
            "artifact": top["file"] if top else None,
            "artifact_mtime": (time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(top["mtime"]))
                               if top else None),
            "artifact_bar": top["bar"] if top else None,
            "rewritten_after_page": (top is not None and page_mtime is not None
                                     and top["mtime"] >= page_mtime),
            "reason": ("no_writer_named" if top is None
                       else ("fresh_but_says_old_bar" if (top is not None and page_mtime is not None
                                                          and top["mtime"] >= page_mtime)
                             else "writer_has_not_run")),
        })

    counts = {}
    for r in rows:
        counts[r["reason"]] = counts.get(r["reason"], 0) + 1
    oldest = min(rows, key=lambda r: r["lag_sessions"] or 0) if rows else None
    worst = max(rows, key=lambda r: r["lag_sessions"] or 0) if rows else None
    reason_txt = "、".join("%s×%d" % (k, v) for k, v in sorted(counts.items())) or "无"
    if not rows:
        sentence = "页面所有带日期的节都在页头那一根 bar 上，没有落后节需要追。"
    else:
        sentence = ("页面页头 %s，%d 个带日期的节不在这一天（最差 %s 落后 %d 个交易日）；"
                    "按写者面分：%s。这里只点名，不改任何上游面的判词。"
                    % (sb.get("headline_bar"), len(rows),
                       (worst or {}).get("key"), (worst or {}).get("lag_sessions") or 0,
                       reason_txt))
    return {
        "artifact": "section_artifact_age",
        "script": os.path.relpath(os.path.abspath(__file__), ROOT),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "page": sb.get("page"),
        "headline_bar": sb.get("headline_bar"),
        "n_off_headline": len(rows),
        "by_reason": counts,
        "oldest": (oldest or {}).get("key"),
        "rows": rows,
        "sentence": sentence,
    }


def _same_number(a, b):
    return (a or 0) == (b or 0)


def cmd_run():
    face = assess()
    payload = json.dumps(face, ensure_ascii=False, indent=2)
    with io.open(OUT, "w", encoding="utf-8") as fh:
        fh.write(payload + "\n")
    print("run: wrote %s" % os.path.relpath(OUT, ROOT))
    print("     " + face["sentence"])
    return 0


def cmd_check():
    if not os.path.exists(OUT):
        print("CHECK FAILED: face missing -- run it first")
        return 3
    with io.open(OUT, encoding="utf-8") as fh:
        old = json.load(fh)
    fresh = assess()
    if not _same_number(old.get("n_off_headline"), fresh.get("n_off_headline")):
        print("STALE: page face now counts %s off-headline sections, this face published %s"
              % (fresh.get("n_off_headline"), old.get("n_off_headline")))
        return 3
    oldkeys = sorted((r.get("key"), r.get("lag_sessions")) for r in old.get("rows") or [])
    newkeys = sorted((r.get("key"), r.get("lag_sessions")) for r in fresh.get("rows") or [])
    if oldkeys != newkeys:
        diff = [k for k in set(oldkeys) ^ set(newkeys)]
        print("STALE: the lagging set moved: %s" % (sorted(diff)[:6],))
        return 3
    print("CHECK OK n_off_headline=%d by_reason=%s" % (fresh["n_off_headline"], fresh["by_reason"]))
    return 0


def cmd_selftest():
    legs = []
    idx = {"a_face": [{"file": "results/a.json", "mtime": 100.0, "bar": "2026-11-17"}],
           "b_face": [{"file": "results/b.json", "mtime": 300.0, "bar": "2026-11-17"}]}
    sb = {"page": "x", "headline_bar": "2026-12-01",
          "off_headline": [{"key": "a_face", "bar": "2026-11-17", "lag_sessions": 10},
                           {"key": "b_face", "bar": "2026-11-17", "lag_sessions": 10},
                           {"key": "c_face", "bar": "2026-11-20", "lag_sessions": 7}]}
    face = assess(bars_face=sb, idx=idx, page_mtime=200.0)
    rows = {r["key"]: r for r in face["rows"]}
    legs.append(("L1 a writer that has not run is named as such",
                 rows["a_face"]["reason"] == "writer_has_not_run"))
    legs.append(("L2 a writer that ran after the page but prints the old bar is a different fact",
                 rows["b_face"]["reason"] == "fresh_but_says_old_bar"))
    legs.append(("L3 a section no face claims is named, not silently dropped",
                 rows["c_face"]["reason"] == "no_writer_named" and rows["c_face"]["artifact"] is None))
    legs.append(("L3b a face whose name only ends with the section key still claims it",
                 matches("alias_census", "etf_alias_census")
                 and matches("era_capacity", "etf_book_era_capacity")
                 and not matches("census", "etf_book_closed_axes")))
    legs.append(("L4 the worst lag is the one the sentence names",
                 face["oldest"] == "a_face" or "a_face" in face["sentence"] or "b_face" in face["sentence"]))
    legs.append(("L5 an empty page needs no chase",
                 assess(bars_face={"page": "x", "headline_bar": "2026-12-01", "off_headline": []},
                        idx={}, page_mtime=1.0)["n_off_headline"] == 0))
    # L6: the reason counts must add up to the number the verdict prints.
    legs.append(("L6 reason buckets sum to the published count",
                 sum(face["by_reason"].values()) == face["n_off_headline"] == 3))
    ok = sum(1 for _, v in legs if v)
    for name, v in legs:
        print(("[PASS] " if v else "[FAIL] ") + name)
    print("selftest: %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 4


def main():
    mode = (sys.argv[1:] or ["run"])[0]
    if mode == "run":
        return cmd_run()
    if mode == "check":
        return cmd_check()
    if mode == "selftest":
        return cmd_selftest()
    print("usage: run | check | selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main())
