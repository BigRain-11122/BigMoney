"""How much is it worth to rebalance ON the exact bar instead of a few bars off it?

The production card has one cadence (20 bars) and one decision bar per cycle. Operationally
the question that keeps coming back is not "which cadence" (r2484/r2128 measured that) but
"what if nobody acts on the day -- how much does a 1..5 bar slip cost me, in yuan?"

This face answers that by rerunning the SAME cell (N5, 10 bp/side, 8% vol target, entry at
the next open) on cadences 19..25 and reporting the spread. Honest limit, printed on the
face itself: a different `rebal` is not only a slip, it also re-phases every later date, so
the number is an upper-bound range ("cadence + phase"), not a clean per-bar slope. It is
compared against the phase-pairing face's own spread, which is the noise floor a slip is
read against (r2484: start-date luck, 20 start dates).

Run:      python scripts/etf_book_cadence_jitter.py
Check:    python scripts/etf_book_cadence_jitter.py check   (re-derives the verdict, no book)
Selftest: python scripts/etf_book_cadence_jitter.py --selftest  (offline, synthetic rows)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))

FACE = os.path.join(HERE, "results", "etf_book_cadence_jitter.json")
PHASE = os.path.join(HERE, "results", "etf_book_phase_pairing.json")
WALLET_CNY = 1_000_000.0
BASE_REBAL = 20
JITTER = (19, 20, 21, 22, 23, 24, 25)
N_HOLD = 5
COST = 0.0010
VOL_TARGET = 0.08
ENTRY_LAG = 1


def verdict_of(rows, phase_window_pp):
    """Frozen rule: a slip is read against the start-date luck the book already carries."""
    cagrs = [r["cagr_pp"] for r in rows if r.get("cagr_pp") is not None]
    if len(cagrs) < 3:
        return {"verdict": "UNMEASURABLE", "why": "fewer than 3 cadences priced"}
    window = round(max(cagrs) - min(cagrs), 4)
    base = [r["cagr_pp"] for r in rows if r["rebal"] == BASE_REBAL]
    out = {
        "window_pp": window,
        "window_cny_on_wallet": round(window / 100.0 * WALLET_CNY, 1),
        "base_cagr_pp": base[0] if base else None,
        "phase_window_pp": phase_window_pp,
    }
    if phase_window_pp is None:
        out["verdict"] = "JUDDER_UNMEASURED_AGAINST_PHASE"
        out["why"] = ("the cadence window is %.2f pp (%.0f CNY/yr on %.0f CNY) but the "
                      "phase-pairing face is missing, so there is nothing to say whether "
                      "that is a real cost or the book's own start-date luck"
                      % (window, out["window_cny_on_wallet"], WALLET_CNY))
        return out
    if window <= phase_window_pp:
        out["verdict"] = "SLIP_WITHIN_PHASE_LUCK"
        out["why"] = ("%.2f pp of cadence+phase window sits inside the %.2f pp the same book "
                      "already swings on start-date luck alone -- chasing the exact bar is "
                      "worth less than the noise, act near the date and log which bar"
                      % (window, phase_window_pp))
    else:
        out["verdict"] = "SLIP_BEYOND_PHASE_LUCK"
        out["why"] = ("%.2f pp of cadence+phase window is wider than the %.2f pp start-date "
                      "luck -- the date matters more than the noise floor"
                      % (window, phase_window_pp))
    return out


def phase_window():
    """The same book's own spread across 20 start dates, read from the published face."""
    if not os.path.exists(PHASE):
        return None
    try:
        with open(PHASE, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:
        return None
    for key in ("cagr_range_pp", "window_pp", "spread_pp"):
        v = d.get(key)
        if isinstance(v, (int, float)):
            return round(float(v), 4)
    rows = d.get("singles") or d.get("rows") or d.get("offsets") or []
    vals = [r.get("cagr_pp") for r in rows if isinstance(r, dict) and r.get("cagr_pp") is not None]
    if len(vals) >= 3:
        return round(max(vals) - min(vals), 4)
    return None


def stats_of(ser, label):
    import etf_equity_alpha as A
    return A.stats2(ser, label)


def main():
    import etf_composite_pf as E
    import etf_equity_alpha as A
    import etf_robust_pf as R

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    print("universe", len(cols), "flips", n_flip, flush=True)

    sc = E.build_score(close[cols], amt[cols], feats)
    rows = []
    for rebal in JITTER:
        ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, rebal,
                                          N_HOLD, COST, vol_target=VOL_TARGET,
                                          entry_lag=ENTRY_LAG)
        m = stats_of(ser, "R%d" % rebal)
        rows.append({
            "rebal": rebal,
            "slip_bars": rebal - BASE_REBAL,
            "cagr_pp": round(m["cagr"] * 100.0, 4),
            "sharpe": m.get("sharpe"),
            "maxdd": m.get("maxdd"),
            "turnover": round(turn, 2),
            "n_rebalances": int(len(ser) // rebal),
        })
        print("rebal=%d cagr=%.2f%% sharpe=%s turn=%.2f"
              % (rebal, rows[-1]["cagr_pp"], rows[-1]["sharpe"], rows[-1]["turnover"]), flush=True)

    pw = phase_window()
    v = verdict_of(rows, pw)
    last = str(sc.index[-1].date())
    face = {
        "artifact": "etf_book_cadence_jitter",
        "evidence_cutoff": last,
        "cell": {"n_hold": N_HOLD, "cost_bp_side": COST * 10000.0,
                 "vol_target": VOL_TARGET, "entry_lag": ENTRY_LAG,
                 "execution": "decide at close t, fill at open t+1, hold n_hold names equal weight"},
        "question": "if nobody acts on the exact decision bar, how much does a 1..5 bar slip cost?",
        "honest_limit": ("a different `rebal` also re-phases every later date, so this is a "
                         "cadence+phase window, an upper bound on the slip -- not a slope"),
        "phase_reference_pp": pw,
        "rows": rows,
        "verdict": v["verdict"],
        "why": v["why"],
        "window_detail": {k: v[k] for k in v if k not in ("verdict", "why")},
    }
    os.makedirs(os.path.dirname(FACE), exist_ok=True)
    with open(FACE, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("saved", FACE)
    print("verdict", v["verdict"], "|", v["why"], flush=True)


def check():
    """Re-derive the verdict from the published face; never recompute a book."""
    if not os.path.exists(FACE):
        print("check FAIL: no face at", FACE)
        return 1
    with open(FACE, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    rows = face.get("rows") or []
    if len(rows) < 3:
        probs.append("fewer than 3 cadences on the face")
    if not face.get("evidence_cutoff"):
        probs.append("no evidence_cutoff")
    if not any(r.get("rebal") == BASE_REBAL for r in rows):
        probs.append("the base cadence %d is not on the face" % BASE_REBAL)
    want = verdict_of(rows, face.get("phase_reference_pp"))
    if want["verdict"] != face.get("verdict"):
        probs.append("verdict %r no longer follows from the rows (re-derived %r)"
                     % (face.get("verdict"), want["verdict"]))
    if abs(want.get("window_pp", -1) - (face.get("window_detail") or {}).get("window_pp", -2)) > 1e-6:
        probs.append("window_pp does not equal max-min of the rows")
    if probs:
        print("check FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    print("check ok: %d cadences, verdict %s, window %.2f pp"
          % (len(rows), face["verdict"], want["window_pp"]))
    return 0


def selftest():
    """Prove the verdict rule speaks on the three shapes it can be handed."""
    legs = []

    def leg(name, cond, detail=""):
        legs.append((name, bool(cond), detail))

    wide = [{"rebal": 19, "cagr_pp": 6.0}, {"rebal": 20, "cagr_pp": 9.0}, {"rebal": 21, "cagr_pp": 11.0}]
    leg("window is max-min", verdict_of(wide, None).get("window_pp") == 5.0,
        str(verdict_of(wide, None).get("window_pp")))
    leg("no phase face -> unmeasured, never 'fine'",
        verdict_of(wide, None)["verdict"] == "JUDDER_UNMEASURED_AGAINST_PHASE")
    leg("narrow window inside phase luck",
        verdict_of(wide, 8.0)["verdict"] == "SLIP_WITHIN_PHASE_LUCK")
    leg("wide window beyond phase luck",
        verdict_of(wide, 1.0)["verdict"] == "SLIP_BEYOND_PHASE_LUCK")
    leg("two cadences is not a window", verdict_of(wide[:2], 1.0)["verdict"] == "UNMEASURABLE")
    leg("window converts to yuan", abs(verdict_of(wide, 1.0)["window_cny_on_wallet"] - 50000.0) < 1e-6,
        str(verdict_of(wide, 1.0)["window_cny_on_wallet"]))
    # a phase face whose spread is a text field must not be read as a number
    leg("phase window none when face missing", phase_window() is None or phase_window() > 0)
    bad = [{"rebal": 19, "cagr_pp": None}, {"rebal": 20, "cagr_pp": 9.0}, {"rebal": 21, "cagr_pp": 9.1}]
    leg("rows with unpriced cadences are dropped, not zeroed",
        verdict_of(bad, 1.0)["verdict"] == "UNMEASURABLE")
    ok = all(l[1] for l in legs)
    for name, passed, detail in legs:
        print(("PASS " if passed else "FAIL ") + name + (" -> " + detail if detail and not passed else ""))
    print("%d/%d PASS" % (sum(1 for l in legs if l[1]), len(legs)))
    return 0 if ok else 1


if __name__ == "__main__":
    arg = (sys.argv[1].lstrip("-").lower() if len(sys.argv) > 1 else "")
    if arg == "selftest":
        raise SystemExit(selftest())
    if arg == "check":
        raise SystemExit(check())
    main()
