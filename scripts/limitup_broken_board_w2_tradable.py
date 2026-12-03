"""Is the broken-board next-session window actually executable, or does it live where you cannot trade?

r2363 priced 342,923 touched-limit events: names that CLOSED at the cap need a queue fill
(f* unknown), names that TOUCHED and closed BELOW (炸板) are buyable at the close.  The side
finding left open was that the NEXT-SESSION window (open t+1 -> close t+1) is +0.47% gross vs
+0.14% control -- and that window is NOT LEGAL in A-shares: buying at the t+1 open and selling at
the t+1 close is the same-session round trip that T+1 forbids (the same reason
limitup_gapdown_t1_rule called its +0.90% same-session number unspendable).  So this face first
prices the window a T+1 account could actually hold, then asks whether it is tradable at all:

    W2L (legal)     buy open(t+1), sell close(t+2)   -- one full session of holding
    W2N (legal)     buy open(t+1), sell open(t+2)    -- overnight only
    W2  (illegal)   buy open(t+1), sell close(t+1)   -- printed for reference, never as the edge

Executable set defined first, priced second (all conditions are on the t+1 session):

    tradable  = broken at t, AND at t+1:
                  open is NOT at the up-limit    (an opening seal means you cannot buy)
                  close is NOT at the down-limit (a closing seal means you cannot sell)
                  amount > 0                     (something traded at all)

    filtered  = broken at t but one of the three t+1 conditions fails.  Its gross return is
                printed beside the tradable cohort, because "the money is in the names you cannot
                buy" is the most common way such an edge dies.

A t+2 closing down-limit is counted and printed rather than silently priced: the sale is assumed
to happen at the t+2 close, which is optimistic for a name that seals down that day.

Capacity is measured on the tradable cohort's own t+1 turnover (the panel's amount field, CNY):
median / p25 / p10 per event, a 5%-of-ADV single-name cap, and the per-session cap implied by the
median number of tradable names that day.

Two data windows are printed instead of one: the panel starts in 1990 but the price limit itself
only exists from 1996-12-16, so events before that date are marked-up moves, not limit touches.
VALID_FROM gates the event pool and the rows dropped are counted (r1850 family: a face is only as
usable as its weakest input day).

Verdict thresholds fixed here, before the run (on the LEGAL W2L leg):
    TRADABLE_EDGE          net W2L (x1) > 0, date-clustered t >= 2, net W2L (x3) > 0,
                           median per-event amount >= 20,000,000 CNY
    COST_KILLS_THE_WINDOW  the x1 reading passes but the x3 reading does not
    CAPACITY_TOO_THIN      the return passes but the median event cannot carry a real order
    NOT_TRADABLE           net W2L <= 0 or t < 2 on the executable set
    UNMEASURABLE           fewer than MIN_DATES distinct dates

Nothing here is a rule, a prereg or an engine input.  `--check` re-renders the page block and
fails if a digit moved.  `--selftest` is offline.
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

OUT = os.path.join(ROOT, "results", "limitup_broken_board_w2_tradable.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_BROKEN_BOARD_W2_TRADABLE.md")
PANEL = os.path.join(ROOT, "data", "cache", "p1c_local")
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

TOL = 0.05                 # percentage points, same band tolerance as the sibling faces
MIN_DATES = 200
CAPACITY_FLOOR = 2.0e7     # CNY, median per-event turnover of the tradable cohort
ADV_USE = 0.05             # 5% of one session's turnover as the single-name cap
CROWD_SHARE = 0.20         # >= 20% of broken events filtered out = worth a printed note


# ---------------------------------------------------------------- pure helpers

def t1_conditions(open_pct1, close_pct1, band1, amount1, tol=TOL):
    """The three things that stop a next-session order from being executable."""
    finite = np.isfinite(open_pct1) & np.isfinite(close_pct1)
    open_at_limit = finite & (open_pct1 >= band1 - tol)
    close_down_limit = finite & (close_pct1 <= -band1 + tol)
    no_turnover = ~(np.asarray(amount1, dtype=np.float64) > 0)
    return open_at_limit, close_down_limit, no_turnover


def split_tradable(broken_f, open_at_limit, close_down_limit, no_turnover, w2):
    """Executable vs filtered cohorts; a NaN W2 belongs to neither and is counted separately."""
    priced = broken_f & np.isfinite(w2)
    blocked = open_at_limit | close_down_limit | no_turnover
    tradable = priced & ~blocked
    filtered = priced & blocked
    return tradable, filtered, priced


def capacity_stats(amount1, mask):
    """Per-event turnover of the selected cohort -> capacity reading in CNY."""
    sel = mask & np.isfinite(amount1) & (amount1 > 0)
    if not sel.any():
        return {"events": 0, "median": None, "p25": None, "p10": None,
                "median_cap_5pct": None}
    a = np.asarray(amount1[sel], dtype=np.float64)
    med = float(np.median(a))
    return {
        "events": int(a.size),
        "median": round(med, 1),
        "p25": round(float(np.percentile(a, 25)), 1),
        "p10": round(float(np.percentile(a, 10)), 1),
        "median_cap_5pct": round(med * ADV_USE, 1),
    }


def verdict_of(net1, t1, net3, n_dates, med_amount):
    if n_dates < MIN_DATES or net1 is None or t1 is None:
        return "UNMEASURABLE"
    if net1 <= 0.0 or t1 < 2.0:
        return "NOT_TRADABLE"
    if net3 is None or net3 <= 0.0:
        return "COST_KILLS_THE_WINDOW"
    if med_amount is None or med_amount < CAPACITY_FLOOR:
        return "CAPACITY_TOO_THIN"
    return "TRADABLE_EDGE"


def year_of(dates):
    return np.asarray(dates) // 10000


# ---------------------------------------------------------------- measurement

VALID_FROM = 19961216   # the price limit itself starts here; earlier touches are marked-up moves


def legal_returns(opens, closes):
    """Per-event-index forward legs.  Row i is an event at t=i; needs t+1 and t+2 to exist.

    w2l / w2n are reachable under T+1; w2 is the same-session round trip and is illegal.
    """
    o1 = np.asarray(opens[1:-1], dtype=np.float64)
    c1 = np.asarray(closes[1:-1], dtype=np.float64)
    c2 = np.asarray(closes[2:], dtype=np.float64)
    o2 = np.asarray(opens[2:], dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        w2l = np.where(o1 > 0, c2 / o1 - 1.0, np.nan)
        w2n = np.where(o1 > 0, o2 / o1 - 1.0, np.nan)
        w2 = np.where(o1 > 0, c1 / o1 - 1.0, np.nan)
    bad = (o1 <= 0) | (c2 <= 0)
    w2l[bad] = np.nan
    bad2 = (o1 <= 0) | (o2 <= 0)
    w2n[bad2] = np.nan
    bad3 = (o1 <= 0) | (c1 <= 0)
    w2[bad3] = np.nan
    return {"w2l": w2l, "w2n": w2n, "w2_illegal": w2}


def measure(cost_one_way=None, panel=None):
    if cost_one_way is None:
        cost_one_way = census.one_way_cost()
    meta, syms, dates, arr = panel if panel is not None else census.load_panel()
    opens = np.asarray(arr["open"], dtype=np.float64)
    closes = np.asarray(arr["close"], dtype=np.float64)
    highs = np.asarray(arr["high"], dtype=np.float64)
    amount = np.asarray(np.load(os.path.join(PANEL, "amount.npy"), mmap_mode="r"), dtype=np.float64)
    band = bb.band_matrix(dates, syms)

    prev = np.vstack([np.full((1, closes.shape[1]), np.nan), closes[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        high_pct = (highs / prev - 1.0) * 100.0
        close_pct = (closes / prev - 1.0) * 100.0
    high_pct[~np.isfinite(prev)] = np.nan
    close_pct[~np.isfinite(prev)] = np.nan

    touched, sealed, broken = bb.classify(high_pct, close_pct, band)
    legs = legal_returns(opens, closes)
    ev = slice(0, len(dates) - 2)          # event rows: t with t+1 and t+2 present
    broken_e = broken[ev]
    plain_e = ~touched[ev]
    band_valid = dates[ev] >= VALID_FROM
    dropped_pre_limit = int(np.count_nonzero(broken_e & ~band_valid[:, None]))
    broken_e = broken_e & band_valid[:, None]
    plain_e = plain_e & band_valid[:, None]

    # t+1 conditions, aligned to the event rows (prev close is the event day's close)
    prev1 = closes[:-2]
    with np.errstate(divide="ignore", invalid="ignore"):
        open_pct1 = (opens[1:-1] / prev1 - 1.0) * 100.0
        close_pct1 = (closes[1:-1] / prev1 - 1.0) * 100.0
    open_pct1[~np.isfinite(prev1)] = np.nan
    close_pct1[~np.isfinite(prev1)] = np.nan
    open_at_limit, close_down_limit, no_turnover = t1_conditions(
        open_pct1, close_pct1, band[1:-1], amount[1:-1])

    tradable, filtered, priced = split_tradable(
        broken_e, open_at_limit, close_down_limit, no_turnover, legs["w2l"])

    rt = 2.0 * cost_one_way
    main = legs["w2l"]
    nets = {"x1": main - rt, "x2": main - 2.0 * rt, "x3": main - 3.0 * rt}

    def cohort_row(mask, label):
        dts, mg, cnts = bb.daily_means(mask, main, dates[ev])
        g_mu, g_t = bb.tstat(mg)
        row = {"cohort": label, "events": int(np.count_nonzero(mask & np.isfinite(main))),
               "dates": int(dts.size),
               "gross_w2l": round(g_mu, 6) if g_mu is not None else None,
               "gross_w2l_t": round(g_t, 3) if g_t is not None else None,
               "median_names_per_date": int(np.median(cnts)) if cnts.size else 0}
        for k, series in nets.items():
            _, mn, _ = bb.daily_means(mask, series, dates[ev])
            mu, t = bb.tstat(mn)
            row["net_w2l_" + k] = round(mu, 6) if mu is not None else None
            row["net_w2l_" + k + "_t"] = round(t, 3) if t is not None else None
        # the two reference legs on the same cohort
        for key in ("w2n", "w2_illegal"):
            _, mr, _ = bb.daily_means(mask, legs[key], dates[ev])
            mu, t = bb.tstat(mr)
            row["gross_" + key] = round(mu, 6) if mu is not None else None
            row["gross_" + key + "_t"] = round(t, 3) if t is not None else None
        return row

    trad_row = cohort_row(tradable, "tradable")
    filt_row = cohort_row(filtered, "filtered")
    ctrl_row = cohort_row(plain_e, "control")

    cap = capacity_stats(amount[1:-1], tradable)
    _sess_dts, _sess_m, sess_cnt = bb.daily_means(tradable, main, dates[ev])
    per_session = None
    if sess_cnt.size and cap["median_cap_5pct"] is not None:
        per_session = round(float(np.median(sess_cnt)) * cap["median_cap_5pct"], 1)

    # t+2 closing down-limit: priced at the close anyway, so count what that optimism costs
    prev2 = closes[1:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        close_pct2 = (closes[2:] / prev2 - 1.0) * 100.0
    close_pct2[~np.isfinite(prev2)] = np.nan
    t2_down = (np.isfinite(close_pct2) & (close_pct2 <= -band[2:] + TOL))

    blocked_counts = {
        "open_at_limit": int(np.count_nonzero(priced & open_at_limit)),
        "close_down_limit": int(np.count_nonzero(priced & close_down_limit)),
        "no_turnover": int(np.count_nonzero(priced & no_turnover)),
    }
    out = {
        "face": "limitup_broken_board_w2_tradable",
        "evidence_cutoff": meta.get("cutoff"),
        "panel_freshness": bb.panel_freshness(meta),
        "valid_from": VALID_FROM,
        "dropped_pre_limit_touches": dropped_pre_limit,
        "cost_one_way": cost_one_way,
        "round_trip": rt,
        "tol_pp": TOL,
        "window": {"main": "W2L = open(t+1) -> close(t+2) [legal under T+1]",
                   "reference_legal": "W2N = open(t+1) -> open(t+2)",
                   "reference_illegal": "W2 = open(t+1) -> close(t+1) [same-session, T+1 forbids]"},
        "market": {"sealed_events": int(np.count_nonzero(sealed[ev] & band_valid[:, None]
                                                        & np.isfinite(main))),
                   "broken_events": int(np.count_nonzero(priced)),
                   "tradable_events": trad_row["events"],
                   "filtered_events": filt_row["events"],
                   "filtered_share": round(filt_row["events"] / max(trad_row["events"] + filt_row["events"], 1), 4),
                   "t2_close_at_down_limit": int(np.count_nonzero(tradable & t2_down))},
        "blocked_by": blocked_counts,
        "tradable": trad_row,
        "filtered": filt_row,
        "control": ctrl_row,
        "capacity": dict(cap, per_session_cny=per_session, adv_use=ADV_USE),
        "verdict": verdict_of(trad_row["net_w2l_x1"], trad_row["net_w2l_x1_t"],
                              trad_row["net_w2l_x3"], trad_row["dates"],
                              cap["median"]),
    }

    # yearly stability of the executable set (net x1) -- a single-window edge is not a rate
    yearly = []
    yrs = year_of(dates[ev])
    rows = np.nonzero(tradable)[0]
    for y in sorted(set(yrs[rows].tolist())):
        m = tradable & (yrs == y)[:, None]
        _, mn, _ = bb.daily_means(m, nets["x1"], dates[ev])
        mu, t = bb.tstat(mn)
        yearly.append({"year": int(y), "net_w2l_x1": round(mu, 6) if mu is not None else None,
                       "t": round(t, 3) if t is not None else None,
                       "events": int(np.count_nonzero(m))})
    out["yearly"] = yearly

    crowd_note = None
    if out["market"]["filtered_share"] >= CROWD_SHARE:
        fg = filt_row["gross_w2l"]
        ft = filt_row["gross_w2l_t"]
        if fg is not None and ft is not None and fg > 0 and ft >= 2.0:
            crowd_note = ("MONEY_SITS_WHERE_YOU_CANNOT_BUY: the filtered cohort earns "
                          "%+.3f%% gross (t=%.2f) on %d events -- %.1f%% of all broken events."
                          % (fg * 100.0, ft, filt_row["events"],
                             100.0 * out["market"]["filtered_share"]))
        else:
            crowd_note = ("FILTERED_COHORT_NOT_BETTER: %+.3f%% gross (t=%s) on %.1f%% of events, "
                          "so the t+1 blocks are not where the money went."
                          % ((fg or 0.0) * 100.0, "n/a" if ft is None else "%.2f" % ft,
                             100.0 * out["market"]["filtered_share"]))
    out["crowd_note"] = crowd_note
    return out


# ---------------------------------------------------------------- page

def render_block(res):
    L = []
    L.append(MARK_BEGIN)
    L.append("")
    L.append("| item | value |")
    L.append("|---|---|")
    L.append("| evidence cutoff | %s |" % res["evidence_cutoff"])
    L.append("| panel freshness | %s |" % res["panel_freshness"]["state"])
    L.append("| price-limit era starts | %d |" % res["valid_from"])
    L.append("| pre-limit touches dropped | %d |" % res["dropped_pre_limit_touches"])
    L.append("| broken-at-t events (priced) | %d |" % res["market"]["broken_events"])
    L.append("| of which tradable at t+1 | %d (%.1f%%) |" %
             (res["market"]["tradable_events"], 100.0 * res["market"]["tradable_events"] /
              max(res["market"]["broken_events"], 1)))
    L.append("| filtered out at t+1 | %d (%.1f%%) |" %
             (res["market"]["filtered_events"], 100.0 * res["market"]["filtered_share"]))
    L.append("| blocked: open at up-limit / close at down-limit / no turnover | %d / %d / %d |" %
             (res["blocked_by"]["open_at_limit"], res["blocked_by"]["close_down_limit"],
              res["blocked_by"]["no_turnover"]))
    L.append("| t+2 closed at the down-limit (priced at that close) | %d |" %
             res["market"]["t2_close_at_down_limit"])
    L.append("")
    L.append("| cohort | events | dates | gross W2L | t | net x1 | t | net x3 | t |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for key in ("tradable", "filtered", "control"):
        r = res[key]
        L.append("| %s | %d | %d | %s | %s | %s | %s | %s | %s |" % (
            r["cohort"], r["events"], r["dates"],
            _pc(r["gross_w2l"]), _n(r["gross_w2l_t"]),
            _pc(r["net_w2l_x1"]), _n(r["net_w2l_x1_t"]),
            _pc(r["net_w2l_x3"]), _n(r["net_w2l_x3_t"])))
    L.append("")
    L.append("| reference legs on the tradable cohort | gross | t |")
    L.append("|---|---|---|")
    t = res["tradable"]
    L.append("| W2N open(t+1)->open(t+2) [legal] | %s | %s |" %
             (_pc(t["gross_w2n"]), _n(t["gross_w2n_t"])))
    L.append("| W2 open(t+1)->close(t+1) [T+1 forbids] | %s | %s |" %
             (_pc(t["gross_w2_illegal"]), _n(t["gross_w2_illegal_t"])))
    L.append("")
    c = res["capacity"]
    L.append("| capacity (tradable, t+1 turnover) | CNY |")
    L.append("|---|---|")
    L.append("| median per event | %s |" % _cny(c["median"]))
    L.append("| p25 / p10 per event | %s / %s |" % (_cny(c["p25"]), _cny(c["p10"])))
    L.append("| single-name cap (5%% of ADV) | %s |" % _cny(c["median_cap_5pct"]))
    L.append("| per-session cap (median names x cap) | %s |" % _cny(c["per_session_cny"]))
    L.append("")
    L.append("| year | net W2L x1 | t | events |")
    L.append("|---|---|---|---|")
    for r in res["yearly"]:
        L.append("| %d | %s | %s | %d |" % (r["year"], _pc(r["net_w2l_x1"]), _n(r["t"]), r["events"]))
    L.append("")
    L.append("**verdict: %s**" % res["verdict"])
    if res.get("crowd_note"):
        L.append("")
        L.append(res["crowd_note"])
    L.append("")
    L.append(MARK_END)
    return "\n".join(L) + "\n"


def _pc(v):
    return "n/a" if v is None else "%+.3f%%" % (100.0 * v)


def _n(v):
    return "n/a" if v is None else "%.2f" % v


def _cny(v):
    if v is None:
        return "n/a"
    if v >= 1e8:
        return "%.2f 亿" % (v / 1e8)
    if v >= 1e4:
        return "%.0f 万" % (v / 1e4)
    return "%.0f" % v


def write_page(res):
    block = render_block(res)
    if os.path.exists(PAGE):
        text = io.open(PAGE, encoding="utf-8").read()
    else:
        text = ("# 炸板股次日窗口能不能真的做\n\n"
                "本页读数由 `scripts/limitup_broken_board_w2_tradable.py` 渲染，禁止手改。\n\n")
    if MARK_BEGIN in text and MARK_END in text:
        head, rest = text.split(MARK_BEGIN, 1)
        _, tail = rest.split(MARK_END, 1)
        text = head + block + tail
    else:
        text = text.rstrip() + "\n\n" + block
    io.open(PAGE, "w", encoding="utf-8", newline="\n").write(text)
    return block


def check_page(res):
    block = render_block(res)
    if not os.path.exists(PAGE):
        print("CHECK FAILED: page missing")
        return 3
    text = io.open(PAGE, encoding="utf-8").read()
    if MARK_BEGIN not in text or MARK_END not in text:
        print("CHECK FAILED: marker block missing")
        return 3
    live = text.split(MARK_BEGIN, 1)[1].split(MARK_END, 1)[0]
    want = block.split(MARK_BEGIN, 1)[1].split(MARK_END, 1)[0]
    if live.strip() != want.strip():
        import difflib
        diff = list(difflib.unified_diff(want.strip().splitlines(), live.strip().splitlines(),
                                         "re-derived", "on disk", lineterm="", n=1))
        print("CHECK FAILED: page readings differ from a re-derivation")
        for line in diff[:20]:
            print("  " + line)
        return 3
    print("CHECK OK: %d bytes of readings match the re-derivation" % len(want))
    return 0


def code_sha():
    """Identity of the rules that produced the face (short, and stable across whitespace)."""
    import hashlib
    with io.open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def cheap_meta():
    """The panel's own stamp, without loading 5 arrays: this is all freshness needs."""
    return json.load(io.open(os.path.join(census.PANEL, "meta.json"), encoding="utf-8"))


