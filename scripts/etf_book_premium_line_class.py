"""Is the premium swap's 3.0 pp line the same ruler for every asset class?

r1773 turned "stretched" into one number: a leg paying more than 3.0 pp over its own
basket must find a same-class twin at least 1.0 pp cheaper, or it is not swapped. The
number was read off domestic equity funds, where the premium is a rounding error. The
line was then applied to every class the ticket can hold -- including the cross-border
complex, where the premium is a standing condition rather than a mispricing.

This face audits that one parameter and nothing else. It re-prices no ticket, re-derives
no road and imports the arc's own class cut (`etf_asset_class.classify`) instead of
re-inventing it:

  * for every asset class in `data/fund_premium/panel/panel.csv` (price / disclosed NAV,
    dividend- and calendar-adjusted already by the builder), report the class's own
    premium distribution, the share of its observations that cross the published 3.0 pp
    line, and the line that would flag the same RATE (its own p95);
  * apply both rulers to the legs of the current ticket: the published absolute line,
    and the leg's class line;
  * print the money each reading is arguing about (the ticket's own `premium_cny`, read
    from the published face, never re-multiplied here).

The verdict is about the RULER, not about the book:

    CLASS_LINE_MISMATCH   some class's own p95 sits more than MISMATCH_PP away from the
                          published line -- one number cannot mean the same thing in two
                          classes
    LINES_AGREE           every class's p95 is inside MISMATCH_PP of the published line

and, separately, whether today's flag survives calibration:

    TODAY_FLAG_SURVIVES_CALIBRATION / TODAY_FLAG_IS_CLASS_NOISE

What this face refuses to do: it does not decide whether a premium reverts (that is
`etf_book_premium_choice`'s break-even probability and `etf_book_premium_persistence`'s
standing-level test), and it does not re-price a road in CNY. It only asks whether the
threshold that triggers the whole branch is calibrated per class.

Boundaries stated rather than hidden: the panel covers 48 funds x 2020-01-02..2026-09-24
(not the 1,545-name pricing universe), so a class line is a reading of the funds whose
disclosed NAV history exists, and a class with fewer than MIN_SYMBOLS funds or MIN_OBS
rows is printed UNCALIBRATED instead of being given a line. The ticket session
(2026-12-04) is later than the panel's last row; the panel calibrates the LINE, the
session snapshot supplies today's reading, and the two are never mixed.

    python scripts/etf_book_premium_line_class.py run
    python scripts/etf_book_premium_line_class.py --check
    python scripts/etf_book_premium_line_class.py --selftest
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.etf_asset_class import classify  # noqa: E402

PANEL = os.path.join(ROOT, "data", "fund_premium", "panel", "panel.csv")
SNAP_DIR = os.path.join(ROOT, "data", "etf_premium", "snap")
PUBLISHED_FACE = os.path.join(ROOT, "results", "etf_book_premium_choice.json")
NAV_HISTORY = os.path.join(ROOT, "data", "etf_premium", "nav_history")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_premium_line_class.json")

# ---- frozen before the read -------------------------------------------------------
PUBLISHED_LINE_PP = 3.0     # r1773's absolute line, the parameter under audit
CALIB_QUANTILE = 0.95       # "same flag rate" == the class's own 95th percentile
MIN_OBS = 250               # a class needs this many rows to be given a line
MIN_SYMBOLS = 3             # ... and this many funds, so one fund is not a class
MISMATCH_PP = 1.0           # a class line this far from 3.0 pp is a different ruler
WORDS_RULER = ("CLASS_LINE_MISMATCH", "LINES_AGREE")
WORDS_TODAY = ("TODAY_FLAG_SURVIVES_CALIBRATION", "TODAY_FLAG_IS_CLASS_NOISE")


def _load_panel():
    df = pd.read_csv(PANEL)
    need = {"date", "code", "premium_adj"}
    missing = need - set(df.columns)
    if missing:
        raise SystemExit("panel is missing columns: %s" % sorted(missing))
    df["code"] = df["code"].astype(str)
    df["premium"] = pd.to_numeric(df["premium_adj"], errors="coerce")
    df = df.dropna(subset=["premium"])
    known = classify(sorted(df["code"].unique()))
    df["cls"] = df["code"].map(lambda c: known.get(c))
    return df[df["cls"].notna()].copy()


def class_table(df):
    """Per class: distribution, crossing rate, and the line that would keep the rate."""
    out = {}
    for cls, sub in df.groupby("cls"):
        p = sub["premium"].to_numpy()
        n_syms = int(sub["code"].nunique())
        row = {
            "n_rows": int(len(p)),
            "n_symbols": n_syms,
            "median_pp": round(float(np.median(p)) * 100.0, 4),
            "p90_pp": round(float(np.quantile(p, 0.90)) * 100.0, 4),
            "p95_pp": round(float(np.quantile(p, CALIB_QUANTILE)) * 100.0, 4),
            "p99_pp": round(float(np.quantile(p, 0.99)) * 100.0, 4),
            "share_over_published_line": round(float((p > PUBLISHED_LINE_PP / 100.0).mean()), 6),
            "first_date": str(sub["date"].min()),
            "last_date": str(sub["date"].max()),
        }
        calibrated = n_syms >= MIN_SYMBOLS and len(p) >= MIN_OBS
        row["state"] = "CALIBRATED" if calibrated else "UNCALIBRATED"
        row["line_pp"] = row["p95_pp"] if calibrated else None
        row["distance_from_published_pp"] = (
            round(row["p95_pp"] - PUBLISHED_LINE_PP, 4) if calibrated else None)
        out[cls] = row
    return out


def ruler_verdict(table):
    calibrated = {c: r for c, r in table.items() if r["state"] == "CALIBRATED"}
    if not calibrated:
        return "NO_CALIBRATED_CLASS", {"calibrated_classes": 0}
    off = {c: r["distance_from_published_pp"] for c, r in calibrated.items()
           if abs(r["distance_from_published_pp"]) > MISMATCH_PP}
    detail = {
        "calibrated_classes": len(calibrated),
        "off_by_more_than_%.1fpp" % MISMATCH_PP: off,
        "widest_distance_pp": max(abs(v) for v in
                                  [r["distance_from_published_pp"] for r in calibrated.values()]),
    }
    return ("CLASS_LINE_MISMATCH" if off else "LINES_AGREE"), detail


def _load_snapshot(session):
    path = os.path.join(SNAP_DIR, "%s.csv" % session)
    if not os.path.exists(path):
        return None, None
    snap = pd.read_csv(path)
    snap["code"] = snap["code"].astype(str)
    prem = {}
    for _, row in snap.iterrows():
        v = pd.to_numeric([row.get("premium_pct")], errors="coerce")[0]
        if pd.notna(v):
            prem[row["code"]] = float(v)          # percent, as published
    return prem, path


def today_legs(face, table, snapshot):
    """Both rulers on the current ticket's legs. premium_pct is a PERCENT, never a fraction."""
    rows = []
    for leg in face.get("legs") or []:
        sym = str(leg.get("symbol"))
        cls = leg.get("class")
        prem_pct = leg.get("premium_pct")
        if prem_pct is None and snapshot:
            prem_pct = snapshot.get(sym)
        info = table.get(cls) or {}
        line = info.get("line_pp")
        flagged_pub = bool(leg.get("stretched"))
        flagged_cal = (prem_pct is not None and line is not None
                       and float(prem_pct) > float(line))
        # r2571: 1 pp of premium on this leg is worth amount/100 CNY by construction
        # (premium_cny = premium_pct/100 * amount), so the excess arithmetic never divides
        # by a premium that sits near zero.  The excess above a line is the part of the
        # premium the two rulers actually argue about: the part under both lines is paid
        # whichever ruler you believe.
        amt = leg.get("amount_cny")
        cny_per_pp = round(float(amt) / 100.0, 6) if amt else None
        excess_pub = (max(0.0, float(prem_pct) - PUBLISHED_LINE_PP)
                      if prem_pct is not None else None)
        excess_cls = (max(0.0, float(prem_pct) - float(line))
                      if (prem_pct is not None and line is not None) else None)
        rows.append({
            "symbol": sym,
            "class": cls,
            "premium_pp": round(float(prem_pct), 4) if prem_pct is not None else None,
            "class_line_pp": line,
            "class_state": info.get("state"),
            "flagged_published": flagged_pub,
            "flagged_calibrated": flagged_cal if line is not None else None,
            "agreement": ("AGREE" if (line is not None and flagged_pub == flagged_cal)
                          else "RULERS_DISAGREE" if line is not None else "UNCALIBRATED"),
            "premium_cny": leg.get("premium_cny"),
            "amount_cny": amt,
            "cny_per_pp": cny_per_pp,
            "excess_over_published_pp": (round(excess_pub, 4) if excess_pub is not None else None),
            "excess_over_class_pp": (round(excess_cls, 4) if excess_cls is not None else None),
            "excess_cny_published": (round(excess_pub * cny_per_pp, 2)
                                     if (excess_pub is not None and cny_per_pp) else None),
            "excess_cny_class": (round(excess_cls * cny_per_pp, 2)
                                 if (excess_cls is not None and cny_per_pp) else None),
            "published_verdict": leg.get("verdict"),
        })
    return rows


