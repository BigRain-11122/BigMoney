"""Does the equity-alpha face stamp the bar it was cut at?

Why this exists (r2812, r2605 family): `scripts/etf_book_capital_yield.py`
re-derives its `equity_yield` from `results/etf_equity_alpha.json` and, when the
two numbers differ by more than 1e-12, prints `INPUT_DRIFT` -- a CHEK FAILED.
But the face it reads publishes NO `evidence_cutoff` / `generated` field, so the
downstream cross-check has nothing to compare cutoffs against: a panel that
advanced one bar (and therefore moved the equity CAGR by 0.01pp) is
indistinguishable from a regression in the arithmetic.  r1934 says a face whose
own cutoff moved must shout STALE (`CUTOFF_DIFFERS`), and r2605 says a publisher
with no cutoff field must not be judged `CHECK FAILED` at all -- it should say
`STALE_PANEL`.  This probe pins the missing-stamp fact so the next round has a
regression leg, and it prints the exact drift between the published yield and
the live input so the fix can be scoped.

Read-only: it never writes any face except its own evidence file
`results/etf_equity_alpha_face_stamp_probe.json`.
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EQ_FACE = os.path.join(ROOT, "results", "etf_equity_alpha.json")
CAP_FACE = os.path.join(ROOT, "results", "etf_book_capital_yield.json")
OUT = os.path.join(ROOT, "results", "etf_equity_alpha_face_stamp_probe.json")

STAMP_KEYS = ("evidence_cutoff", "generated", "asof", "cutoff")


def stamp_fields(face: dict) -> dict:
    """Which of the canonical stamp keys the face actually carries."""
    return {k: face.get(k) for k in STAMP_KEYS if k in face}


def equity_arm(face: dict) -> dict | None:
    for r in face.get("runs") or []:
        if r.get("label") == "equity_only":
            return r
    return None


def verdict(face: dict, cap: dict | None) -> dict:
    """Classify the missing-stamp fact and the drift it feeds downstream."""
    stamps = stamp_fields(face)
    arm = equity_arm(face) or {}
    cal = arm.get("caliber") or {}
    live = cal.get("entry_lag1_cagr")
    if live is None:
        live = arm.get("cagr")
    published = None
    cap_cutoff = None
    if isinstance(cap, dict):
        published = ((cap.get("book") or {}).get("equity_yield"))
        cap_cutoff = cap.get("evidence_cutoff")
    drift = None
    if live is not None and published is not None:
        drift = round(float(live) - float(published), 9)

    if not stamps:
        word = "FACE_HAS_NO_STAMP"
        why = (
            "the equity-alpha face publishes no evidence_cutoff/generated field, "
            "so scripts/etf_book_capital_yield.py cross_check() cannot tell "
            "'panel advanced one bar' from 'the arithmetic regressed'; it "
            "compares the two numbers first and prints INPUT_DRIFT (CHECK FAILED). "
            "r1934: a moved cutoff must shout CUTOFF_DIFFERS; r2605: a publisher "
            "with no cutoff field must read STALE_PANEL, never CHECK FAILED."
        )
        prescription = [
            "etf_equity_alpha.py: stamp the written face with its panel session",
            "etf_book_capital_yield.py check(): test the input fingerprints BEFORE "
            "the numeric drifts, so a rebuilt input reads STALE and the chain pays "
            "its own 0.1s rebuild",
        ]
    else:
        word = "FACE_IS_STAMPED"
        # r2813: the stamp exists; what the reader now needs is whether the two faces
        # agree on the number, so the evidence file never repeats a fix that is already in.
        why = (
            "the face is stamped with the session it ends on; the downstream check can "
            "now name a moved bar (STALE) instead of printing INPUT_DRIFT. The drift "
            "printed above is the live gap between the rebuilt equity arm and the "
            "published capital-yield face -- 0.0 means the rebuild already caught up."
        )
        prescription = [
            "none: keep the stamp deterministic (no wall-clock field, or every "
            "downstream copy would read stale without a bar moving)",
        ]
    return {
        "verdict": word,
        "stamp_fields_present": stamps,
        "equity_only_entry_lag1_cagr": live,
        "capital_yield_published_equity_yield": published,
        "drift_lag1_minus_published": drift,
        "capital_yield_evidence_cutoff": cap_cutoff,
        "why": why,
        "prescription": prescription,
    }


def selftest() -> int:
    """Prove the classifier on faces whose right answer is known."""
    bad = []
    # A face with no stamp at all must read FACE_HAS_NO_STAMP.
    f1 = {"runs": [{"label": "equity_only", "caliber": {"entry_lag1_cagr": 0.1233}}]}
    cap1 = {"evidence_cutoff": "2026-12-09", "book": {"equity_yield": 0.1234}}
    v1 = verdict(f1, cap1)
    if v1["verdict"] != "FACE_HAS_NO_STAMP":
        bad.append("unstamped face -> %s" % v1["verdict"])
    if v1["drift_lag1_minus_published"] != -0.0001:
        bad.append("drift -> %r (want -0.0001)" % v1["drift_lag1_minus_published"])
    # A stamped face must read FACE_IS_STAMPED.
    f2 = dict(f1)
    f2["evidence_cutoff"] = "2026-12-11"
    if verdict(f2, cap1)["verdict"] != "FACE_IS_STAMPED":
        bad.append("stamped face misread")
    # A missing capital face must not crash and must not invent a drift.
    v3 = verdict(f1, None)
    if v3["drift_lag1_minus_published"] is not None:
        bad.append("drift invented without a published value")
    print("ETF-EQUITY-ALPHA-STAMP selftest: %d/3 OK" % (3 - len(bad)))
    for b in bad:
        print("  FAIL", b)
    return 0 if not bad else 3


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if "--selftest" in argv:
        return selftest()
    if not os.path.exists(EQ_FACE):
        print("MISSING", EQ_FACE)
        return 2
    try:
        face = json.load(io.open(EQ_FACE, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print("UNREADABLE", e)
        return 2
    cap = None
    if os.path.exists(CAP_FACE):
        try:
            cap = json.load(io.open(CAP_FACE, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cap = None
    out = verdict(face, cap)
    out["generated_by"] = "scripts/etf_equity_alpha_face_stamp_probe.py"
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(json.dumps({k: out[k] for k in
                      ("verdict", "equity_only_entry_lag1_cagr",
                       "capital_yield_published_equity_yield",
                       "drift_lag1_minus_published")},
                     ensure_ascii=False))
    print("evidence ->", os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