def check_face():
    """Two cheap outside questions first; the page is only compared against the stored face.

    r2376: `--check` used to call measure() (~60s) purely to compare the page with a number
    it had just recomputed, so the chain could never afford to ask it every round and this
    face would sit on whichever bar it was born on (r1850 / r1935).  The questions that
    actually move are answered without touching the panel:
      (1) did the collector settle a later bar than the one this face priced  -> STALE
      (2) was this face written by this file                                  -> STALE
    STALE is the only word the chain pays a rebuild for, so a page that disagrees with its
    own face on unchanged inputs stays CHECK FAILED and never buys a rewrite (r1345 trap).
    """
    if not os.path.exists(OUT):
        try:
            where = os.path.relpath(OUT, ROOT)
        except ValueError:  # a temp face on another drive
            where = OUT
        print("STALE: face missing -- nothing priced yet (%s)" % where)
        return 3
    res = json.load(io.open(OUT, encoding="utf-8"))
    cur = code_sha()
    was = res.get("code_sha")
    if was != cur:
        print("STALE: face was written by code %s, this file is %s -- re-derive, the rule may "
              "have moved" % (was or "(unrecorded)", cur))
        return 3
    try:
        fr = bb.panel_freshness(cheap_meta())
    except Exception as exc:  # noqa: BLE001 -- an unreadable cache is not a fresh one
        print("CHECK UNVERIFIED: panel cache unreadable (%s) -- not called fresh" % exc)
        return 2
    if fr.get("state") == "STALE":
        print("STALE: face priced cutoff %s, collector settled %s"
              % (fr.get("cutoff"), fr.get("expected_settled")))
        return 3
    if fr.get("state") != "OK":
        print("CHECK UNVERIFIED: freshness unmeasurable (%s) -- not called fresh"
              % json.dumps(fr, ensure_ascii=False))
        return 2
    # r2411: the question above is about the CACHE -- is the panel older than the collector.  It
    # answered OK while this face was priced on 2026-12-01 over a panel that already carried
    # 2026-12-02, and the closing line then printed "face cutoff 2026-12-01 = panel 2026-12-02",
    # an equals sign between two different days.  Ask the face its own age against the panel.
    priced = res.get("evidence_cutoff")
    on_panel = fr.get("cutoff")
    if priced and on_panel and str(priced) < str(on_panel):
        print("STALE: face priced bar %s, the panel already carries %s -- the face is behind the "
              "panel, not merely older than the collector" % (priced, on_panel))
        return 3
    rc = check_page(res)
    if rc == 0:
        print("CHECK OK: face priced bar %s, panel carries %s, collector settled %s"
              % (priced, on_panel, fr.get("expected_settled")))
    return rc


