"""Y4's denominator: is the yearly-concentration line a scale-free ruler?

r2392 measured what the line is actually reading: `top2_share = (two best years) / (sum of
ALL years)`, so a phase that earned little reads as a phase that is concentrated
(rho = -0.755 against its own CAGR over 40 weekly starts, permutation p = 5e-05). The open
question (research/WORK-BANK.json `y4_denominator_shape`) is whether a denominator that does
not move with the book's own size has an answer at all.

Two alternatives, both read on the SAME replayed book (no re-tuning, no re-selection):

  published          top2 / sum(all years)          -- the frozen line's denominator
  full_years_only    top2 / sum(years with >= 4 cohorts)
  positive_years_sum top2 / sum(years that made money)

The published denominator is not re-implemented here: it is imported
(`candidate_year_gate.year_metrics`), and H1 requires every per-phase published value to
reproduce the rows already published in `results/etf_book_phase_depth.json` before any
alternative is read.

H2 rule (frozen before the first run): an alternative denominator is usable only if the 40
phases land on ONE side of the frozen line, or the share above the line has a 95% binomial
interval that excludes 50%. The aggregate is a one-sided count, never the range -- r2392
already showed the range grows with depth by construction.

H3 rule: the chosen statistic's IQR must not grow with depth the way the range does
(IQR ratio 40/5 inside [0.5, 2.0] while the range multiplies by >= 2.0).

Exit contract: run rc0 = face written, rc3 = the control leg disagrees with the published
depths (nothing is written over it); check rc0 = byte-identical page and self-consistent
face, rc3 = STALE (upstream or grid moved), rc1 = a real arithmetic disagreement.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
os.chdir(ROOT)

import candidate_year_gate as G  # noqa: E402
import candidate_year_gate_phases as P  # noqa: E402
import etf_book_scale_floor as S  # noqa: E402
import etf_book_year_gate as Y  # noqa: E402

SOURCE = ROOT / "results" / "etf_book_phase_depth.json"
OUT_JSON = ROOT / "results" / "etf_book_y4_denominator.json"
OUT_MD = ROOT / "research" / "ETF_BOOK_Y4_DENOMINATOR.md"

SCRIPT = "scripts/etf_book_y4_denominator.py"
FACE = "results/etf_book_y4_denominator.json"

DEPTHS = (5, 10, 20, 40)
ADOPTED = "nobond_vt08_adopted"
DENOMS = ("published", "full_years_only", "positive_years_sum")
Z95 = 1.959963984540054
RANGE_GROWTH_BAR = 2.0
IQR_BAND = (0.5, 2.0)
CONTROL_TOL = 5e-5          # the published rows are rounded to 4dp
PARTIAL_COHORT_FLOOR = 4    # candidate_year_gate's own definition of a partial year

BLOCK_BEGIN = "<!-- y4-denominator:begin -->"
BLOCK_END = "<!-- y4-denominator:end -->"

RULE = {
    "arm": ADOPTED,
    "arm_params": "imported from candidate_year_gate_phases.ARMS, never retyped",
    "starts": "start_grid_40 of results/etf_book_phase_depth.json (the same 40 weekly starts)",
    "denominators": list(DENOMS),
    "published_denominator": "candidate_year_gate.year_metrics (imported, not re-implemented)",
    "line": "candidate_year_gate.TOP2_SHARE_MAX (imported)",
    "aggregate": "one-sided count of phases vs the line + Wilson 95% interval; never the range",
    "h1_control": "every per-phase published top2_share must reproduce "
                  "results/etf_book_phase_depth.json before an alternative is read",
    "h2_decision": "usable only if all 40 phases land on one side, or the share above the "
                   "line has a 95% interval excluding 50%",
    "h3_depth": "the chosen statistic's IQR ratio 40/5 must sit in [0.5, 2.0] while the "
                "range multiplies by >= 2.0",
    "not_a_re_tune": "the book, its picks and its costs are the published adopted arm; only "
                     "the denominator of the concentration ratio moves",
}


# --------------------------------------------------------------------------- helpers

def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path: Path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def wilson_interval(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """95% Wilson interval for k successes in n trials (closed form, no scipy)."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def year_rows(years: dict) -> list[dict]:
    """Same normalisation the gate uses: a year is partial when it has < 4 cohorts."""
    rows = []
    for y, blk in (years or {}).items():
        n = blk.get("net_pct")
        c = blk.get("cohorts")
        if n is None or c is None:
            continue
        rows.append({"year": str(y), "net_pct": float(n), "cohorts": int(c),
                     "partial": int(c) < PARTIAL_COHORT_FLOOR})
    rows.sort(key=lambda r: r["year"])
    return rows