def ruler_bill(legs):
    """What each ruler says the ticket's premium bill is, in CNY.

    The published absolute line calls a leg stretched above 3.0 pp; the class line calls it
    stretched above its own class p95.  Only the part above the line belongs to the ruling --
    so the bill is summed over `max(0, premium - line)`, never over the whole premium, and a
    leg whose class has no line is listed rather than quietly counted as zero.
    """
    paid = 0.0
    above_pub = 0.0
    above_cls = 0.0
    uncalibrated = []
    for r in legs:
        if r["premium_cny"] is not None:
            paid += float(r["premium_cny"])
        if r["excess_cny_published"] is not None:
            above_pub += float(r["excess_cny_published"])
        if r["excess_cny_class"] is not None:
            above_cls += float(r["excess_cny_class"])
        elif r["premium_pp"] is not None:
            uncalibrated.append(r["symbol"])
    if not legs:
        word = "NO_TICKET"
    elif uncalibrated:
        word = "CLASS_BILL_PARTIAL_UNMEASURED"
    elif above_pub > 0 and above_cls == 0:
        word = "CLASS_RULER_RETIRES_THE_WHOLE_BILL"
    elif abs(above_pub - above_cls) < 0.01:
        word = "BOTH_RULERS_BILL_THE_SAME"
    else:
        word = "CLASS_RULER_KEEPS_PART_OF_THE_BILL"
    return word, {
        "cny_paid_total": round(paid, 2),
        "cny_above_published_line": round(above_pub, 2),
        "cny_above_class_line": round(above_cls, 2),
        "cny_the_rulers_argue_about": round(above_pub - above_cls, 2),
        "legs_with_no_class_line": uncalibrated,
        "how_to_read": ("cny_paid_total is what the ticket pays in premium; the bill a ruler "
                        "owns is only the part above its own line. The difference between the "
                        "two bills is the money the calibration moves -- not the whole premium."),
    }


