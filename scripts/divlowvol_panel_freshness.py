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
       cache's fault -- we refuse to call this OK) -- also, the source's
       newest bar has not finished *landing* yet (see below)
    3  STALE / MISSING -- the panel must be rebuilt before anything ranks it

Why code 2 has a second cause (r2396)
-------------------------------------
The collector declares the bar it is *chasing* (`_progress.json` settled exp)
long before the last few thousand symbol files are rewritten.  On 2026-12-02 at
21:40 the progress face said "expected 2026-12-02" while only 1,644 of 5,221
symbol CSVs carried that date (a refresh held `_refresh.lock`).  A rebuild
issued then would have baked a 31%-landed bar into the panel, and the panel
would then look *fresh* -- the r2324 shape again, one layer down.  So when the
newest source bar is still arriving, this face refuses to call the panel stale
(reporting EQUIVOCAL evidence as STALE would trigger exactly that rebuild) and
refuses to call it fresh: it reports PENDING_SOURCE at rc 2 with the coverage
counts, and `run` declines to rebuild on a partial bar.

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


# A bar counts as landed once this share of the symbol files that are current as
# of the previous bar also carry it.  Suspended names never carry it, so the line
# cannot be 1.0; 0.95 leaves room for a normal day's suspensions and still
# catches a half-written sweep (2026-12-02 21:40 measured 0.32).
LANDING_SHARE = 0.95


