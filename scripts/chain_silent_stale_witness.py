#!/usr/bin/env python
"""Measure HOW FAR behind each silent-stale candidate face actually is.

r2848 triaged the chain's 29 never-says-STALE legs into SILENT_STALE_RISK (a results
face with real readers) and FACE_NO_READER (nobody reads it).  That is a shape verdict.
It still says nothing about whether any of them is currently serving an outdated number.

This face answers only that: for each candidate, compare the cutoff the face itself
declares against the last bar on the repo's daily panel, and count the trading days in
between (the panel's own bar sequence is the calendar -- r2386: do not mix rulers).

A static reader list counts MENTIONS, not consumption (r2433 family, inverted).  The first
run of this face called etf_book_voltarget_phase "served to a reader with 32 trading days of
lag" -- and its one reader calls it OLDER_JSON, "the older face on this axis", i.e. cites it
as history by design.  So every reader is classified by the context of its mention:

  reads it as history   a line naming the face also says old/older/historical/legacy/
                        superseded -> the lag is intentional (a comparison anchor)
  live read             a line naming the face carries no such marker
  unresolved            no naming line found, or the reader file is missing

Verdicts are measurements, not convictions:
  LAGGING_WITH_LIVE_READER      silent-stale leg, face cutoff < last panel bar, and at
                                least one reader reads it as a current number -> the harm
                                candidate worth fixing first
  LAGGING_REFERENCED_AS_HISTORY lagging, but every reader cites it as history -> the lag
                                is by design, nothing to fix (evidence it is not a defect)
  CURRENT_BUT_UNGUARDED         silent-stale leg, face cutoff == last panel bar -> the
                                missing stale branch harms nobody yet
  NO_CUTOFF_FIELD               the face declares no cutoff at all -> "how stale" is
                                unanswerable and that is itself a defect (r1934)
  NO_FACE                       the named face is not on disk
  STALE_UNREAD                  FACE_NO_READER with a lagging face -> stale, but no
                                downstream consumer, so the repair is demotion (r1108)
  CURRENT_UNREAD                FACE_NO_READER, current

`spec_says_frozen` is deliberately left "unknown": whether a lagging research snapshot
SHOULD advance is a spec-level question that belongs to the check repair, not here.
This face never claims a defect is certain; it prices the lag and the refresh cost.

Modes: run | check | selftest.  check prints STALE (rc3) or CHECK_OK (rc0); the chain
only pays a refresh on 'word + nonzero exit' (r2576).
"""
import argparse
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = "results/chain_silent_stale_witness.json"
TRIAGE = "results/chain_contract_candidate_triage.json"
PANEL = "data/daily/sh510300.csv"
CUTOFF_KEYS = ("evidence_cutoff", "cutoff", "as_of", "asof", "panel_bar",
               "data_cutoff", "last_bar", "bar_date")
MAX_FACE_BYTES = 8 << 20


def _abs(p):
    return os.path.join(ROOT, p)


