"""The year gate's top-2 line carries an n term; convert the line, not the book.

r2578 (etf_book_phase_gate_horizon_grid) showed the same book over the same
years flips between CONDITIONAL and ADMIT when one year is appended, and named
the mechanism: Y4 asks `top2_share <= 0.70`, while a book with flat yearly
returns scores `2/n` on that statistic. The floor moves with the sample length,
the line does not, so the verdict moves with the window.

Two honest repairs exist, and this face prices the cheap one:

  B_nfree   keep the book's number, convert the LINE into the same units:
                f = (top2 - 2/n) / (1 - 2/n)
            f = 0 when the two best years are exactly their equal share, f = 1
            when two years produce everything (and f > 1 when negative years
            mean those two years out-earn the whole sample). The line is pinned
            by the length the incumbent gate is normally quoted at, h = 4:
                F_LINE = (0.70 - 2/4) / (1 - 2/4) = 0.40
            At h = 4 this arm is bit-identical to the incumbent gate; at any
            other length it asks the same question in n-free units.

  C_noconvert  the negative control: same f, but the line left at 0.70. If the
            conversion is load bearing this arm must read systematically looser
            than A (more ADMITs) for every book, because 0.70 in f-units is far
            above the h=4 equivalent.

Everything else in the gate (Y1 positive-year share, Y2 median, Y3 worst year,
C1 capacity) is imported from candidate_year_gate and never retuned here.

The question answered: does the flip count go to zero when only the line is
converted? Flip = one entry (same start date) whose verdicts across the length
grid are not all the same and include at least one ADMIT -- i.e. the verdict is
decided by how many years were counted, not by the book.

Read-only over the grid receipt: every cell's yearly block is re-read, the
stored top2_share is re-derived (drift = CHECK FAILED, never silently
accepted), and this face writes only its own receipt.

Usage:
    python scripts/etf_book_year_gate_nfree_ruler.py run
    python scripts/etf_book_year_gate_nfree_ruler.py check
    python scripts/etf_book_year_gate_nfree_ruler.py selftest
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
OUT = "results/etf_book_year_gate_nfree_ruler.json"

# Pinned before the read (see research/ETF-BOOK-YEAR-GATE-NFREE-RULER.md §3).
F_BENCH_LENGTH = 4                      # the length the incumbent line is quoted at
F_LINE = (G.TOP2_SHARE_MAX - 2.0 / F_BENCH_LENGTH) / (1.0 - 2.0 / F_BENCH_LENGTH)
TOPK = 2
# D: keep the sample, make the COUNT n-free instead of the floor -- take the
# best CEIL(n/2) years, so "the best half of the years" always means the same
# fraction of the sample. At n=4 that is exactly top-2, so D is bit-identical
# to the incumbent gate there, and the line needs no conversion at all: the
# equal-share baseline of a top-half share is 0.5 at every n.
ARMS = ("A_raw", "B_nfree", "C_noconvert", "D_top_half")


def rows_from_cell(cell: dict) -> list[dict]:
    """The gate's own row shape, rebuilt from the cell's stored yearly block."""
    rows = []
    for y, blk in cell["years"].items():
        n, c = blk.get("net_pct"), blk.get("cohorts")
        if n is None or c is None:
            continue
        rows.append({"year": str(y), "net_pct": float(n), "cohorts": int(c),
                     "partial": int(c) < 4})
    rows.sort(key=lambda r: r["year"])
    return rows


def top2_share(rows: list[dict]) -> float | None:
    """Re-derive the statistic the gate scores (never read the stored copy)."""
    return topk_share(rows, TOPK)


def k_half(n: int) -> int:
    """Best half of the years, rounded up: 4->2, 5->3, 6->3, 7->4."""
    return max(1, (n + 1) // 2)


def topk_share(rows: list[dict], k: int) -> float | None:
    """Share of the sample's total return produced by its k best years."""
    vals = [r["net_pct"] for r in rows]
    if not vals:
        return None
    total = sum(vals)
    if total <= 0:
        return None
    return sum(sorted(vals, reverse=True)[:k]) / total


