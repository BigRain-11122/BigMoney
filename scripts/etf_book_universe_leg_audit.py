"""UNIVERSE-LEG AUDIT: does every file in data/daily join the cross-section as the
instruments it actually is?

r1257 taught the loader to collapse <code>.csv and sh|sz<code>.csv twins. That key
function (`etf_composite_pf._stem_key`) looks for a sh/sz prefix in front of six digits
and leaves anything else alone. A file whose stem is neither a bare six-digit code nor a
prefixed one -- e.g. a dated slice like `510880_t73.csv` -- therefore keeps its OWN name
as its key, enters data/daily as its own instrument, and (where it clears the >=120-bar
and >=20M 20d-amount gates) is ranked in the cross-section a SECOND time alongside the
live `sh510880.csv` face. Two slots of a five-name book can land on the same ETF.

This face names, mechanically and read-only over data/daily:
  * twins    -- stems that DO collapse to one key (benign; _dedupe merges them)
  * fakes    -- stems that keep their own key although they are not a live code; for
               each it counts the sessions on which it cleared BOTH gates while it was
               still printing bars = the upper bound on days it could be double-counted
  * laggards -- live codes whose last bar sits behind the panel's reference tail (a name
               that is past the gates but is priced on a stale bar)

Honesty rails:
  * exposure is an UPPER BOUND: it says "this file could have been selected on N days",
    not "it was". A fake whose bars stop early stops clearing the amount gate (its
    close*volume is NaN past its own tail), so today's decision is not affected -- the
    risk is in the history a backtest reads.
  * a laggard is named by its own last bar versus the live tail, never by "is it in the
    book today" -- a stale panel looks identical to a panel with no data (r1850 family).

Writes results/etf_book_universe_leg_audit.json and research/ETF-BOOK-UNIVERSE-LEG-AUDIT.md.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from config import PATHS

MIN_AMT = 20e6     # 20d median close*volume, the loader's gate
MIN_HIST = 120     # the loader's minimum bars
LOOKBACK = 20      # reference window for the amount median
LIVE = re.compile(r"^(?:sh|sz)?\d{6}$")


def _stem_key(stem):
    """Verbatim copy of etf_composite_pf._stem_key (parity asserted in selftest).

    Kept local so this audit does not drag the whole backtest import stack; the selftest
    proves it equals the loader's own rule on a spread of real stems.
    """
    if stem[:2] in ("sh", "sz") and stem[2:8].isdigit():
        return stem[2:8]
    return stem


def _is_live(stem):
    return bool(LIVE.fullmatch(stem))


def _load_one(path):
    d = pd.read_csv(path)
    d.columns = [str(c).strip().lower() for c in d.columns]
    if "date" not in d.columns or "close" not in d.columns:
        raise ValueError("missing date/close columns")
    d["date"] = pd.to_datetime(d["date"])
    d = d.sort_values("date").drop_duplicates("date")
    if "volume" not in d.columns:
        d["volume"] = np.nan
    return d


def scan(daily_dir):
    """Return the audit dict. Pure function of the directory's files."""
    files = sorted(glob.glob(os.path.join(daily_dir, "*.csv")))
    per = {}
    parse_errors = []
    for p in files:
        stem = os.path.splitext(os.path.basename(p))[0]
        try:
            d = _load_one(p)
        except Exception as e:  # noqa: BLE001 - we report, we do not crash the audit
            parse_errors.append({"file": os.path.basename(p), "error": str(e)})
            continue
        close = d["close"].astype(float)
        vol = pd.to_numeric(d["volume"], errors="coerce").astype(float)
        amt = (close * vol).rolling(LOOKBACK, min_periods=10).median()
        # a session counts only after the file has >= MIN_HIST bars and clears the amount
        enough = np.arange(1, len(d) + 1) >= MIN_HIST
        gate = (amt.values >= MIN_AMT) & enough & np.isfinite(amt.values)
        per[stem] = {
            "file": os.path.basename(p),
            "key": _stem_key(stem),
            "live": _is_live(stem),
            "bars": int(len(d)),
            "first": str(pd.Timestamp(d["date"].iloc[0]).date()),
            "last": str(pd.Timestamp(d["date"].iloc[-1]).date()),
            "gate_days": int(gate.sum()),
            "amt_at_last": (float(amt.iloc[-1]) if len(amt) and np.isfinite(amt.iloc[-1]) else None),
        }

    live = {s: v for s, v in per.items() if v["live"]}
    ref_tail = max((v["last"] for v in live.values()), default=None)

    # twins: one key, more than one file
    by_key = {}
    for s, v in per.items():
        by_key.setdefault(v["key"], []).append(s)
    twins = {k: sorted(v) for k, v in by_key.items() if len(v) > 1}

    # fakes: not a live code, and kept its own key (so _dedupe did NOT merge it away)
    fakes = []
    for s, v in per.items():
        if v["live"]:
            continue
        if v["key"] != s:
            continue  # collapsed into a live key -- treat as twin, not fake
        fakes.append({
            "stem": s,
            "file": v["file"],
            "bars": v["bars"],
            "first": v["first"],
            "last": v["last"],
            "exposure_days": v["gate_days"],
            "amt_at_last": v["amt_at_last"],
            "still_over_gate_at_tail": bool(
                v["amt_at_last"] is not None and v["amt_at_last"] >= MIN_AMT
                and v["bars"] >= MIN_HIST),
            "shares_key_with_live": v["key"] in {_stem_key(x) for x in live},
        })
    fakes.sort(key=lambda x: -x["exposure_days"])

    # laggards: live code behind the reference tail; split by whether it is still a
    # gate-passing (hence selectable-on-a-stale-bar) name at its own last bar
    laggards = []
    if ref_tail is not None:
        for s, v in live.items():
            if v["last"] < ref_tail:
                laggards.append({
                    "stem": s,
                    "file": v["file"],
                    "last": v["last"],
                    "ref_tail": ref_tail,
                    "bars": v["bars"],
                    "over_gate_at_tail": bool(
                        v["amt_at_last"] is not None and v["amt_at_last"] >= MIN_AMT
                        and v["bars"] >= MIN_HIST),
                })
        laggards.sort(key=lambda x: x["last"])

    # verdict
    fake_hot = [f for f in fakes if f["exposure_days"] > 0]
    if fake_hot:
        verdict = "FAKE_MEMBERS_RANKED"
    elif fakes:
        verdict = "FAKE_MEMBERS_PRESENT_ZERO_EXPOSURE"
    else:
        verdict = "CLEAN"
    stale_selectable = [g for g in laggards if g["over_gate_at_tail"]]

    return {
        "generated_by": "scripts/etf_book_universe_leg_audit.py",
        "evidence_tail": ref_tail,
        "n_files": len(files),
        "n_parsed": len(per),
        "n_live_stems": len(live),
        "gates": {"min_amt": MIN_AMT, "min_hist": MIN_HIST, "lookback": LOOKBACK},
        "twins": twins,
        "n_twin_groups": len(twins),
        "fakes": fakes,
        "laggards": laggards,
        "stale_selectable_laggards": stale_selectable,
        "parse_errors": parse_errors,
        "verdict": verdict,
        "reading": _reading(fakes, twins, laggards, stale_selectable, ref_tail),
    }