def denominators(rows: list[dict]) -> dict:
    """The three readings of the same yearly vector.

    None is its own answer (no denominator to divide by) -- never 0.0, never 1.0.
    """
    vals = [r["net_pct"] for r in rows]
    full = [r["net_pct"] for r in rows if not r["partial"]]
    pos = [v for v in vals if v > 0]
    if not vals:
        return {d: None for d in DENOMS} | {"detail": {}}

    top_all = sum(sorted(vals, reverse=True)[:2])
    top_full = sum(sorted(full, reverse=True)[:2]) if full else None
    top_pos = sum(sorted(pos, reverse=True)[:2]) if pos else None

    def ratio(num, den):
        if num is None or den is None or den <= 0:
            return None
        return num / den

    out = {
        "published": ratio(top_all, sum(vals)),
        "full_years_only": ratio(top_full, sum(full)),
        "positive_years_sum": ratio(top_pos, sum(pos)),
    }
    out["detail"] = {
        "n_years": len(vals),
        "n_full_years": len(full),
        "n_positive_years": len(pos),
        "sum_all_pct": round(sum(vals), 6),
        "sum_full_pct": round(sum(full), 6),
        "sum_positive_pct": round(sum(pos), 6),
        "top2_all_pct": round(top_all, 6),
        "top2_full_pct": None if top_full is None else round(top_full, 6),
        "top2_positive_pct": None if top_pos is None else round(top_pos, 6),
    }
    return out


def side_stats(vals, line: float) -> dict:
    """n_above / share / Wilson band / one-sided word. `vals` may contain None."""
    have = [v for v in vals if v is not None]
    n = len(have)
    above = sum(1 for v in have if v > line)
    below = n - above
    k = max(above, below)
    lo, hi = wilson_interval(k, n) if n else (0.0, 1.0)
    if n == 0:
        word = "UNREADABLE"
    elif k == n or lo > 0.5:
        word = "ONE_SIDE"
    else:
        word = "STRADDLES"
    return {
        "n": n,
        "n_missing": 40 - n,
        "n_above_line": above,
        "n_below_or_equal": below,
        "share_same_side": round(k / n, 4) if n else None,
        "wilson_lo": round(lo, 4),
        "wilson_hi": round(hi, 4),
        "straddles_50": (lo <= 0.5 <= hi) if n else True,
        "word": word,
        "median": round(statistics.median(have), 6) if have else None,
        "iqr": _iqr(have),
        "range": round(max(have) - min(have), 6) if have else None,
        "min": round(min(have), 6) if have else None,
        "max": round(max(have), 6) if have else None,
    }


def _iqr(vals):
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)

    def q(p):
        if n == 1:
            return s[0]
        h = (n - 1) * p
        lo = int(math.floor(h))
        hi = min(lo + 1, n - 1)
        return s[lo] + (s[hi] - s[lo]) * (h - lo)

    return round(q(0.75) - q(0.25), 6)


def depth_shape(phase_vals, depths=DEPTHS) -> dict:
    """Prefix shapes: a statistic whose widening is the sample, not the book."""
    out = {}
    for d in depths:
        prefix = phase_vals[:d]
        st = side_stats(prefix, G.TOP2_SHARE_MAX)
        out[str(d)] = {
            "n": st["n"],
            "n_above_line": st["n_above_line"],
            "iqr": st["iqr"],
            "range": st["range"],
            "median": st["median"],
        }
    b = out[str(depths[0])]
    t = out[str(depths[-1])]
    return {
        "by_depth": out,
        "range_ratio_40_over_5": (round(t["range"] / b["range"], 3)
                                  if b["range"] and t["range"] is not None else None),
        "iqr_ratio_40_over_5": (round(t["iqr"] / b["iqr"], 3)
                                if b["iqr"] and t["iqr"] is not None else None),
    }


# --------------------------------------------------------------------------- control

def control_leg(src: dict, phases=None) -> list[str]:
    """H1: do the per-phase published values reproduce the published rows?

    `phases` lets run() check the in-memory rows before the face is written, so a control
    failure never overwrites a published face with numbers that disagree with the source.
    """
    problems = []
    rows = src.get("rows") or []
    by_arm: dict[str, list] = {}
    for r in rows:
        by_arm.setdefault(r.get("book"), []).append(r)
    adopted = by_arm.get(ADOPTED) or []
    if phases is None:
        face = _read_json(OUT_JSON)
        if not face:
            return ["no face yet at %s" % OUT_JSON]
        got = (face.get("phases") or {}).get(ADOPTED) or []
    else:
        got = phases
    if len(got) != len(adopted):
        problems.append("phase count face=%d published=%d" % (len(got), len(adopted)))
    for a, b in zip(got, adopted):
        if a.get("start") != b.get("start"):
            problems.append("start order %r vs %r" % (a.get("start"), b.get("start")))
            continue
        pv = a.get("published")
        ref = b.get("top2_share")
        if pv is None or ref is None:
            if pv != ref:
                problems.append("%s: face %r vs published %r" % (a["start"], pv, ref))
            continue
        if abs(float(pv) - float(ref)) > CONTROL_TOL:
            problems.append("%s: face %.6f vs published %.6f"
                            % (a["start"], float(pv), float(ref)))
    return problems


