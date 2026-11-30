"""Is the local qfq panel the DIVLOWVOL picks read still about today?

Why this exists
---------------
`data/cache/p1c_local` is a *materialised* panel (8,774 bars x 5,221 syms,
~186s to rebuild).  Nothing in this repo rebuilds it on a schedule, and
`stagestyle_combo_p1_backtest.py materialize` treats "meta.json present with
the right symbol count" as done -- it never looks at the date axis.  So on
2026-12-01, when the daily collector has new bars and the panel does not:

  * `materialize` prints "panel cache present" and returns 0,
  * `divlowvol_live_picks.py run` happily re-ranks the OLD panel,
  * the published list looks fresh (its as_of is just the panel tail) while
    it is ranking prices that stopped a month earlier.

That is the silent-stale shape (r1311 / r1850 / r1935 family): a face whose
own check only re-derives from itself can never say "I am behind".  This face
asks the question from the *outside* -- what is the newest bar in the source
panel the cache was built from -- and answers STALE when they differ.

Commands
--------
    python scripts/divlowvol_panel_freshness.py check     # seconds, read-only
    python scripts/divlowvol_panel_freshness.py run       # rebuild only if stale
    python scripts/divlowvol_panel_freshness.py selftest

Exit codes
----------
    0  the panel covers the newest source bar (OK)
    2  mechanism failure (source or cache unreadable in a way that is not the
       cache's fault -- we refuse to call this OK)
    3  STALE / MISSING -- the panel must be rebuilt before anything ranks it

`check` never writes the cache.  `run` pays the 186s rebuild only when `check`
returns 3, and re-runs `check` afterwards so a failed rebuild is reported as
failed rather than assumed.
"""

import argparse
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from stagestyle_combo_p1_backtest import (  # noqa: E402  single source
    ASTOCK_DIR,
    LOCAL_CACHE,
    META_NAME,
    SYMBOLS_NAME,
)

OUT_JSON = os.path.join(ROOT, "results", "divlowvol_panel_freshness.json")
PROGRESS_JSON = os.path.join(ROOT, "data", "astock_daily", "_progress.json")

# Deep-liquid names that trade on essentially every session; used only as a
# fallback witness when the collector's own progress face is unavailable.
WITNESS_SYMBOLS = ("000001", "600000", "600519", "000651", "601318")


# ------------------------------------------------------------------ witnesses
def source_expected_bar(astock_dir: str, progress_path: str) -> tuple:
    """Newest bar the source panel is *supposed* to carry.

    Returns (date_str|None, evidence_str).  First choice is the collector's
    own progress face (it records the expected complete bar date while
    chasing settled names); fallback is the newest tail bar among a handful
    of always-liquid witnesses.  A `None` date means "cannot tell", which the
    caller must treat as unmeasurable, never as OK.
    """
    # 1. the collector's declared expectation
    try:
        with open(progress_path, "r", encoding="utf-8") as fh:
            prog = json.load(fh)
        exps = [v.get("exp") for v in (prog.get("settled_no_new") or {}).values()
                if isinstance(v, dict) and v.get("exp")]
        if exps:
            return max(exps), "astock_daily/_progress.json settled exp(max)"
    except (OSError, ValueError):
        pass

    # 2. witness tail bars (max, not min: a halted name is legitimately old)
    tails = []
    for sym in WITNESS_SYMBOLS:
        path = os.path.join(astock_dir, sym + ".csv")
        if not os.path.exists(path):
            continue
        last = None
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                next(fh, None)
                for line in fh:
                    if len(line) > 9:
                        last = line[:10]
        except OSError:
            continue
        if last:
            tails.append(last)
    if tails:
        return max(tails), "witness tail bars(max of %d)" % len(tails)
    return None, "no witness"


def panel_state(cache_dir: str, astock_dir: str) -> dict:
    """Read the cache's own claim about itself (no date arithmetic yet)."""
    meta_path = os.path.join(cache_dir, META_NAME)
    sym_path = os.path.join(cache_dir, SYMBOLS_NAME)
    if not os.path.exists(meta_path):
        return {"present": False, "why": "meta.json absent"}
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
    except (OSError, ValueError) as exc:
        return {"present": True, "why": "meta unreadable: %s" % exc}

    n_csv = len(glob.glob(os.path.join(astock_dir, "*.csv")))
    n_meta = meta.get("n_symbols")
    n_cols = None
    if os.path.exists(sym_path):
        try:
            with open(sym_path, "r", encoding="utf-8") as fh:
                n_cols = len(json.load(fh))
        except (OSError, ValueError):
            n_cols = None
    return {
        "present": True,
        "cutoff": meta.get("cutoff"),
        "shape": meta.get("shape"),
        "n_symbols": n_meta,
        "n_columns": n_cols,
        "source_csv_count": n_csv,
        "built_ts": meta.get("built_ts"),
        "why": None,
    }