def today_verdict(legs):
    dis = [r for r in legs if r["agreement"] == "RULERS_DISAGREE"]
    money = sum(abs(r["premium_cny"] or 0.0) for r in dis
                if r["flagged_published"] and not r["flagged_calibrated"])
    if not dis:
        return "TODAY_FLAG_SURVIVES_CALIBRATION", {
            "disagreeing_legs": 0, "cny_argued_by_the_disagreement": 0.0}
    return "TODAY_FLAG_IS_CLASS_NOISE", {
        "disagreeing_legs": len(dis),
        "disagreeing_symbols": [r["symbol"] for r in dis],
        "cny_argued_by_the_disagreement": round(money, 2),
        "cny_argued_note": ("this is the WHOLE premium on the cleared leg, a sizing figure; "
                            "the money the ruling owns is its excess over the line -- see "
                            "ruler_bill.cny_the_rulers_argue_about"),
        "how_to_read": ("the published absolute line flags this leg and the leg's own class "
                        "line does not: the branch was triggered by a level that is ordinary "
                        "for its class, not by a mispricing this face can prove"),
    }


_PRICE_CACHE = {}


def _pricing_panel():
    """The arc's own price panel (1,545-name close), built once per process."""
    if "close" not in _PRICE_CACHE:
        from scripts import etf_composite_pf as F      # imported lazily: ~60s build
        close, _open, _amt, _feats = F.build_panel()
        _PRICE_CACHE["close"] = close
    return _PRICE_CACHE["close"]


