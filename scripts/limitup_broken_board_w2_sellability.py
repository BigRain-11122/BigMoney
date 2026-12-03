"""Can you actually GET OUT of the W2L window, or is the exit price the one you cannot trade?

r2374 priced the legal window (buy open(t+1) -> sell close(t+2), +0.267% net at x1, t=6.36)
and disclosed in one line that 2,644 of those names CLOSED at the down-limit on t+2, i.e. the
sale was booked at a price a sealed seller never gets.  That disclosure is the whole question
of this face: the entry side was already filtered for "can I buy", the exit side was not.

The exit policy priced here (fixed before the run, applied identically to every cohort):

    default exit   close(t+2)                      -- only if that close is NOT at the down-limit
    blocked exit   first session open on t+3, t+4, ... t+(2+MAX_WAIT) whose OPEN is not at the
                   down-limit (a seal at the open means no sale at that print)
    unresolved     no such open inside MAX_WAIT sessions -> the t+2 close is kept, the event is
                   COUNTED as unresolved and printed beside the reading, never folded in silently

Applying the same policy to the control cohort is what makes the comparison fair: if the whole
market has sealed exits that week, the tradable cohort is not worse because of the strategy.

Predeclared verdict (on the penalised legal leg, net x1, date-clustered t):
    SURVIVES_ADVERSE_EXIT   net x1 > 0, t >= 2, net x3 > 0, optimism cost < 50% of the edge
    SURVIVES_THINLY         net x1 > 0 but t < 2 or net x3 <= 0 or optimism >= 50%
    DIES_ON_THE_EXIT        net x1 <= 0 while the optimistic reading was positive
    UNMEASURABLE            fewer than MIN_DATES distinct dates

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
import limitup_broken_board_w2_tradable as w2mod  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_broken_board_w2_sellability.json")
PAGE = os.path.join(ROOT, "research", "LIMITUP_BROKEN_BOARD_W2_SELLABILITY.md")
MARK_BEGIN = "<!-- BEGIN READINGS -->"
MARK_END = "<!-- END READINGS -->"

TOL = w2mod.TOL          # percentage points, same band tolerance as the sibling faces
MIN_DATES = 200
MAX_WAIT = 5             # sessions after t+2 before the exit is called unresolved
VALID_FROM = w2mod.VALID_FROM
OPTIMISM_SHARE = 0.50    # the adverse policy may eat at most half of the optimistic edge


# ---------------------------------------------------------------- pure helpers

def absolute_open_pct(opens, closes):
    """Open return (%) per session index: opens[s] vs closes[s-1]."""
    opens = np.asarray(opens, dtype=np.float64)
    closes = np.asarray(closes, dtype=np.float64)
    prev = np.vstack([np.full((1, closes.shape[1]), np.nan), closes[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = (opens / prev - 1.0) * 100.0
    pct[~np.isfinite(prev)] = np.nan
    return pct


def exit_plan(opens, closes, band, tol=TOL, max_wait=MAX_WAIT):
    """Exit price per event row (event at t; buy open(t+1); planned sale close(t+2)).

    Returns exit_px (n-2 x S), wait (0 = sold at the t+2 close, k = sold at the open of
    session t+2+k), unresolved (bool), sealed_t2 (bool).  A zero/non-finite price never
    counts as a sale, at the seal or at any later open.
    """
    opens = np.asarray(opens, dtype=np.float64)
    closes = np.asarray(closes, dtype=np.float64)
    band = np.asarray(band, dtype=np.float64)
    n = len(closes)
    n_ev = n - 2
    if n_ev <= 0:
        empty = np.zeros((max(n_ev, 0), closes.shape[1]), dtype=bool)
        return {"exit_px": np.full((max(n_ev, 0), closes.shape[1]), np.nan),
                "wait": np.zeros((max(n_ev, 0), closes.shape[1]), dtype=int),
                "unresolved": empty, "sealed_t2": empty}

    open_pct = absolute_open_pct(opens, closes)
    prev2 = closes[1:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        close_pct2 = (closes[2:] / prev2 - 1.0) * 100.0
    close_pct2[~np.isfinite(prev2)] = np.nan
    sealed = np.isfinite(close_pct2) & (close_pct2 <= -band[2:] + tol)

    exit_px = closes[2:].copy()
    wait = np.zeros(exit_px.shape, dtype=int)
    pending = sealed | ~np.isfinite(exit_px)

    for k in range(1, int(max_wait) + 1):
        s = 2 + k
        if s >= n:
            break
        rows = n - s
        if rows <= 0:
            break
        cand = opens[s:]
        sellable = (np.isfinite(open_pct[s:]) & (open_pct[s:] > -band[s:] + tol)
                    & np.isfinite(cand) & (cand > 0))
        take = pending[:rows] & sellable
        if take.any():
            view = exit_px[:rows]
            view[take] = cand[take]
            wait[:rows][take] = k
            pending[:rows] &= ~take

    return {"exit_px": exit_px, "wait": wait, "unresolved": pending, "sealed_t2": sealed}


def window_return(buy, sell):
    """Buy price / sell price -> simple return, refusing non-positive legs."""
    buy = np.asarray(buy, dtype=np.float64)
    sell = np.asarray(sell, dtype=np.float64)
    ok = np.isfinite(buy) & np.isfinite(sell) & (buy > 0) & (sell > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = sell / buy - 1.0
    r[~ok] = np.nan
    return r


def wait_histogram(wait, mask):
    """How many events needed a blocked sale, and how long it took."""
    if not mask.any():
        return {"sold_at_t2_close": 0, "waited_1": 0, "waited_2": 0, "waited_3_plus": 0}
    w = np.asarray(wait[mask], dtype=int)
    return {"sold_at_t2_close": int(np.count_nonzero(w == 0)),
            "waited_1": int(np.count_nonzero(w == 1)),
            "waited_2": int(np.count_nonzero(w == 2)),
            "waited_3_plus": int(np.count_nonzero(w >= 3))}


def verdict_of(net1, t1, net3, opt1, n_dates):
    if n_dates < MIN_DATES or net1 is None or t1 is None:
        return "UNMEASURABLE"
    if net1 <= 0.0 and opt1 is not None and opt1 > 0.0:
        return "DIES_ON_THE_EXIT"
    if net1 <= 0.0 or t1 < 2.0 or net3 is None or net3 <= 0.0:
        return "SURVIVES_THINLY"
    if opt1 is not None and opt1 > 0.0 and (opt1 - net1) >= OPTIMISM_SHARE * opt1:
        return "SURVIVES_THINLY"
    return "SURVIVES_ADVERSE_EXIT"


def verdict_reason(net1, t1, net3, opt1, n_dates):
    """Which condition produced the verdict, in words -- a bare label hides the binding one."""
    if n_dates < MIN_DATES or net1 is None or t1 is None:
        return "fewer than %d distinct dates, nothing to judge" % MIN_DATES
    if net1 <= 0.0:
        return ("the adverse exit turns the edge negative (%+.3f%% net vs %+.3f%% optimistic)"
                % (100.0 * net1, 100.0 * (opt1 or 0.0)))
    if t1 < 2.0:
        return "edge stays positive but t=%.2f is below the 2.0 bar" % t1
    if net3 is None or net3 <= 0.0:
        return ("x1 survives (%+.3f%%) but x3 cost does not (%s): the window is thin by cost, "
                "not by the exit" % (100.0 * net1,
                                     "n/a" if net3 is None else "%+.3f%%" % (100.0 * net3)))
    if opt1 is not None and opt1 > 0.0 and (opt1 - net1) >= OPTIMISM_SHARE * opt1:
        return ("the enforced wait eats %.0f%% of the optimistic edge (%.3f of %.3f pp)"
                % (100.0 * (opt1 - net1) / opt1, 100.0 * (opt1 - net1), 100.0 * opt1))
    return "positive, t>=2, x3 positive and the wait costs under half the edge"


# ---------------------------------------------------------------- measurement

def measure(cost_one_way=None, panel=None):
    if cost_one_way is None:
        cost_one_way = census.one_way_cost()
    meta, syms, dates, arr = panel if panel is not None else census.load_panel()
    opens = np.asarray(arr["open"], dtype=np.float64)
    closes = np.asarray(arr["close"], dtype=np.float64)
    highs = np.asarray(arr["high"], dtype=np.float64)
    amount = np.asarray(np.load(os.path.join(w2mod.PANEL, "amount.npy"), mmap_mode="r"),
                        dtype=np.float64)
    band = bb.band_matrix(dates, syms)

    prev = np.vstack([np.full((1, closes.shape[1]), np.nan), closes[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        high_pct = (highs / prev - 1.0) * 100.0
        close_pct = (closes / prev - 1.0) * 100.0
    high_pct[~np.isfinite(prev)] = np.nan
    close_pct[~np.isfinite(prev)] = np.nan
    touched, _sealed, broken = bb.classify(high_pct, close_pct, band)

    plan = exit_plan(opens, closes, band)
    buy = opens[1:-1]
    opt = window_return(buy, closes[2:])
    adv = window_return(buy, plan["exit_px"])

    ev = slice(0, len(dates) - 2)
    band_valid = dates[ev] >= VALID_FROM
    broken_e = broken[ev] & band_valid[:, None]
    plain_e = ~touched[ev] & band_valid[:, None]

    prev1 = closes[:-2]
    with np.errstate(divide="ignore", invalid="ignore"):
        open_pct1 = (opens[1:-1] / prev1 - 1.0) * 100.0
        close_pct1 = (closes[1:-1] / prev1 - 1.0) * 100.0
    open_pct1[~np.isfinite(prev1)] = np.nan
    close_pct1[~np.isfinite(prev1)] = np.nan
    open_at_limit, close_down_limit, no_turnover = w2mod.t1_conditions(
        open_pct1, close_pct1, band[1:-1], amount[1:-1])

    tradable, filtered, _priced = w2mod.split_tradable(
        broken_e, open_at_limit, close_down_limit, no_turnover, opt)

    rt = 2.0 * cost_one_way
    dates_ev = dates[ev]

    def cohort(mask, label):
        # both policies must be measurable on the SAME events, or the two rows are not comparable
        mask = mask & np.isfinite(opt) & np.isfinite(adv)
        row = {"cohort": label}
        for tag, series in (("optimistic", opt), ("adverse", adv)):
            dts, mg, cnts = bb.daily_means(mask, series, dates_ev)
            mu, t = bb.tstat(mg)
            row[tag] = {"events": int(np.count_nonzero(mask & np.isfinite(series))),
                        "dates": int(dts.size),
                        "gross": round(mu, 6) if mu is not None else None,
                        "t": round(t, 3) if t is not None else None}
            for k, scale in (("x1", 1.0), ("x3", 3.0)):
                _, mn, _ = bb.daily_means(mask, series - scale * rt, dates_ev)
                mu2, t2 = bb.tstat(mn)
                row[tag]["net_" + k] = round(mu2, 6) if mu2 is not None else None
                row[tag]["net_" + k + "_t"] = round(t2, 3) if t2 is not None else None
        row["wait"] = wait_histogram(plan["wait"], mask)
        row["unresolved"] = int(np.count_nonzero(mask & plan["unresolved"]))
        diff = adv - opt
        sel = mask & (plan["wait"] > 0)
        row["penalised_events"] = int(np.count_nonzero(sel))
        row["penalised_mean_cost"] = round(float(np.mean(diff[sel])), 6) if sel.any() else None
        _, md, _ = bb.daily_means(mask, diff, dates_ev)
        mu_d, t_d = bb.tstat(md)
        row["paired"] = {"events": int(np.count_nonzero(mask)),
                         "mean_adverse_minus_optimistic": round(mu_d, 6) if mu_d is not None else None,
                         "t": round(t_d, 3) if t_d is not None else None}
        return row

    trad_row = cohort(tradable, "tradable")
    ctrl_row = cohort(plain_e, "control")

    cap = w2mod.capacity_stats(amount[1:-1], tradable)
    pen_sel = tradable & (plan["wait"] > 0)
    cap_pen = w2mod.capacity_stats(amount[1:-1], pen_sel)
    _sd, _sm, sess_cnt = bb.daily_means(tradable, opt, dates_ev)
    per_session = None
    if sess_cnt.size and cap["median_cap_5pct"] is not None:
        per_session = round(float(np.median(sess_cnt)) * cap["median_cap_5pct"], 1)

    out = {
        "face": "limitup_broken_board_w2_sellability",
        "evidence_cutoff": meta.get("cutoff"),
        "panel_freshness": bb.panel_freshness(meta),
        "valid_from": VALID_FROM,
        "cost_one_way": cost_one_way,
        "round_trip": rt,
        "tol_pp": TOL,
        "max_wait_sessions": MAX_WAIT,
        "window": {"entry": "open(t+1) [tradable filter on t+1: no open seal, no close down-limit, turnover > 0]",
                   "optimistic_exit": "close(t+2) unconditionally",
                   "adverse_exit": "close(t+2) if not sealed down, else first non-sealed open in t+3..t+(2+MAX_WAIT)",
                   "unresolved": "kept at the t+2 close and counted, never folded in silently"},
        "market": {"tradable_events": trad_row["optimistic"]["events"],
                   "filtered_events": int(np.count_nonzero(filtered & np.isfinite(opt))),
                   "t2_close_at_down_limit": int(np.count_nonzero(tradable & plan["sealed_t2"])),
                   "unresolved_exits": trad_row["unresolved"]},
        "tradable": trad_row,
        "control": ctrl_row,
        "capacity": dict(cap, per_session_cny=per_session, adv_use=w2mod.ADV_USE),
        "capacity_penalised_subset": cap_pen,
        "exit_toll_vs_control": {
            "tradable_paired": trad_row["paired"]["mean_adverse_minus_optimistic"],
            "control_paired": ctrl_row["paired"]["mean_adverse_minus_optimistic"],
            "ratio": (round(trad_row["paired"]["mean_adverse_minus_optimistic"]
                            / ctrl_row["paired"]["mean_adverse_minus_optimistic"], 3)
                      if ctrl_row["paired"]["mean_adverse_minus_optimistic"] else None)},
        "verdict": verdict_of(trad_row["adverse"]["net_x1"], trad_row["adverse"]["net_x1_t"],
                              trad_row["adverse"]["net_x3"],
                              trad_row["optimistic"]["net_x1"], trad_row["adverse"]["dates"]),
        "verdict_reason": verdict_reason(trad_row["adverse"]["net_x1"],
                                         trad_row["adverse"]["net_x1_t"],
                                         trad_row["adverse"]["net_x3"],
                                         trad_row["optimistic"]["net_x1"],
                                         trad_row["adverse"]["dates"]),
    }

    yrs = dates_ev // 10000
    yearly = []
    adv_n1 = adv - rt
    for y in sorted(set(yrs[np.nonzero(tradable)[0]].tolist())):
        m = tradable & (yrs == y)[:, None]
        _, mn, _ = bb.daily_means(m, adv_n1, dates_ev)
        mu, t = bb.tstat(mn)
        _, mo, _ = bb.daily_means(m, opt - rt, dates_ev)
        mu_o, _to = bb.tstat(mo)
        yearly.append({"year": int(y),
                       "net_x1_adverse": round(mu, 6) if mu is not None else None,
                       "t": round(t, 3) if t is not None else None,
                       "net_x1_optimistic": round(mu_o, 6) if mu_o is not None else None,
                       "events": int(np.count_nonzero(m))})
    out["yearly"] = yearly
    return out


# ---------------------------------------------------------------- page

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


def render_block(res):
    L = [MARK_BEGIN, ""]
    L.append("| item | value |")
    L.append("|---|---|")
    L.append("| evidence cutoff | %s |" % res["evidence_cutoff"])
    L.append("| panel freshness | %s |" % res["panel_freshness"]["state"])
    L.append("| tradable events (from r2374 filter) | %d |" % res["market"]["tradable_events"])
    L.append("| t+2 closed at the down-limit | %d |" % res["market"]["t2_close_at_down_limit"])
    L.append("| exits that had to wait for an open | %d |" % res["tradable"]["penalised_events"])
    L.append("| exits still unresolved after %d sessions | %d |" %
             (res["max_wait_sessions"], res["market"]["unresolved_exits"]))
    L.append("")
    L.append("| cohort | exit policy | events | dates | gross | t | net x1 | t | net x3 | t |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for key in ("tradable", "control"):
        r = res[key]
        for tag, label in (("optimistic", "close(t+2)"), ("adverse", "adverse")):
            b = r[tag]
            L.append("| %s | %s | %d | %d | %s | %s | %s | %s | %s | %s |" % (
                r["cohort"], label, b["events"], b["dates"],
                _pc(b["gross"]), _n(b["t"]),
                _pc(b["net_x1"]), _n(b["net_x1_t"]),
                _pc(b["net_x3"]), _n(b["net_x3_t"])))
    L.append("")
    L.append("| cohort | paired events | adverse - optimistic | t |")
    L.append("|---|---|---|---|")
    for key in ("tradable", "control"):
        r = res[key]["paired"]
        L.append("| %s | %d | %s | %s |" % (res[key]["cohort"], r["events"],
                                            _pc(r["mean_adverse_minus_optimistic"]), _n(r["t"])))
    L.append("")
    w = res["tradable"]["wait"]
    L.append("| exit timing (tradable) | events |")
    L.append("|---|---|")
    L.append("| sold at the t+2 close | %d |" % w["sold_at_t2_close"])
    L.append("| waited 1 session | %d |" % w["waited_1"])
    L.append("| waited 2 sessions | %d |" % w["waited_2"])
    L.append("| waited 3+ sessions | %d |" % w["waited_3_plus"])
    L.append("")
    L.append("| enforced wait | mean cost per affected event |")
    L.append("|---|---|")
    L.append("| adverse vs optimistic | %s |" % _pc(res["tradable"]["penalised_mean_cost"]))
    L.append("")
    c = res["capacity"]
    cp = res["capacity_penalised_subset"]
    L.append("| capacity (t+1 turnover) | CNY |")
    L.append("|---|---|")
    L.append("| median per event (tradable) | %s |" % _cny(c["median"]))
    L.append("| single-name cap (5%% of ADV) | %s |" % _cny(c["median_cap_5pct"]))
    L.append("| per-session cap (median names x cap) | %s |" % _cny(c["per_session_cny"]))
    L.append("| median per event (waited subset) | %s |" % _cny(cp["median"]))
    L.append("")
    L.append("| year | net x1 adverse | t | net x1 optimistic | events |")
    L.append("|---|---|---|---|---|")
    for r in res["yearly"]:
        L.append("| %d | %s | %s | %s | %d |" % (r["year"], _pc(r["net_x1_adverse"]), _n(r["t"]),
                                                 _pc(r["net_x1_optimistic"]), r["events"]))
    L.append("")
    L.append("**verdict: %s**" % res["verdict"])
    L.append("")
    L.append(res["verdict_reason"])
    r = res.get("exit_toll_vs_control") or {}
    if r.get("ratio") is not None:
        L.append("")
        L.append("等待卖出的代价（同批事件配对）：炸板可交易集 %s / 全市场对照 %s = **%.1f 倍**"
                 "——被封在跌停里的概率本身就集中在这类票上，所以这不是市场级的噪音，"
                 "而是这个窗口自己的入场税。" % (_pc(r["tradable_paired"]), _pc(r["control_paired"]),
                                                float(r["ratio"])))
    L.append("")
    L.append(MARK_END)
    return "\n".join(L) + "\n"


def write_page(res):
    block = render_block(res)
    if os.path.exists(PAGE):
        text = io.open(PAGE, encoding="utf-8").read()
    else:
        text = ("# 炸板股 W2L 窗口：卖得出去吗\n\n"
                "本页读数由 `scripts/limitup_broken_board_w2_sellability.py` 渲染，禁止手改。\n\n"
                "上一面（r2374）把买得进的条件过滤干净，卖出却一律记在 t+2 收盘价上；"
                "而那天有 2,644 只票是跌停收的。本面把「卖不掉就等下一次开盘」写进定价，"
                "并对对照组施加同一套出场规则。\n\n")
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


def check_face():
    """Two cheap outside questions first; the page is only compared against the stored face.

    r2376: `--check` used to call measure() (85s) purely to compare the page with a number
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