def verdict(state: dict, expect: str, evidence: str) -> dict:
    """Fold the two sides into one word plus the sentence that justifies it.

    Order matters: a missing cache and a column-axis drift are both STALE even
    though we cannot compare dates, so they must not fall through to the
    "we cannot tell" branch and read as an absence of evidence.
    """
    out = {
        "panel_cutoff": state.get("cutoff"),
        "source_expected": expect,
        "evidence": evidence,
    }
    if not state.get("present"):
        out.update(verdict="MISSING", code=3,
                   sentence="no local panel cache at all (%s) -- nothing can "
                            "rank until it is built" % state.get("why"))
        return out
    n_cols = state.get("n_columns")
    n_meta = state.get("n_symbols")
    n_csv = state.get("source_csv_count")
    axis = n_cols if n_cols is not None else n_meta
    if axis is not None and n_csv is not None and axis != n_csv:
        out.update(verdict="STALE", code=3,
                   sentence="panel carries %d columns but the source has %d "
                            "symbol CSVs -- rebuild with --force"
                            % (axis, n_csv))
        return out
    if not expect:
        out.update(verdict="UNMEASURABLE", code=2,
                   sentence="cannot read the source's newest bar (%s); "
                            "refusing to call the panel fresh" % evidence)
        return out
    cutoff = state.get("cutoff")
    if not cutoff:
        out.update(verdict="STALE", code=3,
                   sentence="panel meta has no cutoff date")
        return out
    if str(cutoff) < str(expect):
        out.update(verdict="STALE", code=3,
                   sentence="panel stops at %s but the source reaches %s "
                            "(%s) -- %s"
                            % (cutoff, expect, evidence,
                               "the 2026-12-01 shape: picks would re-rank "
                               "old prices"
                               if str(cutoff)[:7] < str(expect)[:7]
                               else "one or more bars behind"))
        return out
    out.update(verdict="OK", code=0,
               sentence="panel covers %s (source reaches %s, %s)"
                        % (cutoff, expect, evidence))
    return out


def measure(cache_dir: str, astock_dir: str, progress_path: str) -> dict:
    expect, evidence = source_expected_bar(astock_dir, progress_path)
    state = panel_state(cache_dir, astock_dir)
    res = verdict(state, expect, evidence)
    res["panel"] = state
    return res


# -------------------------------------------------------------------- rebuild
def rebuild() -> tuple:
    """Pay the 186s materialize. Returns (rc, tail_lines)."""
    cmd = [sys.executable, os.path.join(ROOT, "scripts",
                                        "stagestyle_combo_p1_backtest.py"),
           "materialize", "--force"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    tail = (proc.stdout or "").strip().splitlines()[-3:]
    tail += (proc.stderr or "").strip().splitlines()[-2:]
    return proc.returncode, tail


# --------------------------------------------------------------------- writer
def _write(res: dict, rebuilt: bool, rc: int) -> None:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    payload = dict(res)
    payload["rebuilt_this_run"] = rebuilt
    payload["rc"] = rc
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)


def cmd_check(_args) -> int:
    res = measure(LOCAL_CACHE, ASTOCK_DIR, PROGRESS_JSON)
    _write(res, rebuilt=False, rc=res["code"])
    print("DIVLOWVOL-PANEL %s rc=%d" % (res["verdict"], res["code"]))
    print("  %s" % res["sentence"])
    print("  panel=%s source=%s (%s)"
          % (res.get("panel_cutoff"), res.get("source_expected"),
             res.get("evidence")))
    return res["code"]