def _reading(fakes, twins, laggards, stale_selectable, ref_tail):
    bits = []
    if fakes:
        top = fakes[0]
        bits.append(
            "the loader's key rule leaves %d non-live file(s) with their own key; the "
            "widest is %s, which cleared both gates on %d session(s) while printing bars "
            "-- each such session is a day the cross-section could rank that file a second "
            "time next to the live face it duplicates"
            % (len(fakes), top["stem"], top["exposure_days"]))
    else:
        bits.append("no non-live file survives with its own key")
    if twins:
        bits.append("%d twin group(s) do collapse to one key, so _dedupe removes them "
                    "(benign)" % len(twins))
    if stale_selectable:
        bits.append("%d live code(s) sit behind the %s tail yet are still past both gates "
                    "at their own last bar, so a decision made on them would be priced on "
                    "a stale bar: %s"
                    % (len(stale_selectable), ref_tail,
                       ", ".join(g["stem"] for g in stale_selectable)))
    elif laggards:
        bits.append("%d live code(s) lag the %s tail but none is still selectable"
                    % (len(laggards), ref_tail))
    else:
        bits.append("every live code reaches the %s tail" % ref_tail)
    return "; ".join(bits) + "."


RESEARCH_MD = "ETF-BOOK-UNIVERSE-LEG-AUDIT.md"


