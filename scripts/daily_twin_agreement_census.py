"""Do the 48 twin pairs actually agree where they overlap?

Why this file exists (r2496, inheriting r2491's twin_history)
------------------------------------------------------------
`data/daily/` serves 48 instruments from two files each: the bare 6-digit face
(`510300.csv`, core48, 2020-01-02 onward) and the exchange-prefixed wide face
(`sh510300.csv`, 2012-05-28 onward). r2490 counted them, r2491 measured which
universe each reader's guard produces and how many years the bare face lacks.

Nobody measured the thing that decides whether any of that matters: **on the
dates both files carry, do they say the same prices?** The repo already holds
two dedupe rules that pick OPPOSITE winners:

  knowledge/panel_gate.py  PanelInventory.serving_file  -> bare wins o prefixed
  scripts/etf_composite_pf.py  _dedupe  (sorted by len)  -> prefixed overwrites bare
  live/paper.py  load_core                               -> bare only (isdigit gate)

If the overlap is price-identical, the winner choice is harmless: it changes the
sample START, never a value. If it is not, then which rule a reader uses changes
its backtest. That is a decision-grade fact, so this face measures it per pair
instead of asserting it in one consumer (theme_judge_p1 asserts its own panel and
would only fail after the fact).

States (per twin pair)
----------------------
  AGREE_OVERLAP      every overlapping bar matches to TOL_REL on close/volume/amount
  DISAGREE_OVERLAP   some overlapping bar differs by more than TOL_REL (magnitude reported)
  NO_OVERLAP         the two files share no date at all
  UNMEASURABLE       a file is missing/unreadable -- never counted as agreement

Usage
-----
    python scripts\\daily_twin_agreement_census.py run [--json out.json]
    python scripts\\daily_twin_agreement_census.py check
    python scripts\\daily_twin_agreement_census.py selftest
"""
import csv
import io
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY_DIR = os.path.join(ROOT, "data", "daily")
OUT = os.path.join(ROOT, "results", "daily_twin_agreement_census.json")

# A stem is a live instrument only in these two shapes. Frozen research slices
# (510880_t73.csv) are refused, not keyed -- r2490's rule, reused.
LIVE_STEM = re.compile(r"^(?:sh|sz)?\d{6}$")
PREFIXED = re.compile(r"^(?:sh|sz)(\d{6})$")

# Two decimals-of-price agreement on a 4-decimal feed: 1e-9 relative means the
# strings round the same way; anything larger is a real difference, not fp noise.
TOL_REL = 1e-9

FIELDS = ("close", "volume", "amount")


def read_series(path):
    """date -> {field: float}. Unreadable file raises, it never returns empty."""
    out = {}
    with io.open(path, encoding="utf-8", errors="replace", newline="") as fh:
        rdr = csv.DictReader(fh)
        if not rdr.fieldnames or "date" not in rdr.fieldnames:
            raise ValueError("no date column: %s" % path)
        for row in rdr:
            d = (row.get("date") or "").strip()
            if not d:
                continue
            rec = {}
            for f in FIELDS:
                v = (row.get(f) or "").strip()
                try:
                    rec[f] = float(v) if v else None
                except ValueError:
                    rec[f] = None
            out[d] = rec
    if not out:
        raise ValueError("empty series: %s" % path)
    return out


def _rel_delta(a, b):
    if a is None or b is None:
        return None
    denom = max(abs(a), abs(b), 1e-12)
    return abs(a - b) / denom


def compare_pair(bare_path, pref_path, tol_rel=TOL_REL):
    """Measure one pair. Returns a row; raises only when a file is unusable."""
    bare = read_series(bare_path)
    pref = read_series(pref_path)
    overlap = sorted(set(bare) & set(pref))
    row = {
        "bare_rows": len(bare),
        "prefixed_rows": len(pref),
        "bare_first": min(bare),
        "bare_last": max(bare),
        "prefixed_first": min(pref),
        "prefixed_last": max(pref),
        "overlap_bars": len(overlap),
        # does the wide face actually contain every bare date?
        "prefixed_superset_of_bare": set(bare) <= set(pref),
        "bars_added_by_prefixed": len(set(pref) - set(bare)),
    }
    if not overlap:
        row["verdict"] = "NO_OVERLAP"
        return row
    worst = {"close": 0.0, "volume": 0.0, "amount": 0.0}
    worst_date = {"close": None, "volume": None, "amount": None}
    n_diff = {"close": 0, "volume": 0, "amount": 0}
    for d in overlap:
        for f in FIELDS:
            r = _rel_delta(bare[d].get(f), pref[d].get(f))
            if r is None:
                continue
            if r > tol_rel:
                n_diff[f] += 1
            if r > worst[f]:
                worst[f] = r
                worst_date[f] = d
    row["max_rel_diff"] = {f: (round(worst[f], 12) if worst[f] else 0.0) for f in FIELDS}
    row["max_rel_diff_date"] = worst_date
    row["bars_differing"] = n_diff
    if any(n_diff[f] for f in FIELDS):
        row["verdict"] = "DISAGREE_OVERLAP"
    else:
        row["verdict"] = "AGREE_OVERLAP"
    return row


