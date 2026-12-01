"""The limit-up overnight edge needs a fill you cannot prove -- is it still there when the board breaks?

r2360/r2361/r2362 priced the overnight rule on names that CLOSED at the limit and then had to
assume a fill rate f (f* = 15.0% full sample, 21.3% median for 2021+, 59.0% on gap-down nights).
Every one of those numbers is a conditional on a quantity the daily panel cannot measure: how
much of the seal queue you got.

This face sidesteps the assumption instead of estimating it.  A name that TOUCHED its limit
intraday but CLOSED BELOW it (炸板, "broken board") was trading at the close by definition --
there is no queue to win, you buy the print.  Same event family, same limit-up attention, but
fully buyable.  So the question becomes:

    does the overnight edge live in the attention, or only in the seal?

Cohorts, per touched-limit event (high >= band, tolerance 0.05pp on the board's own cap):

    sealed   close is at the limit          -> needs fill (r2361's f* algebra applies)
    broken   close is below the limit       -> buyable at the close, no fill assumption

Both are priced the same way: buy at close(t), sell at open(t+1) (W1), and buy at open(t+1),
sell at close(t+1) (W2 = the census window, historically negative).  Net of one round trip at
the firm's imported cost constant, printed again at 3x for the cost-stress reading.  Control =
the equal-weighted non-touched panel that day, so "the market went up overnight" cannot be
mistaken for the edge.

Statistics are clustered by DATE, not by event: 200 limit-ups on one day are one night's market
move, not 200 independent draws.  Every headline prints both the event count and the number of
distinct dates, and t is computed over the daily means.

Verdict thresholds are fixed here, before the run:
    BUYABLE_EDGE_INTACT     broken net W1 > 0 with date-clustered t >= 2 AND >= 50% of the sealed
                            cohort's net W1
    BUYABLE_EDGE_PARTIAL    broken net W1 > 0 with t >= 2 but < 50% of sealed
    EDGE_LIVES_IN_THE_SEAL  broken net W1 <= 0, or not significant
    UNMEASURABLE            fewer than MIN_DATES distinct dates

`--check` re-derives the page marker block and fails if a digit moved.  Nothing here is a rule,
a prereg or an engine input.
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

OUT = os.path.join(ROOT, "results", "limitup_broken_board_overnight.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_BROKEN_BOARD_OVERNIGHT.md")
PROGRESS = os.path.join(ROOT, "data", "astock_daily", "_progress.json")
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

TOL = 0.05          # percentage points; float32 panel rounding is ~1e-5 of a percent
MIN_EVENTS = 500
MIN_DATES = 200
FADE_BUCKETS = [("fade_lt_2pct", 0.0, 2.0), ("fade_2_5pct", 2.0, 5.0), ("fade_gt_5pct", 5.0, 1e9)]


# ---------------------------------------------------------------- pure helpers

def _board(sym):
    """census.board_of plus the 302 prefix (new ChiNext listings carry the 20% band)."""
    s = str(sym).zfill(6)
    if s.startswith("302"):
        return "chinext"
    return census.board_of(s)


def band_matrix(dates, syms):
    """Per-(day, symbol) limit band in percent, same board logic as the census face."""
    T, S = len(dates), len(syms)
    band = np.full((T, S), 9.9, dtype=np.float32)
    che = dates >= census.CHINEXT_20PCT_FROM
    for name in ("main", "chinext", "star", "other"):
        cols = [i for i, s in enumerate(syms) if _board(s) == name]
        if not cols:
            continue
        if name == "chinext":
            b = np.where(che, 19.9, 9.9).astype(np.float32)
        elif name == "star":
            b = np.full(T, 19.9, dtype=np.float32)
        else:
            b = np.full(T, 9.9, dtype=np.float32)
        band[:, np.array(cols)] = b[:, None]
    return band


def classify(high_pct, close_pct, band, tol=TOL):
    """touched / sealed / broken masks from high and close moves (percent)."""
    finite = np.isfinite(high_pct) & np.isfinite(close_pct)
    touched = finite & (high_pct >= band - tol)
    sealed = touched & (close_pct >= band - tol)
    broken = touched & ~sealed
    return touched, sealed, broken


def forward_returns(opens, closes):
    """W1 = buy close(t) sell open(t+1); W2 = buy open(t+1) sell close(t+1). Gross."""
    close_t = np.asarray(closes[:-1], dtype=np.float64)
    open_t1 = np.asarray(opens[1:], dtype=np.float64)
    close_t1 = np.asarray(closes[1:], dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        w1 = np.where(close_t > 0, open_t1 / close_t - 1.0, np.nan)
        w2 = np.where(open_t1 > 0, close_t1 / open_t1 - 1.0, np.nan)
    bad = (open_t1 <= 0) | (close_t1 <= 0) | (close_t <= 0)
    w1[bad] = np.nan
    w2[bad] = np.nan
    return w1, w2


def daily_means(mask, values, dates):
    """Equal-weighted mean per date over the selected cells -> (dates, means, counts)."""
    sel = mask & np.isfinite(values)
    if not sel.any():
        return np.array([], dtype=np.int64), np.array([]), np.array([], dtype=np.int64)
    d_idx, s_idx = np.nonzero(sel)
    vals = values[d_idx, s_idx]
    order = np.argsort(dates[d_idx], kind="stable")
    d_sorted = dates[d_idx][order]
    v_sorted = vals[order]
    uniq, start = np.unique(d_sorted, return_index=True)
    sums = np.add.reduceat(v_sorted, start)
    cnts = np.diff(np.append(start, len(v_sorted)))
    return uniq, sums / cnts, cnts


def tstat(series):
    """Mean and t of a daily series (0 if it cannot be measured)."""
    a = np.asarray([x for x in series if np.isfinite(x)], dtype=np.float64)
    if a.size < 3:
        return None, None
    mu = float(a.mean())
    sd = float(a.std(ddof=1))
    if sd < 1e-15:
        return mu, None
    return mu, mu / (sd / np.sqrt(a.size))


def verdict_of(broken_net, broken_t, sealed_net, n_dates):
    if n_dates < MIN_DATES:
        return "UNMEASURABLE"
    if broken_net is None or broken_t is None or broken_net <= 0.0 or broken_t < 2.0:
        return "EDGE_LIVES_IN_THE_SEAL"
    if sealed_net is not None and sealed_net > 0 and broken_net >= 0.5 * sealed_net:
        return "BUYABLE_EDGE_INTACT"
    return "BUYABLE_EDGE_PARTIAL"


def _bucket(value, buckets):
    for name, lo, hi in buckets:
        if lo <= value < hi:
            return name
    return None


# ---------------------------------------------------------------- measurement

def panel_freshness(meta):
    """Ask the collector, not the cache, what the latest settled bar is (r2324)."""
    exp = None
    try:
        d = json.load(io.open(PROGRESS, encoding="utf-8"))
        settled = d.get("settled_no_new") or {}
        exps = [v.get("exp") for v in settled.values() if isinstance(v, dict) and v.get("exp")]
        if exps:
            exp = max(exps)
    except Exception:
        exp = None
    cutoff = meta.get("cutoff")
    if exp is None:
        return {"cutoff": cutoff, "expected_settled": None, "state": "UNMEASURABLE"}
    return {"cutoff": cutoff, "expected_settled": exp,
            "state": "OK" if str(cutoff) >= str(exp) else "STALE"}


def measure(cost_one_way, panel=None):
    meta, syms, dates, arr = panel if panel is not None else census.load_panel()
    opens = np.asarray(arr["open"], dtype=np.float64)
    closes = np.asarray(arr["close"], dtype=np.float64)
    highs = np.asarray(arr["high"], dtype=np.float64)
    band = band_matrix(dates, syms)

    prev = np.vstack([np.full((1, closes.shape[1]), np.nan), closes[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        high_pct = (highs / prev - 1.0) * 100.0
        close_pct = (closes / prev - 1.0) * 100.0
    high_pct[~np.isfinite(prev)] = np.nan
    close_pct[~np.isfinite(prev)] = np.nan

    touched, sealed, broken = classify(high_pct, close_pct, band)
    w1, w2 = forward_returns(opens, closes)
    # forward returns have T-1 rows -> drop the last mask row instead of padding
    touched_f, sealed_f, broken_f = touched[:-1], sealed[:-1], broken[:-1]
    plain = ~touched_f

    rt = 2.0 * cost_one_way
    gross1 = w1
    net1 = w1 - rt
    net3 = w1 - 3.0 * rt

    out = {"evidence_cutoff": meta.get("cutoff"), "panel_freshness": panel_freshness(meta),
           "cost_one_way": cost_one_way, "round_trip": rt, "tol_pp": TOL}

    cohorts = {}
    for key, mask in (("sealed", sealed_f), ("broken", broken_f), ("control", plain)):
        dts, m1, cnts = daily_means(mask, gross1, dates[:-1])
        _, m2, _ = daily_means(mask, w2, dates[:-1])
        _, mn, _ = daily_means(mask, net1, dates[:-1])
        _, mn3, _ = daily_means(mask, net3, dates[:-1])
        g_mu, g_t = tstat(m1)
        n_mu, n_t = tstat(mn)
        n3_mu, n3_t = tstat(mn3)
        w2_mu, w2_t = tstat(m2)
        cohorts[key] = {
            "events": int(np.count_nonzero(mask & np.isfinite(gross1))),
            "dates": int(dts.size),
            "gross_w1": round(g_mu, 6) if g_mu is not None else None,
            "gross_w1_t": round(g_t, 3) if g_t is not None else None,
            "net_w1": round(n_mu, 6) if n_mu is not None else None,
            "net_w1_t": round(n_t, 3) if n_t is not None else None,
            "net_x3_w1": round(n3_mu, 6) if n3_mu is not None else None,
            "net_x3_w1_t": round(n3_t, 3) if n3_t is not None else None,
            "w2": round(w2_mu, 6) if w2_mu is not None else None,
            "w2_t": round(w2_t, 3) if w2_t is not None else None,
            "median_names_per_date": int(np.median(cnts)) if cnts.size else 0,
        }
    out["cohorts"] = cohorts

    n_touched = cohorts["sealed"]["events"] + cohorts["broken"]["events"]
    out["buyable_share"] = round(cohorts["broken"]["events"] / n_touched, 4) if n_touched else None
    out["verdict"] = verdict_of(cohorts["broken"]["net_w1"], cohorts["broken"]["net_w1_t"],
                               cohorts["sealed"]["net_w1"], cohorts["broken"]["dates"])

    # broken-board fade depth: how far below the cap did it close?
    fade = band - close_pct
    fade_rows = []
    bm = broken_f & np.isfinite(fade[:-1]) & np.isfinite(net1)
    for name, lo, hi in FADE_BUCKETS:
        m = bm & (fade[:-1] >= lo) & (fade[:-1] < hi)
        dts, mn, cnts = daily_means(m, net1, dates[:-1])
        mu, t = tstat(mn)
        fade_rows.append({"bucket": name, "events": int(np.count_nonzero(m)),
                          "dates": int(dts.size), "net_w1": round(mu, 6) if mu is not None else None,
                          "net_w1_t": round(t, 3) if t is not None else None})
    out["broken_by_fade"] = fade_rows

    # contamination check: a resumption / IPO-style day can close far ABOVE the band and still
    # land in the sealed cohort.  Measure it instead of claiming the cohort is clean.
    beyond = sealed_f & np.isfinite(close_pct[:-1]) & (close_pct[:-1] > band[:-1] + 2.0)
    dts_b, mb, _cb = daily_means(beyond, net1, dates[:-1])
    mu_b, t_b = tstat(mb)
    out["sealed_beyond_cap"] = {"events": int(np.count_nonzero(beyond & np.isfinite(net1))),
                                "dates": int(dts_b.size),
                                "net_w1": round(mu_b, 6) if mu_b is not None else None,
                                "net_w1_t": round(t_b, 3) if t_b is not None else None}

    # by year
    years = np.array([int(str(d)[:4]) for d in dates])[:-1]
    year_rows = []
    for y in sorted(set(years.tolist())):
        ym = years == y
        row = {"year": y}
        for key, mask in (("sealed", sealed_f), ("broken", broken_f)):
            dts, mn, _ = daily_means(mask & ym[:, None], net1, dates[:-1])
            mu, t = tstat(mn)
            row[key + "_events"] = int(np.count_nonzero(mask & ym[:, None] & np.isfinite(net1)))
            row[key + "_net_w1"] = round(mu, 6) if mu is not None else None
            row[key + "_t"] = round(t, 3) if t is not None else None
        year_rows.append(row)
    out["by_year"] = year_rows
    out["n_events_touched"] = int(n_touched)
    return out


# ---------------------------------------------------------------- rendering

def fmt_pct(x, nd=2):
    if x is None:
        return "n/a"
    return f"{x * 100.0:+.{nd}f}%"


def fmt_t(x):
    return "n/a" if x is None else f"t={x:.2f}"


def readings_block(res):
    c = res["cohorts"]
    s, b, k = c["sealed"], c["broken"], c["control"]
    lines = []
    lines.append(f"- evidence_cutoff **{res['evidence_cutoff']}** · panel freshness **{res['panel_freshness']['state']}** "
                 f"(collector settled exp={res['panel_freshness']['expected_settled']}) · round-trip cost "
                 f"{res['round_trip'] * 100:.2f}% · touched-limit events **{res['n_events_touched']:,}**")
    lines.append(f"- verdict **{res['verdict']}** — buyable (broken) share of all touched-limit events "
                 f"**{(res['buyable_share'] or 0) * 100:.1f}%**")
    lines.append("")
    lines.append("| cohort | events | dates | net W1 (close->next open) | t | net W1 @3x cost | W2 (open->close) |")
    lines.append("|---|---|---|---|---|---|---|")
    for label, row in (("sealed (needs fill)", s), ("broken (buyable at close)", b), ("control (non-touched)", k)):
        lines.append(f"| {label} | {row['events']:,} | {row['dates']:,} | {fmt_pct(row['net_w1'])} | "
                     f"{fmt_t(row['net_w1_t'])} | {fmt_pct(row['net_x3_w1'])} | {fmt_pct(row['w2'])} |")
    lines.append("")
    lines.append("| broken-board fade below cap | events | dates | net W1 | t |")
    lines.append("|---|---|---|---|---|")
    for row in res["broken_by_fade"]:
        lines.append(f"| {row['bucket']} | {row['events']:,} | {row['dates']:,} | {fmt_pct(row['net_w1'])} | {fmt_t(row['net_w1_t'])} |")
    recent = [r for r in res["by_year"] if r["year"] >= 2021]
    if recent:
        sb = [r["sealed_net_w1"] for r in recent if r["sealed_net_w1"] is not None]
        bb = [r["broken_net_w1"] for r in recent if r["broken_net_w1"] is not None]
        lines.append("")
        lines.append(f"- 2021+ per-year median net W1: sealed **{fmt_pct(float(np.median(sb)))}** · "
                     f"broken **{fmt_pct(float(np.median(bb)))}** ({len(recent)} years)")
    sc = res.get("sealed_beyond_cap") or {}
    if sc:
        lines.append(f"- contamination slice inside the sealed cohort (closed > 2pp above the band: "
                     f"resumptions / no-limit days): **{sc['events']:,} events**, net W1 "
                     f"{fmt_pct(sc['net_w1'])} {fmt_t(sc['net_w1_t'])}")
    lines.append(f"- broken board's next-session window (buy open(t+1), sell close(t+1)): "
                 f"**{fmt_pct(b['w2'])}** {fmt_t(b['w2_t'])} vs control {fmt_pct(k['w2'])} {fmt_t(k['w2_t'])}")
    return "\n".join(lines)


def write_page(res, path=PAGE):
    block = readings_block(res)
    try:
        text = io.open(path, encoding="utf-8").read()
    except FileNotFoundError:
        raise SystemExit(f"page missing: {path}")
    i, j = text.find(MARK_BEGIN), text.find(MARK_END)
    if i < 0 or j < i:
        raise SystemExit("marker block missing from page")
    new = text[:i + len(MARK_BEGIN)] + "\n" + block + "\n" + text[j:]
    io.open(path, "w", encoding="utf-8", newline="\n").write(new)
    return block


def check_page(res, path=PAGE):
    text = io.open(path, encoding="utf-8").read()
    i, j = text.find(MARK_BEGIN), text.find(MARK_END)
    if i < 0 or j < i:
        print("CHECK FAILED: marker block missing")
        return 3
    want = readings_block(res).strip()
    got = text[i + len(MARK_BEGIN):j].strip()
    if want != got:
        import difflib
        diff = list(difflib.unified_diff(got.splitlines(), want.splitlines(), "page", "re-derived", lineterm=""))
        print("CHECK FAILED: page readings differ from re-derivation")
        for line in diff[:40]:
            print(line)
        return 3
    print("CHECK OK: page readings match re-derivation")
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    ok = 0
    # 1. board bands
    syms = ["000001", "300001", "688001", "430001"]
    dates = np.array([20190102, 20210104], dtype=np.int64)
    band = band_matrix(dates, syms)
    assert np.allclose(band[0, :3], [9.9, 9.9, 19.9]), band[0]
    assert np.allclose(band[1, :3], [9.9, 19.9, 19.9]), band[1]
    ok += 1

    # 2. classify: sealed vs broken vs untouched
    high = np.array([[10.0, 10.0, 0.5]], dtype=np.float64)
    close = np.array([[10.0, 6.2, 0.4]], dtype=np.float64)
    touched, sealed, broken = classify(high, close, np.array([[9.9, 9.9, 9.9]], dtype=np.float32))
    assert touched.tolist() == [[True, True, False]], touched
    assert sealed.tolist() == [[True, False, False]], sealed
    assert broken.tolist() == [[False, True, False]], broken
    ok += 1

    # 3. tolerance: a 9.86% close on a 9.9 band still counts as sealed
    t2, s2, _ = classify(np.array([[9.90]]), np.array([[9.86]]), np.array([[9.9]], dtype=np.float32))
    assert bool(s2[0, 0]) and bool(t2[0, 0])
    t3, s3, b3 = classify(np.array([[9.90]]), np.array([[9.80]]), np.array([[9.9]], dtype=np.float32))
    assert bool(b3[0, 0]) and not bool(s3[0, 0])
    ok += 1

    # 4. forward returns
    opens = np.array([[1.0], [11.0], [10.0]])
    closes = np.array([[10.0], [10.5], [10.0]])
    w1, w2 = forward_returns(opens, closes)
    assert abs(w1[0, 0] - 0.1) < 1e-12, w1
    assert abs(w2[0, 0] - (10.5 / 11.0 - 1)) < 1e-12, w2
    assert w1.shape == (2, 1) and w2.shape == (2, 1)
    w1b, _ = forward_returns(np.array([[1.0], [10.0], [0.0]]), closes)
    assert np.isnan(w1b[1, 0]), w1b   # zero next-open is an unpriceable leg, not a +inf
    ok += 1

    # 5. daily clustering: three cells on one date is one draw, not three
    mask = np.array([[True], [True], [True]])
    vals = np.array([[0.10], [0.20], [0.30]])
    dts = np.array([1, 1, 2])
    d, m, c = daily_means(mask, vals, dts)
    assert d.tolist() == [1, 2] and abs(m[0] - 0.15) < 1e-12 and c.tolist() == [2, 1], (d, m, c)
    ok += 1

    # 6. tstat sanity
    mu, t = tstat([0.01] * 10)
    assert abs(mu - 0.01) < 1e-12 and t is None  # zero variance -> unmeasurable, not infinite
    mu2, t2v = tstat([0.01, 0.02, 0.03, 0.04, 0.05])
    assert abs(mu2 - 0.03) < 1e-12 and t2v > 4
    ok += 1

    # 7. verdict rules
    assert verdict_of(0.01, 3.0, 0.02, 300) == "BUYABLE_EDGE_INTACT"
    assert verdict_of(0.005, 3.0, 0.02, 300) == "BUYABLE_EDGE_PARTIAL"
    assert verdict_of(-0.001, -3.0, 0.02, 300) == "EDGE_LIVES_IN_THE_SEAL"
    assert verdict_of(0.01, 1.0, 0.02, 300) == "EDGE_LIVES_IN_THE_SEAL"   # not significant
    assert verdict_of(0.01, 3.0, 0.02, 10) == "UNMEASURABLE"
    # negative control: a strong sealed cohort does not by itself upgrade a negative broken one
    assert verdict_of(-0.005, -2.0, 0.05, 500) == "EDGE_LIVES_IN_THE_SEAL"
    ok += 1

    # 8. end-to-end on a synthetic panel: sealed and broken behave as constructed
    T, S = 60, 2
    dates = np.array([20200101 + i for i in range(T)], dtype=np.int64)
    syms = ["000001", "000002"]
    closes = np.full((T, S), 10.0)
    opens = np.full((T, S), 10.0)
    highs = np.full((T, S), 10.0)
    # every 5th day both touch the limit; sym0 seals, sym1 breaks and fades
    for t in range(0, T - 2, 5):
        highs[t, :] = 11.0
        closes[t, 0] = 11.0
        closes[t, 1] = 10.6
        opens[t + 1, :] = closes[t, :] * 1.02     # +2% overnight gap for both
        closes[t + 1, :] = opens[t + 1, :]
        highs[t + 1, :] = closes[t + 1, :]
    prev = np.vstack([np.full((1, S), np.nan), closes[:-1]])
    high_pct = (highs / prev - 1) * 100
    close_pct = (closes / prev - 1) * 100
    band = band_matrix(dates, syms)
    touched, sealed, broken = classify(high_pct, close_pct, band)
    assert sealed[:, 0].sum() == 11 and broken[:, 1].sum() == 11, (sealed.sum(), broken.sum())
    w1, _ = forward_returns(opens, closes)
    d0, m0, _ = daily_means(sealed[:-1], w1, dates[:-1])
    d1, m1, _ = daily_means(broken[:-1], w1, dates[:-1])
    assert abs(m0[0] - 0.02) < 1e-9 and abs(m1[0] - 0.02) < 1e-9, (m0, m1)
    ok += 1

    # 9. renderer is total on a known fixture
    fx = {"evidence_cutoff": "2026-11-30", "panel_freshness": {"state": "OK", "expected_settled": "2026-11-30"},
          "round_trip": 0.002, "n_events_touched": 1000, "verdict": "BUYABLE_EDGE_INTACT", "buyable_share": 0.4,
          "cohorts": {k: {"events": 10, "dates": 5, "net_w1": 0.01, "net_w1_t": 3.0, "net_x3_w1": 0.005,
                          "w2": -0.002, "w2_t": 3.0, "median_names_per_date": 2} for k in ("sealed", "broken", "control")},
          "sealed_beyond_cap": {"events": 3, "dates": 2, "net_w1": 0.03, "net_w1_t": 2.0},
          "broken_by_fade": [{"bucket": "fade_lt_2pct", "events": 5, "dates": 3, "net_w1": 0.01, "net_w1_t": 2.0}],
          "by_year": [{"year": 2025, "sealed_events": 2, "sealed_net_w1": 0.02, "sealed_t": 2.0,
                       "broken_events": 2, "broken_net_w1": 0.01, "broken_t": 2.0}]}
    block = readings_block(fx)
    assert "BUYABLE_EDGE_INTACT" in block and "2021+" in block
    ok += 1
    print(f"SELFTEST {ok}/9 PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "selftest", "check", "write-page"])
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    res = measure(census.one_way_cost())
    if args.cmd == "run":
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        io.open(OUT, "w", encoding="utf-8", newline="\n").write(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
        print(f"wrote {OUT}")
        print(f"verdict {res['verdict']} · buyable share {res['buyable_share']} · events {res['n_events_touched']:,}")
        for k, row in res["cohorts"].items():
            print(f"  {k:8s} n={row['events']:>7,} dates={row['dates']:>5,} netW1={fmt_pct(row['net_w1'])} "
                  f"{fmt_t(row['net_w1_t'])} x3={fmt_pct(row['net_x3_w1'])} W2={fmt_pct(row['w2'])}")
        return 0
    if args.cmd == "write-page":
        write_page(res)
        print("page readings written")
        return 0
    return check_page(res)


if __name__ == "__main__":
    sys.exit(main())