def f_nfree(top2: float | None, n: int) -> float | None:
    """Top-2 share in units where an equal-share sample scores 0."""
    if top2 is None or n < F_BENCH_LENGTH:
        return None
    floor = float(TOPK) / n
    if floor >= 1.0:
        return None
    return (top2 - floor) / (1.0 - floor)


def arm_verdicts(rows: list[dict], capacity_cny):
    """A/B/C verdicts for one cell, with the numbers each one rests on."""
    base = G.year_checks(rows, capacity_cny)
    m = dict(base["metrics"])
    checks = dict(base["checks"])
    n = m["years"]
    t2 = top2_share(rows)
    f = f_nfree(t2, n)
    kh = k_half(n)
    th = topk_share(rows, kh)
    out = {"n_years": n, "top2_share_rederived": (None if t2 is None else round(t2, 4)),
           "f_nfree": (None if f is None else round(f, 4)),
           "k_half": kh,
           "top_half_share": (None if th is None else round(th, 4)), "verdicts": {}}
    out["verdicts"]["A_raw"] = G.verdict({"checks": checks})
    c_b = dict(checks)
    c_b["Y4_top2_share"] = (f is not None and f <= F_LINE)
    out["verdicts"]["B_nfree"] = G.verdict({"checks": c_b})
    c_c = dict(checks)
    c_c["Y4_top2_share"] = (f is not None and f <= G.TOP2_SHARE_MAX)
    out["verdicts"]["C_noconvert"] = G.verdict({"checks": c_c})
    c_d = dict(checks)
    c_d["Y4_top2_share"] = (th is not None and th <= G.TOP2_SHARE_MAX)
    out["verdicts"]["D_top_half"] = G.verdict({"checks": c_d})
    # Which check fails for each arm (only Y4 is allowed to move).
    out["failing"] = {}
    for arm, ck in (("A_raw", checks), ("B_nfree", c_b), ("C_noconvert", c_c),
                    ("D_top_half", c_d)):
        out["failing"][arm] = [k for k, v in ck.items() if v is False]
    return out


def flips(cells: list[dict], arm: str) -> dict:
    """Entries whose verdict across the length grid is decided by the length."""
    by_entry = {}
    for c in cells:
        by_entry.setdefault(c["entry"], []).append((c["horizon_years"], c["verdicts"][arm]))
    flip_entries = []
    for entry, pairs in sorted(by_entry.items()):
        words = {w for _, w in pairs}
        if len(words) > 1 and any(w == "ADMIT" for _, w in pairs):
            flip_entries.append({"entry": entry, "pairs": pairs})
    return {"n_entries": len(by_entry), "n_flip": len(flip_entries),
            "flip_entries": flip_entries}


def arm_counts(cells: list[dict], arm: str) -> dict:
    by = {}
    for c in cells:
        w = c["verdicts"][arm]
        by[w] = by.get(w, 0) + 1
    return by


# Length subsets fixed before the read: the full grid, one step apart, two
# steps apart, and a single length (where a flip is impossible by construction,
# so it can only ever be 0 and proves nothing).
SUBSETS = {"h456": (4, 5, 6), "h45": (4, 5), "h46": (4, 6), "h4": (4,)}


def subset_probe(cells: list[dict]) -> dict:
    """Flip counts per arm inside each length subset."""
    out = {}
    for name, hs in SUBSETS.items():
        sub = [c for c in cells if c["horizon_years"] in hs]
        out[name] = {arm: flips(sub, arm)["n_flip"] for arm in ARMS}
    return out


def cross_length_verdict(books: list[dict]) -> str:
    """Is there ANY arm whose flip count is zero in every multi-length subset?"""
    multi = ["h456", "h45", "h46"]
    for arm in ARMS:
        if all(b["subsets"][s][arm] == 0 for b in books for s in multi):
            return f"{arm}_IS_LENGTH_INVARIANT"
    return "NO_RULER_IS_LENGTH_INVARIANT"