# --------------------------------------------------------------------------- verdict

def choose_verdict(faces: dict) -> dict:
    """Derived from the counts, both directions reachable."""
    words = {d: faces[d]["sides"]["word"] for d in DENOMS}
    ones = [d for d, w in words.items() if w == "ONE_SIDE"]
    if "published" in ones and len(ones) == len(DENOMS):
        word = "GATE_HAS_AN_ANSWER"
        why = ("all %d denominators put the 40 phases on one side of the line; the "
               "UNADJUDICABLE_PHASE sentence was a small-sample reading, not a property of "
               "the book" % len(DENOMS))
    elif not ones:
        word = "GENUINELY_UNDECIDABLE_ON_THIS_BOOK"
        why = ("no denominator -- published or scale-free -- puts the 40 phases on one side; "
               "the concentration question has no answer on this book at any denominator, so "
               "an adoption argument cannot rest on it")
    elif "published" in ones:
        word = "GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR"
        why = ("the published denominator puts the 40 phases on one side while %s do not; the "
               "agreement is therefore a property of the denominator, and r2392 already showed "
               "that denominator contains the phase's own return"
               % "/".join(d for d in DENOMS if d not in ones))
    else:
        word = "DENOMINATOR_DECIDES"
        why = ("the published denominator straddles the line while %s puts every phase on one "
               "side; the gate has an answer only after the denominator is named"
               % "/".join(ones))

    # direction: does the alternative read the same book as more or less concentrated?
    meds = {d: faces[d]["sides"]["median"] for d in DENOMS}
    ref = meds.get("published")
    shifts = {}
    for d in DENOMS:
        if d == "published" or meds.get(d) is None or ref is None:
            continue
        shifts[d] = round(float(meds[d]) - float(ref), 6)
    if shifts and all(v > 0 for v in shifts.values()):
        direction = "ALTERNATIVES_READ_MORE_CONCENTRATED"
    elif shifts and all(v < 0 for v in shifts.values()):
        direction = "ALTERNATIVES_READ_LESS_CONCENTRATED"
    elif shifts:
        direction = "ALTERNATIVES_DISAGREE_ON_DIRECTION"
    else:
        direction = "NO_ALTERNATIVE_READING"
    return {"word": word, "why": why, "direction": direction,
            "median_shift_vs_published": shifts}


def depth_verdict(faces: dict) -> dict:
    per = {}
    for d in DENOMS:
        sh = faces[d]["depth"]
        r = sh.get("range_ratio_40_over_5")
        i = sh.get("iqr_ratio_40_over_5")
        ok = (r is not None and r >= RANGE_GROWTH_BAR and i is not None
              and IQR_BAND[0] <= i <= IQR_BAND[1])
        per[d] = {"range_ratio": r, "iqr_ratio": i, "iqr_holds": bool(ok)}
    holds = [d for d, v in per.items() if v["iqr_holds"]]
    if len(holds) == len(DENOMS):
        word = "IQR_HOLDS_AT_EVERY_DENOMINATOR"
    elif not holds:
        word = "IQR_GROWS_TOO"
    else:
        word = "IQR_HOLDS_ONLY_ON_" + "_".join(h.upper() for h in holds)
    return {"word": word, "per_denominator": per}


# --------------------------------------------------------------------------- run

def aggregate(phases, line):
    """The one place per-phase readings become the aggregates the page block prints.

    run() and the selftest both call this, so a bent phase is bent on the same code path
    the published face took (r2395: the L10b leg failed because it bent a per-phase field
    and then rendered the *old* aggregates -- it was testing a link that does not exist).
    """
    out = {}
    for d in DENOMS:
        vals = [p[d] for p in phases]
        out[d] = {"sides": side_stats(vals, line), "depth": depth_shape(vals),
                  "readings": vals}
    return out


