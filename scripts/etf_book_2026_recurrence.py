#!/usr/bin/env python
"""Calendar-year recurrence check: can the book's best year be replayed?

r1435 left one question open -- half of the adopted book's net growth is supplied
by 2025 (+43.06pp, 52.8% of net); the useful question is whether that year can
repeat, not when it happened.  2026 is the first forward year that can answer it,
and this face is the answer sheet.

Three readings, nothing else:
  1. 2026: the book against the same-pool equal-weight benchmark (same bars)
  2. the year gate's own caliber re-read off the same year table, with 2026 in
     and out (etf_book_year_caliber.calibers -- the ruler, not a new one)
  3. what held 2026 up: asset sleeves / average vol-target scale / decisions

This face writes a NEW file (results/etf_book_2026_recurrence.json); it never
overwrites the published year attribution.  A round that reads CONTENTION lands
new files only (r1907), so the older face on disk stays exactly as it was.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import etf_composite_pf as E  # noqa: E402
import etf_equity_alpha as A  # noqa: E402
import etf_robust_pf as R  # noqa: E402
import etf_book_year_attribution as Y  # noqa: E402
import etf_book_year_caliber as C  # noqa: E402

OUT = os.path.join(ROOT, "results", "etf_book_2026_recurrence.json")
# r2762: this face had no stale arm -- check() re-read the arithmetic only, so a face
# frozen at 2026-12-09 read PASS forever and no chain could ever pay its refresh
# (r1850: a check that can never say STALE is a red nobody can heal).  The probe is
# the chain's own first-leg file (core name, same panel family the book reads).
PANEL_PROBE = os.path.join(ROOT, "data", "daily", "510300.csv")
REBAL, N_HOLD, COST, VOL_TARGET = Y.REBAL, Y.N_HOLD, Y.COST, Y.VOL_TARGET
QUESTION = ("r1435: half of the book's net growth is supplied by 2025 (+43.06pp, "
            "52.8% of net). Can that year be replayed? 2026 is the first forward "
            "test -- absolute replay, or defense that holds?")


def calendar_years(ser):
    """Year -> return, each year from the previous year's last level.

    Same rule as etf_book_tearsheet.calendar_years (first year from its own
    start, later years from the previous year's last level).
    """
    out = {}
    if ser.empty:
        return out
    prev_last = None
    for year, chunk in ser.groupby(ser.index.year):
        base = prev_last if prev_last is not None else float(chunk.iloc[0])
        out[int(year)] = float(chunk.iloc[-1]) / float(base) - 1.0
        prev_last = float(chunk.iloc[-1])
    return out


def _side_of_line(value, line):
    if value is None or line is None:
        return None
    return "below" if value <= line else "above"


def ruler_faces(year_gate, book_top2, book_net, line):
    """The same book's concentration read on two legal year tables.

    This face books each year from the previous year's last level (etf_book_tearsheet
    / etf_book_year_attribution rule); the gate books it from the year's own first bar
    (etf_book_year_gate rule).  Both are published, both are legal -- so the two
    top-2 shares are printed side by side with the line, and only a same-table
    comparison is called a verdict.
    """
    out = {"line_top2_share_max": line, "this_face": {
        "year_base": "previous-year last level -> this-year last level",
        "net_sum_pct": book_net, "top2_share": book_top2,
        "side_of_line": _side_of_line(book_top2, line)}, "year_gate_face": None,
        "same_book_opposite_sides": None, "note_zh": None}
    if not year_gate:
        out["note_zh"] = "年门收据不可读，只印本面口径"
        return out
    cal = year_gate.get("caliber") or {}
    gline = cal.get("line_top2_share_max", line)
    books = {b.get("book"): b for b in (year_gate.get("books") or [])}
    b = books.get("nobond_vt08_adopted") or {}
    rows = b.get("yearly_returns_pct") or {}
    if rows:
        gcal = C.calibers([{"year": int(y), "net_pct": float(v)} for y, v in rows.items()])
        gtop2 = (cal.get("entry_lag0") or {}).get("top2_share")
        if gtop2 is None:
            gtop2 = gcal.get("net_top2_share")
        out["year_gate_face"] = {
            "asof": year_gate.get("asof"), "year_base": "first bar -> last bar within year",
            "net_sum_pct": gcal.get("net_sum_pct"), "top2_share": gtop2,
            "side_of_line": _side_of_line(gtop2, gline),
            "book_verdict": b.get("verdict"),
            "decision_verdict": (year_gate.get("decision") or {}).get("verdict"),
            "decision_is_veto_only": True}
        out["same_book_opposite_sides"] = (
            out["this_face"]["side_of_line"] is not None
            and out["year_gate_face"]["side_of_line"] is not None
            and out["this_face"]["side_of_line"] != out["year_gate_face"]["side_of_line"])
        if out["same_book_opposite_sides"]:
            out["note_zh"] = (
                "同一本书、同一 cutoff、两把合法年表口径落在 70%% 线两侧（本面 %.2f%% vs 年门 %.2f%%）"
                "——Y4 这条诊断的边距小于口径差，它不是一本「确定越线」的书"
                % (book_top2 * 100.0, gtop2 * 100.0))
        else:
            out["note_zh"] = "两把年表口径落在线的同一侧（本面 %.2f%% vs 年门 %.2f%%）" % (
                book_top2 * 100.0, gtop2 * 100.0)
    return out


def verdict_for(book26, ew26, yfh_with, yfh_through, scale26, scale_ref):
    """Turn the three readings into one sentence, no gate lines moved.

    The suffix says whether the gate's own ruler moved when 2026 entered the
    year table -- that is what decides if 'half from one year' still describes
    the book after the forward test.
    """
    if book26 is None:
        return "NO_2026_ROW", "2026 行缺失，无法回答重演问题"
    if ew26 is None:
        return "NO_EW_2026", "等权 2026 读数缺失"
    if book26 > 0 and ew26 < 0:
        base, zh = "DEFENSE_YEAR_HELD", "2026 在等权下跌的市道里守住正收益（防御年）"
    elif book26 > 0:
        base, zh = "POSITIVE_YEAR", "2026 正收益但等权也正（非防御年）"
    else:
        base, zh = "DOWN_YEAR", "2026 负收益（防守未成立）"
    if yfh_with is not None and yfh_through is not None and yfh_with != yfh_through:
        base += "_HALF_MOVED"
        zh += "；2026 加入后年门「一半净值年数」由 %s 变 %s" % (yfh_through, yfh_with)
    elif yfh_with is not None and yfh_through is not None:
        base += "_HALF_UNMOVED"
        zh += "；2026 加入后年门「一半净值年数」仍为 %s（读数不动）" % yfh_with
    if scale26 is not None and scale_ref is not None and scale_ref > 0:
        if scale26 < 0.7 * scale_ref:
            zh += "；2026 平均仓位 %.2f 低于历史中位 %.2f（降杠杆防守）" % (scale26, scale_ref)
        elif scale26 > 1.3 * scale_ref:
            zh += "；2026 平均仓位 %.2f 高于历史中位 %.2f（加杠杆进攻）" % (scale26, scale_ref)
        else:
            zh += "；2026 平均仓位 %.2f 与历史中位 %.2f 相当" % (scale26, scale_ref)
    return base, zh


def run():
    t0 = time.time()
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls_all = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls_all[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    cls = {c: cls_all[c] for c in cols}

    ser, buckets, by_year = Y.walk(close[cols], openp[cols], amt[cols], sc, cls,
                                   vol_target=VOL_TARGET)
    ref, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                      REBAL, N_HOLD, COST, vol_target=VOL_TARGET)
    gap = float(np.max(np.abs(ser.to_numpy() - ref.reindex(ser.index).to_numpy())))
    if gap != 0.0:
        print("REFUSED: replica drifts %.3e from the engine" % gap, file=sys.stderr)
        return 2

    arm = Y.summarise(ser, buckets, by_year, cls, "nobond_vt08_adopted")
    years = arm["years"]

    # equal-weight benchmark on the same bars, same rule as etf_book_tearsheet
    px = close[cols].reindex(ser.index).ffill()
    rets = px.pct_change().fillna(0.0)
    ew = (1.0 + rets.mean(axis=1)).cumprod()
    ew_years = calendar_years(ew)

    def rows_for(ys):
        return [{"year": int(y), "net_pct": float(v)} for y, v in ys.items()]

    book_y = {y: float(r["net_pct"]) for y, r in years.items()}
    through = {y: v for y, v in book_y.items() if int(y) <= 2025}
    cal_with = C.calibers(rows_for(book_y))
    cal_through = C.calibers(rows_for(through))

    y26 = years.get("2026")
    ew26 = ew_years.get(2026)
    scale26 = y26.get("avg_scale") if y26 else None
    scales_ref = [r["avg_scale"] for y, r in years.items()
                  if y != "2026" and r.get("avg_scale") is not None]
    scale_ref = round(float(np.median(scales_ref)), 3) if scales_ref else None

    verdict, verdict_zh = verdict_for(
        book_y.get("2026"), ew26, cal_with.get("years_for_half"),
        cal_through.get("years_for_half"), scale26, scale_ref)

    # the gate's own receipt on the same cutoff, read-only: the same book's
    # concentration on the gate's year table, printed beside this face's table
    yg = None
    yg_path = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
    if os.path.exists(yg_path):
        with open(yg_path, encoding="utf-8") as fh:
            yg = json.load(fh)
    faces = ruler_faces(yg, cal_with.get("net_top2_share"),
                        cal_with.get("net_sum_pct"),
                        ((yg or {}).get("caliber") or {}).get("line_top2_share_max", 0.70))

    # cross-check the equal-weight column against the published tearsheet when
    # both sit on the same cutoff (read-only; a mismatch is printed, not fixed)
    xc = {"available": False}
    tpath = os.path.join(ROOT, "results", "etf_book_tearsheet.json")
    if os.path.exists(tpath):
        with open(tpath, encoding="utf-8") as fh:
            tdoc = json.load(fh)
        if str(tdoc.get("evidence_cutoff")) == str(close.index[-1].date()):
            pub = {int(k): float(v) for k, v in (tdoc.get("calendar_years_ew") or {}).items()}
            diffs = {y: round(ew_years[y] - pub[y], 6) for y in pub if y in ew_years}
            xc = {"available": True, "source": "results/etf_book_tearsheet.json",
                  "max_abs_diff": max((abs(v) for v in diffs.values()), default=0.0),
                  "diffs": diffs}

    doc = {
        "face": "etf_book_2026_recurrence",
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "evidence_cutoff": str(close.index[-1].date()),
        "question": QUESTION,
        "book": {"label": arm["book"], "config": {"rebal": REBAL, "n_hold": N_HOLD,
                 "cost_per_side": COST, "vol_target": VOL_TARGET, "start": R.START,
                 "universe": len(cols), "flips_repaired": n_flip},
                 "identity_gap_vs_engine": gap, "turnover_per_side": round(turn, 4)},
        "years": years,
        "ew_years": {str(y): round(v, 6) for y, v in ew_years.items()},
        "excess_pp_by_year": {y: round(book_y[y] - ew_years[int(y)] * 100.0, 3)
                              for y in book_y if int(y) in ew_years},
        "calibers": {"with_2026": cal_with, "through_2025": cal_through,
                     "delta_years_for_half": (None if cal_with.get("years_for_half") is None
                                              or cal_through.get("years_for_half") is None
                                              else cal_with["years_for_half"]
                                              - cal_through["years_for_half"])},
        "y2026": {"net_pct": book_y.get("2026"), "ew_pct": (round(ew26 * 100.0, 3)
                                                            if ew26 is not None else None),
                  "excess_pp": (round(book_y["2026"] - ew26 * 100.0, 3)
                                if "2026" in book_y and ew26 is not None else None),
                  "sleeves": (y26 or {}).get("sleeves"),
                  "avg_scale": scale26, "scale_ref_median_ex_2026": scale_ref,
                  "decisions": (y26 or {}).get("decisions"),
                  "top_names": (y26 or {}).get("top_names"),
                  "herfindahl_names": (y26 or {}).get("herfindahl_names")},
        "cross_check_ew_vs_tearsheet": xc,
        "ruler_faces": faces,
        "verdict": verdict,
        "verdict_zh": verdict_zh,
        "honest": [
            "2026 is a PARTIAL year (through the cutoff bar, not 12-31); it is the first "
            "forward test, not a completed one",
            "measurement, not a verdict: no gate line is moved, no ledger entry is made, "
            "the admission calendar is not re-run",
            "book is open-to-open, 20-day rebalance, 10bp/side, 8% vol target; the "
            "equal-weight column is close-to-close daily rebalanced (tearsheet rule), "
            "so the two columns are not the same execution",
            "years_for_half uses etf_book_year_caliber.calibers verbatim (arithmetic "
            "year-net sum); net<=0 prints None, never a pass",
            "the two ruler faces differ only in the year table (which bar each year "
            "enters through), never in the data or the line -- both sides are printed, "
            "no label is changed",
            "the gate receipt carries two words for one book: the cell decision is "
            "veto-only (S1/A1/K1) and reads ADMIT, the book-level verdict reads "
            "CAPACITY_LIMITED because Y4 is a diagnostic inside that verdict -- both are "
            "printed, neither is reconciled here",
            "years_for_half on this single full window reads 1 while the supply calendar "
            "quotes a 2-year median across its 5 phase starts -- one window is not the "
            "phase set (r1934: same ruler, different table)",
            "the older year-attribution face (cutoff 2026-11-06) stays on disk untouched",
        ],
        "elapsed_sec": round(time.time() - t0, 2),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)

    ystr = " ".join("%s:%.2f%%" % (y, v) for y, v in sorted(book_y.items()))
    print("book years  " + ystr)
    print("ew   years  " + " ".join("%s:%.2f%%" % (y, v * 100.0)
                                    for y, v in sorted(ew_years.items())))
    print("years_for_half with=%s through2025=%s | 2026 net=%s ew=%s"
          % (cal_with.get("years_for_half"), cal_through.get("years_for_half"),
             doc["y2026"]["net_pct"], doc["y2026"]["ew_pct"]))
    print("verdict", verdict, "|", verdict_zh)
    tf = faces.get("this_face") or {}
    gf = faces.get("year_gate_face") or {}
    print("top2 line %s%%  this=%.2f%% (%s)  gate=%s (%s)  opposite=%s"
          % (round((faces.get("line_top2_share_max") or 0) * 100, 2),
             (tf.get("top2_share") or 0) * 100, tf.get("side_of_line"),
             ("%.2f%%" % (gf["top2_share"] * 100)) if gf.get("top2_share") is not None else "n/a",
             gf.get("side_of_line"), faces.get("same_book_opposite_sides")))
    print("wrote", OUT)
    return 0


def panel_bar():
    """The panel's own last bar, read off the chain's first-leg file (0.01s, no panel).

    Missing file = None (never 0): a check that cannot read its ruler does not read clean.
    """
    try:
        with open(PANEL_PROBE, encoding="utf-8") as fh:
            last = fh.read().strip().splitlines()[-1]
        return last.split(",")[0][:10]
    except (OSError, IndexError):
        return None


def check():
    """Re-read the published face and assert the arithmetic it claims holds.

    The stale arm comes first: a face that is behind the panel must say STALE (rc2),
    because that is the only word the chain pays a refresh on (r1850).
    """
    with open(OUT, encoding="utf-8") as fh:
        doc = json.load(fh)
    face_bar = str(doc.get("evidence_cutoff") or "")[:10]
    panel = panel_bar()
    if panel is None:
        print("CHECK UNVERIFIED: panel probe data/daily/510300.csv unreadable "
              "(a check that cannot read its ruler does not read clean)")
        return 1
    if face_bar and panel > face_bar:
        print("STALE: face cutoff %s behind panel bar %s "
              "(the chain pays the refresh on this word)" % (face_bar, panel))
        return 2
    bad = []
    if doc["book"]["identity_gap_vs_engine"] != 0.0:
        bad.append("replica gap %r" % doc["book"]["identity_gap_vs_engine"])
    for y, row in doc["years"].items():
        parts = sum(row["sleeves"].values()) + row["toll_pp"]
        if abs(parts - row["log_pp"]) > 1e-3:
            bad.append("%s sleeves+toll %.4f != log %s" % (y, parts, row["log_pp"]))
    # the caliber block must agree with a fresh read off the same year table
    fresh = C.calibers([{"year": int(y), "net_pct": float(r["net_pct"])}
                        for y, r in doc["years"].items()])
    for k in ("years_for_half", "effective_years", "net_top2_share"):
        if fresh.get(k) != (doc["calibers"]["with_2026"] or {}).get(k):
            bad.append("caliber %s fresh %r != published %r"
                       % (k, fresh.get(k), (doc["calibers"]["with_2026"] or {}).get(k)))
    faces = doc.get("ruler_faces") or {}
    if faces.get("same_book_opposite_sides") and not faces.get("note_zh"):
        bad.append("opposite sides of the line printed without a sentence")
    if bad:
        print("FAIL", *bad, sep="\n ")
        return 1
    print("PASS: identity gap 0, every year re-adds, calibers reproduce")
    return 0


def _legs():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, "ok"))
        except AssertionError as exc:
            legs.append((name, False, str(exc)))

    def l_years_for_half():
        # known answers on synthetic year tables (the ruler's own definition)
        a = C.calibers([{"net_pct": 10.0}, {"net_pct": 5.0},
                        {"net_pct": 3.0}, {"net_pct": 2.0}])
        assert a["years_for_half"] == 1, "10 of 20 must need 1 year, got %r" % a["years_for_half"]
        b = C.calibers([{"net_pct": 5.0}] * 4)
        assert b["years_for_half"] == 2, "four equal years must need 2, got %r" % b["years_for_half"]
        c = C.calibers([{"net_pct": -10.0}, {"net_pct": 3.0}])
        assert c["years_for_half"] is None, "negative net must print None"
    leg("years_for_half known answers (1 / 2 / None on a negative sum)", l_years_for_half)

    def l_verdict_branches():
        v, _zh = verdict_for(1.67, -0.1249, 2, 2, 0.3, 0.6)
        assert v == "DEFENSE_YEAR_HELD_HALF_UNMOVED", "defense branch got %r" % v
        v2, _zh2 = verdict_for(1.67, -0.1249, 1, 2, 0.3, 0.6)
        assert v2 == "DEFENSE_YEAR_HELD_HALF_MOVED", "moved branch got %r" % v2
        v3, _zh3 = verdict_for(-0.02, -0.1249, 2, 2, None, None)
        assert v3 == "DOWN_YEAR_HALF_UNMOVED", "down branch got %r" % v3
        v4, _zh4 = verdict_for(None, -0.1, 2, 2, None, None)
        assert v4 == "NO_2026_ROW", "missing row got %r" % v4
    leg("verdict branches (defense / moved / down / missing)", l_verdict_branches)

    def l_calendar_years():
        # synthetic two-year curve: 1.0 -> 2.0 in Y1, 2.0 -> 3.0 in Y2
        idx = pd.to_datetime(["2024-01-02", "2024-12-31", "2025-01-02", "2025-12-31"])
        ser = pd.Series([1.0, 2.0, 2.2, 3.0], index=idx)
        out = calendar_years(ser)
        assert abs(out[2024] - 1.0) < 1e-12, "Y1 must be +100%%, got %r" % out[2024]
        assert abs(out[2025] - 0.5) < 1e-12, "Y2 must be +50%%, got %r" % out[2025]
    leg("calendar_years renormalises each year on the previous year's last level",
        l_calendar_years)

    def l_verdict_has_zh():
        _v, zh = verdict_for(1.67, -0.1249, 2, 2, 0.3, 0.6)
        assert zh and "2026" in zh, "Chinese sentence must name the year"
    leg("verdict carries a Chinese sentence that names 2026", l_verdict_has_zh)

    def l_ruler_faces():
        fake_gate = {
            "asof": "X", "caliber": {"line_top2_share_max": 0.70,
                                     "entry_lag0": {"top2_share": 0.7064}},
            "books": [{"book": "nobond_vt08_adopted", "verdict": "CAPACITY_LIMITED",
                       "yearly_returns_pct": {"2024": 14.99, "2025": 43.06,
                                              "2026": 1.21}}],
            "decision": {"verdict": "ADMIT"}}
        f = ruler_faces(fake_gate, 0.6814, 85.17, 0.70)
        assert f["this_face"]["side_of_line"] == "below", "this face must read below"
        assert f["year_gate_face"]["side_of_line"] == "above", "gate face must read above"
        assert f["same_book_opposite_sides"] is True, "opposite sides must be flagged"
        assert f["note_zh"], "opposite sides must carry a sentence"
        same = ruler_faces(fake_gate, 0.72, 85.17, 0.70)
        assert same["same_book_opposite_sides"] is False, "same side must not be flagged"
    leg("ruler_faces flags opposite sides of one line and stays quiet otherwise",
        l_ruler_faces)

    return legs


def selftest():
    legs = _legs()
    for name, ok, detail in legs:
        print(("PASS " if ok else "FAIL ") + name + " -- " + detail)
    print("%d/%d" % (sum(1 for _n, ok, _d in legs if ok), len(legs)))
    return 0 if all(ok for _n, ok, _d in legs) else 1


if __name__ == "__main__":
    arg = (sys.argv[1] if len(sys.argv) > 1 else "run").lstrip("-")
    if arg in ("selftest", "self-test"):
        sys.exit(selftest())
    if arg == "check":
        sys.exit(check())
    sys.exit(run())