def build(grid: dict) -> dict:
    cap = (grid.get("data") or {}).get("capacity_cny_1day_5pct")
    books_out = []
    for book in grid["books"]:
        cells = []
        for c in book["cells"]:
            rows = rows_from_cell(c)
            v = arm_verdicts(rows, cap)
            cells.append({"entry": c["entry"], "entry_year": c["entry_year"],
                          "horizon_years": c["horizon_years"],
                          "stored_verdict": c["verdict"],
                          "stored_top2_share": c.get("top2_share"),
                          **v})
        fl = {arm: flips(cells, arm) for arm in ARMS}
        books_out.append({
            "book": book["book"],
            "vol_target": book.get("vol_target"),
            "n_cells": len(cells),
            "counts": {arm: arm_counts(cells, arm) for arm in ARMS},
            "flips": fl,
            "subsets": subset_probe(cells),
            "cells": cells,
        })
    tot = {arm: sum(b["flips"][arm]["n_flip"] for b in books_out) for arm in ARMS}
    if tot["A_raw"] == 0:
        verdict = "NO_FLIP_TO_REMOVE"
    elif tot["D_top_half"] == 0:
        verdict = "TOP_HALF_RULER_REMOVES_FLIP"
    elif tot["D_top_half"] < tot["A_raw"]:
        verdict = "TOP_HALF_RULER_CUTS_BUT_KEEPS_FLIP"
    else:
        verdict = "TOP_HALF_RULER_KEEPS_FLIP"
    admit = {arm: sum(b["counts"][arm].get("ADMIT", 0) for b in books_out) for arm in ARMS}
    headline = (
        f"flip entries (verdict decided by how many years were counted): "
        f"A {tot['A_raw']} / B {tot['B_nfree']} / C {tot['C_noconvert']} / "
        f"D {tot['D_top_half']}; ADMITs over {sum(b['n_cells'] for b in books_out)} cells: "
        f"A {admit['A_raw']} / B {admit['B_nfree']} / C {admit['C_noconvert']} / "
        f"D {admit['D_top_half']}")
    return {
        "face": "etf_book_year_gate_nfree_ruler",
        "evidence_cutoff": grid.get("evidence_cutoff"),
        "asof": grid.get("asof"),
        "question": ("If only the top-2 LINE is converted into n-free units (the book's "
                     "number untouched), does a verdict still depend on how many years "
                     "were counted?"),
        "rule": {
            "f_nfree": "(top2_share - 2/n) / (1 - 2/n)   [arm B: convert the LINE]",
            "F_BENCH_LENGTH": F_BENCH_LENGTH,
            "F_LINE": round(F_LINE, 6),
            "F_LINE_derivation": ("(TOP2_SHARE_MAX - 2/4) / (1 - 2/4) with TOP2_SHARE_MAX "
                                  "imported from candidate_year_gate"),
            "C_noconvert_line": G.TOP2_SHARE_MAX,
            "D_top_half": ("sum of the best ceil(n/2) years / sum of all years, line left "
                           "at TOP2_SHARE_MAX -- keep the sample, make the COUNT n-free "
                           "instead of the floor; the equal-share baseline is 0.5 at every n"),
            "flip_definition": ("an entry whose verdicts across the length grid are not all "
                                "the same and include at least one ADMIT"),
            "verdict_rule": {
                "NO_FLIP_TO_REMOVE": "A has zero flip entries",
                "TOP_HALF_RULER_REMOVES_FLIP": "D has zero flip entries",
                "TOP_HALF_RULER_CUTS_BUT_KEEPS_FLIP": "0 < D < A",
                "TOP_HALF_RULER_KEEPS_FLIP": "D >= A",
            },
            "pinned_before_read": True,
        },
        "gate_lines_imported": {"TOP2_SHARE_MAX": G.TOP2_SHARE_MAX,
                                "POSITIVE_YEARS_SHARE": G.POSITIVE_YEARS_SHARE,
                                "WORST_YEAR_FLOOR_PP": G.WORST_YEAR_FLOOR_PP,
                                "CAPACITY_FLOOR_CNY": G.CAPACITY_FLOOR_CNY},
        "data": dict(grid.get("data") or {}, capacity_cny_1day_5pct=cap),
        "source_grid": GRID,
        "verdict": verdict,
        "cross_length_verdict": cross_length_verdict(books_out),
        "subsets": list(SUBSETS),
        "headline": headline,
        "flip_totals": tot,
        "admit_totals": admit,
        "books": books_out,
    }


