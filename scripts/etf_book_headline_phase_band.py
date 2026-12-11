"""Is the published headline one decision grid's draw, and how wide is the band?

The bond-free book's published numbers (``results/etf_nobond_vt.json``) are one run from
one decision grid: every rebalance is stepped from the first trade date on/after
2020-01-01. r2786 measured the *paired difference* of a vol-window candidate against the
shipped cell on all 20 phase offsets and found the offset spread is 1.76x one series' own
90% band. That answers "is the candidate robust to where the grid starts"; it does not
answer what a reader of the headline actually faces: **the same book, started one bar
later, posts a different CAGR/Sharpe/drawdown** -- the partner of r2715's "delivery arm vs
width arm" and r2688's "calibrating on a window".

This face prices the headline, not the candidate. For each shipped arm it walks the start
inside one 20-bar rebalance cycle (2020-01-02 + offset 0..19) and records what the reader
would have printed had the grid begun at that offset:

  R0  reproduction: offset 0 re-derived through the published engine must match
      ``results/etf_nobond_vt.json`` (cagr / sharpe / maxdd, abs tolerance 5e-4) --
      a face that does not reproduce its own source refuses to publish a verdict;
  R1  per-offset rows: cagr / sharpe / maxdd / vol / worst_year / neg_years / years;
  R2  the distribution of each column (min / p25 / median / p75 / max / spread) and the
      published point's rank inside it (share of offsets strictly below the published
      reading);
  R3  the price of the phase: how much of the published 20M-scale yearly figure the band
      width is worth (spread_pp x published capacity), printed for the adopted arm.

Frozen verdict rules (written before the first run, on the adopted arm's CAGR rank):

  HEADLINE_IS_A_LUCKY_DRAW     published CAGR rank > 0.75 -- the printed number sits in
                               the top quarter of the cycle; a reader quoting it is
                               quoting a good draw
  HEADLINE_IS_AN_UNLUCKY_DRAW  rank < 0.25 -- the printed number sits in the bottom
                               quarter
  HEADLINE_IS_MID_BAND         rank in [0.25, 0.75] -- the printed number is typical of
                               where the grid could have started

  Flags (independent of the state):
  BAND_WIDER_THAN_ONE_PP       CAGR spread (max - min) > 1.0pp
  SIGN_STABLE_EVERYWHERE       every offset's CAGR > 0
  A_NEGATIVE_YEAR_APPEARS      at least one offset would have printed a negative year
                               (the published point prints neg_years = 0)
  SHARPE_SPREAD_OVER_0_20      Sharpe spread > 0.20

This face changes no config, adds no gate, and does not relax any rule. It measures what
the headline is measuring.

Usage:
    python scripts/etf_book_headline_phase_band.py run
    python scripts/etf_book_headline_phase_band.py check
    python scripts/etf_book_headline_phase_band.py --selftest
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np

OUT_JSON = os.path.join(ROOT, "results", "etf_book_headline_phase_band.json")
OUT_MD = os.path.join(ROOT, "research", "ETF_BOOK_HEADLINE_PHASE_BAND.md")
SRC_JSON = os.path.join(ROOT, "results", "etf_nobond_vt.json")

CMDS = {"run", "check", "selftest"}

ANCHOR = "2020-01-01"
CYCLE = 20                     # the book's own rebalance step
ARMS = (("nobond_vt08", 0.08), ("nobond_base", None))
REPRO_TOL = 5e-4               # absolute, cagr/sharpe/maxdd
BAND_WIDE_PP = 1.0
SHARPE_WIDE = 0.20
RANK_LUCK = 0.75
RANK_UNLUCK = 0.25

RULE = {
    "starts_generator": "first %d trade dates on/after %s (one full rebalance cycle of offsets)"
                        % (CYCLE, ANCHOR),
    "arms": [a for a, _vt in ARMS],
    "reproduction": "offset-0 cagr/sharpe/maxdd must equal results/etf_nobond_vt.json "
                    "within abs %g before any verdict is published" % REPRO_TOL,
    "rank": "share of offsets whose reading is strictly below the published point",
    "words": {
        "HEADLINE_IS_A_LUCKY_DRAW": "adopted-arm CAGR rank > %.2f" % RANK_LUCK,
        "HEADLINE_IS_AN_UNLUCKY_DRAW": "adopted-arm CAGR rank < %.2f" % RANK_UNLUCK,
        "HEADLINE_IS_MID_BAND": "adopted-arm CAGR rank in [%.2f, %.2f]"
                                % (RANK_UNLUCK, RANK_LUCK),
    },
    "flags": {
        "BAND_WIDER_THAN_ONE_PP": "cagr spread > %.1fpp" % BAND_WIDE_PP,
        "SIGN_STABLE_EVERYWHERE": "every offset cagr > 0",
        "A_NEGATIVE_YEAR_APPEARS": "any offset neg_years > 0",
        "SHARPE_SPREAD_OVER_0_20": "sharpe spread > %.2f" % SHARPE_WIDE,
    },
    "not_a_retry": "offset 0 is the published point; the other 19 are the same book "
                   "started one bar later each. Nothing is re-picked, no gate moves.",
}


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def rank_share(values, point):
    """Share of `values` strictly below `point` (0 when the list is empty)."""
    vals = [v for v in values if v is not None]
    if not vals or point is None:
        return None
    return round(sum(1 for v in vals if v < point) / len(vals), 6)


def dist(values):
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return None
    a = np.array(vals)
    return {
        "n": len(vals),
        "min": round(float(a.min()), 6),
        "p25": round(float(np.percentile(a, 25)), 6),
        "median": round(float(np.median(a)), 6),
        "p75": round(float(np.percentile(a, 75)), 6),
        "max": round(float(a.max()), 6),
        "spread": round(float(a.max() - a.min()), 6),
    }


def verdict_word(rank):
    if rank is None:
        return "UNADJUDICABLE_RANK"
    if rank > RANK_LUCK:
        return "HEADLINE_IS_A_LUCKY_DRAW"
    if rank < RANK_UNLUCK:
        return "HEADLINE_IS_AN_UNLUCKY_DRAW"
    return "HEADLINE_IS_MID_BAND"


def flags_for(rows, dists):
    cagr_d = dists["cagr"]
    sharpe_d = dists["sharpe"]
    return {
        "BAND_WIDER_THAN_ONE_PP": bool(cagr_d and cagr_d["spread"] * 100.0 > BAND_WIDE_PP),
        "SIGN_STABLE_EVERYWHERE": all((r.get("cagr") or 0.0) > 0 for r in rows),
        "A_NEGATIVE_YEAR_APPEARS": any((r.get("neg_years") or 0) > 0 for r in rows),
        "SHARPE_SPREAD_OVER_0_20": bool(sharpe_d and sharpe_d["spread"] > SHARPE_WIDE),
    }


def summarize_arm(rows, published):
    """rows: [offset rows] -> {dists, rank, word, flags, published_rank_columns}."""
    dists = {k: dist([r.get(k) for r in rows])
             for k in ("cagr", "sharpe", "maxdd", "vol", "worst_year", "years")}
    rank_cagr = rank_share([r.get("cagr") for r in rows], published.get("cagr"))
    rank_sharpe = rank_share([r.get("sharpe") for r in rows], published.get("sharpe"))
    rank_mdd = rank_share([r.get("maxdd") for r in rows], published.get("maxdd"))
    return {
        "dists": dists,
        "published_rank": {"cagr": rank_cagr, "sharpe": rank_sharpe, "maxdd": rank_mdd},
        "word": verdict_word(rank_cagr),
        "flags": flags_for(rows, dists),
    }


def rederive_from_rows(rows, published):
    """check() re-derives every word/flag/rank from the published rows only."""
    return summarize_arm(rows, published)


def _capacity():
    try:
        import etf_book_scale_floor as S
        cap = S.published_capacity()
        return float(cap) if cap else None
    except Exception:
        return None


def run():
    t0 = time.time()
    import pandas as pd
    import etf_book_scale_floor as S
    import etf_robust_pf as R
    import etf_equity_alpha as A

    src = _read_json(SRC_JSON)
    if not src:
        print("FATAL: source face missing:", SRC_JSON, file=sys.stderr)
        return 3
    published_by_arm = {r["label"]: r for r in src.get("runs", [])}

    print("loading panel ...", flush=True)
    close, openp, amt, sc, n_flip = S.nobond_universe()
    idx = [d for d in openp.index if d >= pd.Timestamp(ANCHOR)]
    starts = [idx[k].date().isoformat() for k in range(CYCLE)]
    print("panel", close.shape, "flips", n_flip, "starts", starts[0], "..", starts[-1],
          flush=True)

    cap = _capacity()
    arms_out = []
    repro_fail = []
    for label, vt in ARMS:
        pub = published_by_arm.get(label)
        if not pub:
            print("FATAL: arm %s missing from source face" % label, file=sys.stderr)
            return 3
        rows = []
        for k, start in enumerate(starts):
            ser, turn = R.open_to_open_equity(close, openp, amt, sc, CYCLE, 5, 0.0010,
                                              vol_target=vt, start=start)
            st = A.stats2(ser, "%s_off%02d" % (label, k))
            row = {
                "offset": k,
                "start": start,
                "cagr": round(float(st.get("cagr")), 6),
                "sharpe": None if st.get("sharpe") is None else round(float(st["sharpe"]), 6),
                "maxdd": round(float(st.get("maxdd")), 6),
                "vol": round(float(st.get("vol")), 6),
                "worst_year": None if st.get("worst_year") is None else round(float(st["worst_year"]), 6),
                "neg_years": int(st.get("neg_years") or 0),
                "years": round(float(st.get("years")), 4),
                "n_bars": int(len(ser)),
                "turnover": round(float(turn), 4),
            }
            rows.append(row)
            print("  %-22s off %02d %s cagr %.4f sharpe %s maxdd %.4f"
                  % (label, k, start, row["cagr"],
                     "n/a" if row["sharpe"] is None else "%.3f" % row["sharpe"],
                     row["maxdd"]), flush=True)

        # R0: reproduction at offset 0 against the published face
        o0 = rows[0]
        diffs = {k: (None if o0.get(k) is None or pub.get(k) is None
                     else round(abs(float(o0[k]) - float(pub[k])), 8))
                 for k in ("cagr", "sharpe", "maxdd")}
        ok = all(v is not None and v <= REPRO_TOL for v in diffs.values())
        if not ok:
            repro_fail.append({"arm": label, "diffs": diffs, "tolerance": REPRO_TOL})
            print("  REPRO FAIL", label, diffs, flush=True)
        summary = summarize_arm(rows, pub)
        arms_out.append({
            "arm": label,
            "vol_target": vt,
            "published": {k: pub.get(k) for k in ("cagr", "sharpe", "maxdd", "vol",
                                                  "worst_year", "neg_years", "years")},
            "reproduction": {"diffs": diffs, "tolerance": REPRO_TOL, "ok": ok},
            "rows": rows,
            **summary,
        })

    if repro_fail:
        face = {"evidence_cutoff": src.get("evidence_cutoff"),
                "state": "REPRODUCTION_FAILED", "arms": arms_out,
                "repro_fail": repro_fail, "rule": RULE,
                "generated": time.strftime("%Y-%m-%dT%H:%M:%S")}
        _write(face)
        print("FATAL: reproduction failed; face written with no verdict", file=sys.stderr)
        return 3

    adopted = [a for a in arms_out if a["arm"] == "nobond_vt08"][0]
    spread = adopted["dists"]["cagr"]["spread"]
    yearly_price = None
    if cap and spread is not None:
        yearly_price = round(spread * cap, 2)
    face = {
        "evidence_cutoff": src.get("evidence_cutoff"),
        "state": adopted["word"],
        "words": {a["arm"]: a["word"] for a in arms_out},
        "flags": {a["arm"]: a["flags"] for a in arms_out},
        "arms": arms_out,
        "price_of_the_phase": {
            "cagr_spread_pp": round(spread * 100.0, 4) if spread is not None else None,
            "published_capacity_cny": cap,
            "yearly_cny_at_capacity": yearly_price,
            "note": "spread_pp x published capacity: what one grid offset is worth per year "
                    "at the scale the book is sized for; printed, not judged",
        },
        "rule": RULE,
        "elapsed_sec": round(time.time() - t0, 1),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _write(face)
    print("state", face["state"], "spread_pp", face["price_of_the_phase"]["cagr_spread_pp"],
          "elapsed", face["elapsed_sec"], flush=True)
    return 0


def _write(face):
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    _render_md(face)


def _render_md(face):
    lines = []
    lines.append("# ETF book -- is the published headline one grid's draw?\n")
    lines.append("Generated by `scripts/etf_book_headline_phase_band.py` "
                 "(read `check` for the recomputation).\n")
    lines.append("**evidence_cutoff**: %s  |  **state**: %s\n"
                 % (face.get("evidence_cutoff"), face.get("state")))
    lines.append("## What this asks\n")
    lines.append("The bond-free book's headline is one run from one decision grid "
                 "(every rebalance stepped from %s). Start the same book one bar "
                 "later, nineteen times, inside one %d-bar cycle: what would a reader "
                 "have printed, and does the published number sit where the grid "
                 "could have landed?\n" % (ANCHOR, CYCLE))
    lines.append("## Rule (frozen before the first run)\n")
    lines.append("```json")
    lines.append(json.dumps(RULE, ensure_ascii=False, indent=1))
    lines.append("```\n")
    if face.get("state") == "REPRODUCTION_FAILED":
        lines.append("## Reproduction failed -- no verdict published\n")
        lines.append("```json")
        lines.append(json.dumps(face.get("repro_fail"), ensure_ascii=False, indent=1))
        lines.append("```\n")
        with open(OUT_MD, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        return
    lines.append("## Readings\n")
    lines.append("| arm | word | cagr p25-median-p75 | cagr spread | rank(pub cagr) | sharpe spread |")
    lines.append("|---|---|---|---|---|---|")
    for a in face["arms"]:
        d = a["dists"]
        c, s = d["cagr"], d["sharpe"]
        fmt = lambda x, k=100.0: "n/a" if x is None else "%.2f%%" % (x * k)
        lines.append("| %s | %s | %s / %s / %s | %s | %s | %s |"
                     % (a["arm"], a["word"], fmt(c["p25"]), fmt(c["median"]), fmt(c["p75"]),
                        fmt(c["spread"]), "n/a" if a["published_rank"]["cagr"] is None
                        else "%.2f" % a["published_rank"]["cagr"],
                        "n/a" if s is None else "%.3f" % s["spread"]))
    lines.append("")
    for a in face["arms"]:
        lines.append("### %s\n" % a["arm"])
        lines.append("| offset | start | cagr | sharpe | maxdd | worst_year | neg_years |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in a["rows"]:
            lines.append("| %d | %s | %.2f%% | %s | %.2f%% | %s | %d |"
                         % (r["offset"], r["start"], r["cagr"] * 100.0,
                            "n/a" if r["sharpe"] is None else "%.3f" % r["sharpe"],
                            r["maxdd"] * 100.0,
                            "n/a" if r["worst_year"] is None else "%.2f%%" % (r["worst_year"] * 100.0),
                            r["neg_years"]))
        lines.append("")
        fl = a["flags"]
        lines.append("Flags: " + ", ".join("%s=%s" % (k, v) for k, v in fl.items()) + "\n")
    pp = face["price_of_the_phase"]
    lines.append("## Price of the phase\n")
    lines.append("CAGR spread %.2fpp; at the book's published capacity %s CNY that is "
                 "%s CNY per year of grid placement (printed, not judged).\n"
                 % (pp["cagr_spread_pp"] or 0.0,
                    "n/a" if pp["published_capacity_cny"] is None
                    else "{:,.0f}".format(pp["published_capacity_cny"]),
                    "n/a" if pp["yearly_cny_at_capacity"] is None
                    else "{:,.0f}".format(pp["yearly_cny_at_capacity"])))
    lines.append("## How to read the band\n")
    lines.append("The verdict is frozen on the adopted arm's CAGR rank; the other columns "
                 "are printed so the reader can see where the published point sits. The "
                 "rank column is the share of offsets strictly below the published "
                 "reading, so a high rank on worst_year or maxdd means the published draw "
                 "was *shallower* than most starts -- read the direction of each column, "
                 "not the rank alone.")
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def check():
    face = _read_json(OUT_JSON)
    if not face:
        print("CHECK FAILED: face missing", file=sys.stderr)
        return 1
    problems = []
    if face.get("state") == "REPRODUCTION_FAILED":
        print("CHECK OK (reproduction-failed face; no verdict to re-derive)")
        return 0
    for a in face.get("arms", []):
        pub = a.get("published") or {}
        redo = rederive_from_rows(a["rows"], pub)
        if redo["word"] != a.get("word"):
            problems.append("%s: word %s re-derives to %s"
                            % (a["arm"], a.get("word"), redo["word"]))
        if redo["published_rank"] != a.get("published_rank"):
            problems.append("%s: published_rank %s re-derives to %s"
                            % (a["arm"], a.get("published_rank"), redo["published_rank"]))
        if redo["flags"] != a.get("flags"):
            problems.append("%s: flags %s re-derive to %s"
                            % (a["arm"], a.get("flags"), redo["flags"]))
        for k in ("cagr", "sharpe", "maxdd", "vol", "worst_year", "years"):
            if redo["dists"][k] != a["dists"].get(k):
                problems.append("%s: dists[%s] do not re-derive" % (a["arm"], k))
        if not (a.get("reproduction") or {}).get("ok"):
            problems.append("%s: reproduction was not ok yet a verdict was published" % a["arm"])
    if problems:
        print("CHECK FAILED: " + "; ".join(problems), file=sys.stderr)
        print(json.dumps({"ok": False, "problems": problems}, ensure_ascii=False))
        return 1
    print("CHECK OK: words, ranks, flags and distributions re-derive from the rows")
    return 0


# ---------------------------------------------------------------- selftest (offline)

def _mk(cagr, sharpe, maxdd=-0.1, vol=0.1, wy=0.01, neg=0, years=6.94):
    return {"offset": 0, "start": "2020-01-02", "cagr": cagr, "sharpe": sharpe,
            "maxdd": maxdd, "vol": vol, "worst_year": wy, "neg_years": neg,
            "years": years, "n_bars": 1600, "turnover": 1.0}


def selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    # L1 rank: midpoint of an even list counts strictly-below only
    leg("L1 rank_share half", rank_share([0.1, 0.2, 0.3, 0.4], 0.25) == 0.5)
    # L2 rank at the top is 0.75 on four points (three below)
    leg("L2 rank_share top", rank_share([0.1, 0.2, 0.3, 0.4], 0.4) == 0.75)
    # L3 rank at the bottom is 0
    leg("L3 rank_share bottom", rank_share([0.1, 0.2], 0.1) == 0.0)
    # L4 empty / None guard
    leg("L4 rank_share empty", rank_share([], 0.1) is None and rank_share([0.1], None) is None)
    # L5 dist n and spread
    d = dist([0.1, 0.2, 0.3])
    leg("L5 dist", d["n"] == 3 and abs(d["spread"] - 0.2) < 1e-12 and abs(d["median"] - 0.2) < 1e-12)
    # L6 dist drops None
    leg("L6 dist none", dist([0.1, None, 0.3])["n"] == 2)
    # L7 empty dist
    leg("L7 dist empty", dist([]) is None)
    # L8 word boundaries: exactly 0.75 stays mid-band (rule is strict >)
    leg("L8 word edge high", verdict_word(0.75) == "HEADLINE_IS_MID_BAND")
    leg("L8b word high", verdict_word(0.8) == "HEADLINE_IS_A_LUCKY_DRAW")
    leg("L8c word edge low", verdict_word(0.25) == "HEADLINE_IS_MID_BAND")
    leg("L8d word low", verdict_word(0.2) == "HEADLINE_IS_AN_UNLUCKY_DRAW")
    leg("L8e word none", verdict_word(None) == "UNADJUDICABLE_RANK")
    # L9 flags: wide band detected, narrow not
    wide = [_mk(0.08, 1.0), _mk(0.10, 1.1)]
    narrow = [_mk(0.10, 1.0), _mk(0.104, 1.02)]
    leg("L9 band wide", flags_for(wide, {"cagr": dist([r["cagr"] for r in wide]),
                                         "sharpe": dist([r["sharpe"] for r in wide])})
        ["BAND_WIDER_THAN_ONE_PP"] is True)
    leg("L9b band narrow", flags_for(narrow, {"cagr": dist([r["cagr"] for r in narrow]),
                                              "sharpe": dist([r["sharpe"] for r in narrow])})
        ["BAND_WIDER_THAN_ONE_PP"] is False)
    # L10 sign / negative-year flags
    neg = [_mk(0.10, 1.0), _mk(-0.01, 0.8, neg=1)]
    f = flags_for(neg, {"cagr": dist([r["cagr"] for r in neg]),
                        "sharpe": dist([r["sharpe"] for r in neg])})
    leg("L10 sign flips", f["SIGN_STABLE_EVERYWHERE"] is False and f["A_NEGATIVE_YEAR_APPEARS"] is True)
    # L11 sharpe spread flag
    sp = [_mk(0.1, 0.9), _mk(0.1, 1.2)]
    leg("L11 sharpe spread", flags_for(sp, {"cagr": dist([r["cagr"] for r in sp]),
                                            "sharpe": dist([r["sharpe"] for r in sp])})
        ["SHARPE_SPREAD_OVER_0_20"] is True)
    # L12 summarize re-derivation is the same function check() uses
    rows = [_mk(0.10, 1.0), _mk(0.12, 1.1), _mk(0.11, 1.05)]
    pub = {"cagr": 0.10, "sharpe": 1.0, "maxdd": -0.1}
    s1 = summarize_arm(rows, pub)
    s2 = rederive_from_rows(rows, pub)
    leg("L12 rederive identity", s1 == s2 and s1["published_rank"]["cagr"] == 0.0)
    # L13 pure helpers never write: the face's mtime is unchanged by calling them
    before = os.path.getmtime(OUT_JSON) if os.path.exists(OUT_JSON) else None
    dist([0.1, 0.2])
    rank_share([0.1, 0.2], 0.15)
    verdict_word(0.5)
    after = os.path.getmtime(OUT_JSON) if os.path.exists(OUT_JSON) else None
    leg("L13 helpers do not write", before == after)
    # L14 cmds are exactly the three entry points the dispatcher accepts
    leg("L14 cmds", CMDS == {"run", "check", "selftest"})

    ok = all(c for _n, c in legs)
    for name, cond in legs:
        print("%s %s" % ("PASS" if cond else "FAIL", name))
    print("%d/%d" % (sum(1 for _n, c in legs if c), len(legs)))
    return 0 if ok else 1


def main(argv):
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    cmd = argv[1]
    if cmd == "--selftest":
        cmd = "selftest"
    if cmd not in CMDS:
        print("unknown command %r (accepts run|check|--selftest)" % argv[1], file=sys.stderr)
        return 2
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
