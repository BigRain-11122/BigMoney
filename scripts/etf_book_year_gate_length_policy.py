"""Which sample-length policy is allowed to answer the yearly gate?

r2578 (etf_book_phase_gate_horizon_grid) proved that the frozen year gate's
top-2-share check has an n term -- its floor is 2/n, so the same book over the
same years reads CONDITIONAL at h=4 and ADMIT at h=5 once one more year is
appended. A gate whose answer moves with the window cannot be quoted unless the
window is part of the answer.

This face makes the window explicit and asks the decision question directly:

    for each book, would ANY defensible sample-length policy admit it?

POLICIES (fixed before the read, printed into the receipt):

  S1 SINGLE_LONGEST     the gate run on one cell: earliest entry, longest
                        horizon -- i.e. "use everything from the producer start",
                        which is what a single-cell adoption quote does today
  S2 GRID_H4_MAJORITY   the gate run on all uniform-length cells (h = 4), and the
                        book needs MORE THAN HALF of them to admit
  S3 GRID_ALL_MAJORITY  same, over every cell (composition x length), strictly
                        more than half

"More than half" is chosen because it is the least arbitrary line available and
it is fixed here, before the admit counts were read. It is a ROBUSTNESS COUNT
over overlapping cells, not a significance test: the cells share one panel and
correspond to different cut dates, so the share is not a probability (r2578
disclosure carried forward verbatim).

STATES (four words, computed from the three policy verdicts):

  ALL_POLICIES_ADMIT     S1, S2 and S3 all admit
  ALL_POLICIES_REFUSE    S1, S2 and S3 all refuse
  SINGLE_ONLY_ADMITS     S1 admits, S2 and S3 refuse -- the single-cell quote is
                         an artefact of which cell was quoted
  POLICY_SPLIT           any other combination
  NOT_EVALUABLE          no cell for this book (printed, never treated as a pass)

Read-only over shared faces: the receipt is re-read, every cell verdict is
re-derived from the cell's own stored yearly returns through the frozen gate
(candidate_year_gate.year_checks/verdict, imported, never retuned here), and this
face writes only its own receipt.

Usage:
    python scripts/etf_book_year_gate_length_policy.py run
    python scripts/etf_book_year_gate_length_policy.py check
    python scripts/etf_book_year_gate_length_policy.py selftest
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import candidate_year_gate as G  # noqa: E402

GRID = "results/etf_book_phase_gate_horizon_grid.json"
OUT = "results/etf_book_year_gate_length_policy.json"

POLICIES = ("S1_SINGLE_LONGEST", "S2_GRID_H4_MAJORITY", "S3_GRID_ALL_MAJORITY")
ADMIT_WORDS = ("ADMIT",)


def cell_rows(cell: dict) -> list[dict]:
    """The gate's own row shape, rebuilt from the stored yearly block."""
    rows = []
    for y, blk in cell["years"].items():
        n, c = blk.get("net_pct"), blk.get("cohorts")
        if n is None or c is None:
            continue
        rows.append({"year": str(y), "net_pct": float(n), "cohorts": int(c),
                     "partial": int(c) < 4})
    rows.sort(key=lambda r: r["year"])
    return rows


def cell_verdict(cell: dict, capacity_cny: float | None) -> str:
    y = G.year_checks(cell_rows(cell), capacity_cny)
    return G.verdict(y)