def self_checks(face: dict) -> list[str]:
    """Every claim in the receipt re-derived from the cells it shipped."""
    bad = []
    for b in face["books"]:
        for c in b["cells"]:
            if c["stored_top2_share"] is not None and c["top2_share_rederived"] is not None:
                if abs(c["stored_top2_share"] - c["top2_share_rederived"]) > 5e-4:
                    bad.append(f"{b['book']} {c['entry']} h{c['horizon_years']} "
                               f"top2 stored {c['stored_top2_share']} != "
                               f"re-derived {c['top2_share_rederived']}")
            if c["verdicts"]["A_raw"] != c["stored_verdict"]:
                bad.append(f"{b['book']} {c['entry']} h{c['horizon_years']} "
                           f"A_raw {c['verdicts']['A_raw']} != stored {c['stored_verdict']}")
            # B and D must be bit-identical to A at the benchmark length
            if c["horizon_years"] == F_BENCH_LENGTH:
                for arm in ("B_nfree", "D_top_half"):
                    if c["verdicts"][arm] != c["verdicts"]["A_raw"]:
                        bad.append(f"{b['book']} {c['entry']} {arm} != A at h={F_BENCH_LENGTH}")
            # k_half must be the best half by construction
            if c["k_half"] != k_half(c["n_years"]):
                bad.append(f"{b['book']} {c['entry']} k_half {c['k_half']} != "
                           f"{k_half(c['n_years'])}")
            # at n=4 the best half IS top-2, so D's statistic must equal A's
            if c["n_years"] == 4 and (c["top_half_share"] is not None):
                if abs(c["top_half_share"] - c["top2_share_rederived"]) > 1e-9:
                    bad.append(f"{b['book']} {c['entry']} top_half {c['top_half_share']} "
                               f"!= top2 {c['top2_share_rederived']} at n=4")
            # only Y4 may differ between arms
            for arm in ("B_nfree", "C_noconvert", "D_top_half"):
                extra = set(c["failing"][arm]) - set(c["failing"]["A_raw"]) - {"Y4_top2_share"}
                if extra:
                    bad.append(f"{b['book']} {c['entry']} {arm} moved {sorted(extra)}")
        # counts must add up to the cell list
        for arm, cnt in b["counts"].items():
            if sum(cnt.values()) != b["n_cells"]:
                bad.append(f"{b['book']} {arm} counts {sum(cnt.values())} != {b['n_cells']}")
        for arm, fl in b["flips"].items():
            if fl["n_flip"] > fl["n_entries"]:
                bad.append(f"{b['book']} {arm} flips {fl['n_flip']} > entries {fl['n_entries']}")
    # negative control must be looser than A for every book (line left unconverted)
    for b in face["books"]:
        a = b["counts"]["A_raw"].get("ADMIT", 0)
        c = b["counts"]["C_noconvert"].get("ADMIT", 0)
        if c < a:
            bad.append(f"{b['book']} C_noconvert ADMITs {c} < A {a} "
                       f"(conversion direction is wrong)")
    # recompute totals and the verdict word
    tot = {arm: sum(b["flips"][arm]["n_flip"] for b in face["books"]) for arm in ARMS}
    if tot != face["flip_totals"]:
        bad.append(f"flip totals drifted {tot} != {face['flip_totals']}")
    # subset table must re-derive from the shipped cells
    for b in face["books"]:
        want = subset_probe(b["cells"])
        if want != b["subsets"]:
            bad.append(f"{b['book']} subset table does not re-derive")
        # a single-length subset can never flip
        if b["subsets"]["h4"][ARMS[0]] != 0:
            bad.append(f"{b['book']} h4 subset reports a flip")
    if face.get("cross_length_verdict") != cross_length_verdict(face["books"]):
        bad.append("cross-length verdict does not re-derive")
    return bad


