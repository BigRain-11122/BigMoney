"""r2363's one surviving lead was "buy the open, sell the close" -- A-shares will not let you do that.

The broken-board face (r2363) closed the limit-up overnight family: only 35.1% of touched-limit
events are buyable at the close, and that buyable slice loses money every year.  It left exactly
one positive number behind -- the broken cohort's next-session window, buy open(t+1) sell
close(t+1), net +0.47% against a +0.14% same-day control.

That window is a same-day round trip on a stock.  A-share settlement is T+1: shares bought on
day t+1 cannot be sold on day t+1 at all.  So the printed lead is not a conservative reading of a
rule, it is a trade the exchange does not clear.  This face prices the legal neighbours instead:

    illegal_same_day   buy open(t+1), sell close(t+1)     <- r2363's lead, printed for comparison
    legal_overnight    buy open(t+1), sell open(t+2)      <- first legal exit
    legal_1p5day       buy open(t+1), sell close(t+2)     <- first legal exit at the close

Same panel, same cohorts, same day-clustered statistics, same cost constant, printed again at 3x.
An event only enters a window when both of its legs printed (suspensions and limit-locked opens
drop out, and the drop-out count is printed rather than hidden).

Verdict thresholds, fixed before the run:
    T1_LEGAL_EDGE      legal_overnight net > 0 with date-clustered t >= 2 AND at least 0.20 pp
                       above the same-window control
    T1_KILLS_THE_LEAD  anything less -- the lead was the same-day window, which T+1 forbids
    UNMEASURABLE       fewer than MIN_DATES distinct dates

Nothing here is a rule, a prereg or an engine input.
"""
import argparse
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import limitup_nextday_census as census  # noqa: E402
import limitup_broken_board_overnight as bb  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_broken_board_t1_legal.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_BROKEN_BOARD_T1_LEGAL.md")
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

MIN_EVENTS = 500
MIN_DATES = 200
EDGE_MARGIN_PP = 0.20      # net percentage points over the same-window control


# ---------------------------------------------------------------- windows

def windows(opens, closes):
    """Three open-anchored windows for a mask row t (all gross, aligned to row t)."""
    n = opens.shape[0]
    o1 = np.asarray(opens[1:n - 1], dtype=np.float64)     # open(t+1)
    c1 = np.asarray(closes[1:n - 1], dtype=np.float64)    # close(t+1)
    o2 = np.asarray(opens[2:], dtype=np.float64)          # open(t+2)
    c2 = np.asarray(closes[2:], dtype=np.float64)         # close(t+2)
    with np.errstate(divide="ignore", invalid="ignore"):
        same = np.where(o1 > 0, c1 / o1 - 1.0, np.nan)
        over = np.where((o1 > 0) & (o2 > 0), o2 / o1 - 1.0, np.nan)
        day15 = np.where((o1 > 0) & (c2 > 0), c2 / o1 - 1.0, np.nan)
    bad1 = ~(o1 > 0)
    same[bad1] = np.nan
    over[bad1 | ~(o2 > 0)] = np.nan
    day15[bad1 | ~(c2 > 0)] = np.nan
    return {"illegal_same_day": same, "legal_overnight": over, "legal_1p5day": day15}


def cohort_stats(mask, values, dates, rt):
    dts, m_net, cnts = bb.daily_means(mask, values - rt, dates)
    _, m_x3, _ = bb.daily_means(mask, values - 3.0 * rt, dates)
    mu, t = bb.tstat(m_net)
    mu3, t3 = bb.tstat(m_x3)
    return {
        "events": int(np.count_nonzero(mask & np.isfinite(values))),
        "dates": int(dts.size),
        "net": round(mu, 6) if mu is not None else None,
        "net_t": round(t, 3) if t is not None else None,
        "net_x3": round(mu3, 6) if mu3 is not None else None,
        "net_x3_t": round(t3, 3) if t3 is not None else None,
        "median_names_per_date": int(np.median(cnts)) if cnts.size else 0,
    }