def own_history_reading(sym):
    """Independent second reading: the fund's own premium history, p95 (nav_history only)."""
    path = os.path.join(NAV_HISTORY, "%s.csv" % sym)
    if not os.path.exists(path):
        return {"symbol": sym, "state": "NO_NAV_HISTORY"}
    nav = pd.read_csv(path, parse_dates=["date"]).set_index("date")["nav"]
    close_all = _pricing_panel()
    if sym not in close_all.columns:
        return {"symbol": sym, "state": "NO_PRICE_SERIES",
                "note": "nav history exists but the pricing panel has no column for it"}
    close = close_all[sym].dropna()
    joined = pd.concat([close.rename("px"), nav.rename("nav")], axis=1, join="inner").dropna()
    if len(joined) < MIN_OBS:
        return {"symbol": sym, "state": "THIN", "n_obs": int(len(joined))}
    prem = joined["px"] / joined["nav"] - 1.0
    return {
        "symbol": sym,
        "state": "MEASURED",
        "n_obs": int(len(prem)),
        "first_date": str(prem.index[0].date()),
        "last_date": str(prem.index[-1].date()),
        "median_pp": round(float(prem.median()) * 100.0, 4),
        "p95_pp": round(float(prem.quantile(CALIB_QUANTILE)) * 100.0, 4),
        "share_over_published_line": round(float((prem > PUBLISHED_LINE_PP / 100.0).mean()), 6),
    }


def build():
    df = _load_panel()
    table = class_table(df)
    word, detail = ruler_verdict(table)
    face_path = PUBLISHED_FACE
    face = {}
    if os.path.exists(face_path):
        with open(face_path, encoding="utf-8") as f:
            face = json.load(f)
    session = face.get("as_of") or face.get("evidence_cutoff")
    snapshot, snap_path = _load_snapshot(session) if session else (None, None)
    legs = today_legs(face, table, snapshot) if face else []
    tword, tdetail = today_verdict(legs) if legs else ("NO_TICKET", {})
    flagged = [r for r in legs if r["flagged_published"]]
    own = [own_history_reading(r["symbol"]) for r in flagged]
    bword, bdetail = ruler_bill(legs)
    payload = {
        "face": "etf_book_premium_line_class",
        "evidence_cutoff": str(df["date"].max()),
        "panel": {"path": os.path.relpath(PANEL, ROOT).replace("\\", "/"),
                  "rows": int(len(df)),
                  "symbols": int(df["code"].nunique()),
                  "first_date": str(df["date"].min()),
                  "last_date": str(df["date"].max()),
                  "premium_column": "premium_adj (dividend/calendar adjusted by the builder)"},
        "criteria": {
            "published_line_pp": PUBLISHED_LINE_PP,
            "calib_quantile": CALIB_QUANTILE,
            "min_obs": MIN_OBS,
            "min_symbols": MIN_SYMBOLS,
            "mismatch_pp": MISMATCH_PP,
            "frozen_words": {"ruler": list(WORDS_RULER), "today": list(WORDS_TODAY)},
        },
        "classes": table,
        "ruler_verdict": word,
        "ruler_detail": detail,
        "ticket": {
            "session": session,
            "source_face": os.path.relpath(face_path, ROOT).replace("\\", "/")
            if os.path.exists(face_path) else None,
            "snapshot": os.path.relpath(snap_path, ROOT).replace("\\", "/") if snap_path else None,
            "legs": legs,
            "flagged_legs_published": len(flagged),
            "flagged_legs_calibrated": sum(1 for r in legs if r["flagged_calibrated"]),
        },
        "today_verdict": tword,
        "today_detail": tdetail,
        "ruler_bill_verdict": bword,
        "ruler_bill": bdetail,
        "flagged_leg_own_history": own,
        "honest": [
            "the panel is 48 funds, not the 1,545-name pricing universe: a class line is a "
            "reading of the funds whose disclosed NAV history exists",
            "the panel ends before the ticket session; it calibrates the LINE and never "
            "supplies today's reading",
            "no premium reversion is measured here -- whether a premium converges is "
            "etf_book_premium_choice's break-even and etf_book_premium_persistence's job",
            "a class below min_symbols/min_obs is printed UNCALIBRATED, not given a line",
        ],
    }
    return payload


def run(out_path=OUT_JSON):
    payload = build()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(json.dumps({"ruler_verdict": payload["ruler_verdict"],
                      "today_verdict": payload["today_verdict"],
                      "classes": {c: (r["p95_pp"], r["line_pp"], r["share_over_published_line"])
                                  for c, r in payload["classes"].items()},
                      "out": os.path.relpath(out_path, ROOT)}, ensure_ascii=False, indent=1))
    return payload