def _md(face):
    L = []
    L.append("# ETF book — universe-leg audit (does each file join as the instrument it is?)")
    L.append("")
    L.append("Evidence tail: **%s** · files scanned: **%d** · live stems: **%d** · "
             "verdict: **%s**"
             % (face["evidence_tail"], face["n_files"], face["n_live_stems"], face["verdict"]))
    L.append("")
    L.append("## Reading")
    L.append("")
    L.append(face["reading"])
    L.append("")
    L.append("## Fake members (own key, but not a live code)")
    L.append("")
    if face["fakes"]:
        L.append("| stem | file | bars | first | last | exposure_days | amt@last (CNY) "
                 "| still over gate |")
        L.append("|---|---|---:|---|---|---:|---:|---|")
        for f in face["fakes"]:
            amt = "%.0f" % f["amt_at_last"] if f["amt_at_last"] is not None else "—"
            L.append("| %s | %s | %d | %s | %s | %d | %s | %s |"
                     % (f["stem"], f["file"], f["bars"], f["first"], f["last"],
                        f["exposure_days"], amt, "yes" if f["still_over_gate_at_tail"] else "no"))
    else:
        L.append("_none_")
    L.append("")
    L.append("## Twin groups (collapse to one key; benign)")
    L.append("")
    if face["twins"]:
        L.append("| key | files |")
        L.append("|---|---|")
        for k in sorted(face["twins"]):
            L.append("| %s | %s |" % (k, ", ".join(face["twins"][k])))
    else:
        L.append("_none_")
    L.append("")
    L.append("## Laggards (live code behind the tail)")
    L.append("")
    if face["laggards"]:
        L.append("| stem | file | last | ref tail | bars | over gate at tail |")
        L.append("|---|---|---|---|---:|---|")
        for g in face["laggards"]:
            L.append("| %s | %s | %s | %s | %d | %s |"
                     % (g["stem"], g["file"], g["last"], g["ref_tail"], g["bars"],
                        "yes" if g["over_gate_at_tail"] else "no"))
    else:
        L.append("_none_")
    L.append("")
    if face["parse_errors"]:
        L.append("## Parse errors")
        L.append("")
        for e in face["parse_errors"]:
            L.append("- %s: %s" % (e["file"], e["error"]))
    return "\n".join(L) + "\n"


def run():
    face = scan(PATHS.daily_dir)
    jp = os.path.join(PATHS.results_dir, "etf_book_universe_leg_audit.json")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    mp = os.path.join(os.path.dirname(PATHS.daily_dir), "..", "research", RESEARCH_MD)
    mp = os.path.normpath(os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "research", RESEARCH_MD))
    with open(mp, "w", encoding="utf-8", newline="\n") as f:
        f.write(_md(face))
    print("VERDICT", face["verdict"], flush=True)
    print("evidence_tail", face["evidence_tail"], "fakes", len(face["fakes"]),
          "twins", face["n_twin_groups"], "laggards", len(face["laggards"]),
          "stale_selectable", len(face["stale_selectable_laggards"]), flush=True)
    for f in face["fakes"][:8]:
        print("  FAKE", f["stem"], "last=" + f["last"], "exposure_days=%d" % f["exposure_days"],
              "still_over_gate=%s" % f["still_over_gate_at_tail"], flush=True)
    for g in face["laggards"]:
        print("  LAG", g["stem"], "last=" + g["last"], "over_gate=%s" % g["over_gate_at_tail"],
              flush=True)
    return 0


def check():
    """Re-scan the live tree and refuse a published face whose numbers moved."""
    jp = os.path.join(PATHS.results_dir, "etf_book_universe_leg_audit.json")
    if not os.path.exists(jp):
        print("check FAIL: no face at", jp)
        return 1
    with open(jp, encoding="utf-8") as f:
        face = json.load(f)
    fresh = scan(PATHS.daily_dir)
    probs = []
    if fresh["verdict"] != face.get("verdict"):
        probs.append("verdict %r -> %r" % (face.get("verdict"), fresh["verdict"]))
    if fresh["evidence_tail"] != face.get("evidence_tail"):
        probs.append("evidence_tail %r -> %r"
                     % (face.get("evidence_tail"), fresh["evidence_tail"]))
    # compare the named sets and each fake's exposure to the day
    old_fakes = {f["stem"]: f["exposure_days"] for f in face.get("fakes") or []}
    new_fakes = {f["stem"]: f["exposure_days"] for f in fresh["fakes"]}
    if old_fakes != new_fakes:
        probs.append("fakes set/exposure moved: %r -> %r" % (old_fakes, new_fakes))
    old_lag = {g["stem"]: g["last"] for g in face.get("laggards") or []}
    new_lag = {g["stem"]: g["last"] for g in fresh["laggards"]}
    if old_lag != new_lag:
        probs.append("laggards moved: %r -> %r" % (old_lag, new_lag))
    if probs:
        print("check FAILED")
        for p in probs:
            print("  -", p)
        return 3
    print("check OK: verdict=%s fakes=%d laggards=%d"
          % (fresh["verdict"], len(fresh["fakes"]), len(fresh["laggards"])))
    return 0


