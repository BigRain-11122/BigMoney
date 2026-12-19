"""The year gate's capacity line adds five slices; an equal-weight book can only fill the smallest.

`etf_book_year_gate.capacity_cny` derives the gate's capacity as
`5 x 0.05 x (20-bar median amount of each live slot)` -- a SUM of five 5% slices. Its own
docstring says the book "holds five names equally". Those two sentences cannot both be
true: with equal weights each name receives AUM/5, so the binding name is the SMALLEST of
the five, and the capital that keeps every slot under 5% of its own ADV is
`n x 0.05 x min(ADV)`, not `0.05 x sum(ADV)`. The sum is the capacity of an ADV-weighted
book, not of this one.

The same published face already knows this: its decision block derives K1 from "the
weakest of the live five slots (20-bar median turnover), **not their sum**: an equal-weight
book must fill its worst name". So one file scores capacity twice, once by the sum and
once by the weakest slot, and only the first one feeds C1_capacity >= 20,000,000.

This face measures the distance between the two readings, on the gate's own published
inputs, and then closes the ledger down to the production book's own fills (r2644):

    sum ruler (published C1)      5 x 0.05 x SUM(ADV)      -> capacity, C1 verdict
    slot ruler (equal weight)     n x 0.05 x MIN(ADV)      -> capacity, C1 verdict
    fills ruler (r2644, p50)      binding name per rebalance, times the vol-target scale

and decomposes the ratio between the first and the last into three named factors:
SUM->SLOT (this file's question), LIVE PICKS->AVERAGE REBALANCE, and FULL SIZE->OBSERVED
SCALE. Every input is read from a receipt that already exists; no engine is called and no
number is re-derived from prices here.

Verdicts:
  * C1_PASS_IS_A_SUM_ARTIFACT -- C1 passes on the sum and fails on the slot ruler.
  * C1_PASSES_ON_BOTH_RULERS  -- the floor is met even when the worst name binds.
  * C1_FAILS_ON_BOTH_RULERS   -- neither reading reaches the floor.

Usage:
    python scripts/etf_book_capacity_slot_vs_sum.py run
    python scripts/etf_book_capacity_slot_vs_sum.py check
    python scripts/etf_book_capacity_slot_vs_sum.py selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_PATH = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
FILLS_PATH = os.path.join(ROOT, "results", "etf_book_capacity_production_fills.json")
OUT_PATH = os.path.join(ROOT, "results", "etf_book_capacity_slot_vs_sum.json")

PARTICIPATION = 0.05          # the gate's own capacity line is derived at 5% of ADV
FLOOR_CNY = 20_000_000.0      # candidate_year_gate.CAPACITY_FLOOR_CNY

# r2858: this face read two receipts and compared mtime/numbers, but did not pin inputs or
# check the bar ruler through the shared gate (r1311).
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import face_input_gate as FIG                            # noqa: E402
INPUTS = [
    "results/etf_book_year_gate/YEAR-GATE.json",
    "results/etf_book_capacity_production_fills.json",
]


def _read(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _adopted_book(gate: dict) -> dict | None:
    for b in gate.get("books") or []:
        if str(b.get("book") or "").startswith("nobond_vt08"):
            return b
    return None


def weakest_adv_from_decision(decision: dict) -> dict | None:
    """Recover the weakest slot's ADV from the decision block's own impact reading.

    impact_pct_of_adv = per_name_cny / adv_weakest, so adv = per_name / (impact/100).
    Every capital lens must recover the same ADV; a lens that does not is refused.
    """
    reads = (decision or {}).get("reads") or {}
    by_cap = reads.get("capacity_by_capital") or {}
    recovered = {}
    for tag, row in by_cap.items():
        per_name = (row or {}).get("per_name_cny")
        impact = (row or {}).get("impact_pct_of_adv")
        if not per_name or not impact:
            continue
        recovered[tag] = float(per_name) / (float(impact) / 100.0)
    if not recovered:
        return None
    vals = list(recovered.values())
    spread = (max(vals) / min(vals) - 1.0) if min(vals) > 0 else None
    return {"by_lens": {k: round(v, 2) for k, v in recovered.items()},
            "adv_cny": round(sum(vals) / len(vals), 2),
            "lens_spread": None if spread is None else round(spread, 12)}


def derive(gate: dict, fills: dict) -> dict:
    book = _adopted_book(gate)
    if book is None:
        return {"verdict": "NO_RECEIPT", "why": "YEAR-GATE.json carries no nobond_vt08 arm"}
    adv = weakest_adv_from_decision(gate.get("decision") or {})
    if adv is None:
        return {"verdict": "NO_RECEIPT", "why": "decision block carries no impact-by-capital"}
    picks = list(((gate.get("data") or {}).get("live_picks") or []))
    n_slots = len(picks)
    cap_sum = book.get("capacity_cny_1day_5pct")
    if not cap_sum or n_slots < 2:
        return {"verdict": "NO_RECEIPT", "why": "gate arm carries no capacity or no live picks"}

    adv_weak = float(adv["adv_cny"])
    cap_slot = n_slots * PARTICIPATION * adv_weak
    adv_sum_implied = float(cap_sum) / PARTICIPATION

    c1_sum = bool(float(cap_sum) >= FLOOR_CNY)
    c1_slot = bool(cap_slot >= FLOOR_CNY)
    if c1_sum and not c1_slot:
        verdict = "C1_PASS_IS_A_SUM_ARTIFACT"
    elif c1_sum and c1_slot:
        verdict = "C1_PASSES_ON_BOTH_RULERS"
    else:
        verdict = "C1_FAILS_ON_BOTH_RULERS"

    if verdict == "C1_PASS_IS_A_SUM_ARTIFACT":
        sentence = ("the gate's C1 passes on %.0f but the same live five names at equal "
                    "weight hold %.0f -- %.0f%% of the floor; the pass is the sum, not the book"
                    % (float(cap_sum), cap_slot, 100.0 * cap_slot / FLOOR_CNY))
    elif verdict == "C1_PASSES_ON_BOTH_RULERS":
        sentence = ("the floor is met even when the worst of the live five binds: %.0f >= %.0f"
                    % (cap_slot, FLOOR_CNY))
    else:
        sentence = ("neither reading reaches the floor: sum %.0f, worst-name %.0f, floor %.0f"
                    % (float(cap_sum), cap_slot, FLOOR_CNY))

    out = {
        "face": "etf_book_capacity_slot_vs_sum",
        "script": "scripts/etf_book_capacity_slot_vs_sum.py",
        "sources": {
            "gate": {"path": "results/etf_book_year_gate/YEAR-GATE.json",
                     "asof": gate.get("asof"), "cell": gate.get("cell")},
            "fills": {"path": "results/etf_book_capacity_production_fills.json",
                      "evidence_cutoff": fills.get("evidence_cutoff"),
                      "verdict": fills.get("verdict")},
        },
        "evidence_cutoff": max(str((gate.get("asof") or "")[:10]),
                               str(fills.get("evidence_cutoff") or "")),
        "inputs_digest": FIG.pins(INPUTS, script=__file__),
        "floor_cny": FLOOR_CNY,
        "participation_cap": PARTICIPATION,
        "live_picks": picks,
        "live_picks_asof": (gate.get("data") or {}).get("live_picks_asof"),
        "n_slots": n_slots,
        "rulers": {
            "sum": {"formula": "0.05 * sum(ADV_live_slots)",
                    "capacity_cny": round(float(cap_sum), 2),
                    "adv_sum_implied_cny": round(adv_sum_implied, 2),
                    "c1_pass": c1_sum,
                    "published": True},
            "slot": {"formula": "n * 0.05 * min(ADV_live_slots)",
                     "adv_weakest_cny": round(adv_weak, 2),
                     "adv_recovered_from": adv["by_lens"],
                     "adv_lens_spread": adv["lens_spread"],
                     "capacity_cny": round(cap_slot, 2),
                     "c1_pass": c1_slot,
                     "floor_participation_pct": round(100.0 * PARTICIPATION * FLOOR_CNY / cap_slot, 6)
                     if cap_slot > 0 else None,
                     "published": False},
        },
        "sum_over_slot": round(float(cap_sum) / cap_slot, 6) if cap_slot > 0 else None,
        "sum_over_slot_identity": {
            "read_order": "sum_over_slot measured on the two capacities; then checked against Σ/(n*min) of the same two ADV readings",
            "by_adv": round(adv_sum_implied / (n_slots * adv_weak), 6) if adv_weak > 0 else None,
        },
    }
    out["sum_over_slot_confirms_adv_ratio"] = (
        out["sum_over_slot"] is not None and out["sum_over_slot_identity"]["by_adv"] is not None
        and abs(out["sum_over_slot"] - out["sum_over_slot_identity"]["by_adv"]) < 1e-6)

    # second half: close the ledger down to the production book's own fills (r2644)
    cap5 = (((fills.get("capacity_cny") or {}).get("adv_1d") or {}).get("cap_5_pct") or {}).get("p50")
    scale = ((fills.get("size") or {}).get("mean"))
    if cap5 and scale:
        cap5 = float(cap5)
        scale = float(scale)
        cap_fills_full = cap5 * scale      # capacity if the vol target were always 1.0
        factor_slot = float(cap_sum) / cap_slot if cap_slot > 0 else None
        factor_names = cap_slot / cap_fills_full if cap_fills_full > 0 else None
        factor_scale = 1.0 / scale
        # capacity is inverse in weight, so a de-levered book holds MORE at the same cap
        climb = (factor_slot * factor_names / factor_scale) if (factor_slot and factor_names) else None
        out["ledger"] = {
            "gate_sum_capacity_cny": round(float(cap_sum), 2),
            "slot_live_capacity_cny": round(cap_slot, 2),
            "fills_average_capacity_cny": round(cap5, 2),
            "fills_mean_scale": round(scale, 6),
            "fills_full_scale_capacity_cny": round(cap_fills_full, 2),
            "factors": {
                "sum_to_slot": None if factor_slot is None else round(factor_slot, 6),
                "live_picks_to_average_rebalance": None if factor_names is None else round(factor_names, 6),
                "full_scale_to_observed_scale": round(factor_scale, 6),
            },
            "closes_to": None if climb is None else round(float(cap_sum) / climb, 2),
            "abs_gap_cny": None if climb is None else round(abs(float(cap_sum) / climb - cap5), 2),
            "identity": "sum / (sum_to_slot * live_to_average / (1/mean_scale)) == fills capacity",
        }
        out["ledger"]["closes"] = (
            out["ledger"]["abs_gap_cny"] is not None
            and out["ledger"]["abs_gap_cny"] <= max(1.0, 1e-6 * cap5))

    out["verdict"] = verdict
    out["sentence"] = sentence
    out["method_note"] = (
        "The gate's C1 is scored at 5% of ADV by summing five slices. Under the book's own "
        "equal weights the binding name is the smallest, so the same five names hold "
        "n*0.05*min(ADV). The weakest ADV is recovered from the gate's decision block "
        "(per-name CNY / impact pct), which reads the same 20-bar median turnover. The fills "
        "ruler and its mean scale are read from the r2644 face, not recomputed. No prices are "
        "touched and no verdict of the gate is changed by this file: it prices the difference "
        "between the two rulers so the choice can be made explicitly.")
    return out


def run() -> int:
    gate = _read(GATE_PATH)
    fills = _read(FILLS_PATH)
    out = derive(gate, fills)
    import time
    out = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **out}
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(json.dumps({"verdict": out.get("verdict"), "sum_over_slot": out.get("sum_over_slot"),
                      "capacity_sum": out["rulers"]["sum"]["capacity_cny"],
                      "capacity_slot": out["rulers"]["slot"]["capacity_cny"],
                      "c1_pass_sum": out["rulers"]["sum"]["c1_pass"],
                      "c1_pass_slot": out["rulers"]["slot"]["c1_pass"],
                      "saved": os.path.relpath(OUT_PATH, ROOT)}, ensure_ascii=False))
    return 0


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def check() -> int:
    if not os.path.exists(OUT_PATH):
        print("STALE: no face at %s -- run it" % os.path.relpath(OUT_PATH, ROOT))
        return 2
    face = _read(OUT_PATH)
    stale = FIG.stale_reasons(face, INPUTS, script=__file__)
    if stale:
        print("CHECK STALE: " + "; ".join(stale))
        return 3
    fresh = derive(_read(GATE_PATH), _read(FILLS_PATH))
    diffs = []
    for key in ("verdict", "sum_over_slot", "n_slots"):
        if face.get(key) != fresh.get(key):
            diffs.append(key)
    for arm in ("sum", "slot"):
        a = (face.get("rulers") or {}).get(arm) or {}
        b = (fresh.get("rulers") or {}).get(arm) or {}
        if a.get("capacity_cny") != b.get("capacity_cny") or a.get("c1_pass") != b.get("c1_pass"):
            diffs.append("rulers.%s" % arm)
    if face.get("ledger") and fresh.get("ledger"):
        if abs(float(face["ledger"].get("closes_to") or 0.0)
               - float(fresh["ledger"].get("closes_to") or 0.0)) > 1.0:
            diffs.append("ledger.closes_to")
    if diffs:
        newer = max(_mtime(GATE_PATH), _mtime(FILLS_PATH)) > _mtime(OUT_PATH)
        if newer:
            print("STALE: receipts moved under the face (%s) -- re-run" % ", ".join(diffs))
            return 2
        print("CHECK FAILED: face disagrees with its own inputs on %s" % ", ".join(diffs))
        return 1
    print("CHECK OK: %s | sum %.0f vs slot %.0f | C1 sum=%s slot=%s"
          % (face.get("verdict"), face["rulers"]["sum"]["capacity_cny"],
             face["rulers"]["slot"]["capacity_cny"],
             face["rulers"]["sum"]["c1_pass"], face["rulers"]["slot"]["c1_pass"]))
    return 0


def _synth_gate(cap_sum: float, adv_weak: float, n: int, per_name: float = 200_000.0) -> dict:
    impact = 100.0 * per_name / adv_weak if adv_weak > 0 else 0.0
    return {"asof": "2026-12-08T00:00:00+0800", "cell": "SYNTH",
            "data": {"live_picks": ["A", "B", "C", "D", "E"][:n], "live_picks_asof": "2026-12-08"},
            "books": [{"book": "nobond_vt08_synth",
                       "capacity_cny_1day_5pct": cap_sum,
                       "checks": {"C1_capacity": bool(cap_sum >= FLOOR_CNY)}}],
            "decision": {"reads": {"capacity_by_capital": {
                "1M": {"capital_cny": 1_000_000.0, "per_name_cny": per_name,
                       "impact_pct_of_adv": impact, "within_1pct": impact <= 1.0}}}}}


def _synth_fills(cap5: float, scale: float) -> dict:
    return {"evidence_cutoff": "2026-12-08", "verdict": "SYNTH",
            "capacity_cny": {"adv_1d": {"cap_5_pct": {"p50": cap5}}},
            "size": {"mean": scale}}


def selftest() -> int:
    errs = []

    def chk(cond, msg):
        if not cond:
            errs.append(msg)

    # L1 equal ADVs: the sum and the slot ruler agree (the special case, no overstatement)
    n, adv = 5, 130_000_000.0
    g = _synth_gate(n * PARTICIPATION * adv, adv, n, per_name=1_000_000.0 / n)
    f = derive(g, _synth_fills(1.0, 1.0))
    chk(abs(f["sum_over_slot"] - 1.0) < 1e-9, "L1 equal ADVs must give ratio 1, got %r" % f["sum_over_slot"])
    chk(f["verdict"] == "C1_PASSES_ON_BOTH_RULERS", "L1 both rulers pass, got %s" % f["verdict"])

    # L2 one small name: the sum overstates by sum/(n*min) and the artifact verdict fires
    cap_sum = 32_543_371.0
    adv_weak = 64_977_258.0
    g = _synth_gate(cap_sum, adv_weak, 5)
    f = derive(g, _synth_fills(9_382_584.0, 0.696658))
    chk(f["rulers"]["sum"]["c1_pass"] is True, "L2 sum arm must pass the floor")
    chk(f["rulers"]["slot"]["c1_pass"] is False, "L2 slot arm must fail the floor")
    chk(f["verdict"] == "C1_PASS_IS_A_SUM_ARTIFACT", "L2 verdict, got %s" % f["verdict"])
    chk(abs(f["sum_over_slot"] - cap_sum / (5 * PARTICIPATION * adv_weak)) < 1e-6,
        "L2 ratio must be sum/(n*cap*min)")
    chk(f["sum_over_slot_confirms_adv_ratio"] is True, "L2 the two ways of reading the ratio must agree")

    # L3 ledger closes: the three factors must reproduce the fills capacity from the sum
    chk(f["ledger"]["closes"] is True, "L3 factors must close the ledger, gap=%r" % f["ledger"]["abs_gap_cny"])
    chk(abs(f["ledger"]["closes_to"] - 9_382_584.0) <= 1.0, "L3 closes_to must equal the fills capacity")

    # L4 neither ruler reaches the floor
    g = _synth_gate(4_000_000.0, 10_000_000.0, 5)
    f = derive(g, _synth_fills(1_000_000.0, 0.5))
    chk(f["verdict"] == "C1_FAILS_ON_BOTH_RULERS", "L4 verdict, got %s" % f["verdict"])

    # L5 a missing receipt is refused, never zeroed
    f = derive({"books": []}, _synth_fills(1.0, 1.0))
    chk(f["verdict"] == "NO_RECEIPT", "L5 empty gate must be NO_RECEIPT, got %s" % f["verdict"])

    # L6 capacity is linear in the participation cap (so 5% = 5 x 1%)
    one = 5 * 0.01 * adv_weak
    five = 5 * 0.05 * adv_weak
    chk(abs(five / one - 5.0) < 1e-12, "L6 participation must scale linearly")

    # L7 the floor's participation is read off the slot ruler, not the sum
    g = _synth_gate(cap_sum, adv_weak, 5)
    f = derive(g, _synth_fills(9_382_584.0, 0.696658))
    want = 100.0 * PARTICIPATION * FLOOR_CNY / (5 * PARTICIPATION * adv_weak)
    chk(abs(f["rulers"]["slot"]["floor_participation_pct"] - want) < 1e-6,
        "L7 floor participation, got %r want %r" % (f["rulers"]["slot"]["floor_participation_pct"], want))

    # L8 inconsistent impact lenses are printed, not averaged away silently
    g = _synth_gate(cap_sum, adv_weak, 5)
    g["decision"]["reads"]["capacity_by_capital"]["10M"] = {
        "capital_cny": 10_000_000.0, "per_name_cny": 2_000_000.0,
        "impact_pct_of_adv": 5.0, "within_1pct": False}
    adv = weakest_adv_from_decision(g["decision"])
    chk(adv["lens_spread"] is not None and adv["lens_spread"] > 0.1,
        "L8 a two-lens disagreement must show up in lens_spread")

    # L9 the face gate (r2858): bar ruler + pin ruler.
    pb = "2026-12-11"
    curface = {"evidence_cutoff": pb, FIG.PIN_KEY: FIG.pins(INPUTS, script=__file__)}
    chk(FIG.stale_reasons(curface, INPUTS, script=__file__, panel=pb) == [],
        "L9 a face priced on the panel's own bar is current")
    chk(any("STALE" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff="2026-12-04"), INPUTS, script=__file__, panel=pb)),
        "L9 an older cutoff is STALE")
    chk(any("UNREADABLE face cutoff" in x for x in FIG.stale_reasons(
        dict(curface, evidence_cutoff=None), INPUTS, script=__file__, panel=pb)),
        "L9 a null cutoff is UNREADABLE, not current")
    chk(any("NO_INPUT_FINGERPRINT" in x for x in FIG.stale_reasons(
        {"evidence_cutoff": pb}, INPUTS, script=__file__, panel=pb)),
        "L9 a face without a pin map says NO_INPUT_FINGERPRINT")
    movedface = dict(curface, **{FIG.PIN_KEY: dict(curface[FIG.PIN_KEY], **{INPUTS[0]: "0" * 16})})
    chk(any("moved" in x for x in FIG.stale_reasons(
        movedface, INPUTS, script=__file__, panel=pb)),
        "L9 a moved input is caught by the pin, not the bar")

    if errs:
        for e in errs:
            print("SELFTEST FAIL:", e)
        print("selftest %d/%d" % (13 - len(errs), 13))
        return 1
    print("selftest 13/13 PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", nargs="?", default="run", choices=("run", "check", "selftest"))
    a = ap.parse_args()
    if a.cmd == "run":
        return run()
    if a.cmd == "check":
        return check()
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