def inventory(daily_dir=None):
    """code -> {'bare': name, 'prefixed': name} for true twins only."""
    daily_dir = daily_dir or DAILY_DIR
    stems = sorted(os.path.basename(n)[:-4] for n in os.listdir(daily_dir)
                   if n.lower().endswith(".csv"))
    live = [s for s in stems if LIVE_STEM.match(s)]
    frozen = [s for s in stems if not LIVE_STEM.match(s)]
    by_code = {}
    for s in live:
        m = PREFIXED.match(s)
        code = m.group(1) if m else s
        slot = by_code.setdefault(code, {})
        if m:
            slot["prefixed"] = s
        else:
            slot["bare"] = s
    twins = {c: v for c, v in by_code.items() if v.get("bare") and v.get("prefixed")}
    return {
        "files": len(stems),
        "live_stems": len(live),
        "distinct_instruments": len(by_code),
        "twins": twins,
        "frozen_slices": frozen,
        "bare_only": sorted(c for c, v in by_code.items() if v.get("bare") and not v.get("prefixed")),
        "prefixed_only": sorted(c for c, v in by_code.items() if v.get("prefixed") and not v.get("bare")),
    }


def reader_rules():
    """Which file each dedupe rule in the repo picks -- cited, not guessed."""
    return [
        {
            "rule": "knowledge/panel_gate.py PanelInventory.serving_file",
            "code": "return self.bare.get(code) or self.prefixed[code]",
            "winner": "bare",
            "scope": "last_bars only (serving_file has no consumer outside panel_gate)",
        },
        {
            "rule": "scripts/etf_composite_pf.py _dedupe",
            "code": "for stem in sorted(prices, key=lambda s: (len(s), s))",
            "winner": "prefixed",
            "scope": "the production book panel (prices)",
        },
        {
            "rule": "live/paper.py load_core",
            "code": "if not (f.endswith('.csv') and f[:-4].isdigit()): continue",
            "winner": "bare (prefixed never enters)",
            "scope": "in-service core48 panel",
        },
    ]


def build(daily_dir=None, tol_rel=TOL_REL):
    inv = inventory(daily_dir)
    daily_dir = daily_dir or DAILY_DIR
    rows = []
    for code in sorted(inv["twins"]):
        slot = inv["twins"][code]
        base = {"code": code, "bare_file": slot["bare"] + ".csv",
                "prefixed_file": slot["prefixed"] + ".csv"}
        try:
            row = compare_pair(os.path.join(daily_dir, slot["bare"] + ".csv"),
                               os.path.join(daily_dir, slot["prefixed"] + ".csv"),
                               tol_rel=tol_rel)
        except (OSError, ValueError) as exc:
            base["verdict"] = "UNMEASURABLE"
            base["error"] = str(exc)
            rows.append(base)
            continue
        base.update(row)
        rows.append(base)
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    measured = [r for r in rows if r["verdict"] in ("AGREE_OVERLAP", "DISAGREE_OVERLAP")]
    worst = None
    for r in rows:
        if r["verdict"] != "DISAGREE_OVERLAP":
            continue
        m = max(r["max_rel_diff"][f] for f in FIELDS)
        if worst is None or m > worst["max_rel_diff"]:
            worst = {"code": r["code"], "max_rel_diff": m,
                     "field": max(r["max_rel_diff"], key=lambda f: r["max_rel_diff"][f]),
                     "date": r["max_rel_diff_date"][
                         max(r["max_rel_diff"], key=lambda f: r["max_rel_diff"][f])]}
    return {
        "face": "daily_twin_agreement_census",
        "round": 2496,
        "machine": "bm-c",
        "method": (
            "reads both files of every bare/prefixed twin from data/daily and compares "
            "close/volume/amount on the overlapping dates (relative tolerance %g); "
            "frozen slices are refused, unreadable files are UNMEASURABLE"
            % tol_rel
        ),
        "tolerance": tol_rel,
        "panel": {
            "files": inv["files"],
            "live_stems": inv["live_stems"],
            "distinct_instruments": inv["distinct_instruments"],
            "twins": len(inv["twins"]),
            "frozen_slices": inv["frozen_slices"],
            "bare_only": len(inv["bare_only"]),
            "prefixed_only": len(inv["prefixed_only"]),
        },
        "counts": counts,
        "worst_disagreement": worst,
        "reader_rules": reader_rules(),
        "agg": {
            "twins_measured": len(measured),
            "prefixed_superset_of_bare": sum(1 for r in rows
                                             if r.get("prefixed_superset_of_bare")),
            "bars_added_by_prefixed_total": sum(r.get("bars_added_by_prefixed") or 0
                                                for r in rows),
            "twins_where_bare_starts_later": sum(
                1 for r in rows
                if r.get("bare_first") and r.get("prefixed_first")
                and r["bare_first"] > r["prefixed_first"]),
        },
        "verdict_rule": {
            "AGREE_OVERLAP": "every overlapping bar matches to the tolerance on close/volume/amount",
            "DISAGREE_OVERLAP": "at least one overlapping bar differs beyond the tolerance",
            "NO_OVERLAP": "the two files share no date",
            "UNMEASURABLE": "a file is missing/unreadable -- never counted as agreement",
        },
        "rows": rows,
    }


