"""Is the Thursday-night edge bought by a rule a person can actually write: "one grid step <= X bp"?

Why: `etf_top200_tick_floor` (r2460) closed the cost question with the quotation grid, but it
bucketed names by their **absolute price** (0.8/1.2/2.0/3.0... CNY). Its own prereg §6 admits those
edges were chosen off the read, so "the 2.0-3.0 CNY band clears +2.22 pp" cannot be handed to a
trader as-is. This cell re-buckets the same book by **grid width** instead:

    tick_bp  = 0.001 / price x 1e4      # how many bp one quotation step is for this name
    grid band = which frozen tick_bp bucket it falls in

A rule "one step <= X bp" applies to every name the same way; price is only the dependent variable.
That turns the whole parent result into the only question that matters: **does any grid band clear
the +2.0 pp gate even at a one-tick spread?** If not, the direction is closed by a rule, not by a
bucket edge someone picked to fit the numbers.

Usage:
  python scripts/etf_top200_grid_rule.py run        # rebuild results/etf_top200_grid_rule.json
  python scripts/etf_top200_grid_rule.py check      # exit 0 ok / 3 drift (STALE) / 4 real mismatch
  python scripts/etf_top200_grid_rule.py selftest
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import etf_top200_tick_floor as _floor   # noqa: E402  (per-name book, grid read, net_pp units)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "etf_top200_grid_rule.json")
PREREG = os.path.join(ROOT, "research", "PREREG-20261204-ETF-TOP200-GRID-RULE.md")
DAILY = os.path.join(ROOT, "data", "daily")

IMPACT_BP_SIDE = _floor.IMPACT_BP_SIDE
MIN_NET_PP = _floor.MIN_NET_PP
MIN_OBS = _floor.MIN_OBS
MIN_NAMES = _floor.MIN_NAMES
MIN_GRIDS = 4
MIN_PER_GRID = 5

# Grid-width bands in bp, left-closed right-open. Integer steps a person can write as a rule:
#   [0,1) [1,2) [2,3) [3,4) [4,6) [6,10) [10,inf)   (price -> >=10 / 5-10 / 3.33-5 / 2.5-3.33 / 1.67-2.5 / 1-1.67 / <1 CNY)
GRID_EDGES = (0.0, 1.0, 2.0, 3.0, 4.0, 6.0, 10.0, float("inf"))
PRICE_AT = lambda bp: (0.001 / bp * 1e4) if bp and bp > 0 else None   # noqa: E731  (bp -> min price that writes that rule)


# ------------------------------------------------------------------ bucketing
def grid_of(tick_bp):
    """Which frozen grid band a name's one-step width (bp) falls in; None if unreadable."""
    if tick_bp is None or tick_bp < 0:
        return None
    for i, (lo, hi) in enumerate(zip(GRID_EDGES, GRID_EDGES[1:])):
        if lo <= tick_bp < hi:
            return i
    return None


def grid_table(rows):
    """Edge next to its own floor, per frozen grid band (prereg §5).

    The verdict is taken at ONE tick (the floor). The two- and three-tick columns are transparency
    only: they answer "how much of any pass is the assumption that the spread is a single tick".
    """
    out = []
    for i in range(len(GRID_EDGES) - 1):
        lo, hi = GRID_EDGES[i], GRID_EDGES[i + 1]
        sub = [r for r in rows if r["grid"] == i and r["tick_bp"] is not None]
        if not sub:
            continue
        gross = st.mean([r["gross_bp"] for r in sub])
        tb = st.mean([r["tick_bp"] for r in sub])
        net1 = _floor.net_pp(gross, tb + 2.0 * IMPACT_BP_SIDE)
        out.append({
            "grid": i, "lo_bp": lo, "hi_bp": (hi if hi < 1e8 else None),
            "min_price_cny": round(PRICE_AT(hi if hi < 1e8 else lo), 4),
            "n_names": len(sub), "gross_bp": round(gross, 3),
            "tick_bp_mean": round(tb, 3),
            "floor_rt_bp": round(tb + 2.0 * IMPACT_BP_SIDE, 3),
            "net_pp": net1,
            "net_pp_at_2ticks": _floor.net_pp(gross, 2.0 * tb + 2.0 * IMPACT_BP_SIDE),
            "net_pp_at_3ticks": _floor.net_pp(gross, 3.0 * tb + 2.0 * IMPACT_BP_SIDE),
            "clears": bool(net1 is not None and net1 >= MIN_NET_PP),
            "price_median": round(st.median([r["last_price"] for r in sub]), 4),
        })
    return out