def cmd_run() -> int:
    import time
    t0 = time.time()
    with io.open(os.path.join(ROOT, GRID), encoding="utf-8") as fh:
        grid = json.load(fh)
    face = build(grid)
    bad = self_checks(face)
    if bad:
        print("SELF-CHECK FAILED (receipt not written):")
        for line in bad[:20]:
            print("  " + line)
        return 3
    face["elapsed_sec"] = round(time.time() - t0, 2)
    out = os.path.join(ROOT, OUT)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"wrote {OUT}")
    print(f"verdict={face['verdict']}")
    print(f"cross_length_verdict={face['cross_length_verdict']}")
    print(face["headline"])
    for b in face["books"]:
        sub = "  ".join(f"{s}:{'/'.join(str(b['subsets'][s][a]) for a in ARMS)}"
                        for s in face["subsets"])
        print(f"  {b['book']:<28} flips A={b['flips']['A_raw']['n_flip']:>3} "
              f"B={b['flips']['B_nfree']['n_flip']:>3} "
              f"C={b['flips']['C_noconvert']['n_flip']:>3} "
              f"D={b['flips']['D_top_half']['n_flip']:>3}  "
              f"ADMIT A={b['counts']['A_raw'].get('ADMIT',0):>3} "
              f"B={b['counts']['B_nfree'].get('ADMIT',0):>3} "
              f"C={b['counts']['C_noconvert'].get('ADMIT',0):>3} "
              f"D={b['counts']['D_top_half'].get('ADMIT',0):>3}")
        print(f"    subsets (A/B/C/D): {sub}")
    return 0


def cmd_check() -> int:
    path = os.path.join(ROOT, OUT)
    if not os.path.exists(path):
        print("CHECK FAILED: receipt missing")
        return 2
    with io.open(path, encoding="utf-8") as fh:
        face = json.load(fh)
    with io.open(os.path.join(ROOT, GRID), encoding="utf-8") as fh:
        grid = json.load(fh)
    bad = self_checks(face)
    if bad:
        print("CHECK FAILED")
        for line in bad[:25]:
            print("  " + line)
        return 1
    fresh = build(grid)
    drift = []
    if fresh["flip_totals"] != face["flip_totals"]:
        drift.append(f"flip totals {face['flip_totals']} -> {fresh['flip_totals']}")
    if fresh["verdict"] != face["verdict"]:
        drift.append(f"verdict {face['verdict']} -> {fresh['verdict']}")
    for a, b in zip(face["books"], fresh["books"]):
        if a["counts"] != b["counts"]:
            drift.append(f"{a['book']} counts drifted")
        if a["subsets"] != b["subsets"]:
            drift.append(f"{a['book']} subset table drifted")
    if fresh["cross_length_verdict"] != face["cross_length_verdict"]:
        drift.append(f"cross-length verdict {face['cross_length_verdict']} -> "
                     f"{fresh['cross_length_verdict']}")
    if drift:
        # upstream grid moved: that is STALE, not a defect of this face
        print("STALE: the source grid no longer re-derives this receipt")
        for line in drift[:10]:
            print("  " + line)
        return 4
    print(f"CHECK OK verdict={face['verdict']} books={len(face['books'])} "
          f"cells={sum(b['n_cells'] for b in face['books'])} "
          f"cutoff={face['evidence_cutoff']}")
    print(face["headline"])
    return 0


def _leg(name, cond, detail=""):
    return (name, bool(cond), detail)