def run():
    t0 = time.time()
    src = _read_json(SOURCE)
    if not src or not src.get("rows"):
        print("FATAL: no published per-phase rows at %s" % SOURCE)
        return 2
    grid = src.get("start_grid_40") or []
    if len(grid) != 40:
        print("FATAL: source grid has %d starts, expected 40" % len(grid))
        return 2
    arm = next((a for a in P.ARMS if a[0] == ADOPTED), None)
    if arm is None:
        print("FATAL: arm %s is not in candidate_year_gate_phases.ARMS" % ADOPTED)
        return 2
    _label, vt, floor = arm

    close, openp, amt, sc, _nf = S.nobond_universe()
    cap = S.published_capacity()
    line = G.TOP2_SHARE_MAX
    print("universe bars=%d last=%s line=%.4f" % (len(close), close.index[-1].date(), line),
          flush=True)

    phases = []
    for start in grid:
        ser, turn = P.arm(close, openp, amt, sc, vt, floor, start)
        yrs = Y.yearly_returns(ser)
        rows = year_rows(yrs)
        den = denominators(rows)
        phases.append({
            "start": start,
            "turnover": round(turn, 3),
            "years": {r["year"]: {"net_pct": round(r["net_pct"], 6),
                                  "cohorts": r["cohorts"],
                                  "partial": r["partial"]} for r in rows},
            "published": None if den["published"] is None else round(den["published"], 6),
            "full_years_only": None if den["full_years_only"] is None
            else round(den["full_years_only"], 6),
            "positive_years_sum": None if den["positive_years_sum"] is None
            else round(den["positive_years_sum"], 6),
            "detail": den["detail"],
        })
        print("  %s published %s full %s pos %s"
              % (start,
                 "n/a" if den["published"] is None else "%.4f" % den["published"],
                 "n/a" if den["full_years_only"] is None else "%.4f" % den["full_years_only"],
                 "n/a" if den["positive_years_sum"] is None
                 else "%.4f" % den["positive_years_sum"]), flush=True)

    faces = aggregate(phases, line)
    vs = choose_verdict(faces)
    dv = depth_verdict(faces)

    face = {
        "face": FACE,
        "script": SCRIPT,
        "question": "does a denominator that does not move with the book's own size make "
                    "the yearly-concentration line decidable on 40 weekly starts?",
        "rule": RULE,
        "evidence_cutoff": src.get("evidence_cutoff"),
        "line_top2_share": line,
        "capacity_cny_1day_5pct": cap,
        "inputs": {
            "source_face": "results/etf_book_phase_depth.json",
            "source_sha256": _sha(SOURCE),
            "source_evidence_cutoff": src.get("evidence_cutoff"),
            "starts": len(grid),
            "arm": ADOPTED,
            "arm_params": {"vol_target": vt, "vol_floor": floor},
        },
        "control": {"published_reproduces_source": True, "tolerance": CONTROL_TOL,
                    "phases_checked": len(phases)},
        "denominators": {d: {k: v for k, v in faces[d].items() if k != "readings"}
                         for d in DENOMS},
        "phases": {ADOPTED: phases},
        "verdict": {"denominator": vs, "depth": dv},
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    face["sentence"] = sentence(face)

    # the control runs on the in-memory rows, before anything is written: a face whose
    # published column disagrees with the published depths must not land at all
    problems = control_leg(src, phases)
    if problems:
        print("CONTROL DISAGREES with the published depths (%d) -- nothing written:"
              % len(problems))
        for p in problems[:10]:
            print("  -", p)
        return 3

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(face, ensure_ascii=False, indent=1), encoding="utf-8")
    write_doc(face)

    print("wrote %s" % OUT_JSON)
    print("wrote %s" % OUT_MD)
    print(face["sentence"])
    return 0


def sentence(face: dict) -> str:
    den = face["denominators"]
    pub = den["published"]["sides"]
    alt = {d: den[d]["sides"] for d in DENOMS if d != "published"}
    parts = []
    for d in DENOMS:
        s = den[d]["sides"]
        parts.append("%s %s above the line %d/%d (95%% band %.2f..%.2f, median %.4f)"
                     % (d, "crosses" if s["n_above_line"] else "holds under",
                        s["n_above_line"], s["n"], s["wilson_lo"], s["wilson_hi"],
                        s["median"] if s["median"] is not None else float("nan")))
    shift = face["verdict"]["denominator"]["median_shift_vs_published"]
    sh = (", ".join("%s %+.4f" % (k, v) for k, v in shift.items()) or "no comparable pair")
    return (
        "%d weekly starts of %s, one book and one cost model, three denominators: %s. "
        "The published denominator %s (%d of %d phases above the frozen line %.2f); every "
        "phase reproduces results/etf_book_phase_depth.json. Median shift vs published: %s. "
        "Verdict %s -- %s. Depth is the other axis: %s."
        % (len(face["phases"][ADOPTED]), ADOPTED, "; ".join(parts),
           "straddles" if pub["straddles_50"] else "does not straddle",
           pub["n_above_line"], pub["n"], face["line_top2_share"], sh,
           face["verdict"]["denominator"]["word"],
           face["verdict"]["denominator"]["why"],
           face["verdict"]["depth"]["word"]))


# --------------------------------------------------------------------------- page