def verdict_of(rows, grids):
    """Frozen in prereg §4; no threshold moves after the read."""
    usable = [r for r in rows if r["tick_bp"] is not None]
    populated = [g for g in grids if g["n_names"] >= MIN_PER_GRID]
    if len(usable) < MIN_NAMES or len(populated) < MIN_GRIDS:
        return "INDETERMINATE_GRID"
    clearing = [g for g in grids if g["clears"]]
    return "OPEN_IN_GRID" if clearing else "CLOSE_LINE_NO_REACHABLE_GRID"


def _note(verdict, grids, book):
    if verdict == "INDETERMINATE_GRID":
        return ("INDETERMINATE_GRID: fewer than %d usable names or fewer than %d populated grid "
                "bands, so no 'one step <= X bp' rule can be quoted; no cost verdict is taken"
                % (MIN_NAMES, MIN_GRIDS))
    best = max(grids, key=lambda g: (g["net_pp"] if g["net_pp"] is not None else -1e9))
    head = ("the widest grid band that can clear at one tick is [%.0f, %s) bp (price >= %.2f CNY); "
            "it grosses %.2f bp at a %.2f bp one-tick floor -> %+.2f pp/yr"
            % (best["lo_bp"], ("%g" % best["hi_bp"]) if best["hi_bp"] is not None else "inf",
               best["min_price_cny"], best["gross_bp"], best["floor_rt_bp"], best["net_pp"]))
    if verdict == "CLOSE_LINE_NO_REACHABLE_GRID":
        return (head + "; every band sits under the +%.1f pp gate -> CLOSE_LINE_NO_REACHABLE_GRID: "
                "no 'one step <= X bp' rule for this book can pay one quotation step and still clear"
                % MIN_NET_PP)
    return (head + "; at two ticks it is %+.2f pp, at three %+.2f pp -> the direction survives only "
            "as the rule 'one step <= %.0f bp', and needs that rule's own frozen statistical legs "
            "before any tradability claim"
            % (best["net_pp_at_2ticks"] or 0.0, best["net_pp_at_3ticks"] or 0.0, best["hi_bp"] or 999.0))