def cmd_selftest() -> int:
    legs = []
    # 1. the conversion is the identity at the benchmark length
    for n in (4,):
        t2 = 0.70
        f = f_nfree(t2, n)
        legs.append(_leg(f"f_nfree maps TOP2 at h={n} onto F_LINE",
                         f is not None and abs(f - F_LINE) < 1e-12, f"f={f}"))
    # 2. flat years score exactly the floor: f = 0
    flat = [{"year": str(2020 + i), "net_pct": 10.0, "cohorts": 4, "partial": False}
            for i in range(5)]
    fflat = f_nfree(top2_share(flat), len(flat))
    legs.append(_leg("equal yearly returns score f=0 at any n",
                     fflat is not None and abs(fflat) < 1e-12, f"f={fflat}"))
    # 3. two years carrying everything: f = 1
    conc = [{"year": "2020", "net_pct": 50.0, "cohorts": 4, "partial": False},
            {"year": "2021", "net_pct": 50.0, "cohorts": 4, "partial": False},
            {"year": "2022", "net_pct": 0.0, "cohorts": 4, "partial": False},
            {"year": "2023", "net_pct": 0.0, "cohorts": 4, "partial": False}]
    fconc = f_nfree(top2_share(conc), len(conc))
    legs.append(_leg("two years carrying the sample score f=1",
                     fconc is not None and abs(fconc - 1.0) < 1e-12, f"f={fconc}"))
    # 4. r2578's own case: the same yearly block read at h=4 and h=5 must not
    #    move under B once the block is what determines the answer
    blk4 = [{"year": "2020", "net_pct": 25.99, "cohorts": 4, "partial": False},
            {"year": "2021", "net_pct": 9.52, "cohorts": 4, "partial": False},
            {"year": "2022", "net_pct": 2.33, "cohorts": 4, "partial": False},
            {"year": "2023", "net_pct": 5.27, "cohorts": 4, "partial": False}]
    blk5 = blk4 + [{"year": "2024", "net_pct": 13.34, "cohorts": 4, "partial": False}]
    a4 = arm_verdicts(blk4, None)["verdicts"]["A_raw"]
    a5 = arm_verdicts(blk5, None)["verdicts"]["A_raw"]
    b4 = arm_verdicts(blk4, None)["verdicts"]["B_nfree"]
    b5 = arm_verdicts(blk5, None)["verdicts"]["B_nfree"]
    legs.append(_leg("reproduce r2578: A moves from h=4 to h=5", a4 != a5, f"{a4} -> {a5}"))
    # 5. B is not claimed to be stable on that block -- the sample got one more
    #    year, so B is allowed to move too; what is forbidden is B moving at
    #    FIXED length. Assert the h=4 identity already covers that, and here
    #    just print the pair without claiming equality.
    legs.append(_leg("B at h=4 equals A at h=4 (identity up to the line)",
                     b4 == a4, f"B4={b4} A4={a4} B5={b5}"))
    # 6. negative control: leaving the line unconverted is looser, never tighter
    c4 = arm_verdicts(blk5, None)["verdicts"]["C_noconvert"]
    admit_c = sum(1 for v in (c4,) if v == "ADMIT")
    admit_a = sum(1 for v in (a5,) if v == "ADMIT")
    legs.append(_leg("unconverted line is loose on the r2578 block",
                     admit_c >= admit_a, f"C={c4} A={a5}"))
    # 7. n below the benchmark length has no f (printed, never a pass)
    legs.append(_leg("n<4 yields no f (never treated as a pass)",
                     f_nfree(0.9, 3) is None))
    # 8. negative total scores no share (None), not zero
    neg = [{"year": "2020", "net_pct": -5.0, "cohorts": 4, "partial": False},
           {"year": "2021", "net_pct": -3.0, "cohorts": 4, "partial": False}]
    legs.append(_leg("negative-total sample has no top2_share", top2_share(neg) is None))
    legs.append(_leg("and no f either", f_nfree(top2_share(neg), len(neg)) is None))
    # 9. flip detector: an entry that admits at one length and refuses at another
    fake = [{"entry": "2020-01-01", "horizon_years": 4, "verdicts": {"A_raw": "ADMIT"}},
            {"entry": "2020-01-01", "horizon_years": 5, "verdicts": {"A_raw": "CONDITIONAL"}}]
    fl = flips(fake, "A_raw")
    legs.append(_leg("flip detector counts a length-decided entry", fl["n_flip"] == 1,
                     json.dumps(fl["flip_entries"], ensure_ascii=False)[:80]))
    same = [{"entry": "2020-01-01", "horizon_years": 4, "verdicts": {"A_raw": "ADMIT"}},
            {"entry": "2020-01-01", "horizon_years": 5, "verdicts": {"A_raw": "ADMIT"}}]
    legs.append(_leg("stable entry is not a flip", flips(same, "A_raw")["n_flip"] == 0))
    only_refuse = [{"entry": "2020-01-01", "horizon_years": 4, "verdicts": {"A_raw": "REFUSE"}},
                   {"entry": "2020-01-01", "horizon_years": 5, "verdicts": {"A_raw": "CONDITIONAL"}}]
    legs.append(_leg("length-decided but never admitting is not the flip we count",
                     flips(only_refuse, "A_raw")["n_flip"] == 0))
    # 10. D's count is the best half: 4->2, 5->3, 6->3, 7->4, 8->4
    legs.append(_leg("k_half is ceil(n/2)",
                     [k_half(n) for n in (4, 5, 6, 7, 8)] == [2, 3, 3, 4, 4],
                     str([k_half(n) for n in (4, 5, 6, 7, 8)])))
    # 11. equal yearly returns score 0.5 on the top-half statistic at every n
    flat6 = [{"year": str(2020 + i), "net_pct": 10.0, "cohorts": 4, "partial": False}
             for i in range(6)]
    th6 = topk_share(flat6, k_half(len(flat6)))
    legs.append(_leg("top-half baseline is 0.5 at n=6", th6 is not None and abs(th6 - 0.5) < 1e-12,
                     f"{th6}"))
    # 12. at n=4 D's statistic IS top-2
    th4 = topk_share(blk4, k_half(len(blk4)))
    legs.append(_leg("top-half == top2 at n=4",
                     abs(th4 - top2_share(blk4)) < 1e-12, f"{th4}"))
    # 13. THE n-FREE PROPERTY: duplicate every year of a 4-year sample. The book
    #     did not change shape, so the statistic must not change. D holds, A does not.
    shape = [{"year": "2020", "net_pct": 40.0, "cohorts": 4, "partial": False},
             {"year": "2021", "net_pct": 10.0, "cohorts": 4, "partial": False},
             {"year": "2022", "net_pct": 5.0, "cohorts": 4, "partial": False},
             {"year": "2023", "net_pct": 5.0, "cohorts": 4, "partial": False}]
    dup = [dict(r, year=str(int(r["year"]) + 4)) for r in shape] + shape
    th_shape = topk_share(shape, k_half(len(shape)))
    th_dup = topk_share(dup, k_half(len(dup)))
    legs.append(_leg("top-half share is invariant when the sample is duplicated",
                     abs(th_shape - th_dup) < 1e-12, f"{th_shape} -> {th_dup}"))
    a_shape, a_dup = top2_share(shape), top2_share(dup)
    legs.append(_leg("top-2 share is NOT invariant under the same duplication",
                     abs(a_shape - a_dup) > 0.1, f"{a_shape} -> {a_dup}"))
    # 14. and the converted line inherits that instability (so B alone cannot fix it)
    f_shape, f_dup = f_nfree(a_shape, 4), f_nfree(a_dup, 8)
    legs.append(_leg("converted line B still moves under duplication",
                     abs(f_shape - f_dup) > 0.05, f"{f_shape} -> {f_dup}"))
    # 15. negative years can push a top-half share above 1: printed, not a defect
    neg_half = [{"year": "2020", "net_pct": 60.0, "cohorts": 4, "partial": False},
                {"year": "2021", "net_pct": 40.0, "cohorts": 4, "partial": False},
                {"year": "2022", "net_pct": -20.0, "cohorts": 4, "partial": False},
                {"year": "2023", "net_pct": -10.0, "cohorts": 4, "partial": False}]
    tnh = topk_share(neg_half, k_half(4))
    legs.append(_leg("top-half share can exceed 1 with negative years (disclosed)",
                     tnh is not None and tnh > 1.0, f"{tnh}"))
    # 16. F_LINE derivation is the gate's own constant, not a hand number
    legs.append(_leg("F_LINE derives from the imported line",
                     abs(F_LINE - 0.40) < 1e-12, f"F_LINE={F_LINE}"))
    ok = sum(1 for _, c, _ in legs if c)
    for name, cond, detail in legs:
        print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    print(f"selftest {ok}/{len(legs)}")
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd not in ("run", "check", "selftest"):
        # an unrecognised word must not fall through into a write
        print(f"unknown command {cmd!r}; use run | check | selftest")
        return 2
    return {"run": cmd_run, "check": cmd_check, "selftest": cmd_selftest}[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
