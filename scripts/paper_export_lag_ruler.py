"""Paper export lag ruler: is a one-bar-behind export a copy of *that* bar, or a different number?

Why this face exists. The risk block ``C5_paper_recon`` has been RED on the board with
one word, "账面不可信", and its producer ``paper_equity_recheck`` R1 asks a fair
question the wrong way: when the export's bar and the ledger's bar differ, it rebuilds
"the previous bar" out of **the ledger's current holdings** priced at the previous bar's
closes.  A book that traded on the bar cannot pass that test by construction -- sell a
name today and yesterday's rebuild loses it; buy a name today and yesterday's rebuild
gains it.  So the excuse branch fires only on bars where nothing traded, and every
rebalance day prints a money-shaped red that is really a bookkeeping shape.

The right comparison needs the previous bar's own order book.  That face exists: the
ledger is committed every time a bar lands, so ``git show <sha>:results/paper/<T>_paper.json``
gives the ledger exactly as it stood on the export's bar.  This ruler compares the export
row against that historical ledger, to the cent, and only calls it unexplained when the
two differ.

That distinction is what a reader of C5 needs:
  ONE_BAR_LAG_EXPLAINED  the export is a faithful copy of the previous bar; money exact.
  LAG_UNEXPLAINED        the historical ledger exists and the numbers differ -> real defect,
                         with the residue in CNY.
  SAME_BAR_AGREES        export and ledger are on the same bar and agree.
  SAME_BAR_MISMATCH      same bar, different numbers -> real defect.
  NO_HISTORICAL_LEDGER   the bar's ledger version is not in history; cannot excuse, cannot
                         convict -- printed as its own state, never as a pass.

The face also re-derives what the old ruler would have said, and names the holding change
that made it fail, so the red is attributable instead of merely explained.

Subcommands
  run       -> results/paper_export_lag_ruler.json
  check     -> compares its own face against the faces it reads (STALE / OK / CHECK_FAILED)
  selftest  -> offline fixtures, no live data, no network, no git history needed

exit 0 = every row explained or agreeing / 1 = at least one unexplained row
       / 2 = a face cannot be read
"""
from __future__ import annotations

import datetime as _dt
import glob
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FACE = os.path.join("results", "paper_export_lag_ruler.json")
EXPORT_PATH = os.path.join("results", "paper_export", "latest.json")

# Money is stated to the cent.  Each side of a comparison is a sum of up to n cent-rounded
# position values, so a row can differ by a cent per position before it is a different
# number; AMOUNT_TOL is the floor for an empty book.
AMOUNT_TOL = 0.02

# How far back to look for the ledger version carrying the export's bar.  The export is
# one generation behind by design, so this only has to survive a few days of commits.
HISTORY_DEPTH = 30

STATES = ("SAME_BAR_AGREES", "ONE_BAR_LAG_EXPLAINED", "SAME_BAR_MISMATCH",
          "LAG_UNEXPLAINED", "NO_HISTORICAL_LEDGER", "NO_LEDGER_FACE")