def _tail_bar(path: str):
    """Last date in a symbol CSV, read from the tail (5,221 files must stay cheap)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 240))
            tail = fh.read().decode("utf-8", "ignore")
    except OSError:
        return None
    for line in reversed(tail.strip().splitlines()):
        head = line[:10]
        if len(head) == 10 and head[4] == "-" and head[7] == "-":
            return head
    return None


def source_bar_coverage(astock_dir: str, expect: str, prev_bar) -> dict:
    """How much of the source actually carries the bar the collector claims.

    `expect` comes from the collector's own declaration, which is about the bar
    it is *chasing*, not about the bar that has landed.  Counting tails is the
    only way to tell those two apart from outside the collector.
    """
    files = glob.glob(os.path.join(astock_dir, "*.csv"))
    with_expect = with_prev = 0
    for path in files:
        last = _tail_bar(path)
        if not last:
            continue
        if last >= str(expect):
            with_expect += 1
        elif prev_bar and last >= str(prev_bar):
            with_prev += 1
    denom = with_expect + with_prev
    return {
        "symbol_files": len(files),
        "with_expected_bar": with_expect,
        "with_previous_bar": with_prev,
        "share": round(with_expect / denom, 4) if denom else None,
        "threshold": LANDING_SHARE,
    }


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
        out.update(verdict="MISSING", code=3, reason="missing",
                   sentence="no local panel cache at all (%s) -- nothing can "
                            "rank until it is built" % state.get("why"))
        return out
    n_cols = state.get("n_columns")
    n_meta = state.get("n_symbols")
    n_csv = state.get("source_csv_count")
    axis = n_cols if n_cols is not None else n_meta
    if axis is not None and n_csv is not None and axis != n_csv:
        out.update(verdict="STALE", code=3, reason="axis",
                   sentence="panel carries %d columns but the source has %d "
                            "symbol CSVs -- rebuild with --force"
                            % (axis, n_csv))
        return out
    if not expect:
        out.update(verdict="UNMEASURABLE", code=2, reason="unmeasurable",
                   sentence="cannot read the source's newest bar (%s); "
                            "refusing to call the panel fresh" % evidence)
        return out
    cutoff = state.get("cutoff")
    if not cutoff:
        out.update(verdict="STALE", code=3, reason="no_cutoff",
                   sentence="panel meta has no cutoff date")
        return out
    if str(cutoff) < str(expect):
        out.update(verdict="STALE", code=3, reason="date_behind",
                   sentence="panel stops at %s but the source reaches %s "
                            "(%s) -- %s"
                            % (cutoff, expect, evidence,
                               "the 2026-12-01 shape: picks would re-rank "
                               "old prices"
                               if str(cutoff)[:7] < str(expect)[:7]
                               else "one or more bars behind"))
        return out
    out.update(verdict="OK", code=0, reason="ok",
               sentence="panel covers %s (source reaches %s, %s)"
                        % (cutoff, expect, evidence))
    return out


def measure(cache_dir: str, astock_dir: str, progress_path: str) -> dict:
    expect, evidence = source_expected_bar(astock_dir, progress_path)
    state = panel_state(cache_dir, astock_dir)
    res = verdict(state, expect, evidence)
    res["panel"] = state
    if res.get("reason") == "date_behind":
        cov = source_bar_coverage(astock_dir, expect, state.get("cutoff"))
        res["source_landing"] = cov
        share = cov.get("share")
        if share is not None and share < LANDING_SHARE:
            # Saying STALE here would pay a 186s rebuild and bake a 31%-landed
            # bar into the panel, after which the panel would read "current".
            res.update(
                verdict="PENDING_SOURCE", code=2, reason="bar_landing",
                sentence=(
                    "the source's newest bar %s is still arriving (%d of %d "
                    "symbol files carry it, %d still on %s) -- the panel stops "
                    "at %s, so neither 'behind' nor 'current' can be claimed; "
                    "rebuilding now would bake a partial bar into the panel"
                    % (expect, cov["with_expected_bar"], cov["symbol_files"],
                       cov["with_previous_bar"], state.get("cutoff"),
                       state.get("cutoff"))))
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
        why = ("(rebuild declined: the source bar is still landing)"
               if before.get("reason") == "bar_landing"
               else "(no rebuild needed)")
        print("DIVLOWVOL-PANEL %s rc=%d %s"
              % (before["verdict"], before["code"], why))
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

    def bars(src, specs):
        """Give each symbol CSV a last bar (None = header only), in name order."""
        for path, d in zip(sorted(glob.glob(os.path.join(src, "*.csv"))), specs):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("date,open,high,low,close,volume,amount\n")
                if d:
                    fh.write("%s,1,1,1,1,1,1\n" % d)

    with tempfile.TemporaryDirectory() as tmp:
        prog = os.path.join(tmp, "_progress.json")

        # T1: panel behind the source -> STALE (the 2026-12-01 shape).  The bar
        # has landed in every file here, so the landing gate must stay out of it.
        cache, src = mk(tmp, "2026-11-27", 3)
        with open(prog, "w", encoding="utf-8") as fh:
            json.dump({"settled_no_new": {"x": {"exp": "2026-12-01"}}}, fh)
        bars(src, ["2026-12-01"] * 3)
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

        # T7: the collector says 2026-12-01 but only 3 of 10 files carry it ->
        # PENDING_SOURCE (rc2), and the text must carry no word the chain pays a
        # rebuild for ("stale" / "face missing", r1850): rebuilding here is what
        # bakes a half-landed bar into the panel.
        cache4, src4 = mk(os.path.join(tmp, "t7"), "2026-11-27", 10)
        with open(prog, "w", encoding="utf-8") as fh:
            json.dump({"settled_no_new": {"x": {"exp": "2026-12-01"}}}, fh)
        bars(src4, ["2026-12-01"] * 3 + ["2026-11-27"] * 7)
        r = measure(cache4, src4, prog)
        chk("T7 partial bar is not called stale",
            r["verdict"] == "PENDING_SOURCE" and r["code"] == 2)
        chk("T7 prints the coverage it measured",
            r["source_landing"]["with_expected_bar"] == 3
            and r["source_landing"]["symbol_files"] == 10)
        chk("T7 carries no word the chain pays for",
            "stale" not in r["sentence"].lower()
            and "face missing" not in r["sentence"].lower())

        # T8: exactly at the line (19 of 20 = 0.95) -> STALE again, so the 186s
        # rebuild is paid as soon as the sweep has landed, not one bar late.
        cache5, src5 = mk(os.path.join(tmp, "t8"), "2026-11-27", 20)
        bars(src5, ["2026-12-01"] * 19 + ["2026-11-27"])
        r = measure(cache5, src5, prog)
        chk("T8 landed bar still pays the rebuild",
            r["verdict"] == "STALE" and r["code"] == 3)
        chk("T8 reads the line as landed", r["source_landing"]["share"] == 0.95)

        # T9: a source with no rows at all cannot be judged -> old STALE.  An
        # empty source must never read as "the bar is still landing" (that would
        # be a silent pass dressed as caution).
        cache6, src6 = mk(os.path.join(tmp, "t9"), "2026-11-27", 2)
        r = measure(cache6, src6, prog)
        chk("T9 empty source stays stale",
            r["verdict"] == "STALE" and r["source_landing"]["share"] is None)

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