def check(out_path=OUT_JSON):
    if not os.path.exists(out_path):
        print("face missing: no published face at %s" % out_path)
        return 3
    with open(out_path, encoding="utf-8") as f:
        pub = json.load(f)
    now = build()
    # r1345: a face whose INPUTS advanced is STALE (a rebuild is the repair); a face whose
    # own arithmetic moved on the same inputs is INCONSISTENT (a rebuild would be laundering).
    stale = []
    if pub.get("evidence_cutoff") != now.get("evidence_cutoff"):
        stale.append("panel advanced %s -> %s" % (pub.get("evidence_cutoff"),
                                                  now.get("evidence_cutoff")))
    if (pub.get("ticket") or {}).get("session") != (now.get("ticket") or {}).get("session"):
        stale.append("ticket session %s -> %s" % ((pub.get("ticket") or {}).get("session"),
                                                  (now.get("ticket") or {}).get("session")))
    if stale:
        print("STALE: " + "; ".join(stale))
        return 2
    problems = []
    if pub.get("ruler_verdict") != now.get("ruler_verdict"):
        problems.append("ruler verdict %s -> %s" % (pub.get("ruler_verdict"),
                                                     now.get("ruler_verdict")))
    if pub.get("today_verdict") != now.get("today_verdict"):
        problems.append("today verdict %s -> %s" % (pub.get("today_verdict"),
                                                    now.get("today_verdict")))
    if pub.get("ruler_bill_verdict") != now.get("ruler_bill_verdict"):
        problems.append("ruler bill verdict %s -> %s" % (pub.get("ruler_bill_verdict"),
                                                         now.get("ruler_bill_verdict")))
    if (pub.get("ruler_bill") or {}).get("cny_above_class_line") != \
            (now.get("ruler_bill") or {}).get("cny_above_class_line"):
        problems.append("class bill %s -> %s"
                        % ((pub.get("ruler_bill") or {}).get("cny_above_class_line"),
                           (now.get("ruler_bill") or {}).get("cny_above_class_line")))
    for cls, row in now["classes"].items():
        was = (pub.get("classes") or {}).get(cls) or {}
        if was.get("p95_pp") != row["p95_pp"]:
            problems.append("%s p95 %s -> %s" % (cls, was.get("p95_pp"), row["p95_pp"]))
        if was.get("line_pp") != row["line_pp"]:
            problems.append("%s line %s -> %s" % (cls, was.get("line_pp"), row["line_pp"]))
    if (pub.get("ticket") or {}).get("legs") != (now.get("ticket") or {}).get("legs"):
        problems.append("ticket legs moved on the same session")
    if problems:
        print(json.dumps({"ok": False, "problems": problems}, ensure_ascii=False, indent=1))
        return 1
    print(json.dumps({"ok": True, "problems": []}, ensure_ascii=False, indent=1))
    return 0