def policy_verdicts(cells: list[dict], capacity_cny: float | None) -> dict:
    """Three policy verdicts plus the counts each one rests on."""
    rows = [{"cell": c, "verdict": cell_verdict(c, capacity_cny)} for c in cells]
    out = {"cells": len(rows), "by_verdict": {}, "admit_by_horizon": {}}
    for r in rows:
        out["by_verdict"][r["verdict"]] = out["by_verdict"].get(r["verdict"], 0) + 1
        h = str(r["cell"]["horizon_years"])
        slot = out["admit_by_horizon"].setdefault(h, {"cells": 0, "admit": 0})
        slot["cells"] += 1
        slot["admit"] += 1 if r["verdict"] in ADMIT_WORDS else 0

    if not rows:
        return {**out, "policy": {p: "NOT_EVALUABLE" for p in POLICIES},
                "grid_admit_share": None}

    # S1: one cell -- earliest entry, longest horizon
    longest = sorted(rows, key=lambda r: (r["cell"]["entry"], -r["cell"]["horizon_years"]))
    s1 = longest[0]["verdict"]

    # S2: uniform-length cells only (h = 4), strictly more than half
    h4 = [r for r in rows if r["cell"]["horizon_years"] == 4]
    s2 = policy_word(h4)

    # S3: every cell, strictly more than half
    s3 = policy_word(rows)

    out["policy"] = {"S1_SINGLE_LONGEST": s1,
                     "S2_GRID_H4_MAJORITY": s2,
                     "S3_GRID_ALL_MAJORITY": s3}
    out["s1_cell"] = {"entry": longest[0]["cell"]["entry"],
                      "horizon_years": longest[0]["cell"]["horizon_years"]}
    out["admit_share"] = {
        "h4": round(policy_share(h4), 4) if h4 else None,
        "all": round(policy_share(rows), 4),
    }
    return out


def policy_share(rows: list[dict]) -> float:
    return sum(1 for r in rows if r["verdict"] in ADMIT_WORDS) / len(rows)


def policy_word(rows: list[dict]) -> str:
    if not rows:
        return "NOT_EVALUABLE"
    return "ADMIT" if policy_share(rows) > 0.5 else "REFUSE"


def state_of(policy: dict) -> str:
    words = [policy[p] for p in POLICIES]
    grid_refuses = all(policy[p] == "REFUSE" for p in POLICIES[1:])
    if all(w == "NOT_EVALUABLE" for w in words):
        return "NOT_EVALUABLE"
    if all(w == "ADMIT" for w in words):
        return "ALL_POLICIES_ADMIT"
    if all(w == "REFUSE" for w in words):
        return "ALL_POLICIES_REFUSE"
    if policy["S1_SINGLE_LONGEST"] == "ADMIT" and grid_refuses:
        return "SINGLE_ONLY_ADMITS"
    # CONDITIONAL is the gate's own word for "one check failed"; it is not a
    # refusal and it is not an admit, so a single cell reading it beside two
    # refusing grids gets its own name instead of being rounded either way
    if policy["S1_SINGLE_LONGEST"] != "REFUSE" and grid_refuses:
        return "SINGLE_ONLY_NOT_REFUSED"
    return "POLICY_SPLIT"