# ---------------------------------------------------------------- selftest

def selftest():
    ok = 0
    total = 0

    def leg(name, cond):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print("  FAIL:", name)

    # L1: an opening seal is not buyable
    op = np.array([[10.0, 0.0]])
    cp = np.array([[10.0, 0.0]])
    band = np.array([[9.9, 9.9]])
    amt = np.array([[1e8, 1e8]])
    oa, cd, nt = t1_conditions(op, cp, band, amt)
    leg("open at the cap is blocked (10.0 >= 9.9-0.05)", bool(oa[0, 0]))
    leg("flat open is not blocked", not bool(oa[0, 1]))

    # L2: a closing down-limit is not sellable
    op2 = np.array([[0.0, 0.0]])
    cp2 = np.array([[-10.0, -9.0]])
    oa2, cd2, nt2 = t1_conditions(op2, cp2, band, amt)
    leg("close at the down cap is blocked", bool(cd2[0, 0]))
    leg("close 1pp above the down cap is allowed", not bool(cd2[0, 1]))

    # L3: zero turnover blocks
    amt3 = np.array([[0.0, 5e7]])
    oa3, cd3, nt3 = t1_conditions(np.zeros((1, 2)), np.zeros((1, 2)), band, amt3)
    leg("no-turnover cell is blocked", bool(nt3[0, 0]))
    leg("turnover cell passes", not bool(nt3[0, 1]))

    # L4: cohort split never double-counts and never prices a NaN
    broken = np.array([[True, True, True, False]])
    oa4 = np.array([[True, False, False, False]])
    cd4 = np.array([[False, True, False, False]])
    nt4 = np.array([[False, False, False, False]])
    w2 = np.array([[0.01, 0.01, 0.03, 0.02]])
    tr, fi, pr = split_tradable(broken, oa4, cd4, nt4, w2)
    leg("tradable = priced and unblocked", int(tr.sum()) == 1 and bool(tr[0, 2]))
    leg("filtered = priced and blocked", int(fi.sum()) == 2)
    leg("non-broken cell is in neither cohort", not bool(tr[0, 3] or fi[0, 3]))
    w2n = w2.copy()
    w2n[0, 2] = np.nan
    trn, fin, _ = split_tradable(broken, oa4, cd4, nt4, w2n)
    leg("NaN W2 is in neither cohort", not bool(trn[0, 2] or fin[0, 2]))

    # L5: capacity uses the cohort's own turnover
    amt5 = np.array([[1e8, 2e8, 3e8, 1e12]])
    m5 = np.array([[True, True, True, False]])
    cap = capacity_stats(amt5, m5)
    leg("capacity median over the cohort only", abs(cap["median"] - 2e8) < 1.0)
    leg("5%% cap is a fifth of a percent... of the median", abs(cap["median_cap_5pct"] - 1e7) < 1.0)

    # L6: verdict branches
    leg("negative net -> NOT_TRADABLE", verdict_of(-0.001, 5.0, 0.01, 500, 1e9) == "NOT_TRADABLE")
    leg("weak t -> NOT_TRADABLE", verdict_of(0.001, 1.0, 0.001, 500, 1e9) == "NOT_TRADABLE")
    leg("x3 kills -> COST_KILLS", verdict_of(0.002, 3.0, -0.001, 500, 1e9) == "COST_KILLS_THE_WINDOW")
    leg("thin event -> CAPACITY_TOO_THIN", verdict_of(0.002, 3.0, 0.001, 500, 1e6) == "CAPACITY_TOO_THIN")
    leg("all pass -> TRADABLE_EDGE", verdict_of(0.002, 3.0, 0.001, 500, 1e8) == "TRADABLE_EDGE")
    leg("short history -> UNMEASURABLE", verdict_of(0.002, 3.0, 0.001, 10, 1e8) == "UNMEASURABLE")

    # L7: page rendering is stable for the same payload (marker block round trips)
    def _cohort(name, events, dates, g, gt, n1, n1t, n3, n3t, per):
        return {"cohort": name, "events": events, "dates": dates,
                "gross_w2l": g, "gross_w2l_t": gt, "net_w2l_x1": n1, "net_w2l_x1_t": n1t,
                "net_w2l_x2": (n1 + n3) / 2.0 if n1 is not None and n3 is not None else None,
                "net_w2l_x2_t": n1t, "net_w2l_x3": n3, "net_w2l_x3_t": n3t,
                "gross_w2n": g / 2.0, "gross_w2n_t": gt, "gross_w2_illegal": g * 1.5,
                "gross_w2_illegal_t": gt, "median_names_per_date": per}

    fake = {"evidence_cutoff": "2026-11-30", "panel_freshness": {"state": "OK"},
            "valid_from": 19961216, "dropped_pre_limit_touches": 7,
            "market": {"broken_events": 10, "tradable_events": 8, "filtered_events": 2,
                       "filtered_share": 0.2, "t2_close_at_down_limit": 1},
            "blocked_by": {"open_at_limit": 1, "close_down_limit": 1, "no_turnover": 0},
            "tradable": _cohort("tradable", 8, 5, 0.004, 3.0, 0.001, 2.0, 0.0005, 1.2, 2),
            "filtered": _cohort("filtered", 2, 2, -0.01, -1.0, -0.013, -1.2, -0.016, -1.4, 1),
            "control": _cohort("control", 100, 5, 0.001, 1.0, -0.001, -1.0, -0.003, -2.0, 20),
            "capacity": {"events": 8, "median": 1e8, "p25": 5e7, "p10": 1e7,
                         "median_cap_5pct": 5e6, "per_session_cny": 1e7, "adv_use": 0.05},
            "yearly": [{"year": 2021, "net_w2l_x1": 0.001, "t": 2.0, "events": 4}],
            "verdict": "TRADABLE_EDGE", "crowd_note": None}
    b1 = render_block(fake)
    b2 = render_block(fake)
    leg("render is deterministic", b1 == b2)
    leg("render carries the verdict", "TRADABLE_EDGE" in b1)
    leg("render names the blocked counts", "1 / 1 / 0" in b1)
    leg("render marks the illegal leg as forbidden", "T+1 forbids" in b1)

    # L8: the legal-window algebra itself (T+1 forbids the same-session round trip)
    o = np.array([[0.0], [10.0], [11.0], [12.0]])
    c = np.array([[9.0], [10.5], [11.5], [12.5]])
    r = legal_returns(o, c)
    leg("W2L = close(t+2)/open(t+1)-1", abs(r["w2l"][0] - (11.5 / 10.0 - 1.0)) < 1e-12)
    leg("W2N = open(t+2)/open(t+1)-1", abs(r["w2n"][0] - (11.0 / 10.0 - 1.0)) < 1e-12)
    leg("W2 illegal leg uses the t+1 close", abs(r["w2_illegal"][0] - (10.5 / 10.0 - 1.0)) < 1e-12)
    o_bad = o.copy()
    o_bad[2, 0] = 0.0
    leg("W2L refuses a zero t+1 open", not np.isfinite(legal_returns(o_bad, c)["w2l"][1]))

    # --- r2376: the check has to be able to SAY stale, and must not buy a rewrite when the
    # page merely disagrees with its own face.  Behaviour legs on temp paths, collector stubbed.
    import contextlib
    import tempfile

    global OUT, PAGE
    keep_out, keep_page, real_fresh = OUT, PAGE, bb.panel_freshness
    tmpdir = tempfile.mkdtemp(prefix="w2trad_selftest_")
    try:
        OUT = os.path.join(tmpdir, "face.json")
        PAGE = os.path.join(tmpdir, "page.md")
        # the fixture face is priced on 2026-11-30, so "the panel is fresh" must mean the panel
        # itself carries 2026-11-30 -- otherwise the new face-age leg below fires on every leg.
        bb.panel_freshness = lambda meta: {"cutoff": "2026-11-30",
                                           "expected_settled": "2026-11-30", "state": "OK"}

        def run_check():
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_ = check_face()
            return rc_, buf.getvalue()

        rc_, out = run_check()
        leg("a missing face is STALE, not a silent pass", rc_ == 3 and "STALE" in out)

        io.open(OUT, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"code_sha": "deadbeefdeadbeef", "evidence_cutoff": "2026-12-01"}))
        rc_, out = run_check()
        leg("a face written by another rule set is STALE", rc_ == 3 and "STALE" in out)

        fake["code_sha"] = code_sha()
        io.open(OUT, "w", encoding="utf-8", newline="\n").write(json.dumps(fake))
        block = render_block(fake)
        io.open(PAGE, "w", encoding="utf-8", newline="\n").write("head\n\n" + block)
        rc_, out = run_check()
        leg("a fresh face whose page agrees is OK", rc_ == 0 and "CHECK OK" in out)

        io.open(PAGE, "w", encoding="utf-8", newline="\n").write(
            "head\n\n" + block.replace("| 8 |", "| 9 |", 1))
        rc_, out = run_check()
        leg("a page that disagrees on unchanged inputs is CHECK FAILED, never STALE",
            rc_ == 3 and "CHECK FAILED" in out and "STALE" not in out)

        bb.panel_freshness = lambda meta: {"cutoff": "2026-11-30",
                                           "expected_settled": "2026-12-01", "state": "STALE"}
        io.open(PAGE, "w", encoding="utf-8", newline="\n").write("head\n\n" + block)
        rc_, out = run_check()
        leg("a face priced on an older bar than the collector settled is STALE",
            rc_ == 3 and "STALE" in out and "priced cutoff 2026-11-30" in out)

        # r2411: the face's own age against the panel (the 2026-12-01 face over a 2026-12-02
        # panel that the collector had already settled -- both cache questions green, face old).
        bb.panel_freshness = lambda meta: {"cutoff": "2026-12-02",
                                           "expected_settled": "2026-12-02", "state": "OK"}
        rc_, out = run_check()
        leg("a face one bar behind a settled panel is STALE, naming both bars",
            rc_ == 3 and "STALE" in out and "2026-11-30" in out and "2026-12-02" in out)

        bb.panel_freshness = lambda meta: {"cutoff": "2026-12-01", "expected_settled": None,
                                           "state": "UNMEASURABLE"}
        rc_, out = run_check()
        leg("an unreadable collector settles nothing -- unverified, not fresh",
            rc_ == 2 and "UNVERIFIED" in out)
    finally:
        OUT, PAGE = keep_out, keep_page
        bb.panel_freshness = real_fresh
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("selftest %d/%d" % (ok, total))
    return 0 if ok == total else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--write", action="store_true", help="render the page block in place")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.check:
        return check_face()
    res = measure()
    res["code_sha"] = code_sha()
    if args.write:
        write_page(res)
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(
        json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in ("evidence_cutoff", "verdict", "market",
                                          "blocked_by", "crowd_note")}, ensure_ascii=False))
    print("tradable: %s" % json.dumps(res["tradable"], ensure_ascii=False))
    print("filtered: %s" % json.dumps(res["filtered"], ensure_ascii=False))
    print("capacity: %s" % json.dumps(res["capacity"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