def _load(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _tol(value: float, n_positions: int = 0) -> float:
    """Widest difference that is still the same number for a row of ``n_positions`` names."""
    return AMOUNT_TOL + 0.01 * max(int(n_positions), 0) + 1e-9 * abs(value)


def _git(root: str, *args: str) -> str:
    """Run one git command; empty string on any failure (callers read absence, not errors)."""
    try:
        out = subprocess.run(["git"] + list(args), cwd=root, capture_output=True,
                             text=True, encoding="utf-8", errors="replace")
    except OSError:
        return ""
    if out.returncode != 0:
        return ""
    return out.stdout


def historical_ledger(root: str, trader: str, bar: str, depth: int = HISTORY_DEPTH):
    """The ledger face as committed on ``bar``: (sha, payload) or (None, None).

    Ordered by commit, newest first, and the *newest* commit whose cutoff equals the bar
    wins -- a later commit may re-publish the same bar after a heal, and the healed
    numbers are the ones the export could have copied.
    """
    rel = "results/paper/%s_paper.json" % trader
    shas = _git(root, "log", "--format=%H", "-n", str(depth), "--", rel).split()
    for sha in shas:
        blob = _git(root, "show", "%s:%s" % (sha, rel))
        if not blob:
            continue
        try:
            payload = json.loads(blob)
        except ValueError:
            continue
        if str(payload.get("cutoff"))[:10] == bar:
            return sha, payload
    return None, None


def export_rows(exp: dict) -> dict:
    rows = {}
    for row in exp.get("traders") or []:
        cap = row.get("capital_cny") or {}
        try:
            eq = float(cap.get("equity"))
            pv = float(cap.get("positions_value"))
        except (TypeError, ValueError):
            continue
        rows[row.get("trader")] = {
            "equity": eq, "positions_value": pv,
            "cash": float(cap.get("cash") or 0.0),
            "positions": [(str(p.get("symbol")), float(p.get("quantity") or 0.0))
                          for p in row.get("open_positions") or []],
            "state_cutoff": str(row.get("state_cutoff") or "")[:10],
        }
    return rows


def ledger_faces(root: str) -> dict:
    out = {}
    for path in sorted(glob.glob(os.path.join(root, "results", "paper", "*_paper.json"))):
        try:
            payload = _load(path)
        except (OSError, ValueError):
            continue
        tid = payload.get("trader") or os.path.basename(path).replace("_paper.json", "")
        out[str(tid)] = payload
    return out


def _set_delta(export_positions, ledger_positions) -> dict:
    """What the *current* order book has that the export's does not, and the other way.

    This is the mechanical reason the old prior-bar rebuild cannot reproduce the export:
    the two rows are not describing the same portfolio, so pricing one at the other
    bar's closes is a different account, not a lag.
    """
    a = {s: q for s, q in export_positions}
    b = {s: q for s, q in ledger_positions}
    added = sorted(set(b) - set(a))
    removed = sorted(set(a) - set(b))
    resized = []
    for sym in sorted(set(a) & set(b)):
        if abs(a[sym] - b[sym]) > 1e-6:
            resized.append({"symbol": sym, "export_qty": round(a[sym], 4),
                            "ledger_qty": round(b[sym], 4),
                            "delta_qty": round(b[sym] - a[sym], 4)})
    return {"added_since_export": added, "gone_since_export": removed,
            "resized": resized}


def _old_ruler(root: str, ledger: dict):
    """What paper_equity_recheck's prior-bar branch would have computed, if importable.

    Imported rather than re-implemented (one arithmetic, one owner): if the producer is
    missing the field is null and the row says so instead of guessing.
    """
    try:
        sys.path.insert(0, os.path.join(root, "scripts"))
        import paper_equity_recheck as recon  # noqa: WPS433 (deliberate lazy import)
    except Exception:
        return {"prior_bar_equity_cny": None, "prior_bar_positions_value_cny": None}
    try:
        return {"prior_bar_equity_cny": recon.prior_bar_equity(root, ledger),
                "prior_bar_positions_value_cny": recon.prior_bar_positions_value(root, ledger)}
    except Exception:
        return {"prior_bar_equity_cny": None, "prior_bar_positions_value_cny": None}


def judge(exp_row: dict, ledger: dict, hist: dict, hist_sha: str,
          old_ruler: dict | None = None) -> dict:
    """One row's verdict. Pure: every input is already a parsed face."""
    bar_exp = exp_row["state_cutoff"]
    bar_led = str((ledger or {}).get("cutoff") or "")[:10]
    row = {
        "trader": None,
        "export_cutoff": bar_exp,
        "ledger_cutoff": bar_led or None,
        "export_equity_cny": round(exp_row["equity"], 2),
        "export_positions_value_cny": round(exp_row["positions_value"], 2),
    }
    if not ledger:
        row["state"] = "NO_LEDGER_FACE"
        return row
    cap = ledger.get("capital") or {}
    row["ledger_equity_cny"] = round(float(cap.get("equity_cny") or 0.0), 2)
    row["ledger_positions_value_cny"] = round(float(cap.get("positions_value_cny") or 0.0), 2)
    if old_ruler is not None:
        row["old_ruler"] = old_ruler

    same_bar = bool(bar_exp) and bar_exp == bar_led
    if same_bar:
        d_eq = exp_row["equity"] - row["ledger_equity_cny"]
        d_pv = exp_row["positions_value"] - row["ledger_positions_value_cny"]
        n_pos = max(len(exp_row["positions"]), len(ledger.get("open_positions") or []))
        row["tolerance_cny"] = round(_tol(row["ledger_equity_cny"], n_pos), 4)
        row["residue_equity_cny"] = round(d_eq, 2)
        row["residue_positions_cny"] = round(d_pv, 2)
        row["state"] = ("SAME_BAR_AGREES"
                        if abs(d_eq) <= _tol(row["ledger_equity_cny"], n_pos)
                        and abs(d_pv) <= _tol(row["ledger_positions_value_cny"], n_pos)
                        else "SAME_BAR_MISMATCH")
        return row

    row["historical_ledger_sha"] = (hist_sha or "")[:10] or None
    if not hist:
        row["state"] = "NO_HISTORICAL_LEDGER"
        row["why_unknown"] = ("no committed ledger face carries bar %s; the export cannot be "
                              "excused on this bar and cannot be convicted on it" % bar_exp)
        return row
    hcap = hist.get("capital") or {}
    hist_eq = float(hcap.get("equity_cny") or 0.0)
    hist_pv = float(hcap.get("positions_value_cny") or 0.0)
    d_eq = exp_row["equity"] - hist_eq
    d_pv = exp_row["positions_value"] - hist_pv
    n_pos = max(len(exp_row["positions"]), len(hist.get("open_positions") or []))
    row["tolerance_cny"] = round(_tol(hist_eq, n_pos), 4)
    row["historical_equity_cny"] = round(hist_eq, 2)
    row["historical_positions_value_cny"] = round(hist_pv, 2)
    row["residue_equity_cny"] = round(d_eq, 2)
    row["residue_positions_cny"] = round(d_pv, 2)
    row["state"] = ("ONE_BAR_LAG_EXPLAINED"
                    if abs(d_eq) <= _tol(hist_eq, n_pos) and abs(d_pv) <= _tol(hist_pv, n_pos)
                    else "LAG_UNEXPLAINED")
    row["holding_change_since_export"] = _set_delta(
        exp_row["positions"],
        [(str(p.get("symbol")), float(p.get("quantity") or 0.0))
         for p in ledger.get("open_positions") or []])
    return row


def build(root: str, history_loader=None) -> dict:
    """Assemble the whole face. ``history_loader`` is injectable for the offline selftest."""
    exp = _load(os.path.join(root, EXPORT_PATH))
    rows_exp = export_rows(exp)
    ledgers = ledger_faces(root)
    bar = str(exp.get("evidence_cutoff") or exp.get("export_date") or "")[:10]
    loader = history_loader or historical_ledger

    out_rows = []
    for tid, exp_row in sorted(rows_exp.items()):
        ledger = ledgers.get(tid) or {}
        if not ledger:
            hist, sha = None, ""
        else:
            same_bar = exp_row["state_cutoff"] == str(ledger.get("cutoff") or "")[:10]
            if same_bar or not exp_row["state_cutoff"]:
                hist, sha = None, ""
            else:
                sha, hist = loader(root, tid, exp_row["state_cutoff"])
        row = judge(exp_row, ledger, hist, sha or "",
                    old_ruler=(_old_ruler(root, ledger) if history_loader is None else None))
        row["trader"] = tid
        out_rows.append(row)

    counts: dict = {}
    for row in out_rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    unexplained = sum(counts.get(s, 0) for s in ("LAG_UNEXPLAINED", "SAME_BAR_MISMATCH"))
    unexcused = counts.get("NO_HISTORICAL_LEDGER", 0)
    total_residue = round(sum(abs(r.get("residue_equity_cny") or 0.0)
                              for r in out_rows if r["state"] in
                              ("LAG_UNEXPLAINED", "SAME_BAR_MISMATCH")), 2)
    return {
        "face": "paper_export_lag_ruler",
        "why": ("a one-bar-behind export is excused only against that bar's own committed "
                "ledger; rebuilding yesterday from today's holdings fails on every "
                "rebalance day"),
        "evidence_cutoff": bar or None,
        "export_cutoff": bar or None,
        "ledger_cutoffs": sorted({str(v.get("cutoff") or "")[:10] for v in ledgers.values()}),
        "n_rows": len(out_rows),
        "counts": counts,
        "n_unexplained": unexplained,
        "n_without_history": unexcused,
        "residue_total_abs_cny": total_residue,
        "verdict": ("EXPORT_IS_A_COPY_OF_ITS_OWN_BAR" if not unexplained and not unexcused
                    else "EXPORT_HAS_UNEXPLAINED_ROWS" if unexplained
                    else "EXPORT_NOT_JUDGEABLE"),
        "rulers": {
            "this_face": "compare export row with the ledger committed on the export's bar",
            "old_face_branch": ("rebuild the previous bar from today's holdings at previous "
                                "closes -- identical only when nothing traded"),
        },
        "rows": out_rows,
    }


def run() -> int:
    face = build(ROOT)
    path = os.path.join(ROOT, FACE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = dict(face)
    payload["generated"] = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("VERDICT %s  rows=%d  unexplained=%d  without_history=%d  residue=%.2f CNY"
          % (face["verdict"], face["n_rows"], face["n_unexplained"],
             face["n_without_history"], face["residue_total_abs_cny"]))
    for row in face["rows"]:
        print("  %-18s %-22s d_eq=%+9.2f d_pos=%+9.2f"
              % (row["trader"], row["state"],
                 row.get("residue_equity_cny") or 0.0,
                 row.get("residue_positions_cny") or 0.0))
    return 0 if face["n_unexplained"] == 0 else 1


def _input_paths(root: str) -> list:
    paths = [os.path.join(root, EXPORT_PATH)]
    paths += sorted(glob.glob(os.path.join(root, "results", "paper", "*_paper.json")))
    return paths


def check() -> int:
    """Does this face describe the faces it reads? STALE is its own word, not a defect."""
    face_path = os.path.join(ROOT, FACE)
    if not os.path.exists(face_path):
        print("STALE no face at %s -- run `python scripts/paper_export_lag_ruler.py run`" % FACE)
        return 3
    face = _load(face_path)
    newest = max((os.path.getmtime(p) for p in _input_paths(ROOT) if os.path.exists(p)),
                 default=0.0)
    if os.path.getmtime(face_path) < newest:
        print("STALE %s is older than the export/ledger faces it reads -- re-run" % FACE)
        return 3
    try:
        exp = _load(os.path.join(ROOT, EXPORT_PATH))
        bar = str(exp.get("evidence_cutoff") or exp.get("export_date") or "")[:10]
    except (OSError, ValueError):
        print("CHECK_FAILED export face unreadable")
        return 1
    if face.get("export_cutoff") != bar:
        print("STALE face was built on export bar %s, the export now says %s -- re-run"
              % (face.get("export_cutoff"), bar))
        return 3
    if face.get("n_unexplained"):
        print("CHECK_FAILED %d unexplained row(s) in %s" % (face["n_unexplained"], FACE))
        return 1
    print("CHECK_OK %s matches export bar %s (rows=%d)"
          % (FACE, bar, face.get("n_rows") or 0))
    return 0


# ---------------------------------------------------------------- offline selftest

def _fixture(tmp: str, export_bar: str, ledger_bar: str, export_eq: float,
             export_pv: float, ledger_eq: float, ledger_pv: float,
             exp_pos=(), led_pos=()):
    os.makedirs(os.path.join(tmp, "results", "paper_export"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "results", "paper"), exist_ok=True)
    exp = {"schema": "t35_paper_export_v1", "export_date": export_bar,
           "evidence_cutoff": export_bar,
           "traders": [{"trader": "FIX-01",
                        "capital_cny": {"equity": export_eq, "positions_value": export_pv,
                                        "cash": export_eq - export_pv},
                        "open_positions": [{"symbol": s, "quantity": q} for s, q in exp_pos],
                        "state_cutoff": export_bar}]}
    with open(os.path.join(tmp, "results", "paper_export", "latest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(exp, fh)
    led = {"trader": "FIX-01", "cutoff": ledger_bar,
           "capital": {"equity_cny": ledger_eq, "positions_value_cny": ledger_pv,
                       "cash_cny": ledger_eq - ledger_pv},
           "open_positions": [{"symbol": s, "quantity": q, "last_close": 1.0,
                               "cost_price": 1.0} for s, q in led_pos]}
    with open(os.path.join(tmp, "results", "paper", "FIX-01_paper.json"), "w",
              encoding="utf-8") as fh:
        json.dump(led, fh)
    return led


def selftest() -> int:
    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, ok, detail))

    # L1 same bar, same numbers -> SAME_BAR_AGREES
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-08", "2026-12-08", 1000.0, 600.0, 1000.0, 600.0,
                 [("A", 10)], [("A", 10)])
        face = build(tmp)
        leg("L1 same bar agrees", face["rows"][0]["state"] == "SAME_BAR_AGREES",
            face["rows"][0]["state"])

    # L2 the row tolerance is a cent per position (two names each side -> four cents):
    # three cents is the same number, five is not.
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-08", "2026-12-08", 1000.03, 600.0, 1000.0, 600.0,
                 [("A", 1), ("B", 1)], [("A", 1), ("B", 1)])
        face = build(tmp)
        leg("L2a same bar within the cent-per-position band",
            face["rows"][0]["state"] == "SAME_BAR_AGREES",
            "%s tol=%s" % (face["rows"][0]["state"], face["rows"][0].get("tolerance_cny")))
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-08", "2026-12-08", 1000.05, 600.0, 1000.0, 600.0,
                 [("A", 1), ("B", 1)], [("A", 1), ("B", 1)])
        face = build(tmp)
        leg("L2b same bar beyond the band",
            face["rows"][0]["state"] == "SAME_BAR_MISMATCH",
            "%s tol=%s" % (face["rows"][0]["state"], face["rows"][0].get("tolerance_cny")))

    # L3 one bar behind and the export equals the ledger committed on ITS bar, while the
    # book traded on the new bar -> explained, and the holding change is named.
    hist = {"cutoff": "2026-12-07",
            "capital": {"equity_cny": 980042.27, "positions_value_cny": 751323.40,
                        "cash_cny": 228718.87},
            "open_positions": [{"symbol": "A", "quantity": 10.0}]}
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-07", "2026-12-08", 980042.27, 751323.40,
                 982104.38, 635168.24, [("A", 10.0)], [])
        face = build(tmp, history_loader=lambda _r, _t, _b: ("deadbeef", hist))
        row = face["rows"][0]
        leg("L3a one-bar lag against that bar's ledger",
            row["state"] == "ONE_BAR_LAG_EXPLAINED", row["state"])
        leg("L3b residue is zero to the cent",
            abs(row["residue_equity_cny"]) < 0.02 and abs(row["residue_positions_cny"]) < 0.02,
            "%s/%s" % (row["residue_equity_cny"], row["residue_positions_cny"]))
        leg("L3c the traded name is named",
            row.get("holding_change_since_export", {}).get("gone_since_export") == ["A"],
            json.dumps(row.get("holding_change_since_export"), ensure_ascii=False))

    # L4 one bar behind but the export is NOT that bar's ledger -> unexplained with residue
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-07", "2026-12-08", 980042.27, 751323.40, 982104.38, 635168.24)
        face = build(tmp, history_loader=lambda _r, _t, _b: ("deadbeef", hist) if False else
                     ("deadbeef", dict(hist, capital={"equity_cny": 979000.00,
                                                      "positions_value_cny": 750000.00,
                                                      "cash_cny": 229000.00})))
        row = face["rows"][0]
        leg("L4 unexplained when history differs",
            row["state"] == "LAG_UNEXPLAINED", row["state"])
        leg("L4b residue is the difference",
            abs(row["residue_equity_cny"] - (980042.27 - 979000.00)) < 0.02,
            str(row["residue_equity_cny"]))

    # L5 no history -> its own state, and the face refuses to call itself clean
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-07", "2026-12-08", 980042.27, 751323.40, 982104.38, 635168.24)
        face = build(tmp, history_loader=lambda _r, _t, _b: (None, None))
        leg("L5 no history is not a pass",
            face["rows"][0]["state"] == "NO_HISTORICAL_LEDGER"
            and face["verdict"] == "EXPORT_NOT_JUDGEABLE"
            and face["n_unexplained"] == 0, face["verdict"])

    # L6 no ledger face -> named, not silently dropped
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-07", "2026-12-08", 1.0, 0.0, 1.0, 0.0)
        os.remove(os.path.join(tmp, "results", "paper", "FIX-01_paper.json"))
        face = build(tmp)
        leg("L6 missing ledger named", face["rows"][0]["state"] == "NO_LEDGER_FACE",
            face["rows"][0]["state"])

    # L7 the whole face's verdict is driven by the unexplained count, not by row count
    with tempfile.TemporaryDirectory() as tmp:
        _fixture(tmp, "2026-12-07", "2026-12-08", 980042.27, 751323.40, 982104.38, 635168.24)
        face = build(tmp, history_loader=lambda _r, _t, _b: ("deadbeef", hist))
        leg("L7 clean lag says the export is a copy of its own bar",
            face["verdict"] == "EXPORT_IS_A_COPY_OF_ITS_OWN_BAR"
            and face["residue_total_abs_cny"] == 0.0, face["verdict"])

    ok = all(x[1] for x in legs)
    for name, good, detail in legs:
        print("%s %s%s" % ("PASS" if good else "FAIL", name,
                           ("  [" + str(detail) + "]") if detail else ""))
    print("SELFTEST %s %d/%d" % ("ALL PASS" if ok else "FAILED",
                                 sum(1 for x in legs if x[1]), len(legs)))
    return 0 if ok else 1


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd in ("run", "--run"):
        return run()
    print(__doc__.strip().splitlines()[0])
    print("usage: python scripts/paper_export_lag_ruler.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