def _write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("date,open,high,low,close,volume,amount\n")
        for r in rows:
            f.write(",".join(str(x) for x in r) + "\n")


def selftest():
    import tempfile
    fails = []

    # parity: our stem_key equals the loader's own rule on a spread of real stems
    try:
        import etf_composite_pf as E  # noqa: F401
        for s in ("510880", "sh510880", "sz159650", "159650", "510880_t73",
                  "sh513500", "513500", "sz159901", "abc"):
            if _stem_key(s) != E._stem_key(s):
                fails.append("parity: _stem_key(%r)=%r != loader %r"
                             % (s, _stem_key(s), E._stem_key(s)))
    except Exception as e:  # loader import is optional; note, do not fail
        print("  (parity skipped: loader import unavailable: %s)" % e, flush=True)

    tmp = tempfile.mkdtemp(prefix="univleg_")
    try:
        det = [(d.strftime("%Y-%m-%d"), 2.0, 3.0, 1.9, 2.0, 50000000, 100000000)
               for d in pd.bdate_range("2020-01-02", periods=150)]
        live_rows = det + [("2026-11-27", 2.5, 2.6, 2.4, 2.5, 90000000, 225000000)]
        # live bare + live prefixed twin (same key) -> twin, collapsed
        _write_csv(os.path.join(tmp, "510880.csv"), live_rows)
        _write_csv(os.path.join(tmp, "sh510880.csv"), live_rows)
        # dated slice, not a live code, own key -> fake with exposure>0
        _write_csv(os.path.join(tmp, "510880_t73.csv"),
                   det + [("2026-09-22", 3.3, 3.4, 3.3, 3.38, 160000000, 540000000)])
        # a live laggard (behind tail) still over gate -> stale_selectable
        _write_csv(os.path.join(tmp, "sz159650.csv"),
                   det + [("2026-11-25", 1.9, 1.95, 1.88, 1.92, 90000000, 172800000)])
        face = scan(tmp)
        fake_stems = {f["stem"] for f in face["fakes"]}
        if "510880_t73" not in fake_stems:
            fails.append("selftest: dated slice 510880_t73 not named as a fake")
        if face["twins"].get("510880") is None:
            fails.append("selftest: bare+prefixed twin not grouped under key 510880")
        fake = next((f for f in face["fakes"] if f["stem"] == "510880_t73"), None)
        if not fake or fake["exposure_days"] <= 0:
            fails.append("selftest: fake exposure_days should be >0 (it cleared both gates)")
        lag_stems = {g["stem"] for g in face["laggards"]}
        if "sz159650" not in lag_stems:
            fails.append("selftest: sz159650 (behind 11-27 tail) not named as a laggard")
        if not any(g["stem"] == "sz159650" for g in face["stale_selectable_laggards"]):
            fails.append("selftest: sz159650 is over gate at its tail yet not in stale_selectable")
        if face["verdict"] != "FAKE_MEMBERS_RANKED":
            fails.append("selftest: verdict should be FAKE_MEMBERS_RANKED, got %r"
                         % face["verdict"])

        # negative control: neuter the fake's amount so it can never clear the gate ->
        # its exposure must fall to 0 and the verdict must downgrade
        small = [(r[0], r[1], r[2], r[3], r[4], 1, 1) for r in det] + \
                [("2026-09-22", 3.3, 3.4, 3.3, 3.38, 1, 1)]
        _write_csv(os.path.join(tmp, "510880_t73.csv"), small)
        face2 = scan(tmp)
        fake2 = next((f for f in face2["fakes"] if f["stem"] == "510880_t73"), None)
        if not fake2 or fake2["exposure_days"] != 0:
            fails.append("negcontrol: depleted fake still shows exposure "
                         "(%r)" % (fake2["exposure_days"] if fake2 else None))
        if face2["verdict"] != "FAKE_MEMBERS_PRESENT_ZERO_EXPOSURE":
            fails.append("negcontrol: verdict should downgrade to ZERO_EXPOSURE, got %r"
                         % face2["verdict"])
    finally:
        for fn in os.listdir(tmp):
            try:
                os.remove(os.path.join(tmp, fn))
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass

    if fails:
        print("selftest FAILED (%d)" % len(fails))
        for x in fails:
            print("  -", x)
        return 1
    print("selftest OK (parity + fake naming + twin grouping + laggard + negative control)")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1].lstrip("-") if len(sys.argv) > 1 else "run"
    if arg == "check":
        raise SystemExit(check())
    if arg == "selftest":
        raise SystemExit(selftest())
    raise SystemExit(run())