def cheap_meta():
    """The panel's own stamp, without loading 5 arrays: this is all freshness needs."""
    return json.load(io.open(os.path.join(census.PANEL, "meta.json"), encoding="utf-8"))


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

    # one symbol, 8 sessions; band 10% flat
    closes = np.array([[10.0], [10.0], [10.0], [9.0], [8.1], [8.1], [8.1], [8.1]])
    opens = np.array([[10.0], [10.0], [10.0], [9.0], [8.1], [8.1], [8.1], [8.1]])
    band = np.full((8, 1), 10.0)
    plan = exit_plan(opens, closes, band)
    leg("event rows = sessions - 2", plan["exit_px"].shape[0] == 6)
    leg("a close 10pp down is a seal", bool(plan["sealed_t2"][2, 0]))
    leg("a normal close is not a seal", not bool(plan["sealed_t2"][0, 0]))
    leg("sealed event is sold at a later open", plan["wait"][2, 0] >= 1)
    leg("its exit price is that open, not the sealed close",
        abs(plan["exit_px"][2, 0] - 8.1) < 1e-12)
    leg("unsealed event sells at the t+2 close",
        plan["wait"][0, 0] == 0 and abs(plan["exit_px"][0, 0] - 10.0) < 1e-12)

    # a permanent seal -> unresolved, price left at the t+2 close, and counted
    closes2 = np.array([[10.0], [10.0], [9.0], [8.1], [7.29], [6.56], [5.9], [5.31]])
    opens2 = closes2.copy()
    plan2 = exit_plan(opens2, closes2, band, max_wait=2)
    leg("a chain of seals runs out of patience", bool(plan2["unresolved"][0, 0]))
    leg("unresolved keeps the t+2 close (never invents a better print)",
        abs(plan2["exit_px"][0, 0] - 9.0) < 1e-12)
    leg("an unresolved exit is not counted as sold", plan2["wait"][0, 0] == 0)

    # an open AT the down cap is not a sale even if the close later rallies
    closes3 = np.array([[10.0], [10.0], [9.0], [8.2], [8.3], [8.4], [8.5]])
    opens3 = np.array([[10.0], [10.0], [10.0], [8.1], [8.4], [8.5], [8.6]])
    band3 = np.full((7, 1), 10.0)
    plan3 = exit_plan(opens3, closes3, band3, max_wait=3)
    leg("open at the down cap is skipped", plan3["wait"][0, 0] >= 2)
    leg("sale lands on the first open that is off the cap",
        abs(plan3["exit_px"][0, 0] - 8.4) < 1e-12)

    # algebra
    leg("window_return is sell/buy-1",
        abs(window_return(np.array([10.0]), np.array([10.27]))[0] - 0.027) < 1e-12)
    leg("window_return refuses a zero leg",
        not np.isfinite(window_return(np.array([0.0]), np.array([10.0]))[0]))

    # negative control: with no seals the adverse policy must equal the optimistic one
    plan4 = exit_plan(opens3, closes3, np.full((7, 1), 99.0), max_wait=2)
    opt = window_return(opens3[1:-1], closes3[2:])
    adv = window_return(opens3[1:-1], plan4["exit_px"])
    leg("no seal anywhere -> adverse == optimistic", np.allclose(opt, adv))

    # histogram + verdict branches
    hist = wait_histogram(np.array([[0], [1], [4]]), np.ones((3, 1), dtype=bool))
    leg("wait histogram buckets 3+ together", hist["sold_at_t2_close"] == 1
        and hist["waited_1"] == 1 and hist["waited_3_plus"] == 1)
    leg("a positive edge that dies on the exit is named",
        verdict_of(-0.001, 3.0, -0.002, 0.001, 500) == "DIES_ON_THE_EXIT")
    leg("a strong surviving edge is named",
        verdict_of(0.003, 5.0, 0.002, 0.0035, 500) == "SURVIVES_ADVERSE_EXIT")
    leg("an edge mostly eaten by the wait is only thin",
        verdict_of(0.001, 5.0, 0.0005, 0.004, 500) == "SURVIVES_THINLY")
    leg("too few dates is unmeasurable",
        verdict_of(0.003, 5.0, 0.002, 0.003, 10) == "UNMEASURABLE")

    # render names the wait and the unresolved count
    fake = {"evidence_cutoff": "2026-12-01", "panel_freshness": {"state": "FRESH"},
            "max_wait_sessions": 5,
            "market": {"tradable_events": 10, "t2_close_at_down_limit": 2,
                       "unresolved_exits": 0},
            "tradable": {"cohort": "tradable", "penalised_events": 2, "unresolved": 0,
                         "paired": {"events": 10, "mean_adverse_minus_optimistic": -0.002,
                                    "t": -2.4},
                         "penalised_mean_cost": -0.01,
                         "wait": {"sold_at_t2_close": 8, "waited_1": 1, "waited_2": 1,
                                  "waited_3_plus": 0},
                         "optimistic": {"events": 10, "dates": 3, "gross": 0.01, "t": 3.0,
                                        "net_x1": 0.008, "net_x1_t": 2.5, "net_x3": 0.005,
                                        "net_x3_t": 2.0},
                         "adverse": {"events": 10, "dates": 3, "gross": 0.008, "t": 2.6,
                                     "net_x1": 0.006, "net_x1_t": 2.2, "net_x3": 0.003,
                                     "net_x3_t": 1.5}},
            "control": {"cohort": "control", "penalised_events": 1, "unresolved": 0,
                        "paired": {"events": 10, "mean_adverse_minus_optimistic": -0.0005,
                                   "t": -1.1},
                        "penalised_mean_cost": -0.005,
                        "wait": {"sold_at_t2_close": 9, "waited_1": 1, "waited_2": 0,
                                 "waited_3_plus": 0},
                        "optimistic": {"events": 10, "dates": 3, "gross": 0.001, "t": 0.5,
                                       "net_x1": 0.0, "net_x1_t": 0.1, "net_x3": -0.002,
                                       "net_x3_t": -0.4},
                        "adverse": {"events": 10, "dates": 3, "gross": 0.0005, "t": 0.3,
                                    "net_x1": -0.0005, "net_x1_t": -0.2, "net_x3": -0.003,
                                    "net_x3_t": -0.5}},
            "capacity": {"median": 2.5e8, "median_cap_5pct": 1.25e7, "per_session_cny": 1.4e8},
            "capacity_penalised_subset": {"median": 1.1e8},
            "exit_toll_vs_control": {"tradable_paired": -0.002, "control_paired": -0.0005,
                                     "ratio": 4.0},
            "verdict_reason": "positive, t>=2, x3 positive and the wait costs under half the edge",
            "yearly": [{"year": 2020, "net_x1_adverse": 0.006, "t": 2.0,
                        "net_x1_optimistic": 0.008, "events": 10}],
            "verdict": "SURVIVES_ADVERSE_EXIT"}
    blk = render_block(fake)
    leg("render prints the wait table", "waited 1 session" in blk)
    leg("render prints the verdict", "SURVIVES_ADVERSE_EXIT" in blk)
    leg("render prints the enforced-wait cost", "adverse vs optimistic" in blk)
    leg("render prints the paired comparison", "adverse - optimistic" in blk)
    leg("render prints why the verdict is what it is", "倍" in blk)
    leg("verdict reason names the binding condition (cost, not the exit)",
        "x3 cost" in verdict_reason(0.002, 5.0, -0.003, 0.0027, 500))
    leg("verdict reason names the exit when the exit is binding",
        "adverse exit turns the edge negative" in verdict_reason(-0.001, 5.0, -0.003, 0.0027, 500))

    # --- r2376: the check has to be able to SAY stale, and must not buy a rewrite when the
    # page merely disagrees with its own face.  Behaviour legs on temp paths, collector stubbed.
    import contextlib
    import tempfile

    global OUT, PAGE
    keep_out, keep_page, real_fresh = OUT, PAGE, bb.panel_freshness
    tmpdir = tempfile.mkdtemp(prefix="w2sell_selftest_")
    try:
        OUT = os.path.join(tmpdir, "face.json")
        PAGE = os.path.join(tmpdir, "page.md")
        bb.panel_freshness = lambda meta: {"cutoff": "2026-12-01",
                                           "expected_settled": "2026-12-01", "state": "OK"}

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
            "head\n\n" + block.replace("| 10 |", "| 11 |", 1))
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
            rc_ == 3 and "STALE" in out and "2026-12-01" in out and "2026-12-02" in out)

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
    print(json.dumps({k: res[k] for k in ("evidence_cutoff", "verdict", "market")},
                     ensure_ascii=False))
    print("tradable: %s" % json.dumps(res["tradable"], ensure_ascii=False))
    print("control: %s" % json.dumps(res["control"], ensure_ascii=False))
    print("capacity: %s" % json.dumps(res["capacity"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