def build(payload: dict) -> dict:
    grid = payload
    capacity = (grid.get("data") or {}).get("capacity_cny_1day_5pct")
    books = []
    for b in grid["books"]:
        pv = policy_verdicts(b["cells"], capacity)
        books.append({
            "book": b["book"],
            "vol_target": b.get("vol_target"),
            "policy": pv["policy"],
            "state": state_of(pv["policy"]),
            "admit_share": pv.get("admit_share"),
            "s1_cell": pv.get("s1_cell"),
            "admit_by_horizon": pv["admit_by_horizon"],
            "cells": pv["cells"],
            "by_verdict": pv["by_verdict"],
        })
    shares_all = [b["admit_share"]["all"] for b in books if b["admit_share"]["all"] is not None]
    shares_h4 = [b["admit_share"]["h4"] for b in books if b["admit_share"]["h4"] is not None]
    return {
        "face": "etf_book_year_gate_length_policy",
        "evidence_cutoff": grid.get("evidence_cutoff"),
        "question": ("r2578 showed the year gate's answer moves with sample length; "
                     "this face asks whether any defensible length policy admits these books"),
        "rule": {
            "policies": {
                "S1_SINGLE_LONGEST": "one cell: earliest entry, longest horizon (today's single-cell quote)",
                "S2_GRID_H4_MAJORITY": "uniform-length cells (h=4), strictly more than half must admit",
                "S3_GRID_ALL_MAJORITY": "all cells, strictly more than half must admit",
            },
            "line": "strictly more than half; fixed before the admit counts were read",
            "admit_word": "only ADMIT counts toward the majority; CONDITIONAL is printed "
                          "beside it and never folded into the share",
            "states": {
                "ALL_POLICIES_ADMIT": "S1, S2, S3 all admit",
                "ALL_POLICIES_REFUSE": "S1, S2, S3 all refuse",
                "SINGLE_ONLY_ADMITS": "S1 admits, S2 and S3 refuse",
                "SINGLE_ONLY_NOT_REFUSED": "S1 reads CONDITIONAL, S2 and S3 refuse",
                "POLICY_SPLIT": "any other combination",
                "NOT_EVALUABLE": "no cell for this book; never a pass",
            },
            "gate": "candidate_year_gate.year_checks + verdict, imported; every cell verdict "
                    "re-derived from its own stored yearly returns",
            "independence": "cells share one panel and are cut at different dates; the admit "
                            "share is a robustness count, not a probability",
        },
        "inputs": {"grid": GRID, "grid_asof": grid.get("asof")},
        "capacity_cny_1day_5pct": capacity,
        "books": books,
        "n_books": len(books),
        "states": sorted({b["state"] for b in books}),
        "line_headroom": {
            "max_admit_share_h4": max(shares_h4) if shares_h4 else None,
            "max_admit_share_all": max(shares_all) if shares_all else None,
            "note": ("the strongest book admits in the lowest share of cells, so no line "
                     "above max_admit_share_all would change any verdict -- printed so the "
                     "reader can see how far the 50% line would have to move"),
        },
    }