def verdict_of(broken, control):
    if broken["dates"] < MIN_DATES:
        return "UNMEASURABLE"
    net, t = broken["net"], broken["net_t"]
    cnet = control["net"]
    if net is None or t is None or net <= 0.0 or t < 2.0:
        return "T1_KILLS_THE_LEAD"
    if cnet is None or (net - cnet) * 100.0 < EDGE_MARGIN_PP:
        return "T1_KILLS_THE_LEAD"
    return "T1_LEGAL_EDGE"


# ---------------------------------------------------------------- measurement

def measure(cost_one_way, panel=None):
    meta, syms, dates, arr = panel if panel is not None else census.load_panel()
    opens = np.asarray(arr["open"], dtype=np.float64)
    closes = np.asarray(arr["close"], dtype=np.float64)
    highs = np.asarray(arr["high"], dtype=np.float64)
    band = bb.band_matrix(dates, syms)

    prev = np.vstack([np.full((1, closes.shape[1]), np.nan), closes[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        high_pct = (highs / prev - 1.0) * 100.0
        close_pct = (closes / prev - 1.0) * 100.0
    high_pct[~np.isfinite(prev)] = np.nan
    close_pct[~np.isfinite(prev)] = np.nan

    touched, sealed, broken = bb.classify(high_pct, close_pct, band)
    w = windows(opens, closes)
    drop = 2                                    # rows that cannot see t+2
    mask = {"touched": touched[:-drop], "sealed": sealed[:-drop], "broken": broken[:-drop]}
    mask["control"] = ~touched[:-drop]
    dates_t = dates[:-drop]

    rt = 2.0 * cost_one_way
    out = {"evidence_cutoff": meta.get("cutoff"),
           # r1935: the face has to name the panel it priced, or its check can only
           # re-derive from whatever is on disk now and will always agree with itself.
           "panel_key": {"cutoff": meta.get("cutoff"), "n_symbols": meta.get("n_symbols")},
           "panel_freshness": bb.panel_freshness(meta),
           "cost_one_way": cost_one_way, "round_trip": rt,
           "tol_pp": bb.TOL, "edge_margin_pp": EDGE_MARGIN_PP}

    rows = {}
    for wname, wvals in w.items():
        rows[wname] = {}
        for cname, cmask in mask.items():
            rows[wname][cname] = cohort_stats(cmask, wvals, dates_t, rt)
    out["windows"] = rows

    n_touched = rows["legal_overnight"]["sealed"]["events"] + rows["legal_overnight"]["broken"]["events"]
    out["buyable_share"] = round(rows["legal_overnight"]["broken"]["events"] / n_touched, 4) if n_touched else None
    out["verdict"] = verdict_of(rows["legal_overnight"]["broken"], rows["legal_overnight"]["control"])

    # how many broken events lose t+2 (suspension / limit-locked open) -- printed, not hidden
    avail = np.isfinite(w["legal_overnight"])
    out["leg_two_coverage"] = {
        "broken_events_with_leg2": int(np.count_nonzero(mask["broken"] & avail)),
        "broken_events_touched": int(np.count_nonzero(mask["broken"])),
        "share": round(float(np.count_nonzero(mask["broken"] & avail)) /
                       max(1, int(np.count_nonzero(mask["broken"]))), 4),
    }

    # by year, broken cohort, all three windows
    years = np.array([int(str(d)[:4]) for d in dates_t])
    year_rows = []
    for y in sorted(set(years.tolist())):
        ym = years == y
        row = {"year": y}
        for wname in ("illegal_same_day", "legal_overnight", "legal_1p5day"):
            m = mask["broken"] & ym[:, None]
            _d, mn, _c = bb.daily_means(m, w[wname] - rt, dates_t)
            mu, t = bb.tstat(mn)
            row[wname] = round(mu, 6) if mu is not None else None
            row[wname + "_t"] = round(t, 3) if t is not None else None
            row[wname + "_events"] = int(np.count_nonzero(m & np.isfinite(w[wname])))
        year_rows.append(row)
    out["broken_by_year"] = year_rows
    return out


# ---------------------------------------------------------------- page

def render(res):
    w = res["windows"]
    lines = []
    lines.append(f"- evidence_cutoff **{res['evidence_cutoff']}** · panel freshness "
                 f"**{res['panel_freshness']['state']}** (collector settled exp="
                 f"{res['panel_freshness']['expected_settled']}) · round-trip cost "
                 f"{res['round_trip']*100:.2f}%")
    lines.append(f"- verdict **{res['verdict']}** — the legal exit is the t+2 open; "
                 f"buyable (broken) share of touched-limit events **{res['buyable_share']*100:.1f}%**")
    lines.append("")
    lines.append("| window | cohort | events | dates | net | t | net @3x cost | t@3x |")
    lines.append("|---|---|---|---|---|---|---|---|")
    labels = {"illegal_same_day": "open(t+1)->close(t+1) **illegal under T+1**",
              "legal_overnight": "open(t+1)->open(t+2) legal",
              "legal_1p5day": "open(t+1)->close(t+2) legal"}
    for wname in ("illegal_same_day", "legal_overnight", "legal_1p5day"):
        for cname in ("broken", "sealed", "control"):
            r = w[wname][cname]
            fmt = lambda v: "n/a" if v is None else f"{v*100:+.2f}%"
            lines.append(f"| {labels[wname]} | {cname} | {r['events']:,} | {r['dates']:,} | "
                         f"{fmt(r['net'])} | {r['net_t']} | {fmt(r['net_x3'])} | {r['net_x3_t']} |")
    lines.append("")
    lines.append(f"- leg-two coverage on the broken cohort: "
                 f"**{res['leg_two_coverage']['broken_events_with_leg2']:,}** of "
                 f"{res['leg_two_coverage']['broken_events_touched']:,} events "
                 f"({res['leg_two_coverage']['share']*100:.1f}%) have a t+2 open or close to sell into")
    lines.append("- broken cohort, net per window, by year:")
    lines.append("")
    lines.append("| year | same-day (illegal) | overnight (legal) | 1.5-day (legal) |")
    lines.append("|---|---|---|---|")
    for r in res["broken_by_year"]:
        f = lambda v: "n/a" if v is None else f"{v*100:+.2f}%"
        lines.append(f"| {r['year']} | {f(r['illegal_same_day'])} | {f(r['legal_overnight'])} | "
                     f"{f(r['legal_1p5day'])} |")
    return "\n".join(lines)


def write_page(res, write=False):
    block = render(res)
    text = io.open(PAGE, encoding="utf-8").read()
    head, rest = text.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    new = head + MARK_BEGIN + "\n" + block + "\n" + MARK_END + tail
    if write:
        io.open(PAGE, "w", encoding="utf-8", newline="\n").write(new)
        return 0
    if new != text:
        print("PAGE STALE: the marker block no longer matches the face")
        return 3
    print("PAGE OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "selftest", "check", "write-page"])
    args = ap.parse_args(argv)

    if args.cmd == "selftest":
        return selftest()

    cost = census.one_way_cost()
    if args.cmd == "check":
        # r1935: ask the cheap question first. The whole 51s re-derivation is only
        # worth paying when the panel under the face is no longer the panel it priced,
        # and that is one JSON read; otherwise the only thing left to drift is the page.
        if not os.path.exists(OUT):
            print("FACE MISSING: run first")
            return 3
        old = json.load(io.open(OUT, encoding="utf-8"))
        meta_key = json.load(io.open(os.path.join(census.PANEL, "meta.json"), encoding="utf-8"))
        now_key = {"cutoff": meta_key.get("cutoff"), "n_symbols": meta_key.get("n_symbols")}
        if old.get("panel_key") == now_key and old.get("panel_key") is not None:
            return write_page(old, write=False)
        res = measure(cost)
        if json.dumps(old, sort_keys=True) != json.dumps(res, sort_keys=True):
            print("FACE STALE: re-derivation differs from the stored face "
                  f"(panel {old.get('panel_key')} -> {now_key})")
            return 3
        return write_page(res, write=False)
    res = measure(cost)
    if args.cmd in ("run", "write-page"):
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        io.open(OUT, "w", encoding="utf-8", newline="\n").write(
            json.dumps(res, indent=1, ensure_ascii=False) + "\n")
        print(f"verdict {res['verdict']} cutoff {res['evidence_cutoff']} "
              f"cost_rt {res['round_trip']*100:.2f}%")
        b = res["windows"]["legal_overnight"]["broken"]
        c = res["windows"]["legal_overnight"]["control"]
        print(f"legal overnight: broken {b['net']} (t={b['net_t']}) vs control {c['net']} "
              f"(t={c['net_t']}) · events {b['events']:,} dates {b['dates']:,}")
        s = res["windows"]["illegal_same_day"]["broken"]
        print(f"illegal same-day (r2363 lead): broken {s['net']} (t={s['net_t']})")
        if args.cmd == "write-page":
            return write_page(res, write=True)
        return 0
    return 2


def selftest():
    """Windows must line up on a hand-built panel and the verdict must move with the data."""
    opens = np.array([[10.0, 10.0],
                      [11.0, 10.0],     # t+1 opens
                      [12.1, 10.0],     # t+2 opens (+10%)
                      [12.1, 10.0]], dtype=np.float64)
    closes = np.array([[10.0, 10.0],
                       [11.0, 10.0],
                       [11.0, 10.0],    # same-day: 11 -> 11 = 0%
                       [11.0, 10.0]], dtype=np.float64)
    w = windows(opens, closes)
    ok = []
    # row 0: open(t+1)=11, close(t+1)=11, open(t+2)=12.1, close(t+2)=11
    ok.append(abs(w["illegal_same_day"][0, 0] - 0.0) < 1e-12)
    ok.append(abs(w["legal_overnight"][0, 0] - 0.10) < 1e-9)
    ok.append(abs(w["legal_1p5day"][0, 0] - 0.0) < 1e-12)
    # shape: rows are n-2
    ok.append(w["legal_overnight"].shape[0] == opens.shape[0] - 2)
    # a zero open poisons every window that needs it
    bad_opens = opens.copy()
    bad_opens[1, 0] = 0.0
    wb = windows(bad_opens, closes)
    ok.append(np.isnan(wb["legal_overnight"][0, 0]))
    # verdict moves: positive net with control far below -> legal edge
    hi = {"dates": 500, "net": 0.005, "net_t": 3.0}
    lo = {"dates": 500, "net": 0.0005, "net_t": 1.0}
    ok.append(verdict_of(hi, lo) == "T1_LEGAL_EDGE")
    ok.append(verdict_of({"dates": 500, "net": -0.001, "net_t": -3.0}, lo) == "T1_KILLS_THE_LEAD")
    ok.append(verdict_of({"dates": 500, "net": 0.002, "net_t": 3.0}, lo) == "T1_KILLS_THE_LEAD")
    ok.append(verdict_of({"dates": 10, "net": 0.002, "net_t": 3.0}, lo) == "UNMEASURABLE")
    # r1935/r1850: both check branches must be seen to fire. The cheap branch may not
    # pay for a re-derivation, and the drift branch must print STALE and return 3.
    import tempfile
    global OUT
    _saved_out, _orig_measure, _orig_page = OUT, globals()["measure"], globals()["write_page"]
    _scratch = os.path.join(tempfile.mkdtemp(prefix="t1_legal_"), "limitup_broken_board_t1_legal.json")
    try:
        OUT = _scratch
        _meta = json.load(io.open(os.path.join(census.PANEL, "meta.json"), encoding="utf-8"))
        _key = {"cutoff": _meta.get("cutoff"), "n_symbols": _meta.get("n_symbols")}
        io.open(_scratch, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"panel_key": _key, "verdict": "T1_KILLS_THE_LEAD"}, indent=1))

        def _loud(*a, **k):
            raise AssertionError("the cheap branch may not call measure()")

        globals()["measure"] = _loud
        globals()["write_page"] = lambda res, write=False: 0
        ok.append(main(["check"]) == 0)                 # matching panel -> no re-derivation

        io.open(_scratch, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"panel_key": {"cutoff": "1999-01-01", "n_symbols": 1},
                        "verdict": "T1_KILLS_THE_LEAD"}, indent=1))
        globals()["measure"] = lambda cost: {"panel_key": _key, "verdict": "T1_LEGAL_EDGE"}
        ok.append(main(["check"]) == 3)                 # real disagreement -> STALE, rc 3
    finally:
        OUT = _saved_out
        globals()["measure"], globals()["write_page"] = _orig_measure, _orig_page
    passed = sum(1 for x in ok if x)
    print(f"[selftest] {passed}/{len(ok)} PASS")
    return 0 if passed == len(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