def cmd_run(_args) -> int:
    before = measure(LOCAL_CACHE, ASTOCK_DIR, PROGRESS_JSON)
    if before["code"] != 3:
        _write(before, rebuilt=False, rc=before["code"])
        print("DIVLOWVOL-PANEL %s rc=%d (no rebuild needed)"
              % (before["verdict"], before["code"]))
        print("  %s" % before["sentence"])
        return before["code"]
    print("DIVLOWVOL-PANEL %s -> rebuilding the panel (186s)"
          % before["verdict"])
    print("  %s" % before["sentence"])
    rc, tail = rebuild()
    for line in tail:
        print("  | " + line)
    after = measure(LOCAL_CACHE, ASTOCK_DIR, PROGRESS_JSON)
    after["rebuild_rc"] = rc
    after["rebuild_tail"] = tail
    _write(after, rebuilt=True, rc=after["code"])
    print("DIVLOWVOL-PANEL %s rc=%d after rebuild (materialize rc=%d)"
          % (after["verdict"], after["code"], rc))
    print("  %s" % after["sentence"])
    if rc != 0 and after["code"] == 0:
        # A non-zero materializer that still left a covering panel is fine
        # for readers, but it is not a clean run: say so.
        return 2
    return after["code"]


# ------------------------------------------------------------------- selftest
def cmd_selftest(_args) -> int:
    import tempfile

    ok = 0
    fails = []

    def chk(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            fails.append(name)

    def mk(tmp, cutoff, n_csv, cols=None):
        cache = os.path.join(tmp, "cache")
        src = os.path.join(tmp, "per")
        os.makedirs(cache, exist_ok=True)
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(cache, META_NAME), "w", encoding="utf-8") as fh:
            json.dump({"cutoff": cutoff, "shape": [10, n_csv],
                       "n_symbols": n_csv, "built_ts": "x"}, fh)
        for i in range(n_csv):
            with open(os.path.join(src, "%06d.csv" % i), "w",
                      encoding="utf-8") as fh:
                fh.write("date,open,high,low,close,volume,amount\n")
        if cols is not None:
            with open(os.path.join(cache, SYMBOLS_NAME), "w",
                      encoding="utf-8") as fh:
                json.dump(["%06d" % i for i in range(cols)], fh)
        return cache, src

    with tempfile.TemporaryDirectory() as tmp:
        prog = os.path.join(tmp, "_progress.json")

        # T1: panel behind the source -> STALE (the 2026-12-01 shape)
        cache, src = mk(tmp, "2026-11-27", 3)
        with open(prog, "w", encoding="utf-8") as fh:
            json.dump({"settled_no_new": {"x": {"exp": "2026-12-01"}}}, fh)
        r = measure(cache, src, prog)
        chk("T1 stale verdict", r["verdict"] == "STALE" and r["code"] == 3)
        chk("T1 names the month gap", "old prices" in r["sentence"])

        # T2: panel at the source's newest bar -> OK
        with open(prog, "w", encoding="utf-8") as fh:
            json.dump({"settled_no_new": {"x": {"exp": "2026-11-27"}}}, fh)
        r = measure(cache, src, prog)
        chk("T2 ok verdict", r["verdict"] == "OK" and r["code"] == 0)

        # T3: no cache at all -> MISSING, not "unmeasurable"
        empty = os.path.join(tmp, "empty")
        os.makedirs(empty, exist_ok=True)
        r = measure(empty, src, prog)
        chk("T3 missing", r["verdict"] == "MISSING" and r["code"] == 3)

        # T4: column axis drifted (a CSV was added) -> STALE even though the
        # dates agree; a stale axis silently re-labels every column
        cache2, src2 = mk(os.path.join(tmp, "t4"), "2026-11-27", 3, cols=2)
        r = measure(cache2, src2, prog)
        chk("T4 axis stale", r["verdict"] == "STALE" and "columns" in r["sentence"])

        # T5: cannot read the source -> UNMEASURABLE (rc2), never OK
        cache3, src3 = mk(os.path.join(tmp, "t5"), "2026-11-27", 0)
        r = measure(cache3, src3, os.path.join(tmp, "absent.json"))
        chk("T5 unmeasurable", r["verdict"] == "UNMEASURABLE" and r["code"] == 2)

        # T6: witness fallback works when the progress face is missing
        with open(os.path.join(src3, "000001.csv"), "w",
                  encoding="utf-8") as fh:
            fh.write("date,open,high,low,close,volume,amount\n")
            fh.write("2026-12-01,1,1,1,1,1,1\n")
        r = measure(cache3, src3, os.path.join(tmp, "absent.json"))
        chk("T6 witness fallback", r["verdict"] == "STALE"
            and r["source_expected"] == "2026-12-01")

    print("divlowvol_panel_freshness selftest: %d/%d PASS"
          % (ok, ok + len(fails)))
    if fails:
        for f in fails:
            print("  FAIL %s" % f)
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("check").set_defaults(fn=cmd_check)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    sub.add_parser("selftest").set_defaults(fn=cmd_selftest)
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return 1
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