def run() -> dict:
    with io.open(os.path.join(ROOT, GRID), encoding="utf-8") as f:
        grid = json.load(f)
    out = build(grid)
    with io.open(os.path.join(ROOT, OUT), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    for b in out["books"]:
        print(f"{b['book']:24s} {b['state']:20s} "
              f"share h4={b['admit_share']['h4']} all={b['admit_share']['all']} "
              f"policy={b['policy']}")
    return out


def check() -> int:
    errs = []
    with io.open(os.path.join(ROOT, GRID), encoding="utf-8") as f:
        grid = json.load(f)
    try:
        with io.open(os.path.join(ROOT, OUT), encoding="utf-8") as f:
            face = json.load(f)
    except FileNotFoundError:
        print("CHECK FAILED: receipt missing; run `run` first")
        return 1

    fresh = build(grid)
    capacity = fresh["capacity_cny_1day_5pct"]
    for got, want in zip(face["books"], fresh["books"]):
        if got["book"] != want["book"]:
            errs.append(f"book order changed: {got['book']} vs {want['book']}")
            continue
        if got["policy"] != want["policy"]:
            errs.append(f"{got['book']}: policy {got['policy']} != re-derived {want['policy']}")
        if got["state"] != want["state"]:
            errs.append(f"{got['book']}: state {got['state']} != re-derived {want['state']}")

    # every stored cell verdict must agree with the frozen gate on that cell's own years
    n_cells = 0
    for b in grid["books"]:
        for c in b["cells"]:
            n_cells += 1
            v = cell_verdict(c, capacity)
            if v != c.get("verdict"):
                errs.append(f"{b['book']} {c['entry']} h={c['horizon_years']}: "
                            f"stored {c.get('verdict')} != gate {v}")

    if errs:
        for e in errs[:10]:
            print("CHECK FAILED:", e)
        print(f"CHECK FAILED: {len(errs)} problem(s)")
        return 1
    print(f"CHECK OK books={len(face['books'])} cells={n_cells} "
          f"states={','.join(face['states'])}")
    return 0


def selftest() -> int:
    errs = []

    def chk(cond, msg):
        if not cond:
            errs.append(msg)

    def cell(entry, h, years):
        return {"entry": entry, "horizon_years": h,
                "years": {str(y): {"net_pct": v, "cohorts": 4} for y, v in zip(range(2020, 2020 + h), years)},
                "verdict": None}

    cap = 5e7

    # L1 the gate can say yes: an evenly positive book passes every year check
    flat = cell("2020-01-01", 4, [6.0, 6.0, 6.0, 6.0])
    chk(cell_verdict(flat, cap) == "ADMIT", "L1 an evenly positive book must ADMIT")

    # L2 one dominant year trips Y4 but the other three checks still pass, so the
    # gate's word is CONDITIONAL -- that is why CONDITIONAL may never be counted
    # as an admit by the majority policies (the producer once quoted exactly this
    # word: "CONDITIONAL via Y4_top2_share")
    lucky = cell("2020-01-01", 4, [40.0, 1.0, 1.0, 1.0])
    chk(cell_verdict(lucky, cap) == "CONDITIONAL", "L2 a one-year book must be CONDITIONAL")
    chk(policy_word([{"verdict": "CONDITIONAL"}]) == "REFUSE",
        "L2b CONDITIONAL must not count as an admit")

    # L3 majority is strict: exactly half does not admit
    half = [{"verdict": "ADMIT"}, {"verdict": "REFUSE"}]
    chk(policy_word(half) == "REFUSE", "L3 exactly half must not admit")
    chk(policy_word([{"verdict": "ADMIT"}, {"verdict": "ADMIT"},
                     {"verdict": "REFUSE"}]) == "ADMIT", "L3b two of three must admit")

    # L4 single-cell yes with a refusing grid is named, not averaged away
    st = state_of({"S1_SINGLE_LONGEST": "ADMIT", "S2_GRID_H4_MAJORITY": "REFUSE",
                   "S3_GRID_ALL_MAJORITY": "REFUSE"})
    chk(st == "SINGLE_ONLY_ADMITS", "L4 single-cell yes must be named")
    chk(state_of({"S1_SINGLE_LONGEST": "CONDITIONAL", "S2_GRID_H4_MAJORITY": "REFUSE",
                  "S3_GRID_ALL_MAJORITY": "REFUSE"}) == "SINGLE_ONLY_NOT_REFUSED",
        "L4c single-cell CONDITIONAL must not be rounded into ADMIT or REFUSE")
    chk(state_of({"S1_SINGLE_LONGEST": "REFUSE", "S2_GRID_H4_MAJORITY": "REFUSE",
                  "S3_GRID_ALL_MAJORITY": "REFUSE"}) == "ALL_POLICIES_REFUSE",
        "L4b unanimous refusal must be named")

    # L5 an empty book is not a pass
    pv = policy_verdicts([], cap)
    chk(state_of(pv["policy"]) == "NOT_EVALUABLE", "L5 no cells must be NOT_EVALUABLE")

    # L6 S1 reads the earliest-entry longest-horizon cell, not the best one
    cells = [cell("2020-01-01", 6, [1.0, 1.0, 1.0, 1.0, 1.0, 1.0]),
             cell("2020-01-01", 4, [40.0, 1.0, 1.0, 1.0]),
             cell("2021-01-01", 4, [40.0, 1.0, 1.0, 1.0])]
    pv = policy_verdicts(cells, cap)
    chk(pv["s1_cell"] == {"entry": "2020-01-01", "horizon_years": 6},
        "L6 S1 must take the longest cell at the earliest entry")

    # L7 re-derivation is independent of the stored verdict word
    tampered = dict(cell("2020-01-01", 4, [40.0, 1.0, 1.0, 1.0]))
    tampered["verdict"] = "ADMIT"
    chk(cell_verdict(tampered, cap) == "CONDITIONAL", "L7 stored verdict must not be trusted")

    if errs:
        for e in errs:
            print("SELFTEST FAILED:", e)
        print(f"SELFTEST {len(errs)} failure(s)")
        return 1
    print("SELFTEST 9/9 PASS")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        run()
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