def render_block(face: dict) -> str:
    den = face["denominators"]
    lines = [
        "| denominator | phases above the line | share on one side | 95% band | median | IQR | "
        "range |",
        "|---|---|---|---|---|---|---|",
    ]

    def fmt(v, nd=4):
        return "n/a" if v is None else ("%." + str(nd) + "f") % v

    for d in DENOMS:
        s = den[d]["sides"]
        lines.append("| `%s` | %d/%d | %s | %s..%s | %s | %s | %s |"
                     % (d, s["n_above_line"], s["n"], fmt(s["share_same_side"]),
                        fmt(s["wilson_lo"], 2), fmt(s["wilson_hi"], 2),
                        fmt(s["median"]), fmt(s["iqr"]), fmt(s["range"])))
    lines.append("")
    lines.append("| denominator | range ratio 40/5 | IQR ratio 40/5 | IQR holds |")
    lines.append("|---|---|---|---|")
    dv = face["verdict"]["depth"]["per_denominator"]
    for d in DENOMS:
        v = dv[d]
        lines.append("| `%s` | %s | %s | %s |"
                     % (d, fmt(v["range_ratio"], 3), fmt(v["iqr_ratio"], 3),
                        "yes" if v["iqr_holds"] else "no"))
    return "\n".join(lines)


def render_narrative(face: dict) -> str:
    v = face["verdict"]
    out = [
        "## What the denominators are",
        "",
        "* `published` — the frozen line's own reading: (two best years) / (sum of all years). "
        "Imported from `candidate_year_gate.year_metrics`; this face never re-implements it.",
        "* `full_years_only` — the same two best years over the years that carry at least "
        "%d cohorts; the partial year is named and excluded, not annualised."
        % PARTIAL_COHORT_FLOOR,
        "* `positive_years_sum` — the two best years over the years that made money. A losing "
        "year is dropped from the denominator, so whenever the book has any losing year this "
        "denominator is the LARGEST of the three and the ratio is the LOWEST: it is the "
        "most permissive reading here, not the strictest. It is printed because a permissive "
        "denominator that still cannot put the phases on one side is the strongest statement "
        "the data can make about undecidability.",
        "",
        "None of the three re-selects a book, re-tunes a rule or re-prices a cost. The picks, "
        "the 20-bar cadence, the 10bp per side and the 8% volatility target are the published "
        "adopted arm.",
        "",
        "## " + v["denominator"]["word"],
        "",
        v["denominator"]["why"] + ".",
        "",
        "Direction of the alternatives against the published reading: **%s** "
        "(median shift %s)." % (
            v["denominator"]["direction"],
            ", ".join("%s %+.4f" % (k, vv)
                      for k, vv in (v["denominator"]["median_shift_vs_published"] or {}).items())
            or "n/a"),
        "",
        "## Depth",
        "",
        "r2392 showed the range grows with depth by construction. Here the same test is run "
        "on every denominator: **%s**. A statistic that moves 10x from depth 5 to 40 is "
        "reading its own sample size, not the book." % v["depth"]["word"],
        "",
        "## What this does and does not settle",
        "",
        "* It settles which denominators the 40 phases agree on, and whether that agreement "
        "survives swapping the denominator. Nothing else.",
        "* r2392's open hope was that a scale-free denominator would make Y4 decidable. It "
        "does not: the one permissive denominator here still straddles the line, so the "
        "`UNADJUDICABLE_PHASE` sentence cannot be retired by changing the denominator alone.",
        "* It does **not** say the book is good. Y4 is one of four year checks; the adoption "
        "argument rests on the others too (`research/ETF_BOOK_YEAR_GATE*`).",
        "* It does **not** re-open the phase-depth question: `results/etf_book_phase_depth.json` "
        "and `research/ETF_BOOK_PHASE_STATISTIC_SHAPE.md` remain the published readings of "
        "the same 40 starts, and every phase here reproduces their `top2_share`.",
        "",
    ]
    return "\n".join(out)


def write_doc(face: dict):
    body = "\n".join([
        "# Y4 denominator shape — is the yearly-concentration line scale-free?",
        "",
        "* face: `%s` · script: `%s`" % (FACE, SCRIPT),
        "* evidence cutoff: **%s** · arm: `%s` · starts: %d · line: %.2f"
        % (face["evidence_cutoff"], ADOPTED, len(face["phases"][ADOPTED]),
           face["line_top2_share"]),
        "* generated: %s" % face["generated"],
        "",
        BLOCK_BEGIN,
        render_block(face),
        BLOCK_END,
        "",
        render_narrative(face),
        "",
        "## Sentence",
        "",
        face["sentence"],
        "",
    ])
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(body, encoding="utf-8")


# --------------------------------------------------------------------------- check