def _drift_kind(published, live):
    """r1934 law: only 'the tree gained rows' is STALE; a changed verdict is a defect."""
    pub = {r["code"]: r for r in published.get("rows", [])}
    lv = {r["code"]: r for r in live.get("rows", [])}
    added = sorted(set(lv) - set(pub))
    removed = sorted(set(pub) - set(lv))
    changed = []
    for code in sorted(set(pub) & set(lv)):
        a, b = pub[code].get("verdict"), lv[code].get("verdict")
        if a != b:
            changed.append({"code": code, "published": a, "live": b})
        else:
            pa, la = a, b
            if pa in ("AGREE_OVERLAP", "DISAGREE_OVERLAP"):
                # same verdict but the panel moved under it (new bars)
                if pub[code].get("overlap_bars") != lv[code].get("overlap_bars"):
                    changed.append({"code": code, "published": "%s/%s bars" % (pa, pub[code].get("overlap_bars")),
                                    "live": "%s/%s bars" % (la, lv[code].get("overlap_bars")),
                                    "bars_only": True})
    if removed or any(not c.get("bars_only") for c in changed):
        return "CHECK FAILED", added, removed, changed
    if added or changed:
        return "STALE", added, removed, changed
    return "OK", added, removed, changed


def write(path=OUT):
    payload = build()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    p, c, a = payload["panel"], payload["counts"], payload["agg"]
    print("panel: %d files / %d live stems / %d instruments / %d twins / frozen=%s"
          % (p["files"], p["live_stems"], p["distinct_instruments"], p["twins"],
             ",".join(p["frozen_slices"]) or "-"))
    print("twins: " + ", ".join("%s=%d" % (k, v) for k, v in sorted(c.items())))
    print("agg: prefixed_superset=%d bars_added=%d bare_starts_later=%d"
          % (a["prefixed_superset_of_bare"], a["bars_added_by_prefixed_total"],
             a["twins_where_bare_starts_later"]))
    w = payload["worst_disagreement"]
    print("worst_disagreement: " + (("code=%s %s %s rel=%.3e" % (w["code"], w["field"], w["date"], w["max_rel_diff"]))
                                    if w else "none"))
    print("wrote " + path)
    return 0


def check(path=OUT):
    if not os.path.exists(path):
        print("STALE: face missing at %s" % path)
        return 3
    published = json.load(io.open(path, encoding="utf-8"))
    live = build()
    kind, added, removed, changed = _drift_kind(published, live)
    if kind == "OK":
        print("OK counts=%s twins=%s" % (json.dumps(live["counts"], sort_keys=True),
                                         live["panel"]["twins"]))
        return 0
    detail = []
    if added:
        detail.append("added=%s" % ",".join(added))
    if removed:
        detail.append("removed=%s" % ",".join(removed))
    for c in changed[:8]:
        detail.append("%s %s -> %s" % (c["code"], c["published"], c["live"]))
    if kind == "STALE":
        print("STALE " + " ; ".join(detail))
        return 3
    print("CHECK FAILED " + " ; ".join(detail))
    return 4


def selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    tmp = tempfile.mkdtemp(prefix="twin_selftest_")

    def mk(name, rows):
        p = os.path.join(tmp, name)
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume,amount\n")
            for d, c, v, amt in rows:
                fh.write("%s,1,1,1,%s,%s,%s\n" % (d, c, v, amt))
        return p

    mk("510000.csv", [("2020-01-02", "1.0", 100, 1000), ("2020-01-03", "1.1", 110, 1100)])
    mk("sh510000.csv", [("2018-01-02", "0.9", 90, 900), ("2020-01-02", "1.0", 100, 1000),
                        ("2020-01-03", "1.1", 110, 1100)])
    mk("510001.csv", [("2020-01-02", "2.0", 100, 1000), ("2020-01-03", "2.2", 110, 1100)])
    mk("sh510001.csv", [("2020-01-02", "2.0", 100, 1000), ("2020-01-03", "2.3", 110, 1100)])
    mk("510003.csv", [("2020-01-02", "3.0", 100, 1000)])
    mk("sh510003.csv", [("2019-01-02", "3.0", 100, 1000)])
    mk("510004.csv", [("2020-01-02", "4.0", 100, 1000)])
    mk("sh510005.csv", [("2020-01-02", "5.0", 100, 1000)])
    mk("510880_t73.csv", [("2020-01-02", "6.0", 100, 1000)])
    for bad_name in ("510006.csv", "sh510006.csv"):
        with io.open(os.path.join(tmp, bad_name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("not_a_date_column\n1\n")  # unreadable shape

    inv = inventory(tmp)
    leg("twin inventory finds exactly the live twin codes",
        sorted(inv["twins"]) == ["510000", "510001", "510003", "510006"])
    leg("frozen slice refused not keyed", inv["frozen_slices"] == ["510880_t73"])

    a = compare_pair(os.path.join(tmp, "510000.csv"), os.path.join(tmp, "sh510000.csv"))
    leg("identical overlap -> AGREE_OVERLAP", a["verdict"] == "AGREE_OVERLAP")
    leg("prefixed superset detected", a["prefixed_superset_of_bare"] is True)
    leg("bars added by prefixed counted (1)", a["bars_added_by_prefixed"] == 1)
    leg("bare starts later detected", a["bare_first"] > a["prefixed_first"])

    b = compare_pair(os.path.join(tmp, "510001.csv"), os.path.join(tmp, "sh510001.csv"))
    leg("divergent close -> DISAGREE_OVERLAP", b["verdict"] == "DISAGREE_OVERLAP")
    leg("disagreement names the date", b["max_rel_diff_date"]["close"] == "2020-01-03")
    leg("disagreement counts the bars", b["bars_differing"]["close"] == 1)
    leg("tolerance: 1e-3 is a difference, not noise", b["max_rel_diff"]["close"] > TOL_REL)

    c = compare_pair(os.path.join(tmp, "510003.csv"), os.path.join(tmp, "sh510003.csv"))
    leg("no shared date -> NO_OVERLAP", c["verdict"] == "NO_OVERLAP")

    unread = {"code": "510006"}
    try:
        compare_pair(os.path.join(tmp, "510006.csv"), os.path.join(tmp, "sh510006.csv"))
        leg("missing bare file raises (never silent agreement)", False)
    except (OSError, ValueError):
        leg("missing bare file raises (never silent agreement)", True)

    payload = build(tmp)
    leg("unreadable pair reported UNMEASURABLE", payload["counts"].get("UNMEASURABLE", 0) >= 1)
    leg("counts add up to twins", sum(payload["counts"].values()) == payload["panel"]["twins"])

    # drift taxonomy (r1934): newcomers -> STALE, changed verdict -> FAILED
    live_rows = payload["rows"]
    stale_pub = {"rows": [r for r in live_rows if r["code"] != "510001"]}
    kind, _, _, _ = _drift_kind(stale_pub, payload)
    leg("newcomer only -> STALE", kind == "STALE")
    broken = json.loads(json.dumps(payload))
    for r in broken["rows"]:
        if r["code"] == "510001":
            r["verdict"] = "AGREE_OVERLAP"
    kind2, _, _, _ = _drift_kind(broken, payload)
    leg("flipped verdict on a shared code -> CHECK FAILED", kind2 == "CHECK FAILED")
    kind3, _, _, _ = _drift_kind(payload, payload)
    leg("same payload -> OK", kind3 == "OK")

    # tolerance boundary: 1e-12 is agreement, 1e-3 is not
    mk("510010.csv", [("2020-01-02", "1.000000000000", 100, 1000)])
    mk("sh510010.csv", [("2020-01-02", "1.000000000001", 100, 1000)])
    d = compare_pair(os.path.join(tmp, "510010.csv"), os.path.join(tmp, "sh510010.csv"))
    leg("fp noise at 1e-12 stays AGREE", d["verdict"] == "AGREE_OVERLAP")

    bad = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print(("PASS  " if ok else "FAIL  ") + n)
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        out = OUT
        for i, a in enumerate(argv):
            if a == "--json" and i + 1 < len(argv):
                out = argv[i + 1]
        return write(out)
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: run [--json out] | check | selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