# ---- selftest ---------------------------------------------------------------------
def selftest():
    legs = 0

    def chk(cond, msg):
        nonlocal legs
        legs += 1
        if not cond:
            raise AssertionError("L%d %s" % (legs, msg))

    # L1 the published line reproduces the ticket's own flag count (identity, not a re-read)
    face = json.load(open(PUBLISHED_FACE, encoding="utf-8"))
    pub_stretched = [l for l in face.get("legs") or [] if l.get("stretched")]
    chk(len(pub_stretched) == (face.get("totals") or {}).get("stretched_legs"),
        "stretched count must equal the face's own total")

    # L2 units: the face prints premium in PERCENT, the panel in fractions. A leg whose
    # premium is 7.2 must not be compared against a line expressed as 0.03.
    # r2668: proved on a synthetic leg -- the old form indexed `pub_stretched[0]` and went
    # red with IndexError on a session where nothing crossed the 3 pp line.
    _syn0 = today_legs({"legs": [{"symbol": "AAA", "class": "eq", "premium_pct": 3.4,
                                 "stretched": True, "amount_cny": 10000.0}]},
                      {"eq": {"state": "CALIBRATED", "line_pp": 2.0}}, None)[0]
    chk(_syn0["premium_pp"] == 3.4 and _syn0["excess_over_published_pp"] == 0.4
        and _syn0["excess_over_class_pp"] == 1.4,
        "3.4 percent must stay 3.4 pp with pp-over-line excess: %s"
        % json.dumps(_syn0, ensure_ascii=False)[:160])
    # ... and every flagged leg on the live face follows that same percent ruler
    chk(all(float(l["premium_pct"]) > PUBLISHED_LINE_PP
            for l in pub_stretched if l.get("premium_pct") is not None),
        "a flagged leg must sit above the percent line: %s"
        % [(l.get("symbol"), l.get("premium_pct")) for l in pub_stretched])

    # L3 per-class quantiles are computed inside the class, never pooled
    syn = pd.DataFrame({"premium": np.concatenate([np.zeros(400), np.full(400, 0.10)]),
                        "cls": ["tight"] * 400 + ["wide"] * 400})
    t = class_table(syn.assign(code="S", date="2026-01-01"))
    chk(abs(t["tight"]["p95_pp"]) < 1e-9, "tight class p95 must be 0")
    chk(abs(t["wide"]["p95_pp"] - 10.0) < 1e-9, "wide class p95 must be 10pp")
    chk(t["tight"]["share_over_published_line"] == 0.0, "tight class must never cross 3pp")

    # L4 a thin or narrow class is UNCALIBRATED, not given a line from one fund
    thin = pd.DataFrame({"premium": np.full(100, 0.05), "cls": ["x"] * 100,
                         "code": ["A"] * 100, "date": "2026-01-01"})
    t2 = class_table(thin)
    chk(t2["x"]["state"] == "UNCALIBRATED" and t2["x"]["line_pp"] is None,
        "100 rows on 1 fund cannot be a class line")

    # L5 synthetic class line == published line -> rulers agree
    t3 = {"eq": {"state": "CALIBRATED", "p95_pp": 3.0, "distance_from_published_pp": 0.0}}
    word, _ = ruler_verdict(t3)
    chk(word == "LINES_AGREE", "equal lines must agree: %s" % word)
    t3["cx"] = {"state": "CALIBRATED", "p95_pp": 7.6, "distance_from_published_pp": 4.6}
    word2, det = ruler_verdict(t3)
    chk(word2 == "CLASS_LINE_MISMATCH" and "cx" in det["off_by_more_than_1.0pp"],
        "a 4.6pp gap must be named: %s" % det)

    # L6 today's legs read the LINE of the leg's CLASS, not of the leg
    table = {"eq": {"state": "CALIBRATED", "line_pp": 2.9},
             "cx": {"state": "CALIBRATED", "line_pp": 7.6}}
    fake_face = {"legs": [
        {"symbol": "AAA", "class": "eq", "premium_pct": 3.4, "stretched": True, "premium_cny": 10.0},
        {"symbol": "BBB", "class": "cx", "premium_pct": 7.2, "stretched": True, "premium_cny": 20.0},
    ]}
    rows = today_legs(fake_face, table, None)
    chk(rows[0]["flagged_calibrated"] is True, "3.4pp over a 2.9pp class line must flag")
    chk(rows[1]["flagged_calibrated"] is False, "7.2pp under a 7.6pp class line must not flag")
    chk(rows[1]["agreement"] == "RULERS_DISAGREE", "the disagreement must be printed")
    tw, td = today_verdict(rows)
    chk(tw == "TODAY_FLAG_IS_CLASS_NOISE", "disagreement -> %s" % tw)
    chk(abs(td["cny_argued_by_the_disagreement"] - 20.0) < 1e-9,
        "money at stake must be the leg the calibration clears: %s" % td)

    # L7 an uncalibrated class cannot clear a leg -- it is named, not silently passed
    rows2 = today_legs({"legs": [{"symbol": "CCC", "class": "misc", "premium_pct": 9.0,
                                  "stretched": True, "premium_cny": 5.0}]}, {}, None)
    chk(rows2[0]["agreement"] == "UNCALIBRATED" and rows2[0]["flagged_calibrated"] is None,
        "no line -> UNCALIBRATED, never False")
    tw2, _ = today_verdict(rows2)
    chk(tw2 == "TODAY_FLAG_SURVIVES_CALIBRATION",
        "an uncalibrated class must not be used to clear a flag")

    # L8 all legs agreeing -> survives word
    rows3 = today_legs({"legs": [{"symbol": "AAA", "class": "eq", "premium_pct": 3.4,
                                  "stretched": True, "premium_cny": 1.0}]}, table, None)
    tw3, _ = today_verdict(rows3)
    chk(tw3 == "TODAY_FLAG_SURVIVES_CALIBRATION", "agreement -> %s" % tw3)

    # L9 the real panel exists, is not empty, and its classes are the arc's own cut
    df = _load_panel()
    chk(len(df) > 10000, "panel must carry a real history: %d rows" % len(df))
    chk(df["cls"].nunique() >= 3, "at least three classes: %s" % sorted(df["cls"].unique()))
    lines = {c: r["line_pp"] for c, r in class_table(df).items() if r["line_pp"] is not None}
    chk(any(v is not None and v > PUBLISHED_LINE_PP + MISMATCH_PP for v in lines.values()),
        "the panel must contain at least one class whose line is far above 3pp: %s" % lines)

    # L10 flag rate ordering inside the measured panel: bond < equity < crossborder
    tb = class_table(df)
    if all(k in tb for k in ("bond", "equity", "crossborder")):
        chk(tb["bond"]["share_over_published_line"] <= tb["equity"]["share_over_published_line"],
            "bond must not cross the line more often than equity")
        chk(tb["equity"]["share_over_published_line"] <= tb["crossborder"]["share_over_published_line"],
            "equity must not cross the line more often than crossborder")

    # L10 a symbol with no NAV history is named, and the price panel is not built for it
    chk(own_history_reading("000000")["state"] == "NO_NAV_HISTORY",
        "no nav file -> NO_NAV_HISTORY, no panel build")

    # L11 the bill a ruler owns is the excess above ITS line, never the whole premium
    # (r2571: 159655 pays 6,210.21 CNY in premium, of which 3,625.03 sits above 3.0 pp --
    #  the whole premium is a sizing figure, the excess is what the ruling changes)
    rowsb = today_legs({"legs": [{"symbol": "ZZZ", "class": "cx", "premium_pct": 7.2,
                                  "premium_cny": 6210.0, "amount_cny": 86250.0,
                                  "stretched": True}]},
                       {"cx": {"state": "CALIBRATED", "line_pp": 7.6}}, None)
    rb = rowsb[0]
    chk(abs(rb["cny_per_pp"] - 862.5) < 1e-6, "1 pp of premium must be amount/100: %s"
        % rb["cny_per_pp"])
    chk(abs(rb["excess_cny_published"] - 3622.5) < 0.02,
        "the published bill must be the excess above 3.0pp: %s" % rb["excess_cny_published"])
    chk(rb["excess_cny_class"] == 0.0, "a premium under its class line owns no class bill")
    chk(rb["excess_cny_published"] < abs(rb["premium_cny"]),
        "the excess can never be mistaken for the whole premium")

    # L12 the two bills are printed apart and their difference is the money moved
    wb, db = ruler_bill(rowsb)
    chk(wb == "CLASS_RULER_RETIRES_THE_WHOLE_BILL", "bill word: %s" % wb)
    chk(abs(db["cny_the_rulers_argue_about"] - 3622.5) < 0.02,
        "difference of the two bills: %s" % db["cny_the_rulers_argue_about"])

    # L13 a leg whose class has no line is NAMED, never counted as a zero bill
    rowsu = today_legs({"legs": [{"symbol": "UUU", "class": "misc", "premium_pct": 9.0,
                                  "premium_cny": 900.0, "amount_cny": 10000.0,
                                  "stretched": True}]}, {}, None)
    wu, du = ruler_bill(rowsu)
    chk(wu == "CLASS_BILL_PARTIAL_UNMEASURED" and du["legs_with_no_class_line"] == ["UUU"],
        "an uncalibrated class must block the whole-bill claim: %s %s" % (wu, du))

    # L14 a premium under both lines bills nothing on either ruler -> one bill (zero), no money
    rowss = today_legs({"legs": [{"symbol": "SSS", "class": "eq", "premium_pct": 2.0,
                                  "premium_cny": 200.0, "amount_cny": 10000.0,
                                  "stretched": False}]},
                       {"eq": {"state": "CALIBRATED", "line_pp": 3.5}}, None)
    ws, ds = ruler_bill(rowss)
    chk(ws == "BOTH_RULERS_BILL_THE_SAME" and ds["cny_above_published_line"] == 0.0
        and ds["cny_above_class_line"] == 0.0,
        "2.0pp under both 3.0 and 3.5 bills nothing twice: %s %s" % (ws, ds))

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    if "--check" in args:
        return check()
    if not args or args[0] != "run":
        print(__doc__)
        return 2
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