def _digest(path):
    h = hashlib.sha256()
    full = _abs(path)
    if not os.path.exists(full):
        return None
    try:
        with io.open(full, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
    except IOError:
        return None
    return h.hexdigest()


def panel_bars(path=None):
    """Trading calendar straight off the daily panel's date column."""
    path = path or PANEL
    full = path if os.path.isabs(path) else _abs(path)
    dates = []
    try:
        with io.open(full, encoding="utf-8", errors="replace") as fh:
            head = fh.readline()
            if not head:
                return dates
            for line in fh:
                tok = line.split(",", 1)[0].strip()
                if len(tok) >= 10 and tok[4] == "-":
                    dates.append(tok[:10])
    except IOError:
        pass
    return dates


def norm_date(v):
    """Accept 'YYYY-MM-DD' or an ISO datetime; return the date part or None."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        cand = s[:10]
        if cand.replace("-", "").isdigit():
            return cand
    return None


def face_cutoff(path):
    """Return (cutoff|None, keys_seen).  Top-level keys only, on purpose: a nested
    cutoff belongs to a sub-panel, not to the face's own as-of."""
    full = path if os.path.isabs(path) else _abs(path)
    if not os.path.exists(full):
        return None, []
    try:
        if os.path.getsize(full) > MAX_FACE_BYTES:
            return None, ["TOO_LARGE"]
    except OSError:
        return None, []
    try:
        with io.open(full, encoding="utf-8", errors="replace") as fh:
            d = json.load(fh)
    except (IOError, ValueError):
        return None, ["UNREADABLE"]
    if not isinstance(d, dict):
        return None, ["NOT_OBJECT"]
    for k in CUTOFF_KEYS:
        if k in d:
            got = norm_date(d[k])
            if got:
                return got, [k]
    return None, [k for k in CUTOFF_KEYS if k in d]


HISTORY_MARKERS = ("older", "historical", "history", "legacy", "deprecated",
                   "superseded", "no longer", "previous face", "old face")


def reader_flavour(reader_path, face_path):
    """Decide whether a reader consumes the face's CURRENT number or cites it as history.

    Only lines that name the face count; a mention without a history marker is a live
    read.  When no naming line is found we say unresolved instead of guessing."""
    full = _abs(reader_path)
    stem = os.path.basename(face_path or "").replace(".json", "")
    if not stem or not os.path.exists(full):
        return "unresolved"
    try:
        if os.path.getsize(full) > MAX_FACE_BYTES:
            return "unresolved"
        with io.open(full, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except IOError:
        return "unresolved"
    hits = [ln for ln in lines if stem in ln]
    if not hits:
        return "unresolved"
    for ln in hits:
        low = ln.lower()
        if any(m in low for m in HISTORY_MARKERS):
            return "history"
    return "live"


def lag_td(cutoff, bars):
    """Trading days strictly between cutoff and the last panel bar."""
    if not cutoff or not bars:
        return None
    last = bars[-1]
    if cutoff > last:
        return 0
    return sum(1 for b in bars if b > cutoff)


def mtime_age_days(path):
    full = _abs(path)
    if not os.path.exists(full):
        return None
    try:
        import time
        return round((time.time() - os.path.getmtime(full)) / 86400.0, 2)
    except OSError:
        return None


def verdict_for(cls, cutoff, lag, face_exists, reader_kinds):
    if not face_exists:
        return "NO_FACE"
    if cutoff is None:
        return "NO_CUTOFF_FIELD"
    if cls == "SILENT_STALE_RISK":
        if (lag or 0) >= 1:
            kinds = set(reader_kinds.values()) if isinstance(reader_kinds, dict) else set()
            if "live" in kinds:
                return "LAGGING_WITH_LIVE_READER"
            if kinds and kinds == {"history"}:
                return "LAGGING_REFERENCED_AS_HISTORY"
            return "LAGGING_WITH_LIVE_READER" if not kinds else "LAGGING_UNRESOLVED_READERS"
        return "CURRENT_BUT_UNGUARDED"
    return "STALE_UNREAD" if (lag or 0) >= 1 else "CURRENT_UNREAD"


VERDICT_ORDER = {"LAGGING_WITH_LIVE_READER": 0, "LAGGING_UNRESOLVED_READERS": 1,
                 "NO_CUTOFF_FIELD": 2, "CURRENT_BUT_UNGUARDED": 3,
                 "LAGGING_REFERENCED_AS_HISTORY": 4, "STALE_UNREAD": 5,
                 "CURRENT_UNREAD": 6, "NO_FACE": 7}


def rows_from(triage, bars):
    out = []
    for r in triage.get("rows") or []:
        face = r.get("face")
        exists = bool(face) and os.path.exists(_abs(face))
        cut, keys = face_cutoff(face) if exists else (None, [])
        lag = lag_td(cut, bars)
        cls = r.get("class")
        readers = r.get("readers") or []
        kinds = {rd: reader_flavour(rd, face) for rd in readers}
        out.append({
            "leg": r.get("leg"),
            "class": cls,
            "script": r.get("script"),
            "face": face,
            "readers": readers,
            "reader_kinds": kinds,
            "n_readers": len(readers),
            "n_live_readers": sum(1 for v in kinds.values() if v == "live"),
            "face_cutoff": cut,
            "cutoff_keys_seen": keys,
            "lag_td": lag,
            "face_mtime_age_days": mtime_age_days(face) if exists else None,
            "refresh_secs": r.get("secs"),
            "check_shaped": r.get("check_shaped"),
            "spec_says_frozen": "unknown",
            "verdict": verdict_for(cls, cut, lag, exists, kinds),
            "next_action": (r.get("repair") if cls == "SILENT_STALE_RISK"
                            else "demote face (no reader)"),
        })
    out.sort(key=lambda x: (VERDICT_ORDER.get(x["verdict"], 9),
                            -(x["lag_td"] or 0),
                            -(x["refresh_secs"] or 0)))
    return out


def build():
    tri = _abs(TRIAGE)
    if not os.path.exists(tri):
        raise SystemExit("missing triage face: %s" % TRIAGE)
    with io.open(tri, encoding="utf-8", errors="replace") as fh:
        triage = json.load(fh)
    bars = panel_bars()
    rows = rows_from(triage, bars)
    counts = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    stale = [r for r in rows if (r["lag_td"] or 0) >= 1]
    harm = [r for r in rows if r["verdict"] == "LAGGING_WITH_LIVE_READER"]
    return {
        "artifact": "chain_silent_stale_witness",
        "face": FACE,
        "script": "scripts/chain_silent_stale_witness.py",
        "what": "how many trading days each never-says-STALE candidate face is behind, and whether its readers read it as current or as history",
        "inputs": {
            "triage": TRIAGE,
            "triage_sha256": _digest(TRIAGE),
            "panel": PANEL,
            "panel_last_bar": bars[-1] if bars else None,
            "panel_n_bars": len(bars),
        },
        "n_rows": len(rows),
        "counts": counts,
        "n_stale": len(stale),
        "n_harm_candidates": len(harm),
        "stale_lag_td_max": max([r["lag_td"] or 0 for r in stale], default=0),
        "stated_limits": [
            "lag is counted on the panel's own bar sequence (not calendar days, not another panel)",
            "lagging does not prove a defect: whether a face should advance is a spec question (spec_says_frozen=unknown)",
            "only top-level cutoff keys are read; a nested cutoff belongs to a sub-panel",
            "a reader is classified by the context of its naming line; no naming line -> unresolved, not live",
        ],
        "rows": rows,
    }


def write(face):
    full = _abs(FACE)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with io.open(full, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")


def run(force=False):
    fresh = build()
    full = _abs(FACE)
    if not force and os.path.exists(full):
        try:
            with io.open(full, encoding="utf-8") as fh:
                old = json.load(fh)
            if old.get("inputs") == fresh["inputs"]:
                c = fresh["counts"]
                print("no-op: inputs unchanged (panel bar %s, n_stale %d) %s"
                      % (fresh["inputs"]["panel_last_bar"], fresh["n_stale"],
                         json.dumps(c, ensure_ascii=False)))
                return 0
        except (IOError, ValueError):
            pass
    write(fresh)
    print("wrote %s: %d rows, n_stale=%d, n_harm_candidates=%d, max_lag_td=%d, panel bar %s"
          % (FACE, fresh["n_rows"], fresh["n_stale"], fresh["n_harm_candidates"],
             fresh["stale_lag_td_max"], fresh["inputs"]["panel_last_bar"]))
    for r in fresh["rows"][:8]:
        print("  %-34s %-30s lag_td=%-4s secs=%-4s live_readers=%d/%d"
              % (r["leg"][:34], r["verdict"], r["lag_td"], r["refresh_secs"],
                 r["n_live_readers"], r["n_readers"]))
    return 0


def check():
    full = _abs(FACE)
    if not os.path.exists(full):
        print("STALE: witness face missing (%s)" % FACE)
        return 3
    try:
        with io.open(full, encoding="utf-8") as fh:
            face = json.load(fh)
    except (IOError, ValueError) as exc:
        print("STALE: witness face unreadable (%s)" % exc)
        return 3
    now_tri = _digest(TRIAGE)
    bars = panel_bars()
    now_bar = bars[-1] if bars else None
    held = face.get("inputs") or {}
    diffs = []
    if held.get("triage_sha256") != now_tri:
        diffs.append("triage face moved (held %s.. now %s..)"
                     % (str(held.get("triage_sha256"))[:12], str(now_tri)[:12]))
    if held.get("panel_last_bar") != now_bar:
        diffs.append("panel advanced (held %s, now %s)"
                     % (held.get("panel_last_bar"), now_bar))
    if diffs:
        print("STALE: " + "; ".join(diffs))
        return 3
    print("CHECK_OK: witness matches triage %s.. and panel bar %s (n_stale=%d)"
          % (str(now_tri)[:12], now_bar, face.get("n_stale", -1)))
    return 0


def selftest():
    ok = []

    def leg(name, cond):
        ok.append((name, bool(cond)))

    bars = ["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03",
            "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10",
            "2026-12-11"]

    # L1 trading-day counting, not calendar days: 12-04 Fri -> 12-11 Fri is 5 bars,
    # but 7 calendar days
    leg("L1 lag counts bars not calendar days", lag_td("2026-12-04", bars) == 5)
    # L2 a face on the last bar is current
    leg("L2 cutoff on last bar -> lag 0", lag_td("2026-12-11", bars) == 0)
    # L3 no cutoff is unanswerable, not zero
    leg("L3 no cutoff -> None (not 0)", lag_td(None, bars) is None)

    # L4 date normalization accepts ISO datetime and rejects junk
    leg("L4a ISO datetime normalizes to date",
        norm_date("2026-12-12T06:07:31+08:00") == "2026-12-12")
    leg("L4b non-date refused", norm_date("latest") is None and norm_date(20261212) is None)

    triage = {"rows": [
        {"leg": "a", "class": "SILENT_STALE_RISK", "face": "results/__no_such_face__.json",
         "readers": ["scripts/x.py"], "secs": 1.0, "check_shaped": True},
        {"leg": "b", "class": "FACE_NO_READER", "face": "results/__no_such_face2__.json",
         "readers": [], "secs": 0.2, "check_shaped": True},
    ]}
    rows = rows_from(triage, bars)
    by = {r["leg"]: r for r in rows}
    # L5 a missing face is its own verdict, never a lag number
    leg("L5 missing face -> NO_FACE",
        by["a"]["verdict"] == "NO_FACE" and by["a"]["lag_td"] is None)

    # L6 verdict mapping (the states that matter)
    leg("L6a silent+lag+live reader -> LAGGING_WITH_LIVE_READER",
        verdict_for("SILENT_STALE_RISK", "2026-12-04", 5, True,
                    {"scripts/x.py": "live"}) == "LAGGING_WITH_LIVE_READER")
    leg("L6b silent+current -> CURRENT_BUT_UNGUARDED",
        verdict_for("SILENT_STALE_RISK", "2026-12-11", 0, True,
                    {"scripts/x.py": "live"}) == "CURRENT_BUT_UNGUARDED")
    leg("L6c no-reader+lag -> STALE_UNREAD (demote, not guard)",
        verdict_for("FACE_NO_READER", "2026-12-04", 5, True, {})
        == "STALE_UNREAD")
    leg("L6d no cutoff field -> NO_CUTOFF_FIELD",
        verdict_for("SILENT_STALE_RISK", None, None, True, {}) == "NO_CUTOFF_FIELD")
    leg("L6e lagging but every reader cites history -> not a harm candidate",
        verdict_for("SILENT_STALE_RISK", "2020-01-01", 99, True,
                    {"scripts/x.py": "history"}) == "LAGGING_REFERENCED_AS_HISTORY")

    # L6f reader context: the same naming line is history or live depending on the words
    # around it -- this is the r2433 inversion that made the first run over-claim
    tmp_r = _abs("results/__witness_selftest_reader.py")
    tmp_f = "results/__witness_selftest_face.json"
    try:
        with io.open(tmp_r, "w", encoding="utf-8", newline="\n") as fh:
            fh.write('OLDER_JSON = "results/__witness_selftest_face.json"\n')
        leg("L6f history marker -> history",
            reader_flavour("results/__witness_selftest_reader.py", tmp_f) == "history")
        with io.open(tmp_r, "w", encoding="utf-8", newline="\n") as fh:
            fh.write('INPUT = "results/__witness_selftest_face.json"\nx = load(INPUT)\n')
        leg("L6g no marker -> live",
            reader_flavour("results/__witness_selftest_reader.py", tmp_f) == "live")
        with io.open(tmp_r, "w", encoding="utf-8", newline="\n") as fh:
            fh.write('INPUT = "results/some_other_face.json"\n')
        leg("L6h face not named -> unresolved (never guessed live)",
            reader_flavour("results/__witness_selftest_reader.py", tmp_f) == "unresolved")
    finally:
        if os.path.exists(tmp_r):
            os.remove(tmp_r)

    # L7 sorting puts the harm candidate above the merely-unguarded one
    tmp_a = _abs("results/__witness_selftest_old.json")
    tmp_b = _abs("results/__witness_selftest_new.json")
    try:
        with io.open(tmp_a, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-04"}, fh)
        with io.open(tmp_b, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"evidence_cutoff": "2026-12-11"}, fh)
        order = [r["leg"] for r in rows_from({"rows": [
            {"leg": "current", "class": "SILENT_STALE_RISK",
             "face": "results/__witness_selftest_new.json", "readers": [], "secs": 9.0,
             "check_shaped": True},
            {"leg": "harm", "class": "SILENT_STALE_RISK",
             "face": "results/__witness_selftest_old.json", "readers": [], "secs": 1.0,
             "check_shaped": True},
        ]}, bars)]
        leg("L7 harm candidate sorts first", order[0] == "harm")
    finally:
        for p in (tmp_a, tmp_b):
            if os.path.exists(p):
                os.remove(p)

    # L8 face_cutoff reads a top-level key and stops there
    tmp = _abs("results/__witness_selftest_face.json")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    try:
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"nested": {"evidence_cutoff": "2020-01-01"},
                       "evidence_cutoff": "2026-12-04"}, fh)
        cut, keys = face_cutoff("results/__witness_selftest_face.json")
        leg("L8 top-level cutoff wins, nested ignored", cut == "2026-12-04")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"nested": {"evidence_cutoff": "2020-01-01"}}, fh)
        cut2, keys2 = face_cutoff("results/__witness_selftest_face.json")
        leg("L9 nested-only cutoff is NOT the face's as-of", cut2 is None)
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("{not json")
        cut3, keys3 = face_cutoff("results/__witness_selftest_face.json")
        leg("L10 unreadable face -> None with a reason key",
            cut3 is None and keys3 == ["UNREADABLE"])
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

    # L11/L12/L13 check contract on the real face
    real = _abs(FACE)
    saved = io.open(real, encoding="utf-8").read() if os.path.exists(real) else None
    import contextlib
    try:
        if saved is not None:
            os.remove(real)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check()
        leg("L11 missing face -> STALE rc3", rc == 3 and "STALE" in buf.getvalue())
        if os.path.exists(_abs(TRIAGE)):
            face = build()
            write(face)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_ok = check()
            leg("L12 fresh witness -> CHECK_OK rc0", rc_ok == 0 and "CHECK_OK" in buf.getvalue())
            face["inputs"]["panel_last_bar"] = "1990-01-01"
            write(face)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_stale = check()
            leg("L13 moved panel bar -> STALE rc3",
                rc_stale == 3 and "STALE" in buf.getvalue())
        else:
            leg("L12 (triage absent, skipped)", True)
            leg("L13 (triage absent, skipped)", True)
    finally:
        if saved is not None:
            with io.open(real, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(saved)
        elif os.path.exists(real):
            os.remove(real)

    # L14 unknown subcommand refused, not silently a run (r2782)
    import subprocess
    p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts",
                                                     "chain_silent_stale_witness.py"),
                        "checkk"], capture_output=True, text=True)
    leg("L14 unknown subcommand rc2", p.returncode == 2)

    # L15 the body carries no wall clock: two builds back to back are byte-identical
    if os.path.exists(_abs(TRIAGE)):
        a = json.dumps(build(), ensure_ascii=False, sort_keys=True)
        b = json.dumps(build(), ensure_ascii=False, sort_keys=True)
        leg("L15 body deterministic (no wall clock)", a == b)
    else:
        leg("L15 (triage absent, skipped)", True)

    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print("%s %s" % ("[ok]" if v else "[FAIL]", n))
    print("selftest %d/%d" % (len(ok) - len(bad), len(ok)))
    return 0 if not bad else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.mode == "selftest":
        return selftest()
    if a.mode == "check":
        return check()
    return run(force=a.force)


if __name__ == "__main__":
    sys.exit(main())