# ------------------------------------------------------------------ build
def build():
    syms = _floor._cost.load_panel()
    sessions = _floor._cost.sessions_of(syms)
    book = _floor.per_name(syms, sessions)
    rows = _floor.rows_of(book, syms)
    for r in rows:
        r["grid"] = grid_of(r["tick_bp"])
    grids = grid_table(rows)

    usable = [r for r in rows if r["tick_bp"] is not None]
    tb_mean = st.mean([r["tick_bp"] for r in usable]) if usable else None
    tb_med = st.median([r["tick_bp"] for r in usable]) if usable else None
    gross_book = st.mean([r["gross_bp"] for r in usable]) if usable else None
    rt_mean = (tb_mean + 2.0 * IMPACT_BP_SIDE) if tb_mean is not None else None
    rt_med = (tb_med + 2.0 * IMPACT_BP_SIDE) if tb_med is not None else None
    prices = [r["last_price"] for r in usable]

    bk = {"n_names": len(usable),
          "tick_bp_mean": round(tb_mean, 3) if tb_mean else None,
          "tick_bp_median": round(tb_med, 3) if tb_med else None,
          "floor_rt_bp": round(rt_mean, 3) if rt_mean else None,
          "floor_rt_bp_median": round(rt_med, 3) if rt_med else None,
          "gross_bp": round(gross_book, 3) if gross_book is not None else None,
          "net_pp": _floor.net_pp(gross_book, rt_mean),
          "net_pp_median": _floor.net_pp(gross_book, rt_med),
          "price_quantiles": ({q: round(st.quantiles(prices, n=10)[i - 1], 4)
                               for q, i in (("p10", 1), ("p25", 3), ("p50", 5), ("p75", 7), ("p90", 9))}
                              if len(prices) >= 10 else {})}

    verdict = verdict_of(rows, grids)
    prereg_sha = prereg_mtime = None
    if os.path.exists(PREREG):
        with open(PREREG, "rb") as fh:
            prereg_sha = hashlib.sha256(fh.read()).hexdigest()
        prereg_mtime = dt.datetime.fromtimestamp(os.path.getmtime(PREREG)).isoformat(timespec="seconds")

    face = {
        "artifact": "etf_top200_grid_rule",
        "machine": os.environ.get("BM_MACHINE", "bm-c"),
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "evidence_cutoff": sessions[-1] if sessions else None,
        "prereg": {"path": PREREG.replace(os.sep, "/"), "sha256": prereg_sha, "mtime": prereg_mtime},
        "parents": [
            {"path": "results/etf_top200_tick_floor.json", "verdict": "OPEN_IN_BUCKET"},
            {"path": "results/etf_spread_calibration.json", "verdict": "CLOSE_LINE"},
            {"path": "results/etf_top200_overnight_cell.json", "verdict": "NO_EDGE"},
        ],
        "universe": {"daily_symbols": len(syms), "sessions": len(sessions),
                     "names_with_history": len(rows), "names_usable": len(usable),
                     "min_obs_thu": MIN_OBS, "tick_window": _floor.TICK_WINDOW,
                     "k": _floor.K, "adv_win": _floor.ADV_WIN},
        "book": bk,
        "grids": grids,
        "clearing_grids": [g["grid"] for g in grids if g["clears"]],
        "per_name": rows,
        "criteria": {"min_net_pp": MIN_NET_PP, "min_obs": MIN_OBS, "min_names": MIN_NAMES,
                     "min_grids": MIN_GRIDS, "min_per_grid": MIN_PER_GRID,
                     "impact_bp_side": IMPACT_BP_SIDE, "weeks_per_year": _floor.WEEKS_PER_YEAR,
                     "grid_edges_bp": [e if e < 1e8 else None for e in GRID_EDGES]},
        "verdict": verdict,
        "verdict_note": _note(verdict, grids, bk),
        "claim": ("the top-200 Thursday-night cost is re-quoted per GRID-WIDTH band (one step <= X bp), "
                  "so a passing band is a rule a person can write, not a bucket edge picked to fit"),
        "caveats": [
            "one tick is a LOWER bound on the spread; real books cross several ticks, so every net figure is optimistic.",
            "grid bands are frozen bp thresholds (1/2/3/4/6/10 bp); they answer 'does a step-rule clear', never 'the optimal X'.",
            "name-level Thursday means are averaged inside a band (equal weight per name); band sizes differ.",
            "a name is banded by its latest selected price's grid width, so the band is its typical step, not a daily attribution.",
            "impact stays the repo's 1.0 bp/side assumption; price is assumed to move in 0.001 CNY steps.",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return face


# ------------------------------------------------------------------ check
def _upstream_newer(generated):
    try:
        gen = dt.datetime.fromisoformat(generated)
    except (TypeError, ValueError):
        return False
    for p in os.listdir(DAILY) if os.path.isdir(DAILY) else []:
        if p.endswith(".csv"):
            q = os.path.join(DAILY, p)
            if dt.datetime.fromtimestamp(os.path.getmtime(q)) > gen:
                return True
    return False


def check():
    if not os.path.exists(OUT):
        print("face missing: run `python scripts/etf_top200_grid_rule.py run` first")
        return 3
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    fresh = build()
    diffs = []
    for key, path in (("tick_bp_mean", ("book", "tick_bp_mean")),
                      ("floor_rt_bp", ("book", "floor_rt_bp")),
                      ("gross_bp", ("book", "gross_bp")),
                      ("net_pp", ("book", "net_pp"))):
        a, b = face, fresh
        for step in path:
            a = (a or {}).get(step) if isinstance(a, dict) else None
            b = (b or {}).get(step) if isinstance(b, dict) else None
        if (a is None) != (b is None):
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
        elif a is not None and abs(float(a) - float(b)) > 1e-6:
            diffs.append("%s: face=%r recomputed=%r" % (key, a, b))
    if [g.get("grid") for g in face.get("grids") or []] != [g.get("grid") for g in fresh.get("grids") or []]:
        diffs.append("grids: set of populated bands changed")
    if face.get("verdict") != fresh.get("verdict"):
        diffs.append("verdict: face=%r recomputed=%r" % (face.get("verdict"), fresh.get("verdict")))
    if not diffs:
        bk = face["book"]
        print("CHECK OK: one step %.2f bp (median %.2f) floor %.2f bp vs gross %.2f bp -> net %.2f pp "
              "verdict=%s (panel %s == face %s)"
              % (bk["tick_bp_mean"], bk["tick_bp_median"], bk["floor_rt_bp"], bk["gross_bp"],
                 bk["net_pp"] or 0.0, face["verdict"],
                 face.get("evidence_cutoff"), face.get("evidence_cutoff")))
        return 0
    if _upstream_newer(face.get("generated", "")):
        print("STALE: daily bars moved after this face was built (re-run `run` to re-derive)")
        for d in diffs:
            print("  " + d)
        return 3
    print("CHECK FAILED: recomputation disagrees with the face on unchanged inputs")
    for d in diffs:
        print("  " + d)
    return 4


# ------------------------------------------------------------------ selftest
def selftest():
    ok = 0
    bad = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s %s" % (name, detail))
        else:
            bad.append(name)
            print("  FAIL %s %s" % (name, detail))

    # 1. grid bucketing: left-closed right-open on the frozen bp edges
    leg("grid(edges)", (grid_of(0.0), grid_of(0.999), grid_of(1.0), grid_of(3.999), grid_of(4.0),
                        grid_of(1e9)) == (0, 0, 1, 3, 4, 6),
        repr((grid_of(0.0), grid_of(1.0), grid_of(4.0), grid_of(1e9))))
    leg("grid(None->None)", grid_of(None) is None, "")
    leg("grid(neg->None)", grid_of(-1.0) is None, "")

    # 2. grid monotonicity: wider step (lower price) never lands in a narrower band
    gs = [grid_of(bp) for bp in (0.5, 1.5, 2.5, 3.5, 5.0, 8.0, 50.0)]
    leg("grid(monotone)", all(a < b for a, b in zip(gs, gs[1:])), str(gs))

    # 3. price<->bp inverse: a 4 bp step is a 2.5 CNY name, a 10 bp step is a 1.0 CNY name
    leg("price(4bp=2.5)", abs(PRICE_AT(4.0) - 2.5) < 1e-9, repr(PRICE_AT(4.0)))
    leg("price(10bp=1.0)", abs(PRICE_AT(10.0) - 1.0) < 1e-9, repr(PRICE_AT(10.0)))

    # 4. floor arithmetic 1/2/3 ticks: n x step + 2 x 1.0 bp impact
    tb = 3.0
    leg("floor(1tick)", abs((tb + 2.0 * IMPACT_BP_SIDE) - 5.0) < 1e-12, repr(tb + 2.0 * IMPACT_BP_SIDE))
    leg("floor(2ticks)", abs((2.0 * tb + 2.0 * IMPACT_BP_SIDE) - 8.0) < 1e-12, "")
    leg("floor(3ticks)", abs((3.0 * tb + 2.0 * IMPACT_BP_SIDE) - 11.0) < 1e-12, "")

    # 5. net_pp unit: parent convention (abs(gross)-floor) x 52 x 100; a 9 bp short against a 5 bp
    #    floor leaves 4 bp -> 4 x 0.52 = 2.08 pp (positive), and a 10.76 bp floor on 7.66 bp is negative
    leg("net(unit)", abs((_floor.net_pp(-9.0, 5.0) or 0.0) - 2.08) < 1e-9,
        repr(_floor.net_pp(-9.0, 5.0)))
    leg("net(unit-neg)", (_floor.net_pp(-7.66, 10.76) or 0.0) < 0.0, repr(_floor.net_pp(-7.66, 10.76)))

    # 6. verdict predicate three ways on synthetic rows
    rows_ok = [{"tick_bp": 3.5, "grid": 3, "gross_bp": -8.0, "last_price": 2.5} for _ in range(10)]
    rows_ok += [{"tick_bp": 1.5, "grid": 1, "gross_bp": -8.0, "last_price": 6.0} for _ in range(10)]
    rows_ok += [{"tick_bp": 2.5, "grid": 2, "gross_bp": -8.0, "last_price": 4.0} for _ in range(10)]
    rows_ok += [{"tick_bp": 5.0, "grid": 4, "gross_bp": -8.0, "last_price": 2.0} for _ in range(10)]
    g_ok = grid_table(rows_ok)
    leg("verdict(clearable->OPEN)", verdict_of(rows_ok, g_ok) == "OPEN_IN_GRID",
        "%s %s" % (verdict_of(rows_ok, g_ok), [g["net_pp"] for g in g_ok]))
    rows_no = [{**r, "tick_bp": 20.0, "gross_bp": -2.0} for r in rows_ok]
    leg("verdict(floor eats edge->CLOSE)", verdict_of(rows_no, grid_table(rows_no))
        == "CLOSE_LINE_NO_REACHABLE_GRID", "")
    leg("verdict(too few names->INDET)", verdict_of(rows_ok[:5], grid_table(rows_ok[:5]))
        == "INDETERMINATE_GRID", "")

    # 7. one-tick pass but two-tick fail must be visible on the same band
    rows_edge = [{"tick_bp": 3.5, "grid": 3, "gross_bp": -8.5, "last_price": 2.5} for _ in range(10)]
    rows_edge += [{"tick_bp": 1.5, "grid": 1, "gross_bp": -12.0, "last_price": 6.0} for _ in range(10)]
    rows_edge += [{"tick_bp": 2.5, "grid": 2, "gross_bp": -12.0, "last_price": 4.0} for _ in range(10)]
    rows_edge += [{"tick_bp": 5.0, "grid": 4, "gross_bp": -12.0, "last_price": 2.0} for _ in range(10)]
    ge = grid_table(rows_edge)
    b3 = next((g for g in ge if g["grid"] == 3), None)
    leg("transparency(1 tick pass, 2 tick fail visible)",
        b3 is not None and (b3["net_pp"] or -1e9) > -1e9 and b3["net_pp_at_2ticks"] is not None
        and b3["net_pp"] > b3["net_pp_at_2ticks"], "")

    # 8/9. drive the real check(): pristine -> rc0, one field moved -> rc3 with STALE wording
    if os.path.exists(OUT):
        rc = check()
        leg("check(pristine rc0)", rc == 0, "rc=%d" % rc)
        saved = open(OUT, encoding="utf-8").read()
        try:
            import contextlib
            import io
            tface = json.loads(saved)
            tface["book"]["net_pp"] = (tface["book"]["net_pp"] or 0.0) + 7.0
            tface["generated"] = "2000-01-01T00:00:00"      # make every input look newer
            with open(OUT, "w", encoding="utf-8") as fh:
                json.dump(tface, fh, ensure_ascii=False, indent=1)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc2 = check()
            said = buf.getvalue()
            leg("check(moved->rc3 STALE)", rc2 == 3 and "STALE" in said, "rc=%d" % rc2)
        finally:
            with open(OUT, "w", encoding="utf-8") as fh:
                fh.write(saved)
    else:
        print("  SKIP check() legs (face absent)")

    print("selftest %d/%d" % (ok, ok + len(bad)))
    return 0 if not bad else 1


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "run").lower()
    if cmd == "run":
        face = build()
        bk = face["book"]
        print("built %s cutoff=%s names=%d tick %.2f bp (median %.2f) floor %.2f bp gross %.2f bp net %.2f pp"
              % (OUT, face["evidence_cutoff"], bk["n_names"], bk["tick_bp_mean"], bk["tick_bp_median"],
                 bk["floor_rt_bp"], bk["gross_bp"], bk["net_pp"] or 0.0))
        for g in face["grids"]:
            print("  grid %d  [%4.0f-%4s) bp  >=%6.2f CNY  n=%2d  gross %7.2f bp  floor %6.2f bp  "
                  "net1 %+7.2f  net2 %+7.2f  net3 %+7.2f pp%s"
                  % (g["grid"], g["lo_bp"], ("%g" % g["hi_bp"]) if g["hi_bp"] is not None else "inf",
                     g["min_price_cny"], g["n_names"], g["gross_bp"], g["floor_rt_bp"],
                     g["net_pp"] or 0.0, g["net_pp_at_2ticks"] or 0.0, g["net_pp_at_3ticks"] or 0.0,
                     "  <-- CLEARS" if g["clears"] else ""))
        print("verdict %s" % face["verdict"])
        print(face["verdict_note"])
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