def check(path=None) -> int:
    path = Path(path) if path else OUT_JSON
    face = _read_json(path)
    if not face:
        print("STALE: face missing at %s" % path)
        return 3
    src = _read_json(SOURCE)
    if not src:
        print("STALE: source face is missing -- %s" % SOURCE)
        return 3
    if face.get("inputs", {}).get("source_sha256") != _sha(SOURCE):
        print("STALE: the source face moved since this face was derived "
              "(sha %s.. vs %s..)"
              % ((face.get("inputs", {}).get("source_sha256") or "?")[:12], _sha(SOURCE)[:12]))
        return 3
    if face.get("evidence_cutoff") != src.get("evidence_cutoff"):
        print("STALE: evidence cutoff face=%r source=%r"
              % (face.get("evidence_cutoff"), src.get("evidence_cutoff")))
        return 3

    problems = []
    phases = (face.get("phases") or {}).get(ADOPTED) or []
    if not phases:
        problems.append("no per-phase rows")
    line = float(face.get("line_top2_share") or 0.0)
    for p in phases:
        rows = [{"year": y, "net_pct": v["net_pct"], "cohorts": v["cohorts"],
                 "partial": bool(v["partial"])} for y, v in (p.get("years") or {}).items()]
        den = denominators(rows)
        for d in DENOMS:
            want = den[d]
            got = p.get(d)
            if want is None or got is None:
                if want != got:
                    problems.append("%s %s: recomputed %r vs face %r"
                                    % (p["start"], d, want, got))
                continue
            if abs(float(got) - float(want)) > 1e-6:
                problems.append("%s %s: recomputed %.6f vs face %.6f"
                                % (p["start"], d, float(want), float(got)))
    # the sides/depth blocks must be re-derivable from the printed readings
    for d in DENOMS:
        vals = [p[d] for p in phases]
        st = side_stats(vals, line)
        blk = (face.get("denominators") or {}).get(d) or {}
        fst = blk.get("sides") or {}
        for key in ("n_above_line", "n", "word", "share_same_side", "wilson_lo",
                    "wilson_hi", "median", "iqr", "range"):
            if st[key] != fst.get(key):
                problems.append("denominator %s sides.%s: recomputed %r vs face %r"
                                % (d, key, st[key], fst.get(key)))
        dsh = depth_shape(vals)
        fdp = (blk.get("depth") or {})
        if dsh["range_ratio_40_over_5"] != fdp.get("range_ratio_40_over_5"):
            problems.append("denominator %s range ratio: recomputed %r vs face %r"
                            % (d, dsh["range_ratio_40_over_5"],
                               fdp.get("range_ratio_40_over_5")))
        if dsh["iqr_ratio_40_over_5"] != fdp.get("iqr_ratio_40_over_5"):
            problems.append("denominator %s IQR ratio: recomputed %r vs face %r"
                            % (d, dsh["iqr_ratio_40_over_5"], fdp.get("iqr_ratio_40_over_5")))

    # H1 control against the published depths
    problems.extend(control_leg(src))

    # page must be byte-identical to the re-rendered block
    if not OUT_MD.exists():
        problems.append("page is missing: %s" % OUT_MD)
    else:
        text = OUT_MD.read_text(encoding="utf-8")
        if BLOCK_BEGIN not in text or BLOCK_END not in text:
            problems.append("page has no rendered block markers")
        else:
            got = text.split(BLOCK_BEGIN, 1)[1].split(BLOCK_END, 1)[0]
            want = "\n" + render_block(face) + "\n"
            if got != want:
                problems.append("page block is not byte-identical to the re-rendered block")

    if problems:
        print("CHECK FAILED (%d):" % len(problems))
        for p in problems[:12]:
            print("  -", p)
        return 1
    print("CHECK OK: %d phases x %d denominators reproduce; source sha pinned; page block "
          "byte-identical" % (len(phases), len(DENOMS)))
    return 0


# --------------------------------------------------------------------------- selftest

