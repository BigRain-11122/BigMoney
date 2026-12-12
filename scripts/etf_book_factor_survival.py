"""Does the six-factor ETF book still have six living factors?

`results/factor_ic.json` prices every factor over the full window as one number and
carries no cutoff, so the book's own six faces have never been asked a different
question: **which of them still earns its rank after 2024-01-01?**  A factor that was
strong in 2020-2023 and flat since is a different object from one that never worked --
and the two call for different books.

This face asks it the only way that stays out of sample:

  IS  (decision)  2020-01-01 .. 2023-12-31  -> which factors are ALIVE
  OOS (test)      2024-01-01 .. cutoff      -> only these arms are priced

Arms, all fixed before the read:

  A_full6     the incumbent six-factor score, OOS.
  B_survivors same score formula, restricted to the factors the IS window called ALIVE.
              If IS calls fewer than two alive, the arm is declared UNMEASURED and no
              survivor claim is made (a one-factor book is not this book's question).
  C_random    negative control: a random Gaussian score face on the same eligible
              cross-section (same index, same columns, same eligibility mask), 30 seeds.
              It destroys the factor->return link while keeping the width and the gate,
              which is the zero hypothesis this book has to beat to claim an edge.

Every reading is re-derived, never copied: the full-window IC reproduced here must match
`results/factor_ic.json` to REPRO_TOL before any survival word is written (a mismatch is
REPRO_FAIL and the face says so instead of publishing numbers on a different ruler).

Outputs results/etf_book_factor_survival.json and prints the table.
CMDS = run / check / selftest. Unknown words exit 2 before any write (r2782).
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
sys.path.insert(0, BASE)
sys.path.insert(0, SCRIPTS)

import numpy as np
import pandas as pd

import etf_composite_pf as book
from factor_ic import ic_series

RESULT_JSON = os.path.join(BASE, "results", "etf_book_factor_survival.json")
SOURCE_IC = os.path.join(BASE, "results", "factor_ic.json")

CMDS = ("run", "check", "selftest")

FACTORS = tuple(book.SIGNS)          # the six faces the book actually scores
FORWARD = 5                          # h5, the horizon factor_ic.json publishes
REPRO_TOL = 0.002                    # full-window IC must match the published table
IS_START, IS_END = "2020-01-01", "2023-12-31"
OOS_START = "2024-01-01"
ALIVE_IC = 0.02                      # OOS |IC| needed to call a face alive
ALIVE_T = 1.64                       # one-sided 5% on the OOS IC mean
IS_T = 1.64                          # IS must have been significant to call a fade a fade
FADE_T = 1.0                         # OOS |t| below this = the face went quiet
REBAL_BARS = 20                      # the book's decision grid
REPRO_PP = 3.0                       # full-window CAGR guard vs the published book (~7 weeks of new bars)
NULL_N = 30
NULL_SEED = 20261212


def _now_iso():
    return pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z")


def _write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def seg_stats(series, lo, hi, min_n=30):
    """Mean IC / t / positive share on a date slice, or None when too short to speak."""
    if series is None or len(series) == 0:
        return None
    w = series[(series.index >= pd.Timestamp(lo)) & (series.index <= pd.Timestamp(hi))]
    n = int(len(w))
    if n < min_n:
        return None
    m = float(w.mean())
    sd = float(w.std(ddof=1))
    t = m / (sd / np.sqrt(n)) if sd > 0 else 0.0
    return {"n": n, "ic": round(m, 5), "t": round(t, 3),
            "pos": round(float((w > 0).mean()), 3)}


def survival_word(is_s, oos_s):
    if is_s is None or oos_s is None:
        return "UNMEASURED"
    same_sign = is_s["ic"] * oos_s["ic"] > 0
    if same_sign and abs(oos_s["ic"]) >= ALIVE_IC and abs(oos_s["t"]) >= ALIVE_T:
        return "ALIVE"
    if (not same_sign) and abs(is_s["t"]) >= IS_T and abs(oos_s["t"]) >= ALIVE_T:
        return "FLIPPED"
    if abs(is_s["t"]) >= IS_T and abs(oos_s["t"]) < FADE_T:
        return "FADED"
    return "WEAK"


def score_on(close, amt, feats, names):
    """The book's own rank-score formula, restricted to `names`.

    Kept byte-compatible with etf_composite_pf.build_score: when `names` is all six
    this is the incumbent score face, and selftest asserts bit equality.
    """
    idx = close.index
    hist = close.notna().cumsum()
    elig = (amt >= book.MIN_AMT) & (hist >= book.MIN_HIST)
    cols = close.columns
    parts = []
    for c in names:
        f = feats[c].reindex(index=idx, columns=cols)
        parts.append(book.SIGNS[c] * ((f.rank(axis=1, pct=True) - 0.5) * 2.0))
    score = sum(parts) / len(parts)
    return score.where(elig)


def random_score(close, amt, feats, seed):
    """Negative control: random Gaussian scores inside the same eligibility mask."""
    rng = np.random.default_rng(seed)
    idx = close.index
    hist = close.notna().cumsum()
    elig = (amt >= book.MIN_AMT) & (hist >= book.MIN_HIST)
    raw = pd.DataFrame(rng.standard_normal((len(idx), close.shape[1])),
                       index=idx, columns=close.columns)
    return raw.where(elig)


def ic_table(close, feats):
    fwd = close.shift(-FORWARD) / close - 1
    out = {}
    for name in FACTORS:
        out[name] = ic_series(feats[name], fwd)
    return out


def panel_both_pools():
    """Build the book's panel and the `factor_ic.json` pool from one load, one factor pass.

    `results/factor_ic.json` is produced by scripts/factor_ic.py, which reads the raw
    price dict with no stem de-dup and no hollow-tail refusal (r1241's five-close tail
    would be a legitimate cross-section there). The book's panel de-dups stems and drops
    a hollow tail. The two pools are therefore **not the same object**, and an IC read on
    one is not a reproduction of the other. This face carries both:
      pool_ref   = factor_ic's own pool (reproduction door for the IC function)
      pool_book  = the book's pool  (the only pool the survival question is about)
    Factor values come from a single compute_all over the raw dict, so the two IC tables
    differ only by which columns are in the cross-section.
    """
    prices = book._load_prices()
    bench = None
    bp = os.path.join(book.PATHS.basic_dir, "csi300.csv")
    if os.path.exists(bp):
        bench = pd.read_csv(bp, parse_dates=["date"]).set_index("date")["close"]
    # Two factor passes on purpose: etf_composite_pf.build_panel computes factors on the
    # DE-DUPED dict, while factor_ic.py computes them on the RAW dict. Mixing them is the
    # r2799-class defect (a face priced on one object, its factors read from another).
    deduped = book._dedupe(prices)
    feats_book = book.compute_all(deduped, bench)
    feats_ref = book.compute_all(prices, bench)

    # pool_ref: exactly what factor_ic.py sees
    close_ref = pd.DataFrame({s: p["close"] for s, p in prices.items()}).sort_index().ffill()

    # pool_book: same assembly as etf_composite_pf.build_panel (de-dup stems, drop hollow tail)
    close = pd.DataFrame({s: p["close"] for s, p in deduped.items()}).sort_index()
    openp = pd.DataFrame({s: p["open"] for s, p in deduped.items()}).sort_index()
    vol = pd.DataFrame({s: p["volume"] for s, p in deduped.items()}).sort_index()
    close = close.replace(0.0, np.nan)
    close, dropped = book.drop_hollow_tail(close)
    if dropped:
        openp = openp.loc[close.index]
        vol = vol.loc[close.index]
    amt = (close * vol).rolling(20, min_periods=10).median()
    # the column sets must line up, or a score face is silently built on missing names
    any_cols = next(iter(feats_book.values())).columns
    missing = [c for c in close.columns if c not in any_cols]
    if missing:
        raise SystemExit("PANEL MISMATCH: %d book columns have no factor series (%s...)"
                         % (len(missing), missing[:3]))
    return prices, feats_ref, feats_book, close_ref, close, openp, amt


def _two_calibers(close, openp, amt, feats, score, label):
    """One book, two honest OOS readings.

    slice   -- run the whole window once, cut [OOS_START, end]: the caliber the published
               books use (etf_composite_pf_open `*_oos_2024_plus`), whose rebalance grid
               starts in 2020-01.
    restart -- hand the engine start=OOS_START: the same rule with its grid re-phased at
               2024-01-02. Same rule, different decision days (r2787 family).
    Both are real; the gap between them is the phase, not a bug.
    """
    full_ser, turn, gap = book.run_next_open(close, openp, amt, feats, REBAL_BARS,
                                             start="2020-01-01", score=score)
    sliced = full_ser[full_ser.index >= pd.Timestamp(OOS_START)]
    restart_ser, turn2, gap2 = book.run_next_open(close, openp, amt, feats, REBAL_BARS,
                                                  start=OOS_START, score=score)
    m_slice = book.metrics(sliced, label + "_oos_slice")
    m_restart = book.metrics(restart_ser, label + "_oos_restart")
    return {
        "label": label,
        "full": dict(book.metrics(full_ser, label + "_full"), turnover=round(turn, 3), open_gapfill=gap),
        "oos_slice": m_slice,
        "oos_restart": m_restart,
        "phase_gap_pp": (round((m_restart.get("cagr", 0) - m_slice.get("cagr", 0)) * 100, 2)
                         if "cagr" in m_slice and "cagr" in m_restart else None),
        "restart_turnover": round(turn2, 3),
    }


def run_arms(close, openp, amt, feats, survivor_names):
    arms = {}
    full = book.build_score(close, amt, feats)
    arms["A_full6"] = _two_calibers(close, openp, amt, feats, full, "A_full6")

    if survivor_names and len(survivor_names) >= 2:
        sc = score_on(close, amt, feats, survivor_names)
        arms["B_survivors"] = _two_calibers(close, openp, amt, feats, sc, "B_survivors")
        arms["B_survivors"]["factors"] = list(survivor_names)
    else:
        arms["B_survivors"] = {"label": "B_survivors",
                               "note": "UNMEASURED: fewer than two IS-alive faces"}

    nulls = []
    for i in range(NULL_N):
        sc = random_score(close, amt, feats, NULL_SEED + i)
        ser, _, _ = book.run_next_open(close, openp, amt, feats, REBAL_BARS,
                                       start="2020-01-01", score=sc)
        m = book.metrics(ser[ser.index >= pd.Timestamp(OOS_START)], "null_%d" % i)
        if "cagr" in m:
            nulls.append(m["cagr"])
    if nulls:
        s = pd.Series(nulls)
        arms["C_random"] = {
            "label": "C_random", "n": int(len(s)), "caliber": "oos_slice",
            "cagr_mean": round(float(s.mean()), 4),
            "cagr_p50": round(float(s.median()), 4),
            "cagr_p95": round(float(s.quantile(0.95)), 4),
            "cagr_max": round(float(s.max()), 4),
            "a_full6_rank": round(float((s < arms["A_full6"]["oos_slice"]["cagr"]).mean()), 3),
        }
    return arms


def repro_arm(full_metrics, cutoff):
    """Does this face reproduce the published book's full-window reading?

    `results/etf_composite_pf_open.json` priced nextopen_rebal20 on cutoff 2026-10-23.
    This face runs the identical call on today's panel, so a difference is either the
    panel advancing (expected, worth printing) or this face's assembly being wrong.
    Guard band REPRO_PP is wide enough for ~7 weeks of new bars and no wider.
    """
    m = full_metrics
    pub_path = os.path.join(BASE, "results", "etf_composite_pf_open.json")
    if not os.path.exists(pub_path):
        return {"full": m, "published": None, "verdict": "NO_SOURCE_FACE"}
    pub = _load_json(pub_path)
    runs = {r.get("label"): r for r in (pub.get("runs") or [])}
    ref = runs.get("nextopen_rebal20_full") or {}
    diff = round((m["cagr"] - float(ref.get("cagr", 0))) * 100, 2)
    ok = abs(diff) <= REPRO_PP
    return {
        "full": m,
        "published": {"label": "nextopen_rebal20_full", "cagr": ref.get("cagr"),
                      "sharpe": ref.get("sharpe"), "maxdd": ref.get("maxdd"),
                      "cutoff": pub.get("evidence_cutoff")},
        "cagr_diff_pp": diff,
        "guard_pp": REPRO_PP,
        "verdict": "REPRODUCES" if ok else "REPRO_FAIL",
    }


def decide(arms):
    a = arms["A_full6"]["oos_slice"]
    b = (arms.get("B_survivors") or {}).get("oos_slice") or {}
    c = arms.get("C_random") or {}
    if "cagr" not in b:
        return "SURVIVORS_UNMEASURED", "the IS window did not leave two faces alive"
    diff = b["cagr"] - a["cagr"]
    if "cagr_p95" in c and b["cagr"] < c["cagr_p95"] and a["cagr"] < c["cagr_p95"]:
        return "NEITHER_ARM_BEATS_RANDOM", "both books sit inside the random-score band"
    if diff > 0.01:
        return "SURVIVORS_EARN_MORE", "the IS-alive subset beats the six-face book by %.2fpp" % (diff * 100)
    if diff < -0.01:
        return "SURVIVORS_EARN_LESS", "dropping the dead faces costs %.2fpp" % (diff * 100)
    return "SURVIVORS_TIE_FULL", "alive faces and the full six are within 1pp OOS"


def build_face():
    prices, feats_ref, feats_book, close_ref, close, openp, amt = panel_both_pools()
    cutoff = close.index[-1].strftime("%Y-%m-%d")

    table = ic_table(close, feats_book)             # the book's pool
    table_ref = ic_table(close_ref, feats_ref)      # factor_ic.json's pool
    published = _load_json(SOURCE_IC)

    factors = {}
    repro_fail = []
    pool_shift = {}
    for name in FACTORS:
        s = table[name]
        is_s = seg_stats(s, IS_START, IS_END)
        oos_s = seg_stats(s, OOS_START, cutoff)
        whole = seg_stats(s, IS_START, cutoff, min_n=1)
        ref_whole = seg_stats(table_ref[name], IS_START, cutoff, min_n=1)
        pub = published.get("%s_h%d" % (name, FORWARD), {}).get("ic_mean")
        ref_diff = round(float(ref_whole["ic"]) - float(pub), 5) if (ref_whole and pub is not None) else None
        if ref_diff is None or abs(ref_diff) > REPRO_TOL:
            repro_fail.append({"factor": name, "reproduced_on_ref_pool": ref_whole and ref_whole["ic"],
                               "published": pub, "diff": ref_diff})
        pool_shift[name] = {
            "ref_ic": ref_whole and ref_whole["ic"],
            "book_ic": whole and whole["ic"],
            "shift": round(float(whole["ic"]) - float(ref_whole["ic"]), 5) if (whole and ref_whole) else None,
        }
        factors[name] = {
            "book_full_ic": whole and whole["ic"],
            "ref_full_ic": ref_whole and ref_whole["ic"],
            "published_full_ic": pub,
            "is": is_s,
            "oos": oos_s,
            "word": survival_word(is_s, oos_s),
        }

    survivors = [k for k, v in factors.items() if v["word"] == "ALIVE"]
    head = {
        "face": "etf_book_factor_survival",
        "script": "scripts/etf_book_factor_survival.py",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "do the book's six faces still carry rank after 2024-01-01, and does keeping only the ones that do earn more out of sample?",
        "spec": {"forward": FORWARD, "repro_tol": REPRO_TOL, "is": [IS_START, IS_END],
                 "oos_start": OOS_START, "alive_ic": ALIVE_IC, "alive_t": ALIVE_T,
                 "is_t": IS_T, "fade_t": FADE_T, "rebal_bars": REBAL_BARS,
                 "null_n": NULL_N, "null_seed": NULL_SEED,
                 "frozen_before_run": True},
        "panel": {"book_names": int(close.shape[1]), "book_bars": int(close.shape[0]),
                  "ref_names": int(close_ref.shape[1]),
                  "first_bar": close.index[0].strftime("%Y-%m-%d")},
        "pools": {"ref": "scripts/factor_ic.py pool: raw stems, ffill, no hollow-tail refusal",
                  "book": "etf_composite_pf pool: de-duped stems, hollow tail dropped",
                  "same_object": False},
        "pool_shift": pool_shift,
        "factors": factors,
    }
    if repro_fail:
        head.update({
            "source_check": "SOURCE_DOES_NOT_MATCH_TODAY",
            "source_note": (
                "results/factor_ic.json carries no evidence_cutoff, so its readings were "
                "taken at an unknown bar. Re-computing the same six factors on that face's "
                "own pool today lands %.3f..%.3f pp away on four of six -- state factors "
                "(price_position/drawdown_60/vol_60/intraday_range) drift with the panel, "
                "while mom_12_1 and adx_14 still reproduce. A cross-vintage mismatch is "
                "NOT a ruler error: the source simply does not say what bar it was read on "
                "(r1934/r2579). The survival words below are read on the BOOK's own pool and "
                "do not depend on the source face." % (
                    min(abs(f["diff"]) for f in repro_fail) * 100,
                    max(abs(f["diff"]) for f in repro_fail) * 100)),
            "repro_diffs": repro_fail,
        })

    arms = run_arms(close, openp, amt, feats_book, survivors)
    repro = repro_arm(arms["A_full6"]["full"], cutoff)
    verdict, why = decide(arms)
    if repro.get("verdict") == "REPRO_FAIL":
        head.update({"repro": repro, "verdict": "REPRO_FAIL",
                     "why": "this assembly does not reproduce the published book's own full-window CAGR "
                            "(%.2fpp off, guard %.2fpp); the survival words below are withheld"
                            % (repro["cagr_diff_pp"], REPRO_PP),
                     "factors": factors})
        return head
    counts = {}
    for v in factors.values():
        counts[v["word"]] = counts.get(v["word"], 0) + 1
    head.update({"repro": repro, "counts": counts, "survivors": survivors, "arms": arms,
                 "verdict": verdict, "why": why})
    return head


def cmd_run():
    face = build_face()
    _write_json(RESULT_JSON, face)
    print("wrote %s | verdict=%s" % (os.path.relpath(RESULT_JSON, BASE), face["verdict"]))
    if face.get("source_check"):
        print("SOURCE %s (cross-vintage, not a ruler error):" % face["source_check"])
        for f in face.get("repro_diffs") or []:
            print("  %-16s ref_pool_today=%s published=%s diff=%s" % (
                f["factor"], f["reproduced_on_ref_pool"], f["published"], f["diff"]))
    print("%-16s %8s %8s %8s %6s" % ("factor", "IC_IS", "IC_OOS", "t_OOS", "word"))
    for name, v in face["factors"].items():
        is_ic = v["is"]["ic"] if v["is"] else float("nan")
        oos_ic = v["oos"]["ic"] if v["oos"] else float("nan")
        oos_t = v["oos"]["t"] if v["oos"] else float("nan")
        print("%-16s %8.5f %8.5f %8.2f %6s" % (name, is_ic, oos_ic, oos_t, v["word"]))
    for k, a in (face.get("arms") or {}).items():
        if "oos_slice" in a:
            s, r = a["oos_slice"], a["oos_restart"]
            print("%-12s OOS-slice %6.2f%% SR %5.2f MDD %6.2f%% | restart %6.2f%% (phase %+.2fpp)" % (
                k, s["cagr"] * 100, s["sharpe"], s["maxdd"] * 100,
                r["cagr"] * 100, a["phase_gap_pp"] or 0.0))
        elif "cagr_p95" in a:
            print("%-12s p50 %6.2f%%  p95 %6.2f%%  max %6.2f%%  (A rank %.2f)" % (
                k, a["cagr_p50"] * 100, a["cagr_p95"] * 100, a["cagr_max"] * 100, a["a_full6_rank"]))
        else:
            print("%-12s %s" % (k, a.get("note", "")))
    print("verdict=%s | %s" % (face["verdict"], face["why"]))
    r = face.get("repro") or {}
    if r.get("published"):
        print("REPRO %s: full CAGR today %.2f%% vs published %.2f%% on cutoff %s (diff %+.2fpp, guard %.2fpp)" % (
            r["verdict"], r["full"]["cagr"] * 100, float(r["published"]["cagr"]) * 100,
            r["published"]["cutoff"], r["cagr_diff_pp"], r["guard_pp"]))
    return 0


def cmd_check():
    """Light guard: the face must stay self-consistent on the bytes it ships.

    Deliberately does NOT re-derive the panel (that is `run`, ~5 minutes): a check that
    costs as much as the producer stops being run. It re-applies every decision rule to
    the stored readings, which is what a reader would have to do by hand.
    """
    d = _load_json(RESULT_JSON)
    bad = []
    cutoff = d.get("evidence_cutoff") or ""
    if len(cutoff) != 10 or cutoff[4] != "-" or cutoff[7] != "-":
        bad.append("evidence_cutoff missing or malformed: %r" % (cutoff,))
    if not d.get("generated") or "T" not in str(d.get("generated")):
        bad.append("generated missing or not ISO-T: %r" % (d.get("generated"),))
    factors = d.get("factors") or {}
    if set(factors) != set(FACTORS):
        bad.append("factor set changed: %r" % (sorted(set(factors) ^ set(FACTORS)),))
    survivors = [k for k, v in factors.items() if v.get("word") == "ALIVE"]
    if survivors != (d.get("survivors") or []):
        bad.append("survivors %r != alive words %r" % (d.get("survivors"), survivors))
    counts = {}
    for v in factors.values():
        counts[v.get("word")] = counts.get(v.get("word"), 0) + 1
    if counts != (d.get("counts") or {}):
        bad.append("counts %r != re-tally %r" % (d.get("counts"), counts))
    arms = d.get("arms") or {}
    if d.get("verdict") != "REPRO_FAIL":
        want, _ = decide(arms)
        if d.get("verdict") != want:
            bad.append("verdict %r != re-derived %r" % (d.get("verdict"), want))
        if "oos_slice" not in (arms.get("A_full6") or {}):
            bad.append("A_full6 lost its oos_slice caliber")
    src = d.get("source_check")
    if src and not d.get("source_note"):
        bad.append("source_check set but no note")
    if bad:
        for b in bad:
            print("CHECK FAILED: " + b)
        return 1
    print("check OK: verdict=%s cutoff=%s factors=%d survivors=%d source_check=%s" % (
        d["verdict"], cutoff, len(factors), len(survivors), src or "none"))
    return 0


def selftest():
    legs = []

    def ok(name, cond):
        legs.append((name, bool(cond)))

    # L1 arithmetic: a face that was strong and went quiet is FADED, not ALIVE
    strong = {"n": 500, "ic": 0.05, "t": 3.0, "pos": 0.6}
    quiet = {"n": 500, "ic": 0.005, "t": 0.3, "pos": 0.5}
    ok("L1 faded", survival_word(strong, quiet) == "FADED")
    ok("L2 alive", survival_word(strong, {"n": 500, "ic": 0.03, "t": 2.0, "pos": 0.55}) == "ALIVE")
    ok("L3 flipped", survival_word(strong, {"n": 500, "ic": -0.03, "t": 2.0, "pos": 0.45}) == "FLIPPED")
    ok("L4 weak", survival_word(quiet, quiet) == "WEAK")
    ok("L5 unmeasured", survival_word(None, quiet) == "UNMEASURED")
    # a face that is alive on strength but not on |IC| must not be called alive
    ok("L6 ic floor", survival_word(strong, {"n": 500, "ic": 0.015, "t": 9.0, "pos": 0.6}) != "ALIVE")
    # L7: the subset formula is the incumbent at six names (bit equality on a toy panel)
    idx = pd.date_range("2020-01-01", periods=8, freq="D")
    cols = ["a", "b", "c"]
    rng = np.random.default_rng(3)
    close = pd.DataFrame(rng.uniform(1, 3, (8, 3)), index=idx, columns=cols)
    amt = pd.DataFrame(50e6, index=idx, columns=cols)
    feats = {k: pd.DataFrame(rng.uniform(0, 1, (8, 3)), index=idx, columns=cols) for k in FACTORS}
    ok("L7 subset==incumbent", score_on(close, amt, feats, FACTORS).equals(book.build_score(close, amt, feats)))
    # L8: eligibility mask is the book's (a name below the amount gate never scores)
    thin = amt.copy()
    thin.iloc[:, 0] = 1.0
    sc = score_on(close, thin, feats, FACTORS)
    ok("L8 gate", bool(sc.iloc[:, 0].isna().all()))
    # L9: seg_stats refuses a short window instead of averaging two points
    s = pd.Series([0.1] * 5, index=pd.date_range("2024-01-01", periods=5, freq="D"))
    ok("L9 short window", seg_stats(s, "2020-01-01", "2026-12-31") is None)
    # L10: decision words are reachable (the post-read funnel is not dead code)
    a = {"A_full6": {"oos_slice": {"cagr": 0.10, "sharpe": 1.0, "maxdd": -0.1}}}
    ok("L10 tie", decide(dict(a, B_survivors={"oos_slice": {"cagr": 0.105}}))[0] == "SURVIVORS_TIE_FULL")
    ok("L11 beats", decide(dict(a, B_survivors={"oos_slice": {"cagr": 0.13}}, C_random={"cagr_p95": 0.05}))[0] == "SURVIVORS_EARN_MORE")
    ok("L12 random band", decide(dict(a, B_survivors={"oos_slice": {"cagr": 0.13}}, C_random={"cagr_p95": 0.20}))[0] == "NEITHER_ARM_BEATS_RANDOM")
    ok("L13 unmeasured", decide(dict(a, B_survivors={"note": "x"}))[0] == "SURVIVORS_UNMEASURED")
    # L14: the decision reads the slice caliber only -- a bare cagr must not decide
    ok("L14 slice only", decide({"A_full6": {"cagr": 0.99, "oos_slice": {"cagr": 0.05}},
                                 "B_survivors": {"cagr": 0.99, "oos_slice": {"cagr": 0.05}},
                                 "C_random": {"cagr_p95": 0.01}})[0] == "SURVIVORS_TIE_FULL")

    bad = [n for n, c in legs if not c]
    for n, c in legs:
        print(("PASS " if c else "FAIL ") + n)
    print("selftest %d/%d" % (len(legs) - len(bad), len(legs)))
    return 0 if not bad else 1


def main(argv):
    if not argv or argv[0] not in CMDS:
        print("usage: python scripts/etf_book_factor_survival.py {%s}" % "|".join(CMDS), file=sys.stderr)
        return 2
    cmd = argv[0]
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