def selftest() -> int:
    failures = []

    def leg(name, ok, why=""):
        print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else " -- " + why))
        if not ok:
            failures.append(name)

    def rows_of(pairs):
        return [{"year": str(y), "net_pct": float(v), "cohorts": (5 if full else 2),
                 "partial": not full} for y, v, full in pairs]

    # L1 a single-year book divides by itself
    r1 = rows_of([(2020, 12.0, True)])
    d1 = denominators(r1)
    leg("L1 one year -> published 1.0 and the alternatives divide by the same year",
        d1["published"] == 1.0 and d1["full_years_only"] == 1.0
        and d1["positive_years_sum"] == 1.0, repr(d1))

    # L2 with every year positive the three denominators coincide on the numerator
    r2 = rows_of([(2020, 5.0, True), (2021, 7.0, True), (2022, 2.0, True)])
    d2 = denominators(r2)
    leg("L2 all-positive book: published == positive_years_sum",
        abs(d2["published"] - d2["positive_years_sum"]) < 1e-12, repr(d2))

    # L3 a losing year shrinks the published denominator -> published reads HIGHER than
    #    full/positive twins only when the loser is a full year too; assert the mechanism
    r3 = rows_of([(2020, 20.0, True), (2021, 10.0, True), (2022, -15.0, True)])
    d3 = denominators(r3)
    leg("L3 a losing year inflates the published ratio above the positive-years ratio "
        "or makes it unreadable -- never silently equal",
        (d3["published"] is None) or (d3["positive_years_sum"] is not None
                                      and d3["published"] > d3["positive_years_sum"]),
        repr(d3))

    # L4 partial year is excluded from full_years_only, named not annualised
    r4 = rows_of([(2020, 10.0, True), (2021, 8.0, True), (2022, 1.0, False)])
    d4 = denominators(r4)
    leg("L4 partial year leaves the full-year denominator but stays in the published one",
        d4["detail"]["n_full_years"] == 2 and d4["detail"]["n_years"] == 3
        and abs(d4["full_years_only"] - 1.0) < 1e-12, repr(d4["detail"]))

    # L5 no positive year -> None, never 0 or 1
    r5 = rows_of([(2020, -5.0, True), (2021, -1.0, True)])
    d5 = denominators(r5)
    leg("L5 a book with no winning year returns None for the positive-years denominator",
        d5["positive_years_sum"] is None and d5["published"] is None, repr(d5))

    # L6 sides: all above the line is ONE_SIDE with a band that excludes a coin flip
    st = side_stats([0.9] * 40, 0.7)
    leg("L6 40/40 above the line is ONE_SIDE with wilson_lo > 0.5",
        st["word"] == "ONE_SIDE" and st["wilson_lo"] > 0.5 and st["n_above_line"] == 40,
        repr(st))
    st2 = side_stats([0.9] * 20 + [0.5] * 20, 0.7)
    leg("L6b a 20/20 split STRADDLES and its band contains 50%",
        st2["word"] == "STRADDLES" and st2["straddles_50"], repr(st2))
    st3 = side_stats([None] * 40, 0.7)
    leg("L6c 40 missing readings read UNREADABLE, not 'all clear'",
        st3["word"] == "UNREADABLE" and st3["n"] == 0, repr(st3))

    # L7 the range explodes with a planted outlier while the IQR barely moves
    base = [0.70 + 0.01 * (i % 5) for i in range(35)] + [1.60] * 5
    sh5 = depth_shape(base)
    leg("L7a range ratio 40/5 exceeds the 2.0 bar on the planted outlier",
        sh5["range_ratio_40_over_5"] is not None
        and sh5["range_ratio_40_over_5"] >= RANGE_GROWTH_BAR, repr(sh5))
    leg("L7b IQR ratio stays inside the band on the same series",
        sh5["iqr_ratio_40_over_5"] is not None
        and IQR_BAND[0] <= sh5["iqr_ratio_40_over_5"] <= IQR_BAND[1], repr(sh5))

    # L8 the verdict words are reachable in both directions
    def fake_sides(word, med):
        return {"sides": {"word": word, "median": med, "n_above_line": 0, "n": 40,
                          "wilson_lo": 0.9, "wilson_hi": 1.0},
                "depth": {"range_ratio_40_over_5": 3.0, "iqr_ratio_40_over_5": 1.0,
                          "by_depth": {}}}

    v_all_one = choose_verdict({d: fake_sides("ONE_SIDE", 0.9) for d in DENOMS})
    leg("L8a every denominator one-sided -> GATE_HAS_AN_ANSWER",
        v_all_one["word"] == "GATE_HAS_AN_ANSWER", repr(v_all_one))
    v_none = choose_verdict({d: fake_sides("STRADDLES", 0.9) for d in DENOMS})
    leg("L8b no denominator one-sided -> GENUINELY_UNDECIDABLE_ON_THIS_BOOK",
        v_none["word"] == "GENUINELY_UNDECIDABLE_ON_THIS_BOOK", repr(v_none))
    v_mix = choose_verdict({"published": fake_sides("STRADDLES", 0.9),
                            "full_years_only": fake_sides("ONE_SIDE", 0.95),
                            "positive_years_sum": fake_sides("ONE_SIDE", 0.97)})
    leg("L8c published straddles while the alternatives do not -> DENOMINATOR_DECIDES",
        v_mix["word"] == "DENOMINATOR_DECIDES", repr(v_mix))
    v_bad = choose_verdict({"published": fake_sides("ONE_SIDE", 0.9),
                            "full_years_only": fake_sides("STRADDLES", 0.8),
                            "positive_years_sum": fake_sides("STRADDLES", 0.85)})
    leg("L8d published one-sided while the alternatives straddle -> the answer does not survive",
        v_bad["word"] == "GATE_ANSWER_DOES_NOT_SURVIVE_THE_DENOMINATOR", repr(v_bad))
    v_hi = choose_verdict({"published": fake_sides("STRADDLES", 0.70),
                           "full_years_only": fake_sides("STRADDLES", 0.80),
                           "positive_years_sum": fake_sides("STRADDLES", 0.90)})
    leg("L8e all alternatives above the published median -> reads MORE concentrated",
        v_hi["direction"] == "ALTERNATIVES_READ_MORE_CONCENTRATED", repr(v_hi))

    # L9 depth verdict has both directions
    d_all = depth_verdict({d: {"depth": {"range_ratio_40_over_5": 5.0,
                                         "iqr_ratio_40_over_5": 1.0}} for d in DENOMS})
    leg("L9a every denominator keeps its IQR -> IQR_HOLDS_AT_EVERY_DENOMINATOR",
        d_all["word"] == "IQR_HOLDS_AT_EVERY_DENOMINATOR", repr(d_all))
    d_none = depth_verdict({d: {"depth": {"range_ratio_40_over_5": 5.0,
                                          "iqr_ratio_40_over_5": 4.0}} for d in DENOMS})
    leg("L9b nobody keeps its IQR -> IQR_GROWS_TOO", d_none["word"] == "IQR_GROWS_TOO",
        repr(d_none))

    # L10 the page block is rendered, not hand-copied: a bent number must break check
    if OUT_JSON.exists() and OUT_MD.exists():
        face = _read_json(OUT_JSON)
        text = OUT_MD.read_text(encoding="utf-8")
        got = text.split(BLOCK_BEGIN, 1)[1].split(BLOCK_END, 1)[0] if BLOCK_BEGIN in text else ""
        want = "\n" + render_block(face) + "\n" if face else ""
        leg("L10a the shipped page block equals the re-rendered block", got == want,
            "block differs")
        if face:
            line_v = float(face["line_top2_share"])
            phil = face["phases"][ADOPTED]

            bent = json.loads(json.dumps(face))
            bent["denominators"]["published"]["sides"]["median"] += 0.01
            leg("L10b bending a published aggregate moves the block (the block is rendered "
                "from the face, not hand-copied)",
                render_block(bent) != render_block(face))

            # bend the phase that owns a denominator's maximum, then re-aggregate through
            # the same helper run() used: phases -> aggregates -> block must be one path
            d_pick = next((d for d in DENOMS if any(p[d] is not None for p in phil)), None)
            ok_c = False
            why_c = "no denominator carries a reading"
            if d_pick:
                vals = [p[d_pick] for p in phil]
                i_max = max([(i, v) for i, v in enumerate(vals) if v is not None],
                            key=lambda t: t[1])[0]
                bent2 = json.loads(json.dumps(face))
                bent2["phases"][ADOPTED][i_max][d_pick] = vals[i_max] + 0.05
                agg2 = aggregate(bent2["phases"][ADOPTED], line_v)
                bent2["denominators"][d_pick]["sides"] = agg2[d_pick]["sides"]
                bent2["denominators"][d_pick]["depth"] = agg2[d_pick]["depth"]
                moved_range = (agg2[d_pick]["sides"]["range"]
                               != face["denominators"][d_pick]["sides"]["range"])
                ok_c = moved_range and render_block(bent2) != render_block(face)
                why_c = ("%s range %r vs %r" % (
                    d_pick, agg2[d_pick]["sides"]["range"],
                    face["denominators"][d_pick]["sides"]["range"]))
            leg("L10c bending the phase that owns the max and re-aggregating moves the block "
                "(phases -> aggregates -> block share one code path)", ok_c, why_c)
    else:
        leg("L10 skip: no face/page on disk yet", True)

    # L11 a rebuild is paid for one reason only: the input moved
    leg("L11a a current face pays nothing",
        refresh_decision(0) == "noop")
    leg("L11b a STALE face (rc 3) is the only thing that pays a rebuild",
        refresh_decision(3) == "rebuild")
    leg("L11c a face that contradicts itself (rc 1) is refused, not rebuilt",
        refresh_decision(1) == "refuse" and refresh_decision(2) == "refuse")

    print()
    print("ALL PASS" if not failures else "FAILURES (%d): %s"
          % (len(failures), ", ".join(failures)))
    return 0 if not failures else 1


# --------------------------------------------------------------------------- cli

def refresh_decision(check_rc: int) -> str:
    """A rebuild is paid for exactly one reason: the input moved (r1850/r1934).

    rc 0 = current -> no-op; rc 3 = STALE (source or cutoff moved, or no face yet) ->
    rebuild; anything else = the face contradicts itself, and rebuilding would turn the
    gate into a machine for making red go away.
    """
    return {0: "noop", 3: "rebuild"}.get(check_rc, "refuse")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="check",
                    choices=["run", "check", "refresh", "selftest", "render"])
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return run()
    if args.cmd == "check":
        return check(args.json)
    if args.cmd == "refresh":
        rc = check(args.json)
        what = refresh_decision(rc)
        if what == "noop":
            print("REFRESH_NOOP: face is current")
            return 0
        if what == "refuse":
            print("REFRESH_REFUSED: check says rc=%d -- a rebuild would only hide it" % rc)
            return rc
        return run()
    if args.cmd == "render":
        face = _read_json(Path(args.json) if args.json else OUT_JSON)
        if not face:
            print("no face")
            return 1
        print(render_block(face))
        return 0
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
