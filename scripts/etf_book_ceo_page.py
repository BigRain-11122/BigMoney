"""ETF production book -> CEO one-page (docs/live_book/LIVE-BOOK-YYYYMMDD.md + .json).

Why this exists: the ETF book is the only money-making structure this company has
shown to work, but every face it publishes (ticket JSON, card JSON, registry JSON,
forward ledger) is machine-shaped. Nothing in the repo answers, in plain language,
"what do I buy today, with how much money, how am I doing, and when does it change".

Pure aggregation, zero new judgement:
  - order list / money split   <- results/etf_book_order/latest.json -> ticket file
  - backtest expectation band  <- results/etf_book_production/latest.json (card)
  - forward track vs inception <- results/etf_book_forward/LEDGER.json
  - next rebalance date        <- data/exchange_calendar.csv (official calendar)

Idempotent: same day -> same content; other days' pages are never touched.

Usage:
  python scripts/etf_book_ceo_page.py run
  python scripts/etf_book_ceo_page.py selftest
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "docs", "live_book")
TICKET_PTR = os.path.join(ROOT, "results", "etf_book_order", "latest.json")
CARD = os.path.join(ROOT, "results", "etf_book_production", "latest.json")
LEDGER = os.path.join(ROOT, "results", "etf_book_forward", "LEDGER.json")
CAL = os.path.join(ROOT, "data", "exchange_calendar.csv")
REGIME_PATH = os.path.join(ROOT, "results", "etf_book_return_regime.json")
# r1717: the vol target parks a third of the book in cash and the engine prices that cash
# at 0%/yr, while the desk already prices the same money at 1.77%. One book, two calibers.
IDLE_CASH_JSON = os.path.join(ROOT, "results", "etf_book_idle_cash.json")
BETS_JSON = os.path.join(ROOT, "results", "etf_book_bets_face.json")
LEGS_JSON = os.path.join(ROOT, "results", "etf_book_legs", "latest.json")
CONC_JSON = os.path.join(ROOT, "results", "etf_book_concentration.json")
SLEEVE_JSON = os.path.join(ROOT, "results", "etf_book_sleeve_gate.json")
PATHS_JSON = os.path.join(ROOT, "results", "etf_book_sleeve_paths.json")
EXPOSURE_JSON = os.path.join(ROOT, "results", "etf_book_exposure_timing.json")
COST_JSON = os.path.join(ROOT, "results", "etf_book_cost_tape.json")
VOLWIN_JSON = os.path.join(ROOT, "results", "etf_book_vol_window_phase.json")
VOLWIN_EDGE_JSON = os.path.join(ROOT, "results", "etf_book_vol_window_edge.json")
LOOKAHEAD_JSON = os.path.join(ROOT, "results", "etf_book_lookahead_audit.json")
# r1213: the expectation table's rows are priced on different windows / classes / orderings.
BAND_RULER_JSON = os.path.join(ROOT, "results", "etf_book_band_ruler.json")
# r1216: row 1 of that table prints the ticket's own 683-bar window under a 全窗 header.
WINDOW_LABEL_JSON = os.path.join(ROOT, "results", "etf_book_window_label.json")
ENVELOPE_JSON = os.path.join(ROOT, "results", "etf_book_bootstrap", "latest.json")
# r2464: r2462 charged the book one quotation grid (a LOWER bound on a fill) and r2463 stacked
# it to 1/2/3 grids. The page could say what a trade costs but never how deep it may walk
# before the edge is gone; this reader is that question, and it prints the ladder where the
# cost is read.
GRID_LADDER_JSON = os.path.join(ROOT, "results", "etf_book_grid_ladder.json")
# r1231: every other number on this page answers "how much" or "how deep". Nobody answered
# "how long do I have to wait", which is the question the person holding the book asks.
UNDERWATER_JSON = os.path.join(ROOT, "results", "etf_book_underwater.json")
# r1233: every number on this page is measured on the 2020-2026 ETF boom. The card tests
# the same rule on the ETFs that already existed before it and says the alpha does not
# survive; the page never carried that sentence, so a reader sizing off it would believe
# the numbers are a property of the rule rather than of the window.
SPANNING_PRE2020_JSON = os.path.join(ROOT, "results", "etf_book_spanning_pre2020.json")
PRE2020_JSON = os.path.join(ROOT, "results", "etf_book_pre2020.json")
UNIVERSE_LOCK_JSON = os.path.join(ROOT, "results", "etf_book_universe_lock.json")
EXIT_LIQ_JSON = os.path.join(ROOT, "results", "etf_book_exit_liquidity.json")
FORCED_HOLD_JSON = os.path.join(ROOT, "results", "etf_book_forced_hold.json")
MIN_CAPITAL_JSON = os.path.join(ROOT, "results", "etf_book_min_capital.json")
# r1659: the page answers "what do I do today" and "what fills at the open", but never
# "is today even the cheapest day to do it". That question was priced (k=1..10 ladder +
# the single-sheet coin flip) and had no reader on the page at all.
DO_OR_WAIT_JSON = os.path.join(ROOT, "results", "etf_book_do_or_wait.json")
# r2468: "should I do it today" is answered above; the reader's next question is about the
# depth of the fill, not the day -- in the thin year, does one more grid eat the year's whole
# margin? r2465 put cost on the year axis and r2462/r2463 on the depth axis; this face crosses
# them so the answer reaches the one page a human reads.
COST_DEPTH_YEAR_JSON = os.path.join(ROOT, "results", "etf_book_cost_depth_year.json")
# r1247: the whole universe is picked by one number -- a 20M median-turnover cut. Nobody had
# swept that number inside this book, so a reader could not tell whether it is a result or an
# inheritance, nor that what sits on it is the book's CAPACITY (how many names it may hold),
# not its return.
ENTRY_GATE_JSON = os.path.join(ROOT, "results", "etf_book_entry_gate.json")
# r1251: for a few hours every evening the daily panel is still a bar behind, and this page
# answered "what is the book worth" with yesterday's close. The snapshot face fills exactly
# that gap; the page must carry it, and must refuse it the moment its own rows stop
# reproducing it (a quote the chain gate would reject is not something to print here).
LIVE_QUOTE_DIR = os.path.join(ROOT, "results", "etf_book_live_quote")
# r1512: the panel's own lane now writes tonight's completed session from the batch
# quote face minutes after the close (scripts/update_daily.py quote_topup), which
# removes the ONLY reason this page carried a separate live-quote snapshot. The lane's
# status payload is overwritten by its next run, so it keeps an append-only ledger of
# the sessions it wrote; this page reads that, never a status file that has rolled on.
LANE_STATUS = os.path.join(ROOT, "results", "update_status.json")
QUOTE_LEDGER = os.path.join(ROOT, "results", "quote_topup_ledger.jsonl")
# r1458: r1451-r1457 built a permission (how big this book is allowed to be), proved the
# order sheet can be trimmed to it, and stored the floor in a ledger. None of it reached
# THIS page, so the one face a human reads still sizes at the ordered k -- the page said
# buy CNY 459,796 while the executable sheet said only 392,616 is allowed.
PERMISSION_JSON = os.path.join(ROOT, "results", "etf_book_rebalance_permission.json")
CUT_GAP_JSON = os.path.join(ROOT, "results", "etf_book_cut_order_gap.json")
K_GAP_JSON = os.path.join(ROOT, "results", "etf_book_k_gap.json")
PERMISSION_LEDGER_JSON = os.path.join(ROOT, "results", "etf_book_floor_ledger.json")
PREMIUM_LEAK_JSON = os.path.join(ROOT, "results", "etf_book_premium_leak.json")
SIBLING_GAP_JSON = os.path.join(ROOT, "results", "etf_book_sibling_gap.json")
# r1470: r1468 wrote the executed book down and r1469 started accruing repo on its cash leg,
# but that account lived only in results/etf_book_positions.json -- the page kept telling the
# reader to buy the full sheet as if no lots were already held.
POSITIONS_JSON = os.path.join(ROOT, "results", "etf_book_positions.json")
# r1473: the page tells the reader how big the order may be but never WHY that number is
# that number. results/etf_book_floor_provenance.json answers it (the floor is beta_target
# divided by the largest measured beta) and results/etf_book_vol_target_gate.json kills the
# obvious follow-up ("then dial the book until it clears the calendar").
FLOOR_PROVENANCE_JSON = os.path.join(ROOT, "results", "etf_book_floor_provenance.json")
VOL_TARGET_GATE_JSON = os.path.join(ROOT, "results", "etf_book_vol_target_gate.json")
VT_LADDER_JSON = os.path.join(ROOT, "results", "etf_book_vt_ladder", "VT-LADDER.json")
VT_PHASES_JSON = os.path.join(ROOT, "results", "etf_book_vt_phases", "VT-PHASES.json")
# r1658: the page ends the ladder section by saying no rung clears both, and a reader's
# next sentence is "then de-risk only in bad states". That family is already priced
# (frozen thresholds, no search, four rules) and the page never cited it -- an empty
# answer reads as "nobody looked", and the reader buys the same arithmetic twice.
DERISK_JSON = os.path.join(ROOT, "results", "etf_book_derisk_rule", "DERISK-RULE.json")
MACHINE = os.path.join(ROOT, "fleet", "machine.json")

# Single writer: the page is a plain-language mirror of shared artefacts, so two
# machines regenerating the same day would only produce a git race on docs/live_book.
# bm-a prints it; every other host says so and writes nothing (R31 lane-guard lineage).
HOST = "bm-a"
# r1387: a single writer that is not running is not a style, it is a stopped CEO product.
# bm-a's last heartbeat was 2026-11-05 21:26 and its page sat three trading days behind the
# ticket while every consumer leg downstream of the page went red on this host. Another host
# may take the pen, but only on a DECLARED silence measured from the owner's own heartbeat
# file, and the page says who wrote it and why -- a take-over that cannot be told apart from
# the owner writing is worse than the staleness.
TAKEOVER_SILENCE_H = 6.0


def machine_id():
    try:
        with open(MACHINE, encoding="utf-8-sig") as fh:
            return json.load(fh).get("machine_id")
    except Exception:
        return None


def owner_silence_hours():
    """Hours since the writer machine's own heartbeat. None = unknown, not silence.

    An unreadable heartbeat is the one case that must NOT authorize a take-over: "I cannot
    see the owner" and "the owner is gone" produce different actions everywhere else in this
    repo, and reading the first as the second is how a second writer appears (E378 lineage).
    """
    p = os.path.join(ROOT, "fleet", "machines", "%s.json" % HOST)
    try:
        with open(p, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except Exception:
        return None
    ts = d.get("last_seen") or d.get("ts")
    if not ts:
        return None
    try:
        seen = dt.datetime.fromisoformat(str(ts))
    except Exception:
        return None
    now = dt.datetime.now(seen.tzinfo) if seen.tzinfo else dt.datetime.now()
    return max(0.0, (now - seen).total_seconds() / 3600.0)


def takeover_authority(mid, silence_h=None):
    """None when `mid` may not write; otherwise the block that names the take-over."""
    if not mid or mid == HOST:
        return None
    h = owner_silence_hours() if silence_h is None else silence_h
    if h is None or h < TAKEOVER_SILENCE_H:
        return None
    return {"writer": mid, "owner": HOST, "owner_silent_h": round(float(h), 1),
            "gate_h": TAKEOVER_SILENCE_H,
            "took_over": True,
            "why": "%s has not written its own heartbeat for %.1f h (> %.0f h): this host takes "
                   "the pen for the page only -- a stopped heartbeat is not a dead machine"
                   % (HOST, float(h), TAKEOVER_SILENCE_H)}


def writer_allowed(mid):
    return mid == HOST or takeover_authority(mid) is not None

CLASS_ZH = {
    "equity": "A股",
    "crossborder": "跨境",
    "commodity": "商品",
    "convertible": "转债",
    "bond": "债券",
    "money": "货币",
}


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def carry_regime(path=REGIME_PATH):
    """How much of the quoted headline is cash carry, and what is left without it.

    Read from the artifact, never recomputed here: one price source per number. The page
    used to print 11.33%/yr beside a cash leg paying 1.09% today, without saying that a
    tenth of that headline was the repo leg earning ~2% when the history happened.
    """
    out = {"available": False, "rows": [], "base": None, "cash_rates": None,
           "identity": None, "window": None, "flags": None,
           "source": _rel(path, ROOT).replace("\\", "/")}
    if not os.path.exists(path):
        return out
    obj = _load(path)
    gate = obj.get("gate") or {}
    cells = obj.get("cells") or []
    by_cell = {(round(float(c.get("beta", 0.0)), 4), c.get("regime")): c for c in cells
               if c.get("cagr_pct") is not None}
    rows = []
    for beta, r in (gate.get("betas") or {}).items():
        if not r:
            continue
        try:
            b = round(float(beta), 4)
        except (TypeError, ValueError):
            continue
        obs = by_cell.get((b, "observed")) or {}
        rows.append({"beta": b, "observed_pct": r.get("observed_pct"),
                     "flat_today_pct": r.get("flat_today_pct"),
                     "zero_pct": r.get("zero_pct"), "carry_pp": r.get("carry_pp"),
                     "cash_share": r.get("cash_share"),
                     "pp_per_100bp": r.get("pp_per_100bp"),
                     "maxdd_pct": obs.get("maxdd_pct"), "vol_pct": obs.get("vol_pct")})
    rows.sort(key=lambda x: x["beta"])
    if not rows:
        return out
    base_beta = gate.get("base_beta")
    _rates = obj.get("cash_rates") or {}
    out.update({
        "available": True, "rows": rows,
        "base": next((r for r in rows if r["beta"] == base_beta), None),
        "cash_rates": obj.get("cash_rates"), "identity": obj.get("identity"),
        "flags": gate.get("flags"),
        # r1575: the table's word "today" gets a date and a bar distance, both published
        # by the producer that holds both panels -- the page never counts bars itself.
        "quote_date": _rates.get("today_date"),
        "quote_lag": _rates.get("today_bar_lag"),
        "window": ({"first": cells[0].get("first_bar"), "last": cells[0].get("last_bar")}
                   if cells else None),
        "evidence_cutoff": obj.get("evidence_cutoff"),
    })
    return out


def idle_cash_face(path=IDLE_CASH_JSON):
    """The engine parks cash at 0%/yr; the desk prices the same money at 1.77%. (r1717)

    Reads results/etf_book_idle_cash.json and copies every number off it -- the composition
    control (C0) lives in the producer, so this reader never rebuilds a curve. A missing or
    partial face reads as absent, never as "the cash earns nothing".
    """
    out = {"status": "absent", "readable": False,
           "source": _rel(path, ROOT).replace("\\", "/")}
    if not os.path.exists(path):
        return out
    try:
        obj = _load(path) or {}
    except (OSError, ValueError) as exc:
        out.update({"status": "unreadable", "why": str(exc)[:120]})
        return out

    r = obj.get("readings") or {}

    def _f(k):
        v = r.get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    if _f("cagr_without_pct") is None or _f("cagr_with_pct") is None:
        out.update({"status": "unreadable",
                    "why": "the face carries no paid/unpaid headline pair"})
        return out
    arms = {}
    for _n, _a in (obj.get("arms") or {}).items():
        if isinstance(_a, dict) and _a.get("cagr_with_pct") is not None:
            arms[_n] = {"lag": _a.get("lag"),
                        "cagr_without_pct": _a.get("cagr_without_pct"),
                        "cagr_with_pct": _a.get("cagr_with_pct"),
                        "sharpe_with": _a.get("sharpe_with"),
                        "maxdd_with_pct": _a.get("maxdd_with_pct")}
    v = obj.get("verdict")
    out.update({
        "status": "ok", "readable": True,
        "evidence_cutoff": obj.get("evidence_cutoff"),
        "verdict": v if isinstance(v, str) else (v or {}).get("verdict"),
        "cagr_without_pct": _f("cagr_without_pct"), "cagr_with_pct": _f("cagr_with_pct"),
        "gain_pp": _f("cagr_gain_pp"),
        "sharpe_without": _f("sharpe_without"), "sharpe_with": _f("sharpe_with"),
        "maxdd_without_pct": _f("maxdd_without_pct"), "maxdd_with_pct": _f("maxdd_with_pct"),
        "idle_share_mean": _f("idle_share_mean"),
        "cny_per_year_on_1m": _f("cny_per_year_on_1m"),
        "vehicle_net_pct": _f("cash_vehicle_net_pct_on_window"),
        "vehicle_published_pct": _f("cash_vehicle_published_pct"),
        "vehicle_gap_bp": _f("cash_vehicle_gap_bp"),
        "control_max_rel_err": _f("control_max_rel_err"),
        "bars_with_cash": r.get("bars_with_cash"), "bars": r.get("bars"),
        "gates": obj.get("gates") or {},
        "criteria": obj.get("criteria_frozen") or {},
        "arms": arms, "arm_gap": obj.get("arm_gap") or {},
    })
    return out


CASH_ZERO_SAME_PP = 0.005   # frozen: below this the two papers' zero-cash arms are one number


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def cash_zero_baseline_md(zero_pct, observed_pct, cash_share, ic,
                          rate_observed_pct=None, source=None):
    """r1756: the same 11.55% is printed on both papers as the zero-cash arm, and each paper
    quotes a different "with cash" number beside it (12.59% here, 12.13% there). Read one
    after the other, the 0.46pp gap looks like two answers to one question, or like an error.

    It is neither. The two faces agree to the digit where the cash earns nothing -- which is
    what two independent engines must do if they price the same book -- and the disagreement
    only appears once the cash is paid, because the two faces pay it differently: one runs the
    historical rate path, the other one published vehicle's flat net roll. This prints (a)
    whether the two baselines are literally the same number, (b) the one slice of the gap that
    can be priced from numbers already on the faces (cash share x rate-level difference), and
    (c) an explicit refusal to decompose what is left. Nothing is recomputed here.

    Single implementation for both papers: the ticket forwards to this function.
    """
    z, o, sh = _num(zero_pct), _num(observed_pct), _num(cash_share)
    ic = ic or {}
    wout, wwith, veh = (_num(ic.get("cagr_without_pct")), _num(ic.get("cagr_with_pct")),
                        _num(ic.get("vehicle_net_pct")))
    src = source or ic.get("source") or "etf_book_idle_cash.json"
    if z is None or o is None:
        return []
    if ic.get("readable") is False or wout is None or wwith is None:
        return ["- 头条那一对（现金 0 息 / 载具计息）读不出来（`%s`），所以「这一节的零息数和头条是不是"
                "同一个数」本页**无法核验**——不拿本节那个数顶替它的基线。" % src]
    L = []
    d = z - wout
    if abs(d) <= CASH_ZERO_SAME_PP:
        L.append("- **这一节的「现金 0 息」数与头条的「现金 0 息」数是同一个数（%.2f%%）**：两个独立的"
                 "面在这条基线上逐位相同（差 %.2fpp）——所以两张纸的差别不在选股机器，只在给停车位付多少。"
                 % (z, d))
    else:
        L.append("- 这一节的「现金 0 息」数是 **%.2f%%**，头条的「现金 0 息」基线是 **%.2f%%**（差 %+.2fpp）："
                 "两条基线本身就不一样，**不能互相替代**，也不要拿这一节的 carry 去套头条。"
                 % (z, wout, d))
    gap = o - wwith
    L.append("- 加上现金之后两个数不同（这一节 **%.2f%%** / 头条 **%.2f%%**，差 **%.2fpp**），这不是矛盾："
             "这一节按历史逐段真实报价付这笔钱，头条按已经发布的那个载具（逆回购日滚）付，"
             "两条路不是同一条。" % (o, wwith, gap))
    rmean = _num(rate_observed_pct)
    if sh is not None and rmean is not None and veh is not None:
        rate_gap = rmean - veh
        expl = sh * rate_gap
        L.append("- 这一截里能在这里定价的只有利率水平差：现金占比 %.0f%% × **%.2fpp**"
                 "（历史均值 %.2f%% vs 载具净滚 %.2f%%）＝ **%.2fpp**；剩下 **%.2fpp** 是逐段真实路径"
                 "与常数净滚的差异（以及两套成本处理），这两张纸都**没有**拆开——不要把它当第二个选股"
                 "结论，也不要与上面那个 carry 相加。"
                 % (sh * 100.0, rate_gap, rmean, veh, expl, gap - expl))
    else:
        L.append("- 这一截**没有**在页上拆开：本书自己的现金载具利率（`%s`）或历史均值读不到，"
                 "所以只印两个总数，不编一个归因。" % src)
    return L


def idle_cash_block(ic, page_bar=None):
    """What the book is worth once the cash it parks is paid at the published rate.

    The two headlines and the gate readouts come off the face row. The sentence about
    whether the change is big enough is derived from the gain against the frozen C2 line,
    so a face that gains 0.1pp cannot print the same sentence as one that gains 0.58pp.
    """
    out = ["", "### 坐在现金上的那一截，是不是真的不生息？"]
    if not ic.get("readable"):
        out.append("闲置现金面（etf_book_idle_cash）读不出来（%s），无法核验——"
                   "这既不证明现金有息，也不证明它没有。" % (ic.get("why") or "no reason given"))
        out.append("")
        return out
    without, with_, gain = ic["cagr_without_pct"], ic.get("cagr_with_pct"), ic.get("gain_pp")
    share = ic.get("idle_share_mean")
    sh0, sh1 = ic.get("sharpe_without"), ic.get("sharpe_with")
    dd0, dd1 = ic.get("maxdd_without_pct"), ic.get("maxdd_with_pct")
    out.append("- 这本书按波动目标降杠杆后，有一截钱是**躺在现金里**的（平均 %.0f%% 的仓位，"
               "%s 根 bar 里 %s 根带现金）。引擎给这笔钱记 **0%%** 息：头条 **%.2f%%/年**。"
               % ((share or 0.0) * 100,
                  ic.get("bars") if ic.get("bars") is not None else "?",
                  ic.get("bars_with_cash") if ic.get("bars_with_cash") is not None else "?",
                  without))
    if with_ is not None:
        out.append("- 同一笔钱按**桌面已经发布的那个载具**（逆回购日滚）计息，头条是 **%.2f%%/年**"
                   "（%+.2f 个百分点）；夏普 %s → %s，最大回撤 %s → %s。"
                   % (with_, gain or 0.0,
                      "%.3f" % sh0 if sh0 is not None else "?",
                      "%.3f" % sh1 if sh1 is not None else "?",
                      "%.2f%%" % dd0 if dd0 is not None else "?",
                      "%.2f%%" % dd1 if dd1 is not None else "?"))
    # r1746: both headlines above are the engine AS CODED -- bar d's own score, filled at
    # bar d's open. The card's config.execution claims decide-at-close(d) -> fill-at-open(d+1)
    # and the producer now prices that arm on the same book and the same cash path. Printing
    # it here is the point of the round: otherwise the reader sizes off a number the stated
    # execution cannot deliver. A face without the arm says so rather than borrowing the
    # as-coded number and letting it pass as declared.
    dec = (ic.get("arms") or {}).get("declared")
    if isinstance(dec, dict) and dec.get("cagr_with_pct") is not None:
        _gap = (ic.get("arm_gap") or {}).get("cagr_with_pct")
        if isinstance(_gap, (int, float)):
            _tail = ("，比上面的数低 %.2f 个百分点" % abs(_gap)) if _gap < 0 \
                else ("，与上面的数相差 %.2f 个百分点" % _gap)
        else:
            _tail = ""
        out.append("- **上面这两个头条是按引擎现在的写法量的**：取 bar d 自己的分数、在 bar d 的开盘"
                   "成交。卡上声明的执行是「bar d 收盘决策、bar d+1 开盘成交」——同一本书、同一条"
                   "现金路径按那个口径重排：头条 **%.2f%%/年**（付息后 **%.2f%%/年**，夏普 %s，"
                   "最大回撤 %s）%s。"
                   % (dec["cagr_without_pct"], dec["cagr_with_pct"],
                      "%.3f" % dec["sharpe_with"] if dec.get("sharpe_with") is not None else "?",
                      "%.2f%%" % dec["maxdd_with_pct"]
                      if dec.get("maxdd_with_pct") is not None else "?",
                      _tail))
    elif dec is None:
        out.append("- 这张面没有发布「按卡上执行口径」的那一臂，所以上面那两个头条究竟是哪一臂，"
                   "本页无法核验。")
    if ic.get("cny_per_year_on_1m") is not None:
        out.append("- 摊到钱上：**100 万账户一年约 +¥%s**。" % format(ic["cny_per_year_on_1m"], ",.0f"))
    # The gate that keeps this from being a composition exercise: with the cash rate forced
    # to zero the composed curve must equal the engine's own. Printed, because a reader who
    # cannot see it has no way to tell "the cash earned" from "the splice moved the number".
    if ic.get("control_max_rel_err") is not None:
        out.append("- **这不是把两张面拼起来再讲故事**：把利率强制归零后，合成曲线与引擎自己的曲线"
                   "逐点相等（最大相对误差 %.1e）；现金载具也是在**它自己的已发布窗口**上被复现的"
                   "（%.4f%% vs 发布值 %.4f%%，差 %.2fbp，容差 0.5bp）。"
                   % (ic["control_max_rel_err"],
                      ic.get("vehicle_net_pct") or 0.0,
                      ic.get("vehicle_published_pct") or 0.0,
                      ic.get("vehicle_gap_bp") or 0.0))
    else:
        out.append("- 这张面没有报告合成控制腿，所以「多出来的这 %.2fpp 是利息不是拼接」在本页无法核验。"
                   % (gain or 0.0))
    thr = (ic.get("criteria") or {}).get("C2_cagr_gain_pp")
    v = ic.get("verdict") or "?"
    if thr is not None and gain is not None:
        if gain >= float(thr):
            out.append("- 判词 **%s**：增益 %.2fpp 过得了预先冻结的 %.1fpp 线——**这笔钱该按有息算，"
                       "页上那张头条是少算的**。" % (v, gain, float(thr)))
        else:
            out.append("- 判词 **%s**：增益只有 %.2fpp，够不着预先冻结的 %.1fpp 线——"
                       "**即便按有息算，这件事也改不了这本账的结论**。"
                       % (v, gain, float(thr)))
    else:
        out.append("- 判词 **%s**（冻结门槛没读出来，本页不替它下结论）。" % v)
    gates = ic.get("gates") or {}
    failed = [k for k, ok in gates.items() if ok is False]
    if failed:
        out.append("- 没过的闸：%s。" % "、".join(failed))
    out.append("")
    return out


def cash_caliber_face(path=None):
    """Is the ticket's 1bp "same caliber" band reachable, and what is its gap made of? (r1721)

    Reads results/etf_book_cash_caliber_band.json.  Every number is copied off the producer:
    the band statistics, the gross/net pair and the split all live there, so this reader
    never re-derives a rate (r1290 single-implementation rule).  A missing or partial face
    reads as absent, never as "the two sides agree".
    """
    p = path or os.path.join(ROOT, "results", "etf_book_cash_caliber_band.json")
    out = {"status": "absent", "readable": False,
           "source": _rel(p, ROOT).replace("\\", "/")}
    if not os.path.exists(p):
        return out
    try:
        obj = _load(p) or {}
    except (OSError, ValueError) as exc:
        out.update({"status": "unreadable", "why": str(exc)[:120]})
        return out
    r = obj.get("readings") or {}
    band = r.get("band") or {}
    split = r.get("split") or {}

    def _f(d, k):
        v = (d or {}).get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    if _f(band, "share_within_band_pct") is None:
        out.update({"status": "unreadable",
                    "why": "the face carries no in-band share"})
        return out
    out.update({
        "status": "ok", "readable": True,
        "evidence_cutoff": obj.get("evidence_cutoff"),
        "verdict": obj.get("verdict"), "fee_verdict": obj.get("fee_verdict"),
        "band_bp": obj.get("band_bp"),
        "share_in_band_pct": _f(band, "share_within_band_pct"),
        "bars": band.get("bars"),
        "median_abs_bp": _f(band, "median_abs_gap_bp"),
        "band_50_bp": _f(band, "band_covering_50pct_bp"),
        "band_90_bp": _f(band, "band_covering_90pct_bp"),
        "window_net_pct": _f(r, "window_net_pct"), "window_gross_pct": _f(r, "window_gross_pct"),
        "quote_pct": _f(r, "quote_pct"), "quote_date": r.get("quote_date"),
        "commission_bp": _f(split, "commission_bp"),
        "rate_diff_bp": _f(split, "rate_difference_vs_gross_bp"),
        "total_bp": _f(split, "total_vs_net_bp"),
        "commission_share_pct": _f(split, "commission_share_of_total_pct"),
        "split_readable": bool(split.get("readable")),
        "control_error_bp": _f(r, "control_error_bp"),
        "window": obj.get("window") or {},
    })
    return out


def cash_caliber_block(cc, page_bar=None, page_day=None):
    """The -50.81bp line split into a fee and a rate, and the band's measured reach. (r1721)

    Two things a reader of the cash section cannot get from one number: whether "same
    caliber" is a state the asset ever reaches, and how much of the printed gap is the
    vehicle's own commission.  Both are printed; the two parts are never added into a
    single "the market pays less" sentence.

    The day word follows `page_day` (r1664): the gap is priced on the face's own quote bar,
    so only a page rebuilt on that same day may call it today.
    """
    out = ["", "### 那句差价里，有多少是费率、有多少是利率？"]
    if not cc.get("readable"):
        out.append("现金口径面（etf_book_cash_caliber_band）读不出来（%s），无法核验——"
                   "这既不证明两个面同口径，也不证明它们不同。"
                   % (cc.get("why") or "no reason given"))
        out.append("")
        return out
    band = cc.get("band_bp") or 1.0
    # the day word is bound to a bar (E625): the gap is priced on the quote's own session.
    same_day = bool(page_day and cc.get("quote_date")
                    and str(page_day) == str(cc.get("quote_date")))
    # the sentence carries its own date either way: a reader (and the day-word census) can
    # always tell which bar "today" means here.
    day_word = ("今天（%s 的报价）" % cc.get("quote_date")) if same_day and cc.get("quote_date") \
        else ("%s 那天" % cc.get("quote_date") if cc.get("quote_date") else "报价日那天")
    share, bars = cc.get("share_in_band_pct"), cc.get("bars")
    if share is not None and bars:
        n_in = int(round(float(share) / 100.0 * float(bars)))
        out.append("- 票据用 **%.1fbp** 当「同口径」的线。在整段窗口 %s 根 bar 上，落在线上的是 "
                   "**%.2f%%**（%d 根）；中位差 **%s bp**，要让一半的 bar 进来得用 **%s bp** 的线，"
                   "九成要 **%s bp**。"
                   % (float(band), bars, share, n_in,
                      ("%.1f" % cc["median_abs_bp"]) if cc.get("median_abs_bp") is not None else "?",
                      ("%.1f" % cc["band_50_bp"]) if cc.get("band_50_bp") is not None else "?",
                      ("%.1f" % cc["band_90_bp"]) if cc.get("band_90_bp") is not None else "?"))
        if str(cc.get("verdict")) == "CALIBER_BAND_IS_DECORATIVE":
            out.append("- 所以「同口径」**不是这个利率会到达的状态**，是个装饰性的分支："
                       "页上那句「差 X bp」在任何一天都会印出来，不管是不是真出了事。"
                       "这不是说那个差是假的——是说它不能当警报读。")
        elif str(cc.get("verdict")) == "CALIBER_BAND_REACHABLE":
            out.append("- 判词 **CALIBER_BAND_REACHABLE**：这条线是资产会到达的状态，"
                       "「同口径」可以当读数用。")
    if cc.get("split_readable") and cc.get("total_bp") is not None:
        fee, rate, total = cc.get("commission_bp"), cc.get("rate_diff_bp"), cc.get("total_bp")
        out.append("- 票据印的 **%+.2fbp** 拆成两半：**车辆佣金 %s bp/年**（毛 %s%% → 净 %s%%，"
                   "同一段窗口）+ **利率差 %s bp**（报价 %s%% 对窗口毛均 %s%%，%s）。"
                   % (total,
                      ("%+.2f" % fee) if fee is not None else "?",
                      ("%.4f" % cc["window_gross_pct"]) if cc.get("window_gross_pct") is not None else "?",
                      ("%.4f" % cc["window_net_pct"]) if cc.get("window_net_pct") is not None else "?",
                      ("%+.2f" % rate) if rate is not None else "?",
                      ("%.3f" % cc["quote_pct"]) if cc.get("quote_pct") is not None else "?",
                      ("%.4f" % cc["window_gross_pct"]) if cc.get("window_gross_pct") is not None else "?",
                      cc.get("quote_date") or "报价日未标注"))
        if cc.get("commission_share_pct") is not None and \
                str(cc.get("fee_verdict")) == "PRINTED_GAP_IS_PARTLY_A_FEE":
            out.append("- **这两半不相加**，而且方向要说清：佣金是**正的**，把差价的绝对值压小了。"
                       "按同一侧比（毛报价 vs 毛均值），%s比窗口均值低 **%.1fbp**，比页上那个 "
                       "%+.2fbp **更远**——那个数里有 **%.1f%%** 是成本，不是「市场给得少」。"
                       % (day_word, abs(rate or 0.0), total, float(cc["commission_share_pct"])))
        elif cc.get("fee_verdict") == "PRINTED_GAP_IS_A_RATE_DIFFERENCE":
            out.append("- 佣金只占这个小差价的一小部分，这句话读起来是利率差，不是成本。")
        if cc.get("quote_date") and page_bar and str(cc["quote_date"]) != str(page_bar):
            out.append("- 注意这一行定价在 **%s** 那根 bar（本页 bar %s），不是今天的新报价。"
                       % (cc["quote_date"], page_bar))
    else:
        out.append("- 这笔差价拆不开（%s），本页不印合并成一个数。"
                   % ("缺一侧" if not cc.get("split_readable") else "面里没有拆解"))
    if cc.get("control_error_bp") is not None:
        out.append("- 这不是第二套估计：净值在**它自己的已发布窗口**上复现到 %.3fbp（容差 0.5bp），"
                   "毛值是同一段窗口把费率关掉跑出来的。"
                   % float(cc["control_error_bp"]))
    out.append("- 出处：`%s`（生产者 etf_book_cash_caliber_band；本页只读不算）" % cc.get("source"))
    out.append("")
    return out


def bets_face(path=BETS_JSON):
    """How many independent bets the holdings on this page actually are.

    Single implementation: the reader is `etf_book_bets_face.read_published`, so
    the page quotes the same sentence the executable ticket carries (r1290).  A
    missing or unreadable artifact reads as absent -- never as "five tickers means
    five bets", which is exactly the reading this face exists to correct."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_bets_face as _bf
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unavailable", "detail": str(exc)[:160]}
    try:
        return dict(_bf.read_published(path))
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "detail": str(exc)[:160]}


def priced_faces(page_bar):
    """Which closing bar each of the three papers was priced on (r1185).

    Single implementation: `etf_book_production.priced_faces()` owns the rule. This page is
    the last of the three in the chain (card -> ticket -> page), so it is the first place that
    can print all three days beside each other. The footer used to say only
    "same priced bar = True"; a reader who is told "different" has to be told which paper is
    the stale one."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_production as _P
        return _P.priced_faces(page_bar=page_bar)
    except Exception as exc:                                    # noqa: BLE001
        return {"faces": {"card": None, "ticket": None, "page": page_bar},
                "verdict": "UNKNOWN", "detail": "reader failed (%s)" % str(exc)[:120],
                "missing": ["card", "ticket"], "same_day": None}


def agreement_face(agree, pf_live):
    """The card-vs-ticket agreement block, dated by the LIVE faces (r2439).

    `card_agreement` on the ticket is a snapshot from the moment the ticket was issued. The
    card can re-run a bar afterwards (it did: 12-02 -> 12-03), and a page that copied the
    snapshot then printed "same day" in one section and "card priced 12-02" in its own
    footer -- one fact with two answers, filed by the auditor as undated because the block
    disagreed with itself. So the days and the boolean come from the same live three-way
    face the section above prints, and the issuance-time snapshot survives as a prose note
    (`as_issued_note`) only when it differs -- prose, not a second dated field, because a
    section that carries two days cannot be dated by its own auditor (r1655), and the ticket
    file on disk remains the authoritative record of what it knew when it was issued.
    """
    agree = agree or {}
    faces = (pf_live or {}).get("faces") or {}
    out = {"same_decision_bar": agree.get("same_decision_bar"),
           "same_priced_bar": (pf_live or {}).get("same_day"),
           "card_priced_bar": faces.get("card") or agree.get("card_priced_bar"),
           "ticket_priced_bar": faces.get("ticket") or agree.get("ticket_priced_bar"),
           "card_names": agree.get("card_names")}
    _live_card = faces.get("card")
    _issued_card = agree.get("card_priced_bar")
    if _live_card and _issued_card and str(_live_card)[:10] != str(_issued_card)[:10]:
        out["as_issued_note"] = (
            "这张单子开出来的时候，卡片还停在 %s（单子自己在 %s，当时判同一天=%s）；"
            "卡片后来重跑了一根 bar，所以上面印的是三张纸现在的定价日。"
            % (_issued_card, agree.get("ticket_priced_bar") or "没写",
               agree.get("same_priced_bar")))
    return out


def ticket_days_of(page, root=None):
    """Walk the page's own `sources.ticket` path and read the days off THAT file (r1541).

    r1540 taught the page to print the bar it was priced on beside the bar its numbers are
    cut at. Both of those numbers are copied out of the ticket while the page is being
    built, so the disclosure compares one document with itself: it can never say whether the
    ticket a reader is ABOUT TO OPEN carries the same two days.

    This walks the path the page publishes (`sources.ticket`) and re-reads the file from
    disk. Three answers, and a file that cannot be opened is UNREADABLE -- never agreement:

      AGREE           -- the file the page names writes the same two days the page prints.
      DIFFERENT_DAYS  -- the named file is another world (a later session, an earlier cut).
      UNREADABLE      -- the path does not resolve or carries no such day.
    """
    root = ROOT if root is None else root
    rel = ((page.get("sources") or {}).get("ticket") or "") if isinstance(page, dict) else ""
    shown = str(rel).replace("\\", "/") if rel else None
    doc, why = None, None
    if not rel:
        why = "the page names no ticket file"
    else:
        cand = rel if os.path.isabs(rel) else os.path.join(root, rel)
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                doc = json.load(fh) or {}
        except OSError as exc:
            why = "cannot open %s (%s)" % (shown, exc.__class__.__name__)
        except ValueError as exc:
            why = "%s is not JSON (%s)" % (shown, str(exc)[:80])
    if doc is None:
        return {"file": shown, "priced_bar": None, "evidence_cutoff": None,
                "verdict": "UNREADABLE", "detail": why,
                "rows": [], "unreadable": [why or "ticket"], "agree": None,
                "days": None}
    try:
        import etf_book_production as _P
        days = _P.ticket_days(doc)
        cmp_ = _P.compare_days(page, days, "page", "ticket")
    except Exception as exc:                                    # noqa: BLE001
        return {"file": shown, "priced_bar": None, "evidence_cutoff": None,
                "verdict": "UNREADABLE", "detail": "reader failed (%s)" % str(exc)[:120],
                "rows": [], "unreadable": ["reader"], "agree": None, "days": None}
    out = dict(cmp_)
    out.update({"file": shown, "priced_bar": days.get("priced_bar"),
                "evidence_cutoff": days.get("evidence_cutoff"),
                "priced_source": days.get("priced_source"),
                "days": days})
    return out


def ticket_days_block(td):
    """The lines the page prints under its own two days (r1541)."""
    td = td or {}
    if not td:
        return []
    L = []
    f = td.get("file") or "（页面没写票面路径）"
    days = td.get("days") or {}
    verdict = td.get("verdict")
    if verdict == "UNREADABLE":
        L.append("**顺着链接走到那张单子，读不出来。** %s —— 所以「一致」这句话在这里说不了；"
                 "照着上面这个链接去下单之前，先自己打开它看一眼日期。" % (td.get("detail") or ""))
        return L
    L.append("**这张单子（`%s`）自己写的是：定价 %s / 数字算到 %s。**"
             % (f, td.get("priced_bar") or "没写", td.get("evidence_cutoff") or "没写"))
    if verdict == "AGREE":
        L.append("- 和这一页的两个日子**对得上** —— 你按这张纸下单，价格和数据是同一套。")
    elif verdict == "DIFFERENT_DAYS":
        L.append("- **和这一页对不上**：%s。这张单子是另一个世界里的价，先别按它下单。"
                 % (td.get("detail") or ""))
    else:
        L.append("- 有一边缺日子，所以只能说「读不出」，不能说「一致」。")
    if days.get("verdict") == "PRICED_NOT_SESSION":
        L.append("- 单子内部也对不上：%s" % days.get("detail"))
    if days.get("priced_source") and days["priced_source"] != "as_of":
        L.append("- 单子的定价日不是它的顶层日期字段，而是 `%s`（顶层没有这个键，按顶层读会读成空）。"
                 % days["priced_source"])
    return L


def card_days_of(page, root=None):
    """Walk the page's own `sources.card` path and read the two days off THAT file (r1542).

    r1541 taught the page to re-read the ticket a reader is about to open. The card is the
    third paper and still travelled only as a boolean inside `priced_faces`, which asked it
    for its PRICING day and nothing else -- a card priced on today's bar while its numbers
    are cut a session earlier would stand beside the other two papers carrying SAME_DAY.

    Three answers, and a file that cannot be opened is UNREADABLE -- never agreement:
      AGREE           -- the card the page names writes the same two days the page prints.
      DIFFERENT_DAYS  -- the card is another world (a later bar, an earlier cut).
      UNREADABLE      -- the path does not resolve or carries no such day.
    """
    root = ROOT if root is None else root
    rel = ((page.get("sources") or {}).get("card") or "") if isinstance(page, dict) else ""
    shown = str(rel).replace("\\", "/") if rel else None
    doc, why = None, None
    if not rel:
        why = "the page names no card file"
    else:
        cand = rel if os.path.isabs(rel) else os.path.join(root, rel)
        try:
            with open(cand, "r", encoding="utf-8") as fh:
                doc = json.load(fh) or {}
        except OSError as exc:
            why = "cannot open %s (%s)" % (shown, exc.__class__.__name__)
        except ValueError as exc:
            why = "%s is not JSON (%s)" % (shown, str(exc)[:80])
    if doc is None:
        return {"file": shown, "priced_bar": None, "evidence_cutoff": None,
                "verdict": "UNREADABLE", "detail": why,
                "rows": [], "unreadable": [why or "card"], "agree": None,
                "days": None}
    try:
        import etf_book_production as _P
        days = _P.card_days(doc)
        cmp_ = _P.compare_days(page, days, "page", "card")
    except Exception as exc:                                    # noqa: BLE001
        return {"file": shown, "priced_bar": None, "evidence_cutoff": None,
                "verdict": "UNREADABLE", "detail": "reader failed (%s)" % str(exc)[:120],
                "rows": [], "unreadable": ["reader"], "agree": None, "days": None}
    out = dict(cmp_)
    out.update({"file": shown, "priced_bar": days.get("priced_bar"),
                "evidence_cutoff": days.get("evidence_cutoff"),
                "priced_source": days.get("priced_source"),
                "days": days})
    return out


def card_days_block(cd):
    """The lines the page prints about the card's two days (r1542)."""
    cd = cd or {}
    if not cd:
        return []
    L = []
    f = cd.get("file") or "（页面没写卡片路径）"
    days = cd.get("days") or {}
    verdict = cd.get("verdict")
    if verdict == "UNREADABLE":
        L.append("**顺着卡片链接，读不出来。** %s —— 这一页不能替你保证那张卡片和它同一天。"
                 % (cd.get("detail") or ""))
        return L
    L.append("**这张卡片（`%s`）自己写的是：定价 %s / 数字算到 %s。**"
             % (f, cd.get("priced_bar") or "没写", cd.get("evidence_cutoff") or "没写"))
    if verdict == "AGREE":
        L.append("- 和这一页的两个日子**对得上** —— 卡片和这页是同一套价、同一套数。")
    elif verdict == "DIFFERENT_DAYS":
        L.append("- **和这一页对不上**：%s。卡片是另一个世界里的数，别把两张纸混着读。"
                 % (cd.get("detail") or ""))
    else:
        L.append("- 有一边缺日子，所以只能说「读不出」，不能说「一致」。")
    if days.get("verdict") == "PRICED_AFTER_CUT":
        L.append("- 卡片内部也对不上：%s" % days.get("detail"))
    return L


def family_coherence():
    """Whether the width family behind this page's name count was one measurement (r1184).

    Single implementation: `etf_book_production.family_coherence()` owns the rule; this
    page quotes it, exactly as the card does, so the two faces cannot drift into two
    definitions. The page quotes a backtest band whose width was chosen out of a family of
    arm cells -- if that family never priced one panel, the band is a configuration, not a
    measurement, and the reader has to be told which of the two it is. Absent or
    unreadable reads "unproven here", never a pass."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_production as _P
        return _P.family_coherence()
    except Exception as exc:                                    # noqa: BLE001
        return {"artifact": "results/etf_book_phase_atlas_arms.json", "verdict": None,
                "detail": "arm family face unreadable (%s)" % str(exc)[:120],
                "panels": [], "arms": 0, "evidence_cutoff": None,
                "priced_same_panel": None}


def leg_split(path=LEGS_JSON):
    """Where in the day this book's money is earned (r1189).

    Single implementation: `etf_book_leg_attribution.money_split_face()` owns the reader
    and the arithmetic check; this page quotes it. The page already tells the reader how
    much of the headline is lending cash out (the carry face) and how big the book is --
    what it never said is that the headline is earned on the ~1,500 quiet bars and that
    the ~83 bars where the order actually fills lose money. Without that line, a book
    that is a toll machine and a book that is a slow accumulator print the same CAGR.
    Absent/unreadable/broken reads as "cannot verify here", never as agreement."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_leg_attribution as _L
        return _L.money_split_face(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path,
                "detail": "reader failed (%s)" % str(exc)[:120], "arms": {}}


def concentration_face(path=CONC_JSON):
    """Whose CAGR is this? The page quotes the published reading (r1191).

    The ticket started printing this at r1190; the page -- the face the CEO actually
    opens -- still answered the headline with no hint that three gold ETFs carry a fifth
    of the gross and that the whole commodity sleeve is what pays for the drawdown.
    Single implementation, moved down a level at r1192: `etf_book_concentration.reading()`
    now owns both the identity gate and the structured block (the card needs the same
    numbers, and a second copy of this assembly is the defect E289 named), so all three
    faces only format what it published. Absent/unreadable/broken reads as
    "cannot verify here", never as "broad"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_concentration as _C
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    return _C.reading(path=path)


def sleeve_gate_face(path=SLEEVE_JSON):
    """Does the commodity sleeve need a risk gate of its own? (r1193)

    The concentration section tells the reader the whole commodity sleeve is what pays
    for the drawdown; the reader's next question is "so should we gate it?". r1192
    measured exactly that and answered NO_GATE on the card; this page -- the face the
    CEO actually opens -- still ended the sentence there. Single implementation: the
    rows and the closest arm come from `etf_book_sleeve_gate.read_published()`, and the
    page only formats what it published. Absent/unreadable/broken reads as
    "cannot verify here", never as "no gate needed"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_sleeve_gate as _G
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _G.read_published(path=path) if path else _G.read_published()
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def sleeve_paths_face(path=PATHS_JSON):
    """Was the named re-test candidate actually re-tested? (r1195)

    r1193 ended the sleeve section with "the vol gate is the candidate to re-test on new
    data, not a bar to lower". This page is where that promise has to be paid or dropped:
    the path face re-prices the same gate on several decision grids, and this reader is the
    single implementation every consumer uses (`read_published`). Absent, unreadable and
    stale all read as "cannot verify here" -- the one answer this section must never
    invent is "not needed"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_sleeve_paths as _SP
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "detail": "reader failed (%s)"
                % str(exc)[:120]}
    try:
        return _SP.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def exposure_timing_face(path=EXPOSURE_JSON):
    """The book's own de-levering: is it timing, or just a smaller book? (r1197)

    The page tells the reader the book is not always fully invested, and the reader's
    question is whether shrinking before bad stretches is a skill the record is paid for.
    r1196 measured exactly that (production vs a constant book at the same average
    exposure, against 20 permutations of the rule's own scale series) but it only reached
    a research file -- E311's old wound. Single implementation: the arms, the band and the
    verdict come from `etf_book_exposure_timing.read_published()`. Absent, unreadable or a
    failed identity gate reads as "cannot verify here", never as "the timing works"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_exposure_timing as _ET
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _ET.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def vol_window_face(path=VOLWIN_JSON):
    """The 8% overlay's 60-day window: load-bearing, or a champion on one calendar? (r1203)

    The page tells the reader the book is sized on a 60-day realised vol and that the
    overlay is a drawdown tool. The number nobody had tested across calendars is the 60
    itself -- the sweep behind it priced every cell on one decision grid (E321). Single
    implementation: the rows, the frozen criteria and the verdict come from
    `etf_book_vol_window_phase.read_published()`. Absent, unreadable or a face whose
    verdict does not recompute from its own rows reads as "cannot verify here", never as
    "the window is fine"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_vol_window_phase as _VW
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _VW.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def vol_window_edge_face(path=VOLWIN_EDGE_JSON):
    """The grid that had to be pushed further down: did the ladder turn, or keep falling? (r1212)

    The window face above ends on a promise -- "the champion sits on the edge of the grid, so
    pushing further is the next frozen face's job". This reader serves that face: the same
    question carried one grid lower, with the engine's own minimum estimation history
    measured from its per-decision diag rather than assumed.

    Single implementation: rows, verdict and position come from
    `etf_book_vol_window_edge.read_published()`. Absent, unreadable or drifted reads as
    "cannot verify here", never as "the window is fine"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_vol_window_edge as _VWE
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _VWE.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def do_or_wait_face(path=DO_OR_WAIT_JSON):
    """Today, or is waiting cheaper? (r1659)

    The page says what to hold, what fills at the open and what the next rebalance date is.
    The one question in between -- "should this sheet be done today, or is a few bars of
    waiting cheaper?" -- was priced (k=1..10 ladder plus the single-sheet coin flip) and
    never reached the page. That is the E240 shape: a published verdict with no reader.

    Single implementation: the ladder, the verdict and the coin flip come from
    `etf_book_do_or_wait.read_published()`, which re-checks the two receipts the face was
    priced on. A stale/unknown/unreadable face reads as "cannot verify here" -- never as
    "nothing owed today"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_do_or_wait as _DW
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _DW.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def supply_capacity_face():
    """The level the calendar sentence cannot answer (r1309).

    The wait-state sentence a reader keeps meeting here is "no candidate has passed its
    calendar", which invites waiting. But every priced width tops out below the supply
    floor, so waiting cannot finish that job -- the numbers already exist in
    `results/etf_book_capacity_floor_gap.json` and they were printed in the audit face and
    the daily report only. The reader is `scripts/supply_candidate_face.capacity_layer`,
    which copies the receipt and cross-checks its floor against the gate that owns it
    (`candidate_year_gate.CAPACITY_FLOOR_CNY`). Nothing is re-derived here: a second copy
    of 20,000,000 is how two faces start disagreeing. An unreadable receipt is unreadable,
    never a zero gap (r98)."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import supply_candidate_face as _SC
    except Exception as exc:                                    # noqa: BLE001
        return {"readable": False, "why": "reader failed (%s)" % str(exc)[:120]}
    try:
        cap = dict(_SC.capacity_layer())
        cap["sentence"] = _SC.capacity_sentence(cap)
        cap["status"] = "ok" if cap.get("readable") else "unreadable"
        return cap
    except Exception as exc:                                    # noqa: BLE001
        return {"readable": False, "status": "unreadable",
                "why": "reading failed (%s)" % str(exc)[:120]}


def supply_capacity_block(cap):
    """Page lines: how far below its own floor this book's ceiling sits (r1309).

    Pure formatting -- every number is the receipt's, read through the face that owns it.
    The disagreement branch is printed rather than resolved: two owners' numbers side by
    side, neither preferred."""
    L = []
    add = L.append
    cap = cap or {}
    add("")
    if not cap.get("readable"):
        add("- **供给地板读不到**：%s。读不到不等于缺口为零（r98），也不算「继续等」。"
            % (cap.get("why") or "本页没有读到容量收据"))
        add("")
        return L
    _share = cap.get("share_of_floor")
    add("- **供给地板 ¥%s**。%s。"
        % (format(cap.get("floor_cny") or 0, ",.0f"),
           cap.get("sentence") or ""))
    if _share is None:
        add("- 上限占地板的比例读不到（不按 0 处理）。")
    if cap.get("floor_matches_owner") is False:
        add("- 注意：容量收据上的地板与属主门 %s 不一致——两个数各自贴出处，谁也不优先。"
            % (cap.get("floor_owner") or "candidate_year_gate.CAPACITY_FLOOR_CNY"))
    add("> 面：`%s`"
        % str(cap.get("receipt") or "results/etf_book_capacity_floor_gap.json").replace(os.sep, "/"))
    add("")
    return L


def window_label_face(path=WINDOW_LABEL_JSON):
    """Is the first row's 全窗年化 actually a full-window number? (r1216)

    r1213 measured that the three rows are three rulers and said so in a bullet *under*
    the table. The table itself kept printing the ticket's own 683-bar return under a
    header that promises 6.3 years. This reader serves the face that puts the same book's
    two windows side by side; its identity arm must still reproduce the ticket's own
    published number, and a face that no longer recomputes reads as "cannot verify"."""
    try:
        import etf_book_window_label as _WL
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT),
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _WL.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT),
                "detail": "reading failed (%s)" % str(exc)[:120]}


def window_label_block(wl):
    """The lines this page prints about the first row's two windows (r1216).

    Factored out like `band_ruler_block` so a selftest can feed a missing / drifted / ok
    face. It never prints a window it cannot attribute, and a missing face says so."""
    L = []
    add = L.append
    add("## 表里第一行的「全窗年化」是几年")
    add("")
    if (wl or {}).get("status") != "ok":
        add("这一页没有拿到「窗口标签」面的可用读数（`%s`，状态 `%s`）：%s。"
            "所以第一行的「全窗年化」印 **—**——不拿 2.8 年那段去填 6.3 年的格子。"
            % (_rel((wl or {}).get("artifact") or WINDOW_LABEL_JSON, ROOT).replace(os.sep, "/"),
               (wl or {}).get("status") or "unknown",
               (wl or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    v = wl.get("verdict") or {}
    rows = wl.get("rows") or {}
    short = rows.get("printed_under_full_header") or {}
    long_ = rows.get("same_book_full_window") or {}
    if v.get("state") == "ROW_LABELED_BY_WINDOW":
        add("- 你手上这一本（5 名·beta 0.20·8bp），同一台引擎量两个窗口："
            "**全窗（%s bars）%.2f%%** ｜ **2024 起（%s bars）%.2f%%**——差 **%+.2f 个点/年**。"
            % (long_.get("bars") or "—", long_.get("cagr_pp") or 0.0,
               short.get("bars") or "—", short.get("cagr_pp") or 0.0,
               v.get("gap_pp") or 0.0))
        add("- 所以上表第一行现在把这两个数各放在各的列里：**全窗年化那一格不再是 2024 起的数**。"
            "这两段不能互相比较，只能各自同列比。")
    _trw = wl.get("table_row") or {}
    if (_trw.get("is") or {}).get("cagr_pct") is not None:
        add("- \u4e2d\u95f4\u6bb5\uff082020-2023\uff0c\u540c\u4e00\u628a\u5c3a\u5b50\uff09\uff1a**%.2f%%**\uff08%s bars\uff09\uff0c\u4e09\u6bb5 bars %s+%s=%s \u6070\u597d\u62fc\u6ee1\u5168\u7a97\uff08\u5bb9\u5dee\u00b11 bar\uff09\u3002"
            % (_trw["is"]["cagr_pct"], _trw.get("middle_window_bars") or "?",
               _trw.get("middle_window_bars"), _trw.get("short_window_bars"),
               _trw.get("full_window_bars")))
    elif v.get("state") == "SAME_WINDOW":
        add("- 你手上这一本两个窗口读数是同一个数（差 %+.2f 个点/年，在容差内），"
            "所以第一行照原样印，不存在标签问题。" % (v.get("gap_pp") or 0.0))
    else:
        add("- 这一节没有数：窗口标签面判决 **%s**（%s）。第一行两个格子按「未发表」处理，"
            "不拿短窗口的数去填全窗。" % (v.get("state"), v.get("why") or "—"))
    add("")
    add("> 窗口面：`%s` ｜ 定价截止 %s"
        % (str(wl.get("artifact") or "").replace(os.sep, "/"), wl.get("evidence_cutoff") or "—"))
    add("")
    return L


def band_ruler_face(path=BAND_RULER_JSON):
    """Which ruler priced each row of the table above (r1213).

    The expectation table mixes rows priced from 2020-01-01 with a row priced from
    2024-01-02, over two different class universes, under one column headed 全窗. This
    reader serves the face that priced those dials one at a time; it refuses a stored
    verdict that no longer recomputes, and an absent face reads as "cannot verify"."""
    try:
        import etf_book_band_ruler as _BR
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT),
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _BR.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT),
                "detail": "reading failed (%s)" % str(exc)[:120]}


def band_ruler_block(br, band=None):
    """The lines this page prints about who priced its own table.

    Factored out (like `lookahead_block`) so a selftest can feed a missing / drifted / ok
    face. It never prints a dial it cannot attribute, and a missing face says so."""
    L = []
    add = L.append
    add("## 上面那张表的三行，是谁按什么尺子量的")
    add("")
    if (br or {}).get("status") != "ok":
        add("这一页没有拿到「尺子」面的可用读数（`%s`，状态 `%s`）：%s。"
            "请按默认口径读——上表第一行是从 2024 起算的，另两行从 2020 起算，"
            "两者**不在同一段时期**，本页无法核验这个差有多大。"
            % (_rel((br or {}).get("artifact") or BAND_RULER_JSON, ROOT).replace(os.sep, "/"),
               (br or {}).get("status") or "unknown",
               (br or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    v = br.get("verdict") or {}
    pr = br.get("dial_prices") or {}
    zh = {"ROWS_NOT_COMPARABLE": "**三行不是一把尺子**",
          "SAME_RULER": "**三行是同一把尺子**",
          "IDENTITY_FAILED": "**对照臂没复现，这一节不许引用**"}.get(v.get("state"), "**%s**" % v.get("state"))
    add("- 判决：%s。把这三行摆在一张表里比较，比的不只是策略。" % zh)
    cells = br.get("cells") or {}
    # r1660: "the book you hold" is the ticket's class universe, not the card's. The old
    # pick (held/causal/card) printed 7.22 / 12.13 one heading above a table whose own first
    # row says 7.66 / 12.59 -- two numbers for the same claim on the same page.
    held = cells.get("held/causal/ticket") or cells.get("held/causal/card") or {}
    if (held.get("full") or {}).get("cagr_pp") is not None:
        add("- 同一本书（你手上这本，5 名·beta 0.20）按同一把手量：全窗 %.2f%% / 2024 起 %.2f%%——"
            "同一个策略，两段时期差 %+.2f 个点。"
            % (held["full"]["cagr_pp"],
               ((held.get("ticket_window") or {}).get("cagr_pp") or 0.0),
               ((held.get("ticket_window") or {}).get("cagr_pp") or 0.0)
               - (held["full"]["cagr_pp"] or 0.0)))
    dials = [("window", "起点"), ("universe", "股票池"), ("ordering", "信号时点"), ("cost", "成本")]
    bits = []
    for k, name in dials:
        val = (pr.get(k) or {}).get("price_pp")
        if val is not None:
            bits.append("%s %+.2f" % (name, val))
    if bits:
        add("- 四个旋钮各自值多少（pp/年，正＝后者读得更高）：%s。" % "、".join(bits))
    # r1660: the old sentence quoted 12.78 / 9.60 / 18.35 -- three numbers from the run that
    # wrote this block. The table above has since been re-priced, so the page carried two
    # generations of the same claim. Price the crossing from the table it actually prints.
    _rows = list((band or {}).items())
    _gap = None
    if len(_rows) >= 2:
        _a = ((_rows[0][1] or {}).get("full") or {}).get("cagr_pct")
        _b = ((_rows[-1][1] or {}).get("full") or {}).get("cagr_pct")
        if _a is not None and _b is not None:
            _gap = float(_b) - float(_a)
    _wp = (pr.get("window") or {}).get("price_pp")
    if _gap is not None and _wp is not None:
        add("- 第一行读 2024 起、另两行读 2020 起。只换这一根起点，同一本书就差 %+.2fpp/年"
            "——%s上表第一行与最后一行在**同一列**里的差（%+.2f）。跨列相减，"
            "减掉的可能是时期，不是策略。要比较，请只在同一列里比。"
            % (_wp, "还大于" if abs(_wp) > abs(_gap) else "小于", _gap))
    else:
        add("- 第一行读 2024 起、另两行读 2020 起：跨列相减，减掉的可能是时期，不是策略。"
            "要比较，请只在同一列里比。")
    # r1660: this face publishes the limit itself -- its dial prices explain its own three
    # rows, and split from the page's rows as soon as the two pricing bars differ. Print the
    # split only when it is real (a caveat printed every day gets skipped, r1595).
    _isc = br.get("identity_scope") or {}
    _face_bar = _isc.get("page_priced_bar")
    _owns = _isc.get("priced_on") or {}
    _row_bars = sorted({str((r or {}).get("priced_bar")) for _, r in _rows
                        if (r or {}).get("priced_bar")})
    if _face_bar and _row_bars and str(_face_bar) not in _row_bars:
        add("- **这套旋钮价格量的不是本页这三行**：它的对照臂按 **%s** 那份页面复现"
            "（卡片 %s / 票 %s），而本页表停在 **%s**。两个日子不同时，上面四个数是那一天的差价，"
            "不是这一天的。"
            % (_face_bar, _owns.get("card") or "—", _owns.get("ticket") or "—",
               "、".join(_row_bars)))
    add("")
    add("> 尺子面：`%s` ｜ 定价截止 %s ｜ 身份门 %s"
        % (str(br.get("artifact") or "").replace(os.sep, "/"), br.get("evidence_cutoff") or "—",
           "全 PASS" if all((x or {}).get("pass") for x in (br.get("identity") or {}).values())
           else "有 FAIL"))
    add("")
    return L


def grid_ladder_face(path=GRID_LADDER_JSON):
    """How deep the production book may walk in quotation grids before the edge is gone (r2464).

    r2462 priced one grid and found the 10 bp/side constant conservative; one grid is a LOWER
    bound, since a real order often crosses several price levels. The ladder face stacks the
    same ruler (k = 1/2/3) and publishes the break-even depth. This reader refuses a stored
    verdict whose page block no longer re-renders, and reads an absent or stale face as
    "cannot verify" instead of a number (r1850 family: a face that never says STALE is never
    paid for)."""
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "absent", "artifact": rel, "detail": "面未产出（results/etf_book_grid_ladder.json 缺失）"}
    try:
        with open(path, encoding="utf-8") as fh:
            face = json.load(fh)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": rel, "detail": "解析失败（%s）" % str(exc)[:120]}
    try:
        import etf_book_grid_ladder as _GL
        problems = _GL.page_problems(face)
        if problems:
            return {"status": "drifted", "artifact": rel,
                    "detail": "STALE 页面块与面不一致（%s）" % problems[0][:160]}
        if _GL._upstream_newer(face.get("generated", "")):
            return {"status": "drifted", "artifact": rel,
                    "detail": "STALE 日线在面生成之后有新 bar（需重跑 run）"}
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": rel, "detail": "读数失败（%s）" % str(exc)[:120]}
    out = dict(face)
    out["status"] = "ok"
    out["artifact"] = rel
    return out


def grid_ladder_block(gl):
    """The lines this page prints about how deep the book may walk.

    Factored out (like `band_ruler_block`) so a selftest can feed a missing / drifted / ok
    face. A missing or drifted face says so instead of printing a ladder, and the numbers
    are read off the face, never typed here."""
    L = []
    add = L.append
    add("## 这本书能走多深，才把赚的钱赔回去")
    add("")
    if (gl or {}).get("status") != "ok":
        add("这一页没有拿到「深度成本梯」面的可用读数（`%s`，状态 `%s`）：%s。"
            "在它重跑之前，上面那张表只能按**一格**（3.53 bp/边，r2462）读——"
            "一格是下界，真实单子常吃多格，本页无法核验多深才破线。"
            % ((gl or {}).get("artifact") or "results/etf_book_grid_ladder.json",
               (gl or {}).get("status") or "unknown",
               (gl or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    a = gl.get("aggregate") or {}
    rungs = {int(r["k"]): r for r in (a.get("rungs") or [])}
    if not rungs:
        add("这一页拿到的「深度成本梯」面里没有档位——按缺面读，不印数。")
        add("")
        return L
    parts = []
    for k in sorted(rungs):
        parts.append("%d 格 %.2f bp/边 → %+.2f%%" % (k, rungs[k]["cost_side_bp"], rungs[k]["cagr_pct"]))
    keep = ((gl.get("criteria") or {}).get("min_cagr_keep_pct"))
    add("- 判决：**%s**。%s%s"
        % (gl.get("verdict") or "?",
           "；".join(parts),
           ("——每一档都还在 %+.1f%% 的保本线之上" % keep) if keep is not None else ""))
    k_eq = a.get("constant_equals_depth_k")
    # pp-per-bp is the face's own ratio (assumed_pp / assumed_bp); typing 0.66 here is how a
    # page and its face start disagreeing when the book re-prices (r1880 family).
    _abp = a.get("cost_assumed_bp") or 0.0
    _pp_per_bp = ((a.get("cost_assumed_pp") or 0.0) / _abp) if _abp else 0.0
    add("- 生产常数 **%g bp/边** ≈ 走 **%s 格**（在测到的 1..%d 格之间内插）：每多走一格 = **+%.2f bp/边 = %.2f pp/年**。"
        % (_abp,
           ("%.2f" % k_eq) if k_eq is not None else "不在测程内",
           max(rungs) if rungs else 1,
           a.get("cost_bp_per_grid") or 0.0,
           (a.get("cost_bp_per_grid") or 0.0) * _pp_per_bp))
    kb = a.get("k_breakeven") or {}
    _kb_rel = str(kb.get("rel") or "?")
    add("- 保本格数 **%s**（CAGR 跌到 %s%% 保本线时的深度）：%s"
        % (_kb_rel, ("%g" % keep) if keep is not None else "?",
           "测程之外不外推——三档全过线不等于四档也行" if _kb_rel.startswith(">") else
           "在这一格就已破线"))
    add("- 「一格就贵过常数」的成交名义占比 **%.1f%%**（%d 个已定价名字 / %d 次重平，"
        "成交名义可定价 %.1f%%）：常数在这本书上不是被价差打穿的，是被深度打穿的。"
        % (100.0 * (a.get("share_notional_k1_dearer_than_const") or 0.0),
           a.get("n_priced_names") or 0, a.get("n_rebal") or 0,
           100.0 * (a.get("priced_notional_share") or 0.0)))
    add("- 局限（读前写定）：成本梯按档给，不是按每笔真实量估深度；冲击常数不随 k 增长；"
        "栅格用 250 日窗口、除权未逐名核查；成本只进净值、不回改选股。")
    add("")
    add("> 深度梯面：`%s` ｜ 定价截止 %s ｜ 判决 %s"
        % (str(gl.get("artifact") or "").replace(os.sep, "/"),
           gl.get("evidence_cutoff") or "—", gl.get("verdict") or "—"))
    add("")
    return L


CAUSAL_REBUILD_JSON = os.path.join(ROOT, "results", "etf_book_causal_rebuild.json")
GAP_JSON = os.path.join(ROOT, "results", "etf_book_overnight_gap.json")


def _older_than(stamp, ref):
    """True when `stamp` is a readable write time and strictly older than `ref`.

    Unknown stamps answer False: an unparsable time is not evidence of freshness, but it is
    also not evidence of staleness -- the caller keeps its value test in that case."""
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    try:
        a = dt.datetime.strptime(str(stamp), fmt)
        b = dt.datetime.strptime(str(ref), fmt)
    except (TypeError, ValueError):
        return False
    return a < b


def permission_face(perm_path=PERMISSION_JSON, gap_path=CUT_GAP_JSON,
                    ledger_path=PERMISSION_LEDGER_JSON):
    """How big this book is ALLOWED to be, against how big the list above orders (r1458).

    Three published receipts already hold this: the permission prices a floor from the
    sizing rulers, the cut-gap receipt turns that floor into integer lots to sell, and the
    floor ledger remembers the floor across rounds. This reader only reads them, and it
    refuses to print an obedience claim when two receipts quote different floors (two
    copies of one number is an E289 defect, not freshness). A missing receipt is UNKNOWN
    -- never a zero that would read as "no cut needed"."""
    perm = _load(perm_path) if os.path.exists(perm_path) else None
    gap = _load(gap_path) if os.path.exists(gap_path) else None
    led = _load(ledger_path) if os.path.exists(ledger_path) else None
    if not perm or perm.get("permitted_k") is None or perm.get("k_now") is None:
        return {"status": "unreadable",
                "artifact": _rel(perm_path, ROOT).replace(os.sep, "/"),
                "detail": "permission receipt absent or carries no permitted_k"}
    k_allowed = float(perm["permitted_k"])
    k_order = float(perm["k_now"])
    out = {
        "status": "ok",
        "artifact": _rel(perm_path, ROOT).replace(os.sep, "/"),
        "decision_date": perm.get("decision_date"),
        "ticket_file": perm.get("ticket_file"),
        # r1654: the receipt has always carried the bar its k_now was priced on; the page
        # dropped it, so the section audit could only say "no date at all, unverifiable"
        # about the one block that decides how big this book may be. `decision_date` is the
        # NEXT rebalance (a schedule), never this bar (r1617); `evidence_cutoff` is.
        "evidence_cutoff": perm.get("evidence_cutoff"),
        "k_order": round(k_order, 6),
        "k_allowed": round(k_allowed, 6),
        "ordered_cny": perm.get("book_amount_cny"),
        "allowed_cny": perm.get("permitted_book_cny"),
        "over_cny": perm.get("cut_cny"),
        "over_pp": perm.get("cut_pp"),
        "keep_allowed": perm.get("keep_allowed"),
        "readings": {k: {"k": v.get("k"), "delta_pp": v.get("delta_vs_now_pp"), "kind": v.get("kind")}
                     for k, v in (perm.get("readings") or {}).items()},
        "naive_permits_keep": (perm.get("naive_max_over_all_readings") or {}).get("keep_allowed"),
        "trim": None,
        "cost": None,
        "floor_verdict": None,
        "floor_sentence": None,
        "floor_k": None,
        "k_schedule_last": None,
        "consistency": {},
    }
    # the trim: integer lots off the published gap receipt, never re-derived here
    tr = (gap or {}).get("trim") or {}
    if tr.get("legs"):
        out["trim"] = {
            "legs": [{"symbol": l.get("symbol"), "price": l.get("price"),
                      "lots_now": l.get("lots_now"), "lots_target": l.get("lots_target"),
                      "lots_sell": l.get("lots_sell"), "sell_cny": l.get("sell_cny")}
                     for l in tr["legs"]],
            "lots_total": tr.get("lots_sell_total"),
            "sold_cny": tr.get("sold_cny"),
            "k_after": tr.get("k_after_integer_lots"),
            "within": tr.get("trim_within_permission"),
            "basis": tr.get("basis"),
        }
        out["cost"] = {k: (gap.get("cost") or {}).get(k)
                       for k in ("cost_bp_per_side", "tx_cny_one_side", "carry_cny_per_year",
                                 "repo_rate_pct", "repo_rate_date")}
        gu = (gap.get("cost") or {}).get("giveup_cny_per_year_ex_post") or {}
        out["cost"]["give_up_book_realized"] = gu.get("book_realized")
        out["cost"]["give_up_at_benchmark"] = gu.get("same_beta_benchmark")
    # the ledger: what the floor's own memory says about the NEXT decision bar
    asd = (led or {}).get("assessed") or {}
    if asd:
        out["floor_verdict"] = asd.get("verdict")
        out["floor_k"] = asd.get("floor")
        out["k_schedule_last"] = asd.get("k_schedule_last")
        out["schedule_last_date"] = asd.get("schedule_last_date")
        out["floor_action"] = asd.get("action")
        out["floor_sentence"] = (led or {}).get("sentence")
        out["floor_issued"] = asd.get("floor_issued")
        rows = (led or {}).get("rows") or []
        if rows:
            out["floor_ledger_issued_at"] = rows[-1].get("issued_at")
    # two receipts quoting the same floor must agree, or the page says so instead of obeying
    cons = out["consistency"]
    cons["generated"] = {"permission": perm.get("generated"), "gap": (gap or {}).get("generated"),
                         "ledger": (led or {}).get("generated")}
    if gap and gap.get("permitted_k") is not None:
        cons["permission_vs_gap"] = abs(float(gap["permitted_k"]) - k_allowed) < 1e-6
    if out["floor_k"] is not None:
        cons["permission_vs_ledger"] = abs(float(out["floor_k"]) - k_allowed) < 1e-6
    # r1559: "two receipts disagree" and "one receipt is older than its input" are two
    # different facts, and only the first is a contradiction. The cut-gap face runs off the
    # permission receipt; when it is rebuilt before that receipt the two numbers differ by
    # construction and the page used to print a contradiction it could not clear (11-11: the
    # page refused to certify a book that was 3.91pp under its own limit). Compare stamps
    # first, values second.
    cons["stale_readers"] = []
    for name, key in (("gap", "permission_vs_gap"),):
        if cons.get(key) is False:
            older = _older_than(cons["generated"].get(name),
                                cons["generated"].get("permission"))
            if older:
                cons["stale_readers"].append(
                    {"reader": name, "generated": cons["generated"].get(name),
                     "input_generated": cons["generated"].get("permission"),
                     "input": "results/etf_book_rebalance_permission.json"})
    cons["agree"] = all(cons.get(k) is not False for k in
                        ("permission_vs_gap", "permission_vs_ledger"))
    return out


# r1644: the verdict -> sentence table was a literal inside permission_block, so the
# selftest leg beside it could only pin ONE verdict's wording and kept demanding the
# REAPPLY_REQUIRED sentence after the floor ledger started reporting REISSUE_REQUIRED.
# One table, read by both the renderer and its leg, so a new verdict cannot pass by
# printing nothing.
FLOOR_VERDICT_ZH = {
    "REAPPLY_REQUIRED": "**这张单守住了，但排程没有**：下一张单会重新超额度，除非在那根决策 bar 上重新裁一次",
    "HOLDING": "**仓位本身就在额度之下**，没有需要修剪的东西",
    "NOT_ENFORCED": "**这张单也没有守住额度**",
    "REISSUE_REQUIRED": "**额度是按一张已经被取代的票定的**，要重新签发",
}


def permission_block(pf):
    """The lines this page prints about the size limit behind the list above."""
    L = []
    add = L.append
    add("## 这张单能下多大（额度）")
    add("")
    pf = pf or {}
    if pf.get("status") != "ok":
        add("这一节读不到额度面（`%s`）：%s。**上面那张清单没有经过额度检查**——"
            "它可能是按规则算出来的仓位，也可能是超过额度的仓位，本页分不出来。"
            % ((pf.get("artifact") or "results/etf_book_rebalance_permission.json"),
               pf.get("detail") or "无读数"))
        add("")
        return L
    stale = ((pf.get("consistency") or {}).get("stale_readers") or [])
    if pf.get("consistency", {}).get("agree") is False and not stale:
        add("**两张收据对同一个额度报了不同的数**（%s）——本页不宣称这张单守住了额度。"
            % json.dumps(pf.get("consistency"), ensure_ascii=False))
        add("")
        return L
    if stale:
        _s = stale[0]
        add("- **下游收据比额度面旧**：`%s` 写于 %s，而它读的 `%s` 写于 %s——那张表量的是上一版额度，"
            "不是这一版。本页据额度面本身判定这张单，但**不打印那张旧裁剪表**（按旧上限卖，正是"
            "「两个数不同源」最贵的用法）。"
            % (_s.get("reader"), _s.get("generated"), _s.get("input"),
               _s.get("input_generated")))
        add("")
    allowed = pf.get("allowed_cny")
    ordered = pf.get("ordered_cny")
    over = pf.get("over_cny")
    add("- 允许的仓位：**k=%.6f**（风险腿 ¥%s）；上面那张清单下的仓位：k=%.6f（¥%s）"
        % (pf["k_allowed"], format(allowed or 0, ",.0f"), pf["k_order"], format(ordered or 0, ",.0f")))
    if over and over > 0:
        add("- 所以上面那张表**超出额度 ¥%s（%.2f 个百分点）**，它不是可以照着下的单。"
            % (format(over, ",.0f"), pf.get("over_pp") or 0.0))
    else:
        add("- 这张单没有超过额度。")
        # r1559: two k's on one page and no word on which one binds was the open question --
        # answer it: the limit is the lowest PATH reading, a static mix does not vote, and the
        # distance to the limit is headroom, not a target.
        _paths = {n: float((r or {}).get("k")) for n, r in (pf.get("readings") or {}).items()
                  if (r or {}).get("kind") == "path" and (r or {}).get("k") is not None}
        if _paths:
            _lo = min(_paths, key=lambda n: _paths[n])
            _skip = sorted(n for n, r in (pf.get("readings") or {}).items()
                           if (r or {}).get("kind") != "path")
            add("- 这个额度由谁给出：路径读数 %s，最低的是 **%s k=%.6f**；%s 不投票。"
                % ("、".join("%s k=%.6f" % (n, _paths[n]) for n in sorted(_paths)), _lo,
                   _paths[_lo], "、".join(_skip) if _skip else "非路径读数"))
            _head = (pf["k_allowed"] - pf["k_order"]) * 100.0
            if _head > 0:
                _cny = (pf.get("allowed_cny") or 0) - (pf.get("ordered_cny") or 0)
                add("- 所以额度管的是**上限**不是目标：本单比它低 %.2f 个百分点（¥%s 的空位），"
                    "这个空位不构成加仓理由。" % (_head, format(_cny, ",.0f")))
    tr = {} if stale else (pf.get("trim") or {})
    if over and over > 0 and tr.get("legs"):
        add("")
        add("按额度执行要这样卖（整数手，卖出后 k=%.6f）：" % (tr.get("k_after") or 0.0))
        add("")
        add("| 代码 | 价 | 现在手数 | 目标手数 | 卖出手数 | 卖出 ¥ |")
        add("|---|---|---|---|---|---|")
        for l in tr["legs"]:
            add("| %s | %s | %s | %s | %s | %s |"
                % (l["symbol"], l["price"], format(l["lots_now"] or 0, ","),
                   format(l["lots_target"] or 0, ","), format(l["lots_sell"] or 0, ","),
                   format(l["sell_cny"] or 0, ",.0f")))
        add("| — | **合计** | | | **%s 手** | **¥%s** |"
            % (format(tr.get("lots_total") or 0, ","), format(tr.get("sold_cny") or 0, ",.0f")))
        add("")
        if tr.get("basis"):
            add("- 读法：%s" % tr["basis"])
        _tgt_cny = sum((l.get("lots_target") or 0) * 100 * float(l.get("price") or 0)
                       for l in tr["legs"])
        add("- 今天才建仓的话：照「目标手数」那一列买（%s 手），实际投入 **¥%s**——"
            "与额度的差是整手取整（欠投留在现金腿，不重分配）。"
            % ("/".join(format(l.get("lots_target") or 0, ",") for l in tr["legs"]),
               format(_tgt_cny, ",.0f")))
        if tr.get("within") is False:
            add("- ⚠ 这张裁剪表本身没有落回额度内，不许照它下单。")
        cost = pf.get("cost") or {}
        if cost.get("tx_cny_one_side") is not None:
            bits = ["一次卖出成本 ¥%s（%s bp/边）" % (format(cost["tx_cny_one_side"], ",.2f"),
                                                   cost.get("cost_bp_per_side"))]
            if cost.get("carry_cny_per_year") is not None:
                bits.append("少拿一年逆回购利息 ¥%s（按 %s%% 报价）"
                            % (format(cost["carry_cny_per_year"], ",.0f"),
                               cost.get("repo_rate_pct")))
            if cost.get("give_up_book_realized") is not None:
                bits.append("如果这条袖继续按自己实现过的收益走，一年少赚 ¥%s（按同 β 基准算只有 ¥%s）"
                            % (format(cost["give_up_book_realized"], ",.0f"),
                               format(cost.get("give_up_at_benchmark") or 0, ",.0f")))
            add("- 守额度的代价：%s。" % "；".join(bits))
    elif over and over > 0:
        if stale:
            add("- 这张单超出额度 ¥%s，但裁剪表比额度面旧，所以本页**不给出要卖几手**："
                "按上一版上限算出来的卖出量会少卖，照它下单等于没守这一版额度。"
                % format(over, ",.0f"))
        else:
            add("- 裁剪表读不到（`results/etf_book_cut_order_gap.json` 缺席）：知道超了 ¥%s，但不知道该卖多少手。"
                % format(over, ",.0f"))
    fv = pf.get("floor_verdict")
    if fv:
        zh = FLOOR_VERDICT_ZH.get(fv, "**%s**" % fv)
        add("")
        add("- 地板台账（`results/etf_book_floor_ledger.json`）：%s。" % zh)
        if pf.get("floor_sentence"):
            add("- 台账原话：%s" % pf["floor_sentence"])
        if pf.get("k_schedule_last") is not None:
            add("- 地板 k=%.6f（签给 %s 这一次换仓）；排程最后一根决策 bar k=%.6f（%s）。"
                % (pf.get("floor_k") or 0.0, pf.get("floor_issued") or "—",
                   pf.get("k_schedule_last") or 0.0, pf.get("schedule_last_date") or "—"))
    # the trap that a "keep it" reading falls into
    rd = pf.get("readings") or {}
    path_rows = [(k, v) for k, v in rd.items() if v.get("kind") == "path"]
    if path_rows:
        add("")
        add("- 额度没采用的读数（同一规则、同一面板，只换尺子）：%s。"
            % "；".join("%s k=%.6f (%+.2fpp)" % (k, v["k"], v.get("delta_pp") or 0.0)
                        for k, v in path_rows))
        if pf.get("naive_permits_keep"):
            add("- 如果拿「所有读数里最宽的那个」当许可，就会得出「可以不动」——这正是这一节要拦的那一步。")
    add("")
    return L


def _k_gap_module():
    """The producer module, imported once for every reader on this page (r1515)."""
    scripts_dir = os.path.join(ROOT, "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import etf_book_k_gap as _KG
    return _KG


def k_gap_face(path=K_GAP_JSON, page_bar=None, ticket_file=None):
    """Which names lost how many lots to the floor, and what buys one back (r1514).

    The producer (scripts/etf_book_k_gap.py) turns the sheet's single over-the-floor total
    into per-name short lots and the k increment that buys one more lot. This reader only
    checks and prints it: the rows must still add up to the face's own total (a table that
    does not add up is worse than no table), and another bar's -- or another ticket's --
    sheet must not be pasted onto this page. The sentence is the producer's own, imported
    rather than re-written (E289 one number, one implementation)."""
    if not os.path.exists(path):
        return {"status": "unreadable",
                "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "k-gap face absent"}
    g = _load(path) or {}
    rows = g.get("rows") or []
    if not rows or g.get("short_total_cny") is None \
            or g.get("k_rule") is None or g.get("k_now") is None:
        return {"status": "unreadable",
                "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face carries no rows or no rule/floor pair"}
    # r1515: the arithmetic and the "is this the same sheet" test moved into the producer
    # (etf_book_k_gap.verify) because the ORDER sheet now asks the same two questions of the
    # object it computes. One implementation, two readers (E289).
    _kgm = _k_gap_module()
    bad, _ = _kgm.verify(g)
    if bad:
        return {"status": "inconsistent",
                "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "；".join(bad), "rows": rows}
    out = {k: g.get(k) for k in
           ("bar", "decision_bar", "k_now", "k_rule", "dk_pp", "nav_sizing_cny",
            "nav_account_cny", "permission_floor", "short_total_cny",
            "short_share_of_book_pct", "account_base_gap_cny", "verdict",
            "cheapest_next_lot", "unpriced_rows", "ticket_file")}
    out["rows"] = rows
    out["artifact"] = _rel(path, ROOT).replace(os.sep, "/")
    out["status"] = "ok"
    _, mism = _kgm.verify(g, bar=page_bar, ticket_file=ticket_file)
    if mism:
        out["status"] = "mismatch"
        out["mismatch_reason"] = "；".join(mism)
    return out


def k_gap_sentence(kg):
    """The producer's own sentence, so the page never states this number a second way."""
    return _k_gap_module().sentence(kg)


def k_gap_block(kg, page_bar=None):
    """The per-name table, printed right after the trim inside the size section."""
    L = []
    add = L.append
    kg = kg or {}
    add("### 额度在这张单上具体砍掉了哪几手")
    add("")
    st = kg.get("status")
    if st == "unreadable":
        add("这一节读不到逐名分解（`%s`）：%s。**知道总额被裁，但不知道裁在哪几名身上。**"
            % (kg.get("artifact") or "results/etf_book_k_gap.json", kg.get("detail") or "无读数"))
        add("")
        return L
    if st == "inconsistent":
        add("这张逐名表的数字自己对不上（%s）——**本页不印一张加不起来的表**。"
            % (kg.get("detail") or "未知"))
        add("")
        return L
    if st == "mismatch":
        add("这张逐名表不是这一页这张单的（%s）——**不把另一张单的手数贴到这页上**。"
            % (kg.get("mismatch_reason") or "日期或票面不同"))
        add("")
        return L
    # no outer bold: the producer's sentence already bolds its own numbers, and wrapping it
    # would break the first marker (the r1504 rendering defect, again)
    add(k_gap_sentence(kg))
    add("")
    add("| 代码 | 价 | 本单手数 | 规则手数 | 少买手数 | 少买金额 | 再买一手要上调 k |")
    add("|---|---|---|---|---|---|---|")
    for r in kg["rows"]:
        add("| %s | %.3f | %s | %s | %s | ¥%s | %.4fpp |"
            % (r.get("symbol"), float(r.get("price") or 0.0),
               format(int(r.get("lots_ordered") or 0), ","),
               format(int(r.get("lots_at_rule") or 0), ","),
               format(int(r.get("short_lots") or 0), ","),
               format(float(r.get("short_cny") or 0.0), ",.2f"),
               float(r.get("next_lot_dk_pp") or 0.0)))
    add("| — | | | | **%s 手** | **¥%s** | |"
        % (format(sum(int(r.get("short_lots") or 0) for r in kg["rows"]), ","),
           format(float(kg.get("short_total_cny") or 0.0), ",.2f")))
    add("")
    add("- 口径：逐名差额按**票面自己的 sizing NAV（¥%s）**与票面自己的价算，取整规则与票面一致"
        "（floor(目标金额 / (价×100))）。"
        % format(float(kg.get("nav_sizing_cny") or 0.0), ",.0f"))
    if kg.get("account_base_gap_cny") is not None:
        add("- 账本那一侧的差是 **¥%s**（accrued NAV ¥%s 的基）——**两个基不同，不许相加**。"
            % (format(float(kg["account_base_gap_cny"]), ",.2f"),
               format(float(kg.get("nav_account_cny") or 0.0), ",.0f")))
    if kg.get("unpriced_rows"):
        add("- 没价的行没有计入合计（查不到的价格不写成 0）：%s。"
            % "、".join(str(s) for s in kg["unpriced_rows"]))
    add("")
    return L


def premium_face(path=PREMIUM_LEAK_JSON):
    """What the order pays ABOVE the basket it buys (r1463).

    Reads the published face only. Two rules carried here: an absent face is "cannot
    verify" (never a clean zero), and a face priced on a different session than the page's
    own bar is a mismatch, not freshness."""
    if not os.path.exists(path):
        return {"status": "unreadable",
                "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "premium-leak face absent"}
    f = _load(path) or {}
    if f.get("status") != "ok":
        return {"status": "unreadable",
                "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face status %r: %s" % (f.get("status"), f.get("note") or "")}
    tot = f.get("totals") or {}
    out = {
        "status": "ok",
        "artifact": _rel(path, ROOT).replace(os.sep, "/"),
        "session": f.get("iopv_session"),
        "ticket_session": f.get("ticket_session"),
        "session_match": f.get("session_match"),
        # r1823: the face names the ticket it priced. Carrying it here is what lets a
        # reader ask "is this the same ticket I am looking at" instead of assuming two
        # bodies of numbers with equal fields came off the same sheet (r1781/r1820).
        "ticket": f.get("ticket"),
        "verdict": f.get("verdict"),
        "verdict_reason": f.get("verdict_reason"),
        "names": f.get("names") or [],
        "totals": tot,
        "premium_names": f.get("premium_names") or [],
        "stress": f.get("stress") or {},
        "rulers": f.get("rulers") or {},
        "nav_ruler_history": f.get("nav_ruler_history") or {},
        "own_ruler": f.get("own_ruler") or {},
        "own_ruler_summary": f.get("own_ruler_summary") or {},
        "own_criteria": f.get("own_criteria") or {},
        "criteria": f.get("criteria") or {},
    }
    return out


def premium_board_gap(now=None):
    """(r1505) Which trading sessions the IOPV board behind this section never captured.

    Why the page needs it: the section above dates itself ("rate day 11-06, price day
    11-09") but a reader cannot tell WHY the rate is old, or whether it will catch up.
    The board is a realtime print taken after the close, so a missed session is not
    late -- it is gone. Single implementation lives in etf_premium_face.board_gap();
    this wrapper only carries the reading to the page (E289: no second copy)."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_premium_face as _epf
        return dict(_epf.board_gap(now=now))
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unavailable", "detail": str(exc)[:160]}


def premium_board_gap_lines(gap, rate_session=None):
    """The two-to-three lines this page prints about the board's own holes.

    r1509: `rate_session` is the session the TABLE above actually reads. Once the board
    holds a newer session than the one the table could use, "these numbers stop at
    <newest board>" is a false sentence printed directly under a header naming an older
    date -- the reader sees the page contradict itself. The two dates are different
    facts (what the board holds / what the table could take), so they are named apart.
    """
    L = []
    add = L.append
    gap = gap or {}
    st = gap.get("status")
    if st == "unavailable":
        add("- 这块板缺没缺日子，本页核验不了（%s）——不写成「没有缺口」。" % (gap.get("detail") or "无读数"))
        return L
    if st == "unreadable_calendar":
        add("- 这块板的完整性核验不了：官方交易日历读不出来，所以「缺了几天」是**未知**，"
            "不是零。下一次能抓：**%s**。" % (gap.get("next_capture_session") or "—"))
        return L
    miss = gap.get("missing")
    if miss is None:
        return L
    nxt = gap.get("next_capture_session") or "—"
    after = gap.get("next_capture_after")
    when = ("**%s %s 之后**" % (nxt, after)) if after else ("**%s**（现在就能抓）" % nxt)
    last_ds = str(gap.get("last_board"))[:10] if gap.get("last_board") else None
    rate_ds = str(rate_session)[:10] if rate_session else None
    if (miss and rate_ds and last_ds and rate_ds == last_ds
            and all(str(m)[:10] < last_ds for m in miss)):
        # r1511: the table IS reading the newest board, so a hole behind it stales
        # nothing. "These numbers will sit at <newest board> until someone fetches
        # again" was true while the table could only read an older board.
        add("- **这块板曾经漏过 %d 个交易日：%s。** 它是**收盘后抓一次的实时快照**，"
            "漏掉的那天重跑也拍不回来；但这几天都**在这张表用的那一天之前**——表读的是板上最新一版 "
            "**%s**，和本页的价同一天，缺口不拖累它。下一次抓取：%s。"
            % (len(miss), "、".join(str(m)[:10] for m in miss), last_ds, when))
    elif miss and rate_ds and last_ds and rate_ds != last_ds:
        # The board has moved past the session the table could take. Two dates, two facts.
        add("- **这块板缺了 %d 个交易日：%s。** 它是**收盘后抓一次的实时快照**，不是能回头补的"
            "历史序列——缺掉的那天重跑也拍不回来。板上最新一版是 **%s**（已经抓到），"
            "但**上面这张表用的是 %s**：表取的是本页价格那天之前最后一次读数，所以它不跟着"
            "新板走。等本页的价走到 **%s 或更晚**，这张表会自动换成那天——不用再等抓取。"
            "下一次抓取：%s。"
            % (len(miss), "、".join(miss), last_ds, rate_ds, last_ds, when))
    elif miss:
        add("- **这块板缺了 %d 个交易日：%s。** 它是**收盘后抓一次的实时快照**，不是能回头补的"
            "历史序列——缺掉的那天重跑也拍不回来，所以上面这些数会一直停在 **%s**，"
            "等到下一次收盘后有人跑一次 `etf_premium_face.py fetch`。下一次能同日报价：%s。"
            % (len(miss), "、".join(miss), last_ds or "—", when))
    elif gap.get("pending"):
        # r1883: past the close but inside the capture grace window, today has no
        # board yet -- that is DUE, not a hole. Printing "没有缺口" alone would be
        # half true (history is whole) and printing a hole count would be false.
        add("- 这块板从 **%s** 起每个交易日都有，没有缺口；**%s 的板还没抓到**（%s 收盘后 "
            "%d 分钟内算「待抓」，不是漏——它是收盘后的实时快照，过点就拍不回来了）。"
            "下一次抓取：%s。"
            % (gap.get("coverage_starts") or "—", (gap.get("pending") or ["—"])[0], "15:30",
               gap.get("capture_grace_min") or 30, when))
    else:
        add("- 这块板从 **%s** 起每个交易日都有，没有缺口（现在的读数就是最新收盘）；"
            "下一次抓取：%s。" % (gap.get("coverage_starts") or "—", when))
    return L


def premium_on_page_sheet(pb, page_sheet, tol_cny=100.0, tol_pct=0.5):
    """(r1503) What THIS page's sheet pays above IOPV, at the face's own premium rates.

    Why it exists: the published face is priced against the sheet that was executable when
    it ran. This page's sheet has since been trimmed by the permission floor (k 0.460 ->
    0.393), so the face's "share of the order" is 9.07% of a DIFFERENT order than the one
    the reader is looking at -- two yuan totals on one page, neither labelled, which is the
    defect the card ledger calls "one book, two sheets of paper".

    It is a recomputation, not a rescale: each name's premium rate is the face's, each
    name's weight is the page's, and both provenances are printed. A name on the page with
    no rate in the face is counted as unverifiable and stays OUT of the sum (never a zero).
    Returns None when there is nothing to say -- no page sheet, or the two sheets are the
    same sheet.
    """
    ps = page_sheet or {}
    legs = [l for l in (ps.get("legs") or []) if l and l.get("symbol")]
    amt = ps.get("amount_cny")
    tot = pb.get("totals") or {}
    face_amt = tot.get("book_amount_cny")
    if not legs or amt is None or face_amt is None:
        return None
    amt = float(amt)
    face_amt = float(face_amt)
    if abs(amt - face_amt) <= max(tol_cny, abs(face_amt) * tol_pct / 100.0):
        return None
    rate = {}
    xsess = set()
    for r in (pb.get("names") or []):
        if r.get("status") == "CROSS_SESSION_NAV" and r.get("symbol"):
            xsess.add(r["symbol"])
        if r.get("symbol") and r.get("status") == "OK" and r.get("premium_pct") is not None:
            rate[r["symbol"]] = float(r["premium_pct"])
    out = {"page_amount_cny": round(amt, 2), "face_amount_cny": round(face_amt, 2),
           "face_session": pb.get("session"), "rows": [], "unverifiable": [],
           "cross_session": [], "paid_cny": 0.0, "n_rows": 0}
    for l in legs:
        a = l.get("amount_cny")
        sym = l["symbol"]
        if a is None:
            out["unverifiable"].append(sym)
            continue
        p = rate.get(sym)
        if p is None:
            # (r1605) a name we CAN read but whose denominator is another session is not
            # "unreadable" -- it was read and refused. Keep the two buckets apart.
            (out["cross_session"] if sym in xsess else out["unverifiable"]).append(sym)
            continue
        paid = float(a) * p / 100.0
        out["rows"].append({"symbol": sym, "amount_cny": round(float(a), 2),
                            "premium_pct": p, "premium_cny": round(paid, 2)})
        out["paid_cny"] += paid
        out["n_rows"] += 1
    out["paid_cny"] = round(out["paid_cny"], 2)
    if out["n_rows"] == 0:
        out["share_of_page_pct"] = None
    else:
        out["share_of_page_pct"] = round(100.0 * out["paid_cny"] / amt, 4) if amt else None
    nav = tot.get("nav_cny")
    out["share_of_nav_pct"] = (round(100.0 * out["paid_cny"] / float(nav), 4)
                               if nav else None)
    cagr = tot.get("book_cagr_pct")
    if cagr:
        out["years_of_backtest_return_paid"] = round(
            out["share_of_page_pct"] / float(cagr), 4) if out.get("share_of_page_pct") else None
    return out


def premium_block(pb, page_bar=None, page_sheet=None, board_gap=None, page_day=None):
    """The lines this page prints about what the order pays above the basket."""
    L = []
    add = L.append
    add("## 这张单买的东西本身值多少（溢价）")
    add("")
    gap = premium_board_gap() if board_gap is None else board_gap
    pb = pb or {}
    # r1665: every rate below is the face's own session. The page is rebuilt on weekends, so
    # "today" is only true when the reader's day IS that session -- otherwise the bullet
    # asks a reader to judge a Friday rate by their own calendar.
    _pb_face_ds = str(pb.get("session"))[:10] if pb.get("session") else None
    _pb_same_day = bool(page_day and _pb_face_ds and str(page_day)[:10] == _pb_face_ds)
    if _pb_same_day:
        # r2475: the bare word carried no date, and live_book_day_words counted it as a
        # printed line nobody could date (undated 3 -> 2). The anchor rides inside the word,
        # the same shape day_word has used since r1894.
        _pb_cheap = "这张单今天（%s）不便宜" % _pb_face_ds
    elif _pb_face_ds:
        _pb_cheap = "这张单在 %s 那天不便宜" % _pb_face_ds
    else:
        _pb_cheap = "这张单不便宜"
    if pb.get("status") != "ok":
        add("这一节读不到溢价面（`%s`）：%s。**上面那张清单因此没有经过溢价检查**——"
            "按什么价格买到多少篮子价值，本页分不出来。" % (
                (pb.get("artifact") or "results/etf_book_premium_leak.json"),
                pb.get("detail") or "无读数"))
        add("")
        for line in premium_board_gap_lines(gap):
            add(line)
        add("")
        return L
    if page_bar and pb.get("session") and str(page_bar)[:10] != str(pb["session"])[:10]:
        add("溢价面是按 **%s** 的 IOPV 算的，本页的价是 **%s**——两个日子对不上，"
            "下面这些数不能直接搬到本页这张单上。" % (pb["session"], page_bar))
        add("")
    for line in premium_board_gap_lines(gap, rate_session=pb.get("session")):
        add(line)
        add("")
    tot = pb.get("totals") or {}
    paid = tot.get("premium_paid_cny") or 0.0
    share = tot.get("premium_share_of_order_pct")
    share_nav = tot.get("premium_share_of_nav_pct")
    # r1503: the face is priced on ITS sheet, this page prints ANOTHER one (the floor
    # trimmed it since). Say which sheet the sentence is about before a reader subtracts
    # two yuan totals that were never meant to match.
    onpage = premium_on_page_sheet(pb, page_sheet)
    top = [r for r in pb.get("names") or [] if r.get("status") == "OK"
           and (r.get("market_pctile") or 0.0) >= ((pb.get("criteria") or {}).get("top_pctile") or 95.0)]
    # r1605: the money total can be NEGATIVE (a discount). "有 ¥-2,107 买的是溢价" is a
    # sentence that contradicts its own arithmetic -- say 折价 / 少付 when it is below NAV.
    if paid < 0:
        _what = ("有 **¥%s** 是**折价**（价格低于这只 ETF 自己一篮子资产的部分），"
                 "等于比篮子便宜" % format(-paid, ",.0f"))
    else:
        _what = ("有 **¥%s** 买的是**溢价**（价格高出这只 ETF 自己一篮子资产的部分），"
                 "不是篮子的价值" % format(paid, ",.0f"))
    sentence = ("清单上 **¥%s** 的单里，%s"
                % (format(tot.get("book_amount_cny") or 0, ",.0f"), _what))
    if onpage:
        sentence = ("溢价面自己那张单 **¥%s** 里，%s"
                    % (format(onpage["face_amount_cny"], ",.0f"), _what))
    if share is not None:
        sentence += ("——占它那张单的 **%.2f%%**" if onpage else "——占这张单的 **%.2f%%**") % share
    if share_nav is not None:
        sentence += "、占总资金的 **%.2f%%**" % share_nav
    # r1504: the sentence already bolds its own amounts. Wrapping it in another ** made the
    # rendered page break the bold at the first inner marker ("那张单 **￥459,796** 里"), so the
    # one line a reader sees first read as a typo. Bold lives inside the sentence only.
    add("%s。" % sentence)
    add("")
    if top:
        add("其中 %d 只票站在全市场 **%d** 只 ETF 溢价的最高 5%% 里（%s）。"
            % (len(top), (top[0].get("market_n") or 0),
               "、".join("%s 第 %s" % (r["symbol"], r.get("market_rank")) for r in top)))
        add("")
    # r1605: a QDII whose NAV belongs to ANOTHER session is not "expensive today" -- the gap
    # between a price and a tomorrow-dated NAV is the gap between two trading days. The money
    # total already leaves it out; say so here, with the names and both dates, or a reader
    # will subtract the line above from a table that has one row more than the total covers.
    xs = [r for r in pb.get("names") or [] if r.get("status") == "CROSS_SESSION_NAV"]
    if xs:
        _face_ds = str(pb.get("session"))[:10] if pb.get("session") else "—"
        pairs = "、".join("%s（净值日期 %s）" % (r["symbol"], r.get("nav_session") or "未知")
                          for r in xs)
        add("另有 **%d 只**不在上面那个钱数里：%s 的价格是 **%s** 的价，净值却属于另一个交易日"
            "——两天的差被当成「溢价」，会凭空多出一笔亏损。这 %d 只按「比不了」处理："
            "既不记为溢价、也不记为折价。"
            % (len(xs), pairs, _face_ds, len(xs)))
        add("")
    # r1553: the cross-section above answers "is this expensive versus the whole board
    # today". It cannot answer "is this expensive for THIS fund", which is the question a
    # holder of it asks. The own-history ruler answers that from the fund's own 800-1,600
    # sessions -- and it is a DIFFERENT day's reading (close / published NAV is disclosed
    # with a lag), so its date travels with the sentence.
    own_s = pb.get("own_ruler_summary") or {}
    own = pb.get("own_ruler") or {}
    _own_face_ds = str(pb.get("session"))[:10] if pb.get("session") else "—"
    if own_s.get("verdict") and own_s.get("verdict") != "OWN_HISTORY_UNREADABLE":
        hot = own_s.get("in_own_top_decile") or []
        oc = pb.get("own_criteria") or {}
        bits = []
        for code in hot:
            st = own.get(code) or {}
            if st.get("status") == "OK":
                bits.append("%s 在 %d 个交易日里排第 %s（%.1f 分位，中位 %.2f%%，当日 %+.2fpp）"
                            % (code, st["n_obs"], st.get("last_rank"),
                               st.get("last_pctile") or 0.0, st.get("median_pct") or 0.0,
                               st.get("above_own_median_pp") or 0.0))
        add("换一把尺子再问一遍——**只看这只基金自己的历史**（收盘价 ÷ 已公布单位净值 − 1，"
            "按日期配对）：%d 只可读的票里有 **%d 只**落在自己历史的最高一档（>%.0f 分位）。%s。"
            % (own_s.get("n_readable") or 0, len(hot), oc.get("top_decile_pctile") or 90.0,
               "；".join(bits) if bits else "无"))
        add("")
        add("这两把尺子量的是两个日子：上面那张表是 **%s** 的盘中 IOPV 溢价，这一句是各自最后一个"
            "「收盘价与已公布净值都有」的交易日（%s）。不混算、不相减。"
            % (_own_face_ds, "、".join(sorted({str((own.get(c) or {}).get("last_day"))
                                           for c in (own or {}) if (own.get(c) or {}).get("last_day")})
                                  ) or "—"))
        add("")
        rv = own_s.get("revert_to_own_median_cny")
        if rv:
            st_z = (pb.get("stress") or {}).get("if_premium_reverts_to_zero_cny")
            add("按「溢价回到各自历史中位」重估这批单：**¥%s**（占资金的 %.2f%%；只覆盖 %d/%d 只"
                "有历史的票，其余票不在这个数里）——"
                "这不是「回到零」的极端情形，是**回到它们平常的样子**；作为对照，回到零是 ¥%s。"
                % (format(abs(rv), ",.0f"),
                   abs((pb.get("stress") or {}).get("if_premium_reverts_to_own_median_pct_of_nav") or 0.0),
                   own_s.get("n_readable") or 0, own_s.get("n_names") or 0,
                   format(abs(st_z or 0), ",.0f")))
            add("")
    # r1504: the dates go INTO the table header. A sentence above the table can be skipped,
    # and the row a reader copies carries no date of its own -- so "which day is this rate
    # from" has to travel with each column, not sit in prose. Every column here (price,
    # IOPV, premium, rank) comes from the face's own session; the page's sheet prices are
    # a different day, and the header says which one this table is.
    _face_ds = str(pb.get("session"))[:10] if pb.get("session") else "—"
    _page_ds = str(page_bar)[:10] if page_bar else "—"
    if page_bar and pb.get("session") and _page_ds != _face_ds:
        add("本表每一列——价格、IOPV、溢价率、全市场排名——都是 **%s** 那一天的读数；"
            "本页这张单的价是 **%s** 的。一张表只装一个日子。" % (_face_ds, _page_ds))
        add("")
    add("| 代码 | 类别 | 参考价（%s） | 同一日的 IOPV（%s） | 溢价 | 买溢价 ¥ | 全市场排名 |"
        % (_face_ds, _face_ds))
    add("|---|---|---|---|---|---|---|")
    for r in pb.get("names") or []:
        if r.get("status") == "OK":
            add("| %s | %s | %s | %s | %+.2f%% | %s | %s/%s |"
                % (r["symbol"], r.get("class") or "", r.get("price"), r.get("iopv"),
                   r.get("premium_pct") or 0.0, format(r.get("premium_paid_cny") or 0, ",.2f"),
                   r.get("market_rank"), r.get("market_n")))
        elif r.get("status") == "CROSS_SESSION_NAV":
            # the reading is real, its denominator is another day's -- print both, and do
            # not put it in the 买溢价 column (that column is money the order pays)
            add("| %s | %s | %s | %s（净值 %s） | %+.2f%% | 比不了 | — |"
                % (r.get("symbol"), r.get("class") or "", r.get("price"), r.get("iopv"),
                   r.get("nav_session") or "日期未知", r.get("premium_pct") or 0.0))
        else:
            add("| %s | %s | %s | — | — | 无法核验（%s） | — |"
                % (r.get("symbol"), r.get("class") or "", r.get("price"), r.get("status")))
    add("| — | **合计** | | | | **¥%s** | |"
        % format(paid, ",.2f"))
    add("")
    if tot.get("n_unverifiable"):
        add("- %d 只票这一天没有 IOPV 读数，上面的合计**不含**它们——是「查不到」，不是「没有溢价」。"
            % tot["n_unverifiable"])
    if onpage:
        add("")
        add("**按本页这张单重算**（份数×价取本页，溢价率取 %s 那次读数）：**¥%s**，"
            "占本页这张单 **%s%%**、总资金 **%s%%**——这才是你手上这张单要付的溢价。"
            % (onpage.get("face_session") or "溢价面那一次",
               format(onpage["paid_cny"], ",.0f"),
               "—" if onpage.get("share_of_page_pct") is None
               else "%.2f" % onpage["share_of_page_pct"],
               "—" if onpage.get("share_of_nav_pct") is None
               else "%.2f" % onpage["share_of_nav_pct"]))
        add("")
        add("- 两张单不是一回事：溢价面那张 **¥%s**、本页这张 **¥%s**。两个金额并列，不许相加，"
            "也不许拿上面那个百分之几套到本页的 ¥ 上。"
            % (format(onpage["face_amount_cny"], ",.0f"),
               format(onpage["page_amount_cny"], ",.0f")))
        add("")
        add("| 代码 | 本页金额（%s 价） | 溢价率（%s 读数） | 买溢价 ¥ |" % (_page_ds, _face_ds))
        add("|---|---|---|---|")
        for r in onpage["rows"]:
            add("| %s | ¥%s | %+.2f%% | %s |"
                % (r["symbol"], format(r["amount_cny"], ",.0f"), r["premium_pct"],
                   format(r["premium_cny"], ",.2f")))
        add("| — | **合计** | | **¥%s** |" % format(onpage["paid_cny"], ",.2f"))
        add("")
        if onpage.get("unverifiable"):
            add("- %s 在本页这张单上没有可配的溢价率（溢价面那天没读到它的 IOPV）——"
                "上面的合计**不含**它们，是「查不到」，不是「没有溢价」。"
                % "、".join(onpage["unverifiable"]))
            add("")
    st = pb.get("stress") or {}
    if st.get("if_premium_reverts_to_zero_cny") is not None:
        _z = float(st["if_premium_reverts_to_zero_cny"])
        if _z < 0:
            add("- 如果溢价回落到 0（限购放开、套利关门被打开），这一笔就是 **¥%s** 的损失，"
                "占总资金 %s%%——溢价不是手续费，它是一笔押在「别人继续愿意多付」上的钱。"
                % (format(-_z, ",.0f"), st.get("if_premium_reverts_to_zero_pct_of_nav")))
        else:
            # a discount, not a premium: reverting to zero is a gain, and calling it a loss
            # is how a page ends up contradicting its own sign
            add("- 反过来：这张单是**折价**进的，若价格回到篮子价值，这一笔是 **¥%s** 的收益"
                "（占总资金 %s%%）——折价同样会消失，别把它当成白拿。"
                % (format(_z, ",.0f"), st.get("if_premium_reverts_to_zero_pct_of_nav")))
    if tot.get("years_of_backtest_return_paid") is not None:
        _y = float(tot["years_of_backtest_return_paid"])
        if _y >= 0:
            add("- 换个说法：按这本书自己回测的 %.2f%%/年，这一次入场先付出了 **%.2f 年**的收益。"
                % (tot.get("book_cagr_pct") or 0.0, _y))
        else:
            add("- 换个说法：按这本书自己回测的 %.2f%%/年，这一次折价等于白拿 **%.2f 年**的收益。"
                % (tot.get("book_cagr_pct") or 0.0, -_y))
    if paid < 0:
        add("- 但折价可以随时消失——它是这张单这一刻的读数，不是这本书的常态。")
    else:
        add("- 但溢价可以长期存在——限购让一二级套利关不上门，这类 ETF 常年溢价。所以这不是卖出的理由，"
            "是「%s」的读数。" % _pb_cheap)
    hist = pb.get("nav_ruler_history") or {}
    if hist:
        rows = [v for v in hist.values() if (v or {}).get("status") == "OK"]
        thin = [v for v in hist.values() if (v or {}).get("status") != "OK"]
        if rows:
            add("- **另一把尺子（收盘价 ÷ 已披露单位净值 − 1）**：%s。它和上面不是同一个量"
                "（净值晚一天披露），并列放着不许相加。"
                % "；".join("%s 中位 %+.2f%%（%d 次观测）" % (r["symbol"], r["median_pct"], r["n_obs"])
                           for r in rows))
        if thin:
            # r1553: this sentence used to end at "the page cannot answer whether today's
            # premium is high" -- true for THIS lane (the fund-premium snapshot lane is 16
            # sessions deep), but the page now answers it above from each fund's own 800+
            # sessions. Leaving the old wording prints "cannot answer" under an answered
            # question, so it names the lane it is about and points at the answer.
            # r1556: that pointer was unconditional. On 2026-11-11 all three cross-border
            # legs of the ticket were also NO_LOCAL_HISTORY up there (no NAV backfill for
            # them), so the page printed "cannot answer" and "already answered" about the
            # same symbols one paragraph apart. Split by what the other ruler holds.
            _own_rec = pb.get("own_ruler") or {}
            _min_obs = (pb.get("criteria") or {}).get("min_history_obs")
            _answered = [t.get("symbol") or "?" for t in thin
                         if (_own_rec.get(t.get("symbol") or "") or {}).get("status") == "OK"]
            _unanswered = [t.get("symbol") or "?" for t in thin
                           if (_own_rec.get(t.get("symbol") or "") or {}).get("status") != "OK"]
            add("- 基金溢价快照这条路（T-16 车道）对 %s 观测不足（少于 %s 次）——"
                "它答不了「这一次的溢价算不算高」。"
                % ("、".join(t.get("symbol") or "?" for t in thin), _min_obs))
            if _answered:
                add("- %s 这件事由上一段的「基金自己历史」那把尺子回答了，两把尺子各管各的日子。"
                    % "、".join(_answered))
            if _unanswered:
                add("- %s 两把尺子都答不了：快照不够 %s 次，这只基金本地也还没有够长的净值历史——"
                    "是「没有历史可比」，不是「没有溢价」。"
                    % ("、".join(_unanswered), _min_obs))
    add("")
    add("- 机器判词（`%s`）：**%s** — %s。" % (pb.get("artifact"), pb.get("verdict"),
                                              pb.get("verdict_reason")))
    add("")
    return L


# r1502: the section above says what the order PAYS above IOPV. The operator's next question
# is what the price did after paying it, and that answer already exists in
# results/etf_premium/PREMIUM-FORWARD.json -- cut to this sheet's own legs by
# etf_book_order.premium_read (r1501). Importing that function instead of parsing the face
# here is the point: two human faces may not disagree about a number neither of them
# computes (E509 family; the ORDER sheet and this page must print the same rows).
PREMIUM_FORWARD_JSON = os.path.join(ROOT, "results", "etf_premium", "PREMIUM-FORWARD.json")


def premium_forward_face(ticket=None, results_dir=None):
    """What these funds' own records did after a premium reading like today's.

    Single implementation: the rows, the verdict word and the money column come out of
    `etf_book_order.premium_read`, the same call the ORDER sheet renders from. This face
    only carries that block up to the page; it re-derives nothing and types no word.
    """
    art = _rel(PREMIUM_FORWARD_JSON, ROOT).replace(os.sep, "/")
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import etf_book_order as _obo
        pr = _obo.premium_read(ticket or {}, None, results_dir=results_dir)
    except Exception as exc:  # an unreadable producer is a status, never a crashed page
        return {"status": "unreadable", "artifact": art,
                "detail": "premium_read failed: %s" % exc}
    if pr.get("fwd_status") != "produced":
        return {"status": "unreadable", "artifact": art,
                "detail": "forward face %s" % (pr.get("fwd_status") or "missing")}
    return {"status": "ok", "artifact": art,
            "face_asof": pr.get("fwd_face_asof"), "stale": pr.get("fwd_stale"),
            "verdict": pr.get("fwd_verdict"), "horizon": pr.get("fwd_horizon"),
            "sentence": pr.get("fwd_sentence"), "caveat": pr.get("fwd_caveat"),
            "rows": list(pr.get("fwd_rows") or []),
            "missing_legs": list(pr.get("fwd_missing_legs") or []),
            "cny_total": pr.get("fwd_cny_total"),
            "sample_signature": pr.get("fwd_sample_signature"),
            "sample_legs": list(pr.get("fwd_sample_legs") or []),
            "sample_changed": pr.get("fwd_sample_changed"),
            "sample_previous_legs": list(pr.get("fwd_sample_previous_legs") or []),
            "sample_previous_session": pr.get("fwd_sample_previous_session")}


def premium_forward_block(pf, page_bar=None, page_day=None):
    """The lines this page prints about what the price did after such a reading."""
    L = []
    add = L.append
    add("## 付了溢价之后，这些基金自己的价格怎么走")
    add("")
    pf = pf or {}
    # r1665: this cross-reference names the previous section's money total, which is priced
    # on THIS face's session. Rebuilt on a Saturday, "today" re-dates a Friday reading.
    _pfw_asof = str(pf.get("face_asof"))[:10] if pf.get("face_asof") else None
    if page_day and _pfw_asof and str(page_day)[:10] == _pfw_asof:
        # r2475: the word carried no date (undated line #2). Same anchor-in-the-word rule.
        _pfw_prev = "**今天（%s）多付了多少**" % _pfw_asof
    elif _pfw_asof:
        _pfw_prev = "**%s 那天多付了多少**" % _pfw_asof
    else:
        _pfw_prev = "**上一节那份溢价读数多付了多少**"
    add("（上一节说的是%s，这一节说的是**付过之后，这只基金自己在同样处境下的历史里怎么走**"
        "——两个问题、两个数，不许相加。）" % _pfw_prev)
    add("")
    if pf.get("status") != "ok":
        add("这一条**还没被量过**（`%s` 读不到：%s）。没测不等于没问题——它只是说这条路还没有人量过。"
            % (pf.get("artifact") or "results/etf_premium/PREMIUM-FORWARD.json",
               pf.get("detail") or "无读数"))
        add("")
        return L
    if page_bar and pf.get("face_asof") and str(page_bar)[:10] != str(pf["face_asof"])[:10]:
        add("这张读数按 **%s** 的票面算，本页价的日期是 **%s**——两个日子对不上，下面这些数不能直接搬到今天的单上。"
            % (pf["face_asof"], page_bar))
        add("")
    h = pf.get("horizon") or "?"
    # r1664: "今日档位" is the bucket the READ face saw. It is only "today's" bucket when that
    # reading's session is the page's own day -- otherwise the header names the session, since
    # the page is rebuilt on weekends and the column would otherwise re-date a Friday reading.
    _asof = pf.get("face_asof")
    _same_day = bool(page_day and _asof and str(page_day)[:10] == str(_asof)[:10])
    # r2475: the same-day header said 今日档位 with no date beside it (undated line #3); the
    # word now carries the session it was read on, like every other day word on this page.
    add("| 代码 | %s | 同档此后 %s 个交易日均涨 | 观测 | t | 本单金额 | 同档折成钱 |"
        % ("今日档位（%s 的读数）" % _asof if _same_day
           else "档位（%s 的读数）" % (_asof or "读数日"), h))
    add("|---|---|---|---|---|---|---|")
    for r in pf.get("rows") or []:
        add("| %s | %s | %+.2f%% | %s | %+.1f | %s | %s |"
            % (r.get("symbol"), r.get("bucket") or "?",
               float(r.get("mean_pct") or 0.0), r.get("n") or 0, float(r.get("t") or 0.0),
               format(r.get("amount_cny") or 0, ",.0f"),
               ("%+.0f" % float(r["same_bucket_move_cny"]))
               if r.get("same_bucket_move_cny") is not None else "—"))
    tot = pf.get("cny_total")
    add("| — | | | | | **合计** | **%s** |"
        % (format(float(tot), "+,.0f") if tot is not None else "—"))
    add("")
    if pf.get("missing_legs"):
        add("- %s 在这张面上没有读数——是「没量过」，不是「没有漂移」。"
            % "、".join(pf["missing_legs"]))
    add("- 判词 **%s**：%s" % (pf.get("verdict") or "?", pf.get("sentence") or ""))
    # r1562: the verdict has a referent -- the funds it measured. Name it, and say out loud
    # when it was replaced (11-11: MIXED/-0.133 -> HIGH_PREMIUM_PAYS/+0.023 was a new set of
    # funds, not new information about the old ones).
    if pf.get("sample_changed"):
        add("- **这张表的样本被换过**：上一次量的是 %s（%s 的票面），这一次是 %s —— 两个判词"
            "**不能跨日比较**，也不是「数据变了」。"
            % ("、".join(pf.get("sample_previous_legs") or []) or "?",
               pf.get("sample_previous_session") or "?",
               "、".join(pf.get("sample_legs") or []) or "?"))
    elif pf.get("sample_signature"):
        add("- 样本与上一次发布相同（%s，签名 `%s`）——这一节的判词可以与上一日并读。"
            % ("、".join(pf.get("sample_legs") or []), pf["sample_signature"]))
    if pf.get("caveat"):
        add("- %s" % pf["caveat"])
    add("- 出处：`%s`（scripts/etf_book_premium_forward.py 单一生产者；按本票的腿裁剪由 "
        "scripts/etf_book_order.py 的 premium_read 完成，票面与本页同源）。" % pf.get("artifact"))
    add("")
    return L


# r1656: two blocks of this page are not measurements -- the source list is a set of paths,
# the authority block is a count of hours since a machine last wrote. Both were filed by the
# section auditor under "carries no date", a bucket no reader can act on because neither will
# ever carry a bar. Each declares its reason from the auditor's enum instead.
PAGE_NO_BAR_REASONS = {"sources": "pointer_block", "authority": "human_ages",
                       # r1673: the fleet block measures how long ago a machine wrote, which
                       # is a clock reading like the authority block, never a bar.
                       "fleet": "human_ages"}

SIBLING_GAP_WORDS = {
    "PERSISTENT_GAP": "长期收的",
    "EPISODIC_GAP": "今天才有",
    "NO_GAP": "今天没有价差",
    "AMBIGUOUS_GAP": "读不出方向",
    "INSUFFICIENT_HISTORY": "历史太短，读不出",
    "CANNOT_VERIFY": "无法核验",
}


def sibling_gap_face(path=SIBLING_GAP_JSON):
    """Whether today's sibling premium gap is a rate or an episode (r1465).

    Read-only over the published face. An absent face is "cannot verify" -- never "the gap
    repeats" -- and a face anchored on another session is a mismatch, not freshness."""
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "sibling-gap face absent"}
    f = _load(path) or {}
    if not f.get("pairs"):
        # r1656: "no pair could be priced" is not "this face has no day". The face states the
        # session it was built on, and dropping it made the page print a section the auditor
        # could only file as undated -- the very defect the reader is warned about above. An
        # unreadable face still carries its day; what it cannot carry is a number.
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face carries no priced pair",
                "session": f.get("session"),
                "sentence": f.get("sentence"),
                "verdict_counts": f.get("verdict_counts") or {},
                "skipped_legs": f.get("skipped_legs") or [],
                "label_family": f.get("label_family") or [],
                "label_family_board_session": f.get("label_family_board_session"),
                "label_family_sensitivity": f.get("label_family_sensitivity") or []}
    return {
        "status": "ok",
        "artifact": _rel(path, ROOT).replace(os.sep, "/"),
        "session": f.get("session"),
        "pairs": f.get("pairs") or [],
        "skipped_legs": f.get("skipped_legs") or [],
        "sentence": f.get("sentence"),
        "today_gain_cny": f.get("today_gain_cny"),
        "repeatable_gain_cny": f.get("repeatable_gain_cny"),
        "one_off_gain_cny": f.get("one_off_gain_cny"),
        "immaterial_gain_cny": f.get("immaterial_gain_cny"),
        "criteria": f.get("criteria") or {},
        "caveats": f.get("caveats") or [],
        "label_family": f.get("label_family") or [],
        "label_family_board_session": f.get("label_family_board_session"),
        "label_family_sensitivity": f.get("label_family_sensitivity") or [],
    }


def sibling_gap_block(sg, page_bar=None, page_day=None):
    """The lines this page prints about whether the swap saving repeats.

    r1667: every "today" in this block was priced off the gap face's own session. On a
    page rebuilt the next day that sentence reads as the reader's day -- the same defect
    the premium/fill/do-or-wait blocks were fixed for (r1664/r1666). The day word now
    follows page_day; when the page has no day, or the face has no session, the old
    wording stands.
    """
    L = []
    add = L.append
    sg = sg or {}
    _sg_ds = str(sg.get("session") or "")[:10] or None
    _now = day_word(page_day, _sg_ds)
    _now_adj = day_word_adj(page_day, _sg_ds)
    add("## 这个价差是长期收的，还是只有 %s 才有" % _now)
    add("")
    if sg.get("status") != "ok":
        # r1656: say which half is missing. "No priced pair" is a day that exists with no
        # sibling to compare; it is not a face the reader should treat as undated or broken.
        _day = sg.get("session")
        _where = ("这一面是拿 **%s** 的盘口建的（日期在，缺的是能配对的两只票），" % _day
                  if _day else "")
        _counts = sg.get("verdict_counts") or {}
        _why = ""
        if _counts:
            # r1803: the cause is no longer a single sentence. A leg can be unpriced because the
            # board offers no second ticker under its label, or because it does and the prices
            # say the two are not one basket. Printing "没有第二只活着的票" for the second case
            # would state a fact the face contradicts.
            _lf_states = {}
            for _n in sg.get("label_family") or []:
                _lf_states[_n.get("state")] = _lf_states.get(_n.get("state"), 0) + 1
            _parts = []
            if _lf_states.get("NO_ALTERNATIVE"):
                _parts.append("%d 只的名字在盘上没有第二只活票" % _lf_states["NO_ALTERNATIVE"])
            if _lf_states.get("LABEL_NOT_A_BASKET"):
                _parts.append("%d 只名字一样但价说不是同一篮子" % _lf_states["LABEL_NOT_A_BASKET"])
            if _lf_states.get("CANNOT_VERIFY"):
                _parts.append("%d 只读不出" % _lf_states["CANNOT_VERIFY"])
            _cause = ("（%s）" % "；".join(_parts)) if _parts else "（同类标签上没有第二只活着的票）"
            _why = "；这一天的 %d 只腿全部落在 %s%s" % (
                sum(_counts.values()), "、".join(_counts), _cause)
        add("这一节读不到价差历史面（`%s`）：%s。%s**因此本页只有 %s 的价差，说不出它会不会天天有**%s——"
            "把 %s 的一次价差当成长期成本，和把它当成可以永远重复的收益，都是本页现在不能支持的说法。"
            % (sg.get("artifact") or "results/etf_book_sibling_gap.json", sg.get("detail") or "无读数",
               _where, _now, _why, _now))
        add("")
        return L
    if page_bar and sg.get("session") and str(page_bar)[:10] != str(sg["session"])[:10]:
        add("价差历史面是拿 **%s** 的盘口锚定的，本页的价是 **%s**——两个日子对不上，"
            "下面这些历史分位不能搬到 %s 单上。" % (sg["session"], page_bar, _now_adj))
        add("")
    today = sg.get("today_gain_cny") or 0.0
    rep = sg.get("repeatable_gain_cny") or 0.0
    one = sg.get("one_off_gain_cny") or 0.0
    if today:
        add("**同一笔钱换只票能多买 ￥%s 的篮子，其中按历史平均价差只算得上 ￥%s 是「以后还能再拿到」的，"
            "剩下 ￥%s 是 %s 这一次。**" % (format(today, ",.0f"), format(rep, ",.0f"), format(one, ",.0f"), _now))
        add("")
    add("| 这只票 | 换到 | %s价差 | 历史平均 | 多少交易日 | %s分位 | 读法 |" % (_now, _now))
    add("|---|---|---|---|---|---|---|")
    for pr in sg.get("pairs") or []:
        d = pr.get("stats") or {}
        word = SIBLING_GAP_WORDS.get(pr.get("verdict"), pr.get("verdict") or "")
        if pr.get("verdict") == "PERSISTENT_GAP" and (pr.get("flags") or {}).get("today_is_tail"):
            word += "（但 %s 是最高分位）" % _now
        add("| %s | %s %s | %+.2fpp | %s | %s | %s | %s |" % (
            pr.get("leg_symbol"), pr.get("sibling_symbol") or "", pr.get("sibling_name") or "",
            pr.get("gap_today_pp") or 0.0,
            ("%+.2fpp" % d["mean_pp"]) if d.get("mean_pp") is not None else "—",
            d.get("days", "—"),
            ("%.0f%%" % d["today_percentile"]) if d.get("today_percentile") is not None else "—",
            word))
    add("")
    for pr in sg.get("pairs") or []:
        d = pr.get("stats") or {}
        if pr.get("verdict") in ("PERSISTENT_GAP", "EPISODIC_GAP") and d:
            tail = (pr.get("flags") or {}).get("today_is_tail")
            if pr["verdict"] == "PERSISTENT_GAP":
                say = ("这只票历史上多数日子都比换过去那只贵，平均 %+.2fpp（%d 个交易日，同向占 %.0f%%）——"
                       "长期换掉它是对的；但 %s 的 %+.2fpp 是这段历史里的第 %.0f 分位，"
                       "高出来的那部分是 %s 这一次，不是长期成本。"
                       % (d["mean_pp"], d["days"], 100 * d["share_days_positive"],
                          _now, pr.get("gap_today_pp") or 0.0, d["today_percentile"], _now))
                if not tail:
                    say = ("这只票历史上多数日子都比换过去那只贵，平均 %+.2fpp（%d 个交易日，同向占 %.0f%%）"
                           "——%s 的 %+.2fpp 与它一致，长期换掉它就是一次性的修正。"
                           % (d["mean_pp"], d["days"], 100 * d["share_days_positive"],
                              _now_adj, pr.get("gap_today_pp") or 0.0))
            else:
                say = ("%d 个交易日里两边平均只差 %+.2fpp，%s 的 %+.2fpp 落在第 %.0f 分位"
                       "——这是 %s 的一次，别把它当成年年有的收益。"
                       % (d["days"], d["mean_pp"], _now_adj, pr.get("gap_today_pp") or 0.0,
                          d["today_percentile"], _now))
            add("- %s→%s：%s" % (pr.get("leg_symbol"), pr.get("sibling_symbol"), say))
    if sg.get("skipped_legs"):
        add("- 这一节读不出价的腿：%s。**读不出不是「没有价差」**——每只腿各自的理由就写在下面那句里。"
            % ("；".join("%s（%s）" % (x.get("leg_symbol"), x.get("label") or "无同类标签")
                       if x.get("label") else "%s（无同类标签）" % x.get("leg_symbol")
                       for x in sg["skipped_legs"])))
        _lf_map = {n.get("leg_symbol"): n for n in (sg.get("label_family") or [])}
        _line_pp = (sg.get("criteria") or {}).get("label_family_gap_median_pp")
        for x in sg["skipped_legs"]:
            _n = _lf_map.get(x.get("leg_symbol")) or {}
            if _n.get("state") == "LABEL_NOT_A_BASKET" and _n.get("gap_median_pp") is not None:
                add("  - %s：盘口上写同一个指数名的有 %s 只、可换的活票 %s 只，可是两只票的价差每天要变 "
                    "%.3f pp（线 %s pp）——价说它们不是同一个篮子，所以不给它算换票的钱。"
                    % (x.get("leg_symbol"), _n.get("same_label_tickers"), _n.get("live_alternatives"),
                       _n["gap_median_pp"],
                       "%.2f" % _line_pp if isinstance(_line_pp, (int, float)) else "—"))
            elif _n.get("state") in ("NO_ALTERNATIVE", "NOT_ON_BOARD"):
                add("  - %s：盘口上没有第二只活着的票写同一个指数名（同名票数 %s），没有可换的对象。"
                    % (x.get("leg_symbol"), _n.get("same_label_tickers")))
            else:
                add("  - %s：%s" % (x.get("leg_symbol"), x.get("why") or "无读数"))
    add("")
    _lf = sg.get("label_family") or []
    if _lf:
        _lf_day = sg.get("label_family_board_session") or _sg_ds or "这一天的盘口"
        _line = ((sg.get("criteria") or {}).get("label_family_gap_median_pp"))
        add("还有一件本页先前说不出的事：这几只票的名字里都写着指数名，"
            "**同一张盘口上写同一个名字的票不止一只**，所以「有没有更便宜的同一篮子」是可测的。"
            "测法是拿两只票的价比历史看它们每天的价差抖多少：同一个指数的两只票只差溢价漂移，"
            "不同指数会天天差得多。线是每天价差变化的中位数 %s pp（用中位数不用标准差："
            "一次 5 拆 1 会在标准差里变成几十 pp 的台阶，那不是两只票的差别）。"
            % ("%.2f" % _line if isinstance(_line, (int, float)) else "—"))
        add("")
        add("| 这只票 | 名字里的指数 | 同名票数 | 可换的活票 | 价差日中位变化 | 结论 |")
        add("|---|---|---|---|---|---|")
        for _n in _lf:
            _state = {"LABEL_IS_A_BASKET": "名字对，价也认=同一篮子",
                      "LABEL_NOT_A_BASKET": "名字一样，价说不是同一篮子",
                      "NO_ALTERNATIVE": "盘上没有第二只活票",
                      "CANNOT_VERIFY": "读不出",
                      "NOT_ON_BOARD": "不在本日盘口"}.get(_n.get("state"), _n.get("state") or "")
            add("| %s | %s | %s | %s | %s | %s |" % (
                _n.get("leg_symbol"), _n.get("label") or "—", _n.get("same_label_tickers"),
                _n.get("live_alternatives"),
                "—" if _n.get("gap_median_pp") is None else "%.3f pp" % _n["gap_median_pp"],
                _state))
        add("")
        _acc = [n for n in _lf if n.get("state") == "LABEL_IS_A_BASKET"]
        _ref = [n for n in _lf if n.get("state") == "LABEL_NOT_A_BASKET"]
        if _acc:
            add("- 名字与价都认的那 %d 只，已经进了上面的价差表：它们**不是**「没有同类」，"
                "是本页以前的手写名单里没写它们。" % len(_acc))
        if _ref:
            add("- %s 是**名字骗人**那一类：盘口写同一个指数名，价却说不是同一篮子"
                "（日中位变化超过 %.2f pp），所以本页不给它算换票的钱。"
                % ("、".join(n.get("leg_symbol") for n in _ref),
                   _line if isinstance(_line, (int, float)) else 0.0))
        _sens = sg.get("label_family_sensitivity") or []
        if _sens:
            add("- 这条线挪到别处会不会翻案：%s。"
                % "；".join("线 %.2f pp 时过线的是 %s" % (
                    s.get("line_pp"), "、".join(s.get("accepted")) or "无") for s in _sens))
    add("")
    return L


LABEL_CENSUS_JSON = os.path.join(ROOT, "results", "etf_label_census.json")
HARVEST_CENSUS_JSON = os.path.join(ROOT, "results", "etf_swap_harvest_census.json")

LABEL_CLASS_WORDS = {
    "ONE_BASKET": "价格同意（同一篮子）",
    "NOT_A_BASKET": "名字一样、价说不是同一篮子",
    "MIXED": "名字覆盖不止一个篮子",
    "UNPRICED": "没有一对能定价",
}


def _labels(v):
    """A count as the page prints it: the number, or an honest dash -- never a fake zero."""
    if v is None:
        return "—"
    if isinstance(v, float) and v == int(v):
        return format(int(v), ",")
    if isinstance(v, int):
        return format(v, ",")
    return str(v)


def _caveat_cn(text):
    """The census face states its own limits in English; the page must not invent new ones.

    r1805: quoting them verbatim would put English inside a Chinese page, and paraphrasing
    freely would let the page claim a caveat the face never made. So the face's caveats keep
    their shape and are printed with their own key words, mapped one to one.
    """
    t = str(text or "")
    if "same basket" in t and "worth its price" in t:
        return ("价格只回答「这几只是不是同一个东西」，不回答「这个东西值不值这个价」——"
                "溢价只是盘口一个 session 的快照。")
    if "avoidable choice" in t:
        return "那笔钱是「本来可以不付的选择成本」，不是收益。"
    if "n_priced < n_pairs" in t or "unpriced pairs" in t:
        return "有对没定价的族，缺的那些对是「不知道」，绝不当成「同一篮子」。"
    if "0.30 pp line" in t:
        return "0.30 pp 这条线是 r1803 校出来的；改线等于换一把尺子，不能说成一次静默的修正。"
    if "residual names" in t:
        return "名字是盘口在公司前缀剥掉之后剩下的字面，不同字面的同名族（纳指ETF / 纳斯达克100ETF）仍不在本判据里。"
    # r1806: the alias face states its own limits in English for the same reason; same discipline,
    # one mapping per key word, and an unrecognised caveat stays verbatim rather than being souped.
    if "two gates, both on PRICE only" in t:
        return ("两道门都只看价：一对过了门，说的是「一年的价里剔掉事件日后看不出差别」，"
                "不是关于这两只票拿了什么的论断。")
    if "calibrated on the board's own SAME-NAME families" in t:
        return ("这条线是在盘口自己的同名族上标出来的；用到不同名字上是外推——"
                "标定块每一轮都重算重发，不引用旧数。")
    if "distribution policy is invisible here" in t:
        return ("分红政策在这里看不见：同篮但分红不同的两只票价格会漂，会被第二道门误拒——"
                "那是误拒，不是风险。")
    if "dearest-vs-cheapest premium" in t:
        return "那笔钱是族内最贵减最便宜的溢价，是「选错名字要付的价」，不是收益。"
    if "the family membership rests on a year of closes" in t:
        return "族是按一年收盘价定的，钱是某一天盘口的溢价快照；族不随一天变，钱会。"
    if "did not trade every day of the window" in t:
        return "窗口里没有每个交易日都交易的票会被剔除并计数，缺口绝不按 0 填进去。"
    return t


def harvest_census_face(path=HARVEST_CENSUS_JSON):
    """Do the wide gaps the two census faces found ever come back? Read-only, one face.

    The census faces print the *choice cost* of holding the expensive twin. This face asks the
    follow-up a reader cannot get from a gap level: among the pairs whose prices agree, how many
    have historically handed the points back inside one rebalancing grid, after paying four
    sides. An absent face is "cannot verify", never "none of them pay".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "harvest-census face absent"}
    f = _load(path) or {}
    counts = f.get("counts") or {}
    if not f.get("pairs"):
        return {"status": "unreadable", "artifact": rel,
                "detail": "face carries no pair", "session": f.get("bar")}
    return {
        "status": "ok",
        "artifact": rel,
        "session": f.get("bar"),
        "sentence": f.get("sentence"),
        "verdict": f.get("verdict"),
        "counts": counts,
        "totals": f.get("totals") or {},
        "horizon": f.get("horizon"),
        "window_days": f.get("window_days"),
        "min_cohort": f.get("min_cohort"),
        "notional_cny": f.get("notional_cny"),
        "material_gap_pp": f.get("material_gap_pp"),
        "toll_pp": f.get("toll_pp"),
        "cost_bp_per_side": f.get("cost_bp_per_side"),
        "null": f.get("null"),
        "pairs": f.get("pairs") or [],
        "caveats": f.get("caveats") or [],
    }


def harvest_census_block(hv, page_bar=None, page_day=None):
    """Page lines: of the gaps the census priced, which ones history hands back.

    Every count and every yuan is the harvest face's own number; this block counts nothing.
    """
    L = []
    add = L.append

    def _ppn(v):
        return "读不出" if v is None else ("%+.2f" % float(v))

    hv = hv or {}
    _ds = str(hv.get("session") or "")[:10] or None
    if hv.get("status") != "ok":
        add("## 这些价差，收得回来吗")
        add("")
        add("这一节读不到换票收割面（`%s`）：%s。**所以本页说不出这些价差里有多少是历史上"
            "真收得回来的**——缺面不读成「一分钱都收不回来」。"
            % (hv.get("artifact") or "results/etf_swap_harvest_census.json",
               hv.get("detail") or "无读数"))
        add("")
        return L
    c = hv.get("counts") or {}
    t = hv.get("totals") or {}
    nl = hv.get("null") or {}
    if nl and not nl.get("beats_null"):
        add("## 这些价差，收得回来吗：%s 个里数出 %s 个，但这个数没有超过尺子自己"
            "（重排路径中位 %s 个）%s"
            % (_labels(c.get("candidates")), _labels(t.get("pays_pairs")),
               _labels(nl.get("pays_median")),
               ("；%s 的盘口" % _ds) if _ds else ""))
    else:
        add("## 这些价差，收得回来吗：%s 个价差里 %s 个收得回来%s"
            % (_labels(c.get("candidates")), _labels(t.get("pays_pairs")),
               ("；%s 的盘口" % _ds) if _ds else ""))
    add("")
    add("前两节算的是「为了名字多花了多少钱」——那是**选择成本**，不是能落袋的钱。这一节问"
        "后半句：**历史上当价差也这么宽的时候，%s 个交易日后它收窄了吗，收窄的部分够不够付"
        "四次手续费（%.2f pp）**。口径：窗 %s 个交易日、持有 %s 个交易日（一个调仓网格）、"
        "一手 %s 元的名义额；拆分这类单日台阶先剔掉，否则一次 5 拆 1 会被读成 160 pp 的「收窄」。"
        % (_labels(hv.get("horizon")), float(hv.get("toll_pp") or 0.0),
           _labels(hv.get("window_days")), _labels(hv.get("horizon")),
           _labels(int(hv.get("notional_cny") or 0))))
    add("")
    add("| 盘口（%s） | 读数 |" % (_ds or "日期未声明"))
    add("|---|---|")
    add("| 候选对（两普查面去重） | %s |" % _labels(c.get("candidates")))
    add("| 今天这么宽的历史样本够厚 | %s |" % _labels(c.get("measured")))
    add("| 收得回来 / 收不回来 | **%s** / %s |"
        % (_labels(c.get("pays")), _labels(c.get("does_not_pay"))))
    add("| 今天这么宽的历史不足 %s 次 | %s |"
        % (_labels(hv.get("min_cohort")), _labels(c.get("cohort_too_small"))))
    add("")
    _net = t.get("net_after_toll_cny")
    if _net is not None:
        add("**按一手 %s 元算，这些收得回来的对每一对能捡 ￥%s；过了 %.2f pp 物质线的 %s 对、"
            "￥%s。**注意这些对彼此是**替代关系不是组合**——一笔钱只能做其中一个选择，"
            "所以这串数字是清单不是收益。"
            % (_labels(int(hv.get("notional_cny") or 0)), format(float(_net), ",.0f"),
               float(hv.get("material_gap_pp") or 0.0), _labels(t.get("material_pairs")),
               format(float(t.get("material_cny") or 0.0), ",.0f")))
        add("")
    if nl:
        add("**这个「收得回来」的数经不经得起一条尺子的检查**：同一条判据放到把同一批日子里"
            "每天的涨跌打乱顺序重排出来的路径上跑 %s 次（增量、波动、漂移都一样，只拿掉「宽档"
            "哪一天出现」），中位数出 **%s** 对（最小 %s、最大 %s），p=**%.2f**。"
            % (_labels(nl.get("k")), _labels(nl.get("pays_median")),
               _labels(nl.get("pays_min")), _labels(nl.get("pays_max")),
               float(nl.get("p_value") or 0.0)))
        add("")
        if nl.get("beats_null"):
            add("- 盘口数**超过**重排路径，所以「宽档之后价差收窄」不是尺子自己缩出来的。")
        else:
            add("- 盘口数**没有超过**重排路径：把日子打乱、时序信息全拿掉之后，同一条尺子"
                "自己就能数出一大堆「收得回来」。**所以这一节前面的那一串对数与金额不能当成"
                "「这批票历史上有多少真收窄」来读**——它测的是尺子的构造（在「今天这么宽」"
                "上取样本，然后等一格看宽度，宽度本来就会往中位退）。钱是真的按一手算的，"
                "但「历史给不给回来」这一句，本面默认不成立。")
        add("")
        add("- 这条检验只查判据（收窄能否付过四边成本），没查「换过去之后下一格会不会被别的"
            "票挤掉」——后者是这本书自己的事。")
        add("")
    pays = [r for r in (hv.get("pairs") or []) if r.get("verdict") == "PAYS"]
    pays.sort(key=lambda r: -(r.get("net_after_toll_cny") or 0.0))
    if pays:
        add("| A | B | 同名 | 今日价差 pp | 今日宽度 pp | 历史样本 | 收窄 pp | 净额 元 |")
        add("|---|---|---|---|---|---|---|---|")
        for r in pays[:6]:
            add("| %s | %s | %s | %s | %s | %s | %s | %s |"
                % (r.get("a"), r.get("b"), "是" if r.get("same_name") else "否",
                   _ppn(r.get("gap_today_pp")), _ppn(r.get("width_today_pp")),
                   _labels((r.get("cohort") or {}).get("n")),
                   _ppn(r.get("harvest_pp")), _labels(r.get("net_after_toll_cny"))))
        add("")
        if len(pays) > 6:
            add("- 其余 %s 对的名单见 `results/etf_swap_harvest_census.md`。"
                % _labels(len(pays) - 6))
            add("")
    add("- **样本不足的对不判负**：今天这么宽的历史不足 %s 次的有 %s 对，单列在面里，"
        "没有写成「收不回来」。" % (_labels(hv.get("min_cohort")),
                                _labels(c.get("cohort_too_small"))))
    add("- **没有溢价锚时不认方向**：这一面量的是「相对这只票自己窗内中位的宽度」，"
        "所以它不会告诉你两只是哪只贵——那是上一节溢价表的事。")
    add("")
    return L


def label_census_face(path=LABEL_CENSUS_JSON):
    """The whole board's answer to "is one name one thing" (r1805).

    r1803 taught this page a ruler -- two tickers writing the same index name are the same
    basket when their daily premium gap moves less than 0.30 pp in the median -- and this page
    could only apply it to its own five legs. The reader's question is wider: of the ~1,600
    tickers on the board, which ones may I treat as the same thing and swap between, and
    which labels are lying. That question is answered by `scripts/etf_label_census.py` and
    published as a face; this function only reads it.

    Read-only, and an absent face is "cannot verify" -- never "no label on the board lies".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel,
                "detail": "label-census face absent"}
    f = _load(path) or {}
    fams = f.get("families") or []
    if not fams:
        # A face that carries a session but no family is a day with nothing to say; it is not
        # the same thing as a face that was never built, and the block below says which.
        return {"status": "unreadable", "artifact": rel,
                "detail": "face carries no family", "session": f.get("session")}
    partial = []
    for x in fams:
        n_priced = x.get("n_priced")
        n_pairs = x.get("n_pairs")
        if isinstance(n_priced, int) and isinstance(n_pairs, int) and n_priced < n_pairs:
            partial.append({"label": x.get("label"), "n_live": x.get("n_live"),
                            "n_priced": n_priced, "n_pairs": n_pairs,
                            "class": x.get("class")})
    return {
        "status": "ok",
        "artifact": rel,
        "session": f.get("session"),
        "sentence": f.get("sentence"),
        "board": f.get("board") or {},
        "class_counts": f.get("label_class_counts") or {},
        "money": f.get("money") or {},
        "groups": f.get("groups") or [],
        "lying": f.get("lying_labels") or [],
        "partial": partial,
        "chains": f.get("chains") or [],
        "criteria": f.get("criteria") or {},
        "caveats": f.get("caveats") or [],
    }


CAPEDGE_JSON = os.path.join(ROOT, "results", "etf_book_capacity_edge.json")


CAPT_JSON = os.path.join(ROOT, "results", "etf_book_capacity_ticket.json")

WIDTHFIT_JSON = os.path.join(ROOT, "results", "etf_book_width_fit.json")


def width_fit_face(path=WIDTHFIT_JSON):
    """The lever the two capacity blocks above never price: buy MORE names.

    `capacity_edge` re-measures the same five names and says what fits; `capacity_ticket`
    asks whether a twelve-name ticket places at the capitals that allows. Neither answers
    "would six names carry the 1,000,000 the gate refuses", so the reader is left with
    "shrink it" and no second road. Read-only, one face; absent is "cannot verify".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "width fit face absent"}
    f = _load(path) or {}
    s = f.get("summary") or {}
    if not s.get("verdict") or not f.get("rows"):
        return {"status": "unreadable", "artifact": rel, "detail": "face carries no verdict",
                "evidence_cutoff": f.get("evidence_cutoff")}
    return {"status": "ok", "artifact": rel, "verdict": s.get("verdict"),
            "min_width": s.get("min_width"), "rows": f.get("rows") or [],
            "sentence": f.get("sentence"), "evidence_cutoff": f.get("evidence_cutoff"),
            "line_pct": f.get("line_pct"), "caveats": f.get("caveats") or [],
            # r1326: the table ranks the bar the TICKET decided on, so the page must print
            # which bar that is and prove it is the ticket's book (width 5 == its live row).
            # The gate's own reading is carried separately: it ranks its own five names,
            # which on 2026-11-17 shared ONE name with the held book.
            "decision_bar": f.get("decision_bar") or f.get("evidence_cutoff"),
            "panel_last_bar": f.get("panel_last_bar"),
            "bar_source": f.get("bar_source"),
            # r2386: carry the producer's own pricing declaration through to the page, so the
            # section audit can tell "priced on a fixed input" from "a writer that stopped".
            "pricing": f.get("pricing") or {},
            "ticket_agreement": f.get("ticket_agreement") or {},
            "gate_vs_ticket": f.get("gate_vs_ticket") or {},
            "gate_reads": f.get("gate_reads") or {},
            "gate_live_picks": f.get("gate_live_picks") or []}


WIDTHRET_JSON = os.path.join(ROOT, "results", "etf_book_width_return.json")


WIDTHNB_JSON = os.path.join(ROOT, "results", "etf_book_width_neighbors.json")


def width_neighbors_face(path=WIDTHNB_JSON):
    """Does the sixth name survive a different rebalance clock, or is it the calendar talking?

    The return face finds width 6 the best of 5/6/7/8 at 20 days -- a local optimum, which is
    exactly the shape a coincidence takes. This reads the pairwise survival test that moves
    the clock. Absent is "cannot verify", never "stable".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "neighbor face absent"}
    f = _load(path) or {}
    j = f.get("judgement") or {}
    if not j.get("verdict"):
        return {"status": "unreadable", "artifact": rel, "detail": "face carries no verdict"}
    return {"status": "ok", "artifact": rel, "verdict": j.get("verdict"),
            "clocks": [c for c in (j.get("clocks") or []) if c.get("readable")],
            "min_delta_pp": j.get("min_delta_pp"), "max_delta_pp": j.get("max_delta_pp"),
            "wins": j.get("wins") or [], "losses": j.get("losses") or [],
            "sentence": f.get("sentence"), "evidence_cutoff": f.get("evidence_cutoff"),
            # r1321: the 20-day clock used to be quoted from the upstream face, so "three
            # clocks" was really two measurements plus a quotation. The face now re-derives
            # it and prints whether it landed; the page carries that number so a reader can
            # see the survival verdict rests on three measured cells.
            "reproduction": f.get("reproduction") or {}}


def width_return_face(path=WIDTHRET_JSON):
    """The second half of the width question: what the sixth name costs in return.

    `width_fit` answers "does 1,000,000 fit at each width" and says outright that it does not
    price a wider book's return. Read on its own, that block tells a reader to buy six names
    and hides the bill. Read-only; absent is "cannot verify", never "free".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "width return face absent"}
    f = _load(path) or {}
    d = f.get("decision") or {}
    if not d.get("verdict"):
        return {"status": "unreadable", "artifact": rel, "detail": "face carries no verdict",
                "evidence_cutoff": f.get("evidence_cutoff")}
    return {"status": "ok", "artifact": rel, "verdict": d.get("verdict"),
            "gap_pp": d.get("gap_pp"), "shrink": f.get("shrink") or {},
            "widen": f.get("widen") or {}, "rows": f.get("rows") or [],
            "sentence": f.get("sentence"), "evidence_cutoff": f.get("evidence_cutoff"),
            "caliber": f.get("caliber") or {},
            # r1320: the width answer is a local optimum (7 and 8 both worse), so it is only
            # usable if the pair survives a different rebalance clock -- read here, printed
            # in the block below, absent means "cannot verify", never "stable".
            "neighbors": width_neighbors_face()}


CLOSEDAXES_JSON = os.path.join(ROOT, "results", "etf_book_closed_axes.json")


def closed_axes_face(path=CLOSEDAXES_JSON):
    """Every axis this desk owns has been asked the same question, and none of them answered.

    The width blocks below say six names fit and what the sixth costs; the de-correlation and
    tilt faces each end with "still not 5pp" in a research file. A reader who meets them one
    at a time will always believe the NEXT axis is the one that does it. This face is the
    producer that asks all of them at once and prints what the ruler itself says it would
    take. Read-only -- the page quotes its sentence and its rows, never re-prices an axis.
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "closed-axes face absent"}
    f = _load(path) or {}
    if not f.get("verdict") or not f.get("axes"):
        return {"status": "unreadable", "artifact": rel, "detail": "face carries no verdict",
                "evidence_cutoff": f.get("evidence_cutoff")}
    return {"status": "ok", "artifact": rel, "verdict": f.get("verdict"),
            "sentence": f.get("sentence"), "axes": f.get("axes") or [],
            "target_pp": f.get("target_pp"), "n_readable": f.get("n_readable"),
            "n_priced": f.get("n_priced"), "generated": f.get("generated"),
            "evidence_cutoff": f.get("evidence_cutoff")}


def closed_axes_block(ca):
    """One sentence, then the per-axis table with each face's own cutoff."""
    L = []
    add = L.append
    ca = ca or {}
    _bar = str(ca.get("evidence_cutoff") or "")[:10]
    head = ("## 选股腿的 7pp 能测到 5pp 吗（%s 的读数）" % _bar if _bar
            else "## 选股腿的 7pp 能测到 5pp 吗")
    if ca.get("status") != "ok":
        add("")
        add(head)
        add("")
        add("这一节读不到「每条轴都推到头」那张面（`%s`）：%s。"
            "**缺面不读成「轴都关掉了」**。"
            % (ca.get("artifact") or "results/etf_book_closed_axes.json",
               ca.get("detail") or "无读数"))
        add("")
        return L
    words = {"NO_AXIS_REACHES_THE_FLOOR": "每条轴都推到头了，地板仍在 5pp 之上",
             "AN_AXIS_REACHES_THE_FLOOR": "有一条轴的地板到线了 —— 下一步是买它",
             "CANNOT_VERIFY_ALL_AXES": "**这一窗读不全，不能把「没读」读成「关掉了」**"}
    add("")
    add(head)
    add("")
    add("**%s**" % (ca.get("sentence") or ""))
    add("")
    add("- 判词：**%s**（`%s`；%s/%s 条轴有读数）。目标 %.1fpp。"
        % (words.get(ca.get("verdict"), ca.get("verdict") or "读不出"),
           ca.get("verdict") or "—",
           ca.get("n_readable"), len(ca.get("axes") or []),
           float(ca.get("target_pp") or 0.0)))
    add("")
    add("| 轴 | 基线 | 最窄 | 挪动 | 代价 | 出处（cutoff） |")
    add("|---|---|---|---|---|---|")
    for a in ca.get("axes") or []:
        if not a.get("readable"):
            add("| %s | — | 读不到 | — | — | `%s`（%s） |"
                % (a.get("axis"), a.get("artifact"), a.get("cutoff") or "—"))
            continue
        add("| %s | %s | %s | %s | %s | `%s`（%s） |" % (
            a.get("label") or a.get("axis"),
            ("%.2fpp" % a["base_pp"]) if a.get("base_pp") is not None else "—",
            ("%.2fpp" % a["best_pp"]) if a.get("best_pp") is not None else "无单一地板",
            ("%+.2fpp" % a["move_pp"]) if a.get("move_pp") is not None else "—",
            ("%s %+.2fpp" % (a.get("cost_label"), a["annual_cost_pp"]))
            if a.get("annual_cost_pp") is not None else "—",
            a.get("artifact"), a.get("cutoff") or "—"))
    add("")
    add("- 出处那一列是本页的保证：每个数来自测它的那张面，本面只搬不重算；"
        "名册那一条没有单一地板读数，硬塞一个 pp 会替它发明量尺。")
    if ca.get("generated"):
        add("- 产出面自印：`%s` 生成 %s（cutoff %s）。"
            % (ca.get("artifact"), ca.get("generated"), ca.get("evidence_cutoff") or "—"))
    add("")
    return L


def width_return_block(wr):
    """Three lines: the two roads, their annual cost, and which is cheaper."""
    L = []
    add = L.append
    wr = wr or {}
    if wr.get("status") != "ok":
        add("")
        add("> 加名字要花多少钱，这一窗读不到（`%s`）：%s。"
            "**缺面不读成「加名字不要钱」**。"
            % (wr.get("artifact") or "results/etf_book_width_return.json",
               wr.get("detail") or "无读数"))
        add("")
        return L
    shr, wid = wr.get("shrink") or {}, wr.get("widen") or {}
    _bar = str(wr.get("evidence_cutoff") or "")[:10]
    add("")
    add("## 加这个名字要花多少钱（%s 的读数）" % _bar if _bar
        else "## 加这个名字要花多少钱")
    add("")
    add("**%s**" % (wr.get("sentence") or ""))
    add("")
    add("- 缩仓放弃 %.4f pp/年；加宽到 %s 名放弃 %.4f pp/年（口径：%s）。"
        % (shr.get("cagr_cost_pp") or 0.0,
           wid.get("to_n") or "—",
           wid.get("cagr_cost_pp") or 0.0,
           (wr.get("caliber") or {}).get("universe") or "同容量面"))
    add("")
    # r1319: a local optimum is the shape a coincidence takes, so the clock is moved and
    # the pair is asked again -- printed here, not in a footnote, because it decides whether
    # the block above may be acted on.
    nb = wr.get("neighbors") or {}
    if nb.get("status") == "ok":
        clocks = "、".join("%d 日 %+.2f pp" % (c["rebal"], c["delta_pp"])
                           for c in nb.get("clocks") or [])
        words = {"SIX_NAMES_SURVIVES_EVERY_CLOCK": "三个周期都赢 —— 是宽度效应，不是 20 日调仓的巧合",
                 "SIX_NAMES_IS_A_CLOCK_ARTIFACT": "只在部分周期赢 —— **是调仓钟给的，不是宽度给的**",
                 "SIX_NAMES_WINS_NOWHERE": "哪个周期都不赢 —— 上格的正号本身要重审",
                 "CLOCKS_DISAGREE_ON_THE_SAME_CELL": "**三个周期的共同那格没复现，这一页不印「稳」**",
                 "ONE_CLOCK_IS_NOT_A_SURVIVAL_TEST": "**只有一个钟的读数，一个钟不能「扛过」任何东西**"}
        add("- 换调仓钟再问一次（5 名→6 名的年化差）：%s。**%s**。"
            % (clocks or "—",
               words.get(nb.get("verdict"), nb.get("verdict") or "读不出")))
        _rp = nb.get("reproduction") or {}
        if _rp.get("readable") and _rp.get("ok"):
            add("- 20 日那格不是抄上游面：本面重跑复现到 %.1e（容差 %.0e，5 名 %.4f / 6 名 %.4f）"
                " —— 三个周期是同一格的三个读数。"
                % (_rp.get("max_abs_diff") or 0.0, _rp.get("tol") or 0.0,
                   (_rp.get("rows") or {}).get("5", {}).get("measured_cagr") or 0.0,
                   (_rp.get("rows") or {}).get("6", {}).get("measured_cagr") or 0.0))
        elif _rp.get("readable"):
            add("- **20 日那格本面重跑对不上上游面（差 %.1e > %.0e）**：三个周期的共同格不成立，"
                "上面那张「都赢」的判读不能用，先把两张面拉到同一格。"
                % (_rp.get("max_abs_diff") or 0.0, _rp.get("tol") or 0.0))
        else:
            add("- 20 日那格这次没能本面复算（%s）：**未复现不等于复现**。"
                % (_rp.get("why") or "无读数"))
        add("")
    elif nb.get("status"):
        add("- 换调仓钟再问一次的读数这一窗缺（`%s`）：%s。**缺面不读成「稳」**。"
            % (nb.get("artifact") or "results/etf_book_width_neighbors.json",
               nb.get("detail") or "无读数"))
        add("")
    return L


def width_fit_block(wf):
    """Page lines: per-width impact for the same ticket, and the smallest width that fits."""
    L = []
    add = L.append
    wf = wf or {}
    rowfix = next((r for r in (wf.get("rows") or []) if r.get("n") == 5), None)
    _bar = str(wf.get("evidence_cutoff") or "")[:10]
    head = ("## 加一个名字够不够（同一笔单子、宽度 5 名往上；%s 的读数）" % _bar
            if _bar else "## 加一个名字够不够（同一笔单子、宽度 5 名往上）")
    if wf.get("status") != "ok":
        add(head)
        add("")
        add("这一节读不到宽度容量面（`%s`）：%s。**缺面不读成「加名字就够了」**。"
            % (wf.get("artifact") or "results/etf_book_width_fit.json",
               wf.get("detail") or "无读数"))
        add("")
        return L
    words = {"MIN_WIDTH_THAT_FITS": "有宽度能装下",
             "NO_WIDTH_FITS": "加名字也装不下",
             "UNMEASURABLE": "读不到最弱席位"}
    add(head)
    add("")
    add("**%s**" % (wf.get("sentence") or ""))
    add("")
    add("- 判词：**%s**（最小可行宽度 %s 名）。闸线 %.2f%% ADV。"
        % (words.get(wf.get("verdict"), wf.get("verdict") or "读不出"),
           wf.get("min_width") if wf.get("min_width") is not None else "—",
           float(wf.get("line_pct") or 0.0)))
    add("")
    add("| 宽度 | 每名金额 | 最弱席位 | 单日冲击 | 过 1% 线 | 该宽度当天容量上限 |")
    add("|---|---|---|---|---|---|")
    for r in wf.get("rows") or []:
        _imp = r.get("impact_pct_of_adv")
        _cap = r.get("capital_at_line_cny")
        # the width column is written "宽度 N 名" on purpose: a bare "| 5 名" prefix is what
        # the window-label leg uses to find ITS row, and a second table starting that way
        # made that leg read this table (r1317 -- a prefix that broad belongs to one face).
        add("| 宽度 %d 名 | %s | %s | %s | %s | %s |"
            % (int(r.get("n") or 0),
               "—" if r.get("per_name_cny") is None else "{:,.0f}".format(r["per_name_cny"]),
               r.get("adv_weakest_sym") or "—",
               "—" if _imp is None else "%.4f%%" % _imp,
               "过" if r.get("fits") is True else ("不过" if r.get("fits") is False else "读不到"),
               "—" if _cap is None else "{:,.0f} 元".format(_cap)))
    add("")
    for c in (wf.get("caveats") or [])[:3]:
        add("- 限制：%s。" % c.rstrip("."))
    if rowfix is not None and rowfix.get("fits") is False:
        add("- 这一行不是「这本书不行」，是「这张 %d 名的票在这一天的成交额上多吃了一点价」——"
            "上面的表里同一笔钱换一个宽度就落在闸线内。" % int(rowfix.get("n") or 5))
    # r1326: which bar this table ranks, and whether it is the ticket's own book. Before
    # this, the table ranked the panel's last bar while the ticket ranked its decision bar:
    # on 2026-11-17 the two books shared ONE name out of five, so "six names passes" was
    # priced on a book nobody held.
    _dec = str(wf.get("decision_bar") or "")[:10]
    _pl = str(wf.get("panel_last_bar") or "")[:10]
    _src = wf.get("bar_source") or ""
    if _dec:
        add("- 这张表的排名日和成交额窗口都截到 **%s**（来源：%s），面板已跑到 %s；"
            "两根 bar 的数不互换。"
            % (_dec,
               "票面自己的决策日" if _src == "ticket_decision_bar" else "面板最后一根 bar（无票面对）",
               _pl or "—"))
    _ag = wf.get("ticket_agreement") or {}
    if _ag.get("status"):
        add("- 与票面同书校验：**%s**。%s"
            % (_ag.get("status"), _ag.get("sentence") or ""))
    _gv = wf.get("gate_vs_ticket") or {}
    _gr = wf.get("gate_reads") or {}
    if _gv.get("gate_picks"):
        add("- 准入闸的容量读数（%.4f%% ADV）算在它自己的排名上（%s），与本书共同名字 **%d/%d** —— "
            "它回答「这批候选装不装得下」，本表回答「我们手上这本书装不装得下」，两个数不得相加。"
            % (float(_gr.get("impact_pct_of_adv") or 0.0),
               "、".join(_gv.get("gate_picks") or []),
               int(_gv.get("shared_n") or 0), len(_gv.get("ticket_picks") or [])))
    # r1327: two numbers answer two questions -- but "would the gate refuse THIS book too?"
    # is a verdict comparison, and it is the question a reader sizes an order on.
    _sr = _gv.get("same_rule_on_this_book") or {}
    if _sr.get("status"):
        add("- 同一条规矩换读本书：**%s** — %s"
            % (_sr.get("status"), _sr.get("sentence") or ""))
    add("")
    return L


def capacity_ticket_face(path=CAPT_JSON):
    """The gate priced three capitals. Does the same twelve-name ticket still place at them?

    Read-only, one face. A missing face is "cannot verify", never "it places".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel,
                "detail": "capacity ticket face absent"}
    f = _load(path) or {}
    if not f.get("verdict"):
        return {"status": "unreadable", "artifact": rel, "detail": "face carries no verdict",
                "evidence_cutoff": f.get("evidence_cutoff")}
    return {"status": "ok", "artifact": rel, "verdict": f.get("verdict"),
            "sentence": f.get("sentence"), "rungs": f.get("rungs") or [],
            "one_lot_floor_cny": f.get("one_lot_floor_cny"),
            "shortfall_to_typical_cny": f.get("shortfall_to_typical_cny"),
            "evidence_cutoff": f.get("evidence_cutoff"),
            "ticket_file": f.get("ticket_file")}


def capacity_ticket_block(ct):
    """Page lines: can the book be placed at the capital the gate allows, on a typical day.

    Every number is the face's own; this block re-derives nothing.
    """
    L = []
    add = L.append
    ct = ct or {}
    head = "## 闸允许的资本上，这十二名还下得进去吗"
    if ct.get("status") != "ok":
        add(head)
        add("")
        add("这一节读不到容量票面（`%s`）：%s。**缺面不读成「下得进去」。**"
            % (ct.get("artifact") or "results/etf_book_capacity_ticket.json",
               ct.get("detail") or "无读数"))
        add("")
        return L
    add(head)
    add("")
    add("**%s**" % (ct.get("sentence") or ""))
    add("")
    add("- 判词：**%s**；计价截止 %s；票面 `%s`。"
        % (ct.get("verdict"), str(ct.get("evidence_cutoff") or "")[:10] or "未标",
           ct.get("ticket_file") or "未标"))
    names = {"best": "60 天最好的一天", "typical": "平常的一天", "worst": "60 天最差的一天"}
    for r in ct.get("rungs") or []:
        cap = r.get("capital_cny")
        add("- %s：资本 %s 元 → %s%s。"
            % (names.get(r.get("tag"), r.get("tag")),
               "读不出" if cap is None else "{:,.0f}".format(float(cap)),
               r.get("verdict") or "读不出",
               ("，填不满 " + "、".join(r.get("unfilled") or [])) if r.get("n_unfilled") else ""))
    if ct.get("one_lot_floor_cny") is not None:
        add("- 每一名至少一手所需的资本：**%s 元**。"
            % "{:,.0f}".format(float(ct["one_lot_floor_cny"])))
    add("")
    return L


def capacity_edge_face(path=CAPEDGE_JSON):
    """K1 prints DENY. How far from its own line is that, and does it move with the calendar?

    Read-only, one face. An absent face is "cannot verify", never "there is room".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "capacity edge face absent"}
    f = _load(path) or {}
    s = f.get("summary") or {}
    if s.get("reading_today_pct") is None:
        return {"status": "unreadable", "artifact": rel,
                "detail": "face carries no reading", "session": f.get("session")}
    return {"status": "ok", "artifact": rel,
            "session": f.get("session"), "evidence_cutoff": f.get("evidence_cutoff"),
            "sentence": f.get("sentence"), "summary": s,
            "criteria": f.get("criteria") or {}, "caveats": f.get("caveats") or []}


def capacity_edge_block(ce, page_bar=None, page_day=None):
    """Page lines: the veto's margin in CNY, and the same trade re-measured against 60 days.

    Every number is the face's own; this block counts nothing.
    """
    L = []
    add = L.append

    def _cny(v):
        return "读不出" if v is None else "{:,.0f}".format(float(v))

    def _pct(v):
        return "读不出" if v is None else "%.4f%%" % float(v)

    ce = ce or {}
    # r1314: the heading names the day this section's numbers belong to, so every "今天"
    # printed below it has a visible source. Left un-dated, 28 table/prose lines were
    # counted as undatable by live_book_day_words even though the page knew the day.
    _ce_bar = (str(ce.get("session") or ce.get("evidence_cutoff") or "")[:10]
               or str(page_bar or "")[:10] or None)
    head = ("## 这条容量闸离翻转有多远（1%% ADV 那一行；%s 的读数）" % _ce_bar
            if _ce_bar else "## 这条容量闸离翻转有多远（1% ADV 那一行）")
    if ce.get("status") != "ok":
        add(head)
        add("")
        add("这一节读不到容量边缘面（`%s`）：%s。**所以本页只说了 DENY，说不出这个 DENY 离闸线"
            "还有多远**——缺面不读成「还有空间」。"
            % (ce.get("artifact") or "results/etf_book_capacity_edge.json",
               ce.get("detail") or "无读数"))
        add("")
        return L
    s = ce.get("summary") or {}
    words = {"BELOW_LINE_EVERY_SESSION": "整段窗里没有一天过线",
             "ABOVE_LINE_EVERY_SESSION": "整段窗里每天都过线",
             "COIN_FLIP_AT_THE_LINE": "过与不过翻在日历上",
             "BELOW_LINE_MOST_SESSIONS": "多数日子不过线",
             "ABOVE_LINE_MOST_SESSIONS": "多数日子过线",
             "NO_MEASURABLE_SESSION": "一个可量的日子都没有"}
    add(head)
    add("")
    add("**%s**" % (ce.get("sentence") or ""))
    add("")
    add("- 判词：**%s**。计价截止 %s（盘口 %s）。"
        % (words.get(s.get("verdict"), s.get("verdict") or "读不出"),
           str(ce.get("evidence_cutoff") or "")[:10] or "未标",
           str(ce.get("session") or "")[:10] or "未标"))
    add("- 闸线 %.2f%% ADV；今天的读数 **%s**（最弱席位 %s）。"
        % (float(s.get("line_pct") or 0.0), _pct(s.get("reading_today_pct")),
           s.get("binding_today") or "读不出"))
    add("- 把这把尺子倒过来读：**能过的资本上限 %s 元**，与 %s 元这个整数差 %s 元。"
        % (_cny(s.get("capital_where_at_line_today_cny")), _cny(s.get("lens_cny")),
           _cny(s.get("gap_to_lens_cny"))))
    add("- 同一笔单子按最近 %d 个交易日各自的成交额重量一遍：**%d 天过线 / %d 天不过线**；"
        "窗内读数从 %s 到 %s，资本上限最低 %s 元、中位 %s 元、最高 %s 元。"
        % (int(s.get("n_measurable") or 0), int(s.get("n_passes") or 0),
           int(s.get("n_measurable") or 0) - int(s.get("n_passes") or 0),
           _pct(s.get("reading_best_pct")), _pct(s.get("reading_worst_pct")),
           _cny(s.get("capital_min_cny")), _cny(s.get("capital_median_cny")),
           _cny(s.get("capital_max_cny"))))
    if s.get("n_distinct_readings"):
        add("- 这把尺子在窗内只落在 **%d 个不同的值**上（它是「20 日成交额中位」的「20 日中位」，"
            "本来就是阶梯状的）——所以它能分辨的最小差别比这条闸的余量窄多少，要看这张表。"
            % int(s["n_distinct_readings"]))
    for c in (ce.get("caveats") or [])[:3]:
        add("- 限制：%s。" % c.rstrip("."))
    add("")
    return L


STABILITY_JSON = os.path.join(ROOT, "results", "etf_alias_stability.json")


def alias_stability_face(path=STABILITY_JSON):
    """The "same basket" verdict is a reading of ONE year. Was it the same answer a year earlier?

    Read-only, one face. An absent face is "cannot verify", never "the verdicts are stable".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "stability face absent"}
    f = _load(path) or {}
    stab = f.get("stability") or {}
    if not stab.get("per_window"):
        return {"status": "unreadable", "artifact": rel,
                "detail": "face carries no prior window", "session": f.get("session")}
    return {
        "status": "ok",
        "artifact": rel,
        "session": f.get("session"),
        "evidence_cutoff": f.get("evidence_cutoff"),
        "sentence": f.get("sentence"),
        "verdict": stab.get("verdict"),
        "stability": stab,
        "families": f.get("families") or {},
        "crosscheck": f.get("crosscheck") or {},
        "caveats": f.get("caveats") or [],
    }


def alias_stability_block(st, page_bar=None, page_day=None):
    """Page lines: today's "same basket" list, re-asked on the years before it.

    Every count is the stability face's own number; this block counts nothing.
    """
    L = []
    add = L.append

    def _cny(v):
        return "读不出" if v is None else "{:,.0f}".format(float(v))

    st = st or {}
    if st.get("status") != "ok":
        add("## 这些「同一篮子」的判词，换个年份还成立吗")
        add("")
        add("这一节读不到稳定性面（`%s`）：%s。**所以本页说不出这些同篮判词是不是只在这一年"
            "成立**——缺面不读成「都成立」。"
            % (st.get("artifact") or "results/etf_alias_stability.json",
               st.get("detail") or "无读数"))
        add("")
        return L
    s = st.get("stability") or {}
    fam = st.get("families") or {}
    words = {"STABLE": "换年份仍成立", "PARTIAL": "只有一部分成立",
             "WINDOW_LUCK": "只在这一年成立", "NO_PRIOR_HISTORY": "没有历史窗可问"}
    bar = str(st.get("evidence_cutoff") or st.get("session") or "")[:10]
    add("## 这些「同一篮子」的判词，换个年份还成立吗%s"
        % (("；%s 的盘口" % bar) if bar else ""))
    add("")
    add("**%s**" % (st.get("sentence") or ""))
    add("")
    add("- 判词：**%s**。计价截止 %s（盘口 %s）。"
        % (words.get(s.get("verdict"), s.get("verdict") or "读不出"), bar or "未标",
           str(st.get("session") or "未标")[:10]))
    pw = s.get("per_window") or []
    if pw:
        add("- 每个历史年度窗单独看，留下的比例：%s。"
            % "、".join("%s %.1f%%" % (r.get("label"), 100.0 * (r.get("share") or 0.0))
                       for r in pw))
    add("- 今天判同篮 %s 对；能在更早的窗里再问一遍的 %s 对，其中 **%s 对每个窗都过**（%s）。"
        % (_n(s.get("n_pairs")), _n(s.get("n_measurable_before")),
           _n(s.get("n_held_every_window")),
           "读不出" if s.get("hold_rate") is None else "%.1f%%" % (100.0 * s["hold_rate"])))
    gate = s.get("refused_by_gate") or {}
    add("- 被某一窗拒过 %s 对（日级 %s 对 / 年级 %s 对）；另有 **%s 对历史不够**，"
        "是「没法问」不是「过了」。"
        % (_n(s.get("n_refused_somewhere")), _n(gate.get("DAYS_APART")),
           _n(gate.get("WALKS_APART")), _n(s.get("n_not_measurable"))))
    bt = s.get("by_trials") or {}
    if bt:
        add("- 考试次数不一样：%s。" % "、".join(
            "%s 个历史窗可数的 %s 对里过 %s 对" % (k, _n(v.get("pairs")),
                                             _n(v.get("held_every_window")))
            for k, v in sorted(bt.items(), key=lambda kv: int(kv[0]))))
        if s.get("held_if_windows_were_independent") is not None:
            add("- 如果每一年都是一次独立的抽签（每窗通过率 %.1f%%），这些对里应该活下来 %.1f 对，"
                "实测 %s 对——所以问题不在「某几对不稳」，在这道年级线本身落在刀口上。"
                % (100.0 * (s.get("pooled_per_window_rate") or 0.0),
                   float(s["held_if_windows_were_independent"]),
                   _n(s.get("n_held_every_window"))))
    if fam.get("n_over_material_line"):
        add("- 过 0.50pp 物质线的 %s 组，合计 %s 元的选择成本；其中每一对都过所有窗的只有 %s 元。"
            % (_n(fam.get("n_over_material_line")), _cny(fam.get("total_cost_cny")),
               _cny(fam.get("cost_where_every_pair_held_cny"))))
    cc = st.get("crosscheck") or {}
    if cc.get("note"):
        add("- 与在印普查面的口径：%s。" % cc["note"])
    add("- 读法：**不要把「同一篮子」当成永久属性**——清单里每一对都要看它自己的历史窗；"
        "一年级的判词只保证那一年。")
    add("")
    return L


def _n(v):
    return "—" if v is None else "{:,}".format(int(v))


def label_census_block(lc, page_bar=None, page_day=None):
    """Page lines: which names on the whole board are one thing, and what the confusion costs.

    Every number here is the census face's own reading; this block counts nothing itself. The
    one judgement it adds is the session check: the census is built on the board's session, so
    on a page rebuilt later the reader is told which day the label census belongs to (r1667's
    family of "today" defects, applied at the block's first line rather than after the fact).
    """
    L = []
    add = L.append
    lc = lc or {}
    _ds = str(lc.get("session") or "")[:10] or None
    _now = day_word(page_day, _ds)
    if lc.get("status") != "ok":
        add("## 整个盘口的名字账")
        add("")
        add("这一节读不到盘口名字账（`%s`）：%s。%s**所以本页说不出盘口上还有几个名字在骗人，"
            "也说不出换票最贵的那一组差多少钱**——缺面不读成「一个都没有」。"
            % (lc.get("artifact") or "results/etf_label_census.json",
               lc.get("detail") or "无读数",
               ("这一面是拿 **%s** 的盘口建的（日期在，缺的是族表），" % lc.get("session"))
               if lc.get("session") else ""))
        add("")
        return L
    b = lc.get("board") or {}
    cc = lc.get("class_counts") or {}
    mo = lc.get("money") or {}
    crit = lc.get("criteria") or {}
    _n_rows = b.get("n_rows")
    _n_labels = b.get("n_labels")
    _n_multi = b.get("n_labels_multi")
    _n_pairs = b.get("n_pairs")
    _n_priced = b.get("n_pairs_priced")
    add("## 整个盘口的名字账：%s 个名字里有 %s 个写在两只以上的票上"
        % (_labels(_n_labels), _labels(_n_multi)))
    add("")
    add("上一节那把尺子（同名两只票到底是不是同一个篮子，看每日价差变化的中位数）只在本页"
        "五只腿上校过。同一个问题盘口上还有上千只票：**名字是盘口自己写的，价是历史给的，"
        "哪几只可以当成同一个东西换，是可测的**。这一节把同一把尺子跑到盘口的每个名字上"
        "（线 **%.2f pp**，共同交易日下限 **%s**，两侧都取盘口自己的名字，不读手写名单）。"
        % (float(crit.get("gap_median_pp") or 0.0), _labels(crit.get("min_days"))))
    add("")
    add("| 盘口（%s） | 读数 |" % (_ds or "日期未声明"))
    add("|---|---|")
    add("| 盘口行 / 名字 | %s / %s |" % (_labels(_n_rows), _labels(_n_labels)))
    add("| 写在两只以上票上的名字 | **%s** |" % _labels(_n_multi))
    add("| 可比的对 / 其中能定价的 | %s / **%s** |" % (_labels(_n_pairs), _labels(_n_priced)))
    add("| 价格同意 / 名字骗人 / 名字跨篮子 / 无法定价（按名字） | %s / **%s** / %s / %s |"
        % (_labels(cc.get("ONE_BASKET")), _labels(cc.get("NOT_A_BASKET")),
           _labels(cc.get("MIXED")), _labels(cc.get("UNPRICED"))))
    add("")
    _total = mo.get("total_cost_cny")
    _over = mo.get("groups_over_line")
    if _total is not None:
        add("**就为了名字：在通过团检的同一篮子组里换票，一手 %s 元的单子，最贵那只比最便宜那只"
            "差 ￥%s——%s 组过了 %.2f pp 的物质线。这是「本来可以不付的选择成本」，"
            "不是收益，也不是这只票值不值这个价。**"
            % (_labels(mo.get("notional_cny")), format(float(_total), ",.0f"),
               _labels(_over), float(crit.get("material_gap_pp") or 0.0)))
        add("")
    _grp = [g for g in (lc.get("groups") or []) if (g.get("money") or {}).get("material")]
    _grp.sort(key=lambda g: -float((g.get("money") or {}).get("cost_cny") or 0.0))
    if _grp:
        add("| 名字 | 组内活票 | 最便宜 | 最贵 | 一手 10 万差多少 |")
        add("|---|---|---|---|---|")
        for g in _grp[:6]:
            m = g.get("money") or {}
            add("| %s | %s | %s（%+.2fpp） | %s（%+.2fpp） | **￥%s** |"
                % ("、".join(g.get("labels") or []),
                   _labels(len(g.get("members") or [])),
                   m.get("cheapest"), float(m.get("cheapest_premium_pp") or 0.0),
                   m.get("dearest"), float(m.get("dearest_premium_pp") or 0.0),
                   format(float(m.get("cost_cny") or 0.0), ",.0f")))
        add("")
        if len(_grp) > 6:
            add("- 其余 **%d 组**过线（0.50pp 以上）的名单见 `results/etf_label_census.md`。"
                % (len(_grp) - 6))
            add("")
    _lie = lc.get("lying") or []
    _nb = [x for x in _lie if x.get("class") == "NOT_A_BASKET"]
    _mix = [x for x in _lie if x.get("class") == "MIXED"]
    if _nb:
        add("- **名字骗人那 %d 个**（盘口写同一个名字，价说不是同一个篮子）：%s——"
            "同名不等于同物，照名字换票会买到另一个东西。"
            % (len(_nb), "、".join("%s（差 %+.2fpp）" % (x.get("label"),
                                                       float(x.get("worst_pair") or 0.0))
                                   for x in _nb[:6])))
    if _mix:
        add("- **名字跨篮子那 %s 个**（%s）：同名票里有几只同篮、有几只不同篮——"
            "所以「A 与 B 同篮、B 与 C 同篮」推不出 A 与 C 同篮，本节的团只收逐对都通过的对，"
            "连得通但不是团的族一分钱都不算。"
            % (_labels((lc.get("class_counts") or {}).get("MIXED")),
               "、".join(x.get("label") for x in _mix)))
    if _nb or _mix:
        add("")
    _part = lc.get("partial") or []
    if _part:
        add("- **%d 个族没看全**（有对缺历史，缺的那些是「不知道」，不是「同一篮子」）：%s。"
            % (len(_part), "、".join("%s %s/%s 对" % (x.get("label"), x.get("n_priced"), x.get("n_pairs"))
                                    for x in _part)))
        add("")
    _chains = lc.get("chains") or []
    if _chains:
        add("- **连通但不是团**被单列的族 %d 个（组内一分钱都不算）：%s。"
            % (len(_chains), "、".join(str(x.get("label") or x) for x in _chains)))
        add("")
    for c in (lc.get("caveats") or [])[:4]:
        add("- %s" % _caveat_cn(c))
    add("")
    if page_bar and _ds and str(page_bar)[:10] != str(_ds)[:10]:
        add("> 这张名字账是拿 **%s** 的盘口建的，本页的价是 **%s**——盘口每天变，"
            "族表结论（谁和谁是同一个篮子）不随一天变，但「最贵那只差多少钱」是 %s 的溢价快照。"
            % (_ds, page_bar, _ds))
        add("")
    return L


ALIAS_CENSUS_JSON = os.path.join(ROOT, "results", "etf_alias_census.json")


def alias_census_face(path=ALIAS_CENSUS_JSON):
    """The mirror of the label census: two tickers under DIFFERENT names that are one basket.

    The label census answers "is one name one thing". A reader who wants to swap asks the
    reverse -- "are these two different names the same thing" -- and names cannot answer that by
    construction. `scripts/etf_alias_census.py` answers it with two price gates and publishes a
    face; this function only reads that face. Read-only, and an absent face is "cannot verify",
    never "no two tickers on this board are the same thing".
    """
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": rel, "detail": "alias-census face absent"}
    f = _load(path) or {}
    fams = f.get("alias_families") or []
    if not fams:
        return {"status": "unreadable", "artifact": rel,
                "detail": "face carries no family", "session": f.get("session")}
    return {
        "status": "ok",
        "artifact": rel,
        "session": f.get("session"),
        "panel": f.get("panel") or {},
        "board": f.get("board") or {},
        "verdicts": f.get("verdict_counts") or {},
        "sentence": f.get("sentence"),
        "families": [x for x in fams if (x.get("n_names") or 0) > 1],
        "n_families_total": len(fams),
        "across": f.get("aliasing_across_names") or {},
        "calibration": f.get("calibration") or {},
        "sensitivity": f.get("sensitivity") or {},
        "chains": f.get("chains") or [],
        "criteria": f.get("criteria") or {},
        "caveats": f.get("caveats") or [],
    }


def alias_census_block(al, page_bar=None, page_day=None):
    """Page lines: which two differently-named tickers are the same thing, and what the name costs.

    Every count and every yuan here is the alias face's own number; this block counts nothing.
    The one judgement it adds is the same session check the label block carries: a family is
    built on a year of closes, the money on one day's premiums, and a page rebuilt later has to
    say which day that snapshot belongs to.
    """
    L = []
    add = L.append
    al = al or {}
    _ds = str(al.get("session") or "")[:10] or None
    if al.get("status") != "ok":
        add("## 改名不换药：名字不同的两只票到底是不是同一个东西")
        add("")
        add("这一节读不到别名账（`%s`）：%s。%s**所以本页说不出盘口上有几组「换个名字还是同一个"
            "篮子」、也说不出一手 10 万为了名字多花多少钱**——缺面不读成「一个都没有」。"
            % (al.get("artifact") or "results/etf_alias_census.json",
               al.get("detail") or "无读数",
               ("这一面是拿 **%s** 的盘口建的（日期在，缺的是族表），" % al.get("session"))
               if al.get("session") else ""))
        add("")
        return L
    b = al.get("board") or {}
    v = al.get("verdicts") or {}
    crit = al.get("criteria") or {}
    across = al.get("across") or {}
    cal = al.get("calibration") or {}
    fams = al.get("families") or []

    add("## 改名不换药：%s 组名字不同的票其实是同一个篮子" % _labels(len(fams)))
    add("")
    add("上一节问「一个名字是不是一个东西」，这一节问反过来那一半：**两只名字不同的票，是不是"
        "同一个东西**。名字不是答案——名字不同正是要测的东西。价能答，但要两道门："
        "①在窗口的 %s 个交易日里，两只价格每天分道扬镳超过 %.2f pp 的日子不超过 **%.0f%%**；"
        "②把拆分这类事件日剔掉以后，价差一年不能走出 **%.1f pp**。只有日级门会放过「每天"
        "差一点、一年差一大截」的一对（盘口上「300万家」对「沪深300ETF」就是这样一对）。"
        % (_labels((al.get("panel") or {}).get("window_days")),
           float(crit.get("divergent_pp") or 0.0),
           100.0 * float(crit.get("share_max") or 0.0),
           float(crit.get("drift_pp_max") or 0.0)))
    add("")
    add("| 盘口（%s） | 读数 |" % (_ds or "日期未声明"))
    add("|---|---|")
    add("| 进筛子的票 / 历史不够被剔除 | %s / %s |"
        % (_labels(b.get("n_in_screen")), _labels(b.get("n_excluded_short_history"))))
    add("| 判过的对 | %s |" % _labels(b.get("n_pairs")))
    add("| 同一个篮子 / 走得开 / 毫不相干 | **%s** / %s / %s |"
        % (_labels(v.get("SAME_BASKET")), _labels(v.get("WALKS_APART")),
           _labels(v.get("DAYS_APART"))))
    add("| 通过团检的族 / 连通但不是团被拒 | %s / %s |"
        % (_labels(al.get("n_families_total")), _labels(len(al.get("chains") or []))))
    add("| 跨了不止一个名字的族 | **%s** |" % _labels(across.get("n_families")))
    add("")
    _total = across.get("total_cost_cny")
    _over = across.get("families_over_material_line")
    if _total is not None:
        add("**就为了名字：在这些族里换票，一手 %s 元的单子，最贵那只比最便宜那只差 ￥%s——"
            "%s 组过了 %.2f pp 的物质线。这是「本来可以不付的选择成本」，不是收益。**"
            % (_labels((crit.get("notional_cny") or 0)), format(float(_total), ",.0f"),
               _labels(_over), float(crit.get("material_gap_pp") or 0.0)))
        add("")
    _mat = [f for f in fams if (f.get("money") or {}).get("material")]
    _mat.sort(key=lambda f: -float((f.get("money") or {}).get("cost_cny") or 0.0))
    if _mat:
        add("| 名字 | 成员 | 最便宜 | 最贵 | 一手 10 万差多少 |")
        add("|---|---|---|---|---|")
        for f in _mat[:6]:
            m = f.get("money") or {}
            add("| %s | %s | %s（%+.2fpp） | %s（%+.2fpp） | **￥%s** |"
                % ("、".join(f.get("names") or []), "、".join(f.get("members") or []),
                   m.get("cheapest"), float(m.get("cheapest_premium_pp") or 0.0),
                   m.get("dearest"), float(m.get("dearest_premium_pp") or 0.0),
                   format(float(m.get("cost_cny") or 0.0), ",.0f")))
        add("")
        if len(_mat) > 6:
            add("- 其余 **%d 组**过线的名单见 `results/etf_alias_census.md`。" % (len(_mat) - 6))
            add("")
    _unread = [f for f in fams if f.get("unreadable")]
    if _unread:
        add("- **%d 个族里有成员的溢价盘口读不到**（金额只按读得到的算，所以只会少报不会多报）：%s。"
            % (len(_unread), "、".join("%s（缺 %s）" % ("、".join(f.get("names") or []),
                                                      "、".join(f.get("unreadable") or []))
                                      for f in _unread[:4])))
        add("")
    if cal.get("available"):
        a = cal.get("accepted_same_name") or {}
        r = cal.get("refused_same_name") or {}
        add("- **这把尺子自己量过**：在盘口已经裁决过的同名对上（名字说同一篮子、价也同意的那 "
            "%s 对，价不同意的那 %s 对），本判据收下 %s 对、拒掉 %s 对；盘口判过「不是同篮」的，"
            "它收下 %s 对——所以这条线不是凭空立的。"
            % (_labels(a.get("n")), _labels(r.get("n")), _labels(a.get("accepted_by_rule")),
               _labels(a.get("refused_by_rule")), _labels(r.get("accepted_by_rule"))))
        _bg = a.get("by_gate") or {}
        if a.get("refused_by_rule"):
            add("- **拒掉的那些是被哪道门拒的**：%s 对里，白天就走开（日门）%s 对、一年慢慢走开"
                "（年门）%s 对、两门都不过 %s 对——「年门太严」这句话得先看这个分配。"
                % (_labels(a.get("refused_by_rule")), _labels(_bg.get("DAY")),
                   _labels(_bg.get("YEAR")), _labels(_bg.get("BOTH"))))
        _nbg = r.get("by_gate") or {}
        _ylo = cal.get("year_line_cost") or {}
        if r.get("refused_by_rule") and r.get("drift_min") is not None and _ylo:
            _h = max(_ylo, key=float)
            _hs = _ylo[_h]
            add("- **年门的线能校到哪一步**：价不同意的那 %s 对里，日门单独拒 %s 对、年门单独拒 %s 对、"
                "两门都拒 %s 对，最轻的一对也漂了 %.1f pp——线放在 %.1f pp 以下时，这张盘口没有一个"
                "反例能反对它；放宽到 %s pp 会多收 %s 对同名同篮、混进来 %s 对。它管住的是线远的那一侧。"
                % (_labels(r.get("refused_by_rule")), _labels(_nbg.get("DAY")),
                   _labels(_nbg.get("YEAR")), _labels(_nbg.get("BOTH")), r.get("drift_min"),
                   r.get("drift_min"), _h, _labels(_hs.get("same_name_accepted")),
                   _labels(_hs.get("price_refused_accepted"))))
        _bk = a.get("drift_buckets") or {}
        if _bk:
            add("- 超线多远（一年漂移 pp）：%s。超一点点与超一大截是两种决定，所以分开列。"
                % "、".join("%s 档 %s 对" % (k, _labels(_bk.get(k)))
                            for k in ("1.0-1.5", "1.5-2.0", "2.0-3.0", "3.0+") if k in _bk))
        _yl = cal.get("year_line_cost") or {}
        if _yl:
            _k = sorted(_yl, key=float)
            _lo, _hi = _yl[_k[0]], _yl[_k[-1]]
            add("- **把年门放宽会怎样**：线 %.1f 时同名同篮收 %s 对，放到 %.1f 收 %s 对；"
                "被盘口拒过的那些在这两档分别混进来 %s 对 / %s 对——买回多少与混进多少同时给。"
                % (_lo["year_line_pp"], _labels(_lo["same_name_accepted"]),
                   _hi["year_line_pp"], _labels(_hi["same_name_accepted"]),
                   _labels(_lo["price_refused_accepted"]),
                   _labels(_hi["price_refused_accepted"])))
        if r.get("accepted_by_rule"):
            add("- **警告：有 %s 对盘口判过「不是同一个篮子」的，被这条判据收了进来**，号码在面上单列。"
                % _labels(r.get("accepted_by_rule")))
        _dec = al.get("year_line_decision") or {}
        if _dec:
            _band = _dec.get("undetermined_band_pp") or []
            add("- **线的决定写在这里，不留给每个读者自己拍**：年门定在 %.1f pp/年（%s）——盘口拒过的"
                "最轻一对也漂 %s pp，所以 %s 之间没有样本能判定该放哪；坚持 %.1f 的理由是「错了付多少」："
                "带内换票最多损失这条带的宽度，而放到 3.0 会多收 %s 对、每对都可能漂到 3 pp/年。"
                "代价是 %s 对里有 %s 对被拒（已明列）。"
                % (float(_dec.get("value_pp") or 0), _dec.get("decision"),
                   _labels(_band[1] if len(_band) > 1 else None),
                   "到".join(_labels(x) for x in _band) if _band else "—",
                   float(_dec.get("value_pp") or 0), _labels(_dec.get("recovered_at_3pp")),
                   _labels(_dec.get("accepted_same_name_n")),
                   _labels(_dec.get("refused_by_rule"))))
        add("")
    else:
        add("- 这一轮**量不了这把尺子**（%s）：下面的族表是「按声明的线跑出来的」，不是「按标定过的线」。"
            % (cal.get("reason") or "无标定面"))
        add("")
    _chains = al.get("chains") or []
    if _chains:
        add("- **连通但不是团**的 %s 组被单列（组内一分钱都不算）：两只各自和第三只同篮，推不出"
            "它们彼此同篮——盘口上这种链子比想象的常见。" % _labels(_chains and len(_chains) or 0))
        add("")
    for c in (al.get("caveats") or [])[:4]:
        add("- %s" % _caveat_cn(c))
    add("")
    if page_bar and _ds and str(page_bar)[:10] != str(_ds)[:10]:
        add("> 这张别名账的族是按一年的收盘价建的，钱是 **%s** 那一盘口的溢价快照；本页的价是 "
            "**%s**。族不随一天变，钱会。" % (_ds, page_bar))
        add("")
    return L


# r1667: the "today" defect has now been repaired four rounds in a row (quote r1663, do-or-wait
# r1664, fill r1665, premium r1666) and every one of those repairs was found by eye. This turns
# the family into a mechanical guard: a block that prints 今天/今日/今晚 without taking a
# page_day is either repaired or listed below. The ledger is two-sided -- moving a block off the
# list by repairing it makes the stale row red, so the debt can only shrink deliberately.
PAGE_DAY_LEDGER = {
    # status: reader_day = the sentence really means the reader's day; owed = it means the
    # face's own bar and still says 今天 (the r1664 family, not yet repaired).
    "permission_block": ("reader_day", "「今天才建仓的话」是给读者的条件句，不是某个面的 bar"),
    "executed_block": ("reader_day", "「今天这一根 bar」自己点了 bar，读者不会读成自己的日子"),
    "positions_block": ("reader_day", "同段已有两日对比句；「今天没有新 bar」是 bar 语境"),
    "section_bars_block": ("reader_day", "该句是否定式说明（不是今天的仓位），不宣称任何日"),
    "feed_lag_block": ("reader_day", "该句本身就是拿「今天」与页面 bar 对账的那句"),
}
# Functions that own the page day (or quote someone else's wording) and must not be listed.
PAGE_DAY_EXEMPT = {
    "render_md": "owns p['generated_for_date']; it decides which of its sentences may say 今天",
    "selftest": "fixtures, not the page",
}


def page_day_debt_guard(source=None):
    """(ok, findings) over this module's own text: who still says 今天 without a page_day.

    Reads the source, not the rendered page: the question is which **block** owns a "today"
    word, and only the block's signature can answer whether it was handed a day.
    """
    src = source
    if src is None:
        with open(os.path.abspath(__file__), encoding="utf-8") as fh:
            src = fh.read()
    lines = src.split("\n")
    heads = [(i + 1, l) for i, l in enumerate(lines) if re.match(r"def [A-Za-z_]\w*\(", l)]
    findings = []
    seen = set()
    for idx, (ln, head) in enumerate(heads):
        name = head[4:].split("(")[0]
        end = heads[idx + 1][0] - 1 if idx + 1 < len(heads) else len(lines)
        body = "\n".join(lines[ln - 1:end])
        # a signature that wraps: keep reading until the parentheses close
        sig, j = head, ln
        while ")" not in sig and j < end:
            sig += lines[j]
            j += 1
        has_word = bool(re.search(r"今天|今日|今晚", body))
        takes_day = "page_day" in sig
        seen.add(name)
        if name in PAGE_DAY_EXEMPT:
            if has_word and not takes_day:
                continue
            findings.append("exempt %s no longer needs the exemption (remove the row)" % name)
            continue
        if has_word and not takes_day and name not in PAGE_DAY_LEDGER:
            findings.append("%s prints a 'today' word but takes no page_day" % name)
        elif name in PAGE_DAY_LEDGER:
            if not has_word or takes_day:
                findings.append("%s is in the ledger but no longer owes it (remove the row)" % name)
            elif PAGE_DAY_LEDGER[name][0] not in ("reader_day", "owed"):
                findings.append("%s carries an unknown ledger status" % name)
    for name in PAGE_DAY_LEDGER:
        if name not in seen:
            findings.append("ledger row %s names no function in this module" % name)
    return (not findings), findings


def page_day_debt_owed():
    """The blocks that still say 今天 about their own bar. Printed so the debt is visible."""
    return sorted(n for n, (st, _why) in PAGE_DAY_LEDGER.items() if st == "owed")


# r1668: ONE implementation of the reader's day word. Every repair in the r1664..r1667 family
# re-invented the same three lines (`_same_day` + a conditional word), which is how the fifth
# copy appears after the fourth is fixed. A block says 今天 only when the reader's page day IS
# the bar it priced; otherwise it names that bar. No page day, or no bar: the old wording
# stands -- the page never invents a day to look precise (r98/r1159). Sites not yet folded in
# keep their own copy; they are listed as debt by page_day_debt_guard, not assumed repaired.
def day_word(page_day, bar, today="今天"):
    """今天（<bar>） when the page's day is that bar's day, else the bar itself.

    r1894: the bare word was honest about WHICH bar it priced but not about which DAY the
    reader is on. live_book_day_words read the printed page and found 22 lines saying
    今天/今晚 with no date anywhere near them (verdict PRINTED_BUT_UNANCHORED) -- a page
    rebuilt at 02:35 and read at 04:00 was telling the reader "tonight" about last night.
    The anchor now rides inside the word, so every site already folded into this function
    inherits it instead of growing a sixth copy of the same three lines.
    """
    _pd = str(page_day or "")[:10]
    _b = str(bar or "")[:10]
    if not _pd or not _b:
        return today
    if _pd == _b:
        return "%s（%s）" % (today, _b)
    return _b


def day_word_adj(page_day, bar, adjective="今天的"):
    """The attributive form: 今天（<bar>）的 / <bar> 的."""
    _w = day_word(page_day, bar)
    if _w.startswith("今天"):
        return "%s的" % _w
    return "%s 的" % str(bar)[:10]


def cash_ladder_header(page_day, as_of):
    """The ladder's quote column names its own bar, or says 今天 only when that is the page's day.

    r1669: on a Saturday this column printed Friday's close under the word 今日报价, and a
    reader who wanted to know whether the rate beside it was live had nothing to read. The
    decision is already implemented once (`day_word`, r1668), so the header borrows it rather
    than holding another copy of the same three lines.
    """
    w = day_word(page_day, as_of)
    cell = "今天报价" if w == "今天" else "%s 报价" % w
    return ("| 代码 | 期限 | %s | 过去 1 年实盘年化 | 比一天期 | 一年滚几次 | 空转天/年 | 一年约赚 |"
            % cell)


def floor_provenance_face(path=FLOOR_PROVENANCE_JSON):
    """What ISSUED the size limit this page prints (r1473).

    Read-only over the published face. An absent face is "cannot say why", never "the
    limit is a rule" -- and a face anchored on another session is a mismatch, not
    freshness."""
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "floor-provenance face absent"}
    f = _load(path) or {}
    if not f.get("verdict"):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face carries no verdict"}
    return {
        "status": "ok",
        "artifact": _rel(path, ROOT).replace(os.sep, "/"),
        "verdict": f.get("verdict"),
        "beta_target": f.get("beta_target"),
        "published_floor": f.get("published_floor"),
        "identity": f.get("identity") or [],
        "grid": f.get("grid") or {},
        "effects": f.get("effects") or {},
        "issuing_cell": f.get("issuing_cell") or {},
        "issuing_cell_is_the_floor": f.get("issuing_cell_is_the_floor"),
        "sentence": f.get("sentence"),
        "not_measured": f.get("not_measured") or [],
        "evidence_cutoff": f.get("evidence_cutoff"),
    }


def vol_target_face(path=VOL_TARGET_GATE_JSON):
    """Whether dialling the book clears its calendar (r1473).

    Same two rules: absent is "cannot verify", and only the arms the face actually
    priced are printed -- a sweep with no rows is not a refusal."""
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "vol-target-gate face absent"}
    f = _load(path) or {}
    if not f.get("arms"):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face carries no priced arm"}
    arms = []
    for a in f.get("arms") or []:
        money = a.get("money") or {}
        yh = ((a.get("rulers") or {}).get("years_for_half") or {})
        arms.append({
            "arm": a.get("arm"),
            "vol_target": a.get("vol_target"),
            "word": a.get("word") or a.get("verdict"),
            "reason": a.get("reason"),
            "cagr_pct": money.get("cagr_pct"),
            "sharpe": money.get("sharpe"),
            "maxdd_pct": money.get("maxdd_pct"),
            "years_for_half_state": yh.get("state"),
            "years_for_half_median": yh.get("median"),
            "years_for_half_line": yh.get("line"),
            "phases": a.get("phases"),
        })
    return {
        "status": "ok",
        "artifact": _rel(path, ROOT).replace(os.sep, "/"),
        "verdict": f.get("verdict"),
        "reading": f.get("verdict_reading"),
        # r1626: this section used to quote the face's wall-clock `asof`, so a sweep priced on
        # the 2026-11-12 panel read as a 2026-11-13 section and the section audit listed it
        # off the head bar. What this section is as-of is the panel tail the face scored.
        "evidence_cutoff": f.get("evidence_cutoff") or (f.get("panel") or {}).get("last_bar"),
        "generated": f.get("generated"),
        "capacity_cny": f.get("capacity_cny_1day_5pct"),
        "arms": arms,
        "shape": f.get("shape_invariance") or {},
    }


FLOOR_PROVENANCE_WORDS = {
    "FLOOR_IS_A_BETA_RECIPROCAL":
        "**额度不是一个版本的规则，是一把倒过来的尺子**：每一格都满足 k×β=目标波动，"
        "所以额度=目标波动÷实测最大的那个 β",
    "IDENTITY_BROKEN": "**面自己不自洽**：k×β 不等于目标波动，读到的额度不能当尺子用",
}

VOL_TARGET_VERDICT_WORDS = {
    "LAWFUL_SUPPLY_FOUND": "**至少有一档能过门**",
    "STILL_REFUSED": "**没有一档能过门**",
    "INDETERMINATE": "**测不出**（有档位在若干相位上读不到判据）",
    "NO_ARMS": "**没有可测的档**",
}


def floor_provenance_block(fp, vt=None, page_bar=None, page_day=None):
    """The lines this page prints about WHERE its own size limit comes from.

    r1668: two sentences here call the issued quota 今天的 -- the quota was issued by a cell
    anchored on the floor face's own bar, which is not the reader's day. Same ruler as the
    quote/fill/premium/sibling repairs: the day word follows page_day, and a page that has no
    day (or a face that has no bar) keeps the old wording rather than inventing one.
    """
    L = []
    add = L.append
    add("## 为什么这张单只能下这么大")
    add("")
    fp = fp or {}
    _fp_ds = str(fp.get("evidence_cutoff") or "")[:10] or None
    _now = day_word(page_day, _fp_ds)
    _now_adj = day_word_adj(page_day, _fp_ds)
    if fp.get("status") != "ok":
        add("这一节读不到额度来源面（`%s`）：%s。**所以本页只能给出额度是多少，说不出它是怎么定的**——"
            "读者若要问「能不能多买一点」，本页此刻没有能回答的东西。"
            % (fp.get("artifact") or "results/etf_book_floor_provenance.json",
               fp.get("detail") or "无读数"))
        add("")
    else:
        if page_bar and fp.get("evidence_cutoff") and \
                str(page_bar)[:10] != str(fp["evidence_cutoff"])[:10]:
            add("额度来源面锚在 **%s**，本页的价是 **%s**——两个日子对不上，下面的拆分不能直接当作今天的。"
                % (fp["evidence_cutoff"], page_bar))
            add("")
        add("- 判词：%s。" % FLOOR_PROVENANCE_WORDS.get(
            fp.get("verdict"), "**%s**" % fp.get("verdict")))
        ic = fp.get("issuing_cell") or {}
        if ic:
            add("- 签发它的那一格：**%s**（%s；%s 根 bar），β=%.4f、k=%.6f。"
                % (ic.get("cell"), ic.get("window") or "窗口未标注",
                   ic.get("bars") or "—", ic.get("beta") or 0.0, ic.get("k") or 0.0))
        grid = fp.get("grid") or {}
        if grid:
            add("")
            add("| 这一格 | 窗口 | 币种池 | bar 数 | 实测 β | 会给出的额度 k |")
            add("|---|---|---|---|---|---|")
            name_map = {"baseline_published": "全窗·全池（已发布基线）",
                        "window": "短窗·全池",
                        "universe": "全窗·分级池",
                        "window_x_universe": "短窗·分级池（签发了%s额度）" % _now_adj}
            for key in ("full|all", "common|all", "full|graded", "common|graded"):
                cell = grid.get(key) or {}
                if not cell:
                    continue
                add("| %s | %s | %s | %s | %.4f | %.6f |" % (
                    name_map.get(cell.get("cell"), cell.get("cell")),
                    "全窗" if key.startswith("full") else "短窗",
                    "全" if key.endswith("all") else "分级",
                    cell.get("bars") or "—", cell.get("beta") or 0.0, cell.get("k") or 0.0))
            add("")
        eff = fp.get("effects") or {}
        if eff.get("total_gap_pp") is not None:
            add("**最宽的额度（k=%.6f）与%s额度（k=%.6f）差 %.2fpp，按 ￥1,000,000 本钱折 ￥%s——"
                "其中 %.2fpp（%.0f%%，￥%s）只是把窗口从全史缩到 %s 根 bar 造成的，"
                "%.2fpp（%.0f%%，￥%s）是改币种池造成的，两者交互 %.2fpp。**"
                % (eff.get("floor_full_all") or 0.0, _now_adj,
                   eff.get("floor_common_graded") or 0.0,
                   eff.get("total_gap_pp") or 0.0, format(eff.get("total_gap_cny") or 0, ",.0f"),
                   eff.get("window_effect_pp") or 0.0,
                   100 * (eff.get("window_share_of_gap") or 0.0),
                   format(eff.get("window_effect_cny") or 0, ",.0f"),
                   (grid.get("common|all") or {}).get("bars") or "—",
                   eff.get("universe_effect_pp") or 0.0,
                   100 * (eff.get("universe_share_of_gap") or 0.0),
                   format(eff.get("universe_effect_cny") or 0, ",.0f"),
                   eff.get("interaction_pp") or 0.0))
            add("")
        for nm in fp.get("not_measured") or []:
            add("- 这一面没有量的：%s" % nm)
        if fp.get("not_measured"):
            add("")
    vt = vt or {}
    add("### 那么把波动档调一调，能不能让这本账%s就能按年度门供上货" % _now)
    add("")
    if vt.get("status") != "ok":
        add("这一节读不到波动档扫描面（`%s`）：%s。**所以本页说不出「调档能不能过门」**——"
            "读不到不等于不能。"
            % (vt.get("artifact") or "results/etf_book_vol_target_gate.json",
               vt.get("detail") or "无读数"))
        add("")
        return L
    arms = vt.get("arms") or []
    add("- 判词：%s——%s。" % (
        VOL_TARGET_VERDICT_WORDS.get(vt.get("verdict"), "**%s**" % vt.get("verdict")),
        vt.get("reading") or "无读数"))
    add("")
    add("| 波动档 | 年化 | 夏普 | 最大回撤 | 判词 | 理由 |")
    add("|---|---|---|---|---|---|")
    for a in arms:
        vtw = {"ADMIT_AT_EVERY_PHASE": "过门", "REFUSED": "仍被拒",
               "INDETERMINATE": "测不出", "NO_ARMS": "没有臂"}.get(
                   a.get("word"), a.get("word") or "—")
        add("| %s | %s | %s | %s | %s | %s |" % (
            ("不调档（原书）" if a.get("vol_target") in (None, 0) else "%.0f%% 波动目标" % (100 * (a.get("vol_target") or 0))),
            ("%.2f%%" % a["cagr_pct"]) if a.get("cagr_pct") is not None else "—",
            ("%.2f" % a["sharpe"]) if a.get("sharpe") is not None else "—",
            ("%.2f%%" % a["maxdd_pct"]) if a.get("maxdd_pct") is not None else "—",
            vtw, (a.get("reason") or "—")))
    add("")
    yh = [(a.get("years_for_half_median"), a.get("years_for_half_state"), a.get("years_for_half_line"))
          for a in arms if a.get("years_for_half_median") is not None]
    if yh:
        meds = [x[0] for x in yh]
        line = yh[0][2]
        add("**调档能改年化，改不了那把尺子**：%d 档里「几年才凑够一半收益」的中位数是 %s（线是 %s 年），"
            "最好的一档也只到 %s——所以「再等几年」不是缩放没调对的假象，是这本账自身的形状。"
            % (len(yh), ("%.2f" % (sum(meds) / len(meds))), line if line is not None else "—",
               "%.0f" % max(meds)))
        add("")
    shp = vt.get("shape") or {}
    if shp.get("reason"):
        add("- 同一面还量了「换档会不会让尺子自己动」：%s" % shp["reason"])
        add("")
    return L


def executed_face(ticket=None, fills=None):
    """What today's ticket did to the account, from the stack it was netted through.

    The order sheet is the pre-trade target; the account is what came out the other side.
    Without this face the two tables contradict each other by a leg and nothing on the page
    says which one is stale (r1506: five rows on the sheet, four legs in the account).

    r1585: "this ticket has no trade rows" and "this bar did not trade" are different
    statements, and on 2026-11-12 the page printed the second one about a bar that filled
    12 names at turnover 1.2598 -- the trades belonged to the PREVIOUS decision. So a
    ticket without rows asks the ledger's own receipt (`fill_log`) about its bar, and says
    which of the two happened.
    """
    ticket = ticket or {}
    ss = ticket.get("swap_stack") or {}
    pos = ticket.get("positions") or {}
    actions = []
    src = None
    for a in (ss.get("actions") or []):
        actions.append({"side": a.get("side"), "symbol": a.get("symbol"),
                        "lots": a.get("lots"), "price": a.get("price"),
                        "amount_cny": a.get("amount_cny"), "why": a.get("why"),
                        "priced": a.get("price") is not None})
        src = src or "swap_stack"
    if not actions:
        # the ledger row carries sides and lot counts only -- no prices, so it can name the
        # trades but never their money. Carry that honestly instead of dropping the face.
        for a in ((pos.get("ledger_row") or {}).get("actions") or []):
            actions.append({"side": a.get("side"), "symbol": a.get("symbol"),
                            "lots": a.get("lots"), "price": None,
                            "amount_cny": None, "why": None, "priced": False})
            src = src or "ledger_row"
    if not actions:
        asof = str(ticket.get("as_of") or "")
        hit = [e for e in (fills or []) if asof and str(e.get("bar") or "") == asof]
        if hit:
            return {"status": "ledger_fill", "asof": asof, "fill": hit[-1],
                    "detail": "这张票本身没有再换仓，账本在 %s 这根 bar 上成交过" % asof}
        # r1654: "this bar did not trade" is a statement about a bar, so it carries the bar.
        # Dropping `as_of` here made the section audit read the block as undatable when the
        # ticket had named its day all along; an empty as_of stays empty (no invented date).
        return {"status": "none", "asof": asof or None,
                "detail": "这张票没有留下成交行（空票或本 bar 未换仓）"}
    sold = sum(a["amount_cny"] or 0.0 for a in actions
               if (a["side"] or "").upper() == "SELL")
    bought = sum(a["amount_cny"] or 0.0 for a in actions
                 if (a["side"] or "").upper() == "BUY")
    return {
        "status": "ok",
        "source": src,
        "asof": ss.get("asof") or ticket.get("as_of"),
        "verdict": ss.get("verdict"),
        "actions": actions,
        "priced": all(a["priced"] for a in actions),
        "sold_cny": sold,
        "bought_cny": bought,
        "lot_residue_cny": ss.get("lot_residue_cny"),
        "risk_book_before_cny": ss.get("risk_book_before_cny"),
        "risk_book_after_cny": ss.get("risk_book_after_cny"),
        "holdings_after": ss.get("holdings_after") or [],
    }


def executed_block(ex, sheet_symbols=None):
    """The lines that reconcile the sheet above with the legs the account actually holds."""
    L = []
    add = L.append
    add("## 这张票在账本里实际成交了什么")
    add("")
    ex = ex or {}
    if ex.get("status") == "ledger_fill":
        f = ex.get("fill") or {}
        ro = f.get("roster") or {}
        add("**这张票本身没有换仓动作；账本在 %s 这根 bar 上换过一次**（那笔成交属于前一次决策，"
            "不是今天这张单）。" % (f.get("bar") or "—"))
        add("")
        if ro:
            add("- 换手 %s｜成本 %s｜k %s → %s（%s 名 → %s 名）" % (
                ("%.4f" % float(f.get("turnover"))) if f.get("turnover") is not None else "—",
                ("%.2fbp" % float(f.get("cost_bp_of_nav"))) if f.get("cost_bp_of_nav") is not None else "—",
                ("%.4f" % float(ro.get("scale_before"))) if ro.get("scale_before") is not None else "—",
                ("%.4f" % float(ro.get("scale_after"))) if ro.get("scale_after") is not None else "—",
                ro.get("n_before"), ro.get("n_after")))
            add("- 进：%s" % ("、".join(ro.get("entered") or []) or "无"))
            add("- 出：%s" % ("、".join(ro.get("exited") or []) or "无"))
            add("- 没动：%s" % ("、".join(ro.get("kept") or []) or "无"))
            add("- 名册出处：%s" % (ro.get("source") or "—"))
        else:
            add("- **账本只记了成本，没有记名册**（`fill_log` 这一条没有 `roster`）："
                "换手 %s、成本 %s——买进卖出的是哪几只，本页说不出，别把它读成「只调了份数」。"
                % (f.get("turnover"), f.get("cost_bp_of_nav")))
        add("")
        return L
    if ex.get("status") != "ok":
        add("这张票读不到成交行（%s）——**所以上面那张清单和账上的持仓差在哪，本页说不出**；"
            "别把「没印出来」读成「没有成交」。" % (ex.get("detail") or "无读数"))
        add("")
        return L
    acts = ex.get("actions") or []
    sheet = [q for q in (sheet_symbols or []) if q]
    after = [h.get("symbol") for h in (ex.get("holdings_after") or []) if h.get("symbol")]
    if sheet and after:
        gone = [q for q in sheet if q not in after]
        new = [q for q in after if q not in sheet]
        if gone or new:
            add("**上面那张 %d 行清单是换仓前的票面；账本在 %s 这根 bar 上把它换成了 %d 只。**"
                % (len(sheet), ex.get("asof") or "—", len(after)))
            add("")
            add("- 清单里有、账上没有：%s。" % ("、".join(gone) if gone else "无"))
            add("- 账上有、清单里没有：%s。" % ("、".join(new) if new else "无"))
        else:
            add("**上面那张清单和账本的持仓是同一批票（%d 只）**，今天这一根 bar 只改了份数，没换票。"
                % len(after))
        add("")
    if ex.get("priced"):
        add("| 方向 | 代码 | 份 | 参考价 | 金额 |")
        add("|---|---|---|---|---|")
        for a in acts:
            side = (a.get("side") or "").upper()
            side_zh = "卖出" if side == "SELL" else ("买入" if side == "BUY" else (a.get("side") or "—"))
            add("| %s | %s | %s | %s | ￥%s |"
                % (side_zh, a.get("symbol"), format(a.get("lots") or 0, ","), a.get("price"),
                   format(a.get("amount_cny") or 0.0, ",.0f")))
        add("")
        net = (ex.get("bought_cny") or 0.0) - (ex.get("sold_cny") or 0.0)
        add("- 买入 ￥%s、卖出 ￥%s，净现金%s ￥%s。"
            % (format(ex.get("bought_cny") or 0.0, ",.0f"),
               format(ex.get("sold_cny") or 0.0, ",.0f"),
               "流出" if net >= 0 else "流入", format(abs(net), ",.0f")))
        if ex.get("lot_residue_cny"):
            add("- 手数取整留下 ￥%s 没投出去——不是成本，是没有整份可买。"
                % format(ex.get("lot_residue_cny") or 0.0, ",.2f"))
        whys = [a.get("why") for a in acts if a.get("why")]
        if whys:
            add("- 换的理由（票内原文）：%s。" % "；".join(whys))
        b0, b1 = ex.get("risk_book_before_cny"), ex.get("risk_book_after_cny")
        if b0 is not None and b1 is not None:
            add("- 风险腿 ￥%s → ￥%s（差 ￥%s 就是上面那笔取整残留）。"
                % (format(b0, ",.0f"), format(b1, ",.0f"), format(b0 - b1, ",.2f")))
    else:
        add("- 只有手数，没有价：这张票的成交行（`%s`）不带价格，**所以这一节说不出花了多少钱**——"
            "手数不是金额。" % (ex.get("source") or "ledger"))
        add("")
        add("| 方向 | 代码 | 份 |")
        add("|---|---|---|")
        for a in acts:
            side = (a.get("side") or "").upper()
            side_zh = "卖出" if side == "SELL" else ("买入" if side == "BUY" else (a.get("side") or "—"))
            add("| %s | %s | %s |" % (side_zh, a.get("symbol"), format(a.get("lots") or 0, ",")))
    add("")
    add("- 这不是第二条建议：它是同一张单的执行结果，所以「账上持有 %s 只」和上面那张清单不是矛盾，是先后。"
        % (len(after) if after else "—"))
    add("")
    return L


def positions_face(path=POSITIONS_JSON):
    """What the account itself holds, from the book's own sheet (r1470).

    Read-only over the published face. An absent face is "cannot verify" -- never "the
    printed rows are the whole order" -- and a face anchored on another session is a
    mismatch, not freshness."""
    if not os.path.exists(path):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "positions face absent"}
    f = _load(path) or {}
    if not f.get("next_order_base"):
        return {"status": "unreadable", "artifact": _rel(path, ROOT).replace(os.sep, "/"),
                "detail": "face carries no account base"}
    return {
        "status": "ok",
        "artifact": _rel(path, ROOT).replace(os.sep, "/"),
        "asof": f.get("asof"),
        # r1514: the account statement's own date is the newest valued row, not the episode
        # ticket's bar -- the block below prints on the former, so the page must compare
        # against it instead of printing a date mismatch it has already answered.
        "ledger_bar": f.get("ledger_bar") or f.get("asof"),
        "ticket_bar": f.get("ticket_bar") or f.get("asof"),
        "verdict": f.get("verdict"),
        "printed_rows": f.get("printed_rows"),
        "book_rows": f.get("book_rows"),
        "unexplained": f.get("unexplained") or [],
        "unexplained_total_cny": f.get("unexplained_total_cny"),
        "unexplained_unpriced_rows": f.get("unexplained_unpriced_rows"),
        "ledger_action": f.get("ledger_action"),
        "ledger_row": f.get("ledger_row") or {},
        "next_order_base": f.get("next_order_base") or {},
        "base_divergence": f.get("base_divergence") or [],
        "base_divergence_total_cny": f.get("base_divergence_total_cny"),
        "accrual": f.get("accrual") or {},
        "replay": f.get("replay") or {},
        "engine_book": f.get("engine_book") or {},
        "caveats": f.get("caveats") or [],
    }


def positions_block(ps, page_bar=None):
    """The lines this page prints about what the account actually holds."""
    L = []
    add = L.append
    add("## 账上现在拿的是什么（本仓库自己算的账）")
    add("")
    ps = ps or {}
    if ps.get("status") != "ok":
        add("这一节读不到账本面（`%s`）：%s。**因此本页只能给「要是你现在才建仓」的清单，"
            "说不出已经持有多少、现金还剩多少**——把这张清单当成账上现状是错的。"
            % (ps.get("artifact") or "results/etf_book_positions.json",
               ps.get("detail") or "无读数"))
        add("")
        return L
    _acct_bar = ps.get("ledger_bar") or ps.get("asof")
    if page_bar and _acct_bar and str(page_bar)[:10] != str(_acct_bar)[:10]:
        add("账本最新估值在 **%s**，本页的价是 **%s**——两个日子对不上，下面的持仓与现金不能当成今天的账。"
            % (_acct_bar, page_bar))
        add("")
    elif ps.get("ticket_bar") and _acct_bar and str(ps["ticket_bar"])[:10] != str(_acct_bar)[:10]:
        add("（这一节按 **%s** 的收盘估值；票是 **%s** 那一张——换仓日之间账本按收盘价重估。）"
            % (_acct_bar, ps["ticket_bar"]))
        add("")
    row = ps.get("ledger_row") or {}
    base = ps.get("next_order_base") or {}
    if base.get("risk_book_cny") is not None:
        add("**账上自己的账（%s 收盘）：风险腿 ￥%s、现金 ￥%s、持有 %s 只。**"
            % (base.get("bar") or ps.get("asof") or "—",
               format(base.get("risk_book_cny") or 0.0, ",.0f"),
               format(base.get("cash_cny") or 0.0, ",.0f"),
               base.get("holdings") if base.get("holdings") is not None else "—"))
        # r1564: this book may be a target someone wrote down, not a fill. The page that
        # prices the account has to say which one, or the operator reads a declaration as
        # executed lots.
        if base.get("arrival") == "declared":
            add("**这一行是声明，不是成交**：账上换过的持仓没有任何一笔交易把它搬过去"
                "（动作行 %s 笔）——下一张单按它起算时，手里真正有多少只取决于券商成交。"
                % (base.get("arrival_actions") if base.get("arrival_actions") is not None
                   else 0))
        add("")
    holds = row.get("holdings") or []
    if holds:
        add("| 代码 | 手数 | 参考价 | 金额 |")
        add("|---|---|---|---|")
        for h in holds:
            add("| %s | %s | %s | ￥%s |" % (
                h.get("symbol"), format(h.get("lots") or 0, ","), h.get("price"),
                format(h.get("amount_cny") or 0.0, ",.0f")))
        add("")
    unexp = ps.get("unexplained_total_cny") or 0.0
    unpriced = ps.get("unexplained_unpriced_rows") or 0
    if unexp or unpriced:
        add("- **这张票的换仓行只印 %s 行、账本有 %s 行**（不是上面那张 5 行建仓表）："
            "差出来的 **￥%s** 是「该卖却没印出来」的份额，照票上的卖出行动作会把这些仓留在账上。"
            % (ps.get("printed_rows"), ps.get("book_rows"), format(unexp, ",.0f")))
        if unpriced:
            add("- 其中 %d 行没有价格，算不进上面这个数——**未定价不是零**。" % unpriced)
    div = ps.get("base_divergence_total_cny") or 0.0
    if div:
        add("- 下一张单从这里起算和从清单起算差 **￥%s**：`%s` 那一步是从账本读的，不是从上一张纸读的。"
            % (format(div, ",.0f"), ps.get("ledger_action") or "kept"))
    rp = ps.get("replay") or {}
    if rp.get("bars"):
        add("- 从 %s 起 %d 根 bar 自己走了一遍：持仓端 %+.2f%%、现金腿利息 ￥%s，"
            "两段加起来与净值恒等（%s）。"
            % (rp.get("start_bar"), rp.get("bars"), 100.0 * (rp.get("legs_ret") or 0.0),
               format(rp.get("cash_interest_cny") or 0.0, ",.2f"),
               "成立" if rp.get("identity_holds") else "**不成立**"))
        if not rp.get("identity_holds"):
            add("- **恒等不成立**：这张账本自己的两半加不回净值，下面的读数不能当账。")
    ac = ps.get("accrual") or {}
    if ac:
        if ac.get("status") == "NO_NEW_BAR":
            add("- 现金腿利息：**今天没有新 bar，还没有新的利息入账**——这不是「利息为零」，"
                "是账只记到 %s。" % (ac.get("from_bar") or "—"))
        elif ac.get("rows"):
            last = ac.get("last") or {}
            add("- 现金腿利息：本 bar 入账 %s 行，最新 ￥%s（利率面板停在 %s，最新 %s%%）。"
                % (ac.get("rows"), format((last or {}).get("interest_cny") or 0.0, ",.2f"),
                   ac.get("rate_latest_bar") or "—", ac.get("rate_latest")))
        if ac.get("rf_missing_bars"):
            add("- 有 %d 根 bar 的利率缺失，那几段现金腿按 0 记——**不是真的没利息**。"
                % ac["rf_missing_bars"])
    eb = ps.get("engine_book") or {}
    dv = eb.get("divergence") or {}
    if dv.get("notional_gap_cny"):
        add("- 与引擎账（`%s`）差 %s 个 k 点 = ￥%s 名义额：这本账按额度裁过，引擎账没裁。"
            % ((eb.get("tail") or {}).get("source") or "engine",
               "%.6f" % (dv.get("k_gap") or 0.0), format(dv["notional_gap_cny"], ",.0f")))
    add("")
    return L


def gap_face(path=GAP_JSON):
    """Is anything visible at the fill worth the one-bar price? (r1226 / E26)

    Single implementation: verdict and arms come from `etf_book_overnight_gap`, which refuses
    to serve a stored sentence whose rows no longer recompute. An absent or drifted face reads
    as "cannot verify here" -- never as a clean negative."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_overnight_gap as _GP
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        doc = _GP.read_published(path) if os.path.exists(path) else None
        if doc is None:
            return {"status": "absent", "artifact": path, "verdict": None,
                    "detail": "no artifact"}
        # r1661: check() narrates its receipt to stdout; this reader wants only the exit
        # code (same defect as causal_rebuild/underwater, found a third time by an actual
        # run -- the reader probe alone missed it because build() passes another path).
        _receipt = io.StringIO()
        with contextlib.redirect_stdout(_receipt):
            _rc = _GP.check(path)
        if _rc != 0:
            return {"status": "drifted", "artifact": path, "verdict": doc.get("verdict"),
                    "detail": "the verdict no longer recomputes from its own rows"}
        doc["status"] = "ok"
        doc["artifact"] = path
        return doc
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def causal_rebuild_face(path=CAUSAL_REBUILD_JSON):
    """Can the one-bar price be earned back by a causal rule? (r1224 / E341)

    The table tells the reader to size off the declared arm. The next question a reader has
    is whether that 1.14pp can be rebuilt -- average the causal score, trade less, win part of
    it back. This face prices that question and prints the answer, including when the answer
    is no: a negative result the operator can see is worth more than a silence he has to
    interpret."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_causal_rebuild as _CR
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        doc = _CR.read_published(path) if os.path.exists(path) else None
        if doc is None:
            return {"status": "absent", "artifact": path, "verdict": None,
                    "detail": "no artifact"}
        # r1661: check() prints its own JSON receipt; this reader only wants the exit code.
        # A reader that writes to stdout is not a reader -- the page's stdout is its one-line
        # summary, and the smoke leg quotes that line as the leg's detail.
        _receipt = io.StringIO()
        with contextlib.redirect_stdout(_receipt):
            _rc = _CR.check(path)
        if _rc != 0:
            return {"status": "drifted", "artifact": path, "verdict": doc.get("verdict"),
                    "detail": "the verdict no longer recomputes from its own rows"}
        doc["status"] = "ok"
        doc["artifact"] = path
        return doc
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def research_arc_face():
    """这三个问题已经问过几遍、每遍花掉多少（r1228 / E25+E26+E27 合订）

    Single implementation: `etf_book_production.research_exhaustion()` owns the roll-up, so
    the card and this page cannot drift into two opinions about whether the book has been
    interrogated. The page printed E25 and E26 in their own sections but never E27, and never
    said the three add up to "no lever" -- which left the reader free to ask a fourth time.
    A face that does not read makes the whole answer CANNOT_VERIFY: an absence is not a no."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_production as _P
        return _P.research_exhaustion()
    except Exception as exc:                                    # noqa: BLE001
        return {"verdict": "CANNOT_VERIFY", "rows": [], "missing": ["reader"],
                "levers": [], "cutoffs": [],
                "detail": "reader failed (%s)" % str(exc)[:120]}


def research_arc_block(rx):
    """What each of the three asks cost, and what the three together authorize (r1228).

    Factored out so a selftest can feed it a closed / open / unreadable face. The case
    labels are presentation only; every number and every state is read from the payloads."""
    L = []
    add = L.append
    add("## 这三个数字已经被问过三遍，答案都是「不值」")
    add("")
    rx = rx or {}
    rows = [r for r in (rx.get("rows") or []) if r.get("readable")]
    _zh = {"E25": "收盘后多出来那一 bar 的信息，能不能用因果规则赚回来",
           "E26": "决策收盘到成交开盘之间的隔夜跳空，值不值那 1.14pp",
           "E27": "把同一笔调仓摊到 k 个连续开盘上买，能不能省钱或多赚"}
    _state = {"IRRECOVERABLE": "捡不回来", "NO_GAP_EDGE": "不够线",
              "MIXED_ACROSS_PHASES": "全窗有、四个相位只部分赢",
              "NO_SLICING_EDGE": "没有边际"}
    if not rows:
        add("这一页读不到那三份研究面，所以**无从判断**它们问过没有——读不出来不是「没问过」，"
            "也不是「问了没用」。缺：%s。"
            % ", ".join((rx.get("missing") or ["未知"]) if isinstance(rx.get("missing"), list)
                        else [str(rx.get("missing"))]))
        add("")
        return L
    add("| 案例 | 问的是什么 | 判词 | 最好的臂 | 最多赚回 | 可采纳臂 |")
    add("|---|---|---|---|---|---|")
    for r in rows:
        add("| %s | %s | %s（`%s`） | `%s` | %+.2f pp/年 | %d |"
            % (r.get("case"), _zh.get(r.get("case")) or r.get("question"),
               (_state.get(r.get("state")) or "未命名判词"), r.get("state"),
               r.get("best_arm"), r.get("best_pp") or 0.0,
               len(r.get("admissible") or [])))
    add("")
    if rx.get("verdict") == "CLOSED":
        add("- **三问皆负**：三个都跑过、三个都没出可采纳的臂。所以说清一件事——印出来的数"
            "和真能下单的数之间的那道缝，**不是**靠平滑打分、不靠隔夜跳空、也不靠把成交摊薄能补回来的。")
        add("- 这句话的边界也要说清：它**不是**「这本书没有别的招」，而是「这三条不赚钱」。"
            "下一条线索得从别处来，不能从这个规则自己的机械里再挖第四遍。")
    elif rx.get("verdict") == "OPEN_LEVER":
        add("- **有一条臂过了自己的预注册门槛**：%s。它**还没被采纳**——这一页的数字仍按声明口径印，"
            "要不要换由另一张决策件定。" % "、".join("`%s`" % a for a in (rx.get("levers") or [])))
    else:
        add("- **不能称为「问完了」**：有 %d 个案例这一次没读到，那几问在这里仍是悬的。"
            % len(rx.get("missing") or []))
    add("")
    if rx.get("cutoffs"):
        add("> 三份证据的截止日：%s；预注册件与判据都在各自的 `research/CASE_PREREG_*.md`。"
            % "、".join(str(c) for c in rx["cutoffs"]))
        add("")
    return L


def underwater_face(path=UNDERWATER_JSON):
    """How long does the money sit under water before it comes back? (r1231 / E346)

    Every face on this page answers "how much" (CAGR) or "how deep" (max drawdown).
    None answered "how long", and that is the question a person holding the book asks.
    The producer publishes it censored-aware: an entry that has not healed on the last
    bar is reported as *still under water*, never scored as 0 bars -- counting it as 0
    would make the record look faster than it is (r1261 lineage: an empty measurement
    written as a good reading).

    This face only reads. A payload whose verdict no longer recomputes is refused
    rather than printed."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    if not os.path.exists(path):
        return {"status": "absent", "artifact": _rel(path, ROOT), "verdict": None,
                "detail": "no artifact"}
    try:
        import etf_book_underwater as _UW
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        # the producer's check narrates to stdout; this face must not pollute the page's run
        with contextlib.redirect_stdout(io.StringIO()):
            _rc = _UW.check(path)
        if _rc != 0:
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "verdict": doc.get("verdict"),
                    "detail": "the verdict no longer recomputes from its own rows"}
        doc["status"] = "ok"
        doc["artifact"] = _rel(path, ROOT).replace("\\", "/")
        return doc
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT), "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def underwater_block(u):
    """How long the worst start had to wait -- and what the sample can promise (r1231).

    Factored out like the other blocks so a selftest can feed an absent / drifted / ok
    face. Two rules are printed, not merely obeyed: a censored entry is named as still
    under water (never 0 bars), and a 3-year "almost never loses" over a sample that
    begins in 2020 is a property of that sample, not a promise about the future."""
    L = []
    add = L.append
    add("## 这笔钱真要等多久才能回本")
    add("")
    u = u or {}
    if u.get("status") != "ok":
        add("这一页没拿到时长读数（`%s`，状态 `%s`）：%s。所以**这里无法回答**「最坏要等多久」"
            "——读不出来不等于「很快就回本」。"
            % (str(u.get("artifact") or "results/etf_book_underwater.json").replace(os.sep, "/"),
               u.get("status") or "unknown",
               u.get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    rec = u.get("recovery") or {}
    uw = u.get("underwater") or {}
    fw = u.get("forward") or {}
    add("上面所有格子说的都是「赚多少」和「跌多深」，没说过**要等多久**。同一本账，按你入场的日子"
        "算回本要多少根 bar（%s 至 %s，共 %d 根）："
        % (u.get("first_bar"), u.get("last_bar"), int(u.get("bars") or 0)))
    add("")
    add("| 读法 | 数字 |")
    add("|---|---|")
    we = rec.get("worst_entry") or {}
    if we.get("recovered_bar"):
        add("| 最坏的一笔入场（买在峰值 %s） | **%d 个交易日**后才回本（%s） |"
            % (str(we.get("entry_bar") or "")[:10], int(we.get("bars") or 0),
               str(we.get("recovered_bar"))[:10]))
    elif we:
        add("| 最坏的一笔入场（买在峰值 %s） | **仍未回本**，已在水下 %d 个交易日 |"
            % (str(we.get("entry_bar") or "")[:10], int(we.get("bars") or 0)))
    if rec.get("median_bars") is not None:
        add("| 中位 | %.0f 个交易日 |" % rec["median_bars"])
    if rec.get("p90_bars") is not None:
        add("| 九成入场点 | %.0f 个交易日内回本 |" % rec["p90_bars"])
    if rec.get("censored"):
        add("| 到最后一根 bar 仍未回本 | %d 个入场点（%.2f%%）——按「仍未回本」记，**不记 0** |"
            % (int(rec["censored"]), 100.0 * (rec.get("censored_share") or 0.0)))
    add("")
    lg = uw.get("longest") or {}
    if lg.get("bars_underwater") is not None:
        add("- 最长的一段水下：%s 见顶 → %s 见谷（%+.2f%%）→ %s 回本，水下 **%d 个交易日**；"
            "全史 %d 段里 %d 段愈合、%d 段到末 bar 仍在水下。"
            % (str(lg.get("peak_bar") or "")[:10], str(lg.get("trough_bar") or "")[:10],
               100.0 * (lg.get("trough_dd") or 0.0), str(lg.get("recover_bar") or "")[:10],
               int(lg.get("bars_underwater") or 0), int(uw.get("episodes") or 0),
               int(uw.get("healed") or 0), int(uw.get("never_healed") or 0)))
    horizon_rows = []
    for h in ("1y", "2y", "3y"):
        b = fw.get(h) or {}
        if b.get("min") is None:
            continue
        horizon_rows.append("| 持有 %s | %+.2f%% | %+.2f%% | %.2f%% |"
                            % (h, 100.0 * b["min"], 100.0 * (b.get("p50") or 0.0),
                               100.0 * (b.get("share_negative") or 0.0)))
    if horizon_rows:
        add("")
        add("| 持有期 | 最差一笔年化 | 中位年化 | 亏钱的入场点占比 |")
        add("|---|---|---|---|")
        L.extend(horizon_rows)
        add("")
        add("边界要一起读：长持有期「几乎没有亏钱的入场点」是**这段样本的性质**——样本从 %s 才开始，"
            "此后几年以上升为主。它不是「拿满就不会亏」的承诺，也不能外推到更长的持有期。"
            % u.get("first_bar"))
    add("")
    add("> 时长面：`%s` ｜ 证据截止 %s ｜ 定义：水下=严格低于历史峰值，回本日不计入；"
        "末 bar 未愈合的入场点按「仍未回本」披露，不参与分布。"
        % (u.get("artifact"), u.get("evidence_cutoff")))
    add("")
    return L


def sample_window_face(path=SPANNING_PRE2020_JSON, grid_path=PRE2020_JSON):
    """Where do the numbers on this page come from -- which window, which universe? (r1233)

    Everything printed above is measured on 2020-01 onwards, i.e. on the ETF boom. The card
    already ran the same shipment rule on the 193 ETFs that existed before that window and
    reports that no intercept survives; this page never said so, which let a reader size a
    position believing the numbers are the rule's level rather than the window's property.

    Reads only. The payload's own verdict is cross-checked against the numbers it publishes:
    "no intercept survives" must mean every published t is below 2, and a payload whose words
    disagree with its own rows is refused (drifted) instead of printed."""
    if not os.path.exists(path):
        return {"status": "absent", "artifact": _rel(path, ROOT), "detail": "no artifact"}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        arms = doc.get("arms") or {}
        rows = []
        for key in ("single", "staggered"):
            arm = arms.get(key) or {}
            full = arm.get("full") or {}
            oos = arm.get("oos") or {}
            st = arm.get("stats") or {}
            if full.get("alpha_t") is None:
                continue
            rows.append({"arm": key,
                         "window": arm.get("window"),
                         "cagr": st.get("cagr"), "sharpe": st.get("sharpe"),
                         "maxdd": st.get("maxdd"), "vol": st.get("vol"),
                         "alpha_annual": full.get("alpha_annual"),
                         "alpha_t": full.get("alpha_t"),
                         "oos_alpha_annual": oos.get("alpha_annual"),
                         "oos_alpha_t": oos.get("alpha_t"),
                         "n_obs": full.get("n_obs")})
        if not rows:
            return {"status": "unreadable", "artifact": _rel(path, ROOT),
                    "detail": "no arm publishes an intercept test"}
        ts = [abs(float(r["alpha_t"])) for r in rows]
        survives = any(t >= 2.0 for t in ts)
        claimed_none = "no intercept survives" in (doc.get("verdict") or "").lower()
        # the words and the rows must agree; when they do not, the page has no basis to pick one
        if survives == claimed_none:
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the published verdict disagrees with its own t statistics",
                    "t_abs": ts, "verdict": doc.get("verdict")}
        grid = None
        page_window = None
        if os.path.exists(grid_path):
            try:
                with open(grid_path, encoding="utf-8") as fh:
                    gd = json.load(fh)
                prim = ((gd.get("grid") or {}).get("primary")) or "N5_R20"
                cell = None
                blocks = gd.get("cells") or {}
                # the post-period block IS the window every number on this page lives in;
                # read it in its own pass so the 2015 cell lookup cannot short-circuit it
                for key, block in blocks.items():
                    if key.startswith("C_") and block.get("start") and block.get("end"):
                        page_window = [block.get("start"), block.get("end")]
                        break
                for block in blocks.values():
                    if (block.get("start"), block.get("end")) == ("2015-01-01", "2019-12-31"):
                        cell = (block.get("cells") or {}).get(prim)
                        if cell:
                            grid = {"primary": prim, "start": block.get("start"),
                                    "end": block.get("end"),
                                    "book_cagr": (cell.get("book") or {}).get("cagr"),
                                    "ew_cagr": (cell.get("ew") or {}).get("cagr"),
                                    "excess_pp": cell.get("excess_cagr_pp"),
                                    "p_value": (cell.get("null") or {}).get("p_value"),
                                    "n_iter": (cell.get("null") or {}).get("n_iter"),
                                    "universe": block.get("universe_size"),
                                    "cost_bp": gd.get("cost_bp_per_side"),
                                    "cutoff": gd.get("evidence_cutoff")}
                            break
                # r1636: the same pre-2020 names measured AFTER the window. Without this
                # pair, "the rule fails before 2020" cannot be told apart from "the rule
                # only works on ETFs listed after 2020" -- two different claims about the
                # same negative, and the page prints only one of them.
                _pre_uni = (grid or {}).get("universe")
                if _pre_uni:
                    for block in blocks.values():
                        if (block.get("start") == "2020-01-01"
                                and block.get("universe_size") == _pre_uni):
                            cell = (block.get("cells") or {}).get(prim)
                            if cell:
                                grid_post = {"primary": prim, "start": block.get("start"),
                                             "end": block.get("end"),
                                             "book_cagr": (cell.get("book") or {}).get("cagr"),
                                             "ew_cagr": (cell.get("ew") or {}).get("cagr"),
                                             "excess_pp": cell.get("excess_cagr_pp"),
                                             "p_value": (cell.get("null") or {}).get("p_value"),
                                             "n_iter": (cell.get("null") or {}).get("n_iter"),
                                             "universe": block.get("universe_size"),
                                             "cost_bp": gd.get("cost_bp_per_side")}
                                break
            except Exception:                                   # noqa: BLE001
                grid = None
                grid_post = None
        return {"status": "ok", "artifact": _rel(path, ROOT).replace("\\", "/"),
                "window": doc.get("window"), "universe": doc.get("universe") or {},
                "config": doc.get("config") or {}, "rows": rows,
                "verdict": doc.get("verdict"), "survives": survives,
                "t_abs_max": max(ts), "grid": grid, "grid_post": grid_post,
                "page_window": page_window,
                "caveats": doc.get("caveats") or [],
                "evidence_cutoff": (grid or {}).get("cutoff")}
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT),
                "detail": "reading failed (%s)" % str(exc)[:120]}


def sample_window_block(sw):
    """The page's numbers belong to a window -- say which one, and what happens outside it.

    Factored out so a selftest can feed an absent / drifted / ok face. The label ("clears /
    does not clear") is derived from the published t statistics, never from the prose."""
    L = []
    add = L.append
    add("## 这些号码是从哪一段行情里长出来的")
    add("")
    sw = sw or {}
    if sw.get("status") != "ok":
        add("这一页没拿到跨窗口检验（`%s`，状态 `%s`）：%s。所以**这里无法回答**「换个时段还成不成」"
            "——读不出来不等于「跨时段也成立」。"
            % (str(sw.get("artifact") or "results/etf_book_spanning_pre2020.json").replace(os.sep, "/"),
               sw.get("status") or "unknown",
               sw.get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    uni = sw.get("universe") or {}
    cfg = sw.get("config") or {}
    win = sw.get("window") or ["?", "?"]
    pw = sw.get("page_window") or [None, None]
    _page_win = ("%s 至 %s" % (pw[0], pw[1])) if (pw[0] and pw[1]) else "2020 年以后"
    add("上面每一格都是 **%s** 这段行情里量出来的。同一套要发货的规则（%s 名 / %s 日 / %s%% 波动目标 / 单边 %s bp）"
        "跑到那之前就已经上市的 **%s 只** ETF 上、%s 至 %s："
        % (_page_win, cfg.get("n_hold"), cfg.get("rebal"),
           (round((cfg.get("vol_target") or 0.0) * 100, 2)), cfg.get("cost_bp_per_side"),
           uni.get("U_pre"), win[0], win[1]))
    add("")
    add("| 这条规则的跑法 | 年化 | 夏普 | 最大回撤 | 摊到「黄金/纳指/沪深300/债券」之后还剩 |")
    add("|---|---|---|---|---|")
    names = {"single": "一条序列（本页这种）", "staggered": "分成 %s 段错开建仓" % (cfg.get("stagger") or {}).get("n_total")}
    for r in sw.get("rows") or []:
        add("| %s | %+.2f%% | %.2f | %+.2f%% | %+.2f%%/年（t=%.2f） |"
            % (names.get(r.get("arm"), r.get("arm")),
               100.0 * (r.get("cagr") or 0.0), r.get("sharpe") or 0.0,
               100.0 * (r.get("maxdd") or 0.0),
               100.0 * (r.get("alpha_annual") or 0.0), r.get("alpha_t") or 0.0))
    add("")
    add("同一批数据，切成「前三年拟合、后两年检验」：%s。"
        % "；".join("%s %+.2f%%/年（t=%.2f）"
                   % (names.get(r.get("arm"), r.get("arm")),
                      100.0 * (r.get("oos_alpha_annual") or 0.0), r.get("oos_alpha_t") or 0.0)
                   for r in (sw.get("rows") or [])))
    add("")
    g = sw.get("grid") or {}
    if g.get("book_cagr") is not None:
        _cost = ("、单边 %s bp" % g["cost_bp"]) if g.get("cost_bp") is not None else ""
        _niter = ("随机置换 %s 次的 " % g["n_iter"]) if g.get("n_iter") is not None else ""
        add("换一种跑法（%s 名、不加波动覆盖%s）在同一时段：**%+.2f%%/年**，"
            "同期同样的票池等权是 **%+.2f%%/年**（相差 %+.2fpp/年，%sp=%.2f）。"
            % (str(g.get("primary") or "").split("_")[0].lstrip("N"), _cost,
               100.0 * g["book_cagr"],
               100.0 * (g.get("ew_cagr") or 0.0), g.get("excess_pp") or 0.0,
               _niter, g.get("p_value") if g.get("p_value") is not None else float("nan")))
        add("")
    gp = sw.get("grid_post") or {}
    if gp.get("book_cagr") is not None:
        _gpiter = ("随机置换 %s 次的 " % gp["n_iter"]) if gp.get("n_iter") is not None else ""
        add("- **同一批 %s 只老票**，再看 **%s 至 %s** 这一段：**%+.2f%%/年**，"
            "同期同样的票池等权 %+.2f%%/年（相差 %+.2fpp/年，%sp=%.2f）。"
            "所以上面那句不是「只对 2020 年后新上市的票有效」——是同一批票、同一套规则，"
            "换个时段就换了结果；差别在那段行情，不在票池新旧。"
            % (gp.get("universe"), gp.get("start"), gp.get("end"),
               100.0 * gp["book_cagr"], 100.0 * (gp.get("ew_cagr") or 0.0),
               gp.get("excess_pp") or 0.0, _gpiter,
               gp.get("p_value") if gp.get("p_value") is not None else float("nan")))
        add("")
    if sw.get("survives"):
        add("- 上面那条 t 的读数**过线了**：换个时段这套规则仍与一个固定配比有所区别。"
            "但样本只有 %s 至 %s 这 %d 根 bar，仍不是「未来的承诺」。"
            % (win[0], win[1], max((r.get("n_obs") or 0) for r in (sw.get("rows") or [])) or 0))
    else:
        add("- 两条跑法的 t 都在 **%.2f 以下**：换个时段，这套规则**跟一个固定的四资产配比分不开**。"
            "所以上面那些数字是 **2020 之后这段行情** 的性质，不是这套规则的水平——"
            "买它等于押「这段行情还会再来」，不是买一个跨时段验证过的超额。" % sw.get("t_abs_max", 0.0))
    add("")
    for c in (sw.get("caveats") or [])[:2]:
        add("- 证据件原话（未改写，避免第二套措辞）：%s" % c)
    add("")
    add("> 跨窗口面：`%s` ｜ 窗口 %s ~ %s ｜ 票池 %s 只（2020 前已上市）"
        % (sw.get("artifact"), win[0], win[1], uni.get("U_pre")))
    add("")
    return L


def universe_lock_face(path=UNIVERSE_LOCK_JSON):
    """Was this book runnable in 2020, or does its return depend on funds listed since? (r1235)

    Every headline on this page is earned on today's universe. A third of those funds did not
    exist when the window opened, and 11 of the 12 names in the book in force were listed
    after it. This face answers the reader's question ("could I have bought this?") with the
    locked-universe run: same cell, same fill, universe frozen on the window's first day.

    Reads only, and re-derives the verdict from the payload's own rows through the face's
    single implementation (import, never a second copy). A payload whose control arms no
    longer reproduce the published headline is REFUSED rather than printed -- the lock numbers
    are meaningless if they were priced on a different book.
    """
    if not os.path.exists(path):
        return {"status": "absent", "artifact": _rel(path, ROOT), "detail": "no artifact"}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        rows = doc.get("phase_rows") or []
        summary = doc.get("summary") or {}
        control = doc.get("control") or {}
        if not rows or not summary:
            return {"status": "unreadable", "artifact": _rel(path, ROOT),
                    "detail": "no phase rows"}
        if not (control.get("ok") and all(v.get("ok")
                                         for v in (control.get("arms") or {}).values())):
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the control arms no longer reproduce the published headline",
                    "control": control}
        import etf_book_universe_lock as UL
        recomputed = UL.verdict_from_summary(UL._summarise(rows))
        if summary.get("verdict") != recomputed:
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the published verdict disagrees with its own rows",
                    "verdict": summary.get("verdict"), "recomputed": recomputed}
        lock_key = "lock_%s" % (doc.get("criteria") or {}).get("headline_lock", "")
        phases = []
        for r in rows:
            lk = r.get(lock_key) or {}
            phases.append({"phase": r.get("phase"), "start": r.get("phase_start"),
                           "unlocked": (r.get("unlocked") or {}).get("cagr"),
                           "locked": lk.get("cagr"), "delta_pp": r.get("delta_pp")})
        return {"status": "ok", "artifact": _rel(path, ROOT),
                "evidence_cutoff": doc.get("evidence_cutoff"),
                "verdict": summary.get("verdict"),
                "delta_mean_pp": summary.get("delta_mean_pp"),
                "delta_min_pp": summary.get("delta_min_pp"),
                "delta_max_pp": summary.get("delta_max_pp"),
                "phases_lock_costs": summary.get("phases_lock_costs"),
                "phases": phases,
                "lock_date": (doc.get("criteria") or {}).get("headline_lock"),
                "full_n": ((doc.get("panel") or {}).get("columns")),
                "locked_n": (rows[0].get("locked_n") if rows else None),
                "ladder": doc.get("ladder") or [],
                "picks": doc.get("picks") or {},
                "control": control,
                "tol_pp": (doc.get("criteria") or {}).get("tol_pp")}
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT), "detail": repr(exc)}


def universe_lock_block(ul, page_day=None):
    # r1670: "today's N funds" is a promise about a date, and on a Saturday the page's own
    # day is not the bar those funds were counted on. The face carries its evidence_cutoff,
    # so the sentence borrows day_word's single implementation instead of holding a fifth
    # copy of the three lines (r1668 family).
    _as_of = ul.get("evidence_cutoff")
    _now = day_word(page_day, _as_of)
    _now_adj = day_word_adj(page_day, _as_of)
    L = []
    if ul.get("status") != "ok":
        L.append("## 2020 年能不能真的跑这本书？")
        L.append("")
        L.append("**这一问现在答不了。** 证据件缺席或已经对不上自己的行（%s）。"
                 % (ul.get("detail") or ul.get("status")))
        L.append("")
        return L
    pk = ul.get("picks") or {}
    L.append("## 2020 年能不能真的跑这本书？")
    L.append("")
    L.append("上面每个数都是在**%s %s 只基金**上算出来的；这些基金里有一部分在窗口开始时"
             "还不存在——%s 在手的 %d 个名字里 **%d 个**是 2020 年以后才上市的。"
             % (_now_adj, ul.get("full_n"), _now, len(pk.get("book_in_force") or []),
                pk.get("book_in_force_listed_after_lock") or 0))
    L.append("")
    L.append("同一格规则、同一种成交，把票池冻结在窗口第一天（%s，%s 只）重跑："
             % (ul.get("lock_date"), ul.get("locked_n")))
    L.append("")
    L.append("| 决策相位起点 | 全票池 | 冻结票池 | 差 |")
    L.append("|---|---|---|---|")
    for p in ul.get("phases") or []:
        L.append("| %s | %.2f%% | %.2f%% | %+.2f pp |"
                 % (p.get("start"), 100.0 * (p.get("unlocked") or 0.0),
                    100.0 * (p.get("locked") or 0.0), p.get("delta_pp") or 0.0))
    L.append("")
    # r1636: the table's first row and the card's headline are the SAME cell priced at two
    # times. When they drift apart the page must say so instead of letting the reader assume
    # either one is exact -- 8.41 vs 8.52 is a republish gap, not an error and not a tie.
    _arm_dec = ((ul.get("control") or {}).get("arms") or {}).get("declared") or {}
    _ph0 = (ul.get("phases") or [{}])[0]
    _pub, _rc0 = _arm_dec.get("published"), _ph0.get("unlocked")
    if _pub is not None and _rc0 is not None:
        _gap_pp = abs(_rc0 - _pub) * 100.0
        if _gap_pp >= 0.01:
            L.append("- 上表第一行（不冻结、%s 起）是 **%.2f%%/年**，卡片上同一格印的是 **%.2f%%/年**——"
                     "差 **%.2f pp**，在面自己的 %.2f pp 容差内。两个数都真：一个按本面 %s 重算，"
                     "一个按卡片发布时点；别把其中任何一个当成精确值。"
                     % (_ph0.get("start"), 100.0 * _rc0, 100.0 * _pub, _gap_pp,
                        ul.get("tol_pp") or 0.0, _now))
            L.append("")
    v = ul.get("verdict")
    mean = ul.get("delta_mean_pp") or 0.0
    if v == "LOCK_COSTS_MONEY":
        L.append("**要动手的钱：** 冻结票池平均少赚 %+.2f pp/年（%d/%d 个相位达到 %.2f pp 线）——"
                 "上面那些数字有一部分是「买到了后来才上市的基金」给的。"
                 % (mean, ul.get("phases_lock_costs") or 0, len(ul.get("phases") or []),
                    ul.get("tol_pp") or 0.0))
    elif v == "UNIVERSE_ROBUST":
        L.append("**跟票池新旧无关：** 冻结票池后平均只差 %+.2f pp/年（四个相位都在 %.2f pp 内）——"
                 "这套规则在 %s 这份名单上能做的事，2020 年那份名单上也能做。"
                 % (mean, ul.get("tol_pp") or 0.0, _now))
    else:
        L.append("**平均为零，但相位之间摆动很大：** 冻结票池平均 %+.2f pp/年，"
                 "单个相位从 %+.2f 到 %+.2f pp——摆幅比这条线测过的任何一个效应都大。"
                 "所以既不能说「靠新基金」，也不能说「完全无关」；"
                 "能确定的是选券需要**票池够宽**，而不是**票池够新**（见下表）。"
                 % (mean, ul.get("delta_min_pp") or 0.0, ul.get("delta_max_pp") or 0.0))
    L.append("")
    lad = ul.get("ladder") or []
    if lad:
        L.append("| 票池冻结在 | 基金数 | 年化 | 夏普 | 最大回撤 |")
        L.append("|---|---|---|---|---|")
        labels = {"unlocked": "不冻结（%s）" % _now}
        for r in lad:
            L.append("| %s | %s | %.2f%% | %.2f | %.2f%% |"
                     % (labels.get(r.get("universe"), r.get("universe")), r.get("n_funds"),
                        100.0 * (r.get("cagr") or 0.0), r.get("sharpe") or 0.0,
                        100.0 * (r.get("maxdd") or 0.0)))
        L.append("")
    if pk.get("pick_slots"):
        L.append("整个窗口 %d 个决策持仓位里，有 %d 个（%.1f%%）落在「窗口内才上市」的名字上；"
                 "在手的这一本（决策日 %s）里 %d/%d 属于这一类。"
                 % (pk.get("pick_slots"), pk.get("slots_listed_after_lock") or 0,
                    100.0 * (pk.get("share_listed_after_lock") or 0.0),
                    pk.get("book_in_force_date"),
                    pk.get("book_in_force_listed_after_lock") or 0,
                    len(pk.get("book_in_force") or [])))
        L.append("")
    L.append("> 跨窗口面：`%s` ｜ 证据截止 %s ｜ 控制闸：本面先在卡片自己的两条臂上复现"
             "（as coded 与 declared fill 各差 0.00 pp）才引用任何冻结数。"
             % (str(ul.get("artifact") or "results/etf_book_universe_lock.json").replace(os.sep, "/"),
                ul.get("evidence_cutoff")))
    L.append("")
    return L


def entry_gate_face(path=ENTRY_GATE_JSON):
    """The universe is chosen by one number. Is it a result, or an inheritance? (r1247)

    Every name this book may buy cleared a single cut -- median 20-day turnover >= 20M CNY --
    and that cut was never swept inside the book, so nobody could say whether it is measured
    or just copied. The face that swept it (scripts/etf_book_entry_gate.py, its own selftest)
    is consumed here, not re-run: the verdict is re-derived from the payload's own rows and
    its own control arm through the face's single implementation. A payload whose shipped arm
    no longer reproduces the card's published cell, or whose stored verdict disagrees with its
    own six rows, is REFUSED -- a plateau claim priced on a different book is worse than none.

    The two axes are kept apart on purpose: the same knob buys ±0.2pp of return and it also
    sets how many names the book may hold. Reporting only the first hides the second.
    """
    if not os.path.exists(path):
        return {"status": "absent", "artifact": _rel(path, ROOT), "detail": "no artifact"}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        rows = doc.get("rows") or []
        control = doc.get("control") or {}
        cfg = doc.get("config") or {}
        stored = doc.get("verdict") or {}
        if len(rows) < 3:
            return {"status": "unreadable", "artifact": _rel(path, ROOT),
                    "detail": "fewer than three priced gates"}
        if control.get("delta_pp") is None:
            return {"status": "drifted", "artifact": _rel(path, ROOT), "control": control,
                    "detail": "no control arm, so a sweep of the cut is not a statement "
                              "about this book"}
        tol = float(control.get("tol_pp") or 0.0)
        if abs(float(control["delta_pp"])) > tol:
            return {"status": "drifted", "artifact": _rel(path, ROOT), "control": control,
                    "detail": "the shipped arm misses the published cell by %.3fpp "
                              "(tolerance %.2fpp)" % (float(control["delta_pp"]), tol)}
        import etf_book_entry_gate as _EG
        recomputed = _EG.classify(
            rows, control_delta_pp=control.get("delta_pp"),
            universe_delta=cfg.get("universe_delta_names"))
        if stored.get("verdict") != recomputed.get("verdict"):
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the published verdict disagrees with its own rows",
                    "verdict": stored.get("verdict"),
                    "recomputed": recomputed.get("verdict")}
        gates = []
        for r in rows:
            if r.get("cagr") is None or r.get("error"):
                continue
            gates.append({"gate_m": r.get("min_amt_m"),
                          "gate_cny": r.get("min_amt_cny"),
                          "cagr": float(r.get("cagr")),
                          "sharpe": r.get("sharpe"),
                          "maxdd": r.get("maxdd"),
                          "median_names": r.get("median"),
                          # r1753: the same row already carries the thin day. A reader who
                          # only hears the median cannot tell how close the pool ever came
                          # to starving the book's own seat count.
                          "min_names": r.get("min"),
                          "max_names": r.get("max"),
                          "turnover": r.get("turnover_per_decision"),
                          "delta_pp": (stored.get("deltas_pp") or {}).get(
                              str(int(r.get("min_amt_cny") or 0)))})
        if len(gates) < 3:
            return {"status": "unreadable", "artifact": _rel(path, ROOT),
                    "detail": "fewer than three gates could be priced"}
        widths = [g["median_names"] for g in gates if g["median_names"] is not None]
        widest, narrowest = (max(widths), min(widths)) if widths else (None, None)
        # r1753: the width axis is what the ticket's seat count is actually measured
        # against. Carry the shipped rung's own thin day, plus the thinnest day any rung
        # ever saw, so "how many names could this book hold" is a read, not a re-derivation.
        _shipped = next((g for g in gates
                         if (doc.get("rule") or {}).get("shipped_cny") is not None
                         and float(g.get("gate_cny") or 0.0)
                         == float((doc.get("rule") or {}).get("shipped_cny"))), None)
        _thin = [g["min_names"] for g in gates if g.get("min_names") is not None]
        near = stored.get("near_deltas_pp") or []
        return {"status": "ok", "artifact": _rel(path, ROOT),
                "evidence_cutoff": doc.get("evidence_cutoff"),
                "panel_last_bar": doc.get("panel_last_bar"),
                "verdict": recomputed.get("verdict"),
                "sentence": recomputed.get("sentence"),
                "shipped_cny": (doc.get("rule") or {}).get("shipped_cny"),
                "tol_pp": (doc.get("rule") or {}).get("tol_pp"),
                "near_max_pp": (max(abs(float(d)) for d in near) if near else None),
                "best_delta_pp": stored.get("best_delta_pp"),
                "gates": gates,
                "widest_names": widest, "narrowest_names": narrowest,
                "width_ratio": (float(widest) / float(narrowest)
                                if widest and narrowest else None),
                "shipped_median_names": (_shipped or {}).get("median_names"),
                "shipped_min_names": (_shipped or {}).get("min_names"),
                "thinnest_day_names": (min(_thin) if _thin else None),
                "universe_measured": cfg.get("universe_measured"),
                "universe_published": cfg.get("universe_published"),
                "control": control}
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT), "detail": repr(exc)}


def _seat_alarm_reach_face():
    """r1758: 最薄那一天是哪一天、它是不是暖机边界（r1757 的可达面）。

    票面上「最薄的一天也还有 51 只」这句话里，51 没说是哪一天，也没说那一天是这本书开机
    的第一根 bar。这两个事实在 results/etf_book_seat_alarm_reach.json 里；本函数只读它，
    不在这里重算任何一天的名数（r1282/r1745 族：消费者不许从发布件重新推导一遍就当核验）。
    """
    p = os.path.join(ROOT, "results", "etf_book_seat_alarm_reach.json")
    if not os.path.exists(p):
        return None
    try:
        return _load(p)
    except (OSError, ValueError):
        return None


def seat_alarm_date_md(thin, reach="auto"):
    """r1758: 「最薄那天是哪一天」——三种状态三种话，没有一种拿别的数顶替。

    面在且对得上代 -> 印日期；若可达面说它坐在暖机边界上，连同运行期最薄的数一起印；
    面在但那天与本页的入场闸面不同 -> 两个面不同代，不印日期；面缺席 -> 明写没有这一问。
    """
    if reach == "auto":
        reach = _seat_alarm_reach_face()
    if not reach:
        return "（最薄那一天是哪一天、它是不是暖机边界，这张面没有给。）"
    row = reach.get("shipped_row") or {}
    face_thin = row.get("thin")
    day = row.get("thin_date")
    if face_thin is None or day is None:
        return "（最薄那一天是哪一天，可达面里没有这个数，本页不猜。）"
    try:
        same = thin is not None and int(face_thin) == int(thin)
    except (TypeError, ValueError):
        same = False
    if not same:
        return ("（最薄那一天是哪一天：可达面说的是 %s 只、本页的入场闸面写 %s 只——两个面不同代，"
                "本页不印日期。）" % (face_thin, thin))
    edge = reach.get("edge_reading") or {}
    if edge.get("thin_is_warmup_edge"):
        return ("那天是 **%s**——这个窗口的第一根 bar（面板刚够历史长度的暖机边界）；去掉前 %s 根，"
                "运行期最薄是 **%s 只（%s）**。所以这个数量的是开机那一瞬间，不是风险。"
                % (str(day)[:10], edge.get("warmup_edge_bars"),
                   edge.get("core_thin"), str(edge.get("core_thin_date") or "")[:10]))
    return "那天是 **%s**。" % str(day)[:10]


def entry_gate_seats_md(eg, seats, reach="auto"):
    """r1753: 「这道闸够这本书装几只」——把宽度那一轴换算成位置数。

    宽度那句话说的是「池子里有几只可挑」，读者要的是「我这本 5 个位置够不够装」。
    两个数都在同一张面上（shipped 那一档的中位数与它自己最薄的一天），这里只做换算，
    不重算任何一只票；缺最薄日就只按中位说，并明写按中位算的倍数只会偏高（E664 族）。
    """
    if not seats:
        return []
    eg = eg or {}
    med = eg.get("shipped_median_names")
    thin = eg.get("shipped_min_names")
    try:
        n_seats = int(seats)
    except (TypeError, ValueError):
        return []
    if med is None and thin is None:
        return ["- **换成你能装几只（r1753）**：这张面上没有可选名数的分布，所以「%d 个位置够不够装」"
                "这一问答不了——中位数不是最薄的那天，本页不拿它顶替。" % n_seats]
    gate_m = (float(eg.get("shipped_cny") or 0.0)) / 1e6
    if thin is not None and int(thin) > 0:
        thin = int(thin)
        head = ("- **换成你能装几只（r1753）**：这本书现在开 **%d 个位置**，而 %gM 这一档历史上"
                "中位 **%d 只**可挑、**最薄的一天也还有 %d 只**。"
                % (n_seats, gate_m, int(med or 0), thin))
        # r1755: 「最薄那天是 10.2 倍」是余量不是判定。最薄日压到座位线以下时，读者必须看到
        # 缺几只、那天最多能装几只。这段判定的唯一实现放在本模块，票面从这里取（禁第二份）。
        if thin < n_seats:
            return [head + ("**⚠ 池子告警（r1755）**：最薄那天只有 **%d 只**，比这本书的 **%d 个位置**"
                            "还少 **%d 只**——那一天这本书装不满，最多装 %d 只，剩下的位置只能留"
                            "现金。这道闸在你想装的那一档上已经动过手了。"
                            % (thin, n_seats, n_seats - thin, thin))]
        if thin == n_seats:
            return [head + ("**刚好装满（r1755）**：最薄那天正好 **%d 只**对上 **%d 个位置**，"
                            "余量为零——再少一只，那一天就装不满，没有缓冲。"
                            % (thin, n_seats))]
        return [head + ("最薄那天是这本书位置的 **%.1f 倍**，离座位线还有 **%d 只**缓冲——所以历史上"
                        "没有一天池子比你的座位薄；这道闸要开始限制你，得等最薄日先跌到 **%d 只"
                        "以下**（或者这本书开到 **%d 个位置以上**）。%s"
                        % (float(thin) / float(n_seats), thin - n_seats, n_seats, thin,
                           seat_alarm_date_md(thin, reach)))]
    return ["- **换成你能装几只（r1753）**：这本书现在开 **%d 个位置**，而 %gM 这一档历史上"
            "中位 **%d 只**可挑（%.1f 倍）。**最薄那天的数这张面没有**，所以只说中位——"
            "按最薄日算只会比这个倍数更低，不会更高。"
            % (n_seats, gate_m, int(med or 0), float(med or 0) / float(n_seats))]


def _raise_price_face():
    """r1759: 抬闸的收益代价面（results/etf_book_gate_raise_price.json）。

    可达面只说「要抬到哪一档才会响」，没钱那一轴。这一面把那一档（和中间几档）按同一台
    引擎、两种座位数各定一次价。本函数只读它，不在这里重算任何一档的收益。
    """
    p = os.path.join(ROOT, "results", "etf_book_gate_raise_price.json")
    if not os.path.exists(p):
        return None
    try:
        return _load(p)
    except (OSError, ValueError):
        return None


def raise_price_md(face="auto"):
    """r1759: 「真把闸抬到会响的那一档，一年要付多少」——五态五话，不拿别的数顶替。

    读者读完「要等最薄日跌到 5 只以下」的下一问就是「那就抬啊，抬了会怎样」。这句话在
    r1757 之前只有一句推断（「更高档只会更差」），没定过价。数全从发布面读：
    verdict.cost_pp / shipped_cagr / reachable_cagr / reachable_gate_cny /
    reachable_bars_below_seats，座位数取 config.card_seats（那个臂必须复现已发布申报格）。
    """
    if face == "auto":
        face = _raise_price_face()
    if not face:
        return ["- **真把闸抬上去要付多少（r1759）**：这张面没有给——所以「抬闸会很贵」"
                "这句话本页不印，也不拿别的档位推算一个顶上。"]
    v = face.get("verdict") or {}
    verdict = v.get("verdict")
    seats = (face.get("config") or {}).get("card_seats")
    gate_m = (face.get("reach") or {}).get("gate_m")
    if verdict not in ("RAISE_COSTS_MONEY", "RAISE_EARNS_MORE", "RAISE_IS_FREE_IN_WINDOW"):
        if verdict == "ALARM_STILL_UNREACHABLE":
            return ["- **真把闸抬上去要付多少（r1759）**：可达面说这条梯子上没有会响的那一档，"
                    "所以没有代价可付——这一问在这本书上不成立。"]
        if verdict == "RAISE_UNPRICEABLE":
            return ["- **真把闸抬上去要付多少（r1759）**：会响的那一档在这张面板上定不出价，"
                    "所以抬闸的代价**不等于零**——本页不把它当零。"]
        return ["- **真把闸抬上去要付多少（r1759）**：这张面判不了价（%s），本页不猜。"
                % (verdict or "无判定")]
    shipped = v.get("shipped_cagr")
    reach_c = v.get("reachable_cagr")
    cost = v.get("cost_pp")
    below = v.get("reachable_bars_below_seats")
    try:
        cost_s = "%+.2fpp" % float(cost)
    except (TypeError, ValueError):
        cost_s = "-"
    try:
        pair = "**%.2f%%**（20M 是 **%.2f%%**，%s）" % (float(reach_c) * 100.0,
                                                     float(shipped) * 100.0, cost_s)
    except (TypeError, ValueError):
        pair = "**这一档的年化这张面没有给全**"
    tail = ""
    if below is not None and seats:
        bars = None
        for r in (face.get("rows") or []):
            try:
                if abs(float(r.get("min_amt_cny") or 0.0) - float(
                        v.get("reachable_gate_cny") or 0.0)) < 1.0:
                    bars = (r.get("card") or {}).get("bars")
            except (TypeError, ValueError):
                continue
        if bars:
            tail = ("；而卡臂的 **%d 个位置**里有 **%d/%d** 个决策日连座位都填不满"
                    % (int(seats), int(below), int(bars)))
    verdict_tail = {
        "RAISE_COSTS_MONEY": "所以「告警在这一档不可达」不是缺陷，是这本书买到的容量。",
        "RAISE_EARNS_MORE": "所以「不可达」不能用收益代价来正当化——它只是一个没被检验的假设。",
        "RAISE_IS_FREE_IN_WINDOW": "这条窗口分不出代价，所以也不能拿「会少赚」当理由。",
    }.get(verdict, "")
    return ["- **真把闸抬上去要付多少（r1759）**：告警要能响，门槛得抬到 **%sM**；"
            "那一档这一年 %s%s。%s"
            % ("-" if gate_m is None else ("%g" % float(gate_m)), pair, tail, verdict_tail)]


def _arm_noise_face():
    """r1760: 5 座臂上 20M/100M 两格的厚薄之争（results/etf_book_raise_arm_noise.json）。

    抬闸定价面只说「抬上去少赚 7.16pp」，可它自己的表上 5 座臂 100M 反而高 0.79pp。
    这一面把那个差放进这本书自己的噪声带里量。本函数只读它，不重算任何一档收益。
    """
    p = os.path.join(ROOT, "results", "etf_book_raise_arm_noise.json")
    if not os.path.exists(p):
        return None
    try:
        return _load(p)
    except (OSError, ValueError):
        return None


def arm_noise_md(face="auto"):
    """r1760: 「100M 反而更高」是厚票还是五个位置自己的噪声——五态五话，不借别的数。

    数全从发布面读：verdict.diff_pp / ruler_pp / alpha_gap_pp / gate_low_cagr /
    gate_high_cagr，以及 book_overlap.mean_jaccard。噪声带不在这里算，也不在这里换。
    """
    if face == "auto":
        face = _arm_noise_face()
    if not face:
        return ["- **那条「100M 反而更高」的微笑（r1760）**：这张面没有给——所以本页不印"
                "「只是噪声」也不印「真的更厚」，两句都缺证据。"]
    v = face.get("verdict") or {}
    verdict = v.get("verdict")
    seats = (face.get("rule") or {}).get("seats")
    low_m = (face.get("rule") or {}).get("low_gate_cny")
    high_m = (face.get("rule") or {}).get("high_gate_cny")
    try:
        pair = "%gM **%.2f%%** vs %gM **%.2f%%**" % (
            float(low_m) / 1e6, float(v["gate_low_cagr"]) * 100.0,
            float(high_m) / 1e6, float(v["gate_high_cagr"]) * 100.0)
    except (KeyError, TypeError, ValueError):
        pair = "两档的年化这张面没有给全"
    try:
        diff_s = "%+.2fpp" % float(v["diff_pp"])
        ruler_s = "%.2fpp" % float(v["ruler_pp"])
    except (KeyError, TypeError, ValueError):
        diff_s = ruler_s = None
    ov = v.get("book_overlap") or {}
    jac = ov.get("mean_jaccard")
    tail = ("；两档在同一决策日上的持仓平均只重合 %d%%——它们并不是在持有同一批票，"
            "所以这个差也不是「同一个仓换了算法」造出来的"
            % int(round(float(jac) * 100))) if jac is not None else ""
    head = "- **那条「100M 反而更高」的微笑（r1760）**：%d 个位置上是 %s。" % (int(seats or 0), pair)
    if verdict == "DIFFERENCE_INSIDE_NOISE":
        return [head + ("差 %s，而这本书在 %d 个位置上自己的噪声就有 **%s**"
                        "（随机排名臂的标准差）——**这一窗分不出哪一档更厚**，"
                        "「抬闸换来了更好的票」这个解释在这条差上不成立%s。"
                        % (diff_s, int(seats or 0), ruler_s, tail))]
    if verdict == "RAISE_BOUGHT_A_THICKER_POOL":
        return [head + ("扣掉各自的无选股基准后，抬闸这一档多出 **%+.2fpp** alpha，"
                        "超过噪声带 %s——抬闸确实换来了更厚的票%s。"
                        % (float(v.get("alpha_gap_pp") or 0.0), ruler_s, tail))]
    if verdict == "RAISE_THINNED_THE_POOL":
        return [head + ("扣掉各自的无选股基准后，抬闸这一档少 **%+.2fpp** alpha，"
                        "超过噪声带 %s——抬闸把池子变薄了，不是变厚%s。"
                        % (float(v.get("alpha_gap_pp") or 0.0), ruler_s, tail))]
    if verdict == "DIFFERENCE_OUTSIDE_NOISE_NOT_ALPHA":
        return [head + ("差 %s 超过噪声带 %s，但扣掉各自的无选股基准后 alpha 只差 %+.2fpp——"
                        "差在基准本身，不在选股%s。"
                        % (diff_s, ruler_s, float(v.get("alpha_gap_pp") or 0.0), tail))]
    return [head + ("这张面判不了（%s）：没有噪声带就没有尺子，本页不把「只是噪声」当结论。"
                    % (verdict or "无判定"))]


def _year_gate_face():
    """r1754: 年闸自己算的容量面（`books[0].capacity_cny_1day_5pct`）。

    这张面在 results/ 子目录里（不是根下 basename），所以单独取。读不到就是 None——
    调用方必须说「这一问这张面没有数」，不许拿池子成交额现算一个顶上（两把尺子）。
    """
    p = os.path.join(ROOT, "results", "etf_book_year_gate", "YEAR-GATE.json")
    if not os.path.exists(p):
        return None
    try:
        return _load(p)
    except (OSError, ValueError):
        return None


def capacity_per_seat_md(nav_cny, seats, book_weight=None, yg=None):
    """r1754: 「几个位置 × 每笔多大」与「这本书能装多少」并成一行。
    r1753 把宽度那轴换算成了位置数（池子有几只可挑 vs 本书几座）。读者下一步问的是
    「我这一笔有多大、什么时候会大到成交拖累」，而年闸面已经有这个数：所选那 5 个槽
    各按一日 5% 参与率算出的可吸收额。这里只做除法和倍数，不重算任何一只票的成交额。
    """
    if yg is None:
        yg = _year_gate_face()
    try:
        nav = float(nav_cny or 0.0)
        n = int(seats or 0)
    except (TypeError, ValueError):
        return []
    if nav <= 0.0 or n <= 0:
        return []
    try:
        w = float(book_weight) if book_weight is not None else None
    except (TypeError, ValueError):
        w = None
    if w is not None and not (0.0 < w <= 1.0):
        w = None
    cap = None
    cap_asof = None
    if isinstance(yg, dict):
        for b in (yg.get("books") or []):
            if b.get("capacity_cny_1day_5pct") is not None:
                cap = float(b["capacity_cny_1day_5pct"])
                cap_asof = ((yg.get("data") or {}).get("live_picks_asof")
                            or yg.get("asof"))
                break
    if cap is None or cap <= 0.0:
        return ["- **换成你每个位置能有多大（r1754）**：这张面没有这本书的容量数"
                "（年闸面缺席、或它自己没检这一格），所以「我这笔钱每个位置放多大、"
                "什么时候会大到拖累成交」这一问答不了——本页不拿池子成交额现算一个顶上。"]
    per_seat_cap = cap / float(n)
    invested = nav * (w if w is not None else 1.0)
    per_seat_now = invested / float(n)
    mult = cap / invested
    head = ("- **换成你每个位置能有多大（r1754）**：这本书开 %d 个位置，按本单的资金与仓位"
            "（¥%s 里投出去 ¥%s%s），每个位置现在是 **¥%s**；而年闸面按一日 5%% 参与率算出"
            "这本书所选的那 %d 个槽一共能吸收 **¥%s**（平均每槽 ¥%s）"
            % (n, format(nav, ",.0f"), format(invested, ",.0f"),
               "" if w is not None else "，账面权重这张单没有所以按满仓算",
               format(per_seat_now, ",.0f"), n,
               format(cap, ",.0f"), format(per_seat_cap, ",.0f")))
    tail = ("——你现在这笔钱占容量的 **%.2f%%**，离这个仓位开始被成交拖累还有约 **%.0f 倍**；"
            "撞上的形状是账面投入长到约 ¥%s（同样 %d 个位置、每笔约 ¥%s）。"
            % (100.0 * per_seat_now / per_seat_cap, mult,
               format(cap, ",.0f"), n, format(per_seat_cap, ",.0f")))
    if cap_asof:
        tail += "容量用的是 %s 那批选中的槽。" % str(cap_asof)[:10]
    return [head + tail]


def entry_gate_block(eg, seats=None, nav_cny=None, book_weight=None, capacity=None, reach="auto"):
    L = []
    if eg.get("status") != "ok":
        L.append("## 这本书的票池是被一个数选出来的，那个数是从哪来的？")
        L.append("")
        L.append("**这一问现在答不了。** 证据件缺席、或它自己的行已经对不上"
                 "（%s），所以下面这个门槛是不是量出来的，本页不冒充知道。"
                 % (eg.get("detail") or eg.get("status")))
        L.append("")
        return L
    shipped_m = (float(eg.get("shipped_cny") or 0.0)) / 1e6
    L.append("## 这本书的票池是被一个数选出来的，那个数是从哪来的？")
    L.append("")
    L.append("能买的每一个名字，都要先过同一道闸：20 日成交额中位数 ≥ **%gM**。这个数一直是被继承的，"
             "没人在本书内部挪过它。同一张面板、同一套排名、同一个网格，只动这一个数："
             % shipped_m)
    L.append("")
    L.append("| 门槛 | 年化 | 夏普 | 最大回撤 | 可选名数（中位） | 每次调仓换手 | 相对这一档 |")
    L.append("|---|---|---|---|---|---|---|")
    for g in eg.get("gates") or []:
        d = g.get("delta_pp")
        L.append("| %gM | %.2f%% | %s | %s | %s | %s | %s |"
                 % (g.get("gate_m") or 0.0, 100.0 * (g.get("cagr") or 0.0),
                    "—" if g.get("sharpe") is None else "%.2f" % g["sharpe"],
                    "—" if g.get("maxdd") is None else "%.2f%%" % (100.0 * g["maxdd"]),
                    "—" if g.get("median_names") is None else "%d" % g["median_names"],
                    "—" if g.get("turnover") is None else "%.2f" % g["turnover"],
                    "—" if d is None else "%+.2f pp" % float(d)))
    L.append("")
    near = eg.get("near_max_pp")
    ratio = eg.get("width_ratio")
    if eg.get("verdict") == "GATE_SITS_ON_PLATEAU":
        L.append("**把这道闸砍一半或翻一倍，年化只动 ±%.2f pp**（判据 %.1f pp 内），"
                 "最好的那一档也只多 %+.2f pp——所以这个 20M 不是一个结果，它站在一段平台上，"
                 "可以是任何人的默认值。"
                 % (float(near or 0.0), float(eg.get("tol_pp") or 0.0),
                    float(eg.get("best_delta_pp") or 0.0)))
    else:
        L.append("**判词：%s。** %s"
                 % (eg.get("verdict"), eg.get("sentence") or ""))
    L.append("")
    if ratio is not None and float(ratio) >= 2.0:
        L.append("但对**宽度**它不是平的：同一个门槛从最松到最紧，可选名数中位从 **%d 只** 掉到 "
                 "**%d 只**（%.1f 倍）。这道闸不是你的收益来源，**它是你的容量来源**——"
                 "它决定这本书最多能在多少个名字里挑，也决定同样的钱摊到每个名字上有多大。"
                 "想要更宽的书，代价不是收益，是单笔更小、其中一部分名字的成交额更薄。"
                 % (int(eg.get("widest_names") or 0), int(eg.get("narrowest_names") or 0),
                    float(ratio)))
        L.append("")
    _seats = entry_gate_seats_md(eg, seats, reach)
    if _seats:
        L += _seats
        L.append("")
    # r1759: 「那就抬闸啊」的下一问——抬到会响的那一档要付多少。与票面同一份实现。
    L += raise_price_md()
    L.append("")
    # r1760: 紧接着的那句反问——「可 5 座臂上 100M 反而更高」。与票面同一份实现。
    _noise = arm_noise_md()
    if _noise:
        L += _noise
        L.append("")
    _cap = capacity_per_seat_md(nav_cny, seats, book_weight, capacity)
    if _cap:
        L += _cap
        L.append("")
    L.append("> 跨窗口面：`%s` ｜ 证据截止 %s（面板末根 bar %s）｜ 控制闸：%gM 这一档先复现"
             "卡片已发表的「可交易臂」年化（差 %.3f pp，容差 %.2f pp）才引用任何一行；"
             "判词由本面从这六行重新导出，不读存盘结论。"
             % (str(eg.get("artifact") or "results/etf_book_entry_gate.json").replace(os.sep, "/"),
                eg.get("evidence_cutoff"), eg.get("panel_last_bar"), shipped_m,
                float((eg.get("control") or {}).get("delta_pp") or 0.0),
                float((eg.get("control") or {}).get("tol_pp") or 0.0)))
    L.append("")
    return L


def panel_session_truth(now=None, status_path=LANE_STATUS, ledger_path=QUOTE_LEDGER):
    """What the price panel itself carries, and who wrote that session (r1512).

    The live-quote snapshot exists to cover "the daily panel is a session behind
    every evening". That was true while the panel's only writer was a history face
    that prints the next morning; the lane now tops the completed session up from
    the batch quote face minutes after the close. So the first question any face
    must ask is what the panel already has -- otherwise this page keeps printing a
    snapshot that is OLDER than the panel it was written to compensate for.

    `writer` is only ever claimed when the lane's append-only ledger has a row for
    that session; a session present on the panel with no ledger row reads
    "unknown", never "history face" (a missing record is not a record of absence).
    """
    doc = _load(status_path) if os.path.exists(status_path) else None
    if not isinstance(doc, dict):
        return {"ok": False, "detail": "no readable lane status at %s" % _rel(status_path, ROOT)}
    panel_bar = doc.get("data_cutoff")
    if not panel_bar:
        return {"ok": False, "detail": "the lane status names no data cutoff"}
    panel_bar = str(panel_bar)[:10]
    expected = None
    try:
        import update_etf_wide as _W
        expected = _W.U.expected_latest_bar_date(now or dt.datetime.now(),
                                                _W.official_calendar())
    except Exception:                                              # noqa: BLE001
        expected = None                       # unknown calendar -> "current" is unknowable
    writer, symbols = "unknown", None
    try:
        import update_daily as _UD2
        for row in reversed(_UD2.read_quote_ledger(ledger_path)):
            if str(row.get("session"))[:10] == panel_bar:
                writer = "quote_face"
                symbols = len(row.get("symbols") or [])
                break
        ledger_read = True
    except Exception:                                              # noqa: BLE001
        ledger_read = False
    return {"ok": True, "panel_bar": panel_bar, "expected": expected,
            "current": bool(expected) and panel_bar >= expected,
            "writer": writer, "quote_symbols": symbols, "ledger_read": ledger_read,
            "upstream": _rel(status_path, ROOT)}


def live_quote_face(dir_path=LIVE_QUOTE_DIR, truth=None):
    """What is this book worth today, while the daily panel is still a bar behind? (r1251)

    The snapshot face already answers that question (scripts/etf_book_live_quote.py, with its
    own selftest). This reads the published payload and re-derives both the verdict and the
    arithmetic through that script's single `recheck()` -- a second copy of the join here
    would disagree with the chain gate the first time either one changed.

    Refused rather than softened:
      * the panel already carries tonight's session -> the question is retired (r1512),
        answered once, above the snapshot, from the panel's own lane
      * no payload / unreadable          -> the page says it cannot answer
      * rows no longer reproduce         -> same, because a quote the chain gate would
                                            reject is not something to print at a reader
      * a snapshot OLDER than the panel  -> nothing here is new information
    """
    truth = panel_session_truth() if truth is None else truth
    snap_as_of = None
    try:
        latest_ptr = os.path.join(dir_path, "latest.json")
        if os.path.exists(latest_ptr):
            snap_as_of = (_load(latest_ptr) or {}).get("as_of")
    except Exception:                                              # noqa: BLE001
        snap_as_of = None
    if truth.get("ok") and truth.get("current"):
        return {"status": "panel_current", "panel_bar": truth.get("panel_bar"),
                "expected": truth.get("expected"), "writer": truth.get("writer"),
                "quote_symbols": truth.get("quote_symbols"),
                "snapshot_as_of": snap_as_of, "upstream": truth.get("upstream"),
                "artifact": _rel(os.path.join(dir_path, "latest.json"), ROOT)}
    latest = os.path.join(dir_path, "latest.json")
    if not os.path.exists(latest):
        return {"status": "absent", "artifact": _rel(latest, ROOT),
                "detail": "no published quote face"}
    try:
        ptr = _load(latest)
        fname = ptr.get("file")
        path = os.path.join(dir_path, fname) if fname else None
        if not path or not os.path.exists(path):
            return {"status": "unreadable", "artifact": _rel(latest, ROOT),
                    "detail": "the pointer names no payload on disk"}
        face = _load(path)
        import etf_book_live_quote as _LQ
        rc = _LQ.recheck(face)
        if not rc.get("ok"):
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": rc.get("reason")}
        rows = []
        for r in face.get("rows") or []:
            rows.append({"symbol": r.get("symbol"), "weight": r.get("weight"),
                         "panel_bar": r.get("panel_bar"),
                         "panel_close": r.get("panel_close"),
                         "quote_date": r.get("quote_date"),
                         "quote_prev_close": r.get("quote_prev_close"),
                         "quote_last": r.get("quote_last"),
                         "joined": bool(r.get("joined")), "ret": r.get("ret")})
        out = {"status": "ok", "artifact": _rel(path, ROOT),
               "verdict": rc.get("verdict"),
               "panel_bar": face.get("panel_bar"), "quote_bar": face.get("quote_bar"),
               "quote_time": face.get("quote_time"),
               "lag_trading_days": face.get("lag_trading_days"),
               "n_held": face.get("n_held"), "n_joined": rc.get("n_joined"),
               "mismatch_share": face.get("mismatch_share"),
               "mismatch_share_max": (face.get("thresholds") or {}).get("mismatch_share_max"),
               "book_weight": face.get("book_weight"), "cash_weight": face.get("cash_weight"),
               "held_leg_return": rc.get("held_leg_return"),
               "book_change": rc.get("book_change"),
               "ticket_priced_bar": face.get("ticket_priced_bar"),
               "rows": rows}
        if out["quote_bar"] and out["panel_bar"] and out["quote_bar"] < out["panel_bar"]:
            return dict(out, status="behind",
                        detail="the snapshot %s is older than the panel %s"
                               % (out["quote_bar"], out["panel_bar"]))
        return out
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(latest, ROOT), "detail": repr(exc)}


def live_quote_block(lq, page_day=None, ticket_bar=None):
    L = []
    st = lq.get("status")
    _bar = lq.get("panel_bar")
    # r1663: "tonight" is a claim about the reader's day, and this block is rebuilt on
    # Saturdays too -- there the newest bar is Friday's close, so the old heading promised a
    # session that has not happened. The word is only allowed when that bar IS the page's day.
    _same_day = bool(page_day and _bar and str(_bar) == str(page_day))
    # the heading is the question; once the panel carries tonight's close the question
    # is not "what would it be worth", so the heading has to change with the answer.
    # r1894: the same-day branch used to say 今晚 with no date -- a reader at 04:00 was
    # told "tonight" about a close that happened yesterday. The bar names itself instead.
    if st == "panel_current":
        L.append("## %s 的收盘，面板自己有了" % (_bar or "面板最后一根"))
    else:
        L.append("## 面板还没跟上那一根 bar 的时候，这本书值多少？")
    L.append("")
    if st == "panel_current":
        # r1512: the question this section exists for has been answered upstream. Printing
        # the snapshot anyway would put an older day next to a newer one with no line saying
        # which is which -- and the reader would take the snapshot for the fresher number,
        # because that is what this section used to be.
        bar = lq.get("panel_bar")
        who = lq.get("writer")
        if who == "quote_face":
            src = ("这一根是收盘后从同一家的**批量报价面**补进来的（台账记了 %s 只核心票），"
                   "历史面要第二天早上才印" % (lq.get("quote_symbols")
                                              if lq.get("quote_symbols") is not None else "若干"))
        else:
            src = ("台账里查不到这一根是谁写的——补录台账 r1512 才开始记，更早补齐的行"
                   "没有出处，所以这里不替它认领")
        L.append(("**这一节今天已经没有要回答的问题。** " if _same_day else
                  "**这一节已经没有要回答的问题。** ")
                 + "日线面板自己已经吃到 **%s** 的收盘%s：%s。"
                 % (bar, "" if _same_day else "（那是那一根 bar 的日子，不是今天）", src))
        # r2148: this sentence used to say "上面那张票面就是按这根 bar 算的" no matter
        # what the ticket was priced on -- and on 2026-11-26 the panel carried 11-26's
        # close while the order face was still priced on 11-25, so the page told the
        # reader the prices were a day fresher than they were. The panel bar and the
        # ticket bar are two different faces; each names its own day (r1788 family).
        _tbar = ticket_bar or lq.get("ticket_priced_bar")
        if _tbar and bar and str(_tbar) != str(bar):
            L.append("上面那张票面是按 **%s** 那根 bar 算的（订单面比日线面板晚一根，"
                     "要等它的下一根 bar 才跟上来）——本节说的「面板已经吃到 %s 的收盘」"
                     "只指日线面板，不是那张票的定价日。"
                     % (_tbar, bar))
        else:
            L.append("上面那张票面就是按这根 bar 算的，本页的价、仓位、溢价都同一天。")
        L.append("")
        snap = lq.get("snapshot_as_of")
        L.append("下面那块快照面最新的只到 **%s**，比面板还旧，所以这里不再印它的读数——"
                 "它只在面板真的落后时才重新有用。" % (snap or "（无）"))
        L.append("")
        L.append("> 面板状态：`%s` ｜ 期望最新会话 %s。"
                 % (lq.get("upstream") or "", lq.get("expected") or "—"))
        L.append("")
        return L
    if st != "ok":
        why = {"behind": "快照比数据面还旧，这里没有新信息",
               "drifted": "快照自己的行已经复现不出它发布的数字",
               "unreadable": "证据件读不出来",
               "absent": "还没有发布过快照面"}.get(st, str(lq.get("detail") or st))
        L.append("**这一问现在答不了。** %s（%s）——所以本页仍按面板最后一根已收 bar 讲故事，"
                 "不印今天的涨跌。" % (why, lq.get("detail") or st))
        L.append("")
        return L
    v = lq.get("verdict")
    if v == "NO_NEW_BAR":
        _tail = ("这一问今天没有新答案。" if _same_day else
                 "这一问没有新答案——两个面都停在 %s，不是今天。"
                 % (lq.get("panel_bar") or "那一根"))
        L.append("数据面已经吃到 **%s** 这一根 bar，快照里没有更新的东西可加——%s"
                 % (lq.get("panel_bar"), _tail))
        L.append("")
        return L
    if v != "QUOTE_AHEAD":
        L.append("**整面拒发。** 快照与面板衔接不上的名字占 **%.0f%%**（上限 %.0f%%），"
                 "用剩下几个名字加权出来的是一个没有分母的数。"
                 % (100.0 * float(lq.get("mismatch_share") or 0.0),
                    100.0 * float(lq.get("mismatch_share_max") or 0.0)))
        L.append("")
        return L
    lag = lq.get("lag_trading_days")
    L.append("日线面板还停在 **%s**（源端收盘后要几小时才补当天那根），而交易所快照已经有 **%s %s** "
             "的收盘价——领先 **%s** 个交易日。逐只证明快照接得上面板最后一根（快照昨收 = 面板收盘，"
             "容差半个最小变动价位），再按票面自己的权重报今天："
             % (lq.get("panel_bar"), lq.get("quote_bar"), lq.get("quote_time") or "",
                "?" if lag is None else str(lag)))
    L.append("")
    L.append("| 名字 | 权重 | 面板末根 | 快照昨收 | 今日收盘 | 当日变动 |")
    L.append("|---|---|---|---|---|---|")
    for r in lq.get("rows") or []:
        ret = r.get("ret")
        L.append("| %s | %.2f%% | %s | %s | %s | %s |"
                 % (r.get("symbol"), 100.0 * float(r.get("weight") or 0.0),
                    r.get("panel_bar") or "—",
                    "—" if r.get("quote_prev_close") is None else "%.3f" % r["quote_prev_close"],
                    "—" if r.get("quote_last") is None else "%.3f" % r["quote_last"],
                    ("—（未衔接）" if not r.get("joined") else
                     "—" if ret is None else "%+.2f%%" % (100.0 * float(ret)))))
    L.append("")
    L.append("**持仓腿今天 %+.2f%%**，按票面的持仓权重折算到整本账是 **%+.2f%%**。"
             "现金腿 **%.2f%%** 一动不动——快照里没有逆回购报价，"
             "写成 0 息或补一个历史均值都是给账面编钱。"
             % (100.0 * float(lq.get("held_leg_return") or 0.0),
                100.0 * float(lq.get("book_change") or 0.0),
                100.0 * float(lq.get("cash_weight") or 0.0)))
    L.append("")
    L.append("> 快照面：`%s` ｜ 明细头衔：%d/%d 只衔接 ｜ 定价票面 bar %s。"
             "这条数字**不进账本、不进票面、不产生交易指令**——它只回答「今天涨没涨」，"
             "第二个交易日的收盘 bar 一到，账本自己会给同一个答案。"
             % (str(lq.get("artifact") or "").replace(os.sep, "/"),
                int(lq.get("n_joined") or 0), int(lq.get("n_held") or 0),
                lq.get("ticket_priced_bar") or "—"))
    L.append("")
    return L


def sellability_face(exit_path=EXIT_LIQ_JSON, tail_path=FORCED_HOLD_JSON):
    """Can the desk actually get out of what it is holding? (r1238)

    Every name this book buys passed a 20-bar turnover gate on the bar it was ranked. Nobody
    checked that same number on the bar it is sold. Two faces measure that: one prices the
    exits that had to wait for the gate to clear again, the other prices the tail that never
    cleared it. Both are read here, and both verdicts are re-derived through their own single
    implementation (imported, never a second copy). A payload whose stored verdict disagrees
    with its own rows -- or a tail whose imported census no longer reproduces the totals the
    published 2.78% was counted on -- is REFUSED rather than printed.
    """
    for p in (exit_path, tail_path):
        if not os.path.exists(p):
            return {"status": "absent", "artifact": _rel(p, ROOT), "detail": "no artifact"}
    try:
        with open(exit_path, encoding="utf-8") as fh:
            ex = json.load(fh)
        with open(tail_path, encoding="utf-8") as fh:
            tl = json.load(fh)
        exs = ex.get("summary") or {}
        tls = tl.get("summary") or {}
        if not (exs.get("phases") and tls.get("phases")):
            return {"status": "unreadable", "artifact": _rel(tail_path, ROOT),
                    "detail": "no phase rows"}
        import etf_book_exit_liquidity as L
        import etf_book_forced_hold as FH
        ex_v = L.verdict_from_summary(exs)
        tl_v = FH.verdict_from_summary(tls)
        if exs.get("verdict") != ex_v or tls.get("verdict") != tl_v:
            return {"status": "drifted", "artifact": _rel(tail_path, ROOT),
                    "detail": "a published verdict disagrees with its own rows",
                    "verdicts": [exs.get("verdict"), tls.get("verdict")],
                    "recomputed": [ex_v, tl_v]}
        control = tls.get("control") or {}
        if not control.get("reproduced"):
            return {"status": "drifted", "artifact": _rel(tail_path, ROOT),
                    "detail": "the tail census no longer reproduces the published totals",
                    "control": control}
        ceiling = [p.get("weight_ceiling_pp") for p in (tls.get("phases") or [])
                   if p.get("weight_ceiling_pp") is not None]
        return {
            "status": "ok",
            "artifact": _rel(tail_path, ROOT),
            "sibling_artifact": _rel(exit_path, ROOT),
            "evidence_cutoff": tl.get("evidence_cutoff"),
            "sibling_cutoff": ex.get("evidence_cutoff"),
            "positions": exs.get("positions_total"),
            "below_gate": exs.get("below_gate_total"),
            "share_below_gate": exs.get("share_below_gate_mean"),
            "wait_pp": exs.get("drag_pp_mean"),
            "exit_verdict": exs.get("verdict"),
            "tail_total": tls.get("tail_total"),
            "tail_share": tls.get("tail_share"),
            "tail_pp": tls.get("pp_mean"),
            "tail_pp_min": tls.get("pp_min"),
            "tail_pp_max": tls.get("pp_max"),
            # the two halves are additive by construction (same census, same weights), so the
            # sentence that adds them is derived here rather than typed into prose.
            "combined_pp": ((round((exs["drag_pp_mean"] or 0.0) + (tls["pp_mean"] or 0.0), 4))
                            if exs.get("drag_pp_mean") is not None
                            and tls.get("pp_mean") is not None else None),
            "priced_total": tls.get("priced_total"),
            "open_at_end_total": tls.get("open_at_end_total"),
            "ceiling_min": min(ceiling) if ceiling else None,
            "ceiling_max": max(ceiling) if ceiling else None,
            "material_pp": (tl.get("criteria") or {}).get("material_pp"),
            "verdict": tl_v,
            "phases": [{"phase": p.get("phase"), "start": p.get("phase_start"),
                        "positions": p.get("positions"),
                        "tail": p.get("tail_positions"),
                        "share": p.get("tail_share_of_positions"),
                        "pp": p.get("pp_per_year"),
                        "wait_bars": p.get("mean_sale_bars")} for p in (tls.get("phases") or [])],
        }
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(tail_path, ROOT), "detail": repr(exc)}


def sellability_block(sf):
    L = []
    L.append("## 你手上这些东西，真卖得掉吗？")
    L.append("")
    if sf.get("status") != "ok":
        L.append("**这一问现在答不了。** 证据件缺席或已经对不上自己的行（%s）。"
                 % (sf.get("detail") or sf.get("status")))
        L.append("")
        return L
    share = sf.get("share_below_gate") or 0.0
    L.append("这本书选名字的时候，每一个名字都要过「最近 20 个交易日平均成交额 ≥ 2000 万」这道门；"
             "**卖的时候没人查过同一个数**。在 %d 个持仓里，有 **%d 个（%.2f%%）**的卖出落在"
             "「按自己的规则不允许买入」的名字上。"
             % (sf.get("positions") or 0, sf.get("below_gate") or 0, 100.0 * share))
    L.append("")
    L.append("分两半量：")
    L.append("")
    L.append("- **等到它重新达标再卖**：平均多等几根 bar，等待期价格 **%+.2f pp/年**（很小，"
             "而且方向是正的——跌出门槛的名字在等待期在涨）。"
             % (sf.get("wait_pp") or 0.0))
    L.append("- **不再等，见价就卖**：有 **%d 个（%.2f%%）**在 20 根内根本没等到重新达标。"
             "按「卖出后第一个有报价的 bar」成交，它们值 **%+.2f pp/年**（单个相位 %+.2f ~ %+.2f）"
             "——这是上一条把尾巴记成 0 时没有量的那一半。"
             % (sf.get("tail_total") or 0, 100.0 * (sf.get("tail_share") or 0.0),
                sf.get("tail_pp") or 0.0, sf.get("tail_pp_min") or 0.0,
                sf.get("tail_pp_max") or 0.0))
    L.append("")
    L.append("| 决策相位起点 | 持仓数 | 尾巴数 | 尾巴占比 | 尾巴值 (pp/年) | 平均要等几根 bar |")
    L.append("|---|---|---|---|---|---|")
    for p in sf.get("phases") or []:
        L.append("| %s | %d | %d | %.2f%% | %+.3f | %s |"
                 % (p.get("start"), p.get("positions") or 0, p.get("tail") or 0,
                    100.0 * (p.get("share") or 0.0), p.get("pp") or 0.0,
                    ("%.1f" % p["wait_bars"]) if p.get("wait_bars") is not None else "-"))
    L.append("")
    if sf.get("combined_pp") is not None:
        L.append("**两半加起来**（同一个持仓清点、同一套权重，所以可以相加）：卖单排队一共占 **%.2f%%** "
                 "的持仓、**%+.2f pp/年** = 等待 %+.2f + 尾巴 %+.2f。这个数是「卖出这条路一共值多少钱」，"
                 "不是净值曲线里的拖累。"
                 % (100.0 * (sf.get("share_below_gate") or 0.0), sf.get("combined_pp") or 0.0,
                    sf.get("wait_pp") or 0.0, sf.get("tail_pp") or 0.0))
        L.append("")
    _sale = ("**结论：卖得掉。** 尾巴就算按最坏的口径（占全部仓位 %.2f%% 的权重全按一年摊）"
             "天花板也只有 %.2f~%.2f pp/年，实测 %+.2f pp/年，远在 %.2f pp 这条材料线之下；"
             "而且它平均**下一根 bar 就有报价**——这些不是退市的死票，只是永远过不了自己的买入门槛。"
             % (100.0 * (sf.get("tail_share") or 0.0), sf.get("ceiling_min") or 0.0,
                sf.get("ceiling_max") or 0.0, sf.get("tail_pp") or 0.0,
                sf.get("material_pp") or 0.0))
    if sf.get("verdict") == "THE_CENSORED_TAIL_IS_MATERIAL":
        _sale = ("**结论：这一项是要付钱的。** 尾巴值 %+.2f pp/年，已经越过 %.2f pp 的材料线。"
                 % (sf.get("tail_pp") or 0.0, sf.get("material_pp") or 0.0))
    elif sf.get("verdict") != "CENSORED_TAIL_IS_IMMATERIAL":
        _sale = ("**结论：两半结论不一致**（%s）：有的相位小到可以忽略，有的越过了材料线，"
                 "不挑好看的那一半报。" % sf.get("verdict"))
    L.append(_sale)
    L.append("")
    _cens = ("%d 个尾巴持仓里 **%d 个**在面板结束前还有报价、被定价了；**%d 个**彻底不再报价，"
             "按「仍未定价」单独计数，**没有折成 0**。"
             % (sf.get("tail_total") or 0, sf.get("priced_total") or 0,
                sf.get("open_at_end_total") or 0))
    L.append(_cens)
    L.append("")
    L.append("> 口径：这是**卡住的资金的归因**，不是重算净值曲线——曲线上的年化/回撤仍按引擎自己的"
             "停牌处理。冲击成本与买卖价差不在射程；门槛本身（2000 万 / 20 个交易日）没有扫过。"
             "证据件：`%s` 与 `%s` ｜ 证据截止 %s。"
             % (str(sf.get("sibling_artifact") or "").replace(os.sep, "/"),
                str(sf.get("artifact") or "").replace(os.sep, "/"), sf.get("evidence_cutoff")))
    L.append("")
    return L


def capital_face(path=MIN_CAPITAL_JSON):
    """How much money does this book need before 8bp is even the right cost? (r1239)

    The page quoted 8bp per side everywhere and never said the assumption carries a cash
    floor: retail commission has a 5-CNY minimum, so on a small account the traded leg pays
    more than 8bp and the headline is unreachable. `etf_book_min_capital` priced that; this
    face only carries its numbers -- and its *window* block, because the neutral NAV is a
    closed form in the median traded leg, i.e. a property of the sample, not of the strategy.
    Both verdicts are re-derived through the single implementation (imported, never a copy);
    a payload whose stored token disagrees with its own rows is refused, not printed.
    """
    if not os.path.exists(path):
        return {"status": "absent", "artifact": _rel(path, ROOT), "detail": "no artifact"}
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        cfg = d.get("config") or {}
        dw = cfg.get("dw_median_all_legs")
        ladder = d.get("ladder") or []
        sched = (cfg.get("schedules") or [{}])[0]
        if dw is None or not ladder or not sched:
            return {"status": "unreadable", "artifact": _rel(path, ROOT),
                    "detail": "no traded-leg median or no ladder"}
        import etf_book_min_capital as MC
        model = MC.neutral_nav(dw, cfg.get("base_bp_published"), sched.get("min_fee_cny"))
        real = MC.neutral_nav(dw, sched.get("prop_bp"), sched.get("min_fee_cny"))
        for got, want, tag in ((d.get("fee_neutral_vs_model_nav"), model, "model"),
                               (d.get("fee_neutral_vs_real_nav"), real, "real")):
            if got is None or abs(got - want) > 0.02:
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the %s neutral NAV disagrees with its own traded-leg median" % tag,
                        "published": got, "recomputed": round(want, 2)}
        # (r1506) the delivered-rate column is the SAME closed form read at the rate the
        # card configures. If it no longer recomputes from its own median leg, this page
        # would print a threshold belonging to no book -- refuse rather than print.
        dlv_bp = cfg.get("base_bp_delivered")
        dlv_nav = d.get("fee_neutral_vs_delivered_nav")
        if dlv_bp is not None and dlv_nav is not None:
            want_d = MC.neutral_nav(dw, dlv_bp, sched.get("min_fee_cny"))
            if abs(dlv_nav - want_d) > 0.02:
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the delivered-rate neutral NAV disagrees with its own "
                                  "traded-leg median",
                        "published": dlv_nav, "recomputed": round(want_d, 2)}
        # (r1507) the lot block is the second smallness threshold, same closed form on the
        # same published medians. If it no longer recomputes, this page would print a
        # "you need this much money" belonging to no basket -- refuse, do not print.
        lot = d.get("lot") or {}
        if lot.get("lot_nav_median") is not None:
            want_lot = MC.lot_nav(lot.get("price_median"), lot.get("weight_median"),
                                  lot.get("lot_units") or MC.LOT_UNITS)
            if want_lot is None or abs(float(want_lot) - float(lot["lot_nav_median"])) > \
                    max(0.05, 1e-4 * abs(float(want_lot))):
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the whole-lot threshold disagrees with its own median "
                                  "price and weight",
                        "published": lot.get("lot_nav_median"),
                        "recomputed": (None if want_lot is None else round(want_lot, 2))}
            want_lv = MC._lot_verdict(want_lot, lot.get("compared_value"))
            if want_lv != lot.get("verdict"):
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the whole-lot verdict disagrees with its own two "
                                  "thresholds",
                        "published": lot.get("verdict"), "recomputed": want_lv}
        # (r1508) the rounding block says what the account HOLDS at that money once every
        # target is floored to whole lots. It is arithmetic on the published rows, so a
        # payload that no longer closes is refused rather than printed beside the threshold.
        rnd = d.get("rounding") or {}
        _rr = rnd.get("reference") or {}
        if rnd.get("rows") or _rr:
            _rrows = rnd.get("rows") or []
            if rnd.get("reference_capital") is not None and lot.get("lot_nav_median") is not None:
                if abs(float(rnd["reference_capital"])
                       - float(lot["lot_nav_median"])) > 0.02:
                    return {"status": "drifted", "artifact": _rel(path, ROOT),
                            "detail": "the rounding block is anchored on a different "
                                      "capital than the whole-lot threshold",
                            "published": rnd.get("reference_capital"),
                            "recomputed": lot.get("lot_nav_median")}
            _caps = [r.get("capital") or 0.0 for r in _rrows]
            if _caps != sorted(_caps):
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the rounding rows are out of capital order"}
            for _r in _rrows + ([_rr] if _rr else []):
                _nt, _ne, _up = (_r.get("names_target"), _r.get("names_effective"),
                                 _r.get("under_pct"))
                if _nt is None or _ne is None or _up is None:
                    continue
                if _ne > float(_nt) + 1e-6:
                    return {"status": "drifted", "artifact": _rel(path, ROOT),
                            "detail": "the rounding block claims more names than targets",
                            "published": _ne, "recomputed": _nt}
                if abs((1.0 - float(_ne) / float(_nt)) - float(_up)) > 5e-4:
                    return {"status": "drifted", "artifact": _rel(path, ROOT),
                            "detail": "the rounding share disagrees with the name counts "
                                      "it prints",
                            "published": _up,
                            "recomputed": round(1.0 - float(_ne) / float(_nt), 6)}
            _ne_seq = [r.get("names_effective") for r in _rrows
                       if r.get("names_effective") is not None]
            if _ne_seq != sorted(_ne_seq):
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the rounding rows say a bigger account holds fewer names"}
            _want_rv = MC._rounding_verdict((_rr or {}).get("names_target"),
                                            (_rr or {}).get("names_effective"))
            if _rr and rnd.get("verdict") != _want_rv:
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the rounding verdict disagrees with its own anchor row",
                        "published": rnd.get("verdict"), "recomputed": _want_rv}
        primary = [r for r in ladder if r.get("schedule") == sched.get("name")]
        want_v = MC._verdict(primary, model, real,
                             (min(cfg.get("capital_grid") or [0]),
                              max(cfg.get("capital_grid") or [0])))
        if want_v != d.get("verdict"):
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the ladder verdict disagrees with its own rows",
                    "published": d.get("verdict"), "recomputed": want_v}
        win = d.get("window") or {}
        wrows = win.get("rows") or []
        want_wv, want_ws = (MC._window_verdict(wrows, model) if wrows
                            else ("WINDOW_UNMEASURED", None))
        if wrows and win.get("verdict") != want_wv:
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the window token disagrees with its own rows",
                    "published": win.get("verdict"), "recomputed": want_wv}
        small = min(primary, key=lambda r: r.get("capital") or 0) if primary else {}
        big = max(primary, key=lambda r: r.get("capital") or 0) if primary else {}
        _tk_w, _tk_bar = _ticket_width()
        wid = d.get("width") or {}
        xrows = wid.get("rows") or []
        if xrows:
            want_xv, _want_xs = MC._width_verdict(xrows, model)
            if wid.get("verdict") != want_xv:
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the width token disagrees with its own rows",
                        "published": wid.get("verdict"), "recomputed": want_xv}
            want_pw = MC._delivered_width(xrows, model)
            if want_pw != wid.get("published_path_width"):
                return {"status": "drifted", "artifact": _rel(path, ROOT),
                        "detail": "the width this ladder was priced on disagrees with its rows",
                        "published": wid.get("published_path_width"),
                        "recomputed": want_pw}
        # (r1241) the headline must be priced on the basket the reader is holding: the
        # ladder's own width, the width its rows point at, and the delivered card must be
        # the same number. Before this leg the page printed a 5-name threshold next to a
        # 12-name card and only warned in prose.
        _lad_w = cfg.get("ladder_n_hold")
        _del_w = _delivered_names()
        if _lad_w is not None and _del_w is not None and int(_lad_w) != int(_del_w):
            return {"status": "drifted", "artifact": _rel(path, ROOT),
                    "detail": "the ladder is priced on %s names but the delivered card holds %s"
                              % (_lad_w, _del_w),
                    "published": _lad_w, "recomputed": _del_w}
        return {
            "status": "ok",
            "artifact": _rel(path, ROOT),
            "evidence_cutoff": d.get("evidence_cutoff"),
            "dw_median": dw,
            "model_nav": d.get("fee_neutral_vs_model_nav"),
            "real_nav": d.get("fee_neutral_vs_real_nav"),
            "model_nav_mean_leg": d.get("fee_neutral_vs_model_nav_mean_leg"),
            "ladder_n_hold": cfg.get("ladder_n_hold"),
            "ladder_n_hold_source": cfg.get("ladder_n_hold_source"),
            "ladder_dw_median": cfg.get("dw_median_all_legs"),
            "ladder_dw_mean": cfg.get("dw_mean_all_legs"),
            "base_bp": cfg.get("base_bp_published"),
            "delivered_bp": dlv_bp,
            "delivered_rate_source": cfg.get("delivered_rate_source"),
            "delivered_rate_check": cfg.get("delivered_rate_check"),
            "delivered_nav": dlv_nav,
            "delivered_nav_mean_leg": d.get("fee_neutral_vs_delivered_nav_mean_leg"),
            "delivered_verdict": d.get("verdict_delivered"),
            "delivered_rate_note": d.get("delivered_rate_note"),
            "lot": ({"median": lot.get("lot_nav_median"),
                     "cellwise_median": lot.get("lot_nav_cellwise_median"),
                     "p90": lot.get("lot_nav_p90"),
                     "units": lot.get("lot_units"),
                     "price_median": lot.get("price_median"),
                     "weight_median": lot.get("weight_median"),
                     "verdict": lot.get("verdict"),
                     "compared_value": lot.get("compared_value"),
                     "compared_against": lot.get("compared_against"),
                     "holdable_at": [{"capital": r.get("capital"),
                                      "share": r.get("holdable_share")}
                                     for r in lot.get("rows") or []],
                     "names_short_at_smallest": lot.get("names_short_at_smallest")}
                    if lot.get("lot_nav_median") is not None else None),
            "rounding": ({
                "verdict": rnd.get("verdict"),
                "reference_capital": rnd.get("reference_capital"),
                "reference": (_rr or None),
                "rows": [{"capital": r.get("capital"),
                          "names_target": r.get("names_target"),
                          "names_effective": r.get("names_effective"),
                          "names_short": r.get("names_short"),
                          "residue_cny": r.get("residue_cny"),
                          "under_pct": r.get("under_pct")}
                         for r in rnd.get("rows") or []],
            } if (rnd.get("rows") or _rr) else None),
            "prop_bp": sched.get("prop_bp"),
            "min_fee_cny": sched.get("min_fee_cny"),
            "schedule": sched.get("name"),
            "verdict": want_v,
            "small_capital": small.get("capital"),
            "small_cagr": small.get("cagr"),
            "small_ref_cagr": small.get("ref_cagr"),
            "small_delta_pp": small.get("delta_vs_8bp_pp"),
            "small_fee_cny": small.get("fee_cny_total"),
            "big_capital": big.get("capital"),
            "big_delta_pp": big.get("delta_vs_8bp_pp"),
            "window_verdict": want_wv,
            "window_spread_pct": win.get("spread_pct_of_published"),
            "window_tol_pct": win.get("stability_tol_pct"),
            "windows": [{"window": r.get("window"), "first_bar": r.get("first_bar"),
                         "last_bar": r.get("last_bar"),
                         "dw_median": r.get("dw_median"),
                         "dw_mean": r.get("dw_mean"),
                         "model_nav": r.get("fee_neutral_vs_model_nav"),
                         "model_nav_mean_leg": r.get("fee_neutral_vs_model_nav_mean_leg"),
                         "delivered_nav": r.get("fee_neutral_vs_delivered_nav"),
                         "real_nav": r.get("fee_neutral_vs_real_nav")}
                        for r in wrows],
            "width_verdict": want_xv if xrows else "WIDTH_UNMEASURED",
            "width_spread_pct": wid.get("spread_pct_of_published"),
            "width_tol_pct": wid.get("stability_tol_pct"),
            "published_path_width": wid.get("published_path_width"),
            "widths": [{"n_hold": r.get("n_hold"),
                        "names_median": r.get("names_median"),
                        "dw_median": r.get("dw_median"),
                        "model_nav": r.get("fee_neutral_vs_model_nav"),
                        "delivered_nav": r.get("fee_neutral_vs_delivered_nav"),
                        "cagr_8bp": r.get("cagr_8bp")}
                       for r in xrows],
            "delivered_n_hold": _delivered_names(),
            "ticket_n_hold": _tk_w,
            "ticket_bar": _tk_bar,
            "ticket_model_nav": (next((r.get("fee_neutral_vs_model_nav") for r in xrows
                                       if r.get("n_hold") == _tk_w), None)
                                 if _tk_w is not None else None),
            # (r1506) the sheet on the table must be priced in the rate the sheet pays
            "ticket_delivered_nav": (next((r.get("fee_neutral_vs_delivered_nav") for r in xrows
                                           if r.get("n_hold") == _tk_w), None)
                                     if _tk_w is not None else None),
            "ticket_narrower_than_path": (None if (_tk_w is None or not wid.get("published_path_width"))
                                          else (_tk_w != wid.get("published_path_width"))),
            "width_mismatch": (None if (_delivered_names() is None
                                        or not wid.get("published_path_width"))
                               else (_delivered_names() != wid.get("published_path_width"))),
        }
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": _rel(path, ROOT), "detail": repr(exc)}


def _delivered_names(path=None):
    """How many names the delivered card actually holds (read from its own payload).

    The capital face prices a basket; the card ships a basket. If the two differ, the
    floor printed on this page belongs to a book the reader does not hold -- a mismatch
    this page must be able to SEE rather than infer from two documents.
    """
    path = path or os.path.join(ROOT, "results", "etf_book_production", "latest.json")
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        n = (d.get("config") or {}).get("n_hold")
        return int(n) if n is not None else None
    except Exception:                                           # noqa: BLE001
        return None


def _ticket_width():
    """How many names TODAY's executable ticket holds (r1244).

    The card configures a basket and the ladder is priced on that basket; the ticket a
    reader can actually place this session is a third number (5 names today, ~53% cash).
    The closed form is the same, the denominator is not -- so the page must be able to
    name the basket that is on the table instead of quoting the card's width at a reader
    holding another book.
    """
    try:
        _ptr, tk, _path = _load_ticket()
    except Exception:                                           # noqa: BLE001
        return None, None
    t = tk.get("ticket") or {}
    n = tk.get("n_hold")
    if n is None:
        n = len(t.get("order") or []) or None
    try:
        n = int(n) if n is not None else None
    except (TypeError, ValueError):
        n = None
    return n, tk.get("evidence_cutoff")


def capital_block(cf, page_day=None):
    L = []
    L.append("## 要用多少钱，才谈得上「这本书自己的每边成本」？")
    L.append("")
    if cf.get("status") != "ok":
        L.append("**这一问现在答不了。** 证据件缺席，或者它已经对不上自己的行（%s）。"
                 % (cf.get("detail") or cf.get("status")))
        L.append("")
        return L
    model_nav = cf.get("model_nav") or 0.0
    real_nav = cf.get("real_nav") or 0.0
    _bp_shelf = cf.get("base_bp") or 0.0
    _bp_dlv = cf.get("delivered_bp")
    _two_rates = bool(_bp_dlv) and abs(float(_bp_dlv) - _bp_shelf) > 1e-9
    L.append("费率是一个比例，没有地板；真实券商的佣金有 **每笔最少 %g 元**。"
             "一次换手里每个名字只动账户的 **%.2f%%**，所以账户越小，那 5 元越像一张固定门票。"
             % (cf.get("min_fee_cny") or 0.0, 100.0 * (cf.get("dw_median") or 0.0)))
    L.append("")
    if _two_rates:
        _agree = (cf.get("delivered_rate_check") or {}).get("agree")
        L.append("**这一节有两把尺子，先说清楚哪把是你手上的。** 这张要下的单按 **%g bp 每边**算"
                 "（读自卡片自己的 `cost_bp_per_side`，与票据引擎%s）；本页别处的历史年化仍按 "
                 "**%g bp** 算——那是这张货架上已发表数字的口径，不改。下面两个门槛并列印，"
                 "**不许相加、不许互相替代**：你手上这本要过的是 **%g bp 那一行**。"
                 % (_bp_dlv, {True: "一致", False: "**不一致**（两处已如实标注，不替它们选边）",
                              None: "无法交叉核对"}[_agree], _bp_shelf, _bp_dlv))
        L.append("")
        if cf.get("delivered_nav"):
            L.append("> 你手上这本的门槛（**%g bp**）是 **%.0f 元**；货架口径（%g bp）是 %.0f 元。"
                     "两个数并列，下面是它们各自怎么来的。"
                     % (_bp_dlv, cf["delivered_nav"], _bp_shelf, model_nav))
            L.append("")
    else:
        L.append("这本书的每一处成本都按 **%g bp 每边**算（外加冲击项），与卡片配置是同一把尺子。"
                 % _bp_shelf)
        L.append("")
    _lad_w = cf.get("ladder_n_hold")
    if cf.get("ladder_n_hold_source") == "production_card":
        L.append("**下面的门槛是按 %s 名的篮子算的**（宽度取自卡片本身，"
                 "`results/etf_book_production/latest.json`）——这正是你手上这本。"
                 % (_lad_w if _lad_w is not None else "？"))
    else:
        L.append("**下面的门槛按 %s 名算，但这个宽度不是从卡片读到的**（卡片配置缺席或读不出），"
                 "退回引擎默认——换言之它未必是你在持的那本，先看宽度表再引用。"
                 % (_lad_w if _lad_w is not None else "？"))
    L.append("")
    if _two_rates and cf.get("delivered_nav"):
        L.append("- **（你手上这本，%g bp）低于约 %.0f 元**：5 元地板就压过 %g bp，模型比真实便宜。"
                 "费率越高、地板越早松手（闭式解 = 10000 × 5 元 ÷（费率 × 换手）），"
                 "所以它比货架口径的 %.0f 元低 **%.1f%%**——以前这一行印的是货架的数，"
                 "会把「要多大的账户」说得偏大。"
                 % (_bp_dlv, cf["delivered_nav"], _bp_dlv, model_nav,
                    (100.0 * (model_nav - cf["delivered_nav"]) / model_nav)
                    if model_nav else 0.0))
    L.append("- **（货架口径 %g bp）低于约 %.0f 元**：5 元地板压过 %g bp，模型比真实便宜——"
             "%.0f 元账户的年化只剩 **%.2f%%**（同一路径、同一冲击项，按 %g bp 算是 **%.2f%%**），"
             "全窗佣金 **%.0f 元**，相当于把起始本金吃掉一大块。"
             % (_bp_shelf, model_nav, _bp_shelf, cf.get("small_capital") or 0.0,
                100.0 * (cf.get("small_cagr") or 0.0), _bp_shelf,
                100.0 * (cf.get("small_ref_cagr") or 0.0), cf.get("small_fee_cny") or 0.0))
    L.append("- **高于约 %.0f 元**：地板不再咬人，而万 %g 只有 %g bp——"
             "这时是 **%g bp 假设自己在多收钱**，同一个算术反向成立（%.0f 元账户 **%+.2f pp/年** 之差）。"
             "这一行与上面的费率无关：两边比的是券商价与 %g bp，地板早就退场了。"
             % (real_nav, cf.get("prop_bp") or 0.0, cf.get("prop_bp") or 0.0,
                _bp_dlv if _two_rates else _bp_shelf,
                cf.get("big_capital") or 0.0, cf.get("big_delta_pp") or 0.0,
                _bp_dlv if _two_rates else _bp_shelf))
    L.append("")
    spread = cf.get("window_spread_pct")
    if cf.get("window_verdict") == "BREAKEVEN_WINDOW_STABLE":
        L.append("**这个门槛是稳的**：换样本只动了 %.1f%%（冻结容差 %g%%），可以当常数用。"
                 % (spread or 0.0, cf.get("window_tol_pct") or 0.0))
    elif spread is not None:
        L.append("**不过它不是一个常数。** 门槛是「平均每个仓位动多少」的闭式解，而那个数由样本决定："
                 "同一套规则在三个样本上分别是 %s，极差 **%.1f%%**（冻结容差 %g%%，按货架口径算）——"
                 "所以「至少要 %.0f 元」是**这段行情**的说法，不是这条策略的常数。"
                 % ("、".join("%.0f 元（%s）" % (w.get("model_nav") or 0.0,
                                                str(w.get("window") or "").replace("_", " "))
                              for w in cf.get("windows") or [] if w.get("model_nav") is not None),
                    spread, cf.get("window_tol_pct") or 0.0,
                    (cf.get("delivered_nav") if _two_rates else model_nav) or 0.0))
        # if the median reading is being carried by a degenerate leg, say what the
        # amount-weighted reading says about the SAME samples, through the same rule
        _mv = [{"window": w.get("window"),
                "fee_neutral_vs_model_nav": w.get("model_nav_mean_leg")}
               for w in cf.get("windows") or [] if w.get("model_nav_mean_leg")]
        if len(_mv) >= 2:
            import etf_book_min_capital as _MCmm
            _mtok, _msp = _MCmm._window_verdict(_mv, model_nav)
            if _msp is not None and spread and _msp < spread / 3.0:
                L.append("按「平均那一笔」（按金额加权，下表解释两种读法）读同一组样本，"
                         "平衡点是 %s，极差 **%.1f%%**——没有中位数读数那么极端，"
                         "但同样不是常数。"
                         % ("、".join("%.0f 元" % r["fee_neutral_vs_model_nav"] for r in _mv),
                            _msp))
    L.append("")
    L.append("| 样本 | 起 | 止 | 平均每仓位换手 | %gbp 与券商费率的平衡点 | %gbp 与万%g 的平衡点 |"
             % (_bp_shelf, _bp_shelf, cf.get("prop_bp") or 0.0)
             + (" %gbp 平衡点（你手上这本） |" % _bp_dlv if _two_rates else ""))
    L.append("|---|---|---|---|---|---|" + ("---|" if _two_rates else ""))
    for w in cf.get("windows") or []:
        L.append("| %s | %s | %s | %.2f%% | %s | %s |%s"
                 % (str(w.get("window") or "").replace("_", " "), w.get("first_bar"),
                    w.get("last_bar"), 100.0 * (w.get("dw_median") or 0.0),
                    ("%.0f 元" % w["model_nav"]) if w.get("model_nav") is not None else "-",
                    ("%.0f 元" % w["real_nav"]) if w.get("real_nav") is not None else "-",
                    (((" %.0f 元 |" % w["delivered_nav"]) if w.get("delivered_nav") is not None
                      else " - |") if _two_rates else "")))
    # (r1241) the window table has two honest readings: the median leg (what the typical
    # single trade is worth -- where a per-trade floor bites hardest) and the mean leg
    # (amount-weighted -- what the account actually pays). In a thin universe they can be
    # a factor of 30 apart, and a table that prints only one of them reads as a bug.
    _mm = [(str(w.get("window") or "").replace("_", " "), w.get("model_nav"),
            w.get("model_nav_mean_leg")) for w in cf.get("windows") or []]
    _mm = [t for t in _mm if t[1] and t[2]]
    if _mm:
        _worst = max(_mm, key=lambda t: max(t[1] / t[2], t[2] / t[1]))
        _ratio = max(_worst[1] / _worst[2], _worst[2] / _worst[1])
        if _ratio > 3.0:
            L.append("")
            L.append("**这张表有两种读法，最远差 %.0f 倍。** 表里印的是「中位数那一笔」——"
                     "盘里大多数换手只是把某个名字的量修一点点，按这一笔算，5 元门票在任何账户"
                     "规模上都压过 8bp（%s 读到 **%.0f 元**）；换成「平均那一笔」（按金额加权）"
                     "读同一个样本，是 **%.0f 元**。地板是**每笔**收的，所以两个数都真，"
                     "问的不是同一件事：前者答「最抠的那一笔要多少钱才不亏」，"
                     "后者答「这个账户日常要付多少佣金」。判词仍取自中位数（冻结口径）。"
                     % (_ratio, _worst[0], _worst[1], _worst[2]))
    L.append("")
    wid_rows = cf.get("widths") or []
    wspread = cf.get("width_spread_pct")
    if wid_rows and cf.get("width_verdict") not in (None, "WIDTH_UNMEASURED"):
        pw = cf.get("published_path_width")
        L.append("**同一个门槛也随篮子宽度移动。** 上面的每一档都是按 **%s 名**的篮子算的"
                 "（这一条是从行本身认出来的，不是写死的）；名字越多，每个仓位动得越小，5 元地板就"
                 "咬得更晚：%s。极差 **%.1f%%**（冻结容差 %g%%）。"
                 % (("这 %d" % pw) if pw else "某个未在扫描里的",
                    "、".join("%d 名 %.0f 元" % (w.get("n_hold"), w.get("model_nav"))
                              for w in wid_rows if w.get("model_nav") is not None),
                    wspread or 0.0, cf.get("width_tol_pct") or 0.0))
        L.append("")
        if cf.get("width_mismatch"):
            _pv = cf.get("published_path_width")
            _dv = cf.get("delivered_n_hold")
            _hit = next((w for w in wid_rows if w.get("n_hold") == _dv), {})
            L.append("**⚠ 这一节的门槛是拿 %s 名的篮子算的，而卡片配置写的是 %s 名。** "
                     "同一套规则在 %s 名上重算，平衡点是 **%s**——比印在上面的数高。"
                     "换宽度就是换分母，门槛不是这一层的常数，读之前先对齐篮子宽度。"
                     % (_pv, _dv, _dv,
                        ("%.0f 元" % _hit["model_nav"]) if _hit.get("model_nav") is not None
                        else "（未扫到该宽度）"))
            L.append("")
        L.append("| 篮子宽度 | 实际持名（中位） | 平均每仓位换手 | %gbp 平衡点 | %gbp 下年化 |"
                 % (_bp_shelf, _bp_shelf)
                 + (" %gbp 平衡点（你手上这本） |" % _bp_dlv if _two_rates else ""))
        L.append("|---|---|---|---|---|" + ("---|" if _two_rates else ""))
        for w in wid_rows:
            L.append("| %s 名 | %s | %.2f%% | %s | %s |%s"
                     % (w.get("n_hold"),
                        ("%.1f" % w["names_median"]) if w.get("names_median") is not None else "-",
                        100.0 * (w.get("dw_median") or 0.0),
                        ("%.0f 元" % w["model_nav"]) if w.get("model_nav") is not None else "-",
                        ("%.2f%%" % (100.0 * w["cagr_8bp"])) if w.get("cagr_8bp") is not None else "-",
                        (((" %.0f 元 |" % w["delivered_nav"]) if w.get("delivered_nav") is not None
                          else " - |") if _two_rates else "")))
        L.append("")
    # (r1244) a third basket: the card configures one, the ladder is priced on it, and the
    # ticket a reader can place this session holds a third width. Saying it in prose was the
    # r1240 gap; naming it with its own break-even is the same rule applied to the sheet the
    # reader actually has.
    _tw = cf.get("ticket_n_hold")
    _pw2 = cf.get("published_path_width")
    # r1675: the sheet a reader can place is dated by the ticket, not by the page. On a
    # Saturday these three sentences called Friday's sheet 今天 -- the last owed row in
    # PAGE_DAY_LEDGER. One implementation (day_word) decides the word.
    _tk_w = day_word(page_day, cf.get("ticket_bar"))
    _tk_pfx = "今天这张可执行单" if _tk_w.startswith("今天") else "%s 那张可执行单" % _tk_w
    if _tw is not None and _tw != _pw2:
        _th = cf.get("ticket_delivered_nav") if _two_rates else cf.get("ticket_model_nav")
        L.append("**%s实际持 %d 名**（bar %s），而这一节的门槛是按 **%s 名**算的。"
                 "同一闭式在 %d 名上重算%s，平衡点是 **%s**——这才是你手上这张单的那一本。"
                 % (_tk_pfx, _tw, cf.get("ticket_bar") or "？", _pw2, _tw,
                    ("（按 %g bp）" % _bp_dlv) if _two_rates else "",
                    ("%.0f 元" % _th) if _th is not None else "（宽度扫描里没有这一档，未量）"))
    elif _tw is not None:
        L.append("**%s持有 %d 名**（bar %s），与这一节定价的篮子宽度一致。"
                 % (_tk_pfx, _tw, cf.get("ticket_bar") or "？"))
    elif wid_rows:
        L.append("**%s的持名数读不出来**（票据缺席或没有 `n_hold`）——"
                 "所以上面那个门槛是在量哪一本，本页答不了，别按它下单。" % _tk_pfx)
    L.append("")
    # (r1507) the second smallness constraint. The section above answers "is the fee model
    # honest at this size"; this one answers "can the book be held at this size at all".
    # They are the same order of magnitude and they are not the same question, so both are
    # printed, each with the number it is actually about.
    _lot = cf.get("lot") or {}
    if _lot.get("median"):
        _lu = _lot.get("units") or 100
        _lpx = _lot.get("price_median") or 0.0
        _lw = _lot.get("weight_median") or 0.0
        _lm = _lot.get("median") or 0.0
        _lp = _lot.get("p90") or 0.0
        _cmp = _lot.get("compared_value") or 0.0
        _lot_bigger = _lot.get("verdict") == "LOT_IS_THE_LARGER_REQUIREMENT"
        L.append("**还有一条更硬的约束：一手 = %d 份，买不到半手。** 上面那句答的是「贵不贵」，"
                 "这一条答的是「摆不摆得下」——一个仓位中位占账户 **%.2f%%**、单价中位 "
                 "**%.2f 元**，一手就是 **%.0f 元**的仓位。按规则里的权重把这本书摆满，"
                 "至少要有 **%.0f 元**；要让九成名字都各持一手，得 **%.0f 元**"
                 "（这个上限由最贵的那几个名字决定，不是平均值）。"
                 % (_lu, 100.0 * _lw, _lpx, _lu * _lpx, _lm, _lp))
        L.append("")
        if _lot_bigger:
            L.append("这个数 **高于** 5 元地板的门槛（%.0f 元）——所以小账户先撞上的不是「贵」，"
                     "是「摆不下」：钱不够时你不是买贵了这本，你是**买成了另一本**"
                     "（少买几个名字、或者每个名字多买一手把权重撑歪）。" % _cmp)
        else:
            L.append("这个数 **低于** 5 元地板的门槛（%.0f 元）——先撞上的是「贵」。"
                     "但两者问的不是同一件事：地板说「这笔佣金占得太高」，"
                     "手数说「这个仓位根本摆不出来」；钱再少一点，买到的就不再是这本书。"
                     % _cmp)
        _ha = [h for h in _lot.get("holdable_at") or [] if h.get("share") is not None]
        if _ha:
            L.append("")
            L.append("| 账户 | 能按规则权重摆出的名字占比 |")
            L.append("|---|---|")
            for h in _ha:
                L.append("| %.0f 元 | %.1f%% |"
                         % (h.get("capital") or 0.0, 100.0 * (h.get("share") or 0.0)))
        L.append("")
    # (r1508) the threshold above is money; this is what the money actually buys. Buy
    # orders arrive in whole lots and cannot be part-filled, so every target is floored --
    # the account ends up holding FEWER names' worth of exposure than the rule asked for,
    # and the shortfall is a number, not a caveat.
    _rnd = cf.get("rounding") or {}
    _rref = _rnd.get("reference") or {}
    if _rref.get("names_effective") is not None:
        _rnt = _rref.get("names_target") or 0.0
        _rne = _rref.get("names_effective") or 0.0
        _rup = _rref.get("under_pct") or 0.0
        _rres = _rref.get("residue_cny") or 0.0
        L.append("**可是下单只能整手买，上面那个数买到手的是另一本。** 每个仓位按规则权重算出来的"
                 "份数要先向下取整到手，取整掉的部分不会补给你——所以「最少要 %.0f 元」这句话的"
                 "完整版本是：**在那 %.0f 元上，你实际持有的是 %.2f 名（目标 %.1f 名），"
                 "有 %.1f%% 的目标仓位一个整手都买不到，约 %.0f 元根本没投出去。**"
                 % (_rref.get("capital") or 0.0, _rref.get("capital") or 0.0,
                    _rne, _rnt, 100.0 * _rup, _rres))
        L.append("")
        _rrows = [r for r in _rnd.get("rows") or []
                  if r.get("names_effective") is not None]
        if _rrows:
            L.append("| 账户 | 目标名数 | 实际持有（名） | 买不到一手的名字 | 没投出去的钱 | 占目标仓位 |")
            L.append("|---|---|---|---|---|---|")
            for r in _rrows:
                L.append("| %.0f 元 | %.1f | **%.2f** | %.1f | %.0f 元 | %.1f%% |"
                         % (r.get("capital") or 0.0, r.get("names_target") or 0.0,
                            r.get("names_effective") or 0.0, r.get("names_short") or 0.0,
                            r.get("residue_cny") or 0.0,
                            100.0 * (r.get("under_pct") or 0.0)))
            L.append("")
        _rv = _rnd.get("verdict")
        _rv_zh = {"ROUNDING_EATS_A_NAME_OR_MORE":
                  "**整手取整在这个规模上吃掉了一整个名字以上**——账户实际持有的是 N-1 本，"
                  "不是「差一点」",
                  "ROUNDING_EATS_PART_OF_A_NAME":
                  "**整手取整只吃掉不到一个名字**——差的是一个仓位的一部分，不是一本书",
                  "ROUNDING_NEGLIGIBLE":
                  "**整手取整在这个规模上可以忽略**",
                  }.get(_rv, "（整手取整的影响没有量出来）")
        L.append("判词：%s。取整是**向下**的（一手 100 份不能拆着买），所以它只会让账户**少买**，"
                 "不会多买；表里「没投出去的钱」就是按权重该买、但买不成整手的那部分。"
                 % _rv_zh)
        L.append("")
    L.append("> 口径：只算佣金与既有的冲击项。买卖价差已经在上面那把费率里"
             + ("（货架 %g bp / 你手上这本 %g bp）" % (_bp_shelf, _bp_dlv) if _two_rates
                else "（%g bp）" % _bp_shelf)
             + "，**没有再叠加一次**。"
             "资本在每一档内保持恒定，所以「小账户差多少」只归因于费率、不掺第二个变量。"
             "没有 5 元地板的券商（`wan%g+0`）在 1 万元上也不会被咬。"
             "证据件：`%s` ｜ 证据截止 %s。"
             % (cf.get("prop_bp") or 0.0,
                str(cf.get("artifact") or "").replace(os.sep, "/"), cf.get("evidence_cutoff")))
    L.append("")
    return L


def lookahead_face(path=LOOKAHEAD_JSON):
    """Is the headline achievable at the price the book is actually bought at? (r1207)

    The table on this page quotes the research engine. r1207 found that engine ranks on bar
    d's own close and then earns open[d]->open[d+1], i.e. it buys at a price set before the
    information it ranks on; the ledger that prints orders is causal. Until this section the
    page told the reader what the book *would have* made if a bar of the future were free.

    Single implementation: verdict, arms and ladder come from
    `etf_book_lookahead_audit.read_published()`, which refuses to serve a stored sentence
    whose rows no longer recompute. Absent or drifted reads as "cannot verify here"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_lookahead_audit as _LA
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _LA.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "verdict": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def vol_window_edge_block(ve):
    """The lines this page prints about pushing the window grid below its old floor.

    Factored out (like `lookahead_block`) so a selftest can feed it a missing / drifted / ok
    face instead of trusting the render path by eye. The block never prints a winner it
    cannot attribute: every number comes from the reader, and a face that cannot be verified
    says so and stops."""
    L = []
    add = L.append
    add("### 那根「还得往下推」的网格——推到底了吗")
    add("")
    if (ve or {}).get("status") != "ok":
        add("这一页没有拿到「网格往下推」那张面的可用读数（`%s`，状态 `%s`）：%s。"
            "所以上一节末尾那句「往下推是下一张面的活」，本页还没法回答。"
            % (_rel(ve.get("artifact") or VOLWIN_EDGE_JSON, ROOT).replace(os.sep, "/"),
               (ve or {}).get("status") or "unknown",
               (ve or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    e = ve.get("edge") or {}
    v = ve.get("verdict") or {}
    st = e.get("state")
    zh = {"EDGE_AT_FLOOR": "**还在最边上**（是方向，不是水平）",
          "INTERIOR": "**阶梯在网格内部拐弯了**（有候选值）",
          "SHIPPED_IS_HIGHEST": "**在册窗口就是最高点**",
          "EDGE_AT_CEILING": "**顶边上**（异常）"}.get(st, "**%s**" % st)
    add("上一节的冠军落在它自己网格的最小格（30 日）上，那句话只能当方向读。把网格再往下延"
        "（%s 日），这一节回答它到底会不会拐弯。"
        % "、".join("%s" % w for w in (ve.get("criteria") or {}).get("windows") or []))
    add("")
    add("- 判决：%s。最高平均夏普的窗口 = **%s 日**（%.4f），在册 60 日 = %.4f。"
        % (zh, e.get("best_window"), e.get("best_mean_sharpe") or 0.0,
           (e.get("shipped") or {}).get("mean_sharpe") or 0.0))
    if e.get("inactive_windows"):
        add("- 关键一条：**%s 这三个窗口一个估计都出不来**。发动机自己要求至少 %s 根 bar 才肯"
            "算协方差，低于这条线它就按满仓走——那不是在测「更短的估计」，而是在测"
            "**把覆盖关掉**。三格数字一模一样（同一个臂），所以它们被并成一个臂、踢出曲线，"
            "否则「最优点」会因为重复格被读低。"
            % ("、".join("%sd" % w for w in e["inactive_windows"]), e.get("floor_window")))
    add("- 也就是说：**真正能跑的窗口地板就是 %s 日**，冠军正压在这条地板上。"
        "要再往下测，得先改「估计器最少用多少根 bar」——那是另一个决定（样本够不够统计），"
        "不是把窗口数字调小。" % e.get("floor_window"))
    pv = ve.get("paired") or {}
    if (pv.get("rows") or []):
        add("- 配对裁决（最好窗口 vs 在册 60 日，同一相位内的收益差自己做块自助）：**%s**。"
            % ((pv.get("verdict") or {}).get("state") or "—"))
    add("- 在册窗口留不留：**%s**。" % ("留" if ve.get("published_window_stays") else "可换"))
    add("")
    add("| 窗口 | 平均夏普（跨 4 相位） | 跑得动吗 |")
    add("|---|---|---|")
    for c in e.get("curve") or []:
        add("| %sd | %.4f | 是 |" % (c["window"], c["mean_sharpe"]))
    for w in e.get("inactive_windows") or []:
        add("| %sd | —（覆盖被关掉） | **否** |" % w)
    add("")
    add("> 网格底面：`%s` ｜ 定价截止 %s ｜ 在册窗口复现生产卡 = **%s**"
        % (_rel(ve.get("artifact") or VOLWIN_EDGE_JSON, ROOT).replace(os.sep, "/"),
           ve.get("evidence_cutoff") or "—",
           "PASS" if ve.get("identity_all_pass") else "FAIL"))
    add("")
    return L



def do_or_wait_block(dw, page_day=None):
    """Page lines: is today the cheapest day to do this sheet? (r1659)

    Factored out so a selftest can feed a stale / unknown / unreadable face instead of
    trusting the render path by eye. Every number here is the face's own; the page only
    formats. The single-sheet coin flip is printed next to the mean, never averaged in."""
    L = []
    add = L.append
    dw = dw or {}
    # r1664: this ladder is priced ON A BAR, and the page is rebuilt on Saturdays too. "今天动手"
    # printed over Friday's bar tells a Saturday reader to trade on a shut market -- the same lie
    # r1662/r1663 removed from the page footer and the live-quote heading, in the section that
    # hands out an instruction. The word is allowed only when that bar IS the page's day.
    _bar = dw.get("evidence_cutoff")
    _same_day = bool(page_day and _bar and str(_bar)[:10] == str(page_day)[:10])
    _dw_word = day_word(page_day, _bar)
    _day = _dw_word if _same_day else "%s 那根 bar 上" % _bar
    head = ("## %s动手，还是等几天？" % _dw_word if (_same_day or not page_day)
            else "## 在 %s 那根 bar 上动手，还是等几天？" % (_bar or "最后一根"))
    if dw.get("status") == "unreadable" or not dw:
        add(head)
        add("")
        add("- **无法核验**：这张面读不出来（%s）。缺这一节不等于「今天动手最便宜」，"
            "也不等于「应该等」——先修面。" % (dw.get("detail") or "本页没有读到面"))
        add("")
        return L
    st = dw.get("status")
    if st in ("stale", "unknown"):
        if st == "stale":
            why = ("它定价时用的收据已经换了（%s）；这张面给的是另一张单的建议"
                   % ("、".join(dw.get("stale_receipts") or []) or "收据字节变了"))
        else:
            why = dw.get("why") or "这张面没记下它定价用的收据"
        add(head)
        add("")
        add("- **无法核验**：%s。链会按新收据重算这张面，这一节等它。" % why)
        add("")
        add("> 面：`%s`" % _rel(dw.get("artifact") or DO_OR_WAIT_JSON, ROOT).replace(os.sep, "/"))
        add("")
        return L

    table = list(dw.get("table") or [])
    one = dw.get("one_open_late") or {}
    verdict = dw.get("verdict") or "UNKNOWN"
    add(head)
    add("")
    if verdict == "NOTHING_OWED_TODAY":
        add("- %s**没有到期的事**（这张单按它自己的额度下单），所以基准是「什么都不做」；"
            "下面问的是另一件事：**真要动手的那天，是当天做，还是等几根 bar 更便宜**。" % _day)
    elif verdict == "DO_TODAY":
        add("- 判决：**%s动手**——按面自己重算，等任何一档都不比%s便宜。%s"
            % (_day, _dw_word if _same_day else "那天",
               "" if _same_day else "（那是那一根 bar 的日子，不是今天）"))
    elif str(verdict).startswith("WAIT_") and "NOT_SEPARABLE" not in verdict:
        add("- 判决：**等 %s 根 bar 更便宜**，且这个差在均值和零分得开。" % dw.get("best_k"))
    else:
        add("- 判决：**等看起来更便宜，但分不开零**——不能当规则用。")
    add("")

    if table:
        add("| 等几根 bar | 比%s贵 / 便宜（CNY） | 其中持仓成本（CNY） | t | 等反而更好的比例 |"
            % (_dw_word if _same_day else "那根 bar "))
        add("|---|---|---|---|---|")
        for r in table:
            k = r.get("k")
            cost = r.get("cost_cny_vs_today")
            carry = r.get("carry_cny")
            t = r.get("t")
            share = r.get("share_late_helps")
            add("| %s | %s | %s | %s | %s |"
                % (("**%s（基准）**" % _dw_word if _same_day else "**%s（基准）**" % _bar)
                   if r.get("baseline") else str(k),
                   "0" if r.get("baseline") else
                   ("%+.0f" % cost if cost is not None else "—"),
                   "%+.0f" % (carry or 0.0) if carry is not None else "—",
                   ("%+.2f" % t) if t is not None else "—",
                   ("%.0f%%" % (100.0 * share)) if share is not None else "—"))
        add("")

    if one:
        add("- **单张单子是硬币，不是均值**：晚一根 bar 再开，中位数那张单是 "
            "**%+.0f CNY** 的净值，而 **%.0f%%** 的情况里等待其实更好（t=%s）。"
            "均值已经定价，但一张单子仍是五五开——不要把这一节当「一定该等 / 一定别等」。"
            % (one.get("median_cny") or 0.0,
               100.0 * (one.get("share_late_helps") or 0.0),
               ("%.2f" % one["t"]) if one.get("t") is not None else "n/a"))
        add("")
    add("> 面：`%s` ｜ 计价截止 %s ｜ 资本 %s CNY ｜ k=1..%d ｜ 两张收据都还是它定价时那两张 = **current**"
        % (_rel(dw.get("artifact") or DO_OR_WAIT_JSON, ROOT).replace(os.sep, "/"),
           dw.get("evidence_cutoff") or "—",
           format(dw.get("capital_cny") or 0, ",.0f"),
           dw.get("max_k") or 0))
    add("")
    return L


def cost_depth_year_face(path=COST_DEPTH_YEAR_JSON):
    """The year × depth cost matrix (r2468).

    r2465 printed what the year-level cost eats of that year's own gross; r2462/r2463 printed how
    deep one fill walks. Neither answers the reader's question -- in the thin year, does one more
    grid eat the year? This reader refuses a stored verdict whose page block no longer re-renders,
    and reads a missing/stale face as "cannot verify" instead of a number (r1850 family)."""
    rel = _rel(path, ROOT).replace(os.sep, "/")
    if not os.path.exists(path):
        return {"status": "absent", "artifact": rel,
                "detail": "面未产出（results/etf_book_cost_depth_year.json 缺失）"}
    try:
        with open(path, encoding="utf-8") as fh:
            face = json.load(fh)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": rel,
                "detail": "解析失败（%s）" % str(exc)[:120]}
    try:
        import etf_book_cost_depth_year as _CDY
        problems = _CDY.page_problems(face)
        if problems:
            return {"status": "drifted", "artifact": rel,
                    "detail": "STALE 页面块与面不一致（%s）" % problems[0][:160]}
        if _CDY._upstream_newer(face.get("generated", "")):
            return {"status": "drifted", "artifact": rel,
                    "detail": "STALE 日线在面生成之后有新 bar（需重跑 run）"}
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": rel,
                "detail": "读数失败（%s）" % str(exc)[:120]}
    out = dict(face)
    out["status"] = "ok"
    out["artifact"] = rel
    return out


def cost_depth_year_block(cdy, page_bar=None):
    """The lines this page prints about walking deeper into a thin year.

    Factored out so a selftest can feed a missing / drifted / ok face. The table is the face's own
    rows; the page only formats. Depth rungs are read off the face's spec, never typed here."""
    L = []
    add = L.append
    add("## 薄年遇上深成交：多走一格，哪一年先没了余量")
    add("")
    if (cdy or {}).get("status") != "ok":
        add("这一页没有拿到「薄年 × 深度」面的可用读数（`%s`，状态 `%s`）：%s。"
            "在它重跑之前，「这本书能走多深」那一节只能按整本全窗读，**本页无法回答"
            "「毛利薄的那一年，多走一格会不会把它做成亏损」**。"
            % ((cdy or {}).get("artifact") or "results/etf_book_cost_depth_year.json",
               (cdy or {}).get("status") or "unknown",
               (cdy or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    depths = [int(k) for k in ((cdy.get("spec") or {}).get("depths") or [])]
    rows = cdy.get("rows") or []
    if not depths or not rows:
        add("这一页拿到的面里没有年行或深度档——按缺面读，不印数。")
        add("")
        return L
    add("| 年 | 毛利（%） | " + " | ".join("k=%d 成本 / 占毛利" % k for k in depths)
        + " | 每格多吃（占毛利 pp） |")
    add("|---" * (len(depths) + 3) + "|")
    for r in rows:
        cells = []
        for k in depths:
            c = (r.get("cells") or {}).get(str(k)) or {}
            s = "—" if c.get("share_pct") is None else "%.1f%%" % c["share_pct"]
            cells.append("%.2f / %s" % (c.get("cost_pp") or 0.0, s))
        st = r.get("step") or {}
        steps_txt = " / ".join(
            "k%d→%d %s" % (depths[i - 1], k,
                           "—" if (st.get(str(k)) or {}).get("share_pp") is None
                           else "%+.1f" % st[str(k)]["share_pp"])
            for i, k in enumerate(depths) if i > 0) or "—"
        g = "—" if r.get("gross_pct") is None else "%+.2f" % r["gross_pct"]
        add("| %d%s | %s | %s | %s |"
            % (r["year"], "（未满年）" if r.get("partial") else "",
               g, " | ".join(cells), steps_txt))
    add("")
    a = cdy.get("aggregate") or {}
    w = a.get("worst_cell")
    if w:
        _row = next((r for r in rows if r.get("year") == w.get("year")), {})
        add("- 最吃毛利的一格＝**%d 年 k=%d**%s：成本 %.2f pp，占该年毛利 **%.1f%%**。"
            % (w["year"], w["k"], "（未满年）" if _row.get("partial") else "",
               w.get("cost_pp") or 0.0, w.get("share_pct") or 0.0))
    neg = a.get("negative_by_depth") or []
    if neg:
        add("- 毛利为正、却被深度做成亏损的年份："
            + "；".join("%d 年（毛利 %+.2f%%，k=%d 净利 %+.2f%%）"
                        % (n["year"], n["gross_pct"], n["k"], n["net_pct"]) for n in neg))
    else:
        add("- 在测到的深度内，**没有哪一年被成本从正收益做成亏损**——薄年只是被吃到几乎不留余量。")
    add("")
    _cut = cdy.get("evidence_cutoff")
    # r2468: this section prices on the PANEL's latest close, which can be one bar ahead of the
    # page's own ticket bar (r1294: a section ahead of the headline is not a lag, but its numbers
    # must not be subtracted from the amounts above).
    _same = bool(page_bar and _cut and str(page_bar)[:10] == str(_cut)[:10])
    add("> 面：`%s` ｜ 计价截止 %s%s ｜ 判词 **%s**（阈值预注册冻结）"
        % ((cdy.get("artifact") or "").replace(os.sep, "/"), _cut or "—",
           "" if _same else "（面板最新收盘；本页金额按 %s 定价，两者不要相减）" % page_bar,
           cdy.get("verdict") or "?"))
    add("")
    return L


def causal_rebuild_block(cr):
    """The lines this page prints about the rebuild question (r1224 / E341).

    Factored out so a selftest can feed a missing / drifted / ok face instead of trusting the
    render path by eye."""
    L = []
    add = L.append
    add("## 那条缝能不能捡回来：把因果分数平滑之后只拿回 0.07pp")
    add("")
    if (cr or {}).get("status") != "ok":
        add("这一页没能读到重排面的产物（`%s`，状态 `%s`：%s），所以「能不能捡回」在本页"
            "**无法核验**——它不是零，也不是没有这回事。"
            % (_rel((cr or {}).get("artifact") or CAUSAL_REBUILD_JSON, ROOT).replace(os.sep, "/"),
               (cr or {}).get("status") or "unknown",
               (cr or {}).get("detail") or "原因未报"))
        add("")
        return L
    v = cr.get("verdict") or {}
    dec = cr.get("decomposition") or {}
    st = v.get("state")
    _zh = {"IRRECOVERABLE": "**捡不回来**——这条缝是桌子从来没拿到的信息",
           "RECOVERABLE": "**能捡回来一部分**",
           "MIXED_ACROSS_PHASES": "**四个决策相位里说法不一**——不是一条规则",
           "INCOMPLETE": "**没有算完**"}.get(st, "**%s**" % st)
    add("- 判决：%s。卡上那条可交易口径是 **%.2f%%/年**，因果平滑最好的一臂只把它推到 "
        "**%+.2f pp/年**；判据要求至少捡回 %.2f pp/年，所以卡继续印声明口径。"
        % (_zh, 100.0 * (v.get("declared_cagr") or 0.0),
           v.get("best_recovered_pp") or 0.0,
           (cr.get("criteria") or {}).get("recovery_min_pp") or 0.0))
    add("")
    if dec.get("total_pp") is not None:
        add("- 捡回的是哪一块：同一个规则零佣金再算一次，**信号 %+.2f pp / 佣金 %+.2f pp**"
            "（换手 %.3f → %.3f）。两个几乎一样，所以这不是「少交易省下来的钱」。"
            % (dec.get("signal_pp") or 0.0, dec.get("cost_pp") or 0.0,
               dec.get("turnover_declared") or 0.0, dec.get("turnover_arm") or 0.0))
        add("")
    arms = v.get("arms") or []
    if arms:
        add("- 逐臂：%s。" % "，".join("`%s` %+.2f pp（%d/4 相位跑赢）"
                                     % (a.get("arm"), a.get("recovered_pp") or 0.0,
                                        a.get("phase_wins") or 0) for a in arms))
        add("")
    au = cr.get("audits") or {}
    _ok = all((au.get(k) or {}).get("ok") for k in ("A3_rank_causality", "A4_factor_source", "A5_lags"))
    add("- 机制审计：%s（秩层因果 / 因子库无全样本统计 / 每条重建臂滞后 ≥1）。"
        "不过这三条，「8.46%% 可交易」这句话本身就没有证据。" % ("三条全过" if _ok else "**有不过项**"))
    add("")
    add("> 证据：`%s`"
        % _rel((cr or {}).get("artifact") or CAUSAL_REBUILD_JSON, ROOT).replace(os.sep, "/"))
    add("")
    return L


def gap_block(gp):
    """The lines this page prints about the overnight gap (r1226 / E26).

    The rebuild answer is "no". A reader's next question is whether anything else visible at
    the fill could be worth the 1.14pp -- the gap between the decision close and the fill open
    is the only channel there. This block prints what it was worth, including when the answer
    is "not enough, and not everywhere", because a tested negative is worth more than a
    silence. Factored out so a selftest feeds it a missing / drifted / ok face."""
    L = []
    add = L.append
    add("## 收盘到开盘之间只剩一个通道：隔夜跳空，量了也不够")
    add("")
    if (gp or {}).get("status") != "ok":
        add("这一页没能读到跳空面的产物（`%s`，状态 `%s`：%s），所以「跳空值不值钱」在本页"
            "**无法核验**——它不是零，也不是没有这回事。"
            % (_rel((gp or {}).get("artifact") or GAP_JSON, ROOT).replace(os.sep, "/"),
               (gp or {}).get("status") or "unknown",
               (gp or {}).get("detail") or "原因未报"))
        add("")
        return L
    v = gp.get("verdict") or {}
    g = gp.get("gap_stats") or {}
    st = v.get("state")
    _zh = {"NO_GAP_EDGE": "**跳空不值钱**——结算出来的钱不是信息",
           "ADOPT_GAP": "**有一条跳空规则够格**",
           "MIXED_ACROSS_PHASES": "**全窗够线、四个相位里只有一半跑赢**——不是一条规则",
           "INCOMPLETE": "**没有算完**"}.get(st, "**%s**" % st)
    add("- 判决：%s。卡上可交易口径 **%.2f%%/年**；最好的一臂是 `%s`，**%+.2f pp/年**，"
        "判据线 %.2f pp/年。"
        % (_zh, 100.0 * (v.get("declared_cagr") or 0.0), v.get("best_arm"),
           v.get("best_gained_pp") or 0.0, (gp.get("criteria") or {}).get("gap_min_pp") or 0.0))
    add("")
    arms = v.get("arms") or []
    if arms:
        add("- 逐臂：%s。" % "，".join("`%s` %+.2f pp（%d/4 相位跑赢%s）"
                                     % (a.get("arm"), a.get("gained_pp") or 0.0,
                                        a.get("phase_wins") or 0,
                                        "，全窗三关过" if a.get("full_span_tests_pass")
                                        else "，全窗三关未过") for a in arms))
        add("")
    if g.get("median_abs_gap_bp") is not None:
        add("- 这个通道有多大：入场那根 bar 的跳空中位数 **%s bp**（均值 %s bp，90 分位 %s bp），"
            "入场 %s 次；剔除臂每次决策会扔掉 %s 个名字。跳空本身不是小量，"
            "但它作为排序信号是**负**的——按「跳得高就买」做是 %+.2f pp。"
            % (g.get("median_abs_gap_bp"), g.get("mean_abs_gap_bp"), g.get("p90_abs_gap_bp"),
               g.get("entry_bars"),
               (g.get("excluded_names_per_decision") or {}).get("excl_upgap_q80"),
               next((a.get("gained_pp") or 0.0 for a in arms if a.get("arm") == "gap_rank_up"),
                    0.0)))
        add("")
    au = gp.get("audits") or {}
    _ok = all((au.get(k) or {}).get("ok") for k in
              ("A6_fill_time_causality", "A7_declared_lag", "A8_mask_not_rescale"))
    add("- 机制审计：%s（跳空只用开盘价与前一根收盘 / 控制臂是滞后一根 / "
        "剔除只改选股集合不改分数）。第一条不过，这整节就是未来函数。"
        % ("三条全过" if _ok else "**有不过项**"))
    add("")
    add("> 证据：`%s`"
        % _rel((gp or {}).get("artifact") or GAP_JSON, ROOT).replace(os.sep, "/"))
    add("")
    return L


def lookahead_block(lk):
    """The lines this page prints about the audit. Factored out so a selftest can feed it
    a missing / drifted / ok face instead of trusting the render path by eye."""
    L = []
    add = L.append
    add("## 上面那张表的口径：信号和成交都落在同一日之内")
    add("")
    if (lk or {}).get("status") != "ok":
        add("这一页没有拿到时点体检面的可用读数（`%s`，状态 `%s`）：%s。"
            "按默认口径读——上面那张表是**研究引擎**的读数，它的信号取自第 d 根 bar 自己的"
            "收盘与成交额，却在第 d 根开盘成交；这个差在本页**无法核验**，别把表里的年化当成可得。"
            % (_rel((lk or {}).get("artifact") or LOOKAHEAD_JSON, ROOT).replace(os.sep, "/"),
               (lk or {}).get("status") or "unknown",
               (lk or {}).get("detail") or "判决不能从自己的行重算"))
        add("")
        return L
    v = lk.get("verdict") or {}
    arms = lk.get("arms") or {}
    dec = lk.get("decomposition") or {}
    st = v.get("state")
    pub = (arms.get("published") or {})
    cau = (arms.get("causal") or {})
    led0 = (arms.get("ledger_no_carry") or {})
    led1 = (arms.get("ledger_carry") or {})
    _zh = {"LOOKAHEAD_PRESENT": "**这张表的年化含一根 bar 的未来**",
           "WITHIN_TOL": "**时点差在容差内**（这张表的口径站得住）",
           "MECHANISM_ABSENT": "**引擎已经不再读自己那根 bar**（结论须重导出）"}.get(st, "**%s**" % st)
    add("- 判据：%s。研究引擎用第 d 根收盘选出的权重，从第 d 根开盘就赚起；"
        "而**真正下单的那本账**是收盘决定、次日开盘成交、按收盘计价。" % _zh)
    add("")
    if pub.get("cagr_pp") is not None and cau.get("cagr_pp") is not None:
        add("- 同一个规则只把信号推迟一根 bar：全窗年化 **%.2f%% → %.2f%%**，"
            "差 **%.2f pp/年**；回撤 **%.2f%% → %.2f%%**。"
            % (pub["cagr_pp"], cau["cagr_pp"], dec.get("price_of_the_one_bar_pp") or 0.0,
               pub.get("maxdd_pp") or 0.0, cau.get("maxdd_pp") or 0.0))
        add("")
    lad = lk.get("lag_ladder") or []
    if lad:
        add("- 阶梯（负 lag = 给它几根 bar 的未来，正 lag = 让它用更旧的信息，其余全不动）：%s。"
            % " → ".join("%+d:%+.2f%%" % (r.get("lag"), r.get("cagr_pp") or 0.0) for r in lad))
        add("")
    if led0.get("cagr_pp") is not None:
        add("- 账本引擎（因果、不计回购）**%.2f%%**，与上面「+1 根」那一格对得上，"
            "等于独立验证了两者是同一本书；账本再计 ladder3 回购 **%.2f%%**"
            "（+%.2f pp，是钱的来源之一，不是技能）。"
            % (led0["cagr_pp"],
               (led1 or {}).get("cagr_pp") if (led1 or {}).get("cagr_pp") is not None else float("nan"),
               dec.get("carry_pp") or 0.0))
        add("")
    n = lk.get("affected_faces") or 0
    add("- 影响面：机械扫出 **%d** 个脚本走同一个排序（含本页引用的多数生产面）。"
        "研究结论与账本都没有造假，差别只在**时点**：报价时要说清是哪一本。" % n)
    add("")
    add("> 时点体检面：`%s` ｜ 定价截止 %s ｜ 一 bar 的价钱 **%.2f pp/年**"
        % (_rel(lk.get("artifact") or LOOKAHEAD_JSON, ROOT).replace(os.sep, "/"),
           lk.get("evidence_cutoff") or "—", dec.get("price_of_the_one_bar_pp") or 0.0))
    add("")
    return L


def envelope_face(path=ENVELOPE_JSON):
    """Is 9.6% a property of the book, or of which 1652 days we happened to live through?

    r1210 built the block-bootstrap envelope and made it name which book it describes.
    This round puts that distribution where the number is read: next to the backtest
    table, because a point estimate with no spread reads like a promise. Single
    implementation: every percentile comes from `etf_book_nav_envelope.read_published()`,
    which recomputes them from the stored resample rows and returns `drift`/`missing`/
    `unreadable` instead of numbers when it cannot. Absent reads as "cannot verify"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_nav_envelope as _NE
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _NE.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def envelope_block(env):
    """The lines this page prints about the envelope. Factored out so a selftest can feed
    it a missing / drifted / foreign face instead of trusting the render path by eye."""
    L = []
    add = L.append
    add("## 这一本账在它自己的日子里，能有多好、多差")
    add("")
    if (env or {}).get("status") != "ok":
        add("这一页没有拿到运气分布面（`%s`，状态 `%s`，%s）。所以上面的年化 **只是走过的一条路**，"
            "不是这个策略的好坏区间——在这里**无法核验**，也不印任何百分位数。"
            % (_rel((env or {}).get("artifact") or ENVELOPE_JSON, ROOT).replace(os.sep, "/"),
               (env or {}).get("status") or "unknown",
               (env or {}).get("detail") or "研究面还没建"))
        add("")
        return L
    if env.get("reconciliation") and env.get("reconciliation") != "same_object":
        add("- ⚠ 这张分布描述的**不是**这一页上面那张表里的书（对账判词 `%s`）——"
            "读之前先看包络面的对账节。" % env.get("reconciliation"))
        add("")
    cg = env.get("cagr") or {}
    dd = env.get("maxdd") or {}
    sh = env.get("sharpe") or {}
    pt = env.get("point") or {}
    pp = env.get("point_pctile") or {}
    shs = env.get("shares") or {}

    def f(v, unit="%"):
        return "—" if v is None else ("%.2f%s" % (v * 100, unit) if unit == "%" else "%.2f" % v)

    n = shs.get("n_resamples") or env.get("n_resamples")
    blk = env.get("block")
    add("- 做法：把这本账自己的日收益按 **%s 根 bar 一块**整块重抽（%s 次，重抽不改变决策规则），"
        "看同一本书在别的历史片段里会长什么样。样本 %s 根 bar，截至 %s。"
        % (blk if blk is not None else "?", n if n is not None else "?",
           env.get("bars") or "?", env.get("evidence_cutoff") or "—"))
    add("")
    add("| 在这 %s 条重抽历史里的位置 | 年化 | 最大回撤 |" % (n if n is not None else "?"))
    add("|---|---|---|")
    for lbl, q in (("**最差 5%**（运气很差）", "5"), ("中位（一半比它好）", "50"),
                   ("最好 5%（运气很好）", "95")):
        add("| %s | %s | %s |" % (lbl, f(cg.get(q)), f(dd.get(q))))
    add("")
    if pt.get("cagr") is not None:
        add("- 上面那张表的 **%.2f%%** 落在这条分布的第 **%s** 分位（夏普 %.2f 在第 %s 分位）。"
            "换句话说：它既不是好运气，也不是坏运气，是一个**典型**结果。"
            % (pt["cagr"] * 100, pp.get("cagr") if pp.get("cagr") is not None else "—",
               pt.get("sharpe") if pt.get("sharpe") is not None else float("nan"),
               pp.get("sharpe") if pp.get("sharpe") is not None else "—"))
        add("")
    loz, ddl = shs.get("cagr_le_zero"), shs.get("maxdd_le_line")
    if loz is not None and ddl is not None:
        add("- **会亏钱的份额 %.1f%%**（年化 ≤ 0）；**回撤跌破 -20%% 的份额 %.1f%%**。"
            "这两个数就是「最坏能坏到哪」——比任何单点回测都诚实，也是配仓位时该用的数。"
            % (loz * 100, ddl * 100))
        add("")
    add("> 运气分布面：`%s` ｜ 块长 %s（另有 1/5/10/20/40/60/120/250 臂的敏感度面）"
        % (_rel(env.get("artifact") or ENVELOPE_JSON, ROOT).replace(os.sep, "/"), blk))
    add("")
    return L


def cost_tape_face(path=COST_JSON):
    """Every published number charges 10 bp a side. Is that assumption true? (r1198)

    r1195 measured the tape and filed it in a research note; the page -- the face the CEO
    opens -- still silently carried the assumption. Same wound as E311, twice in a row.
    Single implementation: the measured cost, the three arms and the verdict come from
    `etf_book_cost_tape.read_published()`. Absent, unreadable or a control arm that does
    not reproduce the published CAGR reads as "cannot verify here", never as "the card is
    conservative"."""
    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import etf_book_cost_tape as _CT
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reader failed (%s)" % str(exc)[:120]}
    try:
        return _CT.read_published(path=path)
    except Exception as exc:                                    # noqa: BLE001
        return {"status": "unreadable", "artifact": path, "sentence": None,
                "detail": "reading failed (%s)" % str(exc)[:120]}


def _load_ticket():
    """Pointer -> the dated ticket file it names."""
    ptr = _load(TICKET_PTR)
    rel = ptr.get("ticket_file") or ptr.get("file") or ptr.get("path")
    if isinstance(rel, str) and rel:
        cands = [rel] if os.path.isabs(rel) else [
            os.path.join(os.path.dirname(TICKET_PTR), rel),   # sibling of the pointer
            os.path.join(ROOT, rel),                          # repo-root relative
        ]
        for cand in cands:
            if os.path.exists(cand):
                return ptr, _load(cand), cand
    # fall back to the pointer itself when it already carries the ticket body
    if "ticket" in ptr:
        return ptr, ptr, TICKET_PTR
    raise FileNotFoundError("ticket body not resolvable from %s" % TICKET_PTR)


def trading_days_after(cal_dates, anchor, n):
    """The n-th trading day strictly after `anchor` (ISO strings, sorted asc)."""
    if anchor is None or n is None or int(n) <= 0:
        return None
    later = [d for d in cal_dates if d > anchor]
    if len(later) < int(n):
        return None
    return later[int(n) - 1]


def _weekday_days_after(anchor, n):
    """r2667: the n-th Mon-Fri strictly after `anchor`, for when the official
    calendar runs out.

    Why this exists: data/exchange_calendar.csv is the official sina list and it
    stops at the last published year (2026-12-31 today). A 20-session horizon
    from 2026-12-09 lands in 2027, so `trading_days_after` returns None and the
    page printed "这一问答不了" -- which a reader takes as "there is no next
    rebalance". The State Council has not published the 2027 holidays, so any
    date here is an ESTIMATE; the caller must label it as one on the page rather
    than pass it off as the official calendar. Skipping the holiday list can only
    move the date EARLIER than the true session (a weekday that turns out to be a
    holiday), never later -- the page says so.
    """
    import datetime as _d
    if not anchor or not n or int(n) <= 0:
        return None
    try:
        cur = _d.date.fromisoformat(str(anchor)[:10])
    except ValueError:
        return None
    left = int(n)
    for _ in range(400):          # bounded: 400 weekdays is > 1.5 years
        cur += _d.timedelta(days=1)
        if cur.weekday() < 5:
            left -= 1
            if left == 0:
                return cur.isoformat()
    return None


def calendar_dates(path=CAL):
    out = []
    with open(path, encoding="utf-8") as fh:
        next(fh, None)
        for line in fh:
            s = line.strip()
            if s:
                out.append(s[:10])
    return out


def _with_cutoff(blk, tk):
    """A ticket-backtest block plus the window end it was measured at (r1618).

    One implementation: three sections on this page quote the same ticket's backtest,
    and three hand-copied cutoffs are exactly how a date drifts away from the numbers
    it describes (r1375 second-copy family). Missing cutoff stays None -- the section
    bars face must read it as "no date", never as "same day as the headline".
    """
    if not isinstance(blk, dict) or not blk:
        return blk or None
    out = dict(blk)
    cut = (tk or {}).get("evidence_cutoff")
    out["evidence_cutoff"] = str(cut)[:10] if cut else None
    return out


def money_cny(tk, nav):
    """Backtest percentages -> yuan on this ticket's own capital.

    Pure unit change: every number is one already published on the ticket times `nav`.
    Anything unreadable stays None -- a 0 here would read as "this book earns nothing".

    r1618: the yuan here are backtest readings, so the block carries the window end they
    were measured at (`evidence_cutoff`, read off the ticket). Without it a reader who
    prices this section against the page's headline bar is comparing two days, and the
    section-bars face could only call it "no date at all" (r1617 shape, one floor down).
    """
    tk = tk or {}
    metrics = tk.get("metrics") or {}
    book = metrics.get("book") or {}
    bench = metrics.get("same_beta_benchmark") or {}
    out = {"capital_cny": round(float(nav or 0.0), 2), "expected_annual_cny": None,
           "benchmark_annual_cny": None, "excess_annual_cny": None,
           "worst_drawdown_cny": None, "basis": None,
           "evidence_cutoff": (str(tk.get("evidence_cutoff"))[:10]
                               if tk.get("evidence_cutoff") else None)}
    if not nav or not book:
        return out
    out["expected_annual_cny"] = round(float(book["cagr"]) * nav, 0)
    out["worst_drawdown_cny"] = round(float(book["maxdd"]) * nav, 0)
    out["basis"] = "backtest cagr/maxdd x this ticket's capital, no new assumption"
    if bench and metrics.get("excess_pp") is not None:
        out["benchmark_annual_cny"] = round(float(bench["cagr"]) * nav, 0)
        out["excess_annual_cny"] = round(float(metrics["excess_pp"]) / 100.0 * nav, 0)
    return out


TRADING_DAYS_PER_YEAR = 250

REPO_DIR = os.path.join(ROOT, "data", "repo_daily")
CASH_LEG_SYMBOL = "GC001"

# Where the cash ACTUALLY sits. The page can only advise; nothing in the repo could
# read the account, so the gap between "advice" and "placement" was invisible -- and
# invisible is exactly the 0% case the cash block warns about. This file is the
# handshake: whoever places the order records it once, the page reconciles every run.
PLACEMENT = os.path.join(ROOT, "state", "account", "cash_placement.json")
# A current account pays something, so "idle" is not a 100% loss. No panel exists for
# it, so the rate is a declared constant rather than a fabricated quote; a recorded
# placement may override it in the file.
DEMAND_RATE_PCT = 0.05
PLACEMENT_MAX_AGE_DAYS = 7
DEMAND_INSTRUMENTS = ("", "活期", "demand", "cash", "现金", "活期存款")

# r1623: four sections on this page are computed by the page itself on every build, so no
# chain leg carries their name and the section-date audit used to print them as "nothing
# re-runs this". They were recomputed minutes before that sentence was written; what is
# actually fixed is the panel they read (data/repo_daily, update_repo.py / bm-a -- this
# host only reads that lane). The page publishes that provenance here so the audit can
# tell "the data stopped" from "nobody ran it": each entry names the panel and the lane
# that owns it, and `panel_last_bar` is read off the panel, never hand-typed.
PAGE_COMPUTED_SOURCES = {
    "cash_yield": ("data/repo_daily/GC001.csv", "etf_book_ceo_page.cash_yield"),
    "cash_money": ("data/repo_daily/GC001.csv", "etf_book_ceo_page.cash_money_face"),
    "cash_ladder": ("data/repo_daily", "etf_book_ceo_page.cash_ladder"),
    "cash_handshake": ("data/repo_daily/GC001.csv", "etf_book_ceo_page.cash_handshake"),
}
REPO_PANEL_OWNER = "update_repo.py / bm-a · T-88 车道，本机只读"
# r1629: the same facts as structured fields. The audit has to be able to ask whether the
# owner is alive; parsing an id out of a display string would break the first time the
# wording changes (r1201 family: display text is not an interface).
REPO_PANEL_MACHINE = "bm-a"
REPO_PANEL_RUNNER = "update_repo.py"


def _panel_last_write(rel):
    """Newest mtime inside a repo-relative panel path (file or directory), local ISO, or None.

    A lane that stopped and a lane that is merely slow leave the same last bar behind; the
    file's own write time is the only thing on this machine that tells them apart.
    """
    p = os.path.join(ROOT, rel.replace("/", os.sep))
    try:
        if os.path.isdir(p):
            cands = [os.path.join(p, f) for f in os.listdir(p)
                     if f.lower().endswith((".csv", ".parquet"))]
        elif os.path.exists(p):
            cands = [p]
        else:
            return None
    except OSError:
        return None
    times = []
    for f in cands:
        try:
            times.append(os.path.getmtime(f))
        except OSError:
            continue
    if not times:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(max(times)))


def _panel_last_bar(rel):
    """Last dated row inside a repo-relative panel path (file or directory of CSVs).

    Returns None when it cannot be read -- an unreadable panel must never print as a
    clean "fresh" one (r98/r1159).
    """
    p = os.path.join(ROOT, rel.replace("/", os.sep))
    files = []
    if os.path.isdir(p):
        try:
            files = sorted(os.path.join(p, f) for f in os.listdir(p)
                           if f.lower().endswith((".csv", ".parquet")))
        except OSError:
            return None
    elif os.path.exists(p):
        files = [p]
    last = None
    for f in files:
        try:
            if f.lower().endswith(".csv"):
                with open(f, encoding="utf-8") as fh:
                    rows = [ln.split(",")[0].strip() for ln in fh if ln.strip()]
                cand = rows[-1] if len(rows) > 1 else None
            else:
                import pandas as pd
                df = pd.read_parquet(f)
                cand = str(df.index[-1])[:10]
        except Exception:
            continue
        if cand and len(cand) >= 10 and cand[4] == "-" and cand[7] == "-" \
                and (last is None or cand[:10] > last):
            last = cand[:10]
    return last


def page_computed_provenance():
    """Where each self-computed section's number comes from, as the audit reads it.

    r1629: `owner_lane` was one prose string, so the audit could name the owner but not ask
    whether it was alive -- "the panel has not advanced" and "the machine that advances it
    has stopped" printed identically. Machine id, runner and the panel's own last write
    travel as fields; consumers read fields, not prose (r1201 family).
    """
    out = {}
    for key, (panel, by) in PAGE_COMPUTED_SOURCES.items():
        out[key] = {"panel": panel, "panel_last_bar": _panel_last_bar(panel),
                    "panel_last_write": _panel_last_write(panel),
                    "owner_lane": REPO_PANEL_OWNER,
                    "owner_machine": REPO_PANEL_MACHINE,
                    "owner_runner": REPO_PANEL_RUNNER,
                    "computed_by": by}
    return out


def _rel(path, base=ROOT):
    """Repository-relative when both live on one drive, the absolute path otherwise.

    os.path.relpath raises ValueError across drives, and the selftest pins its fixtures
    under %TEMP% (C:) while the repo sits on K: -- a display string must never be able
    to abort a run (same family as pool_deliverable_audit in r1371).
    """
    try:
        return os.path.relpath(path, base)
    except ValueError:
        return os.path.abspath(path)


def cash_yield(cash_amount, symbol=CASH_LEG_SYMBOL, panel_dir=REPO_DIR, window=20):
    """What the idle half earns: cash x the repo panel's own quoted close.

    The page told the reader to buy GC001 but never said what that is worth -- a
    number the CEO pays for by leaving the money in a current account instead.
    Again a pure unit change: the panel prints the rate, this multiplies it by the
    cash on the page. The 1-day repo spikes at quarter-end and before holidays, so
    the trailing mean is quoted beside it. Anything unreadable stays None -- 0 would
    read as "the cash earns nothing", which is exactly the case worth warning about.
    """
    out = {"leg": symbol, "quoted_as": "收盘年化利率 %", "rate_date": None,
           "rate_pct": None, "rate_20d_pct": None, "annual_cny": None,
           "daily_cny": None, "window": int(window), "basis": None,
           "panel": _rel(os.path.join(panel_dir, "%s.csv" % symbol), ROOT)
           .replace("\\", "/")}
    if cash_amount is None or float(cash_amount) <= 0:
        return out
    path = os.path.join(panel_dir, "%s.csv" % symbol)
    if not os.path.exists(path):
        return out
    rows = []
    with open(path, encoding="utf-8") as fh:
        next(fh, None)
        for line in fh:
            parts = line.strip().split(",")
            if len(parts) < 5:
                continue
            try:
                rows.append((parts[0], float(parts[4])))
            except ValueError:
                continue
    rows = [r for r in rows if 0.0 < r[1] < 200.0]   # same sanity band the collector enforces
    if not rows:
        return out
    out["rate_date"], out["rate_pct"] = rows[-1]
    tail = rows[-int(window):]
    out["rate_20d_pct"] = round(sum(v for _, v in tail) / len(tail), 4)
    out["annual_cny"] = round(float(cash_amount) * out["rate_pct"] / 100.0, 0)
    out["daily_cny"] = round(out["annual_cny"] / TRADING_DAYS_PER_YEAR, 0)
    out["basis"] = ("cash x panel close rate / 100; per session = annual / %d sessions"
                    % TRADING_DAYS_PER_YEAR)
    return out


CASH_MONEY_TAIL = 250


def cash_money_face(cash_amount, ticket=None, panel_dir=REPO_DIR, tail=CASH_MONEY_TAIL,
                    next_bar=None):
    """The order sheet's three-rate cash pricing, applied to the money this page shows.

    (r1246) The ticket learned (r1245) to price its idle half in CNY at the quote it
    actually pays today, at its own trailing mean and at the ledger's window mean; this
    page kept quoting one of the three, so the CEO one-pager and the sheet described the
    same cash at different calibers. Both documents describe the same money, so the
    function is imported from scripts/etf_book_order instead of being copied here -- a
    second copy is exactly how two faces drift apart while each still looks right.
    Unreadable inputs stay None with a stated reason, never 0.
    """
    ticket = ticket or {}
    out = {"status": "absent", "source": None, "tail": int(tail), "block": None,
           "note": None, "spot_date": None, "panel_tail": None, "spot_lag": 0,
           "next_bar": None, "forward": None}
    try:
        cash = float(cash_amount)
    except (TypeError, ValueError):
        cash = 0.0
    if cash <= 0:
        out["note"] = "现金腿金额读不出来（不是 0，是不知道）"
        return out
    # (r1246) the ticket already priced this exact money. Consume that block instead of
    # re-deriving it: round-tripping through `mean_accrual_ann_pct` (3 dp) printed 11,041
    # here against the sheet's 11,039 -- the same cash at two calibers, which is the very
    # defect this face exists to remove. Only when the two cash amounts differ (a page
    # built off a different snapshot) does this recompute, and then it refuses the window
    # row rather than borrowing the ticket's accrual for a different pile of money.
    money = ((ticket.get("cash_leg") or {}).get("money") or {})
    m_cash = money.get("cash_amount_cny")
    rows = repo_rows(CASH_LEG_SYMBOL, panel_dir)
    if m_cash is not None:
        try:
            same = abs(float(m_cash) - cash) <= 0.01
        except (TypeError, ValueError):
            same = False
        if same:
            out["block"] = money
            out["source"] = "票据 cash_leg.money（逐字消费）"
            out["status"] = ("ok" if money.get("verdict")
                             and money.get("verdict") != "CANNOT_PRICE" else "unpriced")
            if out["status"] != "ok":
                out["note"] = money.get("sentence") or "票据说这一半不可定价"
            # (r1573) consuming a block verbatim also consumes the day it was priced on.
            # The page re-reads this same panel for its headline cash line, so a ticket
            # built before the panel advanced would print two "today" rates on one
            # sheet (1.17% at 11-10 beside 1.51% at 11-11). The lag is measured against
            # the panel on disk, not against a clock.
            _spot_d = (money.get("spot") or {}).get("date")
            _tail_d = rows[-1][0].isoformat() if rows else None
            out["spot_date"] = _spot_d
            out["panel_tail"] = _tail_d
            _lag = (len([d for d, _ in rows if _spot_d < d.isoformat() <= _tail_d])
                    if (_spot_d and _tail_d and _spot_d < _tail_d) else 0)
            out["spot_lag"] = _lag
            # r1719: consuming the block verbatim also means consuming the forward window the
            # ticket priced -- recomputing it here would be the second clock on one page.
            out["forward"] = (ticket.get("cash_leg") or {}).get("forward")
            # r2667: "the ticket said it has no window" and "we never read one" are two
            # different facts, and the caller below can only tell them apart by a flag.
            # Without it the initial `forward: None` reads as an explicit claim and the
            # page prints "这一问答不了" on every ticket, including ones that carry the
            # window (r2475 family: a key that always exists is not evidence it was read).
            # Only a NON-NULL block was actually read; a null one leaves the derive path open.
            out["forward_claimed"] = out["forward"] is not None
            out["next_bar"] = (next_bar
                               or ((ticket.get("next_decision") or {}).get("grid") or {}).get("next_bar")
                               or (out["forward"] or {}).get("end_session"))
            return out
        out["note"] = ("票据那一份现金是 ¥%s，这一页是 ¥%s —— 不是同一笔钱，"
                       "所以窗口口径不往下借"
                       % (format(float(m_cash), ",.0f"), format(cash, ",.0f")))
    else:
        out["note"] = "票据没有为这一半定价（没有 cash_leg.money），窗口口径不印"
    if not rows:
        out["note"] = "%s 面板缺席" % CASH_LEG_SYMBOL
        return out
    try:
        import etf_book_order as _ORD
    except Exception as exc:                 # a broken sibling must not blank the page
        out["note"] = "定价模块取不到（%s）" % exc.__class__.__name__
        return out
    try:
        import pandas as _pd
    except Exception as exc:
        out["note"] = "pandas 不可用（%s）" % exc.__class__.__name__
        return out
    rates = _pd.Series([v for _, v in rows],
                       index=_pd.to_datetime([d.isoformat() for d, _ in rows]))
    asof = ticket.get("evidence_cutoff") or rows[-1][0].isoformat()
    blk = _ORD.cash_money(cash, rates, asof, tail=tail)
    blk["sentence"] = ((blk.get("sentence") or "") +
                       "（窗口口径缺席：这一页的现金不是票据定价的那一笔）").strip()
    out["block"] = blk
    # r1719: the forward window needs the next decision bar, and that clock lives on the ticket
    # (NDC.assess). Read it from the ticket this face was handed; absent = the block says so.
    try:
        out["next_bar"] = (next_bar or
                           (((ticket or {}).get("next_decision") or {}).get("grid") or {}).get("next_bar"))
    except AttributeError:
        out["next_bar"] = next_bar
    out["source"] = "scripts/etf_book_order.cash_money（页自己重算，无窗口行）"
    out["status"] = "ok" if blk.get("verdict") and blk["verdict"] != "CANNOT_PRICE" else "unpriced"
    if out["status"] != "ok":
        out["note"] = blk.get("sentence") or "定价面返回不可定价"
    return out


def cash_money_block(cm, page_day=None):
    """Three rates on the same cash, and what picking the flattering one would cost (r1246)."""
    L = []
    L.append("## 同一笔现金，三种利率口径差多少钱")
    L.append("")
    if cm.get("status") != "ok":
        L.append("**这一问现在答不了。** %s —— 不印 0，也不拿别的口径顶上。"
                 % (cm.get("note") or cm.get("status")))
        L.append("")
        return L
    b = cm.get("block") or {}
    cash = float(b.get("cash_amount_cny") or 0.0)
    spot = b.get("spot") or {}
    tail_b = b.get("mean_tail") or {}
    win = b.get("window") or {}
    base = spot.get("pct")
    # r1668: the word "今天" here was priced off the quote's own date, so a page rebuilt the
    # next day called Friday's rate today's. The word now follows page_day (one implementation,
    # day_word); an undated page keeps the old wording.
    _dw = day_word(page_day, spot.get("date"))
    _dw_adj = day_word_adj(page_day, spot.get("date"))
    L.append("这 ¥%s 放在逆回购里，一年赚多少取决于拿哪个利率去乘它。三个都是这张面板自己的读数、"
             "不是预测；并排印出来，是因为「按历史均值去算」会让账面以为有另一笔钱。"
             % format(cash, ",.0f"))
    L.append("")
    L.append("| 口径 | 年化 | 一年约赚 | 比%s报价 |" % _dw_adj)
    L.append("|---|---|---|---|")
    _lag = int(cm.get("spot_lag") or 0)
    if _lag:
        # r1573: this block is consumed verbatim from the ticket, so its date is the
        # ticket's build day, not this page's bar. Saying "today" over a stale quote is
        # the one thing this section must never do -- the headline re-reads the panel.
        L.append("")
        L.append("> **这一节的价格不是今天面板的价**：票据记的是 **%s** 的收盘，"
                 "本页面板已到 **%s**（落后 %d 个报价）——下表第一行是「票据上的报价」，"
                 "不是面板上那一行的报价。重发票据后这一行会自己跟上。"
                 % (cm.get("spot_date") or "?", cm.get("panel_tail") or "?", _lag))
        L.append("")

    def _row(label, pct, annual, is_base=False):
        if pct is None:
            return "| %s | — | — | — |" % label
        if is_base or base is None:
            delta = "—"
        else:
            dpct = (float(pct) - float(base)) * 100.0
            dcny = float(annual or 0) - float(spot.get("annual_cny") or 0)
            delta = "%+.0f bp / %s¥%s" % (dpct, "+" if dcny >= 0 else "-",
                                          format(abs(dcny), ",.0f"))
        return "| %s | %.2f%% | %s | %s |" % (
            label, float(pct),
            ("**¥%s**" % format(annual, ",.0f")) if annual is not None else "—", delta)

    L.append(_row("**%s**（%s）" % ("票据上的报价" if _lag else "%s报价" % _dw_adj,
                                   spot.get("date") or "—"),
                  base, spot.get("annual_cny"), is_base=True))
    L.append(_row("自己近 %d 个报价的均值" % (spot.get("quotes") or cm.get("tail") or 0),
                  tail_b.get("pct"), tail_b.get("annual_cny")))
    if win.get("pct") is not None:
        L.append(_row("账本自己走过的全窗均值", win.get("pct"), win.get("annual_cny")))
    L.append("")
    # r1750: the rows above are QUOTES; the account pays commission on every contract it
    # rolls, so the ticket's annual line now prints both calibers. A page that kept only the
    # gross column would answer "一年赚多少" with money the account cannot bank (r1718's rule:
    # two calibers on one page are named, never left for the reader to reconcile).
    _net_cny = [spot.get("net_annual_cny"), tail_b.get("net_annual_cny"),
                win.get("net_annual_cny")]
    if b.get("rolls_per_year") and _net_cny[0] is not None:
        _banked = ["按上面那个报价 **¥%s**" % format(_net_cny[0], ",.0f")]
        if _net_cny[1] is not None:
            _banked.append("按均值 ¥%s" % format(_net_cny[1], ",.0f"))
        if _net_cny[2] is not None:
            _banked.append("按全窗均值 ¥%s" % format(_net_cny[2], ",.0f"))
        L.append("- 这三行都是**毛**口径，钱不会按毛数入账：一年（按过去一年这张交易日历）要逐交易日滚 **%d** 次、"
                 "每次佣金 %gbp，全年手续费约 **¥%s**——扣掉之后入账的是 %s"
                 "（费率表同 `etf_book_cash_ladder` 的 FEE_BP，与票据同一句读法）。"
                 % (int(b["rolls_per_year"]), float(b.get("fee_bp_per_roll") or 0.0),
                    format(float(b.get("fee_cny_per_year") or 0.0), ",.0f"),
                    "、".join(_banked)))
        L.append("")
    verdict = b.get("verdict")
    if verdict == "RATES_FELL":
        L.append("**%s能拿到的是第一行。** 它比自己近一段的均值低 **%.2f pp**——"
                 "照均值算会以为一年多赚 **¥%s**，那是利率掉下来的差，不是这个月选错了票；"
                 "把历史平均收益率写进预期，等于给账面多记一笔钱。"
                 % (_dw, float(tail_b.get("pct") or 0.0) - float(base or 0.0),
                    format(abs(float(b.get("spread_vs_tail_cny") or 0.0)), ",.0f")))
    elif verdict == "RATES_ROSE":
        L.append("**%s能拿到的比自己的均值高**（%+.0f bp，一年多 **¥%s**）——季末/节前的飙高是常态，"
                 "别把这个差当成常常有，往后还是按均值算。"
                 % (_dw, (float(base or 0.0) - float(tail_b.get("pct") or 0.0)) * 100.0,
                    format(abs(float(b.get("spread_vs_tail_cny") or 0.0)), ",.0f")))
    else:
        L.append("**%s的报价就在它自己的均值上**（差 %.0f bp，在冻结的 %.0f bp 噪声带内）——"
                 "这三个口径挑哪个都不算撒谎，但利率一变，第一行就不在这了。"
                 % (_dw, abs(float(base or 0.0) - float(tail_b.get("pct") or 0.0)) * 100.0,
                    float(b.get("fall_bp") or 0.0)))
    if win.get("pct") is not None:
        L.append("")
        L.append("- 第三行是回测账本 accrued 用的利率（历史全窗均值 %.2f%%）：它说的是「过去这些年现金值多少」，"
                 "不是%s这 ¥%s 的收益率 —— 同一笔钱在首末两行之间能差 **¥%s**。"
                 % (float(win["pct"]), _dw, format(cash, ",.0f"),
                    format(abs(float(win.get("annual_cny") or 0)
                               - float(spot.get("annual_cny") or 0)), ",.0f")))
    # r1718: the ticket now also prices this money at the rate the book's headline uses, so
    # the page prints it beside the three quotes instead of leaving the reader to notice that
    # 1.26%/yr and 1.77%/yr are the same cash priced by two different instruments.
    try:
        import etf_book_order as _ORD
        _bk_lines = _ORD.cash_book_rate_md(b, basis=False)
    except Exception:
        _bk_lines = []
    if _bk_lines:
        L.append("")
        L += _bk_lines
    # r1719: every number above prices a window that has already happened. The one window the
    # reader still has to live through is priced here, from the same two rates and the ticket's
    # own next decision bar (no second clock, no second rate estimator).
    try:
        import etf_book_order as _ORD2
        # the ticket's own block when this page consumed it verbatim; otherwise derive it here
        # from the same two rates and the same next bar (never from a page clock).
        # An explicit `forward: null` means "the sheet says it has no such reading" -- do not
        # silently recompute a substitute; only a block that never claimed one is derived here.
        # r2667: `"forward" in cm` was ALWAYS true (the face's initial dict carries the key),
        # so the derive branch could never run and every page read the ticket's null as "no
        # window exists". A block that carries a window still wins; a null key (never read)
        # and a block the ticket itself could not price ("不知道下一张单落在哪一天") both
        # leave the derive path open -- this page knows the next decision bar even when the
        # ticket did not, so re-deriving here is not a second clock, it is the same clock.
        _fwd = cm.get("forward")
        if _fwd is None:
            if not cm.get("forward_claimed"):
                _fwd = _ORD2.cash_forward_window(b, cm.get("next_bar"))
        elif _fwd.get("verdict") == "CANNOT_PRICE" and cm.get("next_bar"):
            # The ticket could not price its own window ("不知道下一张单落在哪一天") while
            # this page DOES know the next decision bar. Re-derive rather than print the
            # ticket's refusal as if the window were unpriceable for everyone.
            _fwd = _ORD2.cash_forward_window(b, cm.get("next_bar"))
        _fwd_lines = _ORD2.cash_forward_md(_fwd)
    except Exception:
        _fwd_lines = []
    if _fwd_lines:
        L.append("")
        L += _fwd_lines
    L.append("- 这三个数都不是收益来源：现金的活是「不缩水」，要收益得靠上面那些票。")
    if _lag:
        L.append("- 上面那几句说的是 **%s** 那张票据的报价，不是本页面板 "
                 "**%s** 的收盘——重发票据后本节与头条才会是同一张纸上的同一个数。"
                 % (cm.get("spot_date") or "?", cm.get("panel_tail") or "?"))
    L.append("")
    return L


def zero_edge_block(cm, cost_lens_cny, lens_cny, book_cny, reading=None):
    """If this book's edge is exactly zero, what it puts on the year (r1915).

    The page prints what the cash half earns; the ticket prints what deploying costs at the
    ruler's worst case.  Read separately, a reader can carry away "the cash earns 5,099" and
    "it pays 6,055 when the edge is zero" and never subtract the two -- and 56.5% of this
    book sits in GC001.  This block is that subtraction, read from
    `etf_book_order.zero_edge_net` (one implementation, second caller, r1915) and scaled to
    this page's own risk leg with the ruler's own lens rather than a re-typed 1,000,000.

    A missing input prints which one is missing.  It never prints 0 for "unreadable": the
    difference between "the book breaks even" and "nobody read this" is why the section
    exists (r98 lineage).
    """
    L = ["## 如果这本书的 edge 恰好为零", ""]
    try:
        import etf_book_order as _ORD
    except Exception:                                          # noqa: BLE001
        L += ["**这一问现在答不了**：本页读不到 `scripts/etf_book_order.py`。缺这一行"
              "不等于「零 edge 不亏」，也不等于「这笔单不用付成本」。", ""]
        return L
    cost = None
    if cost_lens_cny is not None and lens_cny and book_cny:
        cost = float(cost_lens_cny) * float(book_cny) / float(lens_cny)
    z = _ORD.zero_edge_net((cm or {}).get("block") or {}, cost)
    if not z["available"]:
        if cost is None:
            why = ("交易成本这一半读不出（部署定价面缺，或它没带自己的镜头）")
        else:
            why = ("现金腿这一半读不出（本页现金流那一节没有可定价的报价）")
        L += ["**这一问现在答不了**：%s。缺这一行不等于「零 edge 不亏」——"
              "上面印的成本数仍然只是成本，不是净额。" % why, ""]
        return L
    L.append("按本页自己的风险腿 ¥%s 算（部署定价面的成本镜像是每百万，按本页腿占镜头的比例缩小）："
             "一年交易成本 **¥%s**；同一本书的现金腿扣掉自己的滚仓佣金后**入账** **¥%s**。"
             % (format(float(book_cny), ",.0f"), format(float(cost), ",.0f"),
                format(float(z["net_annual_cny"]), ",.0f")))
    L.append("")
    L.append("- 一对：入账 ¥%s − 交易成本 ¥%s = **%+.0f 元/年**。"
             "别把成本那一行读成「亏 %s」：差的那 ¥%s 是现金腿自己的佣金（一年滚 %s 次、每次 %g bp），"
             "不是利率差。"
             % (format(float(z["net_annual_cny"]), ",.0f"), format(float(cost), ",.0f"),
                z["net_minus_cost_cny"], format(float(cost), ",.0f"),
                format(float(z["fee_cny"] or 0.0), ",.0f"),
                z["rolls_per_year"] if z["rolls_per_year"] is not None else "?",
                float(z["fee_bp_per_roll"] or 0.0)))
    if z.get("mean_net_minus_cost_cny") is not None:
        L.append("- 一天的报价不作数：同样这笔现金按近 %s 个报价的均值、扣同样的佣金，"
                 "这一对是 **%+.0f 元/年**（利率判定 %s）。"
                 % (z.get("quotes") or "?", z["mean_net_minus_cost_cny"],
                    z.get("verdict_cash") or "?"))
    if reading and reading.get("wait_yearly_cny") is not None and lens_cny and book_cny:
        wait_here = float(reading["wait_yearly_cny"]) * float(book_cny) / float(lens_cny)
        L.append("- 同一份额的对照：等 %.1f 年换更准的尺子，每年要付 **¥%s** ——"
                 "是最硬那笔年损失的 %.1f 倍（倍率不随规模变，面上自己那对数的商）。"
                 % (float(reading.get("wait_years") or 0.0), format(wait_here, ",.0f"),
                    float(reading.get("ratio_wait_over_worst") or 0.0)))
    L.append("- 口径：成本腿来自 `%s`（%s 产出），现金入账与上面现金流那一节是同一份读数"
             "（`etf_book_order.zero_edge_net`，一次实现两个读者）；"
             "它答的是「零 edge 时这本书一年净多少」，不是选股腿的判词。"
             % (reading.get("path") if reading else "results/etf_book_deploy_price.json",
                (reading.get("generated") or "?")[:19] if reading else "?"))
    L.append("")
    return L


LADDER_TENORS = ("GC001", "GC003", "GC007", "GC014", "GC028", "GC091")
LADDER_WINDOWS_YEARS = (1, 3, 5)
# Frozen adoption rule. A longer tenor is only worth the lock-up if it pays at
# least 20bp a year MORE than rolling the 1-day leg, in BOTH the 1-year and the
# 3-year window (a single year can be a rate-regime accident), while leaving
# <=1% of the calendar with the cash uninvested (maturity landing on a weekend),
# and while being ahead in a majority of the complete calendar years on record.
LADDER_MIN_EDGE_BP = 20.0
LADDER_MAX_IDLE_SHARE = 0.01
LADDER_MIN_POSITIVE_YEAR_SHARE = 0.60
LADDER_YEARS_CHECKED = 5


def repo_rows(symbol, panel_dir=REPO_DIR):
    """(date, close) pairs from one repo panel, holding the collector's sanity band."""
    path = os.path.join(panel_dir, "%s.csv" % symbol)
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding="utf-8") as fh:
        next(fh, None)
        for line in fh:
            parts = line.strip().split(",")
            if len(parts) < 5:
                continue
            try:
                val = float(parts[4])
                if 0.0 < val < 200.0:
                    rows.append((dt.date.fromisoformat(parts[0]), val))
            except ValueError:
                continue
    return rows


def rolled_yield(rows, tenor_days, start=None, end=None):
    """Annualised return of rolling a repo of this maturity, measured on the calendar.

    A repo quote is per annum, so what the money earns is rate x days held / 365 --
    and the days held are not the tenor. One-day money bought on a Friday is lent
    over the weekend (that is why Friday's quote dips); a 3-day leg bought on a
    Thursday matures on a Sunday and the cash sits idle until Monday. Both are read
    off the panel's own calendar here instead of being assumed, and the idle days
    are returned rather than hidden: they are the reason a longer tenor can pay
    less, not more.
    """
    if not rows:
        return None
    dates = [d for d, _ in rows]
    rate = dict(rows)
    idx = [i for i, d in enumerate(dates)
           if (start is None or d >= start) and (end is None or d <= end)]
    if len(idx) < 2:
        return None
    i, last = idx[0], idx[-1]
    tot = 0.0
    days = 0
    idle = 0
    rolls = 0
    while i < last:
        d = dates[i]
        tenor = int(tenor_days)
        mat = d + dt.timedelta(days=tenor)
        j = i + 1
        while j < len(dates) and dates[j] < mat:
            j += 1
        if j > last:
            break
        accrue = (dates[j] - d).days if tenor == 1 else (mat - d).days
        tot += rate[d] / 100.0 * accrue / 365.0
        rolls += 1
        idle += max(0, (dates[j] - max(mat, d + dt.timedelta(days=accrue))).days)
        days += (dates[j] - d).days
        i = j
    if days <= 0:
        return None
    return {"realized_pct": round(tot / (days / 365.0) * 100.0, 4), "rolls": rolls,
            "idle_days": idle, "days": days,
            "idle_share": round(float(idle) / days, 4)}


def cash_ladder(cash_amount, panel_dir=REPO_DIR, tenors=LADDER_TENORS,
                windows=LADDER_WINDOWS_YEARS, years_checked=LADDER_YEARS_CHECKED,
                min_edge_bp=LADDER_MIN_EDGE_BP, max_idle_share=LADDER_MAX_IDLE_SHARE,
                min_positive_year_share=LADDER_MIN_POSITIVE_YEAR_SHARE):
    """Should the idle half be laddered out to a longer repo, or left at one day?

    The page already says "buy GC001"; the question a reader actually has is whether
    a longer tenor pays for the lock-up. It does not follow from the quotes: they are
    per annum, so a 7-day leg can only win if it clears the 1-day leg's own
    quarter-end spikes plus its maturity friction. So every tenor is rolled on the
    panel's own calendar and priced against rolling the 1-day leg in the same window.
    The adoption rule is a frozen constant (see LADDER_MIN_EDGE_BP) and the verdict is
    recomputed from those cells, never written by hand. Unreadable panels stay None.
    """
    base = tenors[0]
    base_rows = repo_rows(base, panel_dir)
    out = {"base": base, "tenors": [], "pick": None, "verdict": "NOT-ASSESSED",
           "reason": None, "cash_amount_cny": None,
           "forgotten_day_cny": None, "rolls": {}, "windows_years": list(windows),
           "as_of": None,
           "rule": {"min_edge_bp": min_edge_bp, "max_idle_share": max_idle_share,
                    "min_positive_year_share": min_positive_year_share,
                    "years_checked": years_checked,
                    "basis": ("edge must clear min_edge_bp in the 1y AND 3y windows, "
                              "idle <= max_idle_share, positive in "
                              "min_positive_year_share of complete years")}}
    if not base_rows:
        out["reason"] = "一天期面板缺席，无法做基线"
        return out
    end = base_rows[-1][0]
    # r1618: every rate in this block is read off that panel's last row, so the block
    # states which day its quotes are from -- each tenor still carries its own spot_date,
    # and a tenor whose panel ends earlier keeps its own earlier date.
    out["as_of"] = end.isoformat()
    cash = None if cash_amount is None else float(cash_amount)
    out["cash_amount_cny"] = None if (cash is None or cash <= 0) else round(cash, 2)
    base_by_window = {y: rolled_yield(base_rows, 1, end - dt.timedelta(days=365 * y), end)
                      for y in windows}
    base_spot = base_rows[-1][1]
    if out["cash_amount_cny"]:
        out["forgotten_day_cny"] = round(out["cash_amount_cny"] * base_spot / 100.0 / 365.0, 0)

    complete_years = sorted({d.year for d, _ in base_rows if d.year < end.year})[-years_checked:]

    for symbol in tenors:
        # r1851: the window must end on the day the baseline ends, or the "edge"
        # compares a longer-run leg against a shorter-run base. GC001's panel can end
        # a bar earlier than the others (the lane that refreshes it is not this
        # machine's), so the unclamped GC028 window swallowed 2026-11-18 and printed
        # 15.8bp while the same panel restricted to the base's day reads 16.6bp --
        # a permanent red that looked like a data problem.
        _rows_all = repo_rows(symbol, panel_dir)
        rows = [r for r in _rows_all if r[0] <= end]
        if _rows_all and rows and _rows_all[-1][0] > end:
            out.setdefault("clamped_to_base", []).append(
                {"symbol": symbol, "own_tail": _rows_all[-1][0].isoformat(),
                 "window_end": end.isoformat()})
        tenor_days = {"GC001": 1, "GC003": 3, "GC004": 4, "GC007": 7,
                      "GC014": 14, "GC028": 28, "GC091": 91, "GC182": 182}.get(
            symbol, int(symbol[-3:]) if symbol[-3:].isdigit() else 1)
        row = {"symbol": symbol, "tenor_days": tenor_days, "spot_pct": None,
               "spot_date": None, "mean250_pct": None, "realized": {}, "edge_bp": {},
               "rolls_1y": None, "idle_days_1y": None, "idle_share_1y": None,
               "annual_cny_spot": None, "annual_cny_realized_1y": None,
               "positive_years": None, "years_checked": None, "verdict": None,
               "reason": None}
        out["tenors"].append(row)
        if not rows:
            row["verdict"] = "NO-PANEL"
            row["reason"] = "面板缺席"
            continue
        row["spot_date"], row["spot_pct"] = rows[-1][0].isoformat(), rows[-1][1]
        tail = [v for _, v in rows[-250:]]
        row["mean250_pct"] = round(sum(tail) / len(tail), 4)
        if row["spot_pct"] is not None and out["cash_amount_cny"]:
            row["annual_cny_spot"] = round(out["cash_amount_cny"] * row["spot_pct"] / 100.0, 0)
        if symbol == base:
            row["verdict"] = "BASELINE"
            row["reason"] = "基线：一天期，季末飙高全部吃进"
        for y in windows:
            r = rolled_yield(rows, tenor_days, end - dt.timedelta(days=365 * y), end)
            if r is None:
                continue
            row["realized"][str(y)] = r
            if y == 1:
                row["rolls_1y"] = r["rolls"]
                row["idle_days_1y"] = r["idle_days"]
                row["idle_share_1y"] = r["idle_share"]
                if out["cash_amount_cny"]:
                    row["annual_cny_realized_1y"] = round(
                        out["cash_amount_cny"] * r["realized_pct"] / 100.0, 0)
            b = base_by_window.get(y)
            if b is not None and symbol != base:
                row["edge_bp"][str(y)] = round((r["realized_pct"] - b["realized_pct"]) * 100.0, 1)
        out["rolls"][symbol] = row["rolls_1y"]
        if symbol != base:
            pos = tot = 0
            for yr in complete_years:
                a = dt.date(yr, 1, 1)
                b2 = dt.date(yr, 12, 31)
                rr = rolled_yield(rows, tenor_days, a, b2)
                bb = rolled_yield(base_rows, 1, a, b2)
                if rr is None or bb is None:
                    continue
                tot += 1
                if rr["realized_pct"] > bb["realized_pct"]:
                    pos += 1
            row["positive_years"] = pos
            row["years_checked"] = tot
            e1 = row["edge_bp"].get("1")
            e3 = row["edge_bp"].get("3")

            def _over(e):
                return ("多 %.1f bp" % e) if e >= 0 else ("少 %.1f bp" % -e)

            if e1 is None or e3 is None:
                row["verdict"] = "NOT-ASSESSED"
                row["reason"] = "窗口内历史不足"
            else:
                # every failing gate is named: reporting only the first one would tell the
                # reader "idle days" when the real miss is a 12bp gap to the door
                fails = []
                if e1 < min_edge_bp or e3 < min_edge_bp:
                    fails.append("%s（1年）/ %s（3年），门槛 %.0f bp"
                                 % (_over(e1), _over(e3), min_edge_bp))
                if row["idle_share_1y"] is not None and row["idle_share_1y"] > max_idle_share:
                    fails.append("到期撞上休市日，一年空转 %d 天（%.1f%% > %.0f%%）"
                                 % (row["idle_days_1y"], row["idle_share_1y"] * 100.0,
                                    max_idle_share * 100.0))
                if tot and (float(pos) / tot) < min_positive_year_share:
                    fails.append("%d 个完整年只赢了 %d 年" % (tot, pos))
                if fails:
                    row["verdict"] = "REJECT"
                    row["reason"] = "；".join(fails)
                else:
                    row["verdict"] = "ADOPT"
                    row["reason"] = ("1年 %s / 3年 %s，%d/%d 年为正，空转 %.1f%%"
                                     % (_over(e1), _over(e3), pos, tot,
                                        (row["idle_share_1y"] or 0.0) * 100.0))

    adopted = [r for r in out["tenors"] if r["verdict"] == "ADOPT"]
    if adopted:
        best = max(adopted, key=lambda r: min(float(r["edge_bp"]["1"]),
                                              float(r["edge_bp"]["3"])))
        out["pick"] = best["symbol"]
        out["verdict"] = "ADOPT"
        out["reason"] = "%s：%s" % (best["symbol"], best["reason"])
    else:
        out["pick"] = base
        out["verdict"] = "KEEP-1D"
        rejected = [r for r in out["tenors"] if r["verdict"] == "REJECT"]
        if rejected:
            out["reason"] = "；".join("%s %s" % (r["symbol"], r["reason"]) for r in rejected)
        else:
            out["reason"] = "没有可评估的长期限腿"
    return out


def cash_handshake(cash_amount, ladder, placement_path=PLACEMENT, today=None,
                   max_age_days=PLACEMENT_MAX_AGE_DAYS, demand_rate_pct=DEMAND_RATE_PCT):
    """Is the cash where the page says it should be? (advice vs account, priced)

    The page has been telling the reader to hold every idle yuan in the 1-day repo,
    while nothing anywhere could see whether that happened -- so a reader who left it
    in the current account read the same page as one who did not. This closes the loop
    on the only side the company can observe: what the account says was placed.

    Three honesty rules, learned from this file's own earlier faces:
      - no recording -> UNRECORDED and a None gap, never "0 missing" (unread is not zero)
      - the gap is priced from the repo panel's own close minus the declared demand
        rate, so it moves with the market instead of being a typed-in number
      - a revealed fact that contradicts the book (more placed than the book holds)
        is surfaced as OVER-PLACED rather than silently clamped to a comfortable 0
    """
    out = {"status": "UNRECORDED", "recorded": False, "asof": None, "age_days": None,
           "recorded_by": None, "placements": [], "placed_cny": None, "idle_cny": None,
           "idle_share": None, "repo_rate_pct": None, "repo_rate_date": None,
           "demand_rate_pct": float(demand_rate_pct),
           "gap_annual_cny": None, "gap_daily_cny": None,
           "worst_case_annual_cny": None, "stale": None, "reason": None,
           "placement_file": _rel(placement_path, ROOT).replace("\\", "/"),
           "basis": ("idle = book cash - recorded repo placements; gap = idle x "
                     "(repo panel close - declared demand rate) / 100")}
    cash = None if cash_amount is None else float(cash_amount)
    out["cash_amount_cny"] = None if (cash is None or cash <= 0) else round(cash, 2)

    # the rate the page already quotes -- one price source, never re-read here
    base = None
    for row in (ladder or {}).get("tenors") or []:
        if row.get("symbol") == (ladder or {}).get("base"):
            base = row
            break
    if base:
        out["repo_rate_pct"] = base.get("spot_pct")
        out["repo_rate_date"] = base.get("spot_date")
    if out["cash_amount_cny"] and out["repo_rate_pct"] is not None:
        out["worst_case_annual_cny"] = round(
            out["cash_amount_cny"] * (float(out["repo_rate_pct"]) - float(demand_rate_pct))
            / 100.0, 0)

    if not os.path.exists(placement_path):
        out["reason"] = "账户实况未登记，无法判断钱在不在逆回购里"
        return out
    try:
        with open(placement_path, encoding="utf-8-sig") as fh:
            rec = json.load(fh)
    except Exception as exc:
        out["reason"] = "登记件读不动（%s）" % exc
        return out

    out["recorded_by"] = rec.get("recorded_by")
    out["asof"] = rec.get("asof")
    rows = [r for r in (rec.get("placements") or []) if isinstance(r, dict)]
    out["placements"] = [{"instrument": r.get("instrument"),
                          "amount_cny": r.get("amount_cny"),
                          "rate_pct": r.get("rate_pct"),
                          "rate_date": r.get("rate_date")} for r in rows]
    if rec.get("demand_rate_pct") is not None:
        try:
            out["demand_rate_pct"] = float(rec["demand_rate_pct"])
            if out["cash_amount_cny"] and out["repo_rate_pct"] is not None:
                out["worst_case_annual_cny"] = round(
                    out["cash_amount_cny"]
                    * (float(out["repo_rate_pct"]) - out["demand_rate_pct"]) / 100.0, 0)
        except (TypeError, ValueError):
            pass
    if str(rec.get("recorded_by") or "").strip().lower() in ("", "unrecorded", "none", "null"):
        out["reason"] = "账户实况未登记（登记件在位但没人填）"
        return out

    out["recorded"] = True
    try:
        placed = 0.0
        for r in rows:
            amt = r.get("amount_cny")
            if amt is None:
                continue
            inst = str(r.get("instrument") or "").strip()
            if inst.lower() in DEMAND_INSTRUMENTS:
                continue
            placed += float(amt)
        out["placed_cny"] = round(placed, 2)
    except (TypeError, ValueError) as exc:
        out["recorded"] = False
        out["reason"] = "登记件金额不可读（%s）" % exc
        return out

    ref = today or dt.date.today()
    if isinstance(ref, str):
        ref = dt.date.fromisoformat(ref[:10])
    if out["asof"]:
        try:
            out["age_days"] = (ref - dt.date.fromisoformat(str(out["asof"])[:10])).days
        except ValueError:
            out["age_days"] = None
    out["stale"] = (out["age_days"] is not None and out["age_days"] > int(max_age_days))

    if out["cash_amount_cny"] is None:
        out["reason"] = "账面现金不可读，无法对账"
        out["recorded"] = False
        return out

    idle = out["cash_amount_cny"] - out["placed_cny"]
    tol = max(1.0, 0.001 * out["cash_amount_cny"])
    if idle < -tol:
        out["status"] = "OVER-PLACED"
        out["idle_cny"] = 0.0
        out["idle_share"] = 0.0
        out["reason"] = ("登记的在仓金额比账面现金还多 ¥%s：登记件与账本对不上，先核账再谈缺口"
                         % format(-idle, ",.0f"))
        return out
    idle = max(0.0, idle)
    out["idle_cny"] = round(idle, 2)
    out["idle_share"] = round(idle / out["cash_amount_cny"], 4) if out["cash_amount_cny"] else None
    if out["repo_rate_pct"] is not None:
        out["gap_annual_cny"] = round(idle * (float(out["repo_rate_pct"])
                                              - out["demand_rate_pct"]) / 100.0, 0)
        out["gap_daily_cny"] = round(out["gap_annual_cny"] / TRADING_DAYS_PER_YEAR, 0)
    if idle <= tol:
        out["status"] = "IN-PLACE"
        out["reason"] = "账面现金已全部登记在逆回购里"
    elif idle >= out["cash_amount_cny"] * 0.995:
        out["status"] = "IDLE"
        out["reason"] = "登记件显示现金全部不在逆回购里（等于活期）"
    else:
        out["status"] = "PARTIAL"
        out["reason"] = "只登记了一部分"
    if out["stale"]:
        out["reason"] = ("登记于 %s（%s 天前，已过期：超过 %s 天）：先重记一次再判断；%s"
                         % (out["asof"], out["age_days"], max_age_days, out["reason"]))
    return out


STRESS_DIR = os.path.join(ROOT, "results", "etf_book_stress")
STRESS_WINDOWS = (1, 5, 20)
# r1668: bump when the cached face's own basis sentence changes (see stress_cache_digest).
STRESS_BASIS_VERSION = 2


def stress_stats(daily, windows=STRESS_WINDOWS, capital=None):
    """Worst run of `n` consecutive days for a fixed-weight book.

    `daily` is a pandas Series of (weight-applied) book returns; a name that printed no
    price on a leg simply earns nothing for that leg, which is how the research engine
    treats it too. Everything here is the same arithmetic in a different window -- no new
    assumption, no fitted model. Returns None when there is not enough history, so a
    missing panel can never be read as "this book never loses".
    """
    if daily is None or len(daily) == 0:
        return None
    s = daily.dropna()
    if len(s) == 0:
        return None
    out = {"n_days": int(len(s)), "first": str(s.index[0])[:10], "last": str(s.index[-1])[:10],
           "worst": {}, "capital_cny": capital}
    for n in windows:
        if len(s) < n:
            out["worst"]["%dd" % n] = None
            continue
        # compounded, not summed: the reader is being told what the money did over N days
        gross = (1.0 + s).cumprod() / (1.0 + s).cumprod().shift(n) - 1.0
        roll = gross.dropna()
        if len(roll) == 0:
            out["worst"]["%dd" % n] = None
            continue
        when = roll.idxmin()
        val = float(roll.min())
        row = {"pct": round(val * 100.0, 2), "end_date": str(when)[:10]}
        row["cny"] = None if capital is None else round(val * float(capital), 0)
        out["worst"]["%dd" % n] = row
    return out


def panel_fingerprint(close):
    """Content hash of the panel a replay was priced against -- not its date.

    A flip repair inside the panel rewrites today's worst window without moving today's
    date, so a cache keyed on the bar alone hands back numbers for a world that has
    since been corrected (r1374 hit exactly this on the per-tier replay; this is the
    one implementation, imported there as well).
    """
    h = hashlib.sha256()
    if close is not None and len(getattr(close, "index", [])):
        try:
            import pandas as _pd
            h.update(("shape|%d,%d" % close.shape).encode())
            h.update(_pd.util.hash_pandas_object(close.fillna(0.0), index=True)
                     .values.tobytes())
        except Exception:
            h.update(b"|unhashable")
    return h.hexdigest()


def book_returns(close, names, wts):
    """Fixed-weight book return series for a panel -- one arithmetic, both runs use it."""
    import pandas as _pd
    legs = {}
    for n, w in zip(names, wts):
        if n in close.columns:
            legs[n] = close[n].astype(float).pct_change().fillna(0.0) * w
        else:
            legs[n] = _pd.Series(0.0, index=close.index)
    return _pd.DataFrame(legs).sum(axis=1)


def flip_threshold():
    """The published repair threshold, read from its owner -- None when it cannot be read."""
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import etf_equity_alpha as A
        return float(getattr(A, "FLIP_THR", 0.35))
    except Exception:
        return None


def clean_panel(close):
    """The same panel with repairable price flips flattened -- published rule, imported.

    `etf_equity_alpha.repair_flips` is the single implementation (E270). It wants the
    open face as well; this page is close-only, so the open argument is the close face
    and the repaired open result is discarded. Returns (clean_close, n_flattened, thr),
    or (None, 0, None) when the rule cannot be imported -- no clean claim rather than a
    fabricated one.
    """
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import etf_equity_alpha as A
    except Exception:
        return None, 0, None
    thr = float(getattr(A, "FLIP_THR", 0.35))
    try:
        adj, _open_ignored, n = A.repair_flips(close, close, thr)
        return adj, int(n), thr
    except Exception:
        return None, 0, None


def contamination_block(raw_st, clean_st, n_flattened, thr):
    """Which part of the printed worst window is a data print rather than a market day.

    The stress table replays today's weights over the raw panel; the raw panel carries
    single-day quote flips (share-count changes read as -90% returns), and the book's own
    worst day sits on one of them. This block answers that question in the page's own
    construction -- same weights, same windows, the published repair applied -- instead of
    quoting a number from a different face. It decides nothing: switching production onto
    the repaired panel moves every number this book has published, which is a separate,
    deliberate decision.
    """
    out = {"flip_thr": thr, "flip_prints_flattened": int(n_flattened),
           "raw_worst": {}, "clean_worst": {}, "differs": False, "sentence": None}
    for n in STRESS_WINDOWS:
        r = ((raw_st or {}).get("worst") or {}).get("%dd" % n)
        c = ((clean_st or {}).get("worst") or {}).get("%dd" % n)
        out["raw_worst"]["%dd" % n] = None if not r else {
            "pct": r.get("pct"), "end_date": r.get("end_date"), "cny": r.get("cny")}
        out["clean_worst"]["%dd" % n] = None if not c else {
            "pct": c.get("pct"), "end_date": c.get("end_date"), "cny": c.get("cny")}
    r1 = out["raw_worst"].get("1d")
    c1 = out["clean_worst"].get("1d")
    if not r1:
        return out
    if not c1:
        out["sentence"] = ("这里没有可比对的修复版读数（修复规则没有返回本页需要的窗口，"
                           "或者它根本读不到），所以不主张这个最差日是干净还是脏。")
        return out
    out["differs"] = abs(float(r1["pct"]) - float(c1["pct"])) > 0.005
    if not out["differs"]:
        out["sentence"] = ("按同一条修复规则把面板里的单日翻转压平（共 %d 处，阈值 %.0f%%）之后，"
                           "这张表最差的一天没有变化（%+.2f%%），也就是说它是行情，不是报价。"
                           % (n_flattened, (thr or 0.0) * 100.0, float(r1["pct"])))
        return out
    out["sentence"] = ("面板里有 %d 处单日超过 %.0f%% 的报价翻转（份额变动被读成暴跌），这张表最差的一天 "
                       "%+.2f%%（%s）就是其中之一；按同一条规则（etf_equity_alpha.repair_flips，"
                       "导入未改写）把翻转压平后，最差的一天是 %+.2f%%（%s）。修与不修是一次单独的决定："
                       "它会把这本书已发布的每一个数字一起挪动，不在本页里悄悄生效。"
                       % (n_flattened, (thr or 0.0) * 100.0, float(r1["pct"]), r1.get("end_date"),
                          float(c1["pct"]), c1.get("end_date")))
    return out


def stress_cache_digest(close, priced_bar, capital, windows, order, flip_thr=None):
    """What the cached replay was computed FROM: bar, capital, weights, panel bytes.

    Every one of these can move while the priced bar stays put: a repaired print, a
    re-priced ticket (weights rescale), a different capital figure. Keying on the date
    alone would answer a question nobody asked.

    r1668: the sentence the cache hands the reader is part of what it was computed from --
    the basis used to attribute the weights to the reader's day, over whatever bar it priced,
    so a fixed wording would keep serving the old sentence forever after a repair.
    BASIS_VERSION is bumped whenever that sentence changes; a cache written under an older
    one is a MISS (r6230: no digest, no hit).
    """
    h = hashlib.sha256()
    h.update(("basis|%s" % STRESS_BASIS_VERSION).encode())
    h.update(("bar|%s|cap|%.4f|win|%s" % (
        priced_bar, float(capital or 0.0),
        ",".join(str(int(w)) for w in windows or STRESS_WINDOWS))).encode())
    h.update(("|w|" + ",".join(
        "%s:%.10f" % (o.get("symbol"), float(o.get("weight") or 0.0))
        for o in order or [])).encode())
    h.update(("|panel|" + panel_fingerprint(close)).encode())
    h.update(("|flipthr|%.4f" % (flip_thr if flip_thr is not None else -1.0)).encode())
    return h.hexdigest()


def _order_module():
    try:
        from scripts import etf_book_order as _O
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_order as _O
        except Exception:                                  # noqa: BLE001
            return None
    return _O


ERA_CAPACITY_PATH = os.path.join(ROOT, "results", "etf_book_era_capacity.json")


def era_capacity_face(path=ERA_CAPACITY_PATH):
    """The days the §准入判决 block prints beside its capacity ladder.

    r1896 bm-c: that block prints 「算到 <cutoff>，面生成于 <generated>」 and a capacity-against-line
    sentence carrying the same cutoff, and both come off results/etf_book_era_capacity.json -- but
    the page JSON carried no copy of that face, so an auditor could read the numbers and not the
    day they were computed on (the leg then had ten dates no rule could place). Read-only, never
    recomputed here; absent (present=False, not a zero) when the face is missing, so a rule that
    anchors a date against it reads "unverifiable" rather than green (r98/r1159).
    """
    out = {"present": False, "evidence_cutoff": None, "generated": None,
           "artifact": _rel(path, ROOT).replace("\\", "/")}
    try:
        d = _load(path)
    except (OSError, ValueError):
        return out
    if not isinstance(d, dict):
        return out
    out["present"] = True
    out["evidence_cutoff"] = str(d.get("evidence_cutoff") or "")[:10] or None
    out["generated"] = d.get("generated")
    return out


def admission_face(last_bar=None, path=None, order_mod=None):
    """Whether the book on THIS page may take new capital -- read off the gate's own face.

    r1573: the order sheet has carried an admission section since r1572, but the one page the
    reader opens first did not -- so a reader could read "buy these 12 names with the book's
    money" on a book the yearly gate had refused, and nothing on the page would say so.

    The reader is the card producer's own (`etf_book_order.admission_read`), imported rather
    than copied: one gate, one reader, one set of sentences (E289 -- a second implementation
    is how two papers start disagreeing about one book).
    """
    mod = order_mod if order_mod is not None else _order_module()
    if mod is None:
        return {"status": "unreadable", "readable": False, "found": False,
                "evidence_cutoff": None, "why": "order module not importable"}
    try:
        ad = mod.admission_read(last_bar, path=path)
    except Exception as exc:                                   # noqa: BLE001
        return {"status": "unreadable", "readable": False, "found": False,
                "evidence_cutoff": None, "why": "admission_read failed: %r" % (exc,)}
    ad = dict(ad or {})
    ph = ad.get("phase") or {}
    ad["status"] = ("unreadable" if not ad.get("readable")
                    else ("unevaluated" if not ad.get("found") else "ok"))
    # the bar the verdict was COMPUTED on, so `live_book_section_bars` can date this section
    # and a reader can see the gate trailing the ledger (E136: never date a face by its clock)
    ad["evidence_cutoff"] = ad.get("data_last")
    ad["panel_gap"] = bool(ad.get("data_last") and ph.get("data_last")
                           and str(ph["data_last"]) != str(ad["data_last"]))
    ad["clash"] = bool(ph.get("state") and ad.get("verdict") and ph["state"] != ad["verdict"])
    return ad


def admission_block(ad):
    """Page lines -- the card's own sentences, so the two papers cannot drift apart."""
    ad = ad or {}
    mod = _order_module()
    if mod is None:
        return ["## 准入判决（这本书能不能吃新增资本）", "",
                "- **无法核验**：执行单模块不可导入，准入判决读不出来。缺这一行不等于准入通过。", ""]
    try:
        return mod.admission_md(ad, ad.get("last_bar"))
    except Exception as exc:                                   # noqa: BLE001
        return ["## 准入判决（这本书能不能吃新增资本）", "",
                "- **无法核验**：%r。缺这一行不等于准入通过。" % (exc,), ""]


def vt_ladder_face(path=VT_LADDER_JSON, page_bar=None):
    """The rung sweep behind the admission: is the 8% target the only knob, and what
    does a gate-legal rung actually cost?

    r1613: this page printed the gate's verdict on the ADOPTED rung and stopped. The
    sweep that answers "could another rung pass" has been priced since r1486 and has
    never appeared here -- a reader saw CONDITIONAL with no way to know the ladder had
    already been walked, and (worse) no way to know that the highest-Sharpe rung is
    exactly the one the gate refuses.
    """
    try:
        d = _load(path)
    except Exception:
        d = None
    if not d or not (d.get("rungs") or []):
        return {"status": "unreadable", "readable": False, "why": "no rung rows"}

    def _num(r, k):
        v = r.get(k)
        return float(v) if isinstance(v, (int, float)) else None

    rows = d["rungs"]
    best = None
    for r in rows:
        s = _num(r, "sharpe")
        if s is not None and (best is None or s > best[0]):
            best = (s, r)
    admits = [r for r in rows if r.get("verdict") == "ADMIT"]
    tight = None
    for r in admits:
        vt = _num(r, "vol_target")
        if vt is None:
            continue
        if tight is None or vt < tight[0]:
            tight = (vt, r)
    return {"status": "ok", "readable": True,
            "evidence_cutoff": d.get("evidence_cutoff"),
            "answer": (d.get("answer") or {}).get("answer"),
            "n_rungs": len(rows),
            "n_admit": len(admits),
            "best_sharpe": ({"rung": best[1].get("rung"),
                             "sharpe": best[0],
                             "verdict": best[1].get("verdict"),
                             "cagr_pct": _num(best[1], "cagr_pct"),
                             "maxdd_pct": _num(best[1], "maxdd_pct")} if best else None),
            "tightest_admit": ({"rung": tight[1].get("rung"),
                                "vol_target": tight[0],
                                "sharpe": _num(tight[1], "sharpe"),
                                "cagr_pct": _num(tight[1], "cagr_pct"),
                                "maxdd_pct": _num(tight[1], "maxdd_pct")} if tight else None),
            "path": _rel(path)}


def _drop_two_summary(d):
    """r1616: the scale-free companion, read off the face's own block.

    Never recomputed here: the face publishes it (research/PREREG-20261113-Y4-SCALE-FREE.md)
    and this only shapes it for the page. `None` when the block is missing, so the page can
    say "not measured" instead of printing a zero.
    """
    dt2 = (d or {}).get("drop_two") or {}
    if not dt2.get("verdict"):
        return None
    rets = [r for b in (dt2.get("books") or [])
            for r in (b.get("retained") or []) if r is not None]
    return {"verdict": dt2.get("verdict"),
            "reference_retained": dt2.get("reference_retained") or [],
            "book_retained_min": min(rets) if rets else None,
            "book_retained_max": max(rets) if rets else None,
            "more_robust": dt2.get("more_robust") or [],
            "less_robust": dt2.get("less_robust") or [],
            "statistic": dt2.get("statistic")}


def vt_phases_face(path=VT_PHASES_JSON):
    """r1614: the ladder's answer is ONE calendar's answer.

    r1613 put the rung sweep on this page, and its headline -- "vt15 clears every
    frozen check" -- is true of the decision grid that sweep used. r1325 (E188: run a
    path test before adopting a rule) exists because that grid is a choice, not a fact:
    shifting the grid start a few bars inside one rebalance cycle changes which days the
    book decides. So the same seven rungs were priced on four phases, and this face
    reports what the page needs to stop implying an adoption it never tested.
    """
    try:
        d = _load(path)
    except Exception:
        d = None
    if not d or not (d.get("books") or []):
        return {"status": "unreadable", "readable": False, "why": "no phase cells"}

    books = []
    for b in d["books"]:
        j = b.get("judgement") or {}
        books.append({"rung": b.get("rung"),
                      "phases": j.get("phases"),
                      "pass_phases": j.get("pass_phases"),
                      "top2_min": j.get("top2_min"),
                      "top2_max": j.get("top2_max"),
                      "spread": j.get("spread"),
                      "margin_to_line": j.get("margin_to_line"),
                      "top2_vs_reference": j.get("top2_vs_reference"),
                      "verdict": j.get("verdict")})
    ref = d.get("reference") or {}
    rj = ref.get("judgement") or {}
    return {"status": "ok", "readable": True,
            "evidence_cutoff": d.get("evidence_cutoff"),
            "answer": d.get("answer") or {},
            "phases": d.get("phases") or [],
            "line": (d.get("gate_rules") or {}).get("top2_share_max"),
            "reference": {"verdict": rj.get("verdict"),
                          "top2_min": rj.get("top2_min"),
                          "top2_max": rj.get("top2_max"),
                          "top2_median": rj.get("top2_median"),
                          "pass_phases": rj.get("pass_phases"),
                          "phases": rj.get("phases"),
                          "cagr_pct": ((ref.get("cells") or [{}])[0]).get("cagr_pct"),
                          "names_alive_at_start": ((ref.get("cells") or [{}])[0])
                          .get("names_alive_at_start"),
                          "method": rj.get("method")},
            "books": books,
            "drop_two": _drop_two_summary(d),
            "path": _rel(path)}


def vt_phases_block(vp):
    head = ["## 同一个闸，四条决策日历", ""]
    vp = vp or {}
    if not vp.get("readable"):
        return head + ["- **无法核验**：相位面读不出来。缺这一行不等于「换档已经试过了」。", ""]
    books = vp.get("books") or []
    out = list(head)
    ans = vp.get("answer") or {}
    survivors = [b["rung"] for b in books if b.get("verdict") == "ADOPTABLE"]
    if survivors:
        out.append("- 四条日历上都过闸、且余量宽于相位噪声的档：**%s**" % "、".join(survivors))
    else:
        out.append("- 上面那七个档，把决策日历的起点在同一周期里挪几根 bar 就**每一档都至少有一条日历被拒**"
                   "（%d 档 / %d 条日历）——闸没变，变的是从哪天开始做决定。"
                   % (len(books), len(vp.get("phases") or [])))
    # The widest phase swing is the reading that decides this section: a rung whose own
    # calendar noise dwarfs its distance to the line cannot be adopted no matter what the
    # single-calendar verdict said.
    wide = max((b for b in books if b.get("spread") is not None and b.get("margin_to_line") is not None),
               key=lambda b: b["spread"], default=None)
    if wide:
        _mg = wide["margin_to_line"]
        _mg_say = ("最差的那条日历仍在线内 %.2fpp"
                   % (_mg * 100) if _mg >= 0 else
                   "最差的那条日历超出闸线 %.2fpp" % (abs(_mg) * 100))
        out.append("- 最宽的一档 %s：同一本账的 top-2 年在 **%.2f%%～%.2f%%** 之间（相位极差 %.2fpp），"
                   "闸线 %.0f%%，%s —— 所以「哪一档清门」由日历起点决定，"
                   "不由波动目标决定。"
                   % (wide["rung"], wide["top2_min"] * 100, wide["top2_max"] * 100,
                      wide["spread"] * 100, (vp.get("line") or 0.70) * 100, _mg_say))
    per = "；".join("%s %s/4" % (b["rung"], b.get("pass_phases")) for b in books[:7])
    out.append("- 逐档过闸条数：%s" % per)
    out.append("- 读法：这是**科学债**不是缺活——换档解决不了这条路径；要「能拿新钱」，"
               "要么接受满仓书、要么换一条判据面以外的新路径。")
    # r1615: the same line, read on a book that makes no decisions at all.
    ref = vp.get("reference") or {}
    if ref.get("verdict") == "REFERENCE_ALSO_REFUSED" and ref.get("top2_median") is not None:
        out.append("- 这条线本身也过不了：**同一个池子等权全持**（开盘时约 %s 只、零选择、零择时、零成本），"
                   "它的 top-2 年占比是 **%.1f%%～%.1f%%**，0/%s 条日历过闸（年化只有 %.1f%%、"
                   "回撤却更深）——闸线 %.0f%%。所以上面那七个档被拒，不是因为它们比这个池子更集中："
                   "七档的集中度只有这个参考的 **%.0f%%～%.0f%%**。"
                   % (ref.get("names_alive_at_start") or "?",
                      (ref.get("top2_min") or 0) * 100, (ref.get("top2_max") or 0) * 100,
                      ref.get("phases") or "?",
                      (ref.get("cagr_pct") or 0) * 100,
                      (vp.get("line") or 0.70) * 100,
                      min([b["top2_vs_reference"] for b in books
                           if b.get("top2_vs_reference")] or [0]) * 100,
                      max([b["top2_vs_reference"] for b in books
                           if b.get("top2_vs_reference")] or [0]) * 100))
        out.append("- 换句话说：这个 top-2 占比的**分母是各年净收益之和**，收益低的账（比如上面那个等权参考）"
                   "分母小，两年就能占满——它量的同时是「集中」和「赚得少」。"
                   "跨不同收益水平的书比这条绝对线会失真；能比的是**同形态的相对读数**（上句的百分比）。"
                   "这不构成任何一档被采纳的理由。")
    elif ref.get("verdict") == "REFERENCE_CLEARS":
        out.append("- 反向对照：同一个池子等权全持能过这条线（%s/%s 条日历），说明这条线在本形态上"
                   "**可以**通过，档被拒就是档自己的事。" % (ref.get("pass_phases"),
                                                    ref.get("phases")))
    # r1616: the scale-free companion. Two lines, because the honest reading is two-sided:
    # the shape leans on its two best years far more than the books do, and yet on the
    # worst calendar the books keep only a fifth of their growth themselves. Which side is
    # true is read off the verdict, never written into the sentence as a constant.
    d2 = vp.get("drop_two") or {}
    if d2.get("reference_retained") and d2.get("book_retained_min") is not None:
        _rr = d2["reference_retained"]
        _head = ("- 换个问法（尺度无关，预注册口径）：把**最好的两年换成这本书自己的中位年**再看还剩多少增长。"
                 "同一个池子等权全持只剩 **%.0f%%～%.0f%%**，而七档书还剩 **%.0f%%～%.0f%%**"
                 % (min(_rr) * 100, max(_rr) * 100,
                    d2["book_retained_min"] * 100, d2["book_retained_max"] * 100))
        if d2.get("verdict") == "BOOKS_STAND_WITHOUT_THEIR_TWO_BEST_YEARS":
            out.append(_head + "，%d 条日历上每一档都高于这个参考——"
                       "**被这条线偏爱的那个形态，才是靠两年活着的那个**。"
                       % len(vp.get("phases") or []))
        elif d2.get("verdict") == "AT_LEAST_ONE_BOOK_RESTS_ON_TWO_YEARS":
            out.append(_head + "——这个参考比书更稳，说明**至少一档书的增长确实靠在最好的两年上**，"
                       "这不是尺子的问题。")
        else:
            out.append(_head + "——两条臂互有胜负，**没有一条干净的读数**，"
                       "不许降级成「大致相当」。")
        out.append("- 但同一句话必须带日历：最差的那条日历上，书自己也只剩 **%.0f%%**；"
                   "而且这个读数**不参与准入**，上面那个 answer 一个字没变。"
                   % (d2["book_retained_min"] * 100))
    out.append("- 数据到 %s（相位面 evidence_cutoff，非本页 bar），出处 %s"
               % (vp.get("evidence_cutoff") or "未标注", vp.get("path") or "?"))
    out.append("")
    return out


def derisk_face(path=DERISK_JSON):
    """r1658: "de-risk only in the bad states" is the reader's next idea after the ladder.

    The family is priced and published (scripts/etf_book_derisk_rule.py, frozen
    thresholds declared before the run, no threshold searched) and four rules were put
    through the same year gate. The page printed the ladder's dead end and dropped this,
    so the reader could only conclude nobody had tried -- which is the wrong conclusion
    to hand a CEO deciding whether to keep paying for a third road.

    Every number is copied off the face (E288 lineage: one implementation); nothing is
    recomputed here, and an unreadable face is reported as unreadable.
    """
    try:
        d = _load(path)
    except Exception:
        d = None
    if not d or not (d.get("answer") or {}).get("answer"):
        return {"status": "unreadable", "readable": False, "why": "no answer block"}

    def _n(x, k):
        v = (x or {}).get(k)
        return float(v) if isinstance(v, (int, float)) else None

    ans = d.get("answer") or {}
    mech = []
    for m in (ans.get("mechanism") or []):
        mech.append({"rule": m.get("rule"),
                     "de_risk_share": _n(m, "de_risk_share"),
                     "annual_sum_pp": _n(m, "annual_sum_pp"),
                     "delta_annual_sum_pp": _n(m, "delta_annual_sum_pp"),
                     "top2_share": _n(m, "top2_share"),
                     "delta_top2": _n(m, "delta_top2"),
                     "delta_maxdd_pp": _n(m, "delta_maxdd_pp")})
    verdicts = {r.get("rule"): r.get("verdict") for r in (d.get("rules") or [])}
    inst = d.get("instrument") or {}
    # how many calendars were walked: read off the face's own phase test, never assumed
    n_phases = None
    for _pt in (d.get("phase_test") or {}).values():
        if isinstance(_pt, dict) and (_pt.get("phases") or []):
            n_phases = len(_pt["phases"])
            break
    return {"status": "ok", "readable": True,
            "n_phases": n_phases,
            "evidence_cutoff": d.get("evidence_cutoff"),
            "asof": d.get("asof"),
            "line": (d.get("gate_rules") or {}).get("top2_share_max"),
            "frozen": d.get("frozen_parameters") or {},
            "answer": ans.get("answer"),
            "closest_rule": ans.get("closest_rule"),
            "closest_fails": ans.get("closest_fails") or [],
            "phase_dependent": ans.get("phase_dependent_rules") or [],
            "phase_stable_pass": ans.get("phase_stable_pass_rules") or [],
            "mechanism": mech,
            "verdicts": verdicts,
            "instrument": {k: {"top2_min": _n(v, "top2_min"),
                               "top2_max": _n(v, "top2_max"),
                               "spread_pp": _n(v, "spread_pp"),
                               "straddles_line": v.get("straddles_line"),
                               "distance_to_line_pp": _n(v, "distance_to_line_pp")}
                           for k, v in (inst.get("rules") or {}).items()},
            "control_straddles": (inst.get("control") or {}).get("straddles_line"),
            "path": _rel(path)}


DESK_SHEET = os.path.join(ROOT, "results", "idx_fut_desk_sheet.json")
CARRY_RISK = os.path.join(ROOT, "results", "idx_fut_carry_risk.json")
CARRY_CAPITAL = os.path.join(ROOT, "results", "idx_fut_carry_capital.json")
ROLL_GAP = os.path.join(ROOT, "results", "idx_fut_roll_gap.json")


def futures_sleeve_face():
    """The index-futures carry sleeve, read off the two published faces.

    r1708: twenty rounds went into pricing an index-futures carry sleeve and the page a
    CEO opens never carried one line of it -- a whole line of work with no reader. Every
    number here is copied off the desk sheet (and the risk face for the caveat that the
    +0.3 Sharpe is a spread blend), never recomputed: one implementation, E288 lineage.
    """
    ds = _load(DESK_SHEET) if os.path.exists(DESK_SHEET) else {}
    cr = _load(CARRY_RISK) if os.path.exists(CARRY_RISK) else {}
    rows = ds.get("rows") or {}
    if not isinstance(rows, dict) or not rows:
        return {"status": "unreadable", "readable": False,
                "why": "results/idx_fut_desk_sheet.json has no rows block"}

    def _num(x, k=None):
        v = (x or {}).get(k) if k else x
        return float(v) if isinstance(v, (int, float)) else None

    out_rows = []
    for prod in ("IC", "IF", "IH", "IM"):
        r = rows.get(prod) or {}
        if not r:
            continue
        v = ((cr.get("products") or {}).get(prod) or {})
        blend = v.get("blend_best") or {}
        out_rows.append({
            "product": prod,
            "capital_cny": _num(r, "capital_cny"),
            "notional_per_lot_cny": _num(r, "notional_per_lot_cny"),
            "cash_lots_at_stated_capital": _num(r, "cash_lots_at_stated_capital"),
            "lots_that_survive_index_worst": _num(r, "lots_that_survive_index_worst_without_a_call"),
            "carry_ann_compound_pct": _num(r, "carry_ann_compound_pct"),
            "gap_net_pp": _num(r.get("gap_after_roll_cost_pp") or {}, "measured_median"),
            "index_worst_drawdown_pct": _num(r, "index_worst_drawdown_pct"),
            "verdict": v.get("verdict"),
            "blend_gain_sharpe": _num(v, "blend_gain_sharpe"),
            "blend_lambda": _num(blend, "lambda"),
            # r1712: the carry above rides a roll-day rule; the risk face now publishes how
            # far the two rulers disagree on the same window.
            "carry_caliber": v.get("roll_caliber") or None,
        })
    if not out_rows:
        return {"status": "unreadable", "readable": False,
                "why": "the desk sheet carries none of IC/IF/IH/IM"}
    book = ds.get("book") or {}
    _cut = ds.get("evidence_cutoff")
    # r1793: two legs, one stamp. The notional is struck on the futures contract panel's last
    # bar, the carry/verdict on the source face -- and on 11-16 those were 11-13 and 11-16, so
    # this section printed "2026-11-16" over prices that were three sessions old. Publish the
    # bar each number was actually struck on and the section cannot claim the newer one.
    _legs = {}
    for r in out_rows:
        _legs[r["product"]] = (rows.get(r["product"]) or {}).get("cutoff")
    _bars = [b for b in _legs.values() if isinstance(b, str) and b]
    _behind = sorted(p for p, b in _legs.items()
                     if isinstance(b, str) and _cut and b < str(_cut))
    _priced = min(_bars + ([str(_cut)] if _cut else [])) if (_bars or _cut) else None
    # r1794: when every row was refused for a short panel, the page must print the size of
    # the shortfall -- otherwise "carry: ?" reads as "there is nothing to measure".
    _first = next(iter(rows.values()), {}) if isinstance(rows, dict) else {}
    _short = {"status": _first.get("source_status"),
              "short_days": _first.get("source_short_days"),
              "priced_days": _first.get("source_priced_days"),
              "need_days": _first.get("source_need_days"),
              "panel_span": _first.get("source_panel_span")}
    return {"status": "ok", "readable": True,
            "panel_shortfall": _short,
            "evidence_cutoff": ds.get("evidence_cutoff"),
            # the oldest bar any printed number here was struck on, named with the legs behind
            "priced_bar": _priced,
            "leg_bars": _legs,
            "legs_behind": _behind,
            "capital_cny": out_rows[0].get("capital_cny"),
            "book": {"ann_compound_pct": _num(book, "ann_compound_pct"),
                     "sharpe": _num(book, "sharpe")},
            "candidates": ds.get("candidates") or [],
            "rows": out_rows,
            "desk_path": _rel(DESK_SHEET),
            "risk_path": _rel(CARRY_RISK),
            "risk_note": ((cr.get("verdict") or {}).get("note") or None)}


def derisk_block(dk):
    """The third road, printed as a dead end with its own measurements.

    Three sentences carry the structure and none of them is a constant written here:
    (1) how many rules were priced and whether any clears (answer + verdict column);
    (2) the closest one, and the reason it is not a rule (phase list, not a verdict);
    (3) what de-risking does to the line it has to clear -- read off delta_top2, because
        a smaller book has a smaller denominator, so cutting exposure can move the
        share UP. That is the counter-intuitive half; if the face ever prints a rule
        whose delta_top2 is negative, this sentence must change with it.
    """
    head = ["## 只在坏状态下减仓呢（这条更聪明的路，测过了）", ""]
    dk = dk or {}
    if not dk.get("readable"):
        return head + ["- **无法核验**：降风险规则面读不出来。缺这一行不等于「这条思路没人试过」。", ""]
    out = list(head)
    mech = dk.get("mechanism") or []
    n = len(mech)
    line = dk.get("line")
    line_say = ("%.0f%%" % (line * 100)) if isinstance(line, (int, float)) else "?"

    if dk.get("answer") == "NO_RULE_CLEARS_BOTH":
        out.append("- 答案：**%d 条规则，没有一条同时做到「过年度闸」和「买到回撤」**（%s）。"
                   "阈值是跑之前写死的（回撤 %.0f%% 减半 / %.0f%% 砍到四分之一、200 日趋势线、"
                   "60 日亏损窗里才启用 8%% 波动目标），没有回头搜过参数——所以这不是「没调好」，"
                   "是这个家族本身。"
                   % (n, "answer=NO_RULE_CLEARS_BOTH",
                      (dk.get("frozen") or {}).get("dd_soft_pct") or 0,
                      (dk.get("frozen") or {}).get("dd_hard_pct") or 0))
    else:
        out.append("- 答案：%s（%d 条规则）。" % (dk.get("answer"), n))

    out.append("")
    out.append("| 规则 | 多久在减仓 | 年化合计 pp（对不动） | top-2 年占比（对不动） | 最大回撤改善 | 判决 |")
    out.append("|---|---|---|---|---|---|")
    for m in mech:
        out.append("| %s | %s | %s | %s | %s | %s |"
                   % (m.get("rule"),
                      ("%.1f%%" % (m["de_risk_share"] * 100)) if m.get("de_risk_share") is not None else "?",
                      ("%.1f（%+0.1f）" % (m["annual_sum_pp"], m["delta_annual_sum_pp"]))
                      if m.get("annual_sum_pp") is not None and m.get("delta_annual_sum_pp") is not None else "?",
                      ("%.1f%%（%+.1fpp）" % (m["top2_share"] * 100, m["delta_top2"] * 100))
                      if m.get("top2_share") is not None and m.get("delta_top2") is not None else "?",
                      ("%.2fpp" % m["delta_maxdd_pp"]) if m.get("delta_maxdd_pp") is not None else "?",
                      (dk.get("verdicts") or {}).get(m.get("rule")) or "?"))
    out.append("")

    closest = dk.get("closest_rule")
    cm = next((m for m in mech if m.get("rule") == closest), None)
    phase_dep = dk.get("phase_dependent") or []
    _np = dk.get("n_phases")
    _cal = ("%d 条日历" % _np) if _np else "多条日历"
    if cm and cm.get("top2_share") is not None and isinstance(line, (int, float)):
        gap_pp = (cm["top2_share"] - line) * 100
        # the phase list is the reason, not a footnote: a rung that clears on some starts
        # and fails on others is a calendar effect (r1325), so it cannot be adopted
        _why = ("，但它**不是一条规则**：在 %s里只是部分日历上过闸（%s 都这样），"
                "换一个起点就不过——按 r1325 的口径这不能采用"
                % (_cal, "、".join(phase_dep))) if closest in phase_dep else ""
        out.append("- 最接近的一条是 **%s**：top-2 年占比 %.2f%%，闸线 %.0f%%，"
                   "**差 %.2fpp**；它同时买到最大回撤改善 %.2fpp%s。"
                   % (closest, cm["top2_share"] * 100, line * 100, gap_pp,
                      cm.get("delta_maxdd_pp") or 0.0, _why))

    up = [m for m in mech if (m.get("delta_top2") or 0) > 0]
    if up and len(up) == len(mech):
        worst = max(mech, key=lambda m: m["delta_top2"])
        out.append("- 但要注意方向：**每一条减仓规则都让 top-2 年占比往上涨**（%s 最多，%+.2fpp）。"
                   "原因是这个占比的分母是各年净收益之和——把书变小，分母掉得比两年掉的更快，"
                   "所以「减仓＝更安全」在这一行上是反的。"
                   % (worst.get("rule"), worst["delta_top2"] * 100))
    elif up:
        out.append("- 方向：%d/%d 条规则让 top-2 年占比上涨（最多 %s %+.2fpp），"
                   "不是每一条都如此。"
                   % (len(up), len(mech), max(up, key=lambda m: m["delta_top2"]).get("rule"),
                      max(m["delta_top2"] for m in up) * 100))

    inst = dk.get("instrument") or {}
    if inst:
        _line_v = line if isinstance(line, (int, float)) else 0.70
        stable = dk.get("phase_stable_pass") or []
        for k, v in sorted(inst.items()):
            if v.get("straddles_line") is False and (v.get("top2_min") or 0) > _line_v:
                out.append("- %s从头到尾都过不了的：**%s**（它自己的 top-2 年在 %.1f%%～%.1f%% 之间，"
                           "每一条都在闸线 %.0f%% 上方）——这不是「再等几年就行」，是更差。"
                           % (_cal, k, (v.get("top2_min") or 0) * 100, (v.get("top2_max") or 0) * 100,
                              _line_v * 100))
        if not stable:
            out.append("- %s上都过闸的规则：**没有**。" % _cal)
    out.append("- 结论：**这条路不是没想到，是测过并封死了**。要让这本书吃新钱，"
               "要么接受满仓书的回撤，要么换一条判据（不是再换一个波动目标或减仓阈值）。")
    out.append("- 数据到 %s（规则面 evidence_cutoff，非本页 bar；跑于 %s），出处 %s"
               % (dk.get("evidence_cutoff") or "未标注", dk.get("asof") or "未标注",
                  dk.get("path") or "?"))
    out.append("")
    return out


def year_gate_caliber_block(yg, page_bar=None):
    """r1801: one line, three algorithms -- printed side by side, never one at a time.

    The year gate publishes three readings of the same line (top-2 share of yearly net) on
    one book: the frozen net-sum (partial years in the denominator), the full-years-only
    sibling, and -- since r1798 -- the caliber the ticket actually promises (decide on the
    close, own it from the next open).  The admission section quotes two of them in passing;
    a reader who meets only two cannot tell whether the line is an artifact of whichever
    arithmetic was in use.  This block puts all three in one table and re-reads the two
    places the net-sum is stored against each other, so a face whose own copies disagree is
    caught here instead of being cited.

    Two sentences must never be folded into one: (1) this line is a DIAGNOSTIC --
    `decision.diagnostics_have_no_veto` names Y4, and the verdict that admits or refuses the
    book is the three veto rulers; (2) a missing block is "cannot read", never "the three
    agree" and never a zero.
    """
    head = ["## 同一条线，三种算法各读一遍", ""]
    cal = yg.get("caliber") if isinstance(yg, dict) else None
    if (not isinstance(cal, dict) or not isinstance(cal.get("entry_lag0"), dict)
            or not isinstance(cal.get("entry_lag1"), dict)):
        return head + ["- **读不出来**：年闸面这一趟没有印两种成交口径的读数"
                       "（缺这一行不等于「几种算法一样」）。", ""]

    def _num(d, k):
        v = (d or {}).get(k)
        return float(v) if isinstance(v, (int, float)) else None

    lag0, lag1 = cal["entry_lag0"], cal["entry_lag1"]
    line = _num(cal, "line_top2_share_max_pct")
    s0, s1 = _num(lag0, "top2_share_pct"), _num(lag1, "top2_share_pct")
    c0, c1 = _num(lag0, "cagr_pct"), _num(lag1, "cagr_pct")
    p0, p1 = lag0.get("passes"), lag1.get("passes")
    if s0 is None or s1 is None:
        return head + ["- **读不出来**：这一趟的 `caliber` 块里两种口径的集中度没有数"
                       "（缺这一行不等于「几种算法一样」）。", ""]

    books = yg.get("books") or []
    b0 = books[0] if books and isinstance(books[0], dict) else {}
    ym = b0.get("year_metrics") or {}
    net, full = _num(ym, "top2_share"), _num(ym, "top2_share_full_only")
    net_pct = None if net is None else net * 100.0
    full_pct = None if full is None else full * 100.0

    def _gap(v):
        if v is None or line is None:
            return "?"
        d = v - line
        tag = "高出" if d > 0 else ("低于" if d < 0 else "正好压")
        return "%s %.2fpp" % (tag, abs(d))

    out = list(head)
    out.append("- 准入那一节顺手引了其中两个读数；这张面其实印了**三读**。三读并列，才能看"
               "出「不过线」不是某一种算法算出来的：" if line is not None else
               "- 准入那一节顺手引了其中两个读数；这张面其实印了**三读**（闸线这笔面没印）：")
    out.append("")
    out.append("| 算法 | top-2 年占比 | 对闸线 %s | 这是什么 |"
               % (("%.2f%%" % line) if line is not None else "（未印）"))
    out.append("|---|---|---|---|")
    out.append("| 净和（不完整年也进分母） | %s | %s | 冻结线，本单认这一个 |"
               % (("%.2f%%" % net_pct) if net_pct is not None else "未印", _gap(net_pct)))
    out.append("| 只算完整年 | %s | %s | 同一张面的兄弟口径 |"
               % (("%.2f%%" % full_pct) if full_pct is not None else "未印", _gap(full_pct)))
    out.append("| 可成交（次日开盘才买得进） | %.2f%% | %s | 卡上声明的执行 |"
               % (s1, _gap(s1)))
    out.append("")

    # the same number is stored in two places on this one face: the book's own year metrics
    # and the caliber block's lag-0 arm.  If they disagree, the table above is not one book.
    if net_pct is not None and abs(net_pct - s0) > 0.011:
        out.append("- **这张面自己两处对不上**：`books[0].year_metrics.top2_share` 是 **%.2f%%**，"
                   "`caliber.entry_lag0` 却是 **%.2f%%**——先按「读不出来」处理，上面的表别引用。"
                   % (net_pct, s0))
        out.append("")
        return out

    gap = s1 - s0
    claimed = _num(cal, "top2_gap_pp")
    if claimed is not None and abs(gap - claimed) > 0.011:
        out.append("- **口径块自己对不上**：两个读数相减是 **%+.2fpp**，块里写的却是 **%+.2fpp**"
                   "——先按「读不出来」处理，别引用这一行。" % (gap, claimed))
        out.append("")
        return out

    if c0 is not None and c1 is not None:
        out.append("- 越往真实成交走，这条线**越高**：年化 **%.2f%% → %.2f%%**（%+.2fpp），"
                   "集中度 **%+.2fpp**。执行延迟少赚的是收益，留下的是更集中的收益——"
                   "所以这条线不是口径造成的假象，它在真实成交下更站得住。"
                   % (c0, c1, c1 - c0, gap))
    else:
        out.append("- 口径让集中度 **%+.2fpp**（年化两读有一侧没印，不做比较）。" % gap)

    if p0 is not None and p1 is not None:
        if bool(p0) and bool(p1):
            out.append("- 两种成交口径**都过**这条线（面自己两侧 `passes` 都是 true）。")
        elif not bool(p0) and not bool(p1):
            out.append("- 两种成交口径**都过不了**这条线（面自己两侧 `passes` 都是 false）。")
        else:
            out.append("- **闸两边**：一种口径过、一种不过（`passes` = %s / %s）——这时换算术"
                       "才有意义，别把两句话合起来读。" % (bool(p0), bool(p1)))

    moved = (p0 is not None and p1 is not None and bool(p0) != bool(p1))
    said = cal.get("verdict")
    if said and "KEEPS" in str(said) and moved:
        out.append("- **面自己矛盾**：块写 **%s**（判词不移动），可两侧 `passes` 是不同的。"
                   "这一天先别引用判词。" % said)
    elif said and "FLIPS" in str(said) and not moved:
        out.append("- **面自己矛盾**：块写 **%s**（判词移动），可两侧 `passes` 相同。"
                   "这一天先别引用判词。" % said)
    elif said:
        out.append("- 判词 **%s**：口径%s移动判词。" % (said, "**移动了**" if moved else "不"))
    else:
        out.append("- 判词：这一趟面没印（不按「不移动」默认读）。")

    dec = yg.get("decision") if isinstance(yg, dict) else None
    dec = dec if isinstance(dec, dict) else {}
    if "Y4_top2_share" in (dec.get("diagnostics_have_no_veto") or []):
        reads = dec.get("reads") or {}
        bits = []
        if reads.get("oos_sharpe") is not None and reads.get("oos_sharpe_min") is not None:
            bits.append("样本外夏普 %.2f（线 %.2f）" % (reads["oos_sharpe"], reads["oos_sharpe_min"]))
        if (reads.get("cagr_after_cost_pct") is not None
                and reads.get("cagr_min_pct") is not None):
            bits.append("扣费年化 %.2f%%（线 %.1f%%）"
                        % (reads["cagr_after_cost_pct"], reads["cagr_min_pct"]))
        caps = reads.get("capacity_by_capital") or {}
        cap = caps.get(reads.get("capacity_veto_lens") or "") or {}
        if cap.get("impact_pct_of_adv") is not None and reads.get("impact_max_pct_of_adv") is not None:
            bits.append("容量 %.3f%% ADV（线 %.1f%%）"
                        % (cap["impact_pct_of_adv"], reads["impact_max_pct_of_adv"]))
        out.append("- 但这条线在本司是**诊断行不是否决行**（`decision.diagnostics_have_no_veto` "
                   "点名 Y4）：放不放行看那三项否决尺，当前判词 **%s**%s。"
                   "所以「集中度不过这条线」不拦这张单，它改的是你怎么读这本书赚钱。"
                   % (dec.get("verdict") or "未印",
                      ("（%s）" % "，".join(bits)) if bits else ""))

    last = ((yg.get("data") or {}) if isinstance(yg, dict) else {}).get("last")
    tail = ""
    if isinstance(page_bar, str) and last and page_bar != last:
        tail = "；本页 bar 是 **%s**，不是同一根 bar，三个数各按自己的那句读" % page_bar
    out.append("- 数据到 %s（年闸面自己的 bar）%s，跑于 %s；出处 `results/etf_book_year_gate/"
               "YEAR-GATE.json`（本页只读不重算）。"
               % (last or "未标注", tail, yg.get("asof") or "未标注"))
    out.append("")
    return out


def futures_sleeve_block(fs):
    """The index-futures carry sleeve, as three sentences a reader can act on.

    r1708. Nothing in this block is a constant of the code:
    (1) which contracts the stated capital can pay for in CASH (`cash_lots_at_stated_capital`)
        -- and a notional larger than the whole account is the answer "none of them", which
        is a different sentence from "we did not look";
    (2) the yield of the ones it can hold, printed beside the book's own yield;
    (3) the risk face's +0.3 Sharpe is the futures-minus-index spread, which needs a short
        index leg this desk does not have (the face's own realizable note). A reader who
        takes that number as buyable would buy index beta and call it carry.
    """
    head = ["## 要不要用期货把指数那部分换掉（这条线跑了二十多轮）", ""]
    fs = fs or {}
    if not fs.get("readable"):
        return head + ["- **无法核验**：期货晨表读不出来，所以这一节既没有答案，"
                       "也不该被读成任何方向的答案。", ""]
    rows = fs.get("rows") or []
    cap = fs.get("capital_cny")
    book = fs.get("book") or {}
    book_ann = book.get("ann_compound_pct")
    cap_say = format(cap or 0, ",.0f")
    out = list(head)

    cash = [r for r in rows if (r.get("cash_lots_at_stated_capital") or 0) >= 1]
    if cash:
        best = max(cash, key=lambda r: r.get("carry_ann_compound_pct") or 0)
        out.append("- 一句话：**这个账户能付现金买下的合约只有 %s**（一手名义 %s 元，账户 %s 元），"
                   "它一年赚 **%.2f%%**，而这本书自己一年赚 **%.2f%%**。"
                   % ("、".join(r["product"] for r in cash),
                      format(best.get("notional_per_lot_cny") or 0, ",.0f"), cap_say,
                      best.get("carry_ann_compound_pct") or 0.0, book_ann or 0.0))
        out.append("- 所以结论是**不换**：不是这条线不成立，是它在这么小的账户上没有位置。")
    else:
        cheap = min(rows, key=lambda r: r.get("notional_per_lot_cny") or 0)
        out.append("- 一句话：**一张都买不起**——最便宜的一手（%s）名义 %s 元，"
                   "比 %s 元的整个账户还大，其余更大。"
                   % (cheap.get("product"), format(cheap.get("notional_per_lot_cny") or 0, ",.0f"),
                      cap_say))
        out.append("- 所以结论是**不换**：这个规模的账户没有一条能用现金持有一张指数期货的路径。")

    out.append("")
    out.append("| 合约 | 一手名义 | 这账户能付现金几手 | 扛过指数全史最坏回撤还剩几手 | 年均 carry | 把 ETF 换成期货的净差 |")
    out.append("|---|---|---|---|---|---|")
    for r in rows:
        out.append("| %s | %s | %s | %s | %s | %s |"
                   % (r.get("product"),
                      format(r.get("notional_per_lot_cny") or 0, ",.0f"),
                      "-" if r.get("cash_lots_at_stated_capital") is None
                      else "%d" % int(r["cash_lots_at_stated_capital"]),
                      "-" if r.get("lots_that_survive_index_worst") is None
                      else "%d" % int(r["lots_that_survive_index_worst"]),
                      "?" if r.get("carry_ann_compound_pct") is None
                      else "%.2f%%/年" % r["carry_ann_compound_pct"],
                      "?" if r.get("gap_net_pp") is None else "%+.2fpp" % r["gap_net_pp"]))
    out.append("")

    out.append("")

    # r1794: the carry column can be a column of "?" for one reason only -- the contract
    # panel is shorter than the face's own floor. Name it with its size, so "?" stops
    # reading like "nothing was measured".
    _sh = fs.get("panel_shortfall") or {}
    if (_sh.get("status") and _sh.get("priced_days") is not None
            and all(r.get("carry_ann_compound_pct") is None for r in rows)):
        _span = _sh.get("panel_span") or [None, None]
        out.append("- **carry 为什么是问号**：逐合约面板只攒到 %s 天（%s..%s），这条线自己要求 %s 天，"
                   "差 %s 天。缺的是合约级历史，不是这条思路的答案——所以这一节现在给不出方向，"
                   "也不该被读成「不成立」。"
                   % (_sh.get("priced_days"), _span[0] or "?",
                      _span[1] or "?", _sh.get("need_days"),
                      _sh.get("short_days")))
        out.append("")

    ratio = [(r.get("product"), (r.get("notional_per_lot_cny") or 0.0) / cap)
             for r in rows] if cap else []
    over = [x for x in ratio if x[1] > 1.0]
    if over:
        w = max(over, key=lambda x: x[1])
        out.append("- **一手就是一本账**：%s 一手的名义是这个账户的 %.2f 倍——买一手等于把整个账户押上去，"
                   "而且还要借 %.2f 倍。这一行不是「仓位小一点」，是没有小一点的仓位。"
                   % (w[0], w[1], w[1] - 1.0))

    gains = [(r.get("product"), r.get("blend_gain_sharpe")) for r in rows
             if (r.get("blend_gain_sharpe") or 0) > 0]
    if gains:
        top = max(gains, key=lambda x: x[1])
        out.append("- 风险面上那个 **%+.3f 的夏普**（%s）**不能买**：那个混合用的是「期货减指数」的价差，"
                   "要有条**指数空腿**才能把它隔离出来，这条腿本所借不到——这是那张风险面自己写的。"
                   "能买到的是上表的净差列（把 ETF 换成期货），不是这个夏普。"
                   % (top[1], top[0]))

    cand = fs.get("candidates") or []
    if cand:
        out.append("- 风险面把 %s 列为「值得往前定价的袖」，不是已建仓：它的读数全在样本内，保证金是假设值。"
                   "在账户买得起一手之前，这一行没有可执行的含义。" % "、".join(cand))
    # r1712: the carry column above is a point estimate off a roll-day rule; print the band
    # the two published rulers put around it instead of letting one figure pass as measured.
    calib = [(r.get("product"), r.get("carry_caliber"))
             for r in rows if ((r.get("carry_caliber") or {}).get("spread_pp") is not None)]
    if calib:
        _cp, _cc = max(calib, key=lambda x: x[1]["spread_pp"])
        out.append("- **上表的 carry 有一条 %.2fpp 的口径带**（最宽的是 %s）：同一段窗口，按换月阈值认 "
                   "%.2f%%/年，按日历锚认 %.2f%%/年——阈值那把会漏掉 %s 个换月日。所以表里的单个 carry 数字"
                   "落在带里就是口径选择，不是测量；这条线要定，先定尺子（本所风险面自己每次最大持仓切换都算，"
                   "既不是这两把里的哪一把）。"
                   % (_cc["spread_pp"], _cp, _cc.get("published_ann_pct") or 0.0,
                      _cc.get("calendar_ann_pct") or 0.0,
                      _cc.get("missed_roll_days")
                      if _cc.get("missed_roll_days") is not None else "?"))
    out.append("- **这一节的 bar：%s**（期货晨表 evidence_cutoff，不是本页下单 bar），出处 %s + %s"
               % (fs.get("evidence_cutoff") or "未标注",
                  fs.get("desk_path") or "results/idx_fut_desk_sheet.json",
                  fs.get("risk_path") or "results/idx_fut_carry_risk.json"))
    # r1793: an honest section names the oldest bar it printed, not the newest one it saw.
    if fs.get("legs_behind"):
        out.append("- **上面那些名义价不在这根 bar 上**：%s 的合约价停在 %s，所以这一节最旧的"
                   "价格 bar 是 %s，而 carry 与判决取 %s——两个数不是同一天的量，"
                   "别把它们放进同一次计算。"
                   % ("、".join(fs["legs_behind"]),
                      "、".join(sorted({str((fs.get("leg_bars") or {}).get(p))
                                       for p in fs["legs_behind"]})),
                      fs.get("priced_bar") or "?", fs.get("evidence_cutoff") or "?"))
    out.append("")
    return out


HEDGE_FACE = os.path.join(ROOT, "results", "etf_book_ih_hedge.json")
TAIL_CI_FACE = os.path.join(ROOT, "results", "etf_book_ih_tail_ci.json")
# r1721: one lot against one leg, for every instrument the desk can put on.
LOT_FLOOR_FACE = os.path.join(ROOT, "results", "etf_book_lot_floor.json")
ROSTER_AUDIT_FACE = os.path.join(ROOT, "results", "lane_roster_disk_audit.json")


def futures_hedge_face():
    """The other half of "IH is the one you can afford": can it hedge what we already hold?

    r1714. The desk sheet says IH is the only contract a 1M account can post margin for and
    the least rewarding of the four. The obvious counter-argument is the one worth pricing:
    if it is the only one we can hold, use it to hedge the book's index leg instead. This
    face reads results/etf_book_ih_hedge.json -- the beta, the share of variance a hedge
    could remove, and the ratio of one lot to the short beta actually asks for. Nothing is
    recomputed here (E288: one implementation), and an absent face is an absent answer.
    """
    if not os.path.exists(HEDGE_FACE):
        return {"status": "absent", "readable": False,
                "why": "results/etf_book_ih_hedge.json is not on disk"}
    try:
        h = _load(HEDGE_FACE) or {}
    except (OSError, ValueError) as exc:
        return {"status": "unreadable", "readable": False, "why": str(exc)[:120]}

    def _f(x, k=None):
        v = (x or {}).get(k) if k else x
        return float(v) if isinstance(v, (int, float)) else None

    ex = h.get("exposure") or {}
    v = h.get("verdict") or {}
    idx = h.get("index") or {}
    if _f(ex, "beta") is None or not v.get("verdict"):
        return {"status": "unreadable", "readable": False,
                "why": "the hedge face carries no beta or no verdict"}
    return {
        "status": "ok", "readable": True,
        "evidence_cutoff": h.get("evidence_cutoff"),
        "beta": _f(ex, "beta"),
        "corr": _f(ex, "corr"),
        "variance_removable_pct": _f(ex, "variance_removable_pct"),
        "min_unit_notional": _f(idx, "min_unit_notional"),
        "splice_days_dropped": idx.get("splice_days_dropped"),
        "verdict": v.get("verdict"),
        "sentence": v.get("sentence"),
        "at_capital": _f(v, "at_capital"),
        "unit_over_target": _f(v, "unit_over_target_at_1beta"),
        "capital_for_one_lot": _f(v, "capital_needed_for_one_lot_at_1beta"),
        "vol_delta_pp": (lambda x: None if x is None else x * 100.0)(
            _f(v, "vol_delta_at_1beta")),
        "sharpe_delta": _f(v, "sharpe_delta_at_1beta"),
        "maxdd_delta_pp": (lambda x: None if x is None else x * 100.0)(
            _f(v, "maxdd_delta_at_1beta")),
        "path": _rel(HEDGE_FACE),
    }


def futures_hedge_block(fh):
    """Two sentences: how much risk the index leg is, and whether the unit can express it.

    Both come off the face. The page never says "hedging is safe" or "hedging is useless" as
    a rule -- it prints the beta, the variance share, and the coarse-unit ratio, and lets the
    verdict string say which of those decided it.
    """
    out = ["", "### 用 IH 对冲这本书？"]
    if not fh.get("readable"):
        out.append("账户规模面（etf_book_ih_hedge）读不出来（%s），无法核验。"
                   % (fh.get("why") or "no reason given"))
        out.append("")
        return out
    beta = fh.get("beta")
    share = fh.get("variance_removable_pct")
    ratio = fh.get("unit_over_target")
    need = fh.get("capital_for_one_lot")
    cap = fh.get("at_capital")
    out.append("- 这本书对上证 50 的 beta 只有 %.3f（相关性 %.2f），指数腿只解释它 %.1f%% 的方差；"
               "正确的对冲仓位要有 %.0f 万元的 IH 空头。"
               % (beta, fh.get("corr") or 0.0, share or 0.0, beta * (cap or 0) / 1e4))
    if ratio is not None and ratio > 1.0:
        out.append("- 但一手 IH 就是 %.0f 万元名义，是 beta 要的仓位的 %.1f 倍——%s 万账户上"
                   "唯一能下的那一手不是对冲，是第二个更大的反向仓位。要做到一手正好对上 beta，"
                   "账户得有 %.0f 万元。"
                   % ((fh.get("min_unit_notional") or 0) / 1e4, ratio,
                      (cap or 0) / 1e4, (need or 0) / 1e4))
    else:
        out.append("- 一手 IH 名义 %.0f 万元，是 beta 要的仓位的 %.2f 倍，这一档的粒度够用。"
                   % ((fh.get("min_unit_notional") or 0) / 1e4, ratio or 0.0))
    if fh.get("vol_delta_pp") is not None:
        out.append("- 就算按 beta 精确对冲：波动 %+.2fpp、回撤 %+.2fpp、夏普 %+.3f "
                   "（判决 %s，%d 个换月日已从估计里剔除）。"
                   % (fh["vol_delta_pp"], fh.get("maxdd_delta_pp") or 0.0,
                      fh.get("sharpe_delta") or 0.0, fh.get("verdict") or "-",
                      fh.get("splice_days_dropped") or 0))
    out.append("")
    return out


def futures_hedge_tail_face():
    """r1715: the hedge's only reason to exist is a beta on 52 days. Is that a measurement?

    Reads results/etf_book_ih_tail_ci.json -- the block-bootstrap interval on the tail beta
    and on the Sharpe change of a correctly sized short. Every number is copied off the
    face (E288); an absent face is an absent answer, never a zero.
    """
    if not os.path.exists(TAIL_CI_FACE):
        return {"status": "absent", "readable": False,
                "why": "results/etf_book_ih_tail_ci.json is not on disk"}
    try:
        h = _load(TAIL_CI_FACE) or {}
    except (OSError, ValueError) as exc:
        return {"status": "unreadable", "readable": False, "why": str(exc)[:120]}

    def _f(x, k=None):
        v = (x or {}).get(k) if k else x
        return float(v) if isinstance(v, (int, float)) else None

    v = h.get("verdict") or {}
    deep = h.get("deepest_tail")
    row = (h.get("tail") or {}).get(deep) or {}
    ci = row.get("beta_ci") or {}
    perf = h.get("perf_at_1beta") or {}
    dci = perf.get("dsharpe_ci") or {}
    if _f(row, "beta") is None and not v.get("tail"):
        return {"status": "unreadable", "readable": False,
                "why": "the face carries neither a tail beta nor a verdict"}
    return {
        "status": "ok", "readable": True,
        "evidence_cutoff": h.get("evidence_cutoff"),
        "slice": deep,
        "cuts_pct": _f(row, "cut"),
        "tail_n": row.get("n"),
        "tail_beta": _f(row, "beta"),
        "tail_ci_lo": _f(ci, "lo"),
        "tail_ci_hi": _f(ci, "hi"),
        "share_above_uncond": _f(row, "share_above_uncond"),
        "uncond_beta": _f(h.get("unconditional"), "beta"),
        "dsharpe": _f(perf, "dsharpe"),
        "dsharpe_lo": _f(dci, "lo"),
        "dsharpe_hi": _f(dci, "hi"),
        "tail_verdict": v.get("tail"),
        "hedge_verdict": v.get("hedge"),
        "resamples": (h.get("bootstrap") or {}).get("resamples"),
        "block_bars": (h.get("bootstrap") or {}).get("block_bars"),
        "path": _rel(TAIL_CI_FACE),
    }


def futures_hedge_tail_block(fh):
    """One line per question: is the tail beta measured, and does the short buy anything."""
    out = ["", "### 那个「尾部对冲」的 beta，是量出来的吗？"]
    if not fh.get("readable"):
        out.append("尾部区间面（etf_book_ih_tail_ci）读不出来（%s），无法核验。"
                   % (fh.get("why") or "no reason given"))
        out.append("")
        return out
    n = fh.get("tail_n")
    lo, hi = fh.get("tail_ci_lo"), fh.get("tail_ci_hi")
    if lo is None or hi is None:
        out.append("- IH 跌超 %.0f%% 的那些日子（%s 天）beta 的区间算不出来，这一条无法核验。"
                   % (abs(fh.get("cuts_pct") or 0.0) * 100.0, n if n is not None else "?"))
    else:
        share = fh.get("share_above_uncond")
        out.append("- IH 跌超 %.0f%% 的那 %s 天，beta %.3f，%s 次重抽样的 90%% 区间是"
                   " [%.3f, %.3f]；平均 beta 只有 %.3f，区间里 %s 的抽样高于它（判决 %s）。"
                   % (abs(fh.get("cuts_pct") or 0.0) * 100.0, n if n is not None else "?",
                      fh.get("tail_beta") or 0.0, fh.get("resamples") or 0,
                      lo, hi, fh.get("uncond_beta") or 0.0,
                      "-" if share is None else "%.0f%%" % (100.0 * share),
                      fh.get("tail_verdict") or "-"))
    dlo, dhi = fh.get("dsharpe_lo"), fh.get("dsharpe_hi")
    if dlo is None or dhi is None:
        out.append("- 按 beta 精确对冲的夏普变化区间也算不出来。")
    else:
        out.append("- 但按 beta 精确对冲，夏普变化 %+.3f，区间 [%+.3f, %+.3f]：%s（判决 %s）。"
                   % (fh.get("dsharpe") or 0.0, dlo, dhi,
                      "区间跨过 0，这不是亏损，是量不出改善" if dlo <= 0.0 <= dhi
                      else ("区间整段在 0 以上" if dlo > 0.0 else "区间整段在 0 以下"),
                      fh.get("hedge_verdict") or "-"))
    out.append("")
    return out


def lot_floor_face():
    """One lot against one leg, for every instrument the desk can put on (r1721).

    The IH study ended on a unit problem -- one lot is 11x what beta asks for -- and only
    IH ever got that treatment. The question generalises without changing: at the account
    size this page talks about, is the smallest tradeable unit smaller than the leg it is
    meant to express? Reads `results/etf_book_lot_floor.json`; nothing is recomputed here
    and the 30% line is quoted from the face, not typed.
    """
    if not os.path.exists(LOT_FLOOR_FACE):
        return {"status": "unreadable", "readable": False,
                "why": "results/etf_book_lot_floor.json is not on disk"}
    try:
        with open(LOT_FLOOR_FACE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        return {"status": "unreadable", "readable": False, "why": repr(e)}
    at = d.get("at_1m") or {}
    legs = d.get("legs") or []
    by = {l.get("instrument"): l for l in legs if isinstance(l, dict)}
    shares = {}
    for inst in (at.get("one_lot_is_the_book") or []):
        s = (by.get(inst) or {}).get("share_of_account") or {}
        v = s.get("1000000")
        if isinstance(v, (int, float)):
            shares[inst] = v
    etf_shares = {}
    for l in legs:
        if l.get("kind") != "etf":
            continue
        v = ((l.get("share_of_account") or {}).get("1000000"))
        if isinstance(v, (int, float)):
            etf_shares[l.get("instrument")] = v
    need = {}
    for inst in (at.get("one_lot_is_the_book") or []):
        c = (by.get(inst) or {}).get("capital_where_it_becomes_a_leg")
        if isinstance(c, (int, float)):
            need[inst] = c
    # r1793: every share above is one price divided by one account. Name the bar each of those
    # prices was struck on: on 11-16 this section stamped 11-16 while the contract and leg
    # panels were still on 11-13, so a reader comparing two mornings saw the same day disagree
    # with itself. The honest bar is the OLDEST one any printed number came off.
    _cut = d.get("evidence_cutoff")
    _leg_bars = {}
    for l in legs:
        if not isinstance(l, dict):
            continue
        pd = l.get("price_date")
        if isinstance(pd, str) and pd:
            _leg_bars[l.get("instrument")] = pd
    _bars = sorted(_leg_bars.values())
    _behind = sorted(i for i, b in _leg_bars.items() if _cut and b < str(_cut))
    _priced = min(_bars + ([str(_cut)] if _cut else [])) if (_bars or _cut) else None
    return {
        "status": "ok",
        "readable": True,
        "evidence_cutoff": d.get("evidence_cutoff"),
        "priced_bar": _priced,
        "leg_bars": _leg_bars,
        "legs_behind": _behind,
        "leg_max_share": (d.get("rule") or {}).get("leg_max_share_of_account"),
        "one_lot_is_the_book": list(at.get("one_lot_is_the_book") or []),
        "expressible_as_a_leg": list(at.get("expressible_as_a_leg") or []),
        "undeclared_multiplier": list(at.get("undeclared_multiplier") or []),
        "writer_check": {
            "readable": (d.get("writer_check") or {}).get("readable", True),
            "no_declared_writer": list((d.get("writer_check") or {}).get("no_declared_writer") or []),
            "no_declared_writer_bars": sorted({str((by.get(i) or {}).get("price_date"))
                                               for i in ((d.get("writer_check") or {})
                                                         .get("no_declared_writer") or [])
                                               if (by.get(i) or {}).get("price_date")}),
        },
        "shares_at_1m": shares,
        "etf_shares_at_1m": etf_shares,
        "capital_needed": need,
        "face_cutoff": d.get("evidence_cutoff"),
    }


def lot_floor_block(lf):
    """Does "one lot" ever mean "one leg" on this account? (r1721)"""
    out = ["", "### 「一手」在 100 万上到底算不算一条腿？"]
    if not lf.get("readable"):
        out.append("单位地板面（etf_book_lot_floor）读不出来（%s），这一条无法核验。"
                   % (lf.get("why") or "no reason given"))
        out.append("")
        return out
    line = lf.get("leg_max_share") or 0.0
    book = lf.get("one_lot_is_the_book") or []
    leg = lf.get("expressible_as_a_leg") or []
    shares = lf.get("shares_at_1m") or {}
    need = lf.get("capital_needed") or {}
    etf_shares = lf.get("etf_shares_at_1m") or {}
    if not book and not leg:
        out.append("- 这条面上一条腿都没量出来，什么也不能说。")
        out.append("")
        return out
    if book:
        parts = []
        for inst in book:
            s = shares.get(inst)
            n = need.get(inst)
            if s is None:
                parts.append("%s（占比读不到）" % inst)
            elif n is None:
                parts.append("%s 一手占 %.1f%%" % (inst, s * 100.0))
            else:
                parts.append("%s 一手占 %.1f%%（要做到 %s 元才是一条腿）"
                             % (inst, s * 100.0, "{:,.0f}".format(n)))
        out.append("- 100 万上「一手就是整本」，一手已超过账户的 %.0f%%：%s。"
                   % (line * 100.0, "；".join(parts)))
        # r1793: the shares above are prices divided by an account; name the oldest bar.
        if lf.get("legs_behind"):
            out.append("- **这一节的 bar 是最旧的那一根 %s**（面自己写 %s）：%s 的价格停在 %s——"
                       "这些占比不是同一天量出来的，隔夜差值不能直接相减。"
                       % (lf.get("priced_bar") or "?", lf.get("evidence_cutoff") or "?",
                          "、".join(lf["legs_behind"]),
                          "、".join(sorted({str((lf.get("leg_bars") or {}).get(i))
                                           for i in lf["legs_behind"]}))))
    else:
        out.append("- 100 万上没有任何品种一手就超过账户的 %.0f%%——这条线在这档账户上不成立。"
                   % (line * 100.0))
    if etf_shares:
        small = min(etf_shares.values())
        big = max(etf_shares.values())
        out.append("- 同一天 ETF 那一侧是另一种量级：最便宜的一手占账户 %.2f%%、最贵的 %.2f%%，"
                   "所以「买不到整手」不是这套书的普遍问题，它只发生在期货上。"
                   % (small * 100.0, big * 100.0))
    elif leg:
        out.append("- 100 万上还是一条腿的品种：%s。" % "、".join(leg))
    und = lf.get("undeclared_multiplier") or []
    if und:
        out.append("- 另有 %d 个期货品种本仓没有声明乘数（%s），这条面**不猜**，它们不进上面的判决。"
                   % (len(und), "、".join(und)))
    writer = lf.get("writer_check") or {}
    if not writer.get("readable", True):
        out.append("- 更新车道名单读不出来，所以这条面**说不出**哪个品种没人写（无法核验不等于没人写）。")
    elif writer.get("no_declared_writer"):
        out.append("- 有 %d 条腿的面板文件不在期货更新车道的名单里（%s），它们**不进上面的判决**："
                   "那份文件停在 %s，不是表头截点那一根 bar 上的价。"
                   % (len(writer["no_declared_writer"]),
                      "、".join(writer["no_declared_writer"]),
                      "、".join(writer.get("no_declared_writer_bars") or []) or "更早的一根 bar"))
    out.append("")
    return out


def roster_audit_face():
    """Does every lane's own roster name the files that sit on its disk? (r1725)

    r1724 fixed futures by hand: `TS.csv` was on disk but absent from `VARIETIES`, so the
    gate answered "covered" for 50 sessions over a dead member. That is a class, not an
    incident -- so this face asks it of every lane that owns a closed panel directory.
    Reads `results/lane_roster_disk_audit.json`; nothing is recomputed and no threshold
    is invented here (staleness is `data_lane_freshness`'s question, not this one).
    """
    if not os.path.exists(ROSTER_AUDIT_FACE):
        return {"status": "unreadable", "readable": False,
                "why": "results/lane_roster_disk_audit.json is not on disk"}
    try:
        with open(ROSTER_AUDIT_FACE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        return {"status": "unreadable", "readable": False, "why": repr(e)}
    rows = [r for r in (d.get("lanes") or []) if isinstance(r, dict)]
    bad = [r for r in rows
           if r.get("verdict") in ("ROSTER_OMITS_DISK", "DECLARED_BUT_ABSENT")]
    return {
        "status": "ok",
        "readable": True,
        "evidence_cutoff": d.get("evidence_cutoff"),
        "lanes": len(rows),
        "matched": len([r for r in rows
                        if r.get("verdict") == "ROSTER_MATCHES_DISK"]),
        "not_applicable": len([r for r in rows
                               if r.get("verdict")
                               == "UNPLANNED_CHECK_NOT_APPLICABLE"]),
        "unreadable_lanes": [r.get("lane") for r in rows
                             if r.get("verdict") in ("ROSTER_UNREADABLE",
                                                     "PANEL_UNREADABLE")],
        # r1728: two more ways a lane cannot be called green, both of which used to
        # fall through as silence -- a roster published as a COUNT, and a panel that
        # is gitignored (one machine's copy, not the lane's statement).
        "count_only": [{
            "lane": r.get("lane"),
            "declared_n": r.get("declared_n"),
            "disk_n": r.get("disk_n"),
            "counts_agree": r.get("counts_agree"),
            "source": r.get("declared_count_source"),
            "panel_newest_bar": r.get("panel_newest_bar"),
        } for r in rows if r.get("verdict") == "MEMBER_NAMES_NOT_PUBLISHED"],
        "local_copies": [{
            "lane": r.get("lane"),
            "owner": r.get("owner"),
            "keying": r.get("keying"),
            "observed": r.get("observed_verdict"),
            "declared_n": r.get("declared_n"),
            "local_disk_n": r.get("disk_n"),
            "laneside": r.get("laneside"),
            "missing_disposition": r.get("missing_disposition"),
        } for r in rows if r.get("verdict") == "LOCAL_COPY_ONLY"],
        "unchecked_lanes": list(d.get("unchecked_lanes") or []),
        "defects": [{
            "lane": r.get("lane"),
            "verdict": r.get("verdict"),
            "on_disk_not_declared": list(r.get("on_disk_not_declared") or []),
            "declared_not_on_disk": list(r.get("declared_not_on_disk") or []),
            # r1727: "absent" is two different states -- quarantined after N failed
            # refreshes (never comes back on its own) vs queued (arrives next pull)
            "missing_disposition": r.get("missing_disposition"),
            "missing_disposition_note": r.get("missing_disposition_note"),
            "declared_n": r.get("declared_n"),
            "disk_n": r.get("disk_n"),
        } for r in bad],
    }


def roster_audit_block(ra):
    """Which lane is refreshing something its own roster does not name? (r1725)"""
    out = ["", "### 有没有哪条车道在维护一份自己名单上没有的文件？"]
    if not ra.get("readable"):
        out.append("名单盘面对账面（lane_roster_disk_audit）读不出来（%s），这一条无法核验。"
                   % (ra.get("why") or "no reason given"))
        out.append("")
        return out
    lanes = ra.get("lanes") or 0
    if not lanes:
        out.append("- 这张面一条车道都没量出来，什么也不能说。")
        out.append("")
        return out
    out.append("- 查了 %d 条有封闭面板目录的车道：%d 条名单与盘面逐件对上，%d 条目录是共享宇宙"
               "（不适用这项检查），%d 条有问题，%d 条**在这张面上核不了**（下面逐条说清是哪种）。"
               % (lanes, ra.get("matched") or 0, ra.get("not_applicable") or 0,
                  len(ra.get("defects") or []),
                  len(ra.get("unchecked_lanes") or [])))
    for d in (ra.get("defects") or []):
        extra = d.get("on_disk_not_declared") or []
        missing = d.get("declared_not_on_disk") or []
        if extra:
            out.append("- **%s**：盘上 %d 个文件里有 %d 个不在车道自己的名单（%d 件）里——"
                       "没人刷新的就是这些：%s。要么把名字补进名单，要么把文件退役。"
                       % (d.get("lane"), d.get("disk_n") or 0, len(extra),
                          d.get("declared_n") or 0,
                          "、".join(extra[:8]) + ("…" if len(extra) > 8 else "")))
        if missing:
            out.append("- **%s**：名单上有 %d 个成员盘上没有文件（%s%s）——车道说要拉、实际没落盘。"
                       % (d.get("lane"), len(missing),
                          "、".join(missing[:8]), "…" if len(missing) > 8 else ""))
            disp = d.get("missing_disposition") or {}
            if disp:
                q = disp.get("quarantined") or []
                p = disp.get("pending") or []
                u = disp.get("unexplained") or []
                if q:
                    out.append("  - 其中 %d 只**不是「还没拉」，是拉过 %s 次都失败被车道隔离了**：%s"
                               "——它们不会自己回来，要么解隔离、要么从名单里退役。"
                               % (len(q), disp.get("threshold"), "、".join(q[:8])))
                if p:
                    out.append("  - 另有 %d 只排在待拉队列（下次刷新会回来）：%s。"
                               % (len(p), "、".join(p[:8])))
                if u:
                    out.append("  - 还有 %d 只（%s）在车道自己的记录里查不到——既没拉过也没隔离，"
                               "这一条要人去车道看。" % (len(u), "、".join(u[:8])))
            else:
                out.append("  - 这 %d 只**是「待拉」还是「已被隔离」无法分辨**（%s），"
                           "不能据此判断它们还会不会回来。"
                           % (len(missing),
                              d.get("missing_disposition_note") or "车道没有逐成员记录"))
    unread = ra.get("unreadable_lanes") or []
    count_only = ra.get("count_only") or []
    local = ra.get("local_copies") or []
    for c in count_only:
        bar = c.get("panel_newest_bar")
        out.append("- **%s**：车道只公布成员**个数**（%d，来自 %s），盘上也正好 %d 件——"
                   "两个数相等**不等于同一批**：退一只再进一只，数照样相等，所以这条车道"
                   "「完整」与否在这张面上核不了。"
                   % (c.get("lane"), c.get("declared_n") or 0, c.get("source"),
                      c.get("disk_n") or 0))
        if bar:
            out.append("  - 这份面板自己的最新一根 bar 停在 **%s**（这张面对照的车道都在 %s）"
                       "——成员对得上，数据不一定新。"
                       % (bar, ra.get("evidence_cutoff") or "更近的日期"))
    for l in local:
        if l.get("keying") == "date":
            out.append("- **%s**：这是按日命名的目录（每个交易日一份快照），没有成员名单这项检查；"
                       "而且它不入库（%s 自己的副本），本机看到的不算车道的话。"
                       % (l.get("lane"), l.get("owner")))
            continue
        lane_side = l.get("laneside") or {}
        disp = l.get("missing_disposition") or {}
        if lane_side.get("agree"):
            tail = ("本机副本 %d 件正好等于车道自报的 %d 件（%s），"
                    "所以这份副本与它自己的刷新计数一致——但只说明这台机。"
                    % (l.get("local_disk_n") or 0, lane_side.get("value"),
                       lane_side.get("source")))
        elif lane_side.get("value") is not None:
            tail = ("本机副本 %d 件与车道自报 %d 件不一致（%s）。"
                    % (l.get("local_disk_n") or 0, lane_side.get("value"),
                       lane_side.get("source")))
        else:
            tail = "车道自报计数读不出来，无法与这份副本对照。"
        out.append("- **%s**：面板不入库（%s 自己的副本），本机读到的不是车道对自己的陈述。%s"
                   % (l.get("lane"), l.get("owner"), tail))
        if disp.get("quarantined"):
            out.append("  - 名单上 %d 只里，盘上缺的 %d 只**全部记在车道自己的隔离表里**"
                       "（逐名可查，0 只查无），不是悄悄漏拉。"
                       % (l.get("declared_n") or 0, len(disp["quarantined"])))
    if unread:
        out.append("- 另有 %d 条车道名单或面板读不出来（%s），**不能读成干净**。"
                   % (len(unread), "、".join(unread)))
    if not (ra.get("defects") or []) and not unread and not count_only and not local:
        out.append("- 每条车道的名单都点得到盘上的文件，没有「在维护但不在名单」的成员。")
    out.append("")
    return out


def futures_ladder_face():
    """At what account size this sleeve stops being leverage.

    r1709. The page already said "one lot is a whole book" at the stated capital; a reader's
    next question is the only one that can change a decision -- how much money makes this
    line have a place? The capital face answers it on its own tiers, so every number here is
    copied off `results/idx_fut_carry_capital.json` and none is recomputed or typed (E288:
    one implementation).

    Two different thresholds are kept apart on purpose, because they answer two different
    questions: `contract_value_cny` is the capital at which one lot stops being borrowed
    money; `first_affordable_tier_cny` is the capital at which the face's own 8% vol target
    will size at least one lot. A page that prints only the second reads as "you need 3M for
    a tiny position" without saying 1.19M is where the borrowing stops.
    """
    cp = _load(CARRY_CAPITAL) if os.path.exists(CARRY_CAPITAL) else {}
    faces = cp.get("faces") or {}
    verdicts = cp.get("verdict") or {}
    if not isinstance(faces, dict) or not faces:
        return {"status": "unreadable", "readable": False,
                "why": "results/idx_fut_carry_capital.json has no faces block"}

    def _num(x, k=None):
        v = (x or {}).get(k) if k else x
        return float(v) if isinstance(v, (int, float)) else None

    out_rows = []
    for prod in ("IC", "IF", "IH", "IM"):
        f = faces.get(prod) or {}
        if not f:
            continue
        v = verdicts.get(prod) or {}
        tiers = f.get("tiers") or []
        on = v.get("read_on_tier")
        tier = next((t for t in tiers if t.get("capital_cny") == on), None)
        out_rows.append({
            "product": prod,
            "one_lot_notional_cny": _num(f, "contract_value_cny"),
            "first_affordable_tier_cny": _num(v, "first_affordable_tier_cny"),
            "read_on_tier_cny": _num(v, "read_on_tier"),
            "net_pct_of_capital": _num(v, "net_declared_pct"),
            # r1711: the tier yield exists under both roll masks on the capital face. The
            # page used to print only the published one in the table and then tell the reader
            # (two bullets later) that the published ruler books roll resets as losses -- the
            # same page quoting the ruler it just called broken. Both travel with the row.
            "net_pct_of_capital_by_mask": {
                m: _num(((tier or {}).get("net_pct_of_capital_by_mask") or {}).get(m),
                        "median_ann_pct")
                for m in ("published", "calendar", "strictest")},
            "admit": v.get("ADMIT"),
            "admit_calendar": ((((cp.get("verdict_by_mask") or {}).get("calendar") or {})
                                .get(prod) or {}).get("ADMIT")),
            # r1713: the strictest ruler's verdict rides with the other two, so the page can
            # say which answer is the outlier instead of asking the reader to pick a ruler
            "admit_strictest": ((((cp.get("verdict_by_mask") or {}).get("strictest") or {})
                                 .get(prod) or {}).get("ADMIT")),
            "ruler_stable": v.get("ruler_stable"),
            "lots_on_tier": _num(tier, "lots"),
            "notional_x_capital_on_tier": _num(tier, "notional_x_capital"),
            "stress_loss_pct_of_capital": _num(tier, "stress_loss_pct_of_capital"),
            "vol_contrib_pct": _num(tier, "vol_contrib_pct"),
            "margin_pct_of_capital": _num(tier, "margin_pct_of_capital"),
        })
    if not out_rows:
        return {"status": "unreadable", "readable": False,
                "why": "the capital face carries none of IC/IF/IH/IM"}
    inputs = cp.get("inputs") or {}
    tiers_all = [r["first_affordable_tier_cny"] for r in out_rows
                 if r.get("first_affordable_tier_cny") is not None]
    # r1710: the two verdict columns disagree; this face carries the split that explains it,
    # so the page can stop printing "an unresolved ruler" (E240 family: the producer of that
    # split is idx_fut_roll_gap, read here, never recomputed).
    dilution = {}
    try:
        if os.path.exists(ROLL_GAP):
            rg = _load(ROLL_GAP) or {}
            dl = rg.get("dilution") or {}
            if dl.get("pairs"):
                dilution = {"verdict": dl.get("verdict"),
                            "identity_all_hold": dl.get("identity_all_hold"),
                            "pairs": dl.get("pairs") or {},
                            "evidence_cutoff": rg.get("evidence_cutoff"),
                            "path": _rel(ROLL_GAP)}
    except (OSError, ValueError):
        dilution = {}
    return {"status": "ok", "readable": True,
            "evidence_cutoff": cp.get("evidence_cutoff"),
            "dilution": dilution,
            "capital_ladder_tiers": inputs.get("capital_tiers") or [],
            "declared": {"vol_target": _num(inputs, "vol_target"),
                         "margin_rate": _num(inputs, "margin_rate"),
                         "cash_rate_pct": _num(inputs, "cash_rate_pct"),
                         "cash_rate_source": inputs.get("cash_rate_source")},
            "smallest_affordable_tier_cny": min(tiers_all) if tiers_all else None,
            "rows": out_rows,
            "path": _rel(CARRY_CAPITAL)}


def futures_ladder_block(fl, book_ann=None):
    """The account-size ladder, as the two thresholds a reader actually has to know.

    r1709. Three sentences, each derived from the ladder rows:
    (1) the capital at which one lot stops being borrowed money (one-lot notional), and the
        capital at which the face's vol target will size a lot at all -- both printed because
        they differ by a factor of two and answer different questions;
    (2) what the line earns on the first tier that holds it, beside the book's own yield;
    (3) the face's own verdict column, including the half that disagrees: the published mask
        refuses all four, the calendar mask admits two. Printing only one half would turn a
        ruler disagreement into a decision.
    """
    head = ["## 要多少钱，这条线才有位置（账户规模阶梯）", ""]
    fl = fl or {}
    if not fl.get("readable"):
        return head + ["- **无法核验**：账户规模阶梯读不出来。缺这一行不等于「哪个规模都行」，"
                       "也不等于「哪个规模都不行」。", ""]
    rows = fl.get("rows") or []
    out = list(head)

    notional = [(r["product"], r["one_lot_notional_cny"]) for r in rows
                if r.get("one_lot_notional_cny") is not None]
    if notional:
        order = sorted(notional, key=lambda x: x[1])
        lo = order[0]
        rest = order[1:]
        out.append("- 第一个起点：**一手不再等于整本账**。低于一手名义的账户买一手就是借钱——"
                   "最便宜的是 %s 一手 %s 元%s。"
                   % (lo[0], format(lo[1], ",.0f"),
                      ("，其余三个在 %s～%s 元之间（%s）"
                       % (format(rest[0][1], ",.0f"), format(rest[-1][1], ",.0f"),
                          "、".join("%s %s" % (p, format(n, ",.0f")) for p, n in rest)))
                      if rest else ""))
    sized = [(r["product"], r["first_affordable_tier_cny"]) for r in rows
             if r.get("first_affordable_tier_cny") is not None]
    d = fl.get("declared") or {}
    if sized:
        lo2 = min(sized, key=lambda x: x[1])
        at_lo = sorted({p for p, c in sized if c == lo2[1]})
        higher = sorted({c for _, c in sized if c != lo2[1]})
        higher_who = sorted({p for p, c in sized if c != lo2[1]})
        more = ("；%s 还要 %s 元" % ("、".join(higher_who),
                                     "、".join(format(c, ",.0f") for c in higher))) if higher else ""
        out.append("- 第二个起点：**按这张面自己的 %.0f%% 波动目标配资，第一个真能配出手数的档**是 %s 元（%s）%s。"
                   "比这更小的账户上风险预算算出来就是 0 手——所以 100 万账户里这条线的正确读数是"
                   "「没有位置」，不是「仓位小一点」。"
                   % ((d.get("vol_target") or 0) * 100, format(lo2[1], ",.0f"),
                      "、".join(at_lo), more))

    on_tier = [r for r in rows if r.get("first_affordable_tier_cny") is not None
               and r.get("net_pct_of_capital") is not None]
    if on_tier:
        best = max(on_tier, key=lambda r: r["net_pct_of_capital"])
        bm = best.get("net_pct_of_capital_by_mask") or {}
        marks = [(m, bm.get(m)) for m in ("published", "calendar", "strictest")
                 if bm.get(m) is not None]
        if marks:
            reading = "/".join("%.2f%%（%s 口径）" % (v, m) for m, v in marks)
        else:
            reading = "%.2f%%" % best["net_pct_of_capital"]
        line = ("- 到了那个档它值多少：**%s** 在 %s 元档一年给这笔钱带来 **%s**（占资本口径，不是占名义）"
                % (best["product"], format(best.get("read_on_tier_cny") or 0, ",.0f"), reading))
        if isinstance(book_ann, (int, float)):
            # the verdict is derived from the strongest ruler on the row, never typed: a page
            # that says "still a tier below" must stop saying it the moment a mask clears the book
            top = max((v for _, v in marks), default=best["net_pct_of_capital"])
            # r1713: the count is derived too -- two rulers or three, the sentence says which
            cnt = {2: "两把", 3: "三把"}.get(len(marks),
                                            "%d 把" % len(marks))
            if top < book_ann:
                line += ("；这本书自己一年 **%.2f%%**——**%s尺子都低一档，等到买得起，它还是低一档**，"
                         "这一行不是「再攒点钱就行」" % (book_ann, cnt))
            else:
                line += ("；这本书自己一年 **%.2f%%**——**按最高的那把尺子，它已经不低于这本书**，"
                         "能不能加由上一节的手数边界决定，不由收益率决定" % book_ann)
        out.append(line + "。")

    adm = [r for r in rows if r.get("admit") is not None]
    if adm:
        refused = [r["product"] for r in adm if r.get("admit") is False]
        passed_cal = [r["product"] for r in adm if r.get("admit_calendar") is True]
        line = ("- 这张面自己的判决列：其中 **%d/%d 个 %s**。"
                % (len(refused), len(adm), "ADMIT=false" if len(refused) == len(adm)
                   else "被拒"))
        if passed_cal and len(refused) == len(adm):
            dil = fl.get("dilution") or {}
            pairs_d = dil.get("pairs") or {}
            det = [(p, pairs_d.get(p) or {}) for p in passed_cal]
            explained = (dil.get("verdict") == "GAP_IS_ARITHMETIC"
                         and dil.get("identity_all_hold") is True
                         and det
                         and all(d.get("reading") == "MISSED_ROLLS_ARE_A_FAKE_LOSS"
                                 and d.get("missed_roll_days") is not None
                                 and d.get("missed_roll_days_ann_pct") is not None
                                 and d.get("kept_by_both_ann_pct") is not None
                                 for _, d in det))
            if explained:
                # r1710: the two rulers do not disagree -- one of them is reading level
                # resets as daily carry. Printing "unresolved" here would send a reader
                # back to a settled question (r1709's own milestone).
                line += ("这两个口径不是两种意见，是同一把尺子先在坏掉的那一半上量过："
                         "published 阈值只认出少数换月，剩下的换月日留在序列里，"
                         "而这些天的年化读数是 %s——把换月跳变当成某一天的亏损；"
                         "两把尺子各自剔掉换月日之后**都保留**的日子读 %s/年，那才是滚动持有赚到的。"
                         % ("、".join("%s %s 天读 %.0f%%" %
                                      (p, format(int(d["missed_roll_days"]), ","),
                                       d["missed_roll_days_ann_pct"]) for p, d in det),
                            "、".join("%s %.2f%%" % (p, d["kept_by_both_ann_pct"])
                                     for p, d in det)))
                line += ("所以日历口径那个「过」是同一把尺子修好之后的读数，"
                         "它在这一列上已经不是悬案；但「过闸≠可以加」——拦住它的仍是上一节的"
                         "一手名义，以及两个口径各自的 bar。")
            else:
                line += ("但同一张面换日历口径重读，**%s 能过闸**——两个口径答案相反，"
                         "且分解这一差的面读不出来或恒等式不成立，"
                         "所以这一行还不能当「可以加」，它仍是一个还没统一的尺子。"
                         % "、".join(passed_cal))
        out.append(line)

        # r1713: does the admission verdict survive the strictest ruler? This is the question
        # the two-mask page could not answer -- it left the verdict a property of which ruler
        # the reader opened. The sentence is derived from the two verdict sets, never typed.
        _strict = [r["product"] for r in adm if r.get("admit_strictest") is True]
        _has_strict = any(r.get("admit_strictest") is not None for r in adm)
        if _has_strict and passed_cal and len(refused) == len(adm):
            if sorted(_strict) == sorted(passed_cal):
                line2 = ("**最严那把尺子（两把尺子都不认作换月的日子才留）给出同一批过线品种：%s。**"
                         "所以「过」不是谁挑了哪把尺子的结果，唯一不一样的是 published 阈值那把——"
                         "它把换月跳变记成某一天的亏损。" % "、".join(_strict))
            elif not _strict:
                line2 = ("**最严那把尺子一个都不放**（日历锚放 %s）——所以那两个「过」依赖日历锚，"
                         "换一把更严的尺子就没了：这条线是候选，不是采纳。"
                         % "、".join(passed_cal))
            else:
                _lost = [p for p in passed_cal if p not in _strict]
                line2 = ("**最严那把尺子只过 %s**（日历锚放 %s%s）——少掉的部分来自阈值尺误删的真实日，"
                         "不能当作「修好尺子就多出来的钱」。"
                         % ("、".join(_strict), "、".join(passed_cal),
                            ("，少了 " + "、".join(_lost)) if _lost else ""))
            out.append("- " + line2)

    out.append("")
    _masks = [m for m in ("published", "calendar", "strictest")
              if any((r.get("net_pct_of_capital_by_mask") or {}).get(m) is not None for r in rows)]
    _has3 = "strictest" in _masks
    if _has3:
        out.append("| 合约 | 一手名义（脱杠杆起点） | 第一个买得起的档 | 档上净收益（占这笔钱·published/calendar/strictest） | "
                   "一手占该档资本 | 全史最坏冲击占该档资本 | 判决（published/calendar/strictest） |")
    else:
        out.append("| 合约 | 一手名义（脱杠杆起点） | 第一个买得起的档 | 档上净收益（占这笔钱·published/calendar） | "
                   "一手占该档资本 | 全史最坏冲击占该档资本 | 判决（published/calendar） |")
    out.append("|---|---|---|---|---|---|---|")
    for r in rows:
        _ad = r.get("admit")
        _cal = r.get("admit_calendar")
        _bm = r.get("net_pct_of_capital_by_mask") or {}
        _pub_v = _bm.get("published")
        _cal_v = _bm.get("calendar")
        _str_v = _bm.get("strictest")
        if _pub_v is None and _cal_v is None and _str_v is None:
            _yield_cell = "?" if r.get("net_pct_of_capital") is None \
                else "%.2f%%/年" % r["net_pct_of_capital"]
        else:
            _cells = ["?" if _pub_v is None else "%.2f%%" % _pub_v,
                      "?" if _cal_v is None else "%.2f%%" % _cal_v]
            if _has3:
                _cells.append("?" if _str_v is None else "%.2f%%" % _str_v)
            _yield_cell = " / ".join(_cells) + "/年"
        _verdicts = ["?" if _ad is None else ("过" if _ad else "拒"),
                     "?" if _cal is None else ("过" if _cal else "拒")]
        if _has3:
            _st = r.get("admit_strictest")
            _verdicts.append("?" if _st is None else ("过" if _st else "拒"))
        out.append("| %s | %s | %s | %s | %s | %s | %s |"
                   % (r.get("product"),
                      "-" if r.get("one_lot_notional_cny") is None
                      else format(r["one_lot_notional_cny"], ",.0f"),
                      "-" if r.get("first_affordable_tier_cny") is None
                      else format(r["first_affordable_tier_cny"], ",.0f"),
                      _yield_cell,
                      "?" if r.get("notional_x_capital_on_tier") is None
                      else "%.0f%%" % (r["notional_x_capital_on_tier"] * 100),
                      "?" if r.get("stress_loss_pct_of_capital") is None
                      else "%.1f%%" % r["stress_loss_pct_of_capital"],
                      " / ".join(_verdicts)))
    out.append("")

    out.append("- 阶梯的定价常数写在面上、不写在这一节里：波动目标 %.0f%%、保证金 %.0f%%（交易所标准＋券商缓冲，非交易所文件）、"
               "现金腿 %s%%（%s）。换一个波动目标整条梯子就要重读——面里同时印了保证金口径手数，可以自己重算。"
               % ((d.get("vol_target") or 0) * 100, (d.get("margin_rate") or 0) * 100,
                  ("%.2f" % d["cash_rate_pct"]) if d.get("cash_rate_pct") is not None else "?",
                  d.get("cash_rate_source") or "未标注"))
    out.append("- **这一节的 bar：%s**（资本面 evidence_cutoff，不是本页下单 bar），出处 %s"
               % (fl.get("evidence_cutoff") or "未标注",
                  fl.get("path") or "results/idx_fut_carry_capital.json"))
    out.append("")
    return out


def vt_ladder_block(vl):
    head = ["## 换档扫描（同一个闸，七个档）", ""]

    vl = vl or {}
    if not vl.get("readable"):
        return head + ["- **无法核验**：档位面读不出来。缺这一行不等于「没有别的档能过闸」。", ""]
    b, t = vl.get("best_sharpe"), vl.get("tightest_admit")
    out = list(head)
    if t:
        out.append("- 能过闸的最保守档：**%s**（%g%% 波动目标）→ 年化 %.2f%%｜回撤 %.2f%%｜夏普 %.3f"
                   % (t["rung"], t["vol_target"] * 100, (t["cagr_pct"] or 0) * 100,
                      (t["maxdd_pct"] or 0) * 100, t["sharpe"] or 0))
    else:
        out.append("- 七个档里没有一档过闸（answer=%s）——那是科学债，不是缺一轮。" % vl.get("answer"))
    if b:
        out.append("- 夏普最高档：**%s** → 夏普 %.3f｜年化 %.2f%%｜回撤 %.2f%%｜判决 %s"
                   % (b["rung"], b["sharpe"] or 0, (b["cagr_pct"] or 0) * 100,
                      (b["maxdd_pct"] or 0) * 100, b["verdict"]))
    if b and b["verdict"] != "ADMIT" and t:
        out.append("- **过闸与夏普不是同一档**：波动目标低于这本账的真实波动时才真的减仓，"
                   "那些档（回撤浅）恰恰被判 %s；到了 %s 以上目标几乎不触发，等于回到满仓那本书"
                   "（回撤 %.2f%%），闸过了、夏普反而低了。"
                   % (b["verdict"], t["rung"], (t["maxdd_pct"] or 0) * 100))
        out.append("- 读法：要「能拿新钱」就接受满仓书的回撤；要「回撤浅」就先别指望这一步扩资本。"
                   "两个都要，需要这条梯子以外的第三条路。")
    out.append("- 数据到 %s（档位面 evidence_cutoff，非本页 bar），出处 %s"
               % (vl.get("evidence_cutoff") or "未标注", vl.get("path") or "?"))
    out.append("")
    return out


def fill_face(ledger=None, path=None, order_mod=None):
    """What today's open does to the book, and what the fills that already happened cost.

    r1572: this page sells a book and says whether that book may take new capital, but it
    never said the ledger has already committed to a DIFFERENT exposure at the next open
    (r1571's `pending_fill`), nor what the trades it has already made actually cost. So
    "the book in the table is what I hold" and "the book in the table is what I will hold
    after the open" read the same on paper.

    Everything is copied from the ledger the fills came from -- the promise
    (`pending_fill`), the receipts (`fill_log`) and the ledger's own self-check
    (`pending_fill_check`); the sentences are the card producer's
    (`etf_book_order.pending_fill_md`, E289). An unreadable ledger is `unreadable`, never
    "nothing is pending".
    """
    src = path or LEDGER
    led = ledger
    if led is None:
        try:
            led = _load(src)
        except Exception as exc:                               # noqa: BLE001
            return {"status": "unreadable", "evidence_cutoff": None,
                    "source": _rel(src, ROOT),
                    "why": "%s: %r" % (exc.__class__.__name__, exc)}
    if not isinstance(led, dict) or not led:
        return {"status": "unreadable", "evidence_cutoff": None, "source": _rel(src, ROOT),
                "why": "ledger is empty or not an object"}
    bars = [b for b in (led.get("bars") or []) if not b.get("withdrawn")]
    last = bars[-1] if bars else {}
    pf = led.get("pending_fill") or {}
    fills = list(led.get("fill_log") or [])
    moneys = [float(e["cost_cny"]) for e in fills if e.get("cost_cny") is not None]
    bps = [float(e.get("cost_bp_of_nav") or 0.0) for e in fills]
    return {
        "status": "ok",
        "source": _rel(src, ROOT),
        # the bar every number here was computed on: a page dated by its clock would let
        # yesterday's promise sit under today's date (E136)
        "evidence_cutoff": last.get("bar"),
        "last_bar": last.get("bar"), "last_cash": last.get("cash"),
        "pending": pf or None,
        "decided_bar": pf.get("decided_bar"),
        "fills_at_bar": pf.get("fills_at_bar"),
        "pending_scale": pf.get("pending_scale"),
        "held_cash": pf.get("held_cash"),
        "turnover": pf.get("turnover"),
        "cost_bp": pf.get("cost_bp_of_nav"),
        "cost_cny": pf.get("cost_cny"),
        "n_fills": len(fills),
        "last_fill": fills[-1].get("bar") if fills else None,
        "cum_cost_bp": round(sum(bps), 2) if fills else 0.0,
        "cum_cost_cny": round(sum(moneys), 2) if moneys else None,
        "fills": fills,
        "check": led.get("pending_fill_check"),
        "why": None,
    }


def fill_block(fl, sheet=None, page_day=None):
    """Page lines: the card's own promise/receipt sentences, then the ledger's
    self-check, then which book on this page those numbers belong to.

    r1665: the section heading and the fill-day note both used the wall clock
    (`dt.date.today()`), so a page replayed for another day told the reader the decision
    bar was "today" and dated the fill against the wrong day (E136). Both now take the
    page's own day; None keeps the old clock behaviour for callers that have no page.
    """
    fl = fl or {}
    _bar = fl.get("decided_bar") or fl.get("last_bar")
    _same_day = bool(page_day and _bar and str(page_day)[:10] == str(_bar)[:10])
    head = ("## %s开盘要成交的是什么（决策 bar 与成交时点不是同一天）" % day_word(page_day, _bar)
            if (_same_day or not page_day or not _bar)
            else "## %s 那根 bar 之后开盘要成交的是什么（决策 bar 与成交时点不是同一天）"
                 % _bar)
    if fl.get("status") != "ok":
        return [head, "",
                "- **无法核验**：账本读不出来（%s）。缺这一节不等于「没有待成交」，也不等于"
                "「今天不用动」——先修账本。"
                % (fl.get("why") or "本页没有读到账本"), ""]
    mod = _order_module()
    pf, fills = fl.get("pending"), list(fl.get("fills") or [])[-3:]
    lines = None
    if mod is not None:
        try:
            lines = list(mod.pending_fill_md(pf, fl.get("last_bar"), fl.get("last_cash"), fills,
                                            calendar_dates(),
                                            page_day or dt.date.today().isoformat(),
                                            sheet=sheet))
        except TypeError:
            try:
                lines = list(mod.pending_fill_md(pf, fl.get("last_bar"), fl.get("last_cash")))
            except Exception:                                  # noqa: BLE001
                lines = None
        except Exception:                                      # noqa: BLE001
            lines = None
    if not lines:
        lines = [head, "", "- **无法核验**：执行单模块读不出待成交那句"
                          "（缺这一行不等于没有待成交）。", ""]
    chk = fl.get("check") or {}
    lines += ["### 这笔承诺与账面行对不对得上"]
    if not chk:
        lines += ["- **账本没有发布对账结果**（`pending_fill_check` 缺失）：这不等于一致。"]
    elif chk.get("ok") is True:
        lines += ["- 对得上：决策 bar 在账面行里、它印的现金就是那一行的现金、成本＝换手×"
                  "单边×那一行的净值×资本（账本自己核的，本页只抄判词）。"]
    else:
        lines += ["- **对不上**（`%s`）：%s"
                  % (chk.get("code") or "defect", "；".join(chk.get("problems") or []) or "-")]
        lines += ["- 出现这一行时，上面的持仓表与这里的成交记录**不能当同一本书读**——问题在"
                  "账本，不在本页；先修账本再看仓位。"]
    # r1572b: the page prints two exposures (the ledger's pending book above, the quota-
    # trimmed list below). Printing them adjacent without naming which is which is exactly
    # the "two books, one paper" defect this page keeps curing -- so say it, from values.
    if pf and sheet:
        _n_pf = int(pf.get("n_pending") or 0)
        _k_pf = pf.get("pending_scale")
        _n_sh = sheet.get("n_hold") or len(sheet.get("order") or [])
        _k_sh = sheet.get("k_now")
        _same = (bool(_n_pf) and bool(_n_sh) and _n_pf == int(_n_sh)
                 and _k_pf is not None and _k_sh is not None
                 and abs(float(_k_pf) - float(_k_sh)) <= 1e-6)
        if _same:
            lines += ["- 这一行的书与下面的清单是**同一本**（%d 名·k=%.4f）。"
                      % (_n_pf, float(_k_pf))]
        elif _n_pf and _n_sh and _k_pf is not None and _k_sh is not None:
            lines += ["- **这一行的书与下面的清单不是同一本**：待成交那本 k=%.4f／%d 名"
                      "（`pending_fill` 记的规则目标），清单那本 k=%.4f／%d 名"
                      "（额度门签发的那张，见「这张单能下多大」）。两个数都真——一个是规则"
                      "要持有的书，一个是按额度能下的量，别把一个当另一个的证据。"
                      % (float(_k_pf), _n_pf, float(_k_sh), int(_n_sh))]
    if fl.get("n_fills"):
        lines += ["- 这本账至今记录了 **%d 次成交**，累计成本 **%.1fbp**%s（逐 bar `fill_log`）"
                  % (fl["n_fills"], float(fl.get("cum_cost_bp") or 0.0),
                     ("＝ **CNY %s**" % format(int(round(float(fl["cum_cost_cny"]))), ","))
                     if fl.get("cum_cost_cny") is not None else "（资本未申明，只给 bp）")]
    lines += [""]
    return lines


def _page_stamp():
    """Local wall clock, spelled the way the faces this page quotes already emit it."""
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")


def input_order_block(page_stamp=None, order_mod=None):
    """r1890: forward the ticket's own input-order check onto the CEO page.

    The ticket card and this page quote the same book, and until now only the card said
    whether it had been priced before its own inputs moved -- the page a reader opens
    first stayed silent. The sentence is produced by Tools/face_input_staleness.py and
    turned into words by etf_book_order.input_order_md; importing the producer here is
    the same rule every other block on this page follows (one reader, one verdict, no
    second implementation). If the module or its face cannot be read, the page says so:
    "could not check" may never print as "fine" (r98).
    """
    mod = order_mod if order_mod is not None else _order_module()
    if mod is None:
        return ["## 输入顺序（这一页写于它的输入之后吗）",
                "- 这条检查读不到（etf_book_order 不在此环境）——读不到不等于对得上。",
                ""]
    try:
        return mod.input_order_md(page_stamp)
    except Exception as exc:                                   # noqa: BLE001
        return ["## 输入顺序（这一页写于它的输入之后吗）",
                "- 这条检查读不到（%s: %s）——读不到不等于对得上。" % (type(exc).__name__, exc),
                ""]


def build_stress(order, capital, priced_bar, close=None):
    """Data path: replay today's weights over the whole panel, worst-window report.

    Cached per (priced bar, capital, weights, panel content) -- re-walking 20 years of a
    1,500-column panel every tick is cost without information, but the bar alone is not
    an identity: a repaired print rewrites the worst window without moving the date, and
    a re-priced ticket changes the weights on the very same bar. A cache written before
    this digest existed has no `inputs_sha256` and is a MISS, not a hit.
    """
    if not order:
        return None
    if close is None:
        try:
            import sys as _sys
            _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import etf_book_forward as F
            close, _o, _a, _f, _sc, _cls, _nf = F.build_inputs()
        except Exception as exc:
            return {"error": "%s: %s" % (type(exc).__name__, exc), "worst": {},
                    "capital_cny": capital}
    inputs_sha = stress_cache_digest(close, priced_bar, capital, STRESS_WINDOWS, order,
                                     flip_thr=flip_threshold())
    cache = os.path.join(STRESS_DIR, "STRESS-%s.json" % str(priced_bar).replace("-", ""))
    if os.path.exists(cache):
        try:
            with open(cache, encoding="utf-8") as fh:
                c = json.load(fh)
            if (c.get("inputs_sha256") == inputs_sha
                    and c.get("priced_bar") == str(priced_bar)):
                return c
        except (OSError, ValueError):
            pass
    try:
        names = [o.get("symbol") for o in order]
        wts = [float(o.get("weight") or 0.0) for o in order]
        book = book_returns(close, names, wts)
    except Exception as exc:               # honest: no panel -> no stress claim
        return {"error": "%s: %s" % (type(exc).__name__, exc), "worst": {}, "capital_cny": capital}
    st = stress_stats(book, capital=capital)
    if st is None:
        return None
    # the same replay on the repaired panel, so the page can say whether its own worst
    # day is a market day or a quote flip -- exactly one number (the raw one) is published
    clean, n_flat, thr = clean_panel(close)
    clean_st = None
    if clean is not None:
        try:
            import pandas as _pd
            clean_st = stress_stats(book_returns(clean, names, wts), capital=capital)
        except Exception:
            clean_st = None
    st["contamination"] = contamination_block(st, clean_st, n_flat, thr)
    st["capital_cny"] = round(float(capital or 0.0), 2)
    st["basis"] = ("账面权重（%s 收盘）原封不动摆回整段面板（现金 0 息），取最坏的连续 N 个交易日；"
                   "不是策略实际路径，是同一批票的最坏窗口" % str(priced_bar)[:10])
    try:
        os.makedirs(STRESS_DIR, exist_ok=True)
        with open(cache, "w", encoding="utf-8", newline="\n") as fh:
            st["priced_bar"] = str(priced_bar)
            st["inputs_sha256"] = inputs_sha
            json.dump(st, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    except OSError:
        pass
    return st


def today_action(p):
    """Does the reader have to touch the account today?

    The ticket is re-priced every session against a fixed set of weights, so the
    share counts in the order list change daily even though the DECISION has not
    moved since `book_decided_at`. Publishing that list as "buy this today" makes
    a holder re-buy a book they already own -- at 8bp a side that is more than the
    book's own expected annual return. So the page has to name the world the
    reader is in:

      rebalance -- this priced bar IS the decision bar: trade.
      open      -- the reader is not in the book yet: buy the list once.
      hold      -- already holding and the decision has not moved: do nothing.
      unknown   -- a date face is missing; refuse to guess.
    """
    decided = p.get("book_decided_at")
    priced = p.get("priced_bar")
    holding = bool((p.get("forward") or {}).get("bars"))
    out = {"mode": "unknown", "holding": holding, "book_decided_at": decided,
           "priced_bar": priced, "next_trade_date": None, "trade_day_is_today": False,
           "cost_if_retraded_pct_per_year": None,
           "cost_basis": None}
    if not decided or not priced:
        return out
    decided_bar_is_priced = (str(decided) == str(priced))
    if decided_bar_is_priced:
        out["mode"] = "rebalance" if holding else "open"
    else:
        out["mode"] = "hold" if holding else "open"
    out["next_trade_date"] = p.get("next_rebalance_date") if out["mode"] == "hold" else priced
    # r1544: the "next trading day" the sheet names can BE the day this page is for. On that
    # morning "do nothing today" reads as "nothing to do at all" -- the reader closes the page
    # exactly when the 20-bar window ends and loses the rebalance. Name which day it is. A
    # missing date face stays False: unknown is not "later".
    _gen = p.get("generated_for_date")
    out["trade_day_is_today"] = bool(_gen and out["next_trade_date"]
                                     and str(_gen) == str(out["next_trade_date"]))

    # What chasing this list every session would cost, in percent of CAPITAL per year.
    # 2 sides x cost_bp on the book slice x a 250-session year -- an assumption, published.
    cost_bp = p.get("cost_bp_per_side")
    k = p.get("k_now")
    if cost_bp and k:
        per_year = 2.0 * (float(cost_bp) / 10000.0) * TRADING_DAYS_PER_YEAR * float(k)
        out["cost_if_retraded_pct_per_year"] = round(per_year * 100.0, 2)
        out["cost_basis"] = ("2 sides x %s bp x %d sessions x book share %.4f, on capital"
                             % (cost_bp, TRADING_DAYS_PER_YEAR, float(k)))
    return out


def build(with_stress=False, window_label=None):
    """Assemble the page. `window_label` lets a caller pin the row-label face.

    r1251: without it, a selftest that checks "the full column carries the full window"
    could only be written against whatever the artifact happened to hold that morning -- the
    legs then pass on a coincidence and go red the day the panel re-prices the book.
    """
    ptr, tk, tk_path = _load_ticket()
    card = _load(CARD) if os.path.exists(CARD) else {}
    ledger = _load(LEDGER) if os.path.exists(LEDGER) else {}

    nav = float(tk.get("ticket", {}).get("nav") or 0.0)
    order = list(tk.get("ticket", {}).get("order") or [])
    cash_amt = float(tk.get("ticket", {}).get("cash_amount") or 0.0)
    book_amt = float(tk.get("ticket", {}).get("book_amount") or 0.0)
    cash_w = float(tk.get("ticket", {}).get("cash_weight") or 0.0)
    cash_leg = tk.get("ticket", {}).get("cash_leg") or "cash (no instrument named)"

    bars = list(ledger.get("bars") or [])
    fwd = {"bars": len(bars), "inception": None, "nav": None, "since_inception_pct": None,
           "as_of": None}
    if bars:
        fwd["inception"] = bars[0].get("bar")
        fwd["as_of"] = bars[-1].get("bar")
        fwd["nav"] = bars[-1].get("nav")
        fwd["since_inception_pct"] = round((float(bars[-1]["nav"]) - 1.0) * 100.0, 4)
    # r1720: the ledger records the card's 12-name book, the executable sheet carries the
    # ticket's width. The page printed both and only the RECEIPT section said they were two
    # books, so the +1.09% on the marks read as the sheet's own performance. Both widths are
    # read off their owners (book_in_force / the ticket's order), never typed here.
    _bif = ledger.get("book_in_force") or {}
    _book_names = [str(s) for s in (_bif.get("names") or []) if s]
    _ticket_names = [str(o.get("symbol")) for o in order if o.get("symbol")]
    fwd["book_bar"] = _bif.get("bar")
    fwd["book_n_hold"] = len(_book_names) or None
    fwd["ticket_n_hold"] = len(_ticket_names) or None
    fwd["names_overlap"] = (len(set(_book_names) & set(_ticket_names))
                            if _book_names and _ticket_names else None)

    # the daily answer to "are we beating just buying the four exposures" -- read off the
    # forward ledger's own benchmark block, never re-priced here (one price source)
    bench = (ledger.get("benchmark") or {}).get("latest") or {}
    # r1316: a spread with no horizon is read as a verdict. Carry the ledger's own
    # power table (what edge this record can resolve inside 6m/1y/2y/3y, and how
    # many YEARS the published alphas would need) beside the number.
    _pw = ((ledger.get("benchmark") or {}).get("significance") or {}).get("power") or {}
    vs_basket = None
    if bench.get("excess_pp") is not None:
        vs_basket = {
            "bar": bench.get("bar"),
            "book_nav": bench.get("book_nav"),
            "basket_nav": bench.get("basket_nav"),
            "excess_pp": bench.get("excess_pp"),
            "basket": ((ledger.get("benchmark") or {}).get("labels") or {}),
            "basis": "等权 1/4、同一换仓日、次日开盘成交",
            "horizon": ({"min_detectable_edge_pp": _pw.get("min_detectable_edge_pp"),
                         "years_for_80pct_power": _pw.get("years_for_80pct_power"),
                         "candidate_sources": _pw.get("candidate_sources")}
                        if _pw.get("available") else None),
        }

    bt = (card.get("backtest") or {})
    page_window_label = window_label if window_label is not None else window_label_face()
    band = {}
    # r1655: the table below is three rulers, and until now none of the three rows said which
    # day it was measured to -- a reader could only assume it was the page's headline bar.
    # Each row now carries the bar of the panel its numbers came from: the ticket row from the
    # window-label face's own panel, the two card rows from the card's evidence_cutoff.
    _tk_bar = str(tk.get("evidence_cutoff") or "")[:10] or None
    _wl_bar = None
    if isinstance(page_window_label, dict):
        _wl_bar = (((page_window_label.get("panel") or {}).get("last_bar"))
                   or ((page_window_label.get("inputs") or {}).get("evidence_cutoff")))
    _wl_bar = str(_wl_bar)[:10] if _wl_bar else _tk_bar
    _card_bar = str(card.get("evidence_cutoff") or "")[:10] or None
    # the executable ticket prices its own book; quote that口径 first, from the ticket itself
    tk_book = (tk.get("metrics") or {}).get("book") or {}
    wl = page_window_label
    if tk_book:
        label = "%d 名·可执行单口径（本单这份账）" % (tk.get("n_hold") or len(order))
        tr = (wl or {}).get("table_row") or {} if (wl or {}).get("status") == "ok" else {}
        if (tr.get("full") or {}).get("cagr_pct") is not None:
            # r1216: the full column carries the FULL window; the ticket's own 683-bar
            # return moves to the 2024+ column, where the card's 18.35% already sits.
            band[label] = {
                "full": {"cagr_pct": round(tr["full"]["cagr_pct"], 2),
                         "sharpe": round(tr["full"]["sharpe"] or 0.0, 2),
                         "maxdd_pct": round(tr["full"]["maxdd_pct"] or 0.0, 2)},
                "oos": {"cagr_pct": round(tr["oos"]["cagr_pct"], 2),
                        "sharpe": round(tr["oos"]["sharpe"] or 0.0, 2),
                        "maxdd_pct": round(tr["oos"]["maxdd_pct"] or 0.0, 2)}}
            # r1216b: the middle window rides along only when the face publishes it
            # (the three segments tile the full window). Without it the cell is a
            # dash, never a number borrowed from a neighbour.
            if (tr.get("is") or {}).get("cagr_pct") is not None:
                band[label]["is"] = {
                    "cagr_pct": round(tr["is"]["cagr_pct"], 2),
                    "sharpe": round(tr["is"].get("sharpe") or 0.0, 2),
                    "maxdd_pct": round(tr["is"].get("maxdd_pct") or 0.0, 2)}
        else:
            # no relabelled cell: print the ticket's own numbers in the 2024+ column only,
            # because that is the window they were measured on. "Unknown" never reads as a
            # full-window return (E192 / E256 lineage).
            band[label] = {
                "full": {"cagr_pct": None, "sharpe": None, "maxdd_pct": None},
                "oos": {"cagr_pct": round(tk_book["cagr"] * 100, 2),
                        "sharpe": round(tk_book["sharpe"], 2),
                        "maxdd_pct": round(tk_book["maxdd"] * 100, 2)}}
        if band.get(label) is not None and _wl_bar:
            band[label]["priced_bar"] = _wl_bar
    for key, label in (("n5_base", "5 名·beta 覆盖"),
                       ("n12_vt08", "12 名·8% 波动目标（生产卡片口径）")):
        blk = bt.get(key) or {}
        if not blk:
            continue
        row = {}
        for seg in ("full", "is", "oos"):
            s = blk.get(seg) or {}
            if s:
                row[seg] = {"cagr_pct": round(s["cagr"] * 100, 2),
                            "sharpe": round(s["sharpe"], 2),
                            "maxdd_pct": round(s["maxdd"] * 100, 2)}
        if _card_bar:
            row["priced_bar"] = _card_bar
        band[label] = row

    # the same percentages expressed in yuan on THIS ticket's capital -- a unit change, not a new estimate
    money = money_cny(tk, nav)

    feed = tk.get("feed_status") or {}
    agree = tk.get("card_agreement") or {}
    # r2439: `card_agreement` is the ticket's snapshot from the moment it was issued. The card
    # can re-run a bar afterwards (it did: 12-02 -> 12-03), and then one page printed "same
    # day" in the section above and "card priced 12-02" in its own footer -- one fact with two
    # answers, and the auditor filed the block as undated because it disagreed with itself.
    # The days below come from the live three-way face (single source = the same
    # etf_book_production.priced_faces call the section above prints); the issuance-time
    # snapshot is kept under `as_issued` whenever the two disagree, so no fact is dropped.
    _pf_live = priced_faces(feed.get("ticket_bar"))
    _ag_live = agreement_face(agree, _pf_live)
    cal = calendar_dates() if os.path.exists(CAL) else []
    next_reb = trading_days_after(cal, tk.get("evidence_cutoff"), tk.get("next_decision_bars"))
    # r2667: the official calendar stops at the last published year, so a horizon that
    # crosses New Year has no session list to count in. Printing None there reads as
    # "there is no next rebalance"; estimating silently would pass a weekday run for the
    # official list. Do the estimate, and carry the fact that it IS an estimate so the
    # page can say which one it is.
    next_reb_estimated = False
    if next_reb is None:
        next_reb = _weekday_days_after(tk.get("evidence_cutoff"),
                                       tk.get("next_decision_bars"))
        next_reb_estimated = next_reb is not None
    today = dt.date.today().isoformat()

    page = {
        "schema": "etf-book-ceo-page/v1",
        "generated_for_date": today,
        "evidence_cutoff": tk.get("evidence_cutoff"),
        "priced_bar": feed.get("ticket_bar"),
        "feed_status": feed.get("status"),
        "feed_lag_days": feed.get("lag_days"),
        # r1633: the bar the market expects, so the page can say "we are a day behind"
        # instead of only "these sections agree with each other".
        "expected_bar": feed.get("expected_bar"),
        "capital_cny": nav,
        "book_amount_cny": round(book_amt, 2),
        "cash_amount_cny": round(cash_amt, 2),
        "cash_weight": round(cash_w, 4),
        "cash_leg": cash_leg,
        "cash_yield": cash_yield(cash_amt),
        # r1719: the same next decision bar this page already prints ("next rebalance") —
        # one clock, so the forward cash line cannot disagree with the schedule above it.
        "cash_money": cash_money_face(cash_amt, tk, next_bar=next_reb),
        "cash_ladder": cash_ladder(cash_amt),
        # r1623: the four sections above are the page's own arithmetic; declare what each
        # one reads so a section dated before the headline bar is not read as unproduced.
        "page_computed": page_computed_provenance(),
        "k_now": tk.get("k_now"),
        "n_hold": tk.get("n_hold"),
        "cost_bp_per_side": tk.get("cost_bp_per_side"),
        "book_decided_at": tk.get("book_decided_at"),
        "next_decision_bars": tk.get("next_decision_bars"),
        "next_rebalance_date": next_reb,
        # r2667: True when the date above came from the weekday run (official 2027
        # sessions not published yet), so the page can say which ruler it used.
        "next_rebalance_estimated": next_reb_estimated,
        "order": [{"symbol": o.get("symbol"), "class": o.get("class"),
                   "class_zh": CLASS_ZH.get(o.get("class"), o.get("class")),
                   "weight": o.get("weight"), "price": o.get("price"),
                   "lots": o.get("lots"), "shares": o.get("shares"),
                   "amount_cny": o.get("amount")} for o in order],
        "forward": fwd,
        "vs_basket": vs_basket,
        "backtest_band": band,
        "excess_pp": (tk.get("metrics") or {}).get("excess_pp"),
        "money_cny": money,
        # r1618: both blocks are the ticket's own backtest, so each publishes the window
        # end it was measured at instead of leaving the reader to assume the headline bar.
        "ticket_book": _with_cutoff(tk_book, tk),
        "same_beta_benchmark": _with_cutoff(
            (tk.get("metrics") or {}).get("same_beta_benchmark"), tk),
        # r1655: the two booleans below are claims ABOUT two dates, and the page kept the
        # claims while dropping both dates (`card_priced_bar` / `ticket_priced_bar` sit in the
        # ticket's own card_agreement). "same priced bar = True" cannot be checked by any
        # reader; naming the two days makes both the claim and its evidence visible.
        # r2439: the days and the boolean are the LIVE face's, not the issuance snapshot --
        # otherwise this block can disagree with the section that prints the same fact. The
        # snapshot rides along as `as_issued` only when it differs.
        "agreement": _ag_live,
        # r1656: this block is a list of paths, not a measurement -- it will never carry a
        # bar, and the section auditor asked for one every round. Declared, with the enum
        # the auditor validates, so the "undated" bucket holds only sections that owe a date.
        "sources": {"ticket": _rel(tk_path, ROOT),
                    "card": "results/etf_book_production/latest.json",
                    "ledger": "results/etf_book_forward/LEDGER.json",
                    "calendar": "data/exchange_calendar.csv",
                    "no_bar_reason": PAGE_NO_BAR_REASONS["sources"]},
        "caveats": [
            "回测票池是现存 ETF（有幸存者偏差）；2020-2023 段弱、收益主要集中在 2024 之后。",
            "前向账本只有 %d 个交易日，自起始净值 %.4f 不构成业绩记录。" % (fwd["bars"], fwd["nav"] or 0.0),
            "现金腿若不下单，账本按 %s 计息；不买逆回购则实际是 0 息。" % cash_leg,
            "这是研究产出，不是投资建议；实盘下单是 CEO 的直接权限，公司自动实盘仍是 CEO 唯一门。",
        ],
    }
    page["ticket_days"] = ticket_days_of(page)
    page["card_days"] = card_days_of(page)
    page["today_action"] = today_action(page)
    # r1573: "what do I buy" and "is this book allowed new money" are two answers; the page
    # printed the first and left the second to the order sheet's §准入判决.
    page["admission"] = admission_face(ledger.get("last_bar") or fwd.get("as_of"))
    # r1896 bm-c: the §准入判决 block prints two dates from the era-capacity face (算到 / 面生成于)
    # plus the same cutoff on its capacity-against-line sentence, but the page JSON carried no copy
    # of that face -- so an auditor could read the numbers and not the day they were computed on.
    # The block now gets its own section, read-only, absent (not zero) when the face is not on disk.
    page["era_capacity"] = era_capacity_face()
    # r1613: the verdict above grades the adopted rung only. The sweep that says whether
    # another rung could pass belongs beside it, or the reader cannot tell "no legal rung"
    # from "nobody looked".
    page["vt_ladder"] = vt_ladder_face()
    # r1614: the ladder answers on ONE decision grid. Four grids, same gate, is what
    # decides whether that answer can be adopted -- or whether the calendar chose it.
    page["vt_phases"] = vt_phases_face()
    # r1658: the ladder and the calendars both end in "no"; the reader's next idea is
    # de-risking only in the bad states. It has been priced and refused -- print it, or
    # an empty answer reads as "nobody looked".
    page["derisk"] = derisk_face()
    # r1708: the fourth road -- swap the index sleeve for index futures. Twenty rounds priced
    # it and this page never carried a line, so the reader could only assume nobody looked.
    page["futures_sleeve"] = futures_sleeve_face()
    # r1709: the natural next question after "one lot is a whole book" is "how much money
    # makes it have a place" -- the capital face answers it and nothing here printed it.
    page["futures_ladder"] = futures_ladder_face()
    # r1714: the ladder ends on "not buyable at this size"; the remaining use for the one
    # affordable contract is hedging what we already hold, and that has now been priced.
    page["futures_hedge"] = futures_hedge_face()
    # r1715: that hedge's whole case is a beta measured on 52 days. The interval is a face
    # of its own, and it separates "the tail beta is real" from "the short buys anything".
    page["futures_hedge_tail"] = futures_hedge_tail_face()
    # r1721: that hedge stopped on a unit question, and only IH ever got asked it.
    page["lot_floor"] = lot_floor_face()
    # r1725: the lot question was answered by hand-fixing one lane's roster; every other
    # lane now gets the same question asked of it -- is a file on your disk missing from
    # your own list?
    page["roster_audit"] = roster_audit_face()
    # r1572: the page must also say what the ledger has already committed to at the next
    # open, and what the trades it made actually cost -- the table below is the target
    # book, not the book on the account.
    page["fill"] = fill_face(ledger=ledger)
    page["bets"] = bets_face()
    page["family_coherence"] = family_coherence()
    # r2439: one read per page -- the agreement block above already asked this face; asking
    # it twice could land between two states of a moving card and print two answers on one page.
    page["priced_faces"] = _pf_live if _pf_live is not None else priced_faces(page["priced_bar"])
    page["cash_handshake"] = cash_handshake(cash_amt, page["cash_ladder"], today=today)
    page["carry_regime"] = carry_regime()
    # r1717: the carry section prices the cash the book lends out; this one prices the cash
    # the book parks. Two calibers of the same sleeve, and they had never been reconciled.
    page["idle_cash"] = idle_cash_face()
    # r1721: the cash section prints a gap between two calibers; this is the face that says
    # whether its 1bp "same caliber" band can ever fire and what the gap is made of.
    page["cash_caliber"] = cash_caliber_face()
    page["leg_split"] = leg_split()
    page["concentration"] = concentration_face()
    page["sleeve_gate"] = sleeve_gate_face()
    page["sleeve_paths"] = sleeve_paths_face()
    page["exposure_timing"] = exposure_timing_face()
    page["cost_tape"] = cost_tape_face()
    page["vol_window"] = vol_window_face()
    page["vol_window_edge"] = vol_window_edge_face()
    # r2478: the section counts say which sections read a newer bar; this face prices what
    # one book day does to those same fields, so "one bar ahead" is not an unmeasured word.
    page["ahead_day_weight"] = ahead_day_weight_face()
    page["lookahead"] = lookahead_face()
    page["causal_rebuild"] = causal_rebuild_face()
    page["research_arc"] = research_arc_face()
    page["underwater"] = underwater_face()
    page["sample_window"] = sample_window_face()
    page["universe_lock"] = universe_lock_face()
    page["entry_gate"] = entry_gate_face()
    page["live_quote"] = live_quote_face()
    page["sellability"] = sellability_face()
    page["capital"] = capital_face()
    page["gap"] = gap_face()
    page["permission"] = permission_face()
    page["k_gap"] = k_gap_face(page_bar=page["priced_bar"],
                               ticket_file=os.path.basename(tk_path or ""))
    page["premium_leak"] = premium_face()
    page["premium_forward"] = premium_forward_face(tk.get("ticket") or {})
    page["sibling_gap"] = sibling_gap_face()
    page["label_census"] = label_census_face()
    page["alias_census"] = alias_census_face()
    page["harvest_census"] = harvest_census_face()
    page["alias_stability"] = alias_stability_face()
    page["capacity_edge"] = capacity_edge_face()
    page["capacity_ticket"] = capacity_ticket_face()
    page["width_fit"] = width_fit_face()
    page["width_return"] = width_return_face()
    page["closed_axes"] = closed_axes_face()
    page["floor_provenance"] = floor_provenance_face()
    page["vol_target_gate"] = vol_target_face()
    page["positions"] = positions_face()
    page["executed"] = executed_face(tk, fills=(page.get("fill") or {}).get("fills"))
    page["do_or_wait"] = do_or_wait_face()
    page["cost_depth_year"] = cost_depth_year_face()
    page["supply_capacity"] = supply_capacity_face()
    page["band_ruler"] = band_ruler_face()
    page["grid_ladder"] = grid_ladder_face()
    page["window_label"] = page_window_label
    page["envelope"] = envelope_face()
    page["stress"] = build_stress(order, nav, feed.get("ticket_bar")) if with_stress else None
    return page, today


def _section_bars_module():
    try:
        from scripts import live_book_section_bars as _SB
    except Exception:
        try:
            import live_book_section_bars as _SB
        except Exception:
            return None
    return _SB


def section_bars_face(page):
    """Which bar is each section priced on? Asked through the face's own implementation.

    r1543: the page declares one `priced_bar` at the top and leaves the reader to assume
    every number below is that day's. It is not -- on 2026-11-11 twelve of 33 dated
    sections sat on 2026-10-26..11-08. Nothing was wrong with them (a section prices the
    bar its face was last built on) but the page never said so, so an old number and a
    today number looked like two numbers from one day that disagree.
    """
    mod = _section_bars_module()
    if mod is None:
        return None
    try:
        return mod.section_bars(page)
    except Exception:
        return None


def section_bars_block(sb):
    """Page lines: how many sections share the headline bar, and which do not."""
    if not sb:
        return []
    head = sb.get("headline_bar")
    n = sb.get("n_sections") or 0
    if head is None or n == 0:
        return []
    off = sb.get("off_headline") or []
    unk = sb.get("unknown_sections") or []
    # r1316: `ahead` is the mirror case. A lane that has already printed today's bar while
    # the book's own panel still sits on yesterday used to fall through to "every section is
    # priced on the headline", which is a false sentence on a page that carries one.
    ahead = sb.get("ahead_of_headline") or []
    _ahead_txt = ""
    if ahead:
        _ahead_txt = ("另有 **%d 个比页头更新**（%s 已到 %s）——那些节读的车道已经走完当天，"
                      "而这本书自己的面板还停在前一根 bar 上，两类数不能相加。"
                      % (len(ahead), "、".join("`%s`" % r.get("key") for r in ahead),
                         "、".join(sorted({str(r.get("bar")) for r in ahead}))))
    out = []
    # r2385: count with the face's own number, not "sections minus the ones it named".
    # A section can carry more than one date (n_undated_mixed), and then n - len(off) calls
    # it priced on the headline while the face explicitly does not -- the page printed 73
    # while the face that fed it printed 72 on the same run.
    n_on = sb.get("n_on_headline")
    n_on = (n - len(off)) if n_on is None else int(n_on)
    _extra = (n - len(off)) - n_on
    _extra_txt = ("" if _extra <= 0 else
                  "（另有 %d 节自己带着不止一个日期，不计入）" % _extra)
    if not off and not ahead:
        out.append("> 这一页 %d 个带日期的节全部定价在 **%s**。" % (n, head))
    elif not off and ahead:
        out.append("> 这一页 %d 个带日期的节里 **%d 个在 %s**，%s"
                   % (n, n - len(ahead), head, _ahead_txt))
    else:
        oldest = sb.get("oldest")
        lag = sb.get("max_lag_sessions")
        _groups = {}
        for _r in off:
            _groups.setdefault(_r["bar"], []).append(_r["key"])
        _parts = []
        for _bar in sorted(_groups):
            _keys = _groups[_bar]
            _nm = ("`%s`" % _keys[0]) if len(_keys) == 1 \
                else "、".join("`%s`" % k for k in _keys)
            _parts.append("%s %s" % (_nm, _bar))
        out.append("> 这一页 %d 个带日期的节里 **%d 个在 %s**%s，其余 **%d 个停在更早的 bar**"
                   "（最旧 %s，落后 %s 个交易日）：%s。"
                   % (n, n_on, head, _extra_txt, len(off), oldest,
                      "?" if lag is None else lag, "；".join(_parts)))
        out.append("> 那些节读的是各自面上一次生成时的数，不是今天的仓位；今天的数字只在前面那 %d 个里。"
                   % n_on)
    if ahead and off:
        # both directions at once: the line above counts only the sections behind, so the
        # newer ones would otherwise disappear from the page entirely.
        out.append("> %s" % _ahead_txt)
    # r1628: a section that measures a fixed window carries that window's END as its date, and
    # printing it in the same list as "stopped at an older bar" sends the reader looking for a
    # re-run that would not move it. The audit decides (single source: its rows carry `window`).
    _wb = [r for r in off if r.get("window_bound")]
    if _wb:
        out.append("> 其中 %s 量的是**一整段固定窗口**：%s，它印的日期就是那段窗口的终点，"
                   "不是某一根 bar 没跟上——要它站到页头那根 bar 上，只能把整段窗口重算一遍。"
                   % ("、".join("`%s`" % r["key"] for r in _wb),
                      "、".join("%s 至 %s" % ((r.get("window") or ["?", "?"])[0],
                                              (r.get("window") or ["?", "?"])[1])
                               for r in _wb)))
    # r1629: the audit already knows which panel those sections hang off, and now it also
    # knows whether that panel's owner wrote its own heartbeat. Printing only "the panel
    # stopped" leaves the reader unable to tell a late lane from a stopped machine, so the
    # audit's own sentence is printed verbatim (single source: one judgement, one place).
    _debt_sentence = sb.get("page_computed_debt_sentence")
    if _debt_sentence:
        out.append("> %s。" % str(_debt_sentence).rstrip("。"))
    if unk:
        # r1617: a count tells the reader that part of the page cannot be checked and nothing
        # about which part -- the same shape as "7 unverifiable lanes" with no owner named
        # (r1159), where nobody can act on the sentence. So the names go in it.
        out.append("> 另有 %d 个节不带任何日期字段，无法核验它们算到哪天（不猜测成同一天）：%s。"
                   % (len(unk), "、".join("`%s`" % k for k in unk)))
    out.append("")
    return out


ADW_JSON = os.path.join(ROOT, "results", "etf_book_ahead_day_weight.json")


def ahead_day_weight_face(path=ADW_JSON):
    """Read the "what one book day is worth" face; None when it is absent or unreadable.

    r2478: the section counts say WHICH sections read a bar newer than the headline and
    nothing about what that bar is worth, so "one bar ahead" read as a rounding difference.
    One implementation: `scripts/etf_book_ahead_day_weight.py` measures it; this only reads
    the published file. A missing face returns None and the block prints nothing -- an
    unmeasured quantity never prints as a zero (r98).
    """
    try:
        with io.open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return None
    if not isinstance(d, dict) or d.get("schema") != "etf_book_ahead_day_weight/v1":
        return None
    return d


def ahead_day_weight_block(f):
    """Page lines: the scale of one book day for the sections that read a newer bar.

    Silent in two cases, both deliberate: no section is ahead (the count line already said
    so), and the face is absent. "Compared equal" and "nothing to compare" are different
    facts and get different sentences (r2478), because a measured zero must not read as
    "unmeasured" and a gap must not read as a zero.
    """
    if not f:
        return []
    n = int(f.get("n_ahead") or 0)
    if n <= 0:
        # r2478: the clean case still names the face and its cutoff, because "no section is
        # ahead" and "nobody measured" look identical on a page that only prints the counts.
        return ["- 也核对了反方向：**没有任何节读着比页头更新的一根 bar**"
                "（体检面 `results/etf_book_ahead_day_weight.json`，截止 %s）——"
                "这一页没有要称重的差额，不是没量。" % (f.get("evidence_cutoff") or "—"), ""]
    head = "这个地方有 %d 个节读着比页头更新的一根 bar；" % n
    v = f.get("verdict")
    if v == "AHEAD_DAY_HAS_WEIGHT":
        top_m = f.get("top_money_day") or {}
        top_u = f.get("top_unit_day") or {}
        bits = []
        if top_m.get("delta") is not None:
            bits.append("把同一批字段推进一整个账面日，最大的金额叶子动 **¥%s**（`%s`）"
                        % (format(abs(top_m["delta"]), ",.0f"), top_m.get("path") or "?"))
        if top_u.get("delta") is not None:
            bits.append("最大的非金额叶子动 **%s**（`%s`）"
                        % (format(abs(top_u["delta"]), ",.4g"), top_u.get("path") or "?"))
        if not bits:
            return []
        return [head + "；".join(bits) +
                "——**这是量级参照**（已发表两页逐叶比出来的），不是这些节与页头的实际差额。", ""]
    if v == "AHEAD_DAY_IS_FLAT":
        return [head + "把同一批字段推进一整个账面日，**一个叶子都没变**"
                      "（量到的零，不是「量不了」）。", ""]
    return [head + "已发表的两页在这些节下**没有共同的叶子，量不了**——"
                  "这里不估一个数（缺面 ≠ 零）。", ""]


def feed_lag_block(p):
    """Page lines: this page is priced on a bar the market has already passed.

    r1633: the section-count line above is honest per section, and still misleading as a
    headline -- 43 of 48 sections sitting on 2026-11-12 reads as "they all agree on today"
    when the market has already closed 2026-11-13. The ticket knows which bar the market
    expects (`feed_status.expected_bar`), so that number belongs on the first screen: a
    reader who stops after the section list never learns the whole page is a day old.
    """
    status = p.get("feed_status")
    lag = p.get("feed_lag_days")
    priced = p.get("priced_bar")
    if not priced or status != "stale_feed" or not lag:
        return []
    expected = p.get("expected_bar")
    if not expected:
        return ["> **这一页还没跟上今天的收盘**：它按 **%s** 定价，票面自己说比市场落后 %s 个交易日。"
                % (priced, lag)]
    return ["> **这一页还没跟上今天的收盘**：它按 **%s** 定价，而市场已经收出 **%s** 的 bar"
            "（落后 %s 个交易日）——今天收盘的价格还没进这张单，上面的份额是老 bar 上的数；"
            "上游面板推进后重算，份额会跟着价格漂一点，但权重不变。"
            % (priced, expected, lag)]


FLEET_FRESHNESS = os.path.join(ROOT, "results", "data_lane_freshness.json")


def fleet_state(path=None):
    """Which machines still write their own heartbeat, and who runs whose lanes.

    Read from the published freshness board (results/data_lane_freshness.json), not from the
    heartbeat files: that board already splits "where the numbers live" from "who vouches for
    them" (r1162), and a second derivation here would be a second answer to one question.
    None = unreadable, which must never print as "everyone is fine" (r98/E254).
    """
    p = FLEET_FRESHNESS if path is None else path
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh) or {}
    except (OSError, ValueError, TypeError):
        return None
    hosts = d.get("hosts") or {}
    if not isinstance(hosts, dict) or not hosts:
        return None
    rows = []
    for name in sorted(hosts):
        h = hosts[name] or {}
        if not isinstance(h, dict):
            continue
        rows.append({
            "host": name,
            "last_seen": h.get("last_seen") or h.get("ts"),
            "age_h": h.get("age_h"),
            "alive": h.get("alive"),
            "lanes": list(h.get("lanes") or []),
            "taken_over": dict(h.get("lanes_taken_over") or {}),
        })
    if not rows:
        return None
    # the board's own generation stamp is not a bar; keeping it under a loose name (`as_of`)
    # made the section auditor read this block as priced on 2026-11-14 (r1673) -- the clock a
    # board was written at and the bar it describes are two different quantities.
    return {"board_ts": d.get("as_of"), "verdict": d.get("verdict"), "rows": rows}


def _age_words(age_h):
    if age_h is None:
        return "?"
    try:
        v = float(age_h)
    except (TypeError, ValueError):
        return "?"
    if v >= 48.0:
        return "%.1f 天" % (v / 24.0)
    return "%.1f 小时" % v


def fleet_block(st):
    """The fleet row the CEO paper never carried: three machines, and who is still awake.

    Two of three machines had stopped writing their own heartbeat while their lanes kept
    running on this host, and every CEO-facing surface read as if the firm were whole. The
    block says only what the freshness board measured -- a stopped heartbeat, and which host
    now runs those lanes. It never calls a machine dead (E254: silence is not death; the
    independent evidence lives in that machine's own artefacts, not in its pulse).
    """
    out = ["## 机队实况（谁在写自己的心跳）", ""]
    if not st or not (st.get("rows") if isinstance(st, dict) else None):
        out.append("- **读不到机队面**（`results/data_lane_freshness.json`）—— 这一节空着不是"
                   "「三台都在跑」，是「这一页核不了」；读不到不等于正常。")
        out.append("")
        return out
    rows = st.get("rows") or []
    out.append("| 机器 | 它自己的心跳停在 | 距今 | 它管的车道 | 这些车道现在谁在跑 |")
    out.append("|---|---|---|---|---|")
    quiet = []
    unknown = []
    for r in rows:
        host = r.get("host") or "?"
        seen = str(r.get("last_seen") or "")
        seen = seen[:16].replace("T", " ") if seen else "—"
        lanes = "、".join(r.get("lanes") or []) or "—"
        tk = r.get("taken_over") or {}
        if tk:
            by = {}
            for lane, who in tk.items():
                by.setdefault(who, []).append(lane)
            run = "；".join("%s 代跑 %s" % (who, "、".join(sorted(v)))
                            for who, v in sorted(by.items()))
        else:
            run = "自己"
        flag = ""
        if r.get("alive") is False:
            flag = "（停）"
            quiet.append(r)
        elif r.get("alive") is None:
            flag = "（未判）"
            unknown.append(r)
        out.append("| %s%s | %s | %s | %s | %s |"
                   % (host, flag, seen, _age_words(r.get("age_h")), lanes, run))
    out.append("")
    if quiet:
        bits = ["%s（%s）" % (r.get("host"), _age_words(r.get("age_h"))) for r in quiet]
        moved = sorted({lane for r in rows for lane in (r.get("taken_over") or {})})
        out.append("- **%d 台机没有在写自己的心跳**：%s。%s"
                   % (len(quiet), "、".join(bits),
                      ("其中 %d 条车道已由别人代跑：%s。" % (len(moved), "、".join(moved)))
                      if moved else "这些车道眼下没有声明代跑。"))
    elif unknown:
        # the third state: a row whose pulse cannot be read is not a stopped machine and not
        # a healthy one (r98). Printing the "everyone is fine" sentence over it is the exact
        # defect this block exists to stop.
        out.append("- **%d 台机的心跳核不了**：%s。读不到既不是「停了」，也不是「正常」。"
                   % (len(unknown), "、".join(r.get("host") or "?" for r in unknown)))
    else:
        ages = [r.get("age_h") for r in rows if r.get("age_h") is not None]
        out.append("- **每台机都在写自己的心跳**（最近一次 %s）；没有车道被代跑。"
                   % _age_words(min(ages) if ages else None))
    out.append("- 说明：这一节只报两件被量过的事——「它自己的心跳文件没更新」和「它的车道现在由谁在跑」。"
               "心跳停了不等于机器死了（要判生死，得看它自己还留没留下产物）；读不到那一行也不是「正常」。")
    # r1673: every "how long ago" in the table is that board's reading, not the reader's
    # clock. Without the board's own stamp the ages silently stop being true as the page
    # ages (r1671 family: the printed number must carry the moment it was measured).
    _bs = st.get("board_ts")
    if _bs:
        out.append("- 上表每个「距今」是**机队面自己那一刻的读数**（机队面 as_of %s），"
                   "不是本页的钟；页面离开那一刻越久，表里的数就越旧。" % _bs)
    out.append("")
    return out


def render_md(p, sb=None, page_stamp=None):
    L = []
    add = L.append
    add("# 今日 ETF 实盘单 —— %s" % p["generated_for_date"])
    add("")
    add("> 一页纸，全部数字从机器面直接抄来：单子来自可执行票、预期来自生产卡片、账面来自前向账本。没有新增判断。")
    add("")
    # r1314: this section talks about 「今天」 in the reader's own day (the page's own day),
    # not the pricing bar, so the heading names exactly that day. Below it, the paragraph
    # that points at the older sections inherits it and stops being undatable.
    add("## 一句话（本页 %s 这一版）" % p["generated_for_date"])
    inv = p["book_amount_cny"]
    act = p.get("today_action") or {"mode": "unknown"}
    mode = act.get("mode")
    if mode == "hold":
        if act.get("trade_day_is_today"):
            add("**今天就是换仓日——等收盘。** 这套组合上一次定稿 **%s**，本页按 **%s** 的收盘价定价；"
                "**%s 收盘后（15:00）**的新 bar 才是这次换仓的定价 bar，届时按同一套规则重算份额、"
                "次日开盘成交。开盘前不要照下面这张清单下单——它是旧 bar 上的仓位，不是今天的指令。"
                % (p["book_decided_at"], p["priced_bar"], p["next_rebalance_date"]))
        else:
            add("**今天不用动手。** 这套组合上一次定稿 **%s**，今天只是按新的收盘价（**%s**）把同一批权重重新算成份额——"
                "清单里份额和金额的变化是价格漂移，不是新指令。下一个动手日是 **%s**。"
                % (p["book_decided_at"], p["priced_bar"], p["next_rebalance_date"]))
        # r1553: the reader's first paragraph is "rebalance day / wait for the close", and
        # the one number that shapes tonight's decision lived 3,000 lines below. It is a
        # different day's reading (the priced bar), so its date travels with the sentence.
        _pl = p.get("premium_leak") or {}
        _pl_own = _pl.get("own_ruler_summary") or {}
        if _pl.get("status") == "ok" and (_pl_own.get("in_own_top_decile") or []):
            _hot = _pl_own["in_own_top_decile"]
            _own = _pl.get("own_ruler") or {}
            _bits = ["%s %.1f 分位" % (c, (_own.get(c) or {}).get("last_pctile") or 0.0)
                     for c in _hot]
            _st = _pl.get("stress") or {}
            add("")
            add("**还有一件事要知道，和「今天动不动」是两件事：** 按 **%s** 的读数，这张单里可核验的 %d 只票"
                "有 **%d 只**站在**各自历史**的最高一档溢价里（%s，样本 823/1,657/656 个交易日不等）；"
                "把「溢价回到各自平常水平」当压力（不是预测），这批单要给出 **¥%s**（占资金 %.2f%%），"
                "回到零是 ¥%s。数在下面「溢价」一节，这里只是不让你漏读。"
                % (str(_pl.get("session"))[:10], _pl_own.get("n_readable") or 0, len(_hot),
                   "、".join(_bits),
                   format(abs(_st.get("if_premium_reverts_to_own_median_cny") or 0), ",.0f"),
                   abs(_st.get("if_premium_reverts_to_own_median_pct_of_nav") or 0.0),
                   format(abs(_st.get("if_premium_reverts_to_zero_cny") or 0), ",.0f")))
        if act.get("cost_if_retraded_pct_per_year") is not None:
            # r1216: the rate this line is compared against is the book's FULL-window
            # number. It used to be the ticket's 683-bar return, i.e. the very number the
            # table above had just stopped calling a full-window figure.
            _wl_row = (p.get("window_label") or {})
            _wl_full = (((_wl_row.get("table_row") or {}).get("full") or {})
                        .get("cagr_pct") if _wl_row.get("status") == "ok" else None)
            _cmp = ("这本账全窗回测的 %.2f%%/年" % _wl_full) if _wl_full is not None \
                else "这本账回测的收益（全窗口径本期未发表）"
            _tail = ("所以今天要动，但不是每天都跟着重下——纪律是「只在换仓日动」。"
                     if act.get("trade_day_is_today")
                     else "所以不跟着每天重下，不是懒惰，是这条纪律的一部分。")
            add("")
            add("（照这份清单每天重下一遍的代价：单边 %s bp、进出两边、一年按 %d 个交易日、账内占比 %.1f%%，"
                "一年约 **%.1f%% 的资本**——比%s还高。%s）"
                % (p.get("cost_bp_per_side"), TRADING_DAYS_PER_YEAR, (p.get("k_now") or 0.0) * 100,
                   act["cost_if_retraded_pct_per_year"], _cmp, _tail))
    elif mode == "rebalance":
        add("**今天是换仓日。** 先卖掉不在清单里的，再按下面清单买：花 **¥%s**（占总资金 %.1f%%）买 %d 只 ETF，"
            "剩下的 **¥%s**（%.1f%%）放%s。"
            % (format(inv, ",.0f"), (p["k_now"] or 0) * 100, p["n_hold"] or len(p["order"]),
               format(p["cash_amount_cny"], ",.0f"), p["cash_weight"] * 100, p["cash_leg"]))
    elif mode == "open":
        add("**还没建仓的话，按这个下单：** 花 **¥%s**（占总资金 %.1f%%）买 %d 只 ETF，"
            "剩下的 **¥%s**（%.1f%%）放%s。已经在账上的不要照着重下一遍，下一次动手日是 **%s**。"
            % (format(inv, ",.0f"), (p["k_now"] or 0) * 100, p["n_hold"] or len(p["order"]),
               format(p["cash_amount_cny"], ",.0f"), p["cash_weight"] * 100, p["cash_leg"],
               p["next_rebalance_date"]))
    else:
        add("**今天是否要动手：无法判定**（缺 book_decided_at 或 priced_bar，不猜）。下面只有数值，不代表指令。")
    add("")
    for _sb_line in section_bars_block(sb):
        add(_sb_line)
    # r2478: right after the counts, because it is the same question one level down --
    # "one bar ahead" is only reassuring once the reader knows what that bar is worth.
    for _adw_line in ahead_day_weight_block(p.get("ahead_day_weight")):
        add(_adw_line)
    # r1633: right after the per-section counts -- those counts can all be on the same stale
    # bar, and only the ticket knows which bar the market actually expects.
    for _fl_line in feed_lag_block(p):
        add(_fl_line)
    # r1890: the same question one layer down -- the lines above ask whether the panel is
    # old, this one asks whether THIS page was written after the faces it quotes. A face
    # that is a generation behind its own input makes every downstream comparison print a
    # disagreement that is really a missed run; the sentence says which. "Not checked"
    # never prints as "fine" (r98).
    for _io_line in input_order_block(page_stamp):
        add(_io_line)
    # r1673: the fleet itself. Two of three machines had stopped writing their own heartbeat
    # while their lanes ran on this host's legs, and no CEO-facing paper ever said so -- the
    # reader could not tell a whole firm from one machine. Mirrors the published freshness
    # board (one derivation) and says only what that board measured (E254: no death verdict).
    for _fleet_line in fleet_block(p.get("fleet") if "fleet" in p else fleet_state()):
        add(_fleet_line)
    # r1573: before the buy list, not after it -- whether the book may hold new money is a
    # condition on the list, and a reader who stops at the table would never reach it.
    for _adm_line in admission_block(p.get("admission") or {}):
        add(_adm_line)
    # r1814: the admission verdict above is a yes/no on a ruler that misses by 0.87% of
    # its own line. Right after it, because that is the next question a reader asks.
    for _ce_line in capacity_edge_block(p.get("capacity_edge") or {}):
        add(_ce_line)
    # r1816: the block above prices how far the veto is from its line; this one asks whether
    # the same twelve names place at the capitals that line allows. Reads the ticket face.
    for _ct_line in capacity_ticket_block(p.get("capacity_ticket") or {}):
        add(_ct_line)
    # r1317: "shrink the ticket" was the only road the two blocks above offered. Buying
    # more names is the second road, and it is decidable on the same bar.
    for _wf_line in width_fit_block(p.get("width_fit") or {}):
        add(_wf_line)
    # r1319: the block above says six names fit. It says nothing about the bill, so the
    # price of the sixth name is printed here -- two roads to the same line, one unit.
    for _wr_line in width_return_block(p.get("width_return") or {}):
        add(_wr_line)
    # r1873: the two blocks above offer a wider book and its bill. The reader's next question
    # is "is any road we own enough", and until now the four closed axes could only be read
    # one research file at a time.
    for _ca_line in closed_axes_block(p.get("closed_axes") or {}):
        add(_ca_line)
    for _vl_line in vt_ladder_block(p.get("vt_ladder") or {}):
        add(_vl_line)
    # r1614: right after the ladder, because it is a condition on the ladder's answer --
    # a rung that clears on one calendar and fails on three is not a rung to adopt.
    for _vp_line in vt_phases_block(p.get("vt_phases") or {}):
        add(_vp_line)
    # r1658: both the ladder and the calendar answer are "no"; the third road a reader
    # reaches for is de-risking in bad states, and it has been priced and refused.
    for _dk_line in derisk_block(p.get("derisk") or {}):
        add(_dk_line)
    # r1801: the de-risk block ends on "the share moves up when the book shrinks". The same
    # thing happens when the only change is the caliber -- so the two readings sit here, where
    # the reader has just been told the line is hard to clear, not in a footnote.
    for _ygc_line in year_gate_caliber_block(
            p.get("year_gate") if "year_gate" in p else _year_gate_face(),
            page_bar=p.get("priced_bar")):
        add(_ygc_line)
    # r1708: right after the de-risk dead end, because it answers the same question from the
    # other side -- not "hold less", but "hold the same exposure as a future instead".
    for _fs_line in futures_sleeve_block(p.get("futures_sleeve") or {}):
        add(_fs_line)
    # r1709: the sleeve block ends on "not buyable at this size"; the reader's next question is
    # the size at which it would be. Same two faces, one question further out.
    for _fl_line in futures_ladder_block(
            p.get("futures_ladder") or {},
            book_ann=((p.get("futures_sleeve") or {}).get("book") or {}).get("ann_compound_pct")):
        add(_fl_line)
    # r1714: the one contract this account can afford has a second use -- hedging what the
    # book already holds. Priced, and the answer is a unit problem before it is a return one.
    for _fh_line in futures_hedge_block(p.get("futures_hedge") or {}):
        add(_fh_line)
    # r1715: "the hedge protects you in a crash" rests on 52 days. The interval is printed
    # beside it, and the Sharpe interval decides whether any of it is a measurable gain.
    for _ft_line in futures_hedge_tail_block(p.get("futures_hedge_tail") or {}):
        add(_ft_line)
    # r1721: the hedge's obstacle was the lot, so the lot is priced against the account for
    # every instrument -- the ETF legs are the control that shows where the problem lives.
    for _lf_line in lot_floor_block(p.get("lot_floor") or {}):
        add(_lf_line)
    # r1725: the next question is not about this book's instrument but about the machinery
    # underneath it -- which lane is keeping a panel its own roster never named.
    for _ra_line in roster_audit_block(p.get("roster_audit") or {}):
        add(_ra_line)
    # r1572: a condition on the list, like the admission above it -- what fills at the
    # next open is not in the table below, and a reader who stops at the table never
    # learns that the account is about to hold a different exposure.
    for _fill_line in fill_block(p.get("fill") or {}, sheet=p,
                                 page_day=p.get("generated_for_date")):
        add(_fill_line)
    # r1659: the reader who just learned what fills at the next open asks the next question
    # -- should it be done today at all, or is waiting cheaper? Priced since r1481/r1482,
    # never printed here.
    for _dw_line in do_or_wait_block(p.get("do_or_wait") or {},
                                     page_day=p.get("generated_for_date")):
        add(_dw_line)
    # r2468: the reader who just learned whether to act today asks the next question about the
    # fill itself -- in the thin year, does walking one more grid eat the year's margin? r2465 put
    # cost on the year axis, r2462/r2463 on the depth axis; neither reached this page.
    for _cdy_line in cost_depth_year_block(p.get("cost_depth_year") or {},
                                           page_bar=p.get("priced_bar")):
        add(_cdy_line)
    # r1309: the wait-state sentence the reader keeps meeting is the calendar one ("no
    # candidate past its gate"), which invites waiting. The level that sentence cannot
    # answer -- every priced width tops out below the supply floor -- belongs beside it.
    for _sc_line in supply_capacity_block(p.get("supply_capacity") or {}):
        add(_sc_line)
    # r1670: "如果你今天才建仓" is a condition on the reader, not a claim about a bar -- but
    # on the printed page it reads exactly like the five sentences this family just repaired,
    # and it was the only undated line left in the top half. A hypothetical needs no date word.
    add("## 下单清单%s" % ("（要是你现在才建仓）" if mode == "hold" else ""))
    add("")
    add("| 代码 | 类别 | 份（100 股/份） | 参考价 | 金额 |")
    add("|---|---|---|---|---|")
    for o in p["order"]:
        add("| %s | %s | %s | %s | ¥%s |"
            % (o["symbol"], o["class_zh"] or "", format(o["lots"] or 0, ","),
               o["price"], format(o["amount_cny"] or 0, ",.0f")))
    add("| — | **合计** | | | **¥%s** |" % format(p["book_amount_cny"], ",.0f"))
    add("")
    add("剩余现金 ¥%s 买 %s（或等价），不要留活期。" % (format(p["cash_amount_cny"], ",.0f"), p["cash_leg"]))
    add("")
    for _ex_line in executed_block(p.get("executed") or {},
                                   sheet_symbols=[o.get("symbol") for o in (p.get("order") or [])]):
        add(_ex_line)
    for _pf_line in permission_block(p.get("permission") or {}):
        add(_pf_line)
    for _kg_line in k_gap_block(p.get("k_gap") or {}, page_bar=p.get("priced_bar")):
        add(_kg_line)
    for _pl_line in premium_block(p.get("premium_leak") or {}, page_bar=p.get("priced_bar"),
                                  page_day=p.get("generated_for_date"),
                                  page_sheet={"amount_cny": p.get("book_amount_cny"),
                                              "legs": [{"symbol": o.get("symbol"),
                                                        "amount_cny": o.get("amount_cny")}
                                                       for o in (p.get("order") or [])]}):
        add(_pl_line)
    for _pfw_line in premium_forward_block(p.get("premium_forward") or {},
                                           page_bar=p.get("priced_bar"),
                                           page_day=p.get("generated_for_date")):
        add(_pfw_line)
    for _sg_line in sibling_gap_block(p.get("sibling_gap") or {}, page_bar=p.get("priced_bar"),
                                      page_day=p.get("generated_for_date")):
        add(_sg_line)
    for _lc_line in label_census_block(p.get("label_census") or {},
                                       page_bar=p.get("priced_bar"),
                                       page_day=p.get("generated_for_date")):
        add(_lc_line)
    for _al_line in alias_census_block(p.get("alias_census") or {},
                                       page_bar=p.get("priced_bar"),
                                       page_day=p.get("generated_for_date")):
        add(_al_line)
    for _hv_line in harvest_census_block(p.get("harvest_census") or {},
                                         page_bar=p.get("priced_bar"),
                                         page_day=p.get("generated_for_date")):
        add(_hv_line)
    for _st_line in alias_stability_block(p.get("alias_stability") or {},
                                          page_bar=p.get("priced_bar"),
                                          page_day=p.get("generated_for_date")):
        add(_st_line)
    for _fp_line in floor_provenance_block(p.get("floor_provenance") or {},
                                           vt=p.get("vol_target_gate") or {},
                                           page_bar=p.get("priced_bar"),
                                           page_day=p.get("generated_for_date")):
        add(_fp_line)
    bf = p.get("bets") or {}
    if bf.get("status") == "ok" and bf.get("sentence"):
        add("## 这几只票到底有几个赌注")
        add("")
        add("**%s**" % bf["sentence"])
        add("")
        if bf.get("effective_bets") is not None and bf.get("nominal_bets") is not None:
            add("- 数票数 %d 只，数方向 **%.2f** 个（这两个数不一样的原因：相关性）。"
                % (round(float(bf["nominal_bets"])), float(bf["effective_bets"])))
        if bf.get("risk_split") is not None:
            add("- 风险不是按钱分的：按波动与相关拆到每只身上，等效 **%.2f** 个下注。"
                % float(bf["risk_split"]))
        if bf.get("evidence_cutoff"):
            add("- 计价截止 %s（读的是这张单自己的持仓权重，不是另抄一份书）。"
                % bf["evidence_cutoff"])
        add("")
    elif bf:
        add("- 这几只票到底有几个赌注：%s（缺面不读成一个赌注）"
            % (bf.get("note") or bf.get("detail") or "未产出"))
        add("")
    cy = p.get("cash_yield") or {}
    if cy.get("annual_cny") is not None:
        add("## 现金那一半在赚多少")
        add("")
        add("¥%s 放着不是 0 息：按 **%s** 最近收盘年化 **%.2f%%**（%s 的报价）算，一年约 **+¥%s**，"
            "每个交易日约 +¥%s。"
            % (format(p["cash_amount_cny"], ",.0f"), cy["leg"], cy["rate_pct"], cy["rate_date"],
               format(cy["annual_cny"], ",.0f"), format(cy["daily_cny"], ",.0f")))
        if cy.get("rate_20d_pct") is not None:
            add("")
            add("- 近 %d 个交易日这个利率平均 %.2f%%（一天期逆回购在季末/节前会飙高，平时就是个零钱利率），"
                "所以这笔钱是「现金不缩水」，不是收益来源。"
                % (cy["window"], cy["rate_20d_pct"]))
        add("- 不买逆回购、留在活期，这 ¥%s 就是没有的。" % format(cy["annual_cny"], ",.0f"))
        add("")
    for _cm_line in cash_money_block(p.get("cash_money") or {},
                                     page_day=p.get("generated_for_date")):
        add(_cm_line)
    # r1915: the cash block above prices what the money EARNS; the ticket prices what
    # deploying COSTS when the edge is zero. The reader who opens only this page had both
    # halves on two sheets and no subtraction between them.
    _dp = None
    try:
        from scripts import etf_book_order as _dpo
    except Exception:                                          # noqa: BLE001
        try:
            import etf_book_order as _dpo
        except Exception:                                      # noqa: BLE001
            _dpo = None
    if _dpo is not None:
        _dp = _dpo._deploy_price_reading()
    for _ze_line in zero_edge_block(p.get("cash_money") or {},
                                    (_dp or {}).get("zero_edge_yearly_loss_cny"),
                                    (_dp or {}).get("lens_cny"),
                                    p.get("book_amount_cny"), _dp):
        add(_ze_line)
    cl = p.get("cash_ladder") or {}
    rows_l = cl.get("tenors") or []
    if rows_l and cl.get("cash_amount_cny"):
        add("## 现金腿要不要换长一点的期限")
        add("")
        add("逆回购报价是年化，所以「期限越长利率越高」不等于「赚得更多」——一天的腿季末会飙高，"
            "长的腿到期撞周末还会空转。按这些面板自己的日历逐条滚出来：")
        add("")
        add(cash_ladder_header(p.get("generated_for_date"), cl.get("as_of")))
        add("|---|---|---|---|---|---|---|---|")
        for r in rows_l:
            r1 = (r.get("realized") or {}).get("1") or {}
            edge = (r.get("edge_bp") or {}).get("1")
            add("| %s | %d 天 | %.2f%% | %s | %s | %s | %s | %s |"
                % (r["symbol"], r["tenor_days"], r["spot_pct"],
                   ("%.2f%%" % r1["realized_pct"]) if r1 else "—",
                   ("%+.1f bp" % edge) if edge is not None else "基线",
                   r.get("rolls_1y") if r.get("rolls_1y") is not None else "—",
                   r.get("idle_days_1y") if r.get("idle_days_1y") is not None else "—",
                   ("¥%s" % format(r["annual_cny_realized_1y"], ",.0f"))
                   if r.get("annual_cny_realized_1y") is not None else "—"))
        add("")
        rule = cl.get("rule") or {}
        if cl.get("verdict") == "KEEP-1D":
            add("**结论：不换，继续一天期。** 过门的条件是三条一起满足：比一天期一年多赚 %.0f bp 以上、"
                "1 年和 3 年都成立、空转不超过 %.0f%% 的日历日。没有一条腿过门——逐条见下表与下面三行。"
                % (rule.get("min_edge_bp") or 0.0,
                   (rule.get("max_idle_share") or 0.0) * 100.0))
            add("")
            for r in rows_l:
                if r["symbol"] == cl.get("base"):
                    continue
                e = r.get("edge_bp") or {}
                if not e:
                    continue
                add("- %s（%d 天）：1 年 %s -> 3 年 %s -> 5 年 %s，%d 个完整年里赢了 %s 年 —— %s。"
                    % (r["symbol"], r["tenor_days"],
                       "%+.1f bp" % float(e.get("1") or 0.0),
                       "%+.1f bp" % float(e.get("3") or 0.0),
                       "%+.1f bp" % float(e.get("5") or 0.0),
                       int(r.get("years_checked") or 0),
                       r.get("positive_years") if r.get("positive_years") is not None else "—",
                       {"REJECT": "不选", "ADOPT": "选它",
                        "NOT-ASSESSED": "历史不足"}.get(r.get("verdict"), r.get("verdict"))))
            add("- 一句话：差价随窗口拉长而缩水，锁久了换不来确定性，只换来「这笔钱这几天不能动」。")
            _horizon = [r for r in rows_l if int(r.get("tenor_days") or 0) >= 28]
            if _horizon:
                _h = _horizon[0]
                _he = (_h.get("edge_bp") or {}).get("1")
                add("- 这笔钱一个月才换一次仓，所以真正对得上闲置期的是 %s（%d 天，一年只滚 %s 次），"
                    "它实测 %s、空转 %s 天——同样没过门，不是「期限没选对」。"
                    % (_h["symbol"], _h["tenor_days"], _h.get("rolls_1y"),
                       ("%+.1f bp" % float(_he)) if _he is not None else "—",
                       _h.get("idle_days_1y")))
            add("")
            rolls_a = (cl.get("rolls") or {}).get(cl.get("base") or "GC001")
            rolls_b = (cl.get("rolls") or {}).get("GC007")
            if rolls_a and rolls_b:
                add("- 换 7 天期唯一真实的好处不是收益，是按键次数：一年 %d 次 -> %d 次。"
                    "代价是每忘记一天，那天的利息就没了，约 ¥%s。自己判断哪边更容易出错。"
                    % (rolls_a, rolls_b,
                       format(cl.get("forgotten_day_cny") or 0, ",.0f")))
        elif cl.get("verdict") == "ADOPT":
            add("**结论：换 %s。** %s。"
                % (cl.get("pick"), cl.get("reason")))
            add("")
            add("- 门槛 %.0f bp 是写死在代码里的（1 年和 3 年都要过），不是事后挑的。"
                % (rule.get("min_edge_bp") or 0.0))
        else:
            add("**结论：未判定。** %s" % (cl.get("reason") or "面板不足"))
        add("")
        add("- 这些都是「现金不缩水」的量级，不是收益来源；季末/节前的飙高是常态，别把它当稳定收益。")
        add("")
    for _ps_line in positions_block(p.get("positions") or {}, page_bar=p.get("priced_bar")):
        add(_ps_line)
    hs = p.get("cash_handshake") or {}
    if hs:
        add("## 现金现在到底在哪（账实对账）")
        add("")
        st = hs.get("status")
        if st == "UNRECORDED":
            add("**这一页不知道钱在哪。** 上面的建议是「¥%s 全部放 %s」，但账户里实际下了多少，"
                "本仓库看不到——没人登记过。"
                % (format(p["cash_amount_cny"], ",.0f"), p.get("cash_leg")))
            add("")
            add("- 差多少不猜：如果这 ¥%s 还在活期，按 %s 报的 %.2f%%（%s）减去活期 %.2f%%，"
                "一年少赚约 **¥%s**（每个交易日约 ¥%s）。这是「全留活期」这个最坏情形的量级，不是实测。"
                % (format(p["cash_amount_cny"], ",.0f"), p.get("cash_leg"),
                   float(hs.get("repo_rate_pct") or 0.0), hs.get("repo_rate_date") or "—",
                   float(hs.get("demand_rate_pct") or 0.0),
                   format(hs.get("worst_case_annual_cny") or 0, ",.0f"),
                   format(round((hs.get("worst_case_annual_cny") or 0) / TRADING_DAYS_PER_YEAR), ",.0f")))
            add("- 怎么接上：把实际下单结果记一行到 `%s`（`recorded_by` 填你的名字、`asof` 填日期、"
                "`placements` 里每条 `instrument/amount_cny/rate_pct/rate_date`）——下一轮这页就会自动对账。"
                % hs.get("placement_file"))
            add("- %s。" % (hs.get("reason") or ""))
        elif st == "OVER-PLACED":
            add("**登记件与账本对不上。** %s" % (hs.get("reason") or ""))
            add("")
            add("- 已登记在仓 ¥%s vs 账面现金 ¥%s —— 先核哪个数是对的，别在这基础上加仓。"
                % (format(hs.get("placed_cny") or 0, ",.0f"),
                   format(p["cash_amount_cny"], ",.0f")))
        else:
            if st == "IN-PLACE":
                add("**对上了：** 登记的 ¥%s 全部在逆回购里，账面现金 ¥%s 没有缺口。"
                    % (format(hs.get("placed_cny") or 0, ",.0f"),
                       format(p["cash_amount_cny"], ",.0f")))
            elif st == "IDLE":
                add("**全在活期。** 登记件显示现金一分钱都没进逆回购——一年少赚约 **¥%s**。"
                    % format(hs.get("gap_annual_cny") or 0, ",.0f"))
            else:
                add("**只放了一部分：** 已登记在仓 ¥%s，还剩 ¥%s（%.1f%%）没进逆回购，"
                    "一年少赚约 **¥%s**（每个交易日约 ¥%s）。"
                    % (format(hs.get("placed_cny") or 0, ",.0f"),
                       format(hs.get("idle_cny") or 0, ",.0f"),
                       (hs.get("idle_share") or 0.0) * 100.0,
                       format(hs.get("gap_annual_cny") or 0, ",.0f"),
                       format(hs.get("gap_daily_cny") or 0, ",.0f")))
            add("")
            add("- 登记于 %s（%s 天前，登记人 %s）。"
                % (hs.get("asof") or "—",
                   hs.get("age_days") if hs.get("age_days") is not None else "—",
                   hs.get("recorded_by") or "—"))
            if hs.get("stale"):
                add("- **这条登记已经过期**（超过 %d 天），先重新记一次再看缺口。" % PLACEMENT_MAX_AGE_DAYS)
            add("- 缺口按 %s 收盘年化 %.2f%%（%s）减活期 %.2f%% 计；利率是市场价，缺口会随它漂。"
                % (p.get("cash_leg"), float(hs.get("repo_rate_pct") or 0.0),
                   hs.get("repo_rate_date") or "—", float(hs.get("demand_rate_pct") or 0.0)))
        add("")
    add("## 账面与节奏")
    add("")
    add("- 定价用的收盘日：**%s**（数据状态 %s，滞后 %s 个交易日）"
        % (p["priced_bar"], p["feed_status"], p["feed_lag_days"]))
    add("- 这套组合上一次定稿：**%s**" % p["book_decided_at"])
    # r1544: next_decision_bars counts bars from the PRICED bar, so on the rebalance morning it
    # still reads "1 session left" next to a date that is today. Print the date's own reading.
    if str(p.get("next_rebalance_date")) == str(p.get("generated_for_date")):
        add("- 下次换仓：**%s**（就是今天，收盘后出新 bar 再算）" % p["next_rebalance_date"])
    else:
        add("- 下次换仓：**%s**（还有 %s 个交易日）" % (p["next_rebalance_date"], p["next_decision_bars"]))
    # r2667: name the ruler. A weekday estimate is not the official session list, and a
    # reader who is not told will treat it as one. Skipping the (unpublished) 2027
    # holidays can only move the date earlier, never later -- say that too.
    if p.get("next_rebalance_estimated"):
        add("  - 这一天是按周一到周五推的**估算**：`data/exchange_calendar.csv` 只到已公布年份的最后一天，"
            "下一年的交易日还没公布。漏掉的法定假日只会让真日子**更晚**、不会更早，"
            "所以到了那几天请以交易所日历为准。")
    fwd = p["forward"]
    if fwd["nav"]:
        add("- 前向账本：起始 %s 净值 1.0000 -> %s 净值 **%.4f**（%+.2f%%），共 %d 个交易日"
            % (fwd["inception"], fwd["as_of"], fwd["nav"], fwd["since_inception_pct"], fwd["bars"]))
        add("  - 这只是起步，不能当业绩看。")
        # r1720: which book these marks belong to. The receipt section already named the two
        # widths; the marks themselves still read as "this sheet's performance". The widths
        # come off the ledger and the ticket, so the sentence flips by itself the day the
        # ledger records the sheet's own width.
        _bn = fwd.get("book_n_hold")
        _tn = fwd.get("ticket_n_hold")
        if _bn and _tn and _bn != _tn:
            _ov = fwd.get("names_overlap")
            add("  - 这条记录记的是账本的 **%d 名**那本（账面当前持有的那本，bar %s），"
                "不是上面的 **%d 名**可执行单：它的净值与「对篮子」的差都按前者算%s。"
                % (_bn, fwd.get("book_bar") or "—", _tn,
                   "（两边重合 %d 名）" % _ov if _ov is not None
                   else "（名册读不到，重合数说不出）"))
        elif _bn and _tn:
            add("  - 这条记录与上面的可执行单是同一本（都是 %d 名）。" % _bn)
        else:
            add("  - 账本没有写它持的是几名，读不出这条记录与可执行单是不是同一本。")
    else:
        add("- 前向账本：尚未起算")
    vsb = p.get("vs_basket")
    if vsb:
        add("- 同时期对照（**买入并持有 ETF 篮子**，%s）：到 **%s** 篮子净值 %.4f，本账 %.4f，"
            "领先 **%+.2f 个百分点**"
            % (vsb["basis"], vsb["bar"], vsb["basket_nav"], vsb["book_nav"], vsb["excess_pp"]))
        add("  - 篮子=黄金/纳指/沪深300/国债四只等权、与本账同一换仓日与成交口径；"
            "这个差只说明这几天谁更好，不是长期超额，日子还短。")
        _h = vsb.get("horizon") or {}
        _mde = _h.get("min_detectable_edge_pp") or {}
        _yrs = _h.get("years_for_80pct_power") or {}
        _cand = _h.get("candidate_sources") or {}
        if _mde:
            _pairs = []
            for _k, _v in _yrs.items():
                _e = (_cand.get(_k) or {}).get("edge_pp_per_year")
                _pairs.append("%s %.2fpp/年 -> %s 年" % (_k.split(" (")[0], _e or 0.0, _v))
            add("  - 这个差要多大才算数：以本账对篮子的日波动（年化 %s）计，"
                "**12 个月只能分辨 %.1f 个百分点/年以上的差**（6 个月 %.1f、3 年 %.1f）；"
                "本账发表过的超额要 %s 才能被证明——所以这行数字是健康检查，不是判词。"
                % ("8.46%", _mde.get("1y", 0), _mde.get("6m", 0), _mde.get("3y", 0),
                   "；".join(_pairs) or "（未读到研究文件）"))
    add("")
    add("## 该期待什么（回测口径，扣成本后）")
    add("")
    add("| 组合口径 | 全窗年化 | 夏普 | 最大回撤 | 2020-2023 | 2024 起 |")
    add("|---|---|---|---|---|---|")
    for label, row in p["backtest_band"].items():
        def g(seg, k):
            v = (row.get(seg) or {}).get(k)
            return "—" if v is None else ("%.2f%%" % v if k == "cagr_pct" else
                                          ("%.2f%%" % v if k == "maxdd_pct" else "%.2f" % v))
        add("| %s | %s | %s | %s | %s | %s |"
            % (label, g("full", "cagr_pct"), g("full", "sharpe"), g("full", "maxdd_pct"),
               g("is", "cagr_pct"), g("oos", "cagr_pct")))
    add("")
    add("三行是同一套选券信号，区别只在名数和杠杆规则：第一行是你要下的这份账（5 名 + beta 覆盖 + 8bp 成本）；另两行是生产卡片跑的对照口径。同一决策日，票是卡片的子集。")
    add("")
    # r1655: each row now says which day it was measured to; say it where the table is read,
    # because "same table" is not "same bar" (three rulers, two panels).
    _band_rows = list(p["backtest_band"].items())
    _band_bars = sorted({str((r or {}).get("priced_bar")) for _, r in _band_rows
                         if (r or {}).get("priced_bar")})
    _band_no = [lab for lab, r in _band_rows if not (r or {}).get("priced_bar")]
    if len(_band_bars) == 1 and not _band_no:
        add("三行都量到 **%s** 这根 bar 为止（同一块面板的最后一天），与页头同一个世界。"
            % _band_bars[0])
        add("")
    elif _band_bars:
        add("这几行量到：%s%s——行与行之间先看这一句，再决定能不能相减。"
            % ("、".join(_band_bars),
               ("；另有 %d 行没有印日期（%s），它们不参与这句确认"
                % (len(_band_no), "、".join(_band_no[:3])) if _band_no else "")))
        add("")
    _dash_n = sum(1 for _r in p["backtest_band"].values()
                  for _seg in ("full", "is", "oos")
                  if ((_r.get(_seg) or {}).get("cagr_pct")) is None)
    if _dash_n:
        add("\u2014\u2014 = \u8be5\u53e3\u5f84\u8fd9\u4e00\u683c\u6ca1\u6709\u53d1\u5e03\uff08%d \u683c\uff09\uff0c\u4e0d\u4f5c\u6570\uff1b\u6ca1\u6709\u53d1\u5e03\u4e0d\u7b49\u4e8e 0\uff0c\u4e5f\u4e0d\u7b49\u4e8e\u62ff\u522b\u7684\u7a97\u53e3\u9876\u4e0a\u3002"
            % _dash_n)
    # r1207/E324: the table just above is the research engine's reading. Put the timing
    # caveat where the number is read, not in a research file the reader never opens.
    for _lk_line in lookahead_block(p.get("lookahead") or {}):
        add(_lk_line)
    # r1224/E341: the reader is told to size off the declared arm; say whether that
    # gap was tested and what it cost to test it, where he reads the arm.
    for _cr_line in causal_rebuild_block(p.get("causal_rebuild") or {}):
        add(_cr_line)
    # r1226/E26: the rebuild answer is "no", so the reader's next question is whether anything
    # visible at the fill is worth the gap. Answer it where the rebuild answer is read.
    for _gp_line in gap_block(p.get("gap") or {}):
        add(_gp_line)
    # r1228: E25/E26/E27 each answered in their own section, and the three together were
    # never stated -- so the reader was invited to ask a fourth time. Say it where he reads
    # the answers, and say what the statement does NOT cover.
    for _ra_line in research_arc_block(p.get("research_arc") or {}):
        add(_ra_line)
    # r1213: the table's rows are not one ruler -- say which, where the table is read.
    for _br_line in band_ruler_block(p.get("band_ruler") or {}, p.get("backtest_band") or {}):
        add(_br_line)
    # r1216: the table's first row used to print the ticket's own 683-bar return under the
    # 全窗 header. Say, where the row is read, which window each of its two cells holds.
    for _wl_line in window_label_block(p.get("window_label") or {}):
        add(_wl_line)
    # r1211: a single CAGR is one path through one history. The envelope says how much of
    # it is the book and how much is which days you happened to live through -- and it
    # reads its numbers from the envelope's own reader, never from the JSON here.
    for _env_line in envelope_block(p.get("envelope") or {}):
        add(_env_line)
    # r2464: the table above charges one constant; the ladder says how deep the book may walk
    # before that constant stops being conservative. Print it where the cost is read.
    for _gl_line in grid_ladder_block(p.get("grid_ladder") or {}):
        add(_gl_line)
    if p.get("excess_pp") is not None and p.get("same_beta_benchmark") and p.get("ticket_book"):
        b = p["same_beta_benchmark"]
        bk = p["ticket_book"]
        add("")
        add("关键一句：**在同样的风险敞口下（beta 基准年化 %.2f%%、夏普 %.2f），这本账回测年化 %.2f%%、夏普 %.2f，多赚 %.2f 个百分点/年**——超额来自选券，不是来自加杠杆。"
            % (b["cagr"] * 100, b["sharpe"], bk["cagr"] * 100, bk["sharpe"], p["excess_pp"]))
    cr = p.get("carry_regime") or {}
    add("")
    add("## 这张表里的名数，是不是有实测撑腰")
    add("")
    fc = p.get("family_coherence") or {}
    if fc.get("verdict") == "ONE_WORLD":
        add("- **有。** %d 个宽度臂的判词全部算在同一张面板 `%s`（截至 %s）——卡片跑的那个名数是比出来的，"
            "不是配出来的。这张表之所以能对你说「该期待什么」，靠的就是这一句。"
            % (fc.get("arms") or 0, ((fc.get("panels") or [""])[0] or "?"),
               fc.get("evidence_cutoff")))
    elif fc.get("verdict"):
        add("- **没有。** 宽度臂家族已经收回了自己的判词（%s：%s）。所以上表里的名数只是配置，"
            "不是测出来的最优——读数照给，但别把它当「选过」的证据。"
            % (fc["verdict"], fc.get("detail") or "无细节"))
        # r1627: "two different panels" leaves the reader unable to see which one is stale, by
        # how much, and which questions went with it.
        pd = [r for r in (fc.get("panels_detail") or []) if r.get("last")]
        if len(pd) > 1:
            new, old = pd[0], pd[-1]
            add("- 两张面板差在哪：新的一张停在 %s，旧的一张停在 **%s**（少 %d 根 bar），"
                "旧的那张上面坐着 %s——面板不同，这几臂的差值量的是世界差不是规则差，"
                "所以它们整组判不了。要解开这一组，得把这几臂放到新面板上重跑引擎。"
                % (new.get("last"), old.get("last"), old.get("bars_fewer_than_newest") or 0,
                   "、".join(old.get("faces") or [])[:200]))
    else:
        add("- **不知道。** 读不到宽度臂家族的面（%s）。这是「没验」，不是「没问题」——"
            "上表的读数仍然有效，但它选的那个名数没有实测撑着。"
            % (fc.get("detail") or "家族面缺席"))
    # r1644: even a one-world family hands back a width by continuing a line past its last
    # measured arm. The read-back face prices the point that line never saw; quote its answer
    # where the name count is licensed, because "measured" and "extrapolated" are the two
    # things this section is for.
    fx = fc.get("floor_extrapolation")
    if fx is None:
        pass                      # a family face written before r1644 never tested it
    elif fx.get("present") and fx.get("verdict"):
        _fx_nums = ("外推点 k=%s 上，线说 %+.3f 个百分点、这一臂自己的格子说 %+.3f 个百分点"
                    "（差 %.3f，容差 %.3f）"
                    % ("%.2f" % fx["buffer_k"] if fx.get("buffer_k") is not None else "?",
                       fx.get("predicted_pp") or 0.0, fx.get("observed_pp") or 0.0,
                       abs(fx.get("gap_pp") or 0.0), fx.get("tolerance_pp") or 0.0))
        if fx["verdict"] == "REFUTED":
            add("- **再往下问一层：这个名数是外推出来的，而外推线自己的检验点把它否了。**"
                "宽度门槛是从已测的几臂上拟合一条线、再往外延长得到的；%s，所以回收面判 **REFUTED**。"
                "把它读成「外推、且在那么远的地方没有撑腰」，别读成量出来的数。" % _fx_nums)
        else:
            add("- **再往下问一层：这个名数是外推出来的，外推点落在线上。** %s——"
                "仍然是延长出来的，只是它没见过的那一点没有掉出容差。" % _fx_nums)
    else:
        add("- **再往下问一层：没人测过这条外推线。** 宽度门槛是延长出来的，"
            "而盘上没有回收面回答「线在那个点上还成立吗」——这是「没验」，不是「成立」。")
    # r1627: a date with a chain leg next to it reads as "it will catch up by itself". This
    # section's bar is set by eleven engine runs behind the arm faces, and the leg that guards
    # it only re-aggregates them -- so its age is data debt and no chain cycle will fix it.
    pr = fc.get("pricing") or {}
    if pr.get("mode") == "engine" and pr.get("reprices_bar") is False:
        add("- 日期要说清楚：这一节是**引擎跑出来的**（%s 个臂面各 %s 格，另加基线一张），"
            "而链上守它的那条 `%s` 只是把这几张旧面重新汇总一遍、不会重新定价——"
            "所以它停在 **%s**（这一页按 %s 定价）是**数据债**，不是写者债；要往前推得重跑引擎。"
            % (pr.get("faces") or "?", pr.get("cells_per_face") or "?",
               pr.get("refresh_arm") or "?", fc.get("evidence_cutoff") or "?",
               p.get("priced_bar") or "?"))
    elif pr.get("mode") == "engine" and pr.get("reprices_bar"):
        # r1632: the chain grew a paying arm; the sentence that said "nobody will ever move
        # this bar" outlived the defect it described. Read the leg, not the memory of it.
        add("- 日期要说清楚：这一节是**引擎跑出来的**（%s 个臂面各 %s 格，另加基线一张），"
            "而链上那条 `%s` 会**自己判 stale 并按预算重跑引擎**（每次 %s 秒预算，"
            "装不下的臂被点名留给下一轮）——所以这根 bar 会自己往前走，不需要谁记得来重跑。"
            % (pr.get("faces") or "?", pr.get("cells_per_face") or "?",
               pr.get("refresh_arm") or "?",
               "%d" % pr["budget_sec"] if pr.get("budget_sec") else "?"))
    # r1632: the toll/buffer rungs have their own verdicts, withheld for two weeks while the
    # family sat on two panels. Grouped from the published arm rows, never typed in.
    ca = fc.get("cost_axis") or {}
    if ca.get("readable"):
        labels = {"cost0": "单边 0bp", "cost05": "单边 5bp", "cost20": "单边 20bp",
                  "cost40": "单边 40bp"}
        flat, worse, other = [], [], []
        for row in ca.get("arms") or []:
            name = row.get("arm") or ""
            lab = labels.get(name)
            if not lab:
                m = re.match(r"^buffer_k(\d+)(?:_cost(\d+))?$", name)
                if m:
                    lab = "缓冲带 k=0.%s" % m.group(1)
                    if m.group(2):
                        lab += "＋单边 %dbp" % int(m.group(2))
                else:
                    lab = name
            v = (row.get("verdict") or "").upper()
            if v.startswith("NOT"):
                flat.append(lab)
            elif v == "REJECT":
                worse.append(lab)
            else:
                other.append("%s(%s)" % (lab, row.get("verdict")))
        if flat or worse:
            add("- 成本轴现在读得出来（这些臂算在同一张面板上）：**与基线分不开** = %s；"
                "**确实更差** = %s。「分不开」的意思是既没说更好、也没说更差。"
                % ("、".join(flat) or "无", "、".join(worse) or "无"))
        if other:
            add("- 另有这几臂的判词不属于上面两组：%s。" % "、".join(other))
    elif ca:
        add("- 成本轴还读不出来：%s 条臂被判词扣着（%s）——面板不同时，臂与基线的差量的是"
            "世界差，不是规则差。"
            % (len(ca.get("withheld") or []), "、".join(ca.get("withheld") or []) or "未点名"))
    # r1633: a verdict's information is measured against the null, not asserted. The rule that
    # labels these arms returns REJECT on an effect-free panel in 96.5% of trials, so publishing
    # "REJECT" next to nothing reads as a finding. Print the frequency, not only the labels.
    nc = fc.get("null_calibration") or {}
    if nc.get("status") == "ok" and nc.get("reject_share") is not None:
        add("- 这两组标签本身有多灵：拿一张**没有效应**的面板喂同一套判据，%s 次里 **%.1f%% 的输出是 REJECT**、"
            "%.1f%% 是 NOT-SEPARABLE——什么都不做时默认判词就是「确实更差」，所以上面那一列几乎不传递信息，"
            "真正稀有的是「与基线分不开」。"
            % (nc.get("trials") or "?", nc["reject_share"] * 100,
               (nc.get("not_separable_share") or 0) * 100))
        if (nc.get("evidence_cutoff") and nc.get("bar_now")
                and nc["evidence_cutoff"] != nc["bar_now"]):
            add("- 上一次校准跑在 %s 的面板上，成本轴那几张臂面在 %s——两个日子不同，别把频率当今天的。"
                % (nc["evidence_cutoff"], nc["bar_now"]))
    elif nc.get("status") == "absent":
        add("- 这两组标签有多灵，这一页答不了：`results/etf_book_rule_null.json` 不在盘上或读不出频率"
            "（这是「没验」，不是「判据没问题」）。")
    # r1637: a frequency says the label is cheap; it does not say which arm it is cheap about.
    # The arm's own cells do -- count the signs, and flip them exactly to see what noise can do.
    sf = fc.get("signflip") or {}
    if sf.get("status") == "ok" and sf.get("n_reject") is not None:
        _stand = sf.get("standing") or []
        # r1638: r1637 pasted this sentence twice, so one measurement printed as two bullets.
        _over = sf.get("overstated") or []
        _under = sf.get("understated") or []
        if sf.get("n_reject"):
            add("- 上面那 **%d 个 REJECT 里有 %d 个站得住**（%s）——站得住＝它自己 12 个格子"
                "在符号翻转下不会异口同声到这一步（2^12 个世界精确枚举）。"
                % (sf["n_reject"], sf.get("n_reject_standing") or 0,
                   "、".join(_stand) or "无"))
        if _over:
            add("- **判词说重了的**：%s 印着「确实更差」，可它自己的格子并不同向——那是尺子的默认输出，"
                "不是发现。" % "、".join(_over))
        if _under:
            add("- **判词说轻了的**：%s 被判成「与基线分不开」，而它们的格子全部同向——把成本扣掉本来"
                "就该更赚（这是必然为正的对照），尺子却分不开。所以同一把尺子两头都会错，"
                "读数请看 `results/etf_book_arms_signflip.json`，不要只看判词。"
                % "、".join(_under))
        if (sf.get("evidence_cutoff") and sf.get("bar_now")
                and sf["evidence_cutoff"] != sf["bar_now"]):
            add("- 这一次符号翻转跑在 %s 的面板上，臂面在 %s——两个日子不同，别把它当今天的读数。"
                % (sf["evidence_cutoff"], sf["bar_now"]))
    elif sf.get("status") == "absent":
        add("- 这些判词里哪些站得住，这一页答不了：`results/etf_book_arms_signflip.json` 不在盘上"
            "（这是「没验」，不是「都站得住」）。")
    # r1632: a rebuild receipt printed without asking "is this still today's world" reads as
    # current news. The one on disk is from another panel and says nothing about that.
    rc = fc.get("receipt") or {}
    if rc.get("present") and rc.get("stale"):
        add("- 上一次族面重定价的回执付的是世界 `%s`（%s），而今天这张面板是 `%s`——"
            "**回执已陈旧**：它的耗时与判词属于那一次，不属于今天。"
            % (rc.get("world") or "?", rc.get("generated") or "日期未记",
               rc.get("world_now") or "?"))
    elif rc.get("present") and rc.get("stale") is False:
        # r1301: "same world" is a claim about the arms the run covered, never about the
        # family -- `--only=cost` pays the family's own panel and still leaves arms behind.
        # The old sentence also printed "0 条臂" for every run-mode receipt, because only
        # refresh writes a `rebuilt` list; the scope now comes from the receipt itself.
        _covered = ("整族 %s 条臂" % rc.get("group_arms") if rc.get("covers_family")
                    else "组 `%s` 的 %s 条臂（族 %s 条）"
                         % (rc.get("group"), rc.get("group_arms"),
                            (rc.get("family") or {}).get("total")))
        _behind = (rc.get("family") or {}).get("stale_arms") or []
        add("- 上一次族面重定价的回执付的就是这个世界（`%s`，%s，覆盖%s）——它不是旧账；"
            "但它说的「同世界」只管它付过的那些臂%s。"
            % (rc.get("world") or "?", rc.get("generated") or "日期未记", _covered,
               ("，另有 %d 条仍停在别的面板：%s" % (len(_behind), "、".join(_behind)))
               if _behind else ""))
    elif rc.get("present") is False:
        add("- 族面重定价没有回执：谁付过这笔账、付了多少，这里看不到。")
    add("")
    add("> 判词来源：`%s`。" % (fc.get("artifact") or "results/etf_book_phase_atlas_arms.json"))
    add("")
    add("## 这笔钱里有多少是「把现金借出去」挣的")
    add("")
    if not cr.get("available"):
        add("这一节没有数：`results/etf_book_return_regime.json` 不在盘上。跑 "
            "`python scripts/etf_book_return_regime.py run` 才会生成，不在这里现算。")
    else:
        rates = cr.get("cash_rates") or {}
        base = cr.get("base") or cr["rows"][-1]
        below = [r for r in cr["rows"] if r["beta"] < base["beta"]]
        above = [r for r in cr["rows"] if r["beta"] > base["beta"]]
        # r1670: four sentences in this section said 今天 about three different days (the
        # quote's bar, the page's day, the ticket's bar). Each now names its own bar through
        # day_word, so a Saturday page cannot print Friday's rate under the word 今天.
        _pd_cash = p.get("generated_for_date")
        _qw_adj = day_word_adj(_pd_cash, cr.get("quote_date"))
        _qw = day_word(_pd_cash, cr.get("quote_date"))
        _tkw = day_word(_pd_cash, p.get("priced_bar"))
        add("同一套引擎、同一批票、同样的 20 个交易日换仓和 8bp 成本，只把现金腿换成三种情形重算"
            "（历史真实报价 / %s报价固定不变 / 干脆 0 息）。风险和收益档位也一并列出，"
            "因为要不要多加风险是你可以自己选的事：" % _qw_adj)
        add("")
        # r1302: this table header was the one sentence r1670 missed -- it hard-coded 今天的
        # and then printed the quote's own date beside it, so a lagging cash lane produced
        # 「今天的 1.26%（2026-11-13 报价）」 on a 2026-11-17 page. The word now comes from the
        # same day_word every other sentence in this section uses.
        add("| 风险档位 (beta) | 现金占比 | 回测年化（当时真实利率 %.2f%%） | 若一直只有%s %.2f%%（%s 报价） | 若现金 0 息 | 最大回撤 |"
            % (rates.get("observed_mean_pct") or 0.0, _qw_adj,
               rates.get("today_pct") or 0.0,
               cr.get("quote_date") or "日期未记"))
        add("|---|---|---|---|---|---|")
        for r in cr["rows"]:
            add("| %.2f%s | %.0f%% | %.2f%% | %.2f%% | %.2f%% | %s |"
                % (r["beta"], "（本单这一档）" if r is base else "",
                   (r["cash_share"] or 0.0) * 100, r["observed_pct"], r["flat_today_pct"],
                   r["zero_pct"],
                   "—" if r.get("maxdd_pct") is None else "%.2f%%" % r["maxdd_pct"]))
        add("")
        # r1575: "today's quote" is a promise about a date. The face used to print the
        # rate and leave the date to the reader's imagination -- a lagging lane then read
        # as today's money (the same hole r1573 closed in the cash-leg section).
        _lag = cr.get("quote_lag")
        _qd = cr.get("quote_date")
        if _lag is None:
            add("- **这张表不知道自己那句「今天」是哪一根 bar**：面上的报价没带日期，别按今天读。")
        elif _lag > 0:
            add("- **表里那句「今天的报价」是 %s 的，比这张表自己的面板尾 %s 落后 %d 根 bar**——"
                "那不是今天的钱。面板已经往前走、报价还没跟上（采集到位后下一轮会自己变），"
                "拿这一行做决定等于用旧利率算新账。"
                % (_qd, cr.get("evidence_cutoff") or "?", _lag))
        else:
            add("- 报价日期 **%s** 就是这张表面板尾那根 bar（同一根，未落后）。" % _qd)
        add("")
        add("- **你现在这一档（beta %.2f）的 %.2f%% 里，%.2f 个百分点是把闲置现金借出去挣的**"
            "（占头条 %.0f%%）。就算逆回购掉到 %s 的 %.2f%% 不动，这本账还有 **%.2f%%**；"
            "就算现金一分利息都没有，也还有 **%.2f%%**——剩下来的钱来自选券，不是靠利息。"
            % (base["beta"], base["observed_pct"], base["carry_pp"],
               (100.0 * base["carry_pp"] / base["observed_pct"]) if base["observed_pct"] else 0.0,
               _qw, rates.get("today_pct") or 0.0, base["flat_today_pct"], base["zero_pct"]))
        # r1756: the same 11.55% is the zero-cash arm on this page and on the ticket, while the
        # two "with cash" numbers beside it differ (12.59% here, 12.13% on the ticket). Name
        # the shared baseline and price the one slice of the gap that these faces can price.
        for _zl in cash_zero_baseline_md(base.get("zero_pct"), base.get("observed_pct"),
                                         base.get("cash_share"), p.get("idle_cash") or {},
                                         rate_observed_pct=rates.get("observed_mean_pct")):
            add(_zl)
        add("")
        if base.get("pp_per_100bp") is not None and cr.get("flags", {}).get("carry_positive"):
            add("- 利率每掉 100bp，这一档一年大约少 %.2f 个百分点（历史均值 %.2f%% -> %s %.2f%% 只差 %.0fbp，"
                "已经少赚约 %.2fpp）。这是个慢变量，不是每天看的东西。"
                % (base["pp_per_100bp"], rates.get("observed_mean_pct") or 0.0,
                   _qw, rates.get("today_pct") or 0.0,
                   100.0 * ((rates.get("observed_mean_pct") or 0.0) - (rates.get("today_pct") or 0.0)),
                   (base["observed_pct"] - base["flat_today_pct"])))
        if above:
            _hi = ("%.2f 档只剩 %.2fpp、%.2f 档只剩 %.2fpp"
                   % (above[0]["beta"], above[0]["carry_pp"],
                      above[-1]["beta"], above[-1]["carry_pp"])
                   if len(above) >= 2 else
                   "%.2f 档只剩 %.2fpp" % (above[0]["beta"], above[0]["carry_pp"]))
            add("- 档位越高、现金越少，这一项就越无关：%s。"
                "反过来，现金越多利息越要紧：%s 档有 %.0f%% 是现金，利息就撑起它头条的 %.0f%%。"
                "钱基本都投出去的时候，利不利率跟这本账没关系。"
                % (_hi,
                   "/".join("%.2f" % r["beta"] for r in below) or "更低",
                   100.0 * (below[-1].get("cash_share") or 0.0) if below else 0.0,
                   (100.0 * below[-1]["carry_pp"] / below[-1]["observed_pct"])
                   if below and below[-1]["observed_pct"] else 0.0))
        if above and above[0].get("maxdd_pct") is not None and base.get("maxdd_pct") is not None:
            add("- 想要更多钱就得扛更多波动，这个页不替你选：档位从 %.2f 提到 %.2f，"
                "回测年化 %.2f%% -> %.2f%%，代价是最大回撤 %.2f%% -> %.2f%%。"
                "%s 这份单是按 %.2f 档开的。"
                % (base["beta"], above[0]["beta"], base["observed_pct"], above[0]["observed_pct"],
                   base["maxdd_pct"], above[0]["maxdd_pct"], _tkw, base["beta"]))
        idy = cr.get("identity") or {}
        win = cr.get("window") or {}
        add("- 这段窗口是 **%s 起**（%s ~ %s），就是这张票自己在跑的那段，不是全史；"
            "全史口径看上一张表。%s"
            % (win.get("first") or "—", win.get("first") or "—", win.get("last") or "—",
               ("这一行是用你的票同一套引擎重算的（基准档 %.2f%% 与票面逐位对上）。"
                % (float(idy["published_cagr"]) * 100)) if idy.get("matched") else
               "重算结果与票面对不上，这张表不作为依据。"))
        add("")
        add("> 口径来源：`%s`（现金流按「前一根 bar 的报价 x 日历天数 / 365」计息，三种情形用同一约定；"
            "缺口日不计息并计数，不补默认值）。" % cr.get("source"))
    # r1717: the section above prices the cash the book lends out; this one prices the cash
    # it parks at 0%. Same sleeve, two calibers -- and until now only one of them was on the
    # page, so the headline read as if idle money earned nothing.
    for _ic_line in idle_cash_block(p.get("idle_cash") or {}, page_bar=p.get("priced_bar")):
        add(_ic_line)
    # r1721: the cash paragraph above prints the gap between a quote and a net roll. This
    # says whether its "same caliber" band ever fires, and splits that gap into the fee and
    # the rate -- the reader had one number for two causes.
    for _cc_line in cash_caliber_block(p.get("cash_caliber") or {}, page_bar=p.get("priced_bar"),
                                       page_day=p.get("priced_bar")):
        add(_cc_line)
    add("")
    ls = p.get("leg_split") or {}
    add("## 这笔钱是「一天里的哪一段」挣的")
    add("")
    if ls.get("status") != "ok":
        add("这一节没有数：拆解面%s（`%s`）。缺面就写「无法核验」，不拿零或「一致」顶上。"
            % ("未产出" if ls.get("status") == "absent" else "读不出",
               _rel(ls.get("artifact") or LEGS_JSON, ROOT).replace(os.sep, "/")))
        add("")
    else:
        pr_arm = ls["arms"].get("production") or {}
        bk = pr_arm.get("buckets_pp_per_year") or {}
        cw = (ls["arms"].get("control_ew") or {}).get("buckets_pp_per_year") or {}
        nf, npl = pr_arm.get("fill_bars") or 0, pr_arm.get("plain_bars") or 0
        drag = pr_arm.get("fill_bar_drag_pp_per_year") or 0.0
        carry = pr_arm.get("plain_carry_pp_per_year") or 0.0
        gross = (bk.get("overnight") or 0.0) + (bk.get("intraday") or 0.0)
        add("同一套引擎、同一批票、同样的换仓和成本，把上面那个回测年化按「钱是在哪一段挣的」拆成四桶——"
            "四桶按对数记账相加**精确等于**总额（不是大约等于），所以这一节不新增任何假设，"
            "只是把同一个数看仔细：")
        add("")
        add("| 桶 | 含义 | 一年几个百分点 |")
        add("|---|---|---|")
        add("| 安静 bar | %d 根「没有成交」的日子，持仓自己走 | %+.2f |" % (npl, bk.get("plain") or 0.0))
        add("| 隔夜 | 单子还没成交，旧持仓扛过收盘到开盘 | %+.2f |" % (bk.get("overnight") or 0.0))
        add("| 成交 bar 日内 | 新持仓在成交那天的开盘到收盘 | %+.2f |" % (bk.get("intraday") or 0.0))
        add("| 手续费 | 成交那一刻被收掉的 | %+.2f |" % (bk.get("toll") or 0.0))
        add("| **合计** | 与票面回测年化同一个词（对数口径） | **%+.2f** |" % (pr_arm.get("total_log_pp") or 0.0))
        add("")
        add("一句话：**%.2f 个百分点/年是在那 %d 根「什么都没发生」的 bar 上挣的；真正换手的那 %d 根 bar "
            "合计%s %.2f 个百分点**（手续费 + 开盘成交差）。"
            % (carry, npl, nf, "拖累" if drag < 0 else "贡献", abs(drag)))
        add("")
        add("- 这不是「少换手就多赚」的证据。把手续费当成 0，成交那一撮 bar 的毛腿**仍然是 %+.2f 个百分点**"
            "（隔夜 %+.2f + 日内 %+.2f）——问题不只在收费上，也在那一撮 bar 本身的方向上。"
            % (gross, bk.get("overnight") or 0.0, bk.get("intraday") or 0.0))
        if cw:
            add("- 同样这批票「平均买一遍」（等权、同样换仓同样成本）在安静 bar 上只有 **%+.2f**，"
                "这本账是 **%+.2f**——差的 %.2f 个百分点是选券给的，不是换手给的。"
                % (cw.get("plain") or 0.0, bk.get("plain") or 0.0,
                   (bk.get("plain") or 0.0) - (cw.get("plain") or 0.0)))
        add("")
        add("> 拆解面：`%s`（计价截止 %s；执行约定：%s；三臂=这本账 / 裸书 / 等权控制）。"
            % (_rel(ls.get("artifact") or LEGS_JSON, ROOT).replace(os.sep, "/"),
               ls.get("evidence_cutoff") or "—", ls.get("execution") or "—"))
        add("")
    cc = p.get("concentration") or {}
    add("## 这个年化是「谁」赚来的")
    add("")
    if cc.get("status") != "ok":
        add("这一节没有数：浓度面%s（`%s`）。缺面就写「无法核验」，不拿零或「分散」顶上。"
            % ("未产出" if cc.get("status") == "absent" else "读不出",
               _rel(cc.get("artifact") or CONC_JSON, ROOT).replace(os.sep, "/"))
            )
        add("")
    else:
        bl = cc.get("baseline") or {}
        top = cc.get("top") or []
        lk = cc.get("top_k_out") or {}
        veh = cc.get("sleeve") or {}
        add("上面那个回测年化（**%+.2f%%**）是把 %d 只票每天各自的贡献加起来的；"
            "把它拆开看，钱并不是均匀来自每一只："
            % (100 * (bl.get("cagr") or 0.0), cc.get("distinct_names") or 0))
        add("")
        add("| 读法 | 读数 |")
        add("|---|---|")
        add("| 第一名占毛收益 | **%.1f%%**（%s） |"
            % (100 * ((top[0].get("share") if top else 0) or 0),
               (top[0].get("name") if top else "—")))
        add("| 前三名合计 | **%.1f%%** |" % (100 * (cc.get("top3_share") or 0)))
        add("| 拥有正贡献的票 | %d 只（占 1%% 以上的 %d 只，负贡献 %d 只） |"
            % (cc.get("distinct_names") or 0, cc.get("names_above_1pct") or 0,
               cc.get("names_negative") or 0))
        _v = str(cc.get("verdict") or "—")
        # a verdict that carries a pipe would split its own table cell (markdown)
        add("| 集中度 HHI | %.4f（%s） |"
            % (cc.get("hhi") or 0.0, _v.replace("|", " · ")))
        add("")
        if lk.get("delta_cagr_pp") is not None:
            s = lk.get("stats") or {}
            f = s.get("full") or {}
            add("- 删掉前三名重跑：年化 **%+.2fpp**（→ %.2f%%，夏普 %.2f，回撤 %+.1f%%）——"
                "前面的数还是不是这套打法的数，取决于这一行。"
                % (lk["delta_cagr_pp"], 100 * (f.get("cagr") or 0.0),
                   f.get("sharpe") or 0.0, 100 * (f.get("maxdd") or 0.0)))
        if veh.get("delta_cagr_pp") is not None:
            s = veh.get("stats") or {}
            f = s.get("full") or {}
            base_dd = 100 * ((bl.get("maxdd") or 0.0))
            add("- 删掉整条 **%s** 袖（%d 只）重跑：年化 **%+.2fpp**（→ %.2f%%，夏普 %.2f），"
                "回撤从 %.1f%% 变成 **%+.1f%%**——赚钱的那条腿同时是抗回撤的那条腿。"
                % ({"commodity": "商品", "equity": "权益", "bond": "债",
                    "cash": "货币", "convertible": "转债"}.get(veh.get("class"),
                                                              veh.get("class") or "—"),
                   veh.get("symbols_removed") or 0,
                   veh["delta_cagr_pp"], 100 * (f.get("cagr") or 0.0),
                   f.get("sharpe") or 0.0, base_dd, 100 * (f.get("maxdd") or 0.0)))
        add("")
        add("> 浓度面：`%s`（计价截止 %s）。逐票贡献必须与引擎净值逐位相同才出件；"
            "删票是把整只票从票池里拿掉重跑，不是把权重调大调小。"
            % (_rel(cc.get("artifact") or CONC_JSON, ROOT).replace(os.sep, "/"),
               cc.get("evidence_cutoff") or "—"))
        add("")
    sg = p.get("sleeve_gate") or {}
    add("## 要不要给商品袖单独立个风险门")
    add("")
    if sg.get("status") != "ok":
        add("这一节没有数：袖门面%s（`%s`）。缺面就写「无法核验」，"
            "绝不默认读成「不需要门」。"
            % ("未产出" if sg.get("status") == "absent" else "读不出",
               _rel(sg.get("artifact") or SLEEVE_JSON, ROOT).replace(os.sep, "/")))
        add("")
    else:
        rows = sg.get("gates") or []
        crit = sg.get("criteria") or {}
        closest = sg.get("closest") or {}
        decisions = (sg.get("book") or {}).get("decisions") or 0
        add("上一节说了：赚钱的那条腿就是抗回撤的那条腿。那要不要给这条袖单独立个门"
            "（趋势破了就撤、波动太高就撤、回撤太深就撤）？同一套引擎、同一批票、同样的换手与成本，"
            "把三种门各跑一遍，并且每种门都配一个**同样关掉次数的安慰剂**——"
            "因为「固定比例地不持有」本身就会改变风险，只有赢过自己安慰剂的那种才算信号。")
        add("")
        add("| 门 | 关掉袖的决策数 | 占决策网格 | 年化变化 | 回撤变化 | 判词 |")
        add("|---|---|---|---|---|---|")
        for r in rows:
            add("| %s | %s/%d | %.1f%% | %+.2fpp | %+.2fpp | %s |"
                % ({"trend": "趋势（跌破 200 日线）", "vol": "波动（波动率过高）",
                    "drawdown": "回撤（从高点回落过深）"}.get(r.get("name"), r.get("name")),
                   r.get("off_decisions") or 0, decisions,
                   100 * (r.get("off_share") or 0),
                   r.get("delta_cagr_pp") or 0.0, r.get("delta_maxdd_pp") or 0.0,
                   str(r.get("verdict") or "—").replace("|", " · ")))
        add("")
        add("回撤一列是正数=比不加门时的回撤更浅。结论：**%s**"
            % str(sg.get("verdict") or "—").replace("|", " · "))
        add("")
        if closest.get("dd_gain_pp") is not None and (closest.get("dd_gain_pp") or 0) > 0:
            add("- 最接近的一条是 **%s门**：回撤只改善 **%+.2fpp**，没到事先冻结的 **%.1fpp** 门槛，"
                "但它赢了自己的安慰剂 **%+.2fpp**——所以它是「将来拿新数据再测」的候选，"
                "**不是**把门槛降下来让它过（那样就是跑到达标为止，本账不许）。"
                % ({"trend": "趋势", "vol": "波动", "drawdown": "回撤"}.get(closest.get("name")),
                   closest.get("dd_gain_pp") or 0.0, crit.get("min_dd_gain_pp") or 0.0,
                   closest.get("placebo_dd_edge_pp") or 0.0))
        # the rest of the verdict, read off each gate's own classification (never asserted
        # in prose): a gate can fail because it gains nothing, or because it loses to its
        # own untimed placebo -- and the same gate can be both at once
        no_gain = [r for r in rows if r.get("why") == "no_gain_vs_baseline"]
        lost = [r for r in rows if r.get("why") == "no_gain_vs_baseline"
                and not r.get("beats_placebo")]
        if no_gain:
            _zh = {"trend": "趋势", "vol": "波动", "drawdown": "回撤"}
            add("- 有 **%d 条**门（%s）连基线都没超过：按信号把这条袖关掉，回撤并不比一直拿着更浅。"
                % (len(no_gain), "、".join(_zh.get(r.get("name"), r.get("name"))
                                          for r in no_gain)))
        if lost:
            add("- 其中 **%s** 连自己的安慰剂也赢不了（换成同样次数的随机不持有更好）——"
                "它们看起来像「避险」，实际只是**少拿了这条袖**。"
                % "、".join({"trend": "趋势", "vol": "波动", "drawdown": "回撤"}.get(
                    r.get("name"), r.get("name")) for r in lost))
        add("- 也就是说：这条袖的风险已经在**书级**的波动目标里（整本账只降不升杠杆）管住了，"
            "再在袖上加一层门不会更安全，只会更常空仓。")
        add("")
        add("> 袖门面：`%s`（计价截止 %s）。每个臂都对照自己的同剂量安慰剂；"
            "判据（回撤门槛 %.1fpp、年化至少保留 %.0f%%）写在跑之前。"
            % (_rel(sg.get("artifact") or SLEEVE_JSON, ROOT).replace(os.sep, "/"),
               sg.get("evidence_cutoff") or "—",
               crit.get("min_dd_gain_pp") or 0.0, 100 * (crit.get("cagr_keep") or 0.0)))
        add("")
    sp = p.get("sleeve_paths") or {}
    gs = sp.get("gates_summary") or {}
    add("### 那个「拿新网格再测」的候选，测完了")
    add("")
    if sp.get("status") != "ok" or sp.get("stale_vs_sleeve_gate"):
        add("这一节没有数：网格重测面%s（`%s`）。"
            "缺面或落后于上面那张表就写「无法核验」，绝不默认读成「重测过了、没问题」。"
            % ("早于上面的袖门面" if sp.get("status") == "ok"
               else ("未产出" if sp.get("status") == "absent" else "读不出"),
               _rel(sp.get("artifact") or PATHS_JSON, ROOT).replace(os.sep, "/")))
        add("")
    else:
        rows_sp = [r for r in (sp.get("rows") or []) if r.get("placebo_offset") == 0]
        _zh = {"trend": "趋势", "vol": "波动", "drawdown": "回撤"}
        add("- 把决策网格整体往后挪 **0/5/10/15/20 根 bar**，得到 **%d 个网格**；"
            "每个网格再配 **%d 个不同起点的同剂量安慰剂**，共 **%d 条路径**。"
            "同一条门、同一道事先冻结的门槛、同一批票、同样的成本——变的只有「哪天做决定」。"
            % (gs.get("grids") or 0,
               (len(sp.get("rows") or []) // max(gs.get("grids") or 1, 1) or 0),
               gs.get("paths") or 0))
        add("")
        add("| 网格起点 | 关掉袖的决策数 | 回撤改善 | 年化保留 | 判词 |")
        add("|---|---|---|---|---|")
        for r in rows_sp:
            add("| %s | %s/%s | %+.2fpp | %.3f | %s |"
                % (r.get("start") or r.get("phase"),
                   r.get("off_decisions") if r.get("off_decisions") is not None else "无",
                   r.get("decisions") if r.get("decisions") is not None else "无",
                   r.get("dd_gain_pp") or 0.0, r.get("cagr_keep") or 0.0,
                   "过" if r.get("verdict") == "PASS" else "不过"))
        add("")
        add("- 回撤改善在 **%+.2f ~ %+.2fpp** 之间，**%d/%d** 条路径赢了自己的安慰剂，"
            "**%d/%d** 条够到 %.1fpp 的回撤门槛、**%d/%d** 条守住了 %.0f%% 的年化。"
            "三道条件要同时满足，全过的有 **%d 条**。"
            % (gs.get("dd_gain_min_pp") or 0.0, gs.get("dd_gain_max_pp") or 0.0,
               gs.get("beats_placebo") or 0, gs.get("paths") or 0,
               gs.get("clears_bar") or 0, gs.get("paths") or 0,
               (sp.get("criteria") or {}).get("min_dd_gain_pp") or 0.0,
               gs.get("keeps_cagr") or 0, gs.get("paths") or 0,
               100 * ((sp.get("criteria") or {}).get("cagr_keep") or 0.0),
               gs.get("passed") or 0))
        add("")
        add("- 结论：**%s**。这就是那句话的下文——候选真的拿去重测了，"
            "而不是把门槛降到它刚好能过（跑到达标为止是账上禁止的动作）。"
            % str(sp.get("verdict") or "无法核验").replace("|", " · "))
        add("")
        add("> 网格重测面：`%s`（计算截止 %s）。"
            % (_rel(sp.get("artifact") or PATHS_JSON, ROOT).replace(os.sep, "/"),
               sp.get("evidence_cutoff") or "无"))
        add("")
    et = p.get("exposure_timing") or {}
    add("## 仓位不是一直满的：这是本事，还是只是把书变小了")
    add("")
    if et.get("status") != "ok":
        add("这一节没有数：仓位面%s（`%s`）。"
            "缺面、读不出、或身份门没过（生产臂复现不出引擎自己的净值）就写「无法核验」，"
            "绝不默认读成「择时有效」。"
            % ({"absent": "未产出", "no_identity": "未通过身份门"}.get(et.get("status"), "读不出"),
               _rel(et.get("artifact") or EXPOSURE_JSON, ROOT).replace(os.sep, "/")))
        add("")
    else:
        arms_e = et.get("arms") or {}
        v_e = et.get("verdict") or {}
        pl_e = et.get("placebo") or {}
        ex_e = et.get("exposure") or {}
        prod_e = arms_e.get("production") or {}
        full_e = arms_e.get("full") or {}
        const_e = arms_e.get("constant") or {}
        _lab = {"production": "生产（8% 波动率目标，引擎自己的缩放）",
                "full": "满仓（暴露恒 1.0）",
                "constant": "对照（按本书自己的平均暴露 %.0f%%，天天持平）"
                % (100 * (const_e.get("mean_exposure") or 0.0))}
        add("这本书并不是一直满仓：**%.1f%%** 的决策日把仓位缩了下去，平均暴露 **%.1f%%**。"
            "问题不是「缩仓好不好」，而是「缩仓省下来的风险，是不是靠看准了时间换来的」——"
            "如果只是把书按比例变小，那么收益少、波动也小，这篇纸面上看起来一样漂亮，但一分本事都没有。"
            % (100 * (ex_e.get("delevered_decision_share") or 0.0),
               100 * (ex_e.get("mean_engine_scale") or 0.0)))
        add("")
        add("| 臂 | 年化 | 夏普 | 最大回撤 | 平均暴露 |")
        add("|---|---|---|---|---|")
        for k in ("production", "full", "constant"):
            a_e = arms_e.get(k) or {}
            add("| %s | %.2f%% | %.3f | %.2f%% | %.1f%% |"
                % (_lab[k], 100 * (a_e.get("cagr") or 0.0), a_e.get("sharpe") or 0.0,
                   100 * (a_e.get("maxdd") or 0.0),
                   100 * (a_e.get("mean_exposure") or 0.0)))
        add("")
        _st = str(v_e.get("state") or "—")
        _zh_st = {"AVERAGE_EXPOSURE_ONLY": "**AVERAGE_EXPOSURE_ONLY**——缩仓不是本事，是少承担风险",
                  "TIMING_ADDS": "**TIMING_ADDS**——同样的平均仓位下，这条缩仓路径确实跑赢了随机的",
                  "TIMING_SUBTRACTS": "**TIMING_SUBTRACTS**——同样的平均仓位下，这条缩仓路径还不如随机的",
                  "INCOMPLETE": "**INCOMPLETE**——臂不齐，判不了"}.get(_st, _st)
        add("- 生产 **%.2f%%** vs 对照 **%.2f%%**：在同样的平均仓位下，这条缩仓路径值 **%+.2fpp/年**，"
            "落在 %d 条安慰剂路径的 **%+.2f ~ %+.2fpp** 区间里 → 判词 %s。"
            "（安慰剂＝把引擎自己的缩放序列在它自己的决策日之间打乱：暴露分布一模一样，"
            "「哪天缩、哪天放」的信息被清零。）"
            % (100 * (prod_e.get("cagr") or 0.0), 100 * (const_e.get("cagr") or 0.0),
               v_e.get("timing_pp") or 0.0, pl_e.get("n") or 0,
               v_e.get("placebo_p05_pp") or 0.0, v_e.get("placebo_p95_pp") or 0.0, _zh_st))
        add("- 对照 vs 满仓：**%+.2fpp/年**——这才是这条覆盖律真正买到的东西："
            "一本更小的书、更浅的回撤（满仓 %.2f%% → 对照 %.2f%%），少赚的记在收益上。"
            % (v_e.get("de_risking_pp") or 0.0, 100 * (full_e.get("maxdd") or 0.0),
               100 * (const_e.get("maxdd") or 0.0)))
        add("- 读法：要判断「缩仓有没有本事」，唯一诚实的对照是**同一本书、同样的平均仓位**，"
            "而不是和满仓比——和满仓比，任何减仓都会「看起来减少了回撤」。")
        add("")
        add("> 仓位面：`%s`（计价截止 %s，%s bars / %s 决策；身份门与引擎净值误差 %s）。"
            % (_rel(et.get("artifact") or EXPOSURE_JSON, ROOT).replace(os.sep, "/"),
               et.get("evidence_cutoff") or "—", et.get("bars") or "—",
               et.get("decisions") or "—",
               "%.1e" % ((et.get("identity") or {}).get("gap") or 0.0)))
        add("")
    ct = p.get("cost_tape") or {}
    add("## 「每一分钱按 10bp 扣」——这个假设是该收紧，还是本来就更保守")
    add("")
    if ct.get("status") != "ok":
        add("这一节没有数：盘口面%s（`%s`）。"
            "缺面、读不出、或控制臂没能复现卡片自己的年化（那就不是同一本书）就写「无法核验」，"
            "绝不默认读成「卡片是保守的」。"
            % (_NEEDS_VERIFY_STATUS_WORDS.get(ct.get("status"), "读不出"),
               _rel(ct.get("artifact") or COST_JSON, ROOT).replace(os.sep, "/")))
        add("")
    else:
        arms_c = ct.get("arms") or {}
        tp_c = ct.get("tape") or {}
        _lab_c = {"assumed_10bp": "卡片假设（每边 %.0f bp）" % (ct.get("assumed_bp") or 0.0),
                  "measured": "盘口实测（按本书自己的换手加权）",
                  "upper_p75": "悲观臂（每只票都按自己的 75 分位）"}
        add("这本书的每一次买卖都按每边 **%.0f bp** 扣钱——**所有已发布的年化都踩在这个数上**。"
            "如果真实价差是它的三倍，整面结论都该重写，所以这个假设本身就是个被测量的对象："
            "拿每只票自己的日高低价去估有效价差（滚动 20 日中位，**滞后一根 bar**，"
            "决策看不到次日），再按本书自己的换手加权，得到实测单边成本 **%.1f bp**——"
            "是假设的 **%.0f%%**。"
            % (ct.get("assumed_bp") or 0.0, ct.get("measured_bp") or 0.0,
               100 * (ct.get("ratio_vs_assumed") or 0.0)))
        add("")
        add("| 成本口径 | 年化 | 夏普 | 最大回撤 |")
        add("|---|---|---|---|")
        for _k in ("assumed_10bp", "measured", "upper_p75"):
            a_c = arms_c.get(_k) or {}
            add("| %s | %.2f%% | %.3f | %.2f%% |"
                % (_lab_c[_k], 100 * (a_c.get("cagr") or 0.0), a_c.get("sharpe") or 0.0,
                   100 * (a_c.get("maxdd") or 0.0)))
        add("")
        add("- 判词：**%s**——卡片收的比盘口贵，所以纸上那个年化是**偏保守**的；"
            "换成实测成本同一台引擎是 **%.2f%% / 夏普 %.2f**，"
            "就算每只票都按自己历史上最宽的 75 分位算也还有 **%.2f%% / %.2f**。"
            % (" ".join(str(ct.get("verdict") or "—").replace("|", "·").split()),
               100 * ((arms_c.get("measured") or {}).get("cagr") or 0.0),
               (arms_c.get("measured") or {}).get("sharpe") or 0.0,
               100 * ((arms_c.get("upper_p75") or {}).get("cagr") or 0.0),
               (arms_c.get("upper_p75") or {}).get("sharpe") or 0.0))
        add("- **控制臂**：同一台引擎按卡片的 10bp 重跑必须复现卡片自己的年化（%.2f%% vs %.2f%%，"
            "容差 %.1fpp，%s）——所以这是测量，不是断言；若复现不出，这一节整段写「无法核验」。"
            % (100 * ((ct.get("control") or {}).get("engine_cagr") or 0.0),
               100 * ((ct.get("control") or {}).get("published_cagr") or 0.0),
               (ct.get("control") or {}).get("tolerance_pp") or 0.0,
               "通过" if (ct.get("control") or {}).get("passes") else "未通过"))
        add("- 盘口：本书真正交易过的 **%s** 只票有估值，中位相对价差 **%.1f bp**，"
            "最宽的一只 %s 是 **%.1f bp**；%s/%s 个决策日全部可定价。"
            % (tp_c.get("n_traded_names") or "—", tp_c.get("median_name_p50_bp") or 0.0,
               ((tp_c.get("widest_traded") or [{}])[0]).get("symbol") or "—",
               ((tp_c.get("widest_traded") or [{}])[0]).get("p50_bp") or 0.0,
               (ct.get("decisions") or {}).get("priced") or "—",
               ((ct.get("decisions") or {}).get("priced") or 0)
               + ((ct.get("decisions") or {}).get("dropped_low_coverage") or 0)))
        add("- 诚实缺口：这里估的是**半边价差**，冲击成本没计；也就是说这张盘口是成本的地板不是天花板。")
        add("")
        add("> 盘口面：`%s`（计价截止 %s）。"
            % (_rel(ct.get("artifact") or COST_JSON, ROOT).replace(os.sep, "/"),
               ct.get("evidence_cutoff") or "—"))
        add("")
    vw = p.get("vol_window") or {}
    add("## 8% 那条闸用的 60 日窗口——是这本书的一部分，还是恰好量在一条决策日历上？")
    add("")
    if vw.get("status") != "ok":
        add("这一页没有拿到窗口面的可用读数（`%s`，状态 `%s`）：%s。"
            "按默认口径读——窗口被扫过，但扫在**一条**决策日历上，所以「60 日是稳的」在这里无法核验。"
            % (_rel(vw.get("artifact") or VOLWIN_JSON, ROOT).replace(os.sep, "/"),
               vw.get("status") or "unknown", vw.get("detail") or "判决不能从自己的行重算"))
        add("")
    else:
        v = vw.get("verdict") or {}
        rows = vw.get("phase_rows") or []
        st_v = v.get("state")
        best = v.get("best_window")
        picks = sorted({r.get("phase") for r in rows})
        _zh_v = {"ADOPT_WINDOW": "**有窗口赢过在册值**（不是靠一条日历）",
                 "PHASE_DEPENDENT": "**相位决定**（换一条日历结论会变）",
                 "WINDOW_INERT": "**这条轴不承重**（在册值安全）",
                 "REJECT_WINDOW_CHANGE": "**在册值站得住**（没有窗口赢）",
                 "INCOMPLETE": "**读数不完整**，不判"}.get(st_v, "**%s**" % st_v)
        add("这本书每次调仓都按最近 **60 个交易日**的实测波动决定敢用多少钱。这个 60 从没在"
            "**多条日历**上验过：此前那次窗口×目标的扫描，所有格子都跑在同一条 20 日调仓日"
            "网格上——就是「一个相位上的冠军」那个老毛病（E321）。这一节把它放到 %d 条相位上重跑。"
            % len(picks))
        add("")
        add("- 判决：%s。在册 60 日 vs 最好窗口 **%s 日**：后者在 **%d/%d** 条相位上把这 +%.2f 夏普"
            "的门槛真赢下来，样本外不差于在册的有 **%d/%d** 条。"
            % (_zh_v, best if best is not None else "—",
               v.get("best_phases_earned") or 0, v.get("phases_tested") or 0,
               (vw.get("criteria") or {}).get("sharpe_gain") or 0.0,
               v.get("best_phases_oos_not_worse") or 0, v.get("phases_tested") or 0))
        pv_v = vw.get("paired") or {}
        pr_v = pv_v.get("rows") or []
        pst_v = (pv_v.get("verdict") or {}).get("state")
        if pr_v:
            add("- 配对裁决（把两本书在同一相位上的收益差自己做块自助，1,000 次，块长=一个调仓周期）："
                "**%s**。逐相位：%s。"
                % (pst_v or "—",
                   "；".join("%s → %+.2fpp [%+.2f, %+.2f]" %
                            ((r.get("phase") if isinstance(r.get("phase"), str)
                              else "相位%s" % r.get("phase")),
                             r.get("mean_pp") or 0.0,
                             (r.get("ci_p05_p95_pp") or [0, 0])[0],
                             (r.get("ci_p05_p95_pp") or [0, 0])[1])
                            for r in pr_v if r.get("status") == "ok")))
            add("")
        _of_v = vw.get("older_face") or {}
        if _of_v.get("status") == "ok":
            add("- 同一根轴上还有一张早先的面（读它、不重算）：窗口 %s 日 vs %s 日对照，"
                "中位 **%+.2fpp**、中位夏普 %+.2f、%d/%d 相位向上，它自己的噪声底 **%.2fpp**"
                "（=对照自己在相位之间的跨度）→ 判它 **within noise**。两张面方向一致、"
                "只有「尺子」不同：那张把配对效应比给了跨组跨度，这张把配对效应比给了配对的带。"
                % (_of_v.get("w_test"), _of_v.get("control_window"),
                   _of_v.get("median_delta_pp") or 0.0, _of_v.get("median_delta_sharpe") or 0.0,
                   int(round(100 * (_of_v.get("share_up") or 0.0))), 4,
                   _of_v.get("noise_pp") or 0.0))
            add("")
        if st_v == "ADOPT_WINDOW":
            add("- 也就是说：**出货的 60 日不是任何一条日历上的最优**，而且梯度朝更短的窗口单调"
                "（越短越稳）。但最好的那一格正好落在网格边缘，所以本页**只把选择定价，不改出货配置**——"
                "往外推是下一张冻结面的活，不是这一格能替它答的。")
        elif st_v == "WINDOW_INERT":
            add("- 也就是说：窗口换一换，风险调整后的差别在噪声带里——这条轴不承重，在册的 60 日"
                "放心用，别把它当精心调过的参数。")
        elif st_v == "REJECT_WINDOW_CHANGE":
            add("- 也就是说：没有哪条窗口能真赢下在册的 60 日——这个数站得住，不用动。")
        elif st_v == "PHASE_DEPENDENT":
            add("- 也就是说：换个调仓起点，答案会变——所以在册值**既不该被夸成最优，也不该被换掉**，"
                "这属于相位噪声，不是可交易的改进。")
        add("")
        add("| 相位（调仓起点） | 在册 60 日夏普 | 最好窗口 %s 日夏普 | 差 |"
            % (best if best is not None else "—"))
        add("|---|---|---|---|")
        _by = {(r.get("phase"), r.get("window")): r for r in rows}
        for _i in picks:
            _a = _by.get((_i, 60)) or {}
            _b = _by.get((_i, best)) or {}
            _sa, _sb = _a.get("sharpe"), _b.get("sharpe")
            add("| %s | %s | %s | %s |"
                % ((_a.get("phase_start") or _i),
                   "—" if _sa is None else "%.3f" % _sa,
                   "—" if _sb is None else "%.3f" % _sb,
                   "—" if (_sa is None or _sb is None) else "%+.3f" % (_sb - _sa)))
        add("")
        add("- 别忘了这一面同时说明的代价：更短的估计反应更快，也**多拿**了这本书"
            "（平均仓位与交付波动都往上走）——所以夏普那一列才是「不只是多冒风险」的部分。")
        add("")
        add("> 窗口面：`%s` ｜ 定价截止 %s ｜ %s 条相位 × %s 个窗口 ｜ 在册窗口在出货跨度上"
            "复现生产卡 = **%s**"
            % (_rel(vw.get("artifact") or VOLWIN_JSON, ROOT).replace(os.sep, "/"),
               vw.get("evidence_cutoff") or "—",
               v.get("phases_tested") or "—",
               len({r.get("window") for r in rows}) or "—",
               "PASS" if vw.get("identity_all_pass") else "FAIL"))
        add("")
    L.extend(vol_window_edge_block(p.get("vol_window_edge") or {}))
    add("## 换成年内能赚多少钱（按本单资金 ¥%s）" % format(p["money_cny"]["capital_cny"], ",.0f"))
    add("")
    add("同一批数字再换一把尺子，只做单位换算，不叠加任何新假设：")
    add("")
    add("| 项目 | 一年多少钱 | 怎么来的 |")
    add("|---|---|---|")
    mc = p["money_cny"]

    def y(v):
        return "—" if v is None else ("%s¥%s" % ("+" if v > 0 else "-", format(abs(v), ",.0f")))

    add("| 这本账回测期望 | %s | 年化 %s%% × 资金 |"
        % (y(mc["expected_annual_cny"]), "%.2f" % (p["ticket_book"]["cagr"] * 100) if p.get("ticket_book") else "—"))
    add("| 同风险基准（beta 覆盖） | %s | 基准年化 %s%% × 资金 |"
        % (y(mc["benchmark_annual_cny"]),
           "%.2f" % (p["same_beta_benchmark"]["cagr"] * 100) if p.get("same_beta_benchmark") else "—"))
    add("| **超额部分** | **%s** | 多赚 %.2f 个百分点 × 资金 |"
        % (y(mc["excess_annual_cny"]), p["excess_pp"] or 0.0))
    add("| 一次最坏回撤要亏 | %s | 最大回撤 %s%% × 资金 |"
        % (y(mc["worst_drawdown_cny"]),
           "%.2f" % (p["ticket_book"]["maxdd"] * 100) if p.get("ticket_book") else "—"))
    add("")
    add("读法：一年赚多少是回测期望，不是承诺；最坏回撤那一行才是你要能扛住的数。")
    add("")
    st = p.get("stress") or {}
    worst = st.get("worst") or {}
    if worst.get("1d") or worst.get("5d") or worst.get("20d"):
        add("## 最坏的日子长什么样（同一批票，整段历史）")
        add("")
        add("把今天这 %d 只票的权重重放回 %s~%s 的整段面板（现金 0 息），看最坏的连续几个交易日："
            % (len(p["order"]), st.get("first"), st.get("last")))
        add("")
        add("| 窗口 | 最差涨跌 | 折成钱 | 结束于 |")
        add("|---|---|---|---|")
        for n in STRESS_WINDOWS:
            row = worst.get("%dd" % n)
            if not row:
                add("| %d 个交易日 | — | — | — |" % n)
                continue
            add("| %d 个交易日 | %+.2f%% | %s | %s |"
                % (n, row["pct"], "—" if row.get("cny") is None else
                   ("%s¥%s" % ("+" if row["cny"] > 0 else "-", format(abs(row["cny"]), ",.0f"))),
                   row.get("end_date") or "—"))
        add("")
        add("读法：这是「同一批票、同样权重、最倒霉的一段」值多少钱，不是预测，也不是这本账实际走过的路"
            "（实际路径的回撤见上一张表的最大回撤列）。")
        add("")
        cont = st.get("contamination") or {}
        if cont.get("sentence"):
            add("**这张表最差的一天，是行情还是报价？** " + cont["sentence"])
            add("")
            raw_c, clean_c = cont.get("raw_worst") or {}, cont.get("clean_worst") or {}
            if clean_c.get("1d"):
                add("| 同一批票、同一权重 | 最差 1 日 | 最差 5 日 | 最差 20 日 |")
                add("|---|---|---|---|")
                for label, block in (("现在的面板", raw_c), ("把翻转压平后", clean_c)):
                    cells = []
                    for n in STRESS_WINDOWS:
                        r = block.get("%dd" % n)
                        cells.append("—" if not r else "%+.2f%%（%s）" % (r["pct"], r.get("end_date")))
                    add("| %s | %s |" % (label, " | ".join(cells)))
                add("")
    # r1231: the reader now knows how much and how deep; it never knew how long. Print the
    # wait where he reads the worst case, and print the sample boundary with it -- a
    # 3-year "no losses" is this sample's property, not a promise.
    for _uw_line in underwater_block(p.get("underwater") or {}):
        add(_uw_line)
    # r1233: the reader must know the window those numbers were grown in before deciding
    # what "8%/yr" means for him.
    for _sw_line in sample_window_block(p.get("sample_window") or {}):
        add(_sw_line)
    # r1235: was this book runnable in 2020, or does its return depend on funds
    # that were listed after the window opened?
    for _ul_line in universe_lock_block(p.get("universe_lock") or {},
                                        page_day=p.get("generated_for_date")):
        add(_ul_line)
    # r1247: the universe is picked by one number (a liquidity cut). Say where that number
    # came from, and say that what sits on it is the book's capacity, not its return.
    for _eg_line in entry_gate_block(p.get("entry_gate") or {}, seats=p.get("n_hold"),
                                     nav_cny=p.get("capital_cny"),
                                     book_weight=p.get("k_now"),
                                     capacity=(p["capacity"] if "capacity" in p
                                               else _year_gate_face())):
        add(_eg_line)
    # r1251: the panel is a bar behind for a few hours every evening. Say what the book is
    # worth today, and say it only when the quote's own rows still reproduce it.
    for _lq_line in live_quote_block(p.get("live_quote") or {},
                                     page_day=p.get("generated_for_date"),
                                     ticket_bar=p.get("priced_bar")):
        add(_lq_line)
    # r1238: the gate is on the way in only -- can the desk get out of what it holds?
    for _sf_line in sellability_block(p.get("sellability") or {}):
        add(_sf_line)
    # r1239: 8bp per side is an assumption with a cash floor at the bottom end.
    for _cf_line in capital_block(p.get("capital") or {},
                                  page_day=p.get("generated_for_date")):
        add(_cf_line)
    add("## 必须记住的四条")
    add("")
    for c in p["caveats"]:
        add("- " + c)
    add("")
    add("## 这三张纸是不是同一天算出来的")
    add("")
    _pf = p.get("priced_faces") or {}
    _fm = _pf.get("faces") or {}
    _shown = "卡片 %s / 票据 %s / 本页 %s" % (
        _fm.get("card") or "没写", _fm.get("ticket") or "没写", _fm.get("page") or "没写")
    if _pf.get("verdict") == "SAME_DAY":
        add("**同一天。** %s —— 你手上的单子、卡片和这一页，用的是同一个收盘价。" % _shown)
    elif _pf.get("verdict") == "DIFFERENT_DAYS":
        add("**不是同一天。** %s —— 落后的那张纸，报的是上一个收盘的价；先别按它下单。"
            % _shown)
    else:
        add("**无法判断。** %s —— 有一张纸没写自己的定价日，所以这里既不能说「一致」，"
            "也不能说「不一致」。" % _shown)
    # r2439: the ticket stores the card's day as it stood when the ticket was issued. When the
    # card has re-run a bar since, that snapshot now disagrees with the live faces above, and
    # printing only one of the two would hide a real event (the card moved after pricing).
    # The face hands this over as prose so the section still carries exactly one day.
    _as_issued = (p.get("agreement") or {}).get("as_issued_note")
    if _as_issued:
        add(str(_as_issued))
    # r1540: the page's own day and the page's data cut are two different quantities, and
    # both are on this sheet. Until now only the first was printed, so a reader had no way
    # to see that the suite's stale-page check was comparing the page with itself.
    _pp_day = str(p.get("priced_bar") or "")
    _pp_cut = str(p.get("evidence_cutoff") or "")
    # r1662: "today" only exists when this sheet's own day IS that day. Every weekend and
    # holiday the page is titled for today while every number sits on the last bar, and the
    # old wording still asserted the coincidence about "今天" -- a day the reader is not having.
    _pp_gen = str(p.get("generated_for_date") or "")
    if _pp_day and _pp_cut:
        if _pp_day == _pp_cut:
            if _pp_gen and _pp_gen != _pp_day:
                add("本页是 **%s** 的页面，但价格和数据都停在 **%s** —— 这两个日子彼此是同一天，"
                    "却都不是今天；它们也不是同一个量，读别处的页面时要分开看。"
                    % (_pp_gen, _pp_day))
            else:
                add("本页自己那一格写的是「定价 %s」，整页数字的数据截止日也是 %s —— 今天这两个"
                    "碰巧是同一天；它们不是同一个量，读别处的页面时要分开看。"
                    % (_pp_day, _pp_cut))
        else:
            add("**本页定价 %s，但整页数字算到 %s** —— 价格按前者、数字按后者，不是同一个量；"
                "照这张纸下单前先把两个日子对一眼。" % (_pp_day, _pp_cut))
    # r1541: those two days are copied out of the ticket while this page is built, so on
    # their own they compare one document with itself. Walk the link the page publishes and
    # read the days off the file a reader is about to open.
    for _td_line in ticket_days_block(p.get("ticket_days") or {}):
        add(_td_line)
    # r1542: the card is the third paper; it was only ever asked for its pricing day, so a
    # card whose data cut drifted from its prices still rode along on the SAME_DAY boolean.
    for _cd_line in card_days_block(p.get("card_days") or {}):
        add(_cd_line)
    add("")
    _auth = p.get("authority") or {}
    if _auth.get("took_over"):
        # r1673: this sentence used to conclude "its pages are stopped, not merely old" from
        # one witness -- the owner's heartbeat file. A file that stopped being written and a
        # machine that died are different events, and this page only measured the first
        # (E254). It now says what it read and leaves the death verdict where it belongs.
        add("**这一页是 %s 代笔的。** %s 自己的心跳已经超过 %.0f 小时没有更新（门 %.0f 小时；"
            "具体几小时见上面「机队实况」，那是机队面自己那一刻的读数）——代笔只写这一页，"
            "不碰它盘上的任何面。心跳停了不等于机器死了：这一句说的是「它的心跳没更新」，"
            "不是「那台机没了」。"
            % (_auth.get("writer"), _auth.get("owner"),
               float(_auth.get("gate_h") or TAKEOVER_SILENCE_H),
               float(_auth.get("gate_h") or TAKEOVER_SILENCE_H)))
        add("")
    add("---")
    _agd = p.get("agreement") or {}
    add("*生成脚本 scripts/etf_book_ceo_page.py｜证据截止 %s｜卡片与单子同一决策日=%s"
        "（卡片定价日 %s、单子定价日 %s），三张纸同一定价日=%s（%s）*"
        % (p["evidence_cutoff"], p["agreement"]["same_decision_bar"],
           _agd.get("card_priced_bar") or "?", _agd.get("ticket_priced_bar") or "?",
           _pf.get("verdict") or "UNKNOWN", _shown))
    return "\n".join(L) + "\n"


def guest_page_writer(today, mid=None):
    """Today's page exists but was written by ANOTHER host under a take-over.

    r1327: a take-over is a loan of the pen, not a change of writer.  While the owner's
    heartbeat was silent the guest wrote today's page off its OWN panel (its GC001 tail
    was 11-13 while the owner's was 11-17), so the page printed one spot rate beside a
    ticket priced on another.  When the owner is writing again the owner must take the
    pen back on the same day, otherwise "no new bar" freezes the guest's world in place
    for the rest of the session and every downstream reader sees two "today" rates.
    Returns the guest's name (a truthy string) when the page must be rewritten here.
    """
    p = os.path.join(OUT_DIR, "LIVE-BOOK-%s.json" % today.replace("-", ""))
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return None
    w = (d.get("authority") or {}).get("writer")
    if w and mid and w != mid:
        return w
    return None


def _pointer_page_day(out_dir=OUT_DIR):
    """Date token of the page the reader opens (docs/live_book/latest.json -> json).

    r2899: `rebuild` assumed the pricing-day page is always the reader's page (r1895).
    When `run` had to create TODAY's page because the pricing-day page never existed
    (the 12-25 bar landed after 12-25), that assumption sent the rebuild to a different
    file: the page the pointer names stayed older than the faces it quotes and the probe
    called STALE forever (r2522 family -- a repair that writes somewhere else).
    """
    try:
        with open(os.path.join(out_dir, "latest.json"), encoding="utf-8") as fh:
            j = json.load(fh) or {}
        name = os.path.basename(str(j.get("json") or ""))
        if name.startswith("LIVE-BOOK-") and name.endswith(".json"):
            tok = name[len("LIVE-BOOK-"):-len(".json")]
            if len(tok) == 8 and tok.isdigit():
                return "%s-%s-%s" % (tok[:4], tok[4:6], tok[6:])
    except Exception:
        pass
    return None


def run(rebuild=False):
    mid = machine_id()
    if not writer_allowed(mid):
        print("etf_book_ceo_page: host=%s is not the writer (host=%s) -- honest no-op, nothing written"
              % (mid, HOST))
        return 0
    page, today = build(with_stress=True)
    # r1308: the page is ONE day's ledger, and that day is the PRICING day.
    # Rebuilt at 00:5x on a calendar day whose bar does not exist yet, it moved
    # the page's own day to 11-18 while every close in it was 11-17, so each
    # "today" named a session the reader was not standing in -- caught by the
    # live_book_day_words leg as DAY_WORD_ON_ANOTHER_DAY. A run with no new bar
    # is a no-op when that pricing day's page already exists.
    _asof = str(page.get("evidence_cutoff") or today)[:10]
    _prior = os.path.join(OUT_DIR, "LIVE-BOOK-%s.md" % _asof.replace("-", ""))
    # r1314: the no-op guards against INVENTING a new reader-day page when no bar moved.
    # It must not also forbid regenerating the page that already exists for today -- this
    # window had to add a heading date and could not, because the pricing-day page was
    # there. Same-day regeneration is idempotent (no date moves, nothing is renamed).
    _today_page = os.path.join(OUT_DIR, "LIVE-BOOK-%s.md" % today.replace("-", ""))
    if _asof != today and os.path.exists(_prior) and not os.path.exists(_today_page):
        _guest = guest_page_writer(today, mid)
        if not _guest:
            if not rebuild:
                print("etf_book_ceo_page: no new bar -- today is %s, the pricing day is %s and that page "
                      "already exists; nothing written (a page named for a day its own closes did not "
                      "price would call yesterday today)" % (today, _asof))
                return 0
            # r1895: a render-quiet day still has work when the page was written by an older
            # generator -- `rebuild` rewrites THE PRICING DAY'S OWN page in place, so no
            # reader-day is invented and no date moves. The pointer below is left alone.
            print("etf_book_ceo_page: no new bar; rebuilding the pricing-day page %s in place "
                  "(only the render changes, the page keeps its own day)" % _asof)
        print("etf_book_ceo_page: today's page was written by %s under take-over; %s is writing "
              "again and takes the pen back (the guest's panel tail would otherwise stand beside "
              "this host's ticket for the rest of the session)" % (_guest, mid))
    auth = takeover_authority(mid) or {"writer": mid, "owner": HOST, "took_over": False}
    auth = dict(auth, no_bar_reason=PAGE_NO_BAR_REASONS["authority"])
    page["authority"] = auth
    # published with the page so the reader can re-check it without re-deriving anything
    page["fleet"] = dict(fleet_state() or {}, no_bar_reason=PAGE_NO_BAR_REASONS["fleet"])
    if auth.get("took_over"):
        print("etf_book_ceo_page: WRITING AS %s -- %s" % (mid, auth["why"]))
    os.makedirs(OUT_DIR, exist_ok=True)
    # r1895: a rebuild writes the pricing day's own files; a normal run writes today's.
    # r2899: unless the reader's pointer names a different existing page (today's page
    # made by `run` when the pricing-day page never existed) -- rebuild THAT in place.
    if rebuild:
        _out_day = _pointer_page_day() or _asof
    else:
        _out_day = today
    md_path = os.path.join(OUT_DIR, "LIVE-BOOK-%s.md" % _out_day.replace("-", ""))
    js_path = os.path.join(OUT_DIR, "LIVE-BOOK-%s.json" % _out_day.replace("-", ""))
    with open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(page, sb=section_bars_face(page), page_stamp=_page_stamp()))
    with open(js_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(page, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    # stable pointer for consumers that should not care about the date
    if not rebuild:
        ptr = os.path.join(OUT_DIR, "latest.json")
        with open(ptr, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"generated_for_date": today,
                       "page": _rel(md_path, ROOT).replace("\\", "/"),
                       "json": _rel(js_path, ROOT).replace("\\", "/")},
                      fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    print("LIVE-BOOK written: %s (order %d names, book %.0f, cash %.0f, next rebalance %s)"
          % (_rel(md_path, ROOT), len(page["order"]), page["book_amount_cny"],
             page["cash_amount_cny"], page["next_rebalance_date"]))
    # r1567: `live_book_section_bars` is a measurement OF this page, so whoever rewrites the
    # page owns it. The chain checks that face before it refreshes it, so a page published
    # here after the chain's own pass used to leave one guaranteed false red behind (2026-11-12
    # 02:57 page vs 22:22 face: the smoke leg read "the published section bars do not
    # re-derive" with nothing wrong). Refresh it in the same breath; a failure is printed,
    # never swallowed, and does not take the page down with it.
    try:
        _section_bars_module().run()
    except Exception as e:                          # pragma: no cover - reported, not hidden
        print("section-bars face NOT refreshed: %r" % (e,))
    return 0


# --------------------------------------------------------------- reader probe (r1661)
# Every reader below puts a number on this page, and every one of them parses a published
# artifact. Until r1661 not one of those parse layers had a selftest leg: the *blocks* were
# fed hand-built dicts, so a reader could stop matching its artifact (renamed key, changed
# unit, a silent `None`) and every leg stayed green while the page printed "?" or a number
# from a previous generation -- exactly the shape r1660 found in the band-ruler block.
# This probe runs each reader against the artifact it actually ships with.
_REAL_FILE_READERS = (
    ("concentration", concentration_face),
    ("sleeve_gate", sleeve_gate_face),
    ("sleeve_paths", sleeve_paths_face),
    ("exposure_timing", exposure_timing_face),
    ("vol_window", vol_window_face),
    ("vol_window_edge", vol_window_edge_face),
    ("window_label", window_label_face),
    ("band_ruler", band_ruler_face),
    ("grid_ladder", grid_ladder_face),
    ("premium", premium_face),
    ("premium_forward", premium_forward_face),
    ("floor_provenance", floor_provenance_face),
    ("vol_target", vol_target_face),
    ("positions", positions_face),
    ("causal_rebuild", causal_rebuild_face),
    ("lookahead", lookahead_face),
    ("envelope", envelope_face),
    ("cost_tape", cost_tape_face),
    ("derisk", derisk_face),
    ("supply_capacity", supply_capacity_face),
    ("cost_depth_year", cost_depth_year_face),
)
# r2119: the words the page already prints when a face cannot be trusted. A reader that
# returns one of these IS renderable -- the page has a sentence for it -- so the probe
# vocabulary is built from this table instead of from a hand-kept tuple. The two lists had
# drifted: the cost-tape reader started answering `no_control` (its control arm failed to
# reproduce the card's own CAGR, which the page prints as 未通过控制臂) while the probe
# called that an unrenderable status, so a face the page could read counted as dead.
_NEEDS_VERIFY_STATUS_WORDS = {"absent": "未产出", "no_control": "未通过控制臂"}
_READER_STATUS = ("ok", "unreadable", "drifted") + tuple(_NEEDS_VERIFY_STATUS_WORDS)


def reader_probe():
    """Run every published-artifact reader once against its own file.

    Returns (survivors, noisy, raised):
      survivors -- readers that returned a dict with a status this page understands
      noisy     -- readers that wrote to stdout (the page's stdout is its one-line summary,
                   and the smoke leg quotes that line as the leg's detail)
      raised    -- readers that threw, or returned a shape this page cannot render

    Readers are expected to be fallible: an unreadable artifact must produce an explicit
    status, never an exception and never a silent `ok`.
    """
    survivors, noisy, raised = [], [], []
    for name, fn in _REAL_FILE_READERS:
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                r = fn()
        except Exception as exc:                                # noqa: BLE001
            raised.append((name, "%s: %s" % (type(exc).__name__, str(exc)[:100])))
            continue
        if not isinstance(r, dict):
            raised.append((name, "returned %s, not a dict" % type(r).__name__))
            continue
        if r.get("status") not in _READER_STATUS:
            raised.append((name, "status=%r is not in the page's vocabulary" % (r.get("status"),)))
            continue
        survivors.append((name, r.get("status")))
        if buf.getvalue().strip():
            noisy.append((name, buf.getvalue().strip().splitlines()[0][:90]))
    return survivors, noisy, raised


def selftest():
    ok = 0
    total = 0

    def _p(s):
        # The page quotes money as "¥..." and a GBK console cannot encode U+00A5;
        # a leg that prints a yuan figure must not fail the suite for that reason.
        try:
            print(s)
        except UnicodeEncodeError:
            print(s.encode("ascii", "backslashreplace").decode("ascii"))

    def chk(name, cond, detail=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
            _p("[%d/%d] PASS %s%s" % (ok, total, name, (" | " + detail) if detail else ""))
        else:
            _p("[%d/%d] FAIL %s%s" % (ok, total, name, (" | " + detail) if detail else ""))
        return cond

    # 1. next-rebalance arithmetic on a hand fixture: the 3rd trading day after Fri
    cal = ["2026-10-23", "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29"]
    chk("L1 calendar: 3rd trading day after 2026-10-23", trading_days_after(cal, "2026-10-23", 3) == "2026-10-28",
        trading_days_after(cal, "2026-10-23", 3))
    chk("L2 calendar: anchor itself never counts", trading_days_after(cal, "2026-10-26", 1) == "2026-10-27")
    chk("L3 calendar: past the end -> None not a guess", trading_days_after(cal, "2026-10-26", 9) is None)
    chk("L4 calendar: degenerate n -> None", trading_days_after(cal, "2026-10-26", 0) is None)

    # 5. the live page's money must add up: order amounts + cash == capital
    page, _today = build()
    s = sum(float(o["amount_cny"] or 0) for o in page["order"])
    chk("L5 money: order sum + cash == capital",
        abs(s + page["cash_amount_cny"] - page["capital_cny"]) < 1.0,
        "sum %.2f + cash %.2f vs nav %.2f" % (s, page["cash_amount_cny"], page["capital_cny"]))
    chk("L6 money: book share == k_now", abs(page["book_amount_cny"] / page["capital_cny"] - page["k_now"]) < 0.002,
        "%.4f vs %.4f" % (page["book_amount_cny"] / page["capital_cny"], page["k_now"]))
    chk("L7 order non-empty and every row has a lot count",
        bool(page["order"]) and all((o["lots"] or 0) > 0 for o in page["order"]), "%d rows" % len(page["order"]))

    # 8. the page must actually say the things a human needs
    md = render_md(page)
    need = ["下单清单", "下次换仓", "该期待什么", "必须记住的四条", "这张单买的东西本身值多少",
            "为什么这张单只能下这么大"]
    missing = [k for k in need if k not in md]
    chk("L8 render: all required sections present", not missing, "missing=%s" % missing)
    chk("L9 render: no unformatted template leftovers", "{:" not in md and "%s" not in md and "%%" not in md)
    chk("L10 render: caveats carried onto the page",
        all(c.split("；")[0][:12] in md for c in page["caveats"]))
    chk("L11 page: next rebalance is a real calendar date",
        isinstance(page["next_rebalance_date"], str) and len(page["next_rebalance_date"]) == 10,
        str(page["next_rebalance_date"]))

    # r1890: this page quotes the same ticket the card does, so it must carry the ticket's
    # input-order sentence. Pinned with a fake producer: the exact words must survive the
    # forwarding, and a missing check face must print "could not check", never "fine".
    class _FakeIO:
        def __init__(self, lines):
            self._lines = lines

        def input_order_md(self, page_stamp=None):
            return list(self._lines)

    _io_miss = "\n".join(input_order_block(
        "2026-11-21T00:30:00+08:00",
        order_mod=_FakeIO(["## 输入顺序（这一页写于它的输入之后吗）",
                           "- **少跑一趟**：票早于账面 7533 秒", ""])))
    chk("L416 input order: the missed run reaches the CEO page",
        "少跑一趟" in _io_miss and "7533" in _io_miss)
    _io_gone = "\n".join(input_order_block(None, order_mod=_FakeIO(
        ["## 输入顺序（这一页写于它的输入之后吗）",
         "- 输入顺序检查面缺失（Tools/face_input_staleness.py 本轮未跑）——读不到不等于对得上。",
         ""])))
    chk("L417 input order: a missing face says could-not-check, never fine",
        "读不到不等于对得上" in _io_gone and "写于其输入之后" not in _io_gone)
    chk("L418 input order: the section is actually wired into the rendered page",
        "## 输入顺序（这一页写于它的输入之后吗）" in md,
        "section header on the page")

    # 12. staleness is quoted, not hidden
    chk("L12 page: data freshness stated", page["feed_status"] is not None and page["priced_bar"] is not None,
        "%s lag=%s" % (page["feed_status"], page["feed_lag_days"]))

    # 13. the money block must be a pure unit change of numbers already on the page
    mc = page["money_cny"]
    tk_book = page.get("ticket_book") or {}
    exp_ok = (abs(mc["expected_annual_cny"] - tk_book["cagr"] * page["capital_cny"]) < 1.0
              if mc["expected_annual_cny"] is not None else mc["expected_annual_cny"] is None)
    chk("L13 money: annual yuan == backtest cagr x capital", exp_ok,
        "%s vs %.2f" % (mc["expected_annual_cny"], tk_book.get("cagr", 0) * page["capital_cny"]))
    chk("L14 money: excess yuan == excess_pp x capital",
        mc["excess_annual_cny"] is not None
        and abs(mc["excess_annual_cny"] - (page["excess_pp"] or 0.0) / 100.0 * page["capital_cny"]) < 1.0,
        "%s vs %s" % (mc["excess_annual_cny"], (page["excess_pp"] or 0.0) / 100.0 * page["capital_cny"]))
    chk("L15 money: absent inputs give None, never a zero that would read as 'earns nothing'",
        money_cny({}, 0.0)["expected_annual_cny"] is None
        and money_cny({}, 1000000.0)["excess_annual_cny"] is None
        and money_cny({"metrics": {"book": {"cagr": 0.1, "maxdd": -0.05}}}, 0.0)["expected_annual_cny"] is None,
        "empty ticket -> None; ticket without capital -> None")

    # 17. the page has to answer "do I trade today", and the answer must follow its own dates
    _base = {"book_decided_at": "2026-10-14", "priced_bar": "2026-10-26",
             "next_rebalance_date": "2026-11-11", "cost_bp_per_side": 8, "k_now": 0.5,
             "forward": {"bars": 3}}
    _hold = today_action(_base)
    chk("L17 action: holding + decision bar behind the priced bar -> hold, next date named",
        _hold["mode"] == "hold" and _hold["next_trade_date"] == "2026-11-11", _hold["mode"])
    _reb = today_action(dict(_base, book_decided_at="2026-10-26"))
    chk("L18 action: priced bar IS the decision bar -> rebalance (not hold)",
        _reb["mode"] == "rebalance", _reb["mode"])
    _open = today_action(dict(_base, forward={"bars": 0}))
    _none = today_action({"priced_bar": "2026-10-26", "forward": {"bars": 3}})
    chk("L19 action: no position -> open; missing date face -> unknown, never a guess",
        _open["mode"] == "open" and _none["mode"] == "unknown",
        "%s / %s" % (_open["mode"], _none["mode"]))
    chk("L20 action: re-trade cost is 2 sides x bp x 250 x book share on capital",
        _hold["cost_if_retraded_pct_per_year"] == 20.0,
        "%s vs 20.0 (%s)" % (_hold["cost_if_retraded_pct_per_year"], _hold["cost_basis"]))

    # 20b. r1544: the day named as "next trading day" can be the day the page is FOR, and
    # "nothing to do today" then describes the morning of the rebalance. The flag says which
    # of the two days it is; a missing page date is False (unknown is not "later").
    _td = today_action(dict(_base, generated_for_date="2026-11-11"))
    _td_far = today_action(dict(_base, generated_for_date="2026-11-05"))
    _td_nogen = today_action(dict(_base))
    chk("L20b action: next trading day == this page's date is flagged; a later day and a missing date are not",
        _td["trade_day_is_today"] is True and _td_far["trade_day_is_today"] is False
        and _td_nogen["trade_day_is_today"] is False,
        "%s / %s / %s" % (_td["trade_day_is_today"], _td_far["trade_day_is_today"],
                          _td_nogen["trade_day_is_today"]))
    # ...and the two worlds must not share the sentence. Driven end to end on a frozen
    # hold fixture (not the live page: tomorrow its own bars make it a rebalance day and a
    # fixture that inherits that would go red for the wrong reason) -- the flag must come
    # from today_action(), not from this test's own hand.
    _fb = dict(page.get("forward") or {})
    _fb["bars"] = int(_fb.get("bars") or 0) or 3
    _hold_fx = dict(page, book_decided_at="2026-10-14", priced_bar="2026-11-10",
                    next_rebalance_date="2026-11-11", forward=_fb)
    _p_td = dict(_hold_fx, generated_for_date="2026-11-11")
    _p_td["today_action"] = today_action(_p_td)
    _p_far = dict(_hold_fx, generated_for_date="2026-11-05")
    _p_far["today_action"] = today_action(_p_far)
    _md_td = render_md(_p_td)
    _md_far = render_md(_p_far)
    chk("L20c render: the rebalance morning says which day it is and never says 'nothing to do today'",
        _p_td["today_action"]["mode"] == "hold"
        and _p_td["today_action"]["trade_day_is_today"] is True
        and "今天就是换仓日" in _md_td and "今天不用动手" not in _md_td
        and "今天不用动手" in _md_far and "今天就是换仓日" not in _md_far,
        "mode=%s flagged=%s far_says_nothing=%s"
        % (_p_td["today_action"]["mode"], _p_td["today_action"]["trade_day_is_today"],
           "今天不用动手" in _md_far))
    # ...and the "next rebalance" line agrees with the same day face instead of counting
    # 1 bar from the priced bar on the morning that bar is due.
    _md_zero = render_md(dict(page, generated_for_date=page.get("next_rebalance_date")))
    _zline = ""
    for _ln in _md_zero.split("\n"):
        if "下次换仓" in _ln:
            _zline = _ln
            break
    chk("L20d render: a next-rebalance date equal to the page date reads as today, not 'N sessions left'",
        "就是今天" in _zline and "个交易日" not in _zline, _zline)

    # 21. the LIVE page's own action line must agree with its own two dates and ledger
    _la = page["today_action"]
    _la_ok = (_la["mode"] in ("hold", "open", "rebalance")
              and (_la["mode"] == "rebalance") == (str(page["book_decided_at"]) == str(page["priced_bar"])
                                                   and bool(page["forward"]["bars"]))
              and (_la["mode"] != "hold" or _la["next_trade_date"] == page["next_rebalance_date"]))
    chk("L21 live page: action mode agrees with its own decision/priced bars and ledger",
        _la_ok, "%s decided=%s priced=%s bars=%s"
        % (_la["mode"], page["book_decided_at"], page["priced_bar"], page["forward"]["bars"]))
    # 22. single writer: only the host may write while it is alive; an unknown heartbeat is
    # not a dead owner, and a declared silence is a take-over that says who took the pen.
    _orig_sil = globals()["owner_silence_hours"]
    try:
        globals()["owner_silence_hours"] = lambda: 0.5
        _fresh = (writer_allowed("bm-a") and not writer_allowed("bm-c")
                  and not writer_allowed("bm-b") and not writer_allowed(None))
        globals()["owner_silence_hours"] = lambda: 9.0
        _auth = takeover_authority("bm-c") or {}
        _silent = (writer_allowed("bm-a") and writer_allowed("bm-c")
                   and not writer_allowed(None)
                   and _auth.get("writer") == "bm-c" and _auth.get("owner") == HOST
                   and _auth.get("took_over") is True and _auth.get("why"))
        globals()["owner_silence_hours"] = lambda: None
        _unk = not writer_allowed("bm-c") and not writer_allowed("bm-b")
    finally:
        globals()["owner_silence_hours"] = _orig_sil
    chk("L22 guard: live owner = only bm-a; declared silence = takeover; unknown = nobody",
        _fresh and _silent and _unk,
        "fresh=%s silent=%s unknown=%s host=%s" % (_fresh, _silent, _unk, HOST))

    # 23-26. the stress block: hand fixture first, then the "absent panel is never zero" face
    import pandas as _pd
    _s = _pd.Series([0.01, -0.05, 0.02, -0.03, -0.04, 0.06, -0.08],
                    index=["2026-01-0%d" % i for i in range(1, 8)])
    _st = stress_stats(_s, windows=(1, 2, 5), capital=1000000.0)
    chk("L23 stress: worst 1-day is the single worst print, with its own end date",
        _st["worst"]["1d"]["pct"] == -8.0 and _st["worst"]["1d"]["end_date"] == "2026-01-07",
        str(_st["worst"]["1d"]))
    chk("L24 stress: the N-day window compounds its days and starts strictly after the anchor",
        -8.0 < _st["worst"]["5d"]["pct"] < -7.0 and _st["worst"]["5d"]["end_date"] == "2026-01-07",
        str(_st["worst"]["5d"]))
    chk("L25 stress: yuan is the percentage times this ticket's capital (a unit change only)",
        abs(_st["worst"]["1d"]["cny"] + 80000.0) < 1.0
        and abs(_st["worst"]["5d"]["cny"] / 1000000.0 * 100.0 - _st["worst"]["5d"]["pct"]) < 0.01,
        "%s / %s" % (_st["worst"]["1d"]["cny"], _st["worst"]["5d"]["cny"]))
    _no_cap = stress_stats(_s, windows=(1,), capital=None)["worst"]["1d"]
    chk("L26 stress: no panel / no capital gives None or a missing row, never a zero",
        stress_stats(None) is None and stress_stats(_pd.Series(dtype=float)) is None
        and _no_cap["cny"] is None and _no_cap["pct"] == -8.0,
        "empty panel -> None, capital-less yuan -> None")
    chk("L27 stress: a window longer than the history says 'no row', never a fabricated number",
        stress_stats(_s, windows=(50,))["worst"]["50d"] is None)
    # 27b-27e. the stress table's worst day has to be graded: a market day or a quote flip
    _cl = _pd.DataFrame({"A": [10.0, 10.0, 1.0, 1.05], "B": [10.0, 10.2, 10.3, 10.4]},
                        index=["2026-01-0%d" % i for i in range(1, 5)])
    _cleanA, _nflat, _thr = clean_panel(_cl)
    # r1458: this leg pinned the pre-r1400 convention (a repaired column walked forward from
    # the panel's first bar, ending at 10.5 on a 1:5 print). r1400 re-anchors each column to
    # its own last traded print, because a level is only a scale and the sheet was quoting a
    # pre-split price. The property that matters did not change: the flip bar is a 0% day and
    # every return the column feeds is untouched -- so the leg now asserts that, plus the
    # anchor, instead of a level the producer deliberately abandoned (E289 stale-leg family).
    chk("L27b flip: the imported repair flattens a -90%% quote flip, keeps the returns it feeds, "
        "and anchors the level to the column's own traded print",
        _nflat == 1 and abs(float(_cleanA["A"].pct_change().iloc[2])) < 1e-12
        and abs(float(_cleanA["A"].iloc[3]) - 1.05) < 1e-9
        and abs(float(_cleanA["A"].pct_change().iloc[3]) - 0.05) < 1e-9,
        "n=%s thr=%s last=%.4f ret_after=%.4f" % (_nflat, _thr, float(_cleanA["A"].iloc[3]),
                                                 float(_cleanA["A"].pct_change().iloc[3])))
    _raws = stress_stats(book_returns(_cl, ["A"], [1.0]), capital=1000000.0)
    _cleans = stress_stats(book_returns(_cleanA, ["A"], [1.0]), capital=1000000.0)
    _cb = contamination_block(_raws, _cleans, _nflat, _thr)
    chk("L27c flip: the block names the raw worst day as a print and quotes both numbers",
        _cb["differs"] and _cb["raw_worst"]["1d"]["pct"] == -90.0
        and _cb["clean_worst"]["1d"]["pct"] == 0.0
        and ("-90.00%" in _cb["sentence"] and "repair_flips" in _cb["sentence"]),
        _cb["sentence"][:80])
    _cb_same = contamination_block(_raws, _raws, 0, _thr)
    chk("L27d flip: an unchanged worst day reads as a market move, not as clean-by-absence",
        (not _cb_same["differs"]) and ("行情" in _cb_same["sentence"])
        and ("-90.00%" in _cb_same["sentence"]), _cb_same["sentence"][:80])
    _cb_absent = contamination_block(_raws, None, 0, None)
    chk("L27e flip: no repaired panel -> no claim, never 'it is clean'",
        _cb_absent["clean_worst"]["1d"] is None and "不主张" in _cb_absent["sentence"],
        _cb_absent["sentence"][:80])

    # 28-29. the basket line must be the LEDGER's own number, and its absence must read as
    # absence -- re-pricing it here would be a second price source for the same claim
    _led = _load(LEDGER) if os.path.exists(LEDGER) else {}
    _bench = (_led.get("benchmark") or {}).get("latest") or {}
    if _bench.get("excess_pp") is not None:
        chk("L28 basket: page quotes the ledger's own benchmark, bar and navs to the digit",
            page["vs_basket"] is not None
            and page["vs_basket"]["bar"] == _bench.get("bar")
            and abs(page["vs_basket"]["excess_pp"] - _bench["excess_pp"]) < 1e-12
            and abs(page["vs_basket"]["book_nav"] - _bench["book_nav"]) < 1e-12,
            "ledger %s vs page %s" % (_bench.get("excess_pp"),
                                      (page["vs_basket"] or {}).get("excess_pp")))
    else:
        chk("L28 basket: page has no basket line when the ledger publishes none",
            page["vs_basket"] is None, "ledger benchmark latest absent -> page None")
    _md = render_md(dict(page, vs_basket={"bar": "2026-10-27", "book_nav": 1.004,
                                          "basket_nav": 0.9965, "excess_pp": 0.75,
                                          "basis": "等权 1/4、同一换仓日、次日开盘成交"}))
    chk("L29 basket: the rendered page carries the basket comparison and its caveat",
        "ETF 篮子" in _md and "+0.75" in _md and "不是长期超额" in _md,
        "rendered line present")

    # 30. the spread is not a verdict: the page must carry the horizon inside which the
    # number means anything (r1316). A power block that stays in the ledger is a decision
    # only a reader who opens the JSON gets.
    _pw = ((_led.get("benchmark") or {}).get("significance") or {}).get("power") or {}
    if _pw.get("available") and _bench.get("excess_pp") is not None:
        _md2 = render_md(dict(page, vs_basket=dict(page["vs_basket"])))
        _want = "%.1f 个百分点/年" % (_pw["min_detectable_edge_pp"]["1y"])
        chk("L30 basket: the page states the edge its 12-month view could resolve",
            _want in _md2 and "健康检查，不是判词" in _md2,
            "want=%s" % _want)
    else:
        chk("L30 basket: no horizon sentence when the ledger publishes no power block",
            page.get("vs_basket") is None
            or "健康检查，不是判词" not in render_md(dict(page)), "guard leg")

    # 31-34. the idle half is not 0% -- cash x the repo panel's own close, and an
    # unreadable panel stays None (a 0 would read as "the cash earns nothing", which is
    # the very case the reader needs to be warned about)
    import tempfile
    _td = tempfile.mkdtemp()
    with open(os.path.join(_td, "GC001.csv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("date,open,high,low,close,volume\n")
        fh.write("2026-10-26,1.2,1.2,0.31,1.0,100\n")
        fh.write("2026-10-27,1.18,1.4,1,2.0,100\n")
    _cy = cash_yield(100000.0, panel_dir=_td)
    chk("L31 cash: annual yuan == cash x the panel's own close rate",
        _cy["rate_pct"] == 2.0 and _cy["rate_date"] == "2026-10-27"
        and _cy["annual_cny"] == 2000.0 and _cy["daily_cny"] == 8.0
        and _cy["rate_20d_pct"] == 1.5,
        "rate %.2f annual %s daily %s mean %s"
        % (_cy["rate_pct"], _cy["annual_cny"], _cy["daily_cny"], _cy["rate_20d_pct"]))
    _bad = tempfile.mkdtemp()
    with open(os.path.join(_bad, "GC001.csv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("date,open,high,low,close,volume\n")
        fh.write("2026-10-27,900,900,900,900,100\n")
    chk("L32 cash: missing panel / zero cash / out-of-band print -> None, never 0",
        cash_yield(100000.0, panel_dir=os.path.join(_td, "nope"))["annual_cny"] is None
        and cash_yield(0.0, panel_dir=_td)["annual_cny"] is None
        and cash_yield(None, panel_dir=_td)["annual_cny"] is None
        and cash_yield(100000.0, panel_dir=_bad)["annual_cny"] is None,
        "absent / zero-cash / 900% print all None")
    _live = page["cash_yield"]
    _ok_live = (_live["annual_cny"] is None
                or (abs(_live["annual_cny"] - page["cash_amount_cny"] * _live["rate_pct"] / 100.0) < 1.0
                    and bool(_live["rate_date"])))
    chk("L33 live page: cash yuan == its own cash x its own rate, with the rate date",
        _ok_live, "cash %.0f rate %s @ %s -> %s"
        % (page["cash_amount_cny"], _live["rate_pct"], _live["rate_date"], _live["annual_cny"]))
    _md3 = render_md(dict(page, cash_yield={"leg": "GC001", "rate_pct": 1.09,
                                            "rate_date": "2026-10-27", "annual_cny": 5764.0,
                                            "daily_cny": 23.0, "rate_20d_pct": 1.1,
                                            "window": 20}))
    chk("L34 cash: the rendered page carries the rate, its date and the 'not a return source' line",
        "现金那一半在赚多少" in _md3 and "1.09%" in _md3 and "2026-10-27" in _md3
        and "+¥5,764" in _md3 and "不是收益来源" in _md3, "rendered cash block present")

    # r1623: these four sections have no chain leg with their name, so the section-date
    # audit must be able to read where their numbers come from instead of calling them
    # unproduced. The provenance is read off the panel itself (never hand-typed), and an
    # unreadable panel returns None -- the same "must not print as fresh" rule as L32.
    _pc = page.get("page_computed") or {}
    # r1644: the body used to require every section to report the SAME bar as cash_yield.
    # That holds only while all four read one file -- cash_ladder reads the whole
    # data/repo_daily directory (all tenors), and on 11-13 GC001/R-001 still ended 11-11
    # while GC003/GC007/R-003/R-007 were current, so the leg read a real, honest
    # difference as a defect. What the name promises is "its panel and that panel's own
    # last bar": each section is checked against ITS OWN panel, and sections that share a
    # panel still have to agree (that falls out of the same comparison).
    _pc_own = {k: _panel_last_bar(v.get("panel") or "") for k, v in _pc.items()}
    chk("L34a provenance: every self-computed cash section names its panel and that panel's own last bar",
        set(_pc) == {"cash_yield", "cash_money", "cash_ladder", "cash_handshake"}
        and all(v.get("panel") and v.get("owner_lane") and v.get("computed_by")
                for v in _pc.values())
        and all(v.get("panel_last_bar") == _pc_own[k] for k, v in _pc.items()),
        "panels=%s declared=%s own=%s" % (
            sorted({v.get("panel") for v in _pc.values()}),
            {k: v.get("panel_last_bar") for k, v in _pc.items()}, _pc_own))
    _plb = _panel_last_bar("data/repo_daily/GC001.csv")
    chk("L34b provenance: the declared bar is the panel's own, not a constant in this file",
        _plb == _pc.get("cash_yield", {}).get("panel_last_bar")
        and _panel_last_bar("data/repo_daily/__nope__.csv") is None,
        "panel last bar %s" % _plb)

    # 35-38. the ladder question ("should the cash sit in a longer repo?") is answered by
    # rolling each tenor on the panel's own calendar -- the adoption rule is a frozen
    # constant, and the verdict has to be recomputed from the cells, never typed in.
    import datetime as _dt

    def _panel(dirpath, symbol, pairs):
        with open(os.path.join(dirpath, "%s.csv" % symbol), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume\n")
            for d, v in pairs:
                fh.write("%s,%.4f,%.4f,%.4f,%.4f,100\n" % (d, v, v, v, v))

    def _sessions(start, n, weekdays=(0, 1, 2, 3, 4)):
        out = []
        d = start
        while len(out) < n:
            if d.weekday() in weekdays:
                out.append(d)
            d += _dt.timedelta(days=1)
        return out

    _lad = tempfile.mkdtemp()
    _days = _sessions(_dt.date(2021, 1, 4), 700)
    # flat calendar: every tenor quoted at 2.0% -> identical realised yield, so no
    # longer tenor may be adopted (an adoption here would be a rule bug, not an edge)
    for _sym in ("GC001", "GC003", "GC007", "GC014"):
        _panel(_lad, _sym, [(d.isoformat(), 2.0) for d in _days])
    _cl_flat = cash_ladder(100000.0, panel_dir=_lad)
    chk("L35 ladder: identical quotes -> nothing adopts, the 1-day leg is kept",
        _cl_flat["verdict"] == "KEEP-1D" and _cl_flat["pick"] == "GC001"
        and abs(_cl_flat["tenors"][0]["realized"]["1"]["realized_pct"] - 2.0) < 1e-9,
        "verdict=%s pick=%s base1y=%s"
        % (_cl_flat["verdict"], _cl_flat["pick"],
           _cl_flat["tenors"][0]["realized"]["1"]["realized_pct"]))
    chk("L36 ladder: rolling the 1-day leg covers every calendar day, no idle cash",
        _cl_flat["tenors"][0]["idle_days_1y"] == 0
        and _cl_flat["tenors"][0]["idle_share_1y"] == 0.0,
        "idle=%s share=%s" % (_cl_flat["tenors"][0]["idle_days_1y"],
                              _cl_flat["tenors"][0]["idle_share_1y"]))

    _lad2 = tempfile.mkdtemp()
    _panel(_lad2, "GC001", [(d.isoformat(), 2.0) for d in _days])
    _panel(_lad2, "GC007", [(d.isoformat(), 2.60) for d in _days])   # +60bp: clears 20bp
    _cl_wide = cash_ladder(100000.0, panel_dir=_lad2, tenors=("GC001", "GC007"))
    chk("L37 ladder: a +60bp tenor that never sits idle adopts, and its yuan follows it",
        _cl_wide["verdict"] == "ADOPT" and _cl_wide["pick"] == "GC007"
        and abs(_cl_wide["tenors"][1]["annual_cny_realized_1y"] - 2600.0) < 20.0,
        "verdict=%s pick=%s edge=%s yuan=%s"
        % (_cl_wide["verdict"], _cl_wide["pick"],
           _cl_wide["tenors"][1]["edge_bp"].get("1"),
           _cl_wide["tenors"][1]["annual_cny_realized_1y"]))
    _lad3 = tempfile.mkdtemp()
    _panel(_lad3, "GC001", [(d.isoformat(), 2.0) for d in _days])
    _panel(_lad3, "GC007", [(d.isoformat(), 2.10) for d in _days])   # +10bp: below the door
    _cl_thin = cash_ladder(100000.0, panel_dir=_lad3, tenors=("GC001", "GC007"))
    chk("L38 ladder: a +10bp edge is rejected by the frozen 20bp rule, not adopted",
        _cl_thin["verdict"] == "KEEP-1D" and _cl_thin["tenors"][1]["verdict"] == "REJECT"
        and "门槛" in (_cl_thin["tenors"][1]["reason"] or "")
        and "20 bp" in (_cl_thin["tenors"][1]["reason"] or ""),
        "verdict=%s arm=%s reason=%s"
        % (_cl_thin["verdict"], _cl_thin["tenors"][1]["verdict"],
           _cl_thin["tenors"][1]["reason"]))
    _cl_live = page.get("cash_ladder") or {}
    _ok_l = bool(_cl_live.get("tenors")) and _cl_live.get("verdict") in ("KEEP-1D", "ADOPT")
    _ok_l = _ok_l and all(
        (r.get("spot_pct") is None or 0.0 < float(r["spot_pct"]) < 200.0)
        for r in _cl_live.get("tenors") or [])
    _md4 = render_md(page)
    _ok_l = _ok_l and ("现金腿要不要换长一点的期限" in _md4
                       and ("继续一天期" in _md4 or "换 " in _md4)
                       and "空转" in _md4)
    chk("L39 ladder: the live page answers the ladder question with each tenor's own quote",
        _ok_l, "verdict=%s pick=%s rows=%d"
        % (_cl_live.get("verdict"), _cl_live.get("pick"),
           len(_cl_live.get("tenors") or [])))

    # 40-44. the handshake: advice ("buy the repo") vs account ("what was placed").
    # The failure mode this guards is the one the cash block has been advertising all
    # along -- a reader who did nothing reads the same page as one who did.
    _lad_h = tempfile.mkdtemp()
    _panel(_lad_h, "GC001", [(d.isoformat(), 2.0) for d in _days])
    _lad_v = cash_ladder(100000.0, panel_dir=_lad_h, tenors=("GC001",))
    _rec = tempfile.mkdtemp()
    _pfile = os.path.join(_rec, "cash_placement.json")

    _h_absent = cash_handshake(100000.0, _lad_v, placement_path=_pfile,
                               today="2026-10-29")
    chk("L40 handshake: no record -> UNRECORDED with a None gap (unread is not zero), and the worst case is stated",
        _h_absent["status"] == "UNRECORDED" and _h_absent["gap_annual_cny"] is None
        and _h_absent["idle_cny"] is None
        and abs(_h_absent["worst_case_annual_cny"] - 1950.0) < 1.0,
        "status=%s gap=%s worst=%s" % (_h_absent["status"], _h_absent["gap_annual_cny"],
                                       _h_absent["worst_case_annual_cny"]))

    def _write_placements(rec, by, asof, rows, demand=0.05):
        with open(_pfile, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"schema": "cash-placement/v1", "asof": asof, "recorded_by": by,
                       "demand_rate_pct": demand, "placements": rows}, fh)
        return _pfile

    _write_placements(_rec, "unrecorded", "2026-10-29", [])
    _h_blank = cash_handshake(100000.0, _lad_v, placement_path=_pfile, today="2026-10-29")
    chk("L41 handshake: a file that exists but nobody filled is still UNRECORDED",
        _h_blank["status"] == "UNRECORDED" and _h_blank["gap_annual_cny"] is None,
        "status=%s" % _h_blank["status"])

    _write_placements(_rec, "jason", "2026-10-29",
                      [{"instrument": "GC001", "amount_cny": 40000.0,
                        "rate_pct": 1.9, "rate_date": "2026-10-28"}])
    _h_part = cash_handshake(100000.0, _lad_v, placement_path=_pfile, today="2026-10-29")
    chk("L42 handshake: half placed -> PARTIAL, idle and the gap are the panel's rate minus the declared demand rate",
        _h_part["status"] == "PARTIAL" and _h_part["idle_cny"] == 60000.0
        and abs(_h_part["gap_annual_cny"] - 1170.0) < 1.0
        and _h_part["gap_daily_cny"] == round(1170.0 / 250.0),
        "status=%s idle=%s gap=%s daily=%s" % (_h_part["status"], _h_part["idle_cny"],
                                               _h_part["gap_annual_cny"],
                                               _h_part["gap_daily_cny"]))

    _write_placements(_rec, "jason", "2026-10-29",
                      [{"instrument": "GC001", "amount_cny": 100000.0,
                        "rate_pct": 1.9, "rate_date": "2026-10-28"}])
    _h_full = cash_handshake(100000.0, _lad_v, placement_path=_pfile, today="2026-10-29")
    _write_placements(_rec, "jason", "2026-10-29",
                      [{"instrument": "GC001", "amount_cny": 100000.0, "rate_pct": 1.9},
                       {"instrument": "GC007", "amount_cny": 20000.0, "rate_pct": 2.0}])
    _h_over = cash_handshake(100000.0, _lad_v, placement_path=_pfile, today="2026-10-29")
    _write_placements(_rec, "jason", "2026-10-20",
                      [{"instrument": "GC001", "amount_cny": 100000.0, "rate_pct": 1.9}])
    _h_stale = cash_handshake(100000.0, _lad_v, placement_path=_pfile, today="2026-10-29")
    chk("L43 handshake: fully placed -> IN-PLACE at zero gap; more placed than the book holds -> OVER-PLACED, not silently clamped; an old record says so",
        _h_full["status"] == "IN-PLACE" and (_h_full["gap_annual_cny"] or 0) == 0.0
        and _h_over["status"] == "OVER-PLACED" and _h_over["idle_cny"] == 0.0
        and "对不上" in (_h_over["reason"] or "")
        and _h_stale["status"] == "IN-PLACE" and _h_stale["stale"] is True
        and "过期" in (_h_stale["reason"] or ""),
        "in-place=%s over=%s stale=%s" % (_h_full["status"], _h_over["status"],
                                          _h_stale["stale"]))

    _hs_live = page.get("cash_handshake") or {}
    _md5 = render_md(page)
    chk("L44 handshake: the live page renders the reconciliation and its status is one of the five honest states",
        "现金现在到底在哪" in _md5
        and _hs_live.get("status") in ("UNRECORDED", "IN-PLACE", "PARTIAL", "IDLE", "OVER-PLACED")
        and (("一年少赚约" in _md5) or ("没有缺口" in _md5) or ("对不上" in _md5)),
        "status=%s gap=%s" % (_hs_live.get("status"), _hs_live.get("gap_annual_cny")))

    # 45-47. the carry split: how much of the quoted headline is the repo leg. The failure
    # this guards is a page that quotes 11.33%/yr beside a 1.09% cash leg and leaves the
    # reader thinking selection earned all of it.
    _cr_live = page.get("carry_regime") or {}
    _md6 = render_md(page)
    if _cr_live.get("available"):
        _b = _cr_live.get("base") or {}
        _ok_c = ("这笔钱里有多少是" in _md6 and "%.2f%%" % (_b.get("zero_pct") or 0.0) in _md6
                 and "0 息" in _md6)
        chk("L45 carry split: the live page states what the book pays with a zero-rate cash leg",
            _ok_c, "base beta=%s observed=%s zero=%s" % (_b.get("beta"), _b.get("observed_pct"),
                                                         _b.get("zero_pct")))
        _rows = _cr_live.get("rows") or []
        _mono = all(r["observed_pct"] >= r["flat_today_pct"] >= r["zero_pct"] - 1e-9
                    for r in _rows)
        chk("L46 carry split: every published ladder row keeps observed >= today-flat >= zero",
            _mono and len(_rows) >= 2, "rows=%d" % len(_rows))
    else:
        _noart = carry_regime(path=os.path.join(tempfile.mkdtemp(), "absent.json"))
        chk("L45 carry split: absent artifact -> not available, and the section says so "
            "instead of inventing a number",
            _noart.get("available") is False and "这一节没有数" in _md6)
        chk("L46 carry split: absent artifact exposes no rows", _noart.get("rows") == [])

    _fake = os.path.join(tempfile.mkdtemp(), "regime.json")
    with open(_fake, "w", encoding="utf-8") as _fh:
        json.dump({"evidence_cutoff": "2026-10-29",
                   "cash_rates": {"observed_mean_pct": 2.0, "today_pct": 1.0},
                   "cells": [{"beta": 0.2, "regime": r, "cagr_pct": v, "maxdd_pct": -5.0,
                              "vol_pct": 8.0, "cash_share": 0.5, "first_bar": "2024-01-02",
                              "last_bar": "2026-10-29"}
                             for r, v in (("observed", 11.0), ("flat_today", 10.5), ("zero", 10.0))],
                   "gate": {"base_beta": 0.2, "flags": {"carry_positive": True},
                            "betas": {"0.2": {"observed_pct": 11.0, "flat_today_pct": 10.5,
                                             "zero_pct": 10.0, "carry_pp": 1.0,
                                             "cash_share": 0.5, "pp_per_100bp": 1.0}}}},
                  _fh)
    _fake_ok = carry_regime(path=_fake)
    chk("L47 carry split: a fixture artifact is read whole (base, ladder row, window, flags)",
        _fake_ok.get("available") is True and len(_fake_ok["rows"]) == 1
        and _fake_ok["base"]["beta"] == 0.2 and _fake_ok["base"]["pp_per_100bp"] == 1.0
        and _fake_ok["window"]["first"] == "2024-01-02",
        "rows=%d base=%s" % (len(_fake_ok.get("rows") or []), (_fake_ok.get("base") or {}).get("beta")))

    # L47b-L47d (r1756). One 0-cash number, two different "with cash" neighbours: the page
    # must say the baseline is shared, price the one slice of the gap it can price (cash share
    # x rate-level difference), and refuse the rest -- instead of leaving 12.59 vs 12.13 as two
    # answers to one question, or silent.
    _ic_ok = {"readable": True, "cagr_without_pct": 11.55, "cagr_with_pct": 12.13,
              "vehicle_net_pct": 1.77, "source": "etf_book_idle_cash.json"}
    _z_same = "\n".join(cash_zero_baseline_md(11.55, 12.59, 0.5638, _ic_ok,
                                              rate_observed_pct=2.08))
    chk("L47b zero baseline: twin 0-cash arms are named as one number, and the priced slice "
        "of the with-cash gap is cash share x rate-level difference",
        "同一个数（11.55%）" in _z_same and "0.17pp" in _z_same and "0.29pp" in _z_same,
        _z_same[:240])
    _z_diff = "\n".join(cash_zero_baseline_md(10.00, 12.59, 0.5638, _ic_ok,
                                              rate_observed_pct=2.08))
    chk("L47c zero baseline: two different baselines are never called one number",
        "不能互相替代" in _z_diff and "同一个数" not in _z_diff, _z_diff[:200])
    _z_blind = "\n".join(cash_zero_baseline_md(11.55, 12.59, 0.5638,
                                               {"readable": False, "source": "x.json"}))
    chk("L47d zero baseline: an unreadable headline pair says cannot-verify, never borrows "
        "the section's own number", "无法核验" in _z_blind and "12.13" not in _z_blind,
        _z_blind[:200])

    # L215-L218 (r1575). The ladder's word "today" is a promise about a date. Three states,
    # three different sentences -- and the bar count must come off the artifact, because the
    # page is not allowed a second opinion about how far behind the quote is.
    def _carry_page(tmp_name, rates):
        _p = os.path.join(tempfile.mkdtemp(), tmp_name)
        with open(_p, "w", encoding="utf-8") as _fh:
            json.dump({"evidence_cutoff": "2026-10-29",
                       "cash_rates": dict({"observed_mean_pct": 2.0, "today_pct": 1.0}, **rates),
                       "cells": [{"beta": 0.2, "regime": r, "cagr_pct": v, "maxdd_pct": -5.0,
                                  "vol_pct": 8.0, "cash_share": 0.5, "first_bar": "2024-01-02",
                                  "last_bar": "2026-10-29"}
                                 for r, v in (("observed", 11.0), ("flat_today", 10.5),
                                              ("zero", 10.0))],
                       "gate": {"base_beta": 0.2, "flags": {"carry_positive": True},
                                "betas": {"0.2": {"observed_pct": 11.0, "flat_today_pct": 10.5,
                                                  "zero_pct": 10.0, "carry_pp": 1.0,
                                                  "cash_share": 0.5, "pp_per_100bp": 1.0}}}},
                      _fh)
        _pg = dict(page)
        _pg["carry_regime"] = carry_regime(path=_p)
        return render_md(_pg)

    _md_stale = _carry_page("stale_quote.json",
                            {"today_date": "2026-10-27", "today_bar_lag": 2})
    chk("L215 cash quote: a quote behind the panel names its own date and the bar distance",
        "2026-10-27" in _md_stale and "落后 2 根 bar" in _md_stale
        and "那不是今天的钱" in _md_stale)
    _md_now = _carry_page("current_quote.json",
                          {"today_date": "2026-10-29", "today_bar_lag": 0})
    chk("L216 cash quote: a quote on the panel's own bar says so, and does not cry stale",
        "2026-10-29" in _md_now and "同一根" in _md_now
        and "那不是今天的钱" not in _md_now)
    # r1883: the absence check used the bare word 同一根 across the WHOLE document, and
    # the year-gate section prints "不是同一根 bar" whenever the page bar and the gate
    # face's bar differ -- a live-data condition with nothing to do with the cash quote.
    # That made this leg red for a page that was merely one bar behind its gate, which is
    # the very "the assertion covers someone else's sentence" family (E685/r1594). The
    # quote's own signature is the longer phrase; read that.
    _md_unknown = _carry_page("undated_quote.json", {})
    chk("L217 cash quote: an undated quote is 'cannot tell', never read as up to date",
        "不知道自己那句" in _md_unknown
        and "就是这张表面板尾那根 bar" not in _md_unknown)
    chk("L218 cash quote: the lag printed is the artifact's number (fixture lag 2 -> 2, not 0)",
        (carry_regime(path=os.path.join(tempfile.mkdtemp(), "nope.json")).get("quote_lag")
         is None)
        and "落后 2 根 bar" in _md_stale and "落后 3 根 bar" not in _md_stale)

    # 48-50. the bet count: five tickers are not five bets (r1172 face). The page must
    # quote the artifact's own sentence, and must never fall back to counting names.
    _sdir = os.path.dirname(os.path.abspath(__file__))
    if _sdir not in sys.path:
        sys.path.insert(0, _sdir)
    import etf_book_bets_face as _bfm
    _bf_live2 = bets_face()
    _bf_pub = _bfm.read_published()
    _md7 = render_md(page)
    chk("L48 bet count: the page goes through the one reader the ticket also quotes (no second copy)",
        _bf_live2.get("sentence") == _bf_pub.get("sentence")
        and _bf_live2.get("effective_bets") == _bf_pub.get("effective_bets"),
        "status=%s" % _bf_pub.get("status"))
    if _bf_pub.get("status") == "ok" and _bf_pub.get("sentence"):
        chk("L49 bet count: the live page prints the published sentence verbatim beside the order table",
            _bf_pub["sentence"] in _md7 and "这几只票到底有几个赌注" in _md7,
            "eff=%s nominal=%s" % (_bf_pub.get("effective_bets"), _bf_pub.get("nominal_bets")))
        chk("L50 bet count: the counts printed are the artifact's numbers, not a fresh computation",
            ("%.2f" % float(_bf_pub["effective_bets"])) in _md7
            and ("%.2f" % float(_bf_pub["risk_split"])) in _md7
            and ("数票数 %d 只" % round(float(_bf_pub["nominal_bets"]))) in _md7,
            "eff=%s nominal=%s split=%s" % (_bf_pub.get("effective_bets"),
                                            _bf_pub.get("nominal_bets"),
                                            _bf_pub.get("risk_split")))
    else:
        chk("L49 bet count: an absent artifact reads as absent, never as five bets",
            ("缺面不读成一个赌注" in _md7) and ("数方向" not in _md7),
            "status=%s" % _bf_pub.get("status"))

    # 51-53. the replay cache must key on what it was computed FROM, not on the date.
    # A repaired print (flip fix) rewrites today's worst window without moving today's
    # date, and a re-priced ticket changes the weights on the very same bar -- the cache
    # form of the staleness family closed in r1372-r1374.
    _pf = _pd.DataFrame({"AAA": [1.0, 1.01, 1.02, 1.0],
                         "BBB": [1.0, 0.99, 1.0, 1.01]},
                        index=_pd.to_datetime(["2020-01-02", "2020-01-03",
                                               "2020-01-06", "2020-01-07"]))
    _ord_a = [{"symbol": "AAA", "weight": 0.5}, {"symbol": "BBB", "weight": 0.5}]
    _d_a = stress_cache_digest(_pf, "2020-01-07", 1000000.0, STRESS_WINDOWS, _ord_a)
    chk("L51 stress cache: same bar, same weights, same panel -> same key (a hit is a hit)",
        _d_a == stress_cache_digest(_pf.copy(), "2020-01-07", 1000000.0,
                                    STRESS_WINDOWS, list(_ord_a)), "digest=%s" % _d_a[:12])
    _ord_b = [{"symbol": "AAA", "weight": 0.6}, {"symbol": "BBB", "weight": 0.4}]
    chk("L52 stress cache: re-pricing the ticket on the SAME bar changes the key",
        _d_a != stress_cache_digest(_pf, "2020-01-07", 1000000.0, STRESS_WINDOWS, _ord_b),
        "weights 50/50 vs 60/40")
    _pf2 = _pf.copy()
    _pf2.iloc[1, 0] = 1.03                  # a repaired print: same shape, same date
    chk("L53 stress cache: a repaired print on the SAME date changes the key",
        _d_a != stress_cache_digest(_pf2, "2020-01-07", 1000000.0, STRESS_WINDOWS, _ord_a),
        "identical bar and weights")

    # L54-L56 (r1184): the page quotes a band whose width was chosen out of a family of arm
    # cells. If that family never priced one panel, the band is a configuration -- and the
    # three states must read differently, or "unproven" and "proven" look identical.
    def _render_fc(fc):
        # the fixture is the LIVE page with one field swapped, so this leg fails only for
        # the reason it is about; a hand-built dict would rot the moment the page grows.
        _p, _ = build(with_stress=False)
        _p["family_coherence"] = fc
        return render_md(_p)

    _md_one = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                          "evidence_cutoff": "2026-10-30",
                          "artifact": "results/etf_book_phase_atlas_arms.json"})
    _md_mixed = _render_fc({"verdict": "MIXED_WORLDS", "arms": 11, "panels": ["a", "b"],
                            "detail": "two panels", "evidence_cutoff": None,
                            "artifact": "results/etf_book_phase_atlas_arms.json"})
    _md_absent = _render_fc(None)
    chk("L54 family coherence: one world names the arm count, the panel and the cutoff",
        "有。" in _md_one and "11 个宽度臂" in _md_one and "deadbeef" in _md_one
        and "2026-10-30" in _md_one, "")
    chk("L55 family coherence: a withheld family reads 'no' and says the width is a config",
        "没有。" in _md_mixed and "MIXED_WORLDS" in _md_mixed
        and "ONE_WORLD" not in _md_mixed, "")
    chk("L56 family coherence: an absent face reads 'unknown', never a pass",
        "不知道。" in _md_absent and "ONE_WORLD" not in _md_absent
        and "没验" in _md_absent, "")
    # L56b-L56c (r1633): publishing REJECT without its null frequency reads as a finding.
    _md_nc = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                         "evidence_cutoff": "2026-11-12",
                         "null_calibration": {"status": "ok", "reject_share": 0.9652,
                                              "not_separable_share": 0.0348, "trials": 20000,
                                              "evidence_cutoff": "2026-11-12",
                                              "bar_now": "2026-11-12"}})
    _md_nc_lag = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                             "evidence_cutoff": "2026-11-12",
                             "null_calibration": {"status": "ok", "reject_share": 0.9652,
                                                  "not_separable_share": 0.0348, "trials": 20000,
                                                  "evidence_cutoff": "2026-10-30",
                                                  "bar_now": "2026-11-12"}})
    _md_nc_absent = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                                "evidence_cutoff": "2026-11-12",
                                "null_calibration": {"status": "absent"}})
    chk("L56b null calibration: a REJECT reading prints the frequency that makes it near-empty",
        "96.5% 的输出是 REJECT" in _md_nc and "3.5% 是 NOT-SEPARABLE" in _md_nc
        and "答不了" not in _md_nc, "")
    chk("L56c null calibration: a calibration on another bar is named, not read as today's",
        "2026-10-30" in _md_nc_lag and "别把频率当今天的" in _md_nc_lag
        and "别把频率当今天的" not in _md_nc, "")
    chk("L56d null calibration: an absent face reads 'cannot answer here', never a pass",
        "答不了" in _md_nc_absent and "96.5%" not in _md_nc_absent, "")
    # L56d2-L56d4 (r1644): the width itself is the x of a line continued past its last
    # measured arm. The read-back face prices the point it never saw -- three states.
    _md_fx_bad = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                             "evidence_cutoff": "2026-11-12",
                             "floor_extrapolation": {"present": True, "verdict": "REFUTED",
                                                     "buffer_k": 0.3, "predicted_pp": 0.227,
                                                     "observed_pp": 0.318, "gap_pp": 0.091,
                                                     "tolerance_pp": 0.077}})
    _md_fx_ok = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                            "evidence_cutoff": "2026-11-12",
                            "floor_extrapolation": {"present": True, "verdict": "HOLDS",
                                                    "buffer_k": 0.3, "predicted_pp": 0.227,
                                                    "observed_pp": 0.201, "gap_pp": -0.026,
                                                    "tolerance_pp": 0.077}})
    _md_fx_absent = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                                "evidence_cutoff": "2026-11-12",
                                "floor_extrapolation": {"present": False, "verdict": None,
                                                        "detail": "read-back face absent"}})
    chk("L56d2 width floor: a refuted extrapolation says so with its gap and tolerance",
        "REFUTED" in _md_fx_bad and "0.091" in _md_fx_bad and "0.077" in _md_fx_bad, "")
    chk("L56d3 width floor: a line that holds its point is not printed as refuted",
        "外推点落在线上" in _md_fx_ok and "REFUTED" not in _md_fx_ok, "")
    chk("L56d4 width floor: an untested extrapolation reads 'nobody tested', never 'holds'",
        "没人测过" in _md_fx_absent and "REFUTED" not in _md_fx_absent, "")
    # L56e-L56g (r1637): a frequency says the label is cheap, not which arm it is cheap about.
    _md_sf = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                         "evidence_cutoff": "2026-11-12",
                         "signflip": {"status": "ok", "n_reject": 4, "n_reject_standing": 3,
                                      "standing": ["cost20", "cost40", "buffer_k05_cost20"],
                                      "overturned": ["buffer_k40", "cost0", "cost05"],
                                      "overstated": ["buffer_k40"],
                                      "understated": ["cost0", "cost05"],
                                      "evidence_cutoff": "2026-11-12",
                                      "bar_now": "2026-11-12"}})
    _md_sf_lag = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                             "evidence_cutoff": "2026-11-12",
                             "signflip": {"status": "ok", "n_reject": 4, "n_reject_standing": 3,
                                          "standing": ["cost20"], "overturned": [],
                                          "evidence_cutoff": "2026-10-30",
                                          "bar_now": "2026-11-12"}})
    _md_sf_absent = _render_fc({"verdict": "ONE_WORLD", "arms": 11, "panels": ["deadbeef"],
                                "evidence_cutoff": "2026-11-12",
                                "signflip": {"status": "absent"}})
    chk("L56e sign flip: the page says which of the printed REJECTs survive their own cells",
        _md_sf.count("4 个 REJECT 里有 3 个站得住") == 1 and "cost20" in _md_sf
        and "判词说重了的" in _md_sf and "buffer_k40" in _md_sf
        and "判词说轻了的" in _md_sf and "cost05" in _md_sf, "")
    chk("L56f sign flip: a flip on another bar is named, and an absent face reads 'cannot answer'",
        "别把它当今天的读数" in _md_sf_lag and "别把它当今天的读数" not in _md_sf
        and "这些判词里哪些站得住" in _md_sf_absent and "REJECT 里有" not in _md_sf_absent, "")

    # L57-L59 (r1185): the page used to answer "same priced bar = True" without ever printing
    # which day any of the three papers was priced on. A reader told "different" must be able
    # to see WHICH paper is stale, so all three days are printed and the three states read
    # differently -- an unknown must never borrow the wording of agreement.
    def _render_pf(pf):
        _p, _ = build(with_stress=False)
        _p["priced_faces"] = pf
        return render_md(_p)

    _md_same = _render_pf({"verdict": "SAME_DAY", "same_day": True, "missing": [],
                           "detail": "all three papers priced the 2026-10-30 bar",
                           "faces": {"card": "2026-10-30", "ticket": "2026-10-30",
                                     "page": "2026-10-30"}})
    _md_split = _render_pf({"verdict": "DIFFERENT_DAYS", "same_day": False, "missing": [],
                            "detail": "priced on different bars",
                            "faces": {"card": "2026-10-30", "ticket": "2026-10-30",
                                      "page": "2026-10-29"}})
    _md_unknown = _render_pf({"verdict": "UNKNOWN", "same_day": False, "missing": ["ticket"],
                              "detail": "no pricing day on: ticket",
                              "faces": {"card": "2026-10-30", "ticket": None,
                                        "page": "2026-10-30"}})
    # the section HEADING asks "are these three the same day" and therefore literally
    # contains the string 不是同一天, so every assertion anchors on the BOLDED verdict.
    chk("L57 priced days: all three papers print their own day and read 'same day'",
        "**同一天。**" in _md_same and _md_same.count("2026-10-30") >= 3
        and "**不是同一天。**" not in _md_same, "")
    chk("L58 priced days: a stale paper is named, not just denied",
        "**不是同一天。**" in _md_split and "本页 2026-10-29" in _md_split
        and "**同一天。**" not in _md_split, "")
    chk("L59 priced days: a paper with no day reads 'cannot tell', never agreement",
        "**无法判断。**" in _md_unknown and "**同一天。**" not in _md_unknown
        and "票据 没写" in _md_unknown, "")

    # L60-L62 (r1189): the page told the reader how much of the headline is cash lending
    # and how big the book is, but never where in the DAY the money accrues. The split
    # must be quoted verbatim from the artifact (not recomputed here), the three states
    # must read differently, and a broken face must print no numbers at all.
    def _render_legs(ls):
        _p, _ = build(with_stress=False)
        _p["leg_split"] = ls
        return render_md(_p)

    _legs_ok = {"status": "ok", "artifact": LEGS_JSON, "evidence_cutoff": "2026-10-30",
                "execution": "decide at close -> fill at next open",
                "arms": {"production": {"buckets_pp_per_year": {"plain": 9.83, "overnight": 0.16,
                                                                "intraday": -0.64, "toll": -1.15},
                                        "total_log_pp": 8.21,
                                        "plain_carry_pp_per_year": 9.83,
                                        "fill_bar_drag_pp_per_year": -1.62,
                                        "fill_bars": 83, "plain_bars": 1569},
                         "control_ew": {"buckets_pp_per_year": {"plain": 6.20}}}}
    _md_legs = _render_legs(_legs_ok)
    chk("L60 leg split: the four buckets and the fill-bar count reach the page verbatim",
        all(s in _md_legs for s in ("+9.83", "+0.16", "-0.64", "-1.15", "1569", "83")), "")
    chk("L61 leg split: a book that earns on quiet bars says so in one sentence",
        "什么都没发生" in _md_legs and "拖累 1.62" in _md_legs, "")
    _md_legs_gone = _render_legs({"status": "absent", "artifact": LEGS_JSON, "arms": {}})
    _md_legs_broken = _render_legs({"status": "broken", "artifact": LEGS_JSON,
                                    "detail": "production: buckets sum 5.000 != published 0.000",
                                    "arms": {}})
    chk("L62 leg split: absent or broken prints 'cannot verify' and no bucket numbers",
        "无法核验" in _md_legs_gone and "无法核验" in _md_legs_broken
        and "+9.83" not in _md_legs_gone and "+9.83" not in _md_legs_broken, "")

    # L63-L65 (r1191): the ticket started printing "whose CAGR is this" at r1190 while the
    # page -- the face the CEO opens -- answered with an unsourced headline. The page must
    # quote the published reading (never re-derive it here), the two deletion arms must
    # reach it with their own money, and a face that could not reproduce the engine equity
    # must print no numbers at all.
    def _render_conc(cc):
        _p, _ = build(with_stress=False)
        _p["concentration"] = cc
        return render_md(_p)

    _conc_ok = {"status": "ok", "artifact": CONC_JSON, "evidence_cutoff": "2026-10-30",
                "verdict": "BROAD|SURVIVES_WITHOUT_TOP3", "top3_share": 0.2205,
                "hhi": 0.0241, "names_negative": 69, "names_above_1pct": 41,
                "distinct_names": 189,
                "top": [{"symbol": "159934", "name": "黄金ETF", "share": 0.0752}],
                "baseline": {"cagr": 0.096, "sharpe": 0.99, "maxdd": -0.1177},
                "top_k_out": {"k": 3, "delta_cagr_pp": -1.99,
                              "stats": {"full": {"cagr": 0.0761, "sharpe": 0.809,
                                                 "maxdd": -0.1868}}},
                "sleeve": {"class": "商品", "symbols_removed": 41, "delta_cagr_pp": -3.71,
                           "stats": {"full": {"cagr": 0.0589, "sharpe": 0.64,
                                              "maxdd": -0.223}}}}
    _md_conc = _render_conc(_conc_ok)
    chk("L63 concentration: the reader's own numbers reach the page (top3 share, both deletions)",
        all(s in _md_conc for s in ("22.1%", "黄金ETF", "7.5%", "-1.99pp", "-3.71pp",
                                    "BROAD · SURVIVES_WITHOUT_TOP3")), "")
    chk("L64 concentration: the sleeve arm states that the paying leg is also the cushion",
        "抗回撤" in _md_conc and "-22.3%" in _md_conc and "+-22.3" not in _md_conc, "")
    _md_conc_absent = _render_conc({"status": "absent", "artifact": CONC_JSON,
                                    "sentence": None, "verdict": None})
    _md_conc_broken = _render_conc({"status": "no_identity", "artifact": CONC_JSON,
                                    "sentence": None, "verdict": None})
    # r1784: the bare token "22.1%" is not a judge. The vehicle section prints
    # "IM 一手占 122.1%", and a substring test reads that as the concentration
    # share, so this leg went red on a page that was telling the truth (r1744
    # family: judge by the label the reader reads, not by a bare literal).
    # "无法核验" still has to be there, and the labelled row must not be.
    chk("L65 concentration: absent or a broken identity prints 'cannot verify' and no numbers",
        "无法核验" in _md_conc_absent and "无法核验" in _md_conc_broken
        and "前三名合计" not in _md_conc_absent
        and "前三名合计" not in _md_conc_broken, "")

    # L66-L68 (r1193): the concentration section tells the reader the whole commodity
    # sleeve pays for the drawdown, and the reader's next question is "so should we gate
    # it?". r1192 measured that and answered on the card; the page has to answer too --
    # quoting the reader's rows, and reading each gate's failure mode off its own numbers
    # (a draft of this text said "both hard gates lose to their placebo" about an arm
    # that beat it by 2.43pp, which is why the sentence is generated, not written).
    def _render_sleeve(sg):
        _p, _ = build(with_stress=False)
        _p["sleeve_gate"] = sg
        return render_md(_p)

    _sg_ok = {"status": "ok", "artifact": SLEEVE_JSON, "evidence_cutoff": "2026-10-30",
              "verdict": "NO_GATE", "book": {"decisions": 83},
              "criteria": {"min_dd_gain_pp": 1.0, "cagr_keep": 0.95,
                           "placebo_dd_edge_pp": 0.5, "placebo_cagr_edge_pp": 0.5},
              "gates": [
                  {"name": "trend", "off_decisions": 20, "off_share": 0.241,
                   "delta_cagr_pp": -0.32, "delta_maxdd_pp": -2.77,
                   "dd_gain_pp": -2.77, "cagr_keep": 0.9667,
                   "placebo_dd_edge_pp": -1.03, "placebo_cagr_edge_pp": -1.41,
                   "beats_placebo": False, "verdict": "NO_GATE", "why": "no_gain_vs_baseline"},
                  {"name": "vol", "off_decisions": 25, "off_share": 0.3012,
                   "delta_cagr_pp": 0.02, "delta_maxdd_pp": 0.86,
                   "dd_gain_pp": 0.86, "cagr_keep": 1.0021,
                   "placebo_dd_edge_pp": 5.0, "placebo_cagr_edge_pp": 2.92,
                   "beats_placebo": True, "verdict": "NO_GATE", "why": "short_of_bar"},
                  {"name": "drawdown", "off_decisions": 13, "off_share": 0.1566,
                   "delta_cagr_pp": -0.18, "delta_maxdd_pp": -1.27,
                   "dd_gain_pp": -1.27, "cagr_keep": 0.9813,
                   "placebo_dd_edge_pp": 2.43, "placebo_cagr_edge_pp": 2.0,
                   "beats_placebo": True, "verdict": "NO_GATE", "why": "no_gain_vs_baseline"}],
              "closest": {"name": "vol", "dd_gain_pp": 0.86, "placebo_dd_edge_pp": 5.0}}
    _md_sg = _render_sleeve(_sg_ok)
    chk("L66 sleeve gate: every arm's dose and both deltas reach the page from the reader",
        all(s in _md_sg for s in ("20/83", "25/83", "13/83", "24.1%", "30.1%", "15.7%",
                                  "+0.86pp", "-2.77pp", "-1.27pp", "NO_GATE")), "")
    chk("L67 sleeve gate: the near miss is named as a re-test candidate, not a re-threshold",
        "波动门" in _md_sg and "1.0pp" in _md_sg and "+5.00pp" in _md_sg
        and "跑到达标为止" in _md_sg, "")
    chk("L68 sleeve gate: each failure mode comes from the row's own 'why', not from prose",
        "有 **2 条**门（趋势、回撤）" in _md_sg
        and "其中 **趋势** 连自己的安慰剂也赢不了" in _md_sg
        and "回撤 连自己的安慰剂" not in _md_sg, "")
    _md_sg_gone = _render_sleeve({"status": "absent", "artifact": SLEEVE_JSON,
                                  "sentence": None, "verdict": None})
    _md_sg_broken = _render_sleeve({"status": "no_identity", "artifact": SLEEVE_JSON,
                                    "sentence": None, "verdict": None})
    chk("L69 sleeve gate: absent or an identity failure reads 'cannot verify' and no gate table",
        "无法核验" in _md_sg_gone and "无法核验" in _md_sg_broken
        and "| 门 |" not in _md_sg_gone and "| 门 |" not in _md_sg_broken
        and "20/83" not in _md_sg_gone and "20/83" not in _md_sg_broken, "")

    # L70-L72 (r1197): r1196 proved the vol overlay is average exposure, not timing -- and
    # filed it in a research note. The page is what the CEO opens, and it was still telling
    # him the book shrinks with no hint that shrinking buys no skill. The page must quote
    # the reader (never re-derive), name the matched-average control instead of comparing
    # against a full book (any de-lever "reduces drawdown" against full), and print nothing
    # at all when the artifact is missing or its identity gate failed.
    def _render_et(et):
        _p, _ = build(with_stress=False)
        _p["exposure_timing"] = et
        return render_md(_p)

    _et_ok = {"status": "ok", "artifact": EXPOSURE_JSON, "evidence_cutoff": "2026-10-30",
              "bars": 1653, "decisions": 83,
              "identity": {"gap": 0.0, "tol": 1e-12},
              "exposure": {"mean_engine_scale": 0.7073, "delevered_decision_share": 0.879},
              "arms": {"production": {"cagr": 0.0912, "sharpe": 0.955, "maxdd": -0.1326,
                                      "mean_exposure": 0.7073},
                       "full": {"cagr": 0.1321, "sharpe": 0.921, "maxdd": -0.1629,
                                "mean_exposure": 1.0},
                       "constant": {"cagr": 0.1003, "sharpe": 0.974, "maxdd": -0.1154,
                                    "mean_exposure": 0.7073}},
              "placebo": {"n": 20, "cagr_mean": 0.098},
              "verdict": {"state": "AVERAGE_EXPOSURE_ONLY", "timing_pp": -0.91,
                          "placebo_p05_pp": -1.9, "placebo_p95_pp": 0.88,
                          "de_risking_pp": -3.18},
              "sentence": "production 9.12% vs a constant book 10.03%"}
    _md_et = _render_et(_et_ok)
    chk("L70 exposure timing: the reader's own numbers reach the page",
        all(s in _md_et for s in ("9.12%", "10.03%", "-0.91pp", "-1.90", "+0.88pp",
                                  "20 条安慰剂", "AVERAGE_EXPOSURE_ONLY", "87.9%", "70.7%")),
        "")
    chk("L71 exposure timing: the control is a matched-average book, and the cost of "
        "de-risking is printed",
        "同样的平均仓位" in _md_et and "-3.18pp" in _md_et
        and "和满仓比" in _md_et and "-0.1629" not in _md_et, "")
    _md_et_gone = _render_et({"status": "absent", "artifact": EXPOSURE_JSON, "sentence": None})
    _md_et_broken = _render_et({"status": "no_identity", "artifact": EXPOSURE_JSON,
                                "sentence": None})
    chk("L72 exposure timing: absent or a failed identity gate reads 'cannot verify' "
        "and prints no arithmetic",
        "无法核验" in _md_et_gone and "无法核验" in _md_et_broken
        and "-3.18pp" not in _md_et_gone and "-3.18pp" not in _md_et_broken
        and "AVERAGE_EXPOSURE_ONLY" not in _md_et_gone
        and "AVERAGE_EXPOSURE_ONLY" not in _md_et_broken, "")

    # r1198: the cost assumption under every published number -----------------------
    def _render_ct(ct):
        _p, _ = build(with_stress=False)
        _p["cost_tape"] = ct
        return render_md(_p)
    _ct_ok = {"status": "ok", "artifact": COST_JSON, "evidence_cutoff": "2026-10-30",
              "verdict": "CONSERVATIVE | SURVIVES", "assumed_bp": 10.0, "measured_bp": 5.9,
              "ratio_vs_assumed": 0.589,
              "arms": {"assumed_10bp": {"cagr": 0.096, "sharpe": 0.99, "maxdd": -0.1177},
                       "measured": {"cagr": 0.1011, "sharpe": 1.037, "maxdd": -0.1137},
                       "upper_p75": {"cagr": 0.0972, "sharpe": 1.001, "maxdd": -0.1168}},
              "tape": {"n_traded_names": 189, "median_name_p50_bp": 13.2,
                       "widest_traded": [{"symbol": "159967", "p50_bp": 31.5}]},
              "control": {"passes": True, "engine_cagr": 0.096, "published_cagr": 0.096,
                          "tolerance_pp": 0.5},
              "decisions": {"priced": 83, "dropped_low_coverage": 0}}
    _md_ct = _render_ct(_ct_ok)
    chk("L73 cost tape: the measured cost, all three arms and the verdict reach the page",
        all(s in _md_ct for s in ("5.9 bp", "59%", "10.11%", "9.72%", "9.60%",
                                  "CONSERVATIVE · SURVIVES", "189", "159967")), "")
    chk("L74 cost tape: the control arm is named, and the pipe in the verdict never "
        "reaches a table cell",
        "控制臂" in _md_ct and "CONSERVATIVE | SURVIVES" not in _md_ct,
        "a raw '|' in a cell silently splits the markdown row (r1193)")
    _md_ct_gone = _render_ct({"status": "absent", "artifact": COST_JSON, "sentence": None})
    _md_ct_bad = _render_ct({"status": "no_control", "artifact": COST_JSON,
                             "sentence": None})
    def _ct_section(md):
        """Only the cost-tape block. A page-wide substring test answers a different
        question: this page also prints 5-year +5.9 bp on the repo ladder, so the
        honesty leg was red for a number that belongs to another face (r2208)."""
        head = "## 「每一分钱按 10bp 扣」"
        i = md.find(head)
        if i < 0:
            return ""
        j = md.find("\n## ", i + len(head))
        return md[i:] if j < 0 else md[i:j]

    _sec_gone = _ct_section(_md_ct_gone)
    _sec_bad = _ct_section(_md_ct_bad)
    chk("L75 cost tape: absent or a failed control arm reads 'cannot verify' and prints "
        "no arithmetic",
        "无法核验" in _sec_gone and "无法核验" in _sec_bad
        and "5.9 bp" not in _sec_gone and "5.9 bp" not in _sec_bad
        and "CONSERVATIVE" not in _sec_gone and "CONSERVATIVE" not in _sec_bad,
        "section-scoped: the page-wide 5.9 bp on the repo ladder is a different face")

    # r1203 / E321: the 60-day vol window was never tested across decision calendars ----
    def _render_vw(vw):
        _p, _ = build(with_stress=False)
        _p["vol_window"] = vw
        return render_md(_p)
    _crit = {"sharpe_gain": 0.02, "n_phases": 4, "windows": [30, 45, 60, 90, 120],
             "share_min": 0.75}
    _vw_ok = {"status": "ok", "artifact": VOLWIN_JSON, "evidence_cutoff": "2026-10-30",
              "identity_all_pass": True, "criteria": _crit,
              "verdict": {"state": "ADOPT_WINDOW", "best_window": 30,
                          "best_phases_earned": 4, "best_phases_oos_not_worse": 4,
                          "phases_tested": 4, "windows": []},
              "phase_rows": [{"phase": 0, "phase_start": "2020-01-02", "window": 60,
                              "sharpe": 0.990},
                             {"phase": 0, "phase_start": "2020-01-02", "window": 30,
                              "sharpe": 1.057},
                             {"phase": 1, "phase_start": "2020-01-09", "window": 60,
                              "sharpe": 0.939},
                             {"phase": 1, "phase_start": "2020-01-09", "window": 30,
                              "sharpe": 1.082}]}
    _md_vw = _render_vw(_vw_ok)
    _vw_pair = dict(_vw_ok)
    _vw_pair["paired"] = {"arm": 30, "control": 60,
                          "verdict": {"state": "MIXED_ACROSS_PHASES"},
                          "rows": [{"phase": 0, "status": "ok", "mean_pp": 0.83,
                                    "ci_p05_p95_pp": [-0.10, 1.92], "share_positive": 0.925},
                                   {"phase": 1, "status": "ok", "mean_pp": 1.82,
                                    "ci_p05_p95_pp": [0.75, 3.12], "share_positive": 0.999}]}
    _vw_pair["older_face"] = {"status": "ok", "w_test": 20, "control_window": 60,
                              "median_delta_pp": 1.5, "median_delta_sharpe": 0.12,
                              "share_up": 1.0, "noise_pp": 1.81, "within_noise": True}
    _md_vwp = _render_vw(_vw_pair)
    chk("L76 vol window: the reader's own numbers reach the page",
        all(_x in _md_vw for _x in ("30 日", "4/4", "0.990", "1.057", "+0.067",
                                    "有窗口赢过在册值")),
        "")
    chk("L80 vol window: the paired band and the older face's own ruler reach the page",
        all(_x in _md_vwp for _x in ("MIXED_ACROSS_PHASES", "+0.83pp", "[-0.10, +1.92]",
                                     "within noise", "1.81pp", "+1.50pp"))
        and "[-0.10, +1.92]" not in _md_vw, "")   # the CI is unique to the paired block;
    # the bare mean "+0.83pp" now also appears in the gap-history section (r1465), so it can
    # no longer serve as the evidence that the paired numbers stayed out of the plain page
    chk("L77 vol window: the adoption names the grid edge and the exposure cost, and it "
        "does not silently rewrite the shipped config",
        "网格边缘" in _md_vw and "多拿" in _md_vw and "不改出货配置" in _md_vw, "")
    _vw_inert = dict(_vw_ok)
    _vw_inert["verdict"] = {"state": "WINDOW_INERT", "best_window": 45,
                            "best_phases_earned": 0, "best_phases_oos_not_worse": 4,
                            "phases_tested": 4, "windows": []}
    chk("L78 vol window: a different verdict prints a different sentence",
        "这条轴不承重" in _render_vw(_vw_inert)
        and "有窗口赢过在册值" not in _render_vw(_vw_inert), "")
    def _vw_section(md):
        """Only the 60-day window block (r2208's rule, applied to this leg in r2474).

        A page-wide substring test answers a different question: the grid ladder printed
        right below this section shows 1.0573 for the 30-day arm, so "1.057 must not
        appear" was red for a number that belongs to another face -- the honesty branch
        was correct all along and the assertion was measuring the whole page.
        """
        i = md.find("## ")
        while i >= 0:
            j = md.find("\n## ", i + 1)
            block = md[i:] if j < 0 else md[i:j]
            if "60 日窗口" in block.split("\n", 1)[0]:
                # the edge-grid block lives under this heading as a `###` subsection and
                # prints 1.0573 for its own 30-day arm -- stop at the first sub-heading.
                k = block.find("\n### ")
                return block if k < 0 else block[:k]
            i = (j + 1) if j >= 0 else -1
        return ""

    _md_vw_gone = _render_vw({"status": "missing", "artifact": VOLWIN_JSON})
    _md_vw_drift = _render_vw({"status": "drift", "artifact": VOLWIN_JSON})
    _sec_vw_gone = _vw_section(_md_vw_gone)
    _sec_vw_drift = _vw_section(_md_vw_drift)
    chk("L79 vol window: absent or a verdict that will not recompute reads 'cannot "
        "verify' and prints no arithmetic",
        _sec_vw_gone and _sec_vw_drift
        and "无法核验" in _sec_vw_gone and "无法核验" in _sec_vw_drift
        and "1.057" not in _sec_vw_gone and "1.057" not in _sec_vw_drift
        and "有窗口赢过在册值" not in _sec_vw_drift,
        "section-scoped: the grid ladder below prints 1.0573 of its own (r2208)")

    # r1207 / E324: the headline table is priced one bar in the future ------------------
    def _render_lk(lk):
        _p, _ = build(with_stress=False)
        _p["lookahead"] = lk
        return render_md(_p)
    _lk_ok = {"status": "ok", "artifact": LOOKAHEAD_JSON, "evidence_cutoff": "2026-10-30",
              "verdict": {"state": "LOOKAHEAD_PRESENT", "gap_pp_per_year": 1.14},
              "arms": {"published": {"cagr_pp": 9.60, "maxdd_pp": -11.77},
                       "causal": {"cagr_pp": 8.46, "maxdd_pp": -16.56},
                       "ledger_no_carry": {"cagr_pp": 8.53},
                       "ledger_carry": {"cagr_pp": 9.12}},
              "decomposition": {"price_of_the_one_bar_pp": 1.14, "mark_basis_pp": -0.07,
                                "carry_pp": 0.59},
              "lag_ladder": [{"lag": -2, "cagr_pp": 15.98}, {"lag": -1, "cagr_pp": 12.46},
                             {"lag": 0, "cagr_pp": 9.60}, {"lag": 1, "cagr_pp": 8.46},
                             {"lag": 5, "cagr_pp": 7.39}, {"lag": 20, "cagr_pp": 5.09}],
              "affected_faces": 33}
    _md_lk = _render_lk(_lk_ok)
    chk("L81 look-ahead: both numbers, the one-bar price and the ladder reach the page",
        all(_x in _md_lk for _x in ("9.60%", "8.46%", "1.14 pp", "-16.56%",
                                    "-2:+15.98", "+20:+5.09", "8.53%", "9.12%")), "")
    _lk_lines = "\n".join(lookahead_block(_lk_ok))
    chk("L82 look-ahead: the page names the causal ledger as the cross-check and "
        "the affected face count, and its own lines print no table-breaking pipe",
        "同一本书" in _lk_lines and "33" in _lk_lines and "|" not in _lk_lines, "")
    _md_lk_gone = _render_lk({"status": "missing", "artifact": LOOKAHEAD_JSON})
    _md_lk_drift = _render_lk({"status": "drift", "artifact": LOOKAHEAD_JSON})
    chk("L83 look-ahead: absent or a face whose rows no longer recompute reads 'cannot "
        "verify' and prints no arithmetic",
        "无法核验" in _md_lk_gone and "无法核验" in _md_lk_drift
        and "1.14 pp" not in _md_lk_gone and "1.14 pp" not in _md_lk_drift
        and "含一根 bar 的未来" not in _md_lk_drift, "")
    _lk_within = dict(_lk_ok)
    _lk_within["verdict"] = {"state": "WITHIN_TOL", "gap_pp_per_year": 0.05}
    chk("L84 look-ahead: a different verdict prints a different sentence",
        "时点差在容差内" in _render_lk(_lk_within)
        and "含一根 bar 的未来" not in _render_lk(_lk_within), "")

    # r1211: a point CAGR is one path through one history ------------------------------
    def _render_env(env):
        _p, _ = build(with_stress=False)
        _p["envelope"] = env
        return render_md(_p)
    _env_ok = {"status": "ok", "artifact": ENVELOPE_JSON, "evidence_cutoff": "2026-10-30",
               "block": 20, "n_resamples": 2000, "bars": 1652,
               "cagr": {"5": 0.0315, "50": 0.0956, "95": 0.1633},
               "maxdd": {"5": -0.2095, "50": -0.1323, "95": -0.0890},
               "sharpe": {"5": 0.364, "50": 0.974, "95": 1.589},
               "point": {"cagr": 0.096, "sharpe": 0.99, "maxdd": -0.1177},
               "point_pctile": {"cagr": 50.3, "sharpe": 51.6, "maxdd": 66.1},
               "shares": {"cagr_le_zero": 0.004, "maxdd_le_line": 0.064, "n_resamples": 2000},
               "reconciliation": "same_object"}
    _md_env = _render_env(_env_ok)
    chk("L85 envelope: the spread, the losing share and the drawdown-break share reach "
        "the page beside the point estimate",
        all(_x in _md_env for _x in ("3.15%", "9.56%", "16.33%", "-20.95%",
                                     "0.4%", "6.4%", "50.3")), "")
    _env_lines = "\n".join(envelope_block(_env_ok))
    _tbl = [ln for ln in envelope_block(_env_ok) if ln.startswith("|")]
    chk("L86 envelope: the page says the point estimate is a TYPICAL path, and its table "
        "is a well-formed header + separator + three rows",
        "典型" in _env_lines and "块长 20" in _env_lines and len(_tbl) == 5
        and all(ln.count("|") == 4 for ln in _tbl), str(len(_tbl)))
    # r1850: these two were asserted against the WHOLE rendered page, so any other section
    # that happened to print 23.15% made "3.15% not in page" fail without one envelope
    # percentile being printed -- the substring was the reader's, not the page's. The
    # question is what the envelope block itself says, so ask that block.
    _env_gone_txt = "\n".join(envelope_block({"status": "missing", "artifact": ENVELOPE_JSON}))
    _env_drift_txt = "\n".join(envelope_block({"status": "drift", "artifact": ENVELOPE_JSON}))
    chk("L87 envelope: absent or a face whose rows no longer recompute reads 'cannot "
        "verify' and prints no percentiles",
        "无法核验" in _env_gone_txt and "无法核验" in _env_drift_txt
        and "3.15%" not in _env_gone_txt and "16.33%" not in _env_drift_txt, "")
    _env_foreign = dict(_env_ok)
    _env_foreign["reconciliation"] = "different_object"
    chk("L88 envelope: a face describing another book is flagged BEFORE its numbers",
        "不是" in "\n".join(envelope_block(_env_foreign))
        and "different_object" in "\n".join(envelope_block(_env_foreign)), "")

    # r1212 / E328: the grid pushed below its old floor ----------------------------------
    _ve_ok = {"status": "ok", "artifact": VOLWIN_EDGE_JSON, "evidence_cutoff": "2026-10-30",
              "identity_all_pass": True, "published_window_stays": True,
              "criteria": {"windows": [5, 10, 15, 20, 25, 30, 60]},
              "edge": {"state": "EDGE_AT_FLOOR", "best_window": 20,
                       "best_mean_sharpe": 1.1113, "floor_window": 20,
                       "inactive_windows": [5, 10, 15],
                       "shipped": {"window": 60, "mean_sharpe": 0.9908},
                       "curve": [{"window": 20, "mean_sharpe": 1.1113},
                                 {"window": 25, "mean_sharpe": 1.1082},
                                 {"window": 30, "mean_sharpe": 1.0815},
                                 {"window": 60, "mean_sharpe": 0.9908}]},
              "verdict": {"state": "ADOPT_WINDOW"}, "paired": {"rows": [
                  {"phase": 0, "status": "ok", "mean_pp": 1.56,
                   "ci_p05_p95_pp": [0.4, 3.06], "share_positive": 0.987}],
                  "verdict": {"state": "MIXED_ACROSS_PHASES"}}}
    _md_ve = "\n".join(vol_window_edge_block(_ve_ok))
    chk("L89 window grid floor: the winner, the floor and the switched-off windows reach "
        "the page", all(_x in _md_ve for _x in ("20 日", "1.1113", "0.9908",
                                               "5d", "15d",
                                               "覆盖被关掉", "还在最边上")), "")
    chk("L90 window grid floor: the page says how many bars the engine needs before it "
        "will estimate at all, rather than calling the floor a tuned value",
        "最少" in _md_ve or "至少" in _md_ve, "")
    _ve_gone = {"status": "missing", "artifact": VOLWIN_EDGE_JSON}
    _ve_drift = {"status": "drift", "artifact": VOLWIN_EDGE_JSON,
                 "edge": {"state": "INTERIOR", "best_window": 20,
                          "best_mean_sharpe": 1.1113}}
    _md_ve_gone = "\n".join(vol_window_edge_block(_ve_gone))
    _md_ve_drift = "\n".join(vol_window_edge_block(_ve_drift))
    chk("L91 window grid floor: absent or drifted reads 'cannot verify' and prints no "
        "winner", "没法回答" in _md_ve_gone and "没法回答" in _md_ve_drift
        and "1.1113" not in _md_ve_gone and "1.1113" not in _md_ve_drift, "")
    _ve_interior = dict(_ve_ok)
    _ve_interior["edge"] = dict(_ve_ok["edge"], state="INTERIOR", inactive_windows=[])
    _md_ve_int = "\n".join(vol_window_edge_block(_ve_interior))
    chk("L92 window grid floor: a different position prints a different sentence and stops "
        "blaming the estimator", "拐弯" in _md_ve_int and "覆盖被关掉" not in _md_ve_int, "")

    # L93-L95 (r1216): the table's first row printed the ticket's own 683-bar return under a
    # 全窗 header. The block must read the face (not the numbers), say which window each cell
    # holds, and print "no row" -- never the short-window number -- when the face is absent
    # or its identity arm failed.
    _wl_ok = {"status": "ok", "artifact": WINDOW_LABEL_JSON, "evidence_cutoff": "2026-10-30",
              "verdict": {"state": "ROW_LABELED_BY_WINDOW", "gap_pp": 5.07},
              "rows": {"printed_under_full_header": {"cagr_pp": 12.78, "bars": 683},
                       "same_book_full_window": {"cagr_pp": 7.71, "bars": 1525}},
              "table_row": {"full": {"cagr_pct": 7.71, "sharpe": 1.34, "maxdd_pct": -5.78},
                            "oos": {"cagr_pct": 12.78, "sharpe": 1.73, "maxdd_pct": -5.78},
                            "full_window_bars": 1525, "short_window_bars": 683}}
    _md_wl_ok = "\n".join(window_label_block(_wl_ok))
    chk("L93 window label: the block prints both windows and their bar counts",
        "7.71" in _md_wl_ok and "12.78" in _md_wl_ok and "1525" in _md_wl_ok
        and "683" in _md_wl_ok and "5.07" in _md_wl_ok, "")
    _md_wl_gone = "\n".join(window_label_block({"status": "missing", "artifact": WINDOW_LABEL_JSON}))
    _md_wl_bad = "\n".join(window_label_block(
        {"status": "ok", "artifact": WINDOW_LABEL_JSON,
         "verdict": {"state": "IDENTITY_FAILED", "why": "identity arm drifted"},
         "rows": _wl_ok["rows"], "table_row": None}))
    chk("L94 window label: absent or identity-failed prints no window number at all",
        "7.71" not in _md_wl_gone and "7.71" not in _md_wl_bad
        and "12.78" not in _md_wl_gone and "12.78" not in _md_wl_bad, "")
    _p_wl, _ = build(with_stress=False, window_label=_wl_ok)
    _p_wl["window_label"] = _wl_ok
    _md_page_ok = render_md(_p_wl)
    _first_row = [ln for ln in _md_page_ok.splitlines()
                  if ln.startswith("| 5 名·可执行单口径")]
    chk("L95 window label: the table row itself carries the full window in the full column",
        bool(_first_row) and "7.71%" in _first_row[0] and "12.78%" in _first_row[0]
        and _first_row[0].index("7.71%") < _first_row[0].index("12.78%"), _first_row[0][:80])

    _wl_mid = {"status": "ok", "artifact": WINDOW_LABEL_JSON,
               "evidence_cutoff": "2026-10-30",
               "verdict": {"state": "ROW_LABELED_BY_WINDOW", "gap_pp": 5.07},
               "rows": _wl_ok["rows"],
               "table_row": dict(_wl_ok["table_row"],
                                 **{"is": {"cagr_pct": 3.71, "sharpe": 0.90,
                                          "maxdd_pct": -3.97},
                                    "middle_window_bars": 842})}
    _p_wl2, _ = build(with_stress=False, window_label=_wl_mid)
    _p_wl2["window_label"] = _wl_mid
    _md_wl2 = render_md(_p_wl2)
    _row2 = [ln for ln in _md_wl2.splitlines()
             if ln.startswith("| 5 \u540d")]
    chk("L96 window label: the middle window reaches the middle column when the face "
        "publishes it", bool(_row2) and "3.71%" in _row2[0]
        and _row2[0].index("7.71%") < _row2[0].index("3.71%")
        and _row2[0].index("3.71%") < _row2[0].index("12.78%"), _row2[0][:80] if _row2 else "")
    # L97: the legend is a function of the table, not of the last round. Build one page
    # whose first row has no middle cell (a dash must appear AND be explained) and one
    # whose row is complete (no dash -> no legend).
    _LEGEND = "\u8be5\u53e3\u5f84\u8fd9\u4e00\u683c"
    _p_leg, _ = build(with_stress=False)
    _p_leg["window_label"] = _wl_mid
    _row0 = next(iter(_p_leg["backtest_band"]))
    _p_leg["backtest_band"][_row0].pop("is", None)
    _md_leg_dash = render_md(_p_leg)
    _p_leg2, _ = build(with_stress=False)
    _p_leg2["window_label"] = _wl_mid
    _md_leg_full = render_md(_p_leg2)
    chk("L97 window label: a dash on the table brings its legend, and a table with no "
        "dash carries no legend",
        _LEGEND in _md_leg_dash and _LEGEND not in _md_leg_full, "")
    chk("L98 window label: the block names the middle window and the bars that tile "
        "the full one", "842" in _md_wl2 and "1525" in _md_wl2
        and "3.71" in "\n".join(window_label_block(_wl_mid)), "")
    # r1224 / E341: the reader is told to size off the declared arm ------------------------
    def _render_cr(cr):
        _p, _ = build(with_stress=False)
        _p["causal_rebuild"] = cr
        return render_md(_p)
    _cr_ok = {"status": "ok", "artifact": CAUSAL_REBUILD_JSON, "evidence_cutoff": "2026-10-30",
              "criteria": {"recovery_min_pp": 0.57},
              "verdict": {"state": "IRRECOVERABLE", "declared_cagr": 0.0846,
                          "best_recovered_pp": 0.07,
                          "arms": [{"arm": "smooth_k2", "recovered_pp": 0.07, "phase_wins": 3},
                                   {"arm": "smooth_k4", "recovered_pp": -0.71, "phase_wins": 2}]},
              "decomposition": {"total_pp": 0.07, "signal_pp": 0.06, "cost_pp": 0.01,
                                "turnover_declared": 0.953, "turnover_arm": 0.942},
              "audits": {"A3_rank_causality": {"ok": True}, "A4_factor_source": {"ok": True},
                         "A5_lags": {"ok": True}}}
    _md_cr = _render_cr(_cr_ok)
    chk("L99 causal rebuild: the page names the tested gap, the recovery that failed the "
        "line and where it came from (signal vs commission)",
        all(_x in _md_cr for _x in ("8.46", "+0.07", "0.57", "0.06", "0.01", "3/4")), "")
    _cr_bad = dict(_cr_ok)
    _cr_bad["audits"] = {"A3_rank_causality": {"ok": True}, "A4_factor_source": {"ok": False},
                         "A5_lags": {"ok": True}}
    chk("L100 causal rebuild: a failed mechanism audit is printed as a failure, never as a "
        "clean negative result",
        "有不过项" in "\n".join(causal_rebuild_block(_cr_bad)), "")
    _cr_gone = "\n".join(causal_rebuild_block({"status": "absent",
                                               "artifact": CAUSAL_REBUILD_JSON}))
    _cr_drift = "\n".join(causal_rebuild_block({"status": "drifted",
                                                "artifact": CAUSAL_REBUILD_JSON}))
    chk("L101 causal rebuild: an absent or drifted face reads 'cannot verify' and prints no "
        "arithmetic",
        "无法核验" in _cr_gone and "无法核验" in _cr_drift
        and "+0.07" not in _cr_gone and "+0.07" not in _cr_drift and "|" not in _cr_gone, "")
    _cr_lines = "\n".join(causal_rebuild_block(_cr_ok))
    chk("L102 causal rebuild: the block itself prints no table-breaking pipe",
        "|" not in _cr_lines and "捡不回来" in _cr_lines, "")
    # r1226 / E26: the gap channel is priced and printed where the rebuild answer is read ----
    _gp_ok = {"status": "ok", "artifact": GAP_JSON, "evidence_cutoff": "2026-10-30",
              "criteria": {"gap_min_pp": 0.57},
              "verdict": {"state": "MIXED_ACROSS_PHASES", "declared_cagr": 0.0846,
                          "best_arm": "excl_upgap_q80", "best_gained_pp": 0.81,
                          "arms": [{"arm": "excl_upgap_q80", "gained_pp": 0.81,
                                    "phase_wins": 2, "full_span_tests_pass": True},
                                   {"arm": "gap_rank_up", "gained_pp": -10.86,
                                    "phase_wins": 0, "full_span_tests_pass": False}]},
              "gap_stats": {"median_abs_gap_bp": 23.98, "mean_abs_gap_bp": 41.48,
                            "p90_abs_gap_bp": 97.45, "entry_bars": 83,
                            "excluded_names_per_decision": {"excl_upgap_q80": 145.1}},
              "audits": {"A6_fill_time_causality": {"ok": True},
                         "A7_declared_lag": {"ok": True},
                         "A8_mask_not_rescale": {"ok": True}}}
    _gp_lines = "\n".join(gap_block(_gp_ok))
    chk("L103 gap: the block names the tested arm, its gain, the line, the phase share and "
        "how big the channel actually is",
        all(_x in _gp_lines for _x in ("8.46", "+0.81", "0.57", "2/4", "23.98", "83")), "")
    _gp_bad = dict(_gp_ok)
    _gp_bad["audits"] = {"A6_fill_time_causality": {"ok": False},
                         "A7_declared_lag": {"ok": True}, "A8_mask_not_rescale": {"ok": True}}
    chk("L104 gap: a failed fill-time audit is printed as a failure, never as a clean negative",
        "有不过项" in "\n".join(gap_block(_gp_bad)), "")
    _gp_gone = "\n".join(gap_block({"status": "absent", "artifact": GAP_JSON}))
    _gp_drift = "\n".join(gap_block({"status": "drifted", "artifact": GAP_JSON}))
    chk("L105 gap: an absent or drifted face reads 'cannot verify' and prints no arithmetic",
        "无法核验" in _gp_gone and "无法核验" in _gp_drift
        and "+0.81" not in _gp_gone and "+0.81" not in _gp_drift and "|" not in _gp_gone, "")
    # L106-L108 (r1228): E25 and E26 each had their own section; E27 never appeared and the
    # three were never added up, so the page kept inviting a fourth question. The block reads
    # the roll-up from production (one implementation) and the three states must read apart --
    # and an unreadable face must not print arithmetic at all.
    _rx_closed = research_arc_face()
    _md_closed = "\n".join(research_arc_block(_rx_closed))
    _md_open = "\n".join(research_arc_block(
        {"verdict": "OPEN_LEVER", "rows": _rx_closed.get("rows") or [],
         "levers": ["E27:k2"], "missing": [], "cutoffs": ["2026-10-30"]}))
    _md_gone = "\n".join(research_arc_block({"verdict": "CANNOT_VERIFY", "rows": [],
                                             "missing": ["E25", "E26", "E27"]}))
    chk("L106 research arc: the live faces read three-for-three and print E27",
        _rx_closed.get("verdict") in ("CLOSED", "OPEN_LEVER")
        and _rx_closed.get("faces_read") == 3
        and "NO_SLICING_EDGE" in _md_closed and "E27" in _md_closed,
        str(_rx_closed.get("verdict")))
    chk("L107 research arc: a lever is named and never printed as 'three noes'",
        "E27:k2" in _md_open and "三问皆负" not in _md_open
        and "还没被采纳" in _md_open, "")
    chk("L108 research arc: unreadable faces print no arithmetic, only the gap",
        "无从判断" in _md_gone and "|" not in _md_gone and "+0.07" not in _md_gone, "")
    # L109-L111 (r1231): the page answered "how much" and "how deep" but never "how long".
    # The wait must come from the payload (not a constant typed here), a censored entry must
    # read as still-under-water rather than 0 bars, and an unreadable face must print the gap
    # instead of a number.
    _uw = underwater_face()
    _uw_md = "\n".join(underwater_block(_uw))
    _uw_wait = (_uw.get("recovery") or {}).get("max_bars")
    chk("L109 underwater: the live face is read and the worst wait is the payload's own number",
        _uw.get("status") == "ok" and _uw_wait is not None
        and ("%d 个交易日" % int(_uw_wait)) in _uw_md
        and "这笔钱真要等多久才能回本" in _uw_md,
        "status=%s max_bars=%s" % (_uw.get("status"), _uw_wait))
    _uw_cens = {"status": "ok", "artifact": "fake", "evidence_cutoff": "2026-01-01",
                "first_bar": "2020-01-01", "last_bar": "2026-01-01", "bars": 10,
                "recovery": {"entries": 3, "max_bars": 5.0, "median_bars": 1.0,
                             "p90_bars": 2.0, "censored": 2, "censored_share": 0.6667,
                             "worst_entry": {"entry_bar": "2025-01-02 00:00:00", "bars": 5,
                                             "recovered_bar": None}},
                "underwater": {"episodes": 1, "healed": 0, "never_healed": 1, "longest": {}},
                "forward": {}}
    _uw_cens_md = "\n".join(underwater_block(_uw_cens))
    chk("L110 underwater: an entry that never healed prints 'still under water', never 0 bars",
        "仍未回本" in _uw_cens_md and "不记 0" in _uw_cens_md
        and "0 个交易日**后才回本" not in _uw_cens_md, "")
    _uw_gone = "\n".join(underwater_block({"status": "absent", "artifact": UNDERWATER_JSON}))
    _uw_drift = "\n".join(underwater_block({"status": "drifted", "artifact": UNDERWATER_JSON}))
    chk("L111 underwater: an absent or drifted face reads 'cannot answer' and prints no table",
        "无法回答" in _uw_gone and "无法回答" in _uw_drift
        and "|" not in _uw_gone and "|" not in _uw_drift, "")
    # L112-L115 (r1233): every number on the page is measured on the 2020-2026 boom. The page
    # must name the window, quote the out-of-window test from its own payload, and refuse a
    # payload whose prose disagrees with its own t statistics.
    _sw = sample_window_face()
    _sw_md = "\n".join(sample_window_block(_sw))
    _sw_uni = (_sw.get("universe") or {}).get("U_pre")
    _sw_t = max([abs(float(r.get("alpha_t") or 0.0)) for r in (_sw.get("rows") or [])] or [0.0])
    _sw_pw = _sw.get("page_window") or [None, None]
    chk("L112 sample window: the live face is read and the page names the universe and window",
        _sw.get("status") == "ok" and _sw_uni and ("%s 只" % _sw_uni) in _sw_md
        and _sw_pw[0] and ("%s 至 %s" % (_sw_pw[0], _sw_pw[1])) in _sw_md
        # the sentence must name the window THIS page lives in, never the out-of-window test
        and "**2015" not in _sw_md
        and "这些号码是从哪一段行情里长出来的" in _sw_md,
        "status=%s universe=%s page_window=%s" % (_sw.get("status"), _sw_uni, _sw_pw))
    chk("L113 sample window: the out-of-window verdict is derived from the published t, not prose",
        (_sw.get("survives") is (_sw_t >= 2.0))
        and (("过线了" in _sw_md) if _sw.get("survives") else ("分不开" in _sw_md)), "t=%.3f" % _sw_t)
    _sw_fake = dict(_sw)
    _sw_fake["rows"] = [dict((_sw.get("rows") or [{}])[0])]
    _sw_fake["rows"][0]["alpha_t"] = 3.4
    _sw_fake["survives"] = True
    _sw_fake_md = "\n".join(sample_window_block(_sw_fake))
    chk("L114 sample window: a t above 2 prints 'clears the line', never the closed sentence",
        "过线了" in _sw_fake_md and "分不开" not in _sw_fake_md, "")
    _sw_gone = "\n".join(sample_window_block({"status": "absent",
                                              "artifact": SPANNING_PRE2020_JSON}))
    _sw_drift = "\n".join(sample_window_block({"status": "drifted",
                                               "artifact": SPANNING_PRE2020_JSON}))
    chk("L115 sample window: an absent or drifted face prints no window table at all",
        "无法回答" in _sw_gone and "无法回答" in _sw_drift
        and "|" not in _sw_gone and "|" not in _sw_drift, "")
    # L115a-L115b (r1636): "fails before 2020" and "only works on post-2020 listings" are two
    # different claims. The pairing sentence must be derived from the payload's own post-period
    # block over the SAME pre-2020 names, and must vanish when that block is missing (a page
    # that always prints it would be answering a question it did not ask).
    _sw_gp = _sw.get("grid_post") or {}
    if _sw_gp.get("book_cagr") is not None:
        _sw_gp_ok = (("同一批 %s 只老票" % _sw_gp.get("universe")) in _sw_md
                     and ("%+.2f%%/年" % (100.0 * _sw_gp["book_cagr"])) in _sw_md)
    else:
        _sw_gp_ok = "同一批" not in _sw_md
    chk("L115a sample window: the same pre-2020 names are also priced after the window "
        "(sentence derived from the payload, absent when the block is missing)",
        _sw_gp_ok, "grid_post=%s" % (bool(_sw_gp),))
    _sw_nopost = dict(_sw)
    _sw_nopost.pop("grid_post", None)
    _sw_nopost_md = "\n".join(sample_window_block(_sw_nopost))
    chk("L115b sample window: without the post-period block the pairing sentence disappears",
        ("只老票" not in _sw_nopost_md and "只老票" in _sw_md)
        if _sw_gp.get("book_cagr") is not None else ("只老票" not in _sw_nopost_md), "")
    # L116-L119 (r1235): the reader must know whether he could have bought this book in 2020.
    # The page quotes the locked-universe run, its verdict sentence is chosen from the payload's
    # own rows (through the face's single implementation), a payload whose control arms drift is
    # refused rather than printed, and the book-composition sentence is the payload's number.
    _ul = universe_lock_face()
    _ul_md = "\n".join(universe_lock_block(_ul))
    _ul_ph = _ul.get("phases") or []
    _ul_decl = (((_ul.get("control") or {}).get("arms") or {}).get("declared") or {}).get(
        "published")
    chk("L116 universe lock: the live face is read and the window's own grid is quoted",
        _ul.get("status") == "ok" and _ul_ph
        and ("%.2f%%" % (100.0 * (_ul_ph[0].get("unlocked") or 0.0)) in _ul_md)
        and ("%.2f%%" % (100.0 * (_ul_ph[0].get("locked") or 0.0)) in _ul_md)
        # phase 0 is this face's own recomputation -- compare it against the control arm's
        # RECOMPUTED value (same ruler), not against the card's published headline: r1636 caught
        # the two 0.11pp apart inside a 0.5pp tolerance, which made this leg red on a face that
        # was telling the truth. The published-vs-recomputed gap is printed by the block itself.
        and _ul_decl is not None
        and abs((_ul_ph[0].get("unlocked") or 0.0) - _ul_decl) <= ((_ul.get("tol_pp") or 0.0) / 100.0)
        and (((_ul.get("control") or {}).get("arms") or {}).get("declared") or {}).get("ok"),
        "status=%s phases=%d declared=%s" % (_ul.get("status"), len(_ul_ph), _ul_decl))
    # L116b (r1636): the republish gap is printed when it exists and silent when it does not.
    _ul_gap_txt = "\n".join(universe_lock_block(_ul))
    _ul_nogap = dict(_ul, control={"arms": {"declared": {"published": _ul_ph[0].get("unlocked"),
                                                          "ok": True}}})
    _ul_nogap_txt = "\n".join(universe_lock_block(_ul_nogap))
    _ul_pub_live = (((_ul.get("control") or {}).get("arms") or {}).get("declared") or {}).get("published")
    _ul_gap_live_pp = (abs((_ul_ph[0].get("unlocked") or 0.0) - (_ul_pub_live or 0.0)) * 100.0
                       if _ul_pub_live is not None else 0.0)
    chk("L116b universe lock: a card-vs-recompute gap is printed, an exact match stays silent",
        (("卡片上同一格印的是" in _ul_gap_txt) if _ul_gap_live_pp >= 0.01 else True)
        and "卡片上同一格印的是" not in _ul_nogap_txt,
        "gap=%.3fpp" % _ul_gap_live_pp)
    _ul_fake_cost = dict(_ul, verdict="LOCK_COSTS_MONEY")
    _ul_fake_rob = dict(_ul, verdict="UNIVERSE_ROBUST")
    chk("L117 universe lock: the verdict sentence follows the payload's own verdict",
        ("要动手的钱" in "\n".join(universe_lock_block(_ul_fake_cost)))
        and ("跟票池新旧无关" in "\n".join(universe_lock_block(_ul_fake_rob)))
        and any(s in _ul_md for s in ("要动手的钱", "跟票池新旧无关", "平均为零")),
        "verdict=%s" % _ul.get("verdict"))
    _ul_gone = "\n".join(universe_lock_block({"status": "absent",
                                              "artifact": UNIVERSE_LOCK_JSON}))
    _ul_drift = "\n".join(universe_lock_block({"status": "drifted",
                                               "artifact": UNIVERSE_LOCK_JSON}))
    chk("L118 universe lock: an absent or drifted face prints no lock table at all",
        "答不了" in _ul_gone and "答不了" in _ul_drift
        and "|" not in _ul_gone and "|" not in _ul_drift, "")
    _ul_pk = _ul.get("picks") or {}
    _ul_nb = len(_ul_pk.get("book_in_force") or [])
    chk("L119 universe lock: the book-composition sentence is the payload's own number",
        bool(_ul_pk.get("pick_slots"))
        and ("%d/%d" % (_ul_pk.get("book_in_force_listed_after_lock") or 0, _ul_nb)) in _ul_md
        and ("%.1f%%" % (100.0 * (_ul_pk.get("share_listed_after_lock") or 0.0))) in _ul_md,
        "slots=%s listed_after=%s" % (_ul_pk.get("pick_slots"),
                                      _ul_pk.get("book_in_force_listed_after_lock")))
    # L120 (r1235): L116-L119 read universe_lock_block()'s own return value, so they
    # stayed 122/122 GREEN while the shipped assembly loop appended `_sw_line` -- the
    # sample-window block's last line -- once per lock line, dropping every lock line
    # from the page. A leg that reads the producer cannot testify for the consumer, so
    # this one renders the page and looks for the block the reader is promised.
    # L120b (r1670): on a Saturday the page's day is not the bar the fund list was counted
    # on, and this block printed "today's N funds" anyway. Same day keeps the word; another
    # day names the bar -- and the ladder's first row follows the same rule. The block must
    # also be called with the page's own day, or L120 below compares two different sentences.
    _ul_asof = _ul.get("evidence_cutoff")
    _ul_same_md = "\n".join(universe_lock_block(_ul, page_day=_ul_asof))
    _ul_other_md = "\n".join(universe_lock_block(_ul, page_day="2099-01-01"))
    chk("L120b universe lock: the fund list's day word names its own bar, not the reader's day",
        bool(_ul_asof)
        and (("不冻结（今天（%s））" % _ul_asof) in _ul_same_md
             and (("今天（%s）的 %s 只基金" % (_ul_asof, _ul.get("full_n"))) in _ul_same_md))
        and (("不冻结（%s）" % _ul_asof) in _ul_other_md
             and "今天" not in _ul_other_md),
        "asof=%s" % _ul_asof)
    _ul_lines = [l for l in universe_lock_block(page.get("universe_lock") or {},
                                                page_day=page.get("generated_for_date"))
                 if l.strip()]
    _ul_off = [l for l in _ul_lines if l not in md]
    chk("L120 universe lock: the block itself reaches the rendered page",
        bool(_ul_lines) and not _ul_off,
        "status=%s, %d/%d line(s) on the page"
        % ((page.get("universe_lock") or {}).get("status"),
           len(_ul_lines) - len(_ul_off), len(_ul_lines)))
    # L121-L123 (r1238): the sellability section reads two payloads. The legs pin the three
    # ways it can lie: printing a tail worth when its census no longer reproduces the totals
    # the published share was counted on (drift), printing a verdict its rows no longer say,
    # and -- the r1235 lesson repeated -- a block whose lines never reach the page.
    _sf_absent = "\n".join(sellability_block({"status": "absent",
                                              "artifact": FORCED_HOLD_JSON}))
    chk("L121 sellability: an absent or drifted face is not printed as a number",
        ("答不了" in _sf_absent)
        and ("答不了" in "\n".join(sellability_block(
            {"status": "drifted", "detail": "census"}))),
        "absent=%r" % _sf_absent[:40])
    _sf = sellability_face()
    _sf_rows_ok = (_sf.get("status") == "ok"
                   and (_sf.get("tail_total") or 0) == (_sf.get("priced_total") or 0)
                   + (_sf.get("open_at_end_total") or 0))
    chk("L122 sellability: priced + unpriced = the tail (no censored row folded into a zero)",
        _sf_rows_ok,
        "status=%s tail=%s priced=%s open_at_end=%s"
        % (_sf.get("status"), _sf.get("tail_total"), _sf.get("priced_total"),
           _sf.get("open_at_end_total")))
    _sf_lines = [l for l in sellability_block(_sf) if l.strip()]
    _sf_off = [l for l in _sf_lines if l not in md]
    chk("L123 sellability: the block itself reaches the rendered page",
        bool(_sf_lines) and not _sf_off,
        "status=%s, %d/%d line(s) on the page"
        % (_sf.get("status"), len(_sf_lines) - len(_sf_off), len(_sf_lines)))
    # L124 (r1238): the two halves are additive only because they come off the same census;
    # the combined sentence is therefore re-derived here from the two payloads (never from the
    # prose) and has to be on the page. A page that prints the halves but not their sum sends
    # the reader back to the methodology card for a number the operator page already has.
    _w_pp = ((_load(EXIT_LIQ_JSON) or {}).get("summary") or {}).get("drag_pp_mean")
    _t_pp = ((_load(FORCED_HOLD_JSON) or {}).get("summary") or {}).get("pp_mean")
    _sum_pp = (round((_w_pp or 0.0) + (_t_pp or 0.0), 4)
               if _w_pp is not None and _t_pp is not None else None)
    _sum_txt = "%+.2f pp/年" % (_sum_pp or 0.0)
    chk("L124 sellability: the combined reading is the arithmetic of the two published halves "
        "and it is printed",
        _sum_pp is not None and _sum_pp == _sf.get("combined_pp") and _sum_txt in md,
        "wait=%s tail=%s sum=%s printed=%s"
        % (_w_pp, _t_pp, _sum_pp, _sum_txt in md))
    # L125-L128 (r1239): the capital section. Same three ways to lie as the sections above --
    # an absent face printed as a number, a token that no longer follows from its own rows,
    # and lines that never reach the page -- plus the one this section exists for: a threshold
    # quoted as a constant of the strategy when its own window block says it moves.
    _cf_absent = "\n".join(capital_block({"status": "absent", "artifact": MIN_CAPITAL_JSON}))
    chk("L125 capital: an absent or drifted face is not printed as a number",
        ("答不了" in _cf_absent)
        and ("答不了" in "\n".join(capital_block({"status": "drifted", "detail": "ladder"}))),
        "absent=%r" % _cf_absent[:40])
    _cf = capital_face()
    chk("L126 capital: the two neutral points are re-derived from the published traded-leg "
        "median, not read back from the file",
        _cf.get("status") == "ok" and (_cf.get("model_nav") or 0) > 0
        and (_cf.get("real_nav") or 0) > (_cf.get("model_nav") or 0),
        "status=%s model=%s real=%s dw=%s"
        % (_cf.get("status"), _cf.get("model_nav"), _cf.get("real_nav"), _cf.get("dw_median")))
    # r1675: this leg has to build the block with the page's own day, or it compares a
    # different generation of the same sentences -- the ticket line names its bar on a
    # Saturday, so a no-day fixture would report the page as missing a line it prints.
    _cf_lines = [l for l in capital_block(_cf, page_day=page.get("generated_for_date"))
                 if l.strip()]
    _cf_off = [l for l in _cf_lines if l not in md]
    chk("L127 capital: the block itself reaches the rendered page",
        bool(_cf_lines) and not _cf_off,
        "status=%s, %d/%d line(s) on the page"
        % (_cf.get("status"), len(_cf_lines) - len(_cf_off), len(_cf_lines)))
    _cf_wv = _cf.get("window_verdict")
    _cf_published_txt = "**这个门槛是稳的**"
    _cf_moves_txt = "**不过它不是一个常数。**"
    chk("L128 capital: a break-even that moves across samples is not printed as a constant",
        (_cf_wv == "BREAKEVEN_WINDOW_STABLE" and _cf_published_txt in md)
        or (str(_cf_wv).startswith("BREAKEVEN_WINDOW_MOVES") and _cf_moves_txt in md
            and _cf_published_txt not in md),
        "window_verdict=%s printed_as_constant=%s" % (_cf_wv, _cf_published_txt in md))
    # r1240: the floor is a closed form in the traded leg, so it moves with the BASKET.
    # The page must print the width table, and it must SAY when the basket it priced is
    # not the basket the card ships -- a number from a 5-name book printed beside a
    # 12-name book is exactly the defect this pair of legs exists to catch.
    _cf_widths = _cf.get("widths") or []
    _cf_mm = _cf.get("width_mismatch")
    _cf_warn = [l for l in _cf_lines if "\u26a0" in l]
    chk("L129 capital: the block prints one row per width and warns only on a real mismatch",
        bool(_cf_widths)
        and all(("%d \u540d" % w.get("n_hold")) in md for w in _cf_widths)
        and ((_cf_mm is True and bool(_cf_warn)) or (_cf_mm is not True and not _cf_warn)),
        "width_verdict=%s widths=%d mismatch=%s warn_lines=%d"
        % (_cf.get("width_verdict"), len(_cf_widths), _cf_mm, len(_cf_warn)))
    _fake = {"status": "ok", "model_nav": 100000.0, "real_nav": 300000.0,
             "base_bp": 8.0, "min_fee_cny": 5.0, "dw_median": 0.09, "prop_bp": 2.5,
             "small_capital": 1e4, "small_cagr": 0.02, "small_ref_cagr": 0.08,
             "small_fee_cny": 4320.0, "big_capital": 1e6, "big_delta_pp": 0.6,
             "window_verdict": "WINDOW_UNMEASURED", "window_spread_pct": None,
             "window_tol_pct": 10.0, "windows": [],
             "width_verdict": "BREAKEVEN_WIDTH_STABLE", "width_spread_pct": 1.0,
             "width_tol_pct": 10.0, "published_path_width": 5, "delivered_n_hold": 12,
             "width_mismatch": True,
             "widths": [{"n_hold": 5, "names_median": 5.0, "dw_median": 0.09,
                         "model_nav": 100000.0, "cagr_8bp": 0.07},
                        {"n_hold": 12, "names_median": 12.0, "dw_median": 0.03,
                         "model_nav": 300000.0, "cagr_8bp": 0.06}]}
    _fake_on = [l for l in capital_block(_fake) if "\u26a0" in l]
    _fake_off_cf = dict(_fake)
    _fake_off_cf["width_mismatch"] = False
    _fake_off_cf["delivered_n_hold"] = 5
    _fake_off = [l for l in capital_block(_fake_off_cf) if "\u26a0" in l]
    chk("L130 capital: the width warning is derived from the two faces, not typed",
        len(_fake_on) == 1 and not _fake_off
        and "300000" in _fake_on[0].replace(",", ""),
        "on=%d off=%d" % (len(_fake_on), len(_fake_off)))
    # L131-L132 (r1244): the card configures 12 names, the ladder is priced on 12, and the
    # ticket a reader can place today holds 5. Prose that says "another book" is not enough:
    # the section must name the ticket's width and its OWN break-even, and when the ticket
    # cannot be read it must say so instead of quietly quoting the card's basket at a reader
    # holding another one.
    _tk_fake = dict(_fake_off_cf)
    _tk_fake.update({"ticket_n_hold": 5, "ticket_bar": "2026-10-30",
                     "ticket_model_nav": 100000.0, "published_path_width": 12})
    _tk_lines = [l for l in capital_block(_tk_fake) if "可执行单" in l]
    _tk_on = _tk_lines and ("5" in _tk_lines[0]) and ("100000" in _tk_lines[0].replace(",", ""))
    _tk_same = dict(_tk_fake)
    _tk_same.update({"ticket_n_hold": 12})
    _tk_same_lines = [l for l in capital_block(_tk_same) if "可执行单" in l]
    chk("L131 capital: the ticket's own width and its own break-even are printed, derived "
        "from the width rows (never re-typed)",
        bool(_tk_on) and bool(_tk_same_lines)
        and ("12" in _tk_same_lines[0]) and ("一致" in _tk_same_lines[0])
        and not any("\u26a0" in l for l in _tk_lines),
        "different=%r same=%r" % (_tk_lines[:1], _tk_same_lines[:1]))
    _tk_none = dict(_tk_fake)
    _tk_none.update({"ticket_n_hold": None, "ticket_model_nav": None})
    _tk_none_lines = [l for l in capital_block(_tk_none) if "可执行单" in l]
    chk("L132 capital: an unreadable ticket is printed as unmeasured, not as the card's basket",
        bool(_tk_none_lines) and "读不出来" in _tk_none_lines[0]
        and "203007" not in _tk_none_lines[0],
        "lines=%r" % (_tk_none_lines[:1],))
    # L133-L134 (r1675): the ticket is the sheet a reader can actually place, and it is
    # dated by its own bar. Read on a Saturday the page called Friday's sheet 今天 in three
    # sentences -- numbers right, suite green, wrong only to someone who knows the date.
    # Two-sided: a later page day must name the bar, the bar's own day must keep the word.
    _tk_later = "\n".join(capital_block(_tk_fake, page_day="2026-11-14"))
    _tk_own = "\n".join(capital_block(_tk_fake, page_day="2026-10-30"))
    chk("L133 capital: a later page day names the ticket's bar instead of calling it 今天",
        ("2026-10-30 那张可执行单" in _tk_later)
        and ("今天这张可执行单" not in _tk_later),
        "later=%r" % ([l for l in _tk_later.splitlines() if "可执行单" in l][:1],))
    chk("L134 capital: when the page day IS the ticket's bar the same sentence says 今天",
        ("今天这张可执行单" in _tk_own)
        and ("2026-10-30 那张可执行单" not in _tk_own),
        "own=%r" % ([l for l in _tk_own.splitlines() if "可执行单" in l][:1],))
    # ---- r1507: the second smallness constraint (whole lots) ------------------------------
    # The section above prices "is the fee model honest at this size"; one lot = 100 units
    # means a position below that is not expensive, it is unrepresentable. The page must
    # print that threshold with the number it is actually about, derive which constraint
    # bites first, and refuse a lot block that no longer recomputes from its own medians.
    _lot_cf = dict(_fake_off_cf)
    _lot_cf.update({"lot": {"median": 141916.0, "cellwise_median": 147168.0,
                            "p90": 291701.0, "units": 100, "price_median": 102.968,
                            "weight_median": 0.072556, "verdict": "LOT_IS_THE_LARGER_REQUIREMENT",
                            "compared_value": 100000.0,
                            "holdable_at": [{"capital": 1e4, "share": 0.296},
                                            {"capital": 4e5, "share": 0.992}],
                            "names_short_at_smallest": 6}})
    _lot_lines = capital_block(_lot_cf)
    _lot_txt = "\n".join(_lot_lines)
    _lot_bigger = "高于" in _lot_txt and "摆不下" in _lot_txt
    _lot_smaller_cf = dict(_lot_cf)
    _lot_smaller_cf["lot"] = dict(_lot_cf["lot"],
                                  verdict="FEE_FLOOR_IS_THE_LARGER_REQUIREMENT",
                                  median=50000.0, compared_value=100000.0)
    _lot_smaller_txt = "\n".join(capital_block(_lot_smaller_cf))
    chk("L133 lot: the page prints the whole-lot threshold, the price it comes from, and "
        "which constraint bites first -- both ways, from the verdict word",
        ("141916" in _lot_txt.replace(",", "")) and ("102.97" in _lot_txt)
        and ("一手 = 100 份" in _lot_txt) and _lot_bigger
        and ("低于" in _lot_smaller_txt) and ("先撞上的是「贵」" in _lot_smaller_txt),
        "bigger_printed=%s smaller_printed=%s"
        % (_lot_bigger, "先撞上的是「贵」" in _lot_smaller_txt))
    chk("L134 lot: the holdable table is printed row by row from the face, not summarised",
        ("| 10000 元 | 29.6%" in _lot_txt.replace(",", ""))
        and ("| 400000 元 | 99.2%" in _lot_txt.replace(",", "")),
        str([l for l in _lot_lines if l.startswith("| 1") or l.startswith("| 4")][:2]))
    # the reader must refuse a lot block whose median no longer follows from its own price
    # and weight -- otherwise the page prints a "you need this much money" nobody can
    # re-derive (r1507: the closed form is 100*price/weight, both published above it).
    _lot_bad = tempfile.mkdtemp()
    _lot_bad_json = os.path.join(_lot_bad, "mincap.json")
    with open(_lot_bad_json, "w", encoding="utf-8") as _fh:
        json.dump({"config": {"dw_median_all_legs": 0.0152, "base_bp_published": 8.0,
                              "base_bp_delivered": 10.0,
                              "schedules": [{"name": "wan2.5+5", "prop_bp": 2.5,
                                             "min_fee_cny": 5.0}],
                              "capital_grid": [1e4, 1e7],
                              "dw_mean_all_legs": 0.0152,
                              "delivered_rate_check": {"agree": True, "card_bp": 10.0,
                                                       "engine_bp": 10.0}},
                   "fee_neutral_vs_model_nav": 411184.21,
                   "fee_neutral_vs_real_nav": 1315789.47,
                   "fee_neutral_vs_delivered_nav": 328947.37,
                   "ladder": [{"schedule": "wan2.5+5", "capital": 1e4, "cagr": 0.05,
                               "ref_cagr": 0.06}],
                   "verdict": "FLOOR_BINDS_BELOW_411184_AND_MODEL_GENEROUS_ABOVE_1315789",
                   "window": {"verdict": "WINDOW_UNMEASURED", "rows": []},
                   "width": {"verdict": "WIDTH_UNMEASURED", "rows": []},
                   "lot": {"lot_nav_median": 999999.0, "price_median": 102.968,
                           "weight_median": 0.072556, "lot_units": 100,
                           "verdict": "LOT_IS_THE_LARGER_REQUIREMENT",
                           "compared_value": 328947.37}}, _fh)
    _lot_bad_face = capital_face(_lot_bad_json)
    chk("L135 lot: a lot threshold that disagrees with its own price and weight is refused",
        _lot_bad_face.get("status") == "drifted"
        and "whole-lot" in (_lot_bad_face.get("detail") or "")
        and _lot_bad_face.get("recomputed") is not None,
        "status=%s recomputed=%s" % (_lot_bad_face.get("status"),
                                     _lot_bad_face.get("recomputed")))
    # ---- r1508: the threshold is money; what that money BUYS is a second reading ---------
    # "You need 188,624 CNY" is a statement about a continuous weight path. Orders arrive
    # in whole lots, so at that money the account holds fewer names' worth of exposure --
    # which is a different book, not a cheaper one. The page must print the anchor, the
    # table behind it, and the verdict; and it must refuse a block whose own rows disagree.
    _rnd_cf = dict(_lot_cf)
    _rnd_cf.update({"rounding": {
        "verdict": "ROUNDING_EATS_A_NAME_OR_MORE", "reference_capital": 141916.0,
        "reference": {"capital": 141916.0, "names_target": 12.0, "names_effective": 7.73,
                      "under_pct": 0.355833, "residue_cny": 38197.94, "names_short": 3.0},
        "rows": [{"capital": 1e4, "names_target": 12.0, "names_effective": 4.104,
                  "names_short": 7.0, "residue_cny": 4318.78, "under_pct": 0.658},
                 {"capital": 4e5, "names_target": 12.0, "names_effective": 11.9844,
                  "names_short": 0.0, "residue_cny": 12.4, "under_pct": 0.0013}]}})
    _rnd_txt = "\n".join(capital_block(_rnd_cf))
    chk("L136 rounding: the page says how many names the lot grid actually holds, at the "
        "money the threshold names, and prints the table row by row",
        ("实际持有的是 7.73 名" in _rnd_txt) and ("目标 12.0 名" in _rnd_txt)
        and ("141916" in _rnd_txt.replace(",", ""))
        and ("| 10000 元 | 12.0 | **4.10** | 7.0 | 4319 元 | 65.8% |" in _rnd_txt)
        and ("吃掉了一整个名字以上" in _rnd_txt),
        _rnd_txt[_rnd_txt.find("整手买") if "整手买" in _rnd_txt else 0:][:120])
    _rnd_small_cf = dict(_rnd_cf)
    _rnd_small_cf["rounding"] = dict(_rnd_cf["rounding"], verdict="ROUNDING_NEGLIGIBLE")
    _rnd_small_txt = "\n".join(capital_block(_rnd_small_cf))
    chk("L137 rounding: the verdict sentence follows the token, not the paragraph",
        "可以忽略" in _rnd_small_txt and "吃掉了一整个名字以上" not in _rnd_small_txt)
    # a block that says it holds more names than it targets, or whose share does not follow
    # from its own two counts, must be refused -- printing it would put a "you hold 7.7 of
    # 12" on the page that nothing behind it supports.
    _rnd_bad_json = os.path.join(_lot_bad, "mincap_rnd.json")
    with open(_lot_bad_json, encoding="utf-8") as _fh:
        _rnd_base = json.load(_fh)
    _rnd_base["lot"] = {"lot_nav_median": 141873.0, "price_median": 102.968,
                        "weight_median": 0.072556, "lot_units": 100,
                        "verdict": "LOT_IS_THE_LARGER_REQUIREMENT",
                        "compared_value": 328947.37}
    _rnd_base["rounding"] = {"reference_capital": 141873.0,
                             "verdict": "ROUNDING_EATS_A_NAME_OR_MORE",
                             "reference": {"capital": 141873.0, "names_target": 12.0,
                                           "names_effective": 7.73, "under_pct": 0.10},
                             "rows": [{"capital": 1e4, "names_target": 12.0,
                                       "names_effective": 7.73, "under_pct": 0.10}]}
    with open(_rnd_bad_json, "w", encoding="utf-8") as _fh:
        json.dump(_rnd_base, _fh)
    _rnd_bad_face = capital_face(_rnd_bad_json)
    _rnd_bad2_json = os.path.join(_lot_bad, "mincap_rnd2.json")
    _rnd_base2 = json.loads(json.dumps(_rnd_base))
    _rnd_base2["rounding"] = {"reference_capital": 999.0,
                              "verdict": "ROUNDING_EATS_A_NAME_OR_MORE",
                              "reference": {"capital": 999.0, "names_target": 12.0,
                                            "names_effective": 7.73, "under_pct": 0.3558},
                              "rows": [{"capital": 1e4, "names_target": 12.0,
                                        "names_effective": 7.73, "under_pct": 0.3558}]}
    with open(_rnd_bad2_json, "w", encoding="utf-8") as _fh:
        json.dump(_rnd_base2, _fh)
    _rnd_bad2_face = capital_face(_rnd_bad2_json)
    chk("L138 rounding: a share that contradicts its own counts, and an anchor on a "
        "different capital than the lot threshold, are both refused",
        _rnd_bad_face.get("status") == "drifted"
        and _rnd_bad2_face.get("status") == "drifted",
        "share=%s/%s anchor=%s/%s"
        % (_rnd_bad_face.get("status"), (_rnd_bad_face.get("detail") or "")[:40],
           _rnd_bad2_face.get("status"), (_rnd_bad2_face.get("detail") or "")[:40]))
    # ---- r1246: the page prices the same cash on the ticket's three rates ----------------
    # The ticket learned to print three calibers (today's quote / its own trailing mean /
    # the ledger's window mean) in r1245; the page kept quoting one. These legs drive a
    # fixture through both readers and demand one answer -- including the case where a
    # second implementation would have printed 11,041 against the sheet's 11,039.
    _cm_dir = tempfile.mkdtemp()
    _cm_days = _sessions(_dt.date(2023, 1, 2), 300)
    _cm_pairs = [(d.isoformat(), 2.0) for d in _cm_days]
    _cm_pairs[-1] = (_cm_days[-1].isoformat(), 1.0)     # today 100bp below its own mean
    _panel(_cm_dir, "GC001", _cm_pairs)
    _cm_date = _cm_days[-1].isoformat()
    _cm_nomoney = {"evidence_cutoff": _cm_date, "cash_leg": {"mean_accrual_ann_pct": 2.10}}
    _cm_money = {"cash_amount_cny": 100000.0,
                 "spot": {"pct": 1.0, "date": _cm_date, "annual_cny": 1000.0, "quotes": 250},
                 "mean_tail": {"pct": 1.996, "annual_cny": 1996.0},
                 "window": {"pct": 2.1, "annual_cny": 2100.0},
                 "spread_vs_tail_cny": -996, "spread_vs_window_cny": -1100,
                 "fall_bp": 25.0, "verdict": "RATES_FELL"}
    _cm_tk_money = {"evidence_cutoff": _cm_date, "cash_leg": {"money": _cm_money}}
    _cmf_v = cash_money_face(100000.0, _cm_tk_money, panel_dir=_cm_dir)
    _cmf_r = cash_money_face(100000.0, _cm_nomoney, panel_dir=_cm_dir)
    _cmb_r = _cmf_r.get("block") or {}
    chk("L133 cash money: the ticket's own block is consumed verbatim, not re-rounded",
        _cmf_v.get("status") == "ok"
        and (_cmf_v.get("block") or {}).get("window", {}).get("annual_cny") == 2100.0
        and (_cmf_v.get("block") or {}).get("spot", {}).get("annual_cny") == 1000.0
        and "逐字" in (_cmf_v.get("source") or ""),
        "status=%s source=%s window=%s"
        % (_cmf_v.get("status"), _cmf_v.get("source"),
           ((_cmf_v.get("block") or {}).get("window") or {}).get("annual_cny")))
    chk("L134 cash money: with no ticket block it re-prices spot and its own mean, no window",
        _cmf_r.get("status") == "ok" and _cmb_r.get("verdict") == "RATES_FELL"
        and abs(((_cmb_r.get("spot") or {}).get("annual_cny") or 0) - 1000.0) < 1.0
        and abs(((_cmb_r.get("mean_tail") or {}).get("annual_cny") or 0) - 1996.0) < 2.0
        and (_cmb_r.get("window") is None or _cmb_r["window"].get("pct") is None)
        and "重算" in (_cmf_r.get("source") or ""),
        "status=%s verdict=%s spot=%s tail=%s window=%r"
        % (_cmf_r.get("status"), _cmb_r.get("verdict"),
           ((_cmb_r.get("spot") or {}).get("annual_cny")),
           ((_cmb_r.get("mean_tail") or {}).get("annual_cny")),
           _cmb_r.get("window")))
    _cmf_empty = cash_money_face(100000.0, _cm_nomoney, panel_dir=tempfile.mkdtemp())
    chk("L135 cash money: a missing repo panel is unmeasured, never 0",
        _cmf_empty.get("status") != "ok" and _cmf_empty.get("block") is None
        and bool(_cmf_empty.get("note")),
        "status=%s note=%s" % (_cmf_empty.get("status"), _cmf_empty.get("note")))
    _cmf_mis = cash_money_face(50000.0, _cm_tk_money, panel_dir=_cm_dir)
    chk("L136 cash money: a different pile of money does not borrow the ticket's window row",
        (_cmf_mis.get("block") or {}).get("window") is None
        or ((_cmf_mis.get("block") or {}).get("window") or {}).get("pct") is None
        and "不是同一笔钱" in (_cmf_mis.get("note") or ""),
        "note=%s window=%r" % (_cmf_mis.get("note"),
                               ((_cmf_mis.get("block") or {}).get("window"))))
    _cm_lines = "\n".join(cash_money_block(_cmf_v))
    _cm_dir2 = tempfile.mkdtemp()
    _panel(_cm_dir2, "GC001", [(d.isoformat(), 2.0) for d in _cm_days])
    _cm_flat_txt = "\n".join(cash_money_block(
        cash_money_face(100000.0, _cm_nomoney, panel_dir=_cm_dir2)))
    chk("L137 cash money: the block prints all three rows and calls a fall a fall",
        ("今天的报价" in _cm_lines and "自己近" in _cm_lines and "全窗均值" in _cm_lines
         and "利率掉下来" in _cm_lines and "996" in _cm_lines)
        and ("利率掉下来" not in _cm_flat_txt),
        "rows=[spot=%s tail=%s window=%s] fall_says_fall=%s steady_says_fall=%s"
        % ("今天的报价" in _cm_lines, "自己近" in _cm_lines, "全窗均值" in _cm_lines,
           "利率掉下来" in _cm_lines, "利率掉下来" in _cm_flat_txt))
    # L138b (r1573): a ticket priced before the panel advanced. The page re-reads the
    # same panel for its headline, so a verbatim-consumed block can print a quote the
    # panel has already moved past -- on 2026-11-12 that was 1.17% (11-10) beside
    # 1.51% (11-11) under two labels that both said "today".
    _lag_spot = _cm_days[-2].isoformat()
    _lag_money = {"cash_amount_cny": 100000.0,
                  "spot": {"pct": 2.0, "date": _lag_spot, "annual_cny": 2000.0,
                           "quotes": 250},
                  "mean_tail": {"pct": 2.0, "annual_cny": 2000.0},
                  "spread_vs_tail_cny": 0.0, "fall_bp": 25.0,
                  "verdict": "RATES_STEADY"}
    _cmf_lag = cash_money_face(100000.0,
                               {"evidence_cutoff": _cm_date,
                                "cash_leg": {"money": _lag_money}},
                               panel_dir=_cm_dir)
    _lag_lines = "\n".join(cash_money_block(_cmf_lag))
    chk("L138 cash money: a block priced on an older bar says so and stops saying today",
        _cmf_lag.get("spot_lag") == 1
        and _cmf_lag.get("spot_date") == _lag_spot
        and _cmf_lag.get("panel_tail") == _cm_date
        and "票据上的报价" in _lag_lines
        and "不是今天面板的价" in _lag_lines
        and "票据上的报价" not in _cm_lines,
        "lag=%r spot=%s tail=%s named=%s quiet_when_same=%s"
        % (_cmf_lag.get("spot_lag"), _cmf_lag.get("spot_date"),
           _cmf_lag.get("panel_tail"), "票据上的报价" in _lag_lines,
           "票据上的报价" not in _cm_lines))
    # L138c-L138d (r1915): the cash block prices what the money EARNS; the ticket prices
    # what deploying COSTS when the edge is zero. A reader who opens only this page had both
    # halves on two sheets and no subtraction between them -- this block is that subtraction,
    # read from `etf_book_order.zero_edge_net` so the two faces cannot drift.
    _ze_cm = {"status": "ok", "block": {
        "verdict": "RATES_STEADY", "cash_amount_cny": 565245.9,
        "spot": {"pct": 1.145, "date": "2026-11-19", "annual_cny": 6472.0,
                 "quotes": 250, "net_annual_cny": 5099.0},
        "mean_tail": {"net_annual_cny": 6251.0},
        "rolls_per_year": 243, "fee_bp_per_roll": 0.1, "fee_cny_per_year": 1374.0}}
    _ze_rd = {"path": "results/etf_book_deploy_price.json",
              "generated": "2026-11-21T13:01:14+08:00",
              "zero_edge_yearly_loss_cny": 13920.0, "lens_cny": 1000000.0,
              "wait_yearly_cny": 136711.7, "wait_years": 13.606,
              "ratio_wait_over_worst": 9.8212}
    _ze_txt = "\n".join(zero_edge_block(_ze_cm, 13920.0, 1000000.0, 435003.0, _ze_rd))
    chk("L138c zero edge: the page subtracts the cash interest from the cost at its OWN size",
        "5,099" in _ze_txt and "6,055" in _ze_txt and "-956" in _ze_txt
        and "1,374" in _ze_txt and "59,470" in _ze_txt and "9.8" in _ze_txt,
        _ze_txt[-700:])
    _ze_txt_nodp = "\n".join(zero_edge_block(_ze_cm, None, None, 435003.0, None))
    _ze_txt_nocash = "\n".join(zero_edge_block({"status": "no_money", "block": None},
                                               13920.0, 1000000.0, 435003.0, _ze_rd))
    chk("L138d zero edge: a missing half is one sentence -- never 0, never a net",
        "这一问现在答不了" in _ze_txt_nodp and "-956" not in _ze_txt_nodp
        and "这一问现在答不了" in _ze_txt_nocash and "-956" not in _ze_txt_nocash,
        _ze_txt_nodp[-300:] + " || " + _ze_txt_nocash[-300:])
    # L138-L140 (r1247): the entry gate -- the one number that picks the whole universe.
    _eg_dir = tempfile.mkdtemp()
    _eg_gates = [5e6, 10e6, 20e6, 50e6, 100e6, 200e6]
    _eg_medians = [460, 370, 262, 150, 94, 56]
    _eg_thins = [71, 61, 51, 32, 21, 16]
    _eg_cagrs = [8.50, 8.50, 8.40, 7.90, 8.50, 5.50]
    _eg_rows = [{"min_amt_cny": g, "min_amt_m": round(g / 1e6, 1), "cagr": c / 100.0,
                 "sharpe": 0.9, "maxdd": -0.16, "median": m, "min": t, "max": m + 200,
                 "turnover_per_decision": 0.95}
                for g, c, m, t in zip(_eg_gates, _eg_cagrs, _eg_medians, _eg_thins)]
    _eg_doc = {"evidence_cutoff": "2026-10-30", "panel_last_bar": "2026-10-30",
               "rule": {"shipped_cny": 20e6, "tol_pp": 1.0},
               "config": {"universe_delta_names": 0, "universe_measured": 1504,
                          "universe_published": 1504},
               "control": {"delta_pp": 0.0, "tol_pp": 0.25},
               "rows": _eg_rows,
               "verdict": {"verdict": "GATE_SITS_ON_PLATEAU", "sentence": "fixture",
                           "best_delta_pp": 0.1,
                           "near_deltas_pp": [0.1, 0.0, -0.5],
                           "deltas_pp": {"5000000": 0.1, "10000000": 0.1, "20000000": 0.0,
                                         "50000000": -0.5, "100000000": 0.1,
                                         "200000000": -2.9}}}
    _eg_path = os.path.join(_eg_dir, "gate.json")
    with open(_eg_path, "w", encoding="utf-8") as _fh:
        json.dump(_eg_doc, _fh, ensure_ascii=False)
    _eg_ok = entry_gate_face(_eg_path)
    _eg_bad = dict(_eg_doc)
    _eg_bad["verdict"] = dict(_eg_doc["verdict"], verdict="GATE_BINDS_LOW")
    _eg_bad_path = os.path.join(_eg_dir, "gate_lied.json")
    with open(_eg_bad_path, "w", encoding="utf-8") as _fh:
        json.dump(_eg_bad, _fh, ensure_ascii=False)
    _eg_lied = entry_gate_face(_eg_bad_path)
    chk("L138 entry gate: the verdict is re-derived from its own rows, and a payload that "
        "disagrees with them is refused",
        _eg_ok.get("status") == "ok" and _eg_ok.get("verdict") == "GATE_SITS_ON_PLATEAU"
        and _eg_lied.get("status") == "drifted"
        and "disagrees" in (_eg_lied.get("detail") or ""),
        "ok=%s/%s lied=%s" % (_eg_ok.get("status"), _eg_ok.get("verdict"),
                              _eg_lied.get("status")))
    _eg_nocontrol = dict(_eg_doc, control={"delta_pp": None, "tol_pp": 0.25})
    _eg_nc_path = os.path.join(_eg_dir, "gate_nocontrol.json")
    with open(_eg_nc_path, "w", encoding="utf-8") as _fh:
        json.dump(_eg_nocontrol, _fh, ensure_ascii=False)
    _eg_nc = entry_gate_face(_eg_nc_path)
    _eg_off = dict(_eg_doc, control={"delta_pp": 0.9, "tol_pp": 0.25})
    _eg_off_path = os.path.join(_eg_dir, "gate_offcontrol.json")
    with open(_eg_off_path, "w", encoding="utf-8") as _fh:
        json.dump(_eg_off, _fh, ensure_ascii=False)
    _eg_of = entry_gate_face(_eg_off_path)
    chk("L139 entry gate: a sweep without a reproducing control arm is not printed as a "
        "plateau (missing and off by more than tolerance both refuse)",
        _eg_nc.get("status") == "drifted" and _eg_of.get("status") == "drifted"
        and "misses the published cell" in (_eg_of.get("detail") or ""),
        "nocontrol=%s offcontrol=%s detail=%s"
        % (_eg_nc.get("status"), _eg_of.get("status"), _eg_of.get("detail")))
    _eg_lines = "\n".join(entry_gate_block(_eg_ok))
    _eg_absent = "\n".join(entry_gate_block({"status": "absent", "artifact": ENTRY_GATE_JSON}))
    chk("L140 entry gate: the block prints both axes -- the flat return and the width that "
        "is not flat -- and refuses to answer when the payload is missing",
        ("460" in _eg_lines and "56" in _eg_lines
         and "容量来源" in _eg_lines and "±0.50 pp" in _eg_lines
         and "答不了" in _eg_absent and "容量来源" not in _eg_absent),
        "width_sentence=%s return_sentence=%s absent_says_unmeasured=%s"
        % ("容量来源" in _eg_lines, "±0.50 pp" in _eg_lines, "答不了" in _eg_absent))
    # L140b-e (r1753): the width axis is a statement about the pool, not about this book's
    # seat count. The reader's question is "do my 5 seats still get filled" -- answer it
    # from the same face (shipped rung's median and its own thin day), and never let the
    # median stand in for the thin day.
    _eg_seats = "\n".join(entry_gate_block(_eg_ok, seats=5))
    chk("L140b entry gate: with a seat count the block converts width into seats using the "
        "SHIPPED rung's thin day (51/5), not its median (262/5)",
        "5 个位置" in _eg_seats and "51" in _eg_seats and "10.2 倍" in _eg_seats
        and "52.4" not in _eg_seats,
        "seats=%s thin=%s median_multiple_leaked=%s"
        % ("5 个位置" in _eg_seats, "10.2 倍" in _eg_seats, "52.4" in _eg_seats))
    _eg_no_thin = dict(_eg_ok)
    _eg_no_thin["shipped_min_names"] = None
    _eg_no_thin["thinnest_day_names"] = None
    _eg_no_thin_lines = "\n".join(entry_gate_block(_eg_no_thin, seats=5))
    chk("L140c entry gate: without a thin day the block says so and prints only the median "
        "multiple -- it never names a thin day it does not have",
        "最薄那天的数这张面没有" in _eg_no_thin_lines
        and "52.4 倍" in _eg_no_thin_lines and "10.2 倍" not in _eg_no_thin_lines,
        "honest=%s median_only=%s"
        % ("最薄那天的数这张面没有" in _eg_no_thin_lines, "52.4 倍" in _eg_no_thin_lines))
    _eg_empty = dict(_eg_ok)
    _eg_empty["shipped_median_names"] = None
    _eg_empty["shipped_min_names"] = None
    _eg_empty_lines = "\n".join(entry_gate_block(_eg_empty, seats=5))
    chk("L140d entry gate: no distribution at all is an unanswerable question, not a "
        "quiet omission and not a borrowed number",
        "这一问答不了" in _eg_empty_lines
        and "倍" not in _eg_empty_lines.split("这一问答不了")[1],
        _eg_empty_lines[:120])
    chk("L140e entry gate: a page with no ticket seat count prints no seat sentence at all",
        "换成你能装几只" in _eg_seats
        and "换成你能装几只" not in "\n".join(entry_gate_block(_eg_ok)),
        "with=%s without=%s" % ("换成你能装几只" in _eg_seats,
                                "换成你能装几只" in "\n".join(entry_gate_block(_eg_ok))))
    # L140e2-e3 (r1755): 「最薄那天是 10.2 倍」是余量不是判定。最薄日压到座位线以下时，
    # 页面必须自己印出缺几只、那天最多装几只——这段判定搬到本模块后，票面只是转发它。
    _eg_thin = dict(_eg_ok)
    _eg_thin["shipped_min_names"] = 3
    _eg_thin_line = next((l for l in entry_gate_block(_eg_thin, seats=5)
                          if "换成你能装几只" in l), "")
    chk("L140e2 entry gate: a thin day below the seat count raises the pool alarm on the page "
        "itself (3 names vs 5 seats = 2 short, at most 3 seats fillable), not only on the ticket",
        "池子告警" in _eg_thin_line and "还少 **2 只**" in _eg_thin_line
        and "最多装 3 只" in _eg_thin_line and "倍" not in _eg_thin_line,
        _eg_thin_line[:200])
    _eg_equal = dict(_eg_ok)
    _eg_equal["shipped_min_names"] = 5
    _eg_equal_line = next((l for l in entry_gate_block(_eg_equal, seats=5)
                           if "换成你能装几只" in l), "")
    _eg_buffered_line = next((l for l in entry_gate_block(_eg_ok, seats=5)
                              if "换成你能装几只" in l), "")
    chk("L140e3 entry gate: the thin day exactly at the seat count is the zero-buffer reading, "
        "and one name above it the page prints the count left before the gate can bite (46)",
        "刚好装满" in _eg_equal_line and "余量为零" in _eg_equal_line
        and "池子告警" not in _eg_equal_line and "倍" not in _eg_equal_line
        and "离座位线还有 **46 只**缓冲" in _eg_buffered_line,
        "equal=%s buffered=%s" % (_eg_equal_line[:90], _eg_buffered_line[:90]))
    # L140e4-e6 (r1758): 「最薄的一天也还有 51 只」这一句一直没说哪天。r1757 查到那天是窗口的
    # 第一根 bar（暖机边界，不是风险）。日期与注解只从可达面读，三种状态三种话。
    _reach_edge = {"shipped_row": {"thin": 51, "thin_date": "2020-01-02"},
                   "edge_reading": {"thin_is_warmup_edge": True, "warmup_edge_bars": 20,
                                    "core_thin": 56, "core_thin_date": "2020-02-13"}}
    _eg_reach_line = next((l for l in entry_gate_block(_eg_ok, seats=5, reach=_reach_edge)
                           if "换成你能装几只" in l), "")
    chk("L140e4 entry gate: the thin day carries its own date and the warm-up note -- 51 is "
        "the window's first bar and the run-time thin is 56, so the number is not a risk reading",
        "2020-01-02" in _eg_reach_line and "暖机边界" in _eg_reach_line
        and "56 只（2020-02-13）" in _eg_reach_line and "不是风险" in _eg_reach_line,
        _eg_reach_line[-170:])
    _eg_reach_other = next((l for l in entry_gate_block(
        _eg_ok, seats=5, reach={"shipped_row": {"thin": 44, "thin_date": "2020-01-02"}})
        if "换成你能装几只" in l), "")
    chk("L140e5 entry gate: a reach face whose thin day is a different number is a different "
        "generation -- the page prints no date instead of borrowing one",
        "不同代" in _eg_reach_other and "2020-01-02" not in _eg_reach_other,
        _eg_reach_other[-140:])
    _eg_reach_none = next((l for l in entry_gate_block(_eg_ok, seats=5, reach=False)
                           if "换成你能装几只" in l), "")
    chk("L140e6 entry gate: with no reach face the page says the date is not on this face, "
        "and it prints none of the readings it does not have",
        "这张面没有给" in _eg_reach_none and "2020" not in _eg_reach_none
        and "10.2 倍" in _eg_reach_none, _eg_reach_none[-140:])
    # L141a-e (r1759): 「那就抬闸啊」的下一问——抬到会响的那一档要付多少。这句话在 r1757
    # 之前只有一句推断（「更高档只会更差」），没定过价。数全从发布面读，五态五话。
    _rp_face = {"config": {"card_seats": 12},
                "reach": {"gate_m": 1000.0},
                "verdict": {"verdict": "RAISE_COSTS_MONEY", "cost_pp": -7.16,
                            "shipped_cagr": 0.0841, "reachable_cagr": 0.0125,
                            "reachable_gate_cny": 1000000000.0,
                            "reachable_bars_below_seats": 700},
                "rows": [{"min_amt_cny": 1000000000.0, "card": {"bars": 1663}}]}
    _rp_line = "".join(raise_price_md(face=_rp_face))
    chk("L141a raise price: the reachable rung is named with its own year -- 1.25% against "
        "8.41% is -7.16pp, and 700 of 1663 decision days cannot fill the card's 12 seats",
        "1000M" in _rp_line and "1.25%" in _rp_line and "8.41%" in _rp_line
        and "-7.16pp" in _rp_line and "700/1663" in _rp_line and "不是缺陷" in _rp_line,
        _rp_line[-190:])
    _rp_missing = "".join(raise_price_md(face=None))
    chk("L141b raise price: with no face the page says the face did not give it and prints no "
        "number at all", "这张面没有给" in _rp_missing and "7.16" not in _rp_missing
        and "1000M" not in _rp_missing, _rp_missing[-140:])
    _rp_unreach = "".join(raise_price_md(face={"verdict": {"verdict": "ALARM_STILL_UNREACHABLE"},
                                               "config": {"card_seats": 12},
                                               "reach": {"gate_m": 1000.0}}))
    chk("L141c raise price: an unreachable alarm has no cost to pay, and the page does not "
        "print a zero or a rung for it", "没有代价可付" in _rp_unreach
        and "0.00pp" not in _rp_unreach and "1000M" not in _rp_unreach, _rp_unreach[-120:])
    _rp_earns = "".join(raise_price_md(face=dict(_rp_face, verdict=dict(
        _rp_face["verdict"], verdict="RAISE_EARNS_MORE", cost_pp=1.5))))
    chk("L141d raise price: a raise that earns more may not be sold as a cost -- the page "
        "says the unreachability is an untested assumption", "不能用收益代价来正当化"
        in _rp_earns and "+1.50pp" in _rp_earns, _rp_earns[-160:])
    _rp_unpriced = "".join(raise_price_md(face={"verdict": {"verdict": "RAISE_UNPRICEABLE"},
                                                "config": {"card_seats": 12},
                                                "reach": {"gate_m": 1000.0}}))
    chk("L141e raise price: a rung that cannot be priced is not a zero-cost raise",
        "不等于零" in _rp_unpriced and "0.00pp" not in _rp_unpriced, _rp_unpriced[-120:])
    # L142a-e (r1760): 抬闸那一行的反问——「可 5 座臂上 100M 反而更高」。这句话在 r1759
    # 的表上就是一个数（9.91% vs 9.12%），没人量过它是不是落在本书自己的噪声带里。
    _an_face = {"rule": {"seats": 5, "low_gate_cny": 20000000.0, "high_gate_cny": 100000000.0},
                "verdict": {"verdict": "DIFFERENCE_INSIDE_NOISE", "diff_pp": 0.79,
                            "ruler_pp": 1.36, "alpha_gap_pp": 1.48,
                            "gate_low_cagr": 0.0912, "gate_high_cagr": 0.0991,
                            "book_overlap": {"mean_jaccard": 0.3728}}}
    _an_line = "".join(arm_noise_md(face=_an_face))
    chk("L142a arm noise: the smile is printed with both rungs, its own size, and the noise "
        "band it sits inside -- 0.79pp against 1.36pp is 'cannot tell', not 'thicker pool'",
        "20M" in _an_line and "9.12%" in _an_line and "100M" in _an_line and "9.91%" in _an_line
        and "+0.79pp" in _an_line and "1.36pp" in _an_line and "分不出哪一档更厚" in _an_line,
        _an_line[-200:])
    chk("L142b arm noise: the overlap is quoted as a share, so nobody reads the difference as "
        "the same book with a different rule", "37%" in _an_line and "同一批票" in _an_line,
        _an_line[-140:])
    _an_missing = "".join(arm_noise_md(face=None))
    chk("L142c arm noise: with no face the page prints neither 'just noise' nor 'thicker', "
        "and no reading at all", "这张面没有给" in _an_missing and "噪声带" not in _an_missing
        and "0.79" not in _an_missing, _an_missing[-140:])
    _an_thick = "".join(arm_noise_md(face=dict(_an_face, verdict=dict(
        _an_face["verdict"], verdict="RAISE_BOUGHT_A_THICKER_POOL", alpha_gap_pp=4.2))))
    chk("L142d arm noise: a thicker pool is named with its alpha gap, not with the raw "
        "difference", "4.20pp" in _an_thick and "更厚的票" in _an_thick
        and "0.79pp" not in _an_thick, _an_thick[-160:])
    _an_cannot = "".join(arm_noise_md(face=dict(_an_face, verdict=dict(
        _an_face["verdict"], verdict="CANNOT_JUDGE_NO_NULL"))))
    chk("L142e arm noise: no null band means no ruler, and the page refuses to conclude "
        "'just noise'", "判不了" in _an_cannot and "只是噪声" in _an_cannot
        and "1.36pp" not in _an_cannot, _an_cannot[-140:])
    # L140f-h (r1754): 位置数换完了，下一个问题是「每个位置多大、什么时候会大到拖累成交」。
    # 那张数在年闸面里（今天这 5 个槽各按一日 5% 参与率），这里只换算不重算成交额。
    _cap_face = {"books": [{"capacity_cny_1day_5pct": 1200000.0}],
                 "data": {"live_picks_asof": "2026-11-13"}}
    _cap_txt = "\n".join(entry_gate_block(_eg_ok, seats=5, nav_cny=1_000_000.0,
                                          book_weight=0.2, capacity=_cap_face))
    chk("L140f entry gate: the size axis is answered from the year gate's own capacity number "
        "(200k/5 = 40k a seat vs 1.2M/5 = 240k = 6x), not re-derived from pool turnover",
        "每个位置现在是 **¥40,000**" in _cap_txt and "**6 倍**" in _cap_txt
        and "16.67%" in _cap_txt and "长到约 ¥1,200,000" in _cap_txt,
        " | ".join([l[:120] for l in _cap_txt.splitlines() if "换成你每个位置" in l][:1]))
    _cap_absent = "\n".join(entry_gate_block(_eg_ok, seats=5, nav_cny=1_000_000.0,
                                             book_weight=0.2, capacity={}))
    _cap_absent_line = "\n".join([l for l in _cap_absent.splitlines()
                                  if "换成你每个位置" in l])
    chk("L140g entry gate: a page with no capacity face says the size question cannot be "
        "answered and prints no multiple",
        "这一问答不了" in _cap_absent_line and "倍" not in _cap_absent_line
        and "能吸收" not in _cap_absent_line, _cap_absent_line[:160])
    chk("L140h entry gate: no page capital prints no size sentence at all",
        "换成你每个位置能有多大" in _cap_txt
        and "换成你每个位置能有多大" not in "\n".join(
            entry_gate_block(_eg_ok, seats=5, capacity=_cap_face)))
    # r1251: the evening quote face -- what the book is worth while the panel lags one bar.
    # The arithmetic here is downstream of etf_book_live_quote.recheck (never a second copy).
    _ql_dir = tempfile.mkdtemp()
    _ql_rows = [
        {"symbol": "510300", "weight": 0.5, "panel_bar": "2026-11-03", "panel_close": 4.0,
         "quote_date": "2026-11-04", "quote_prev_close": 4.0, "quote_last": 4.08,
         "joined": True, "ret": 0.02},
        {"symbol": "518880", "weight": 0.3, "panel_bar": "2026-11-03", "panel_close": 1.5,
         "quote_date": "2026-11-04", "quote_prev_close": 1.5, "quote_last": 1.485,
         "joined": True, "ret": -0.01},
    ]
    _ql_held = 0.5 * 0.02 + 0.3 * -0.01
    _ql_face = {"verdict": "QUOTE_AHEAD", "panel_bar": "2026-11-03", "quote_bar": "2026-11-04",
                "quote_time": "15:35:00", "lag_trading_days": 1, "n_held": 2, "n_joined": 2,
                "mismatch_share": 0.0, "book_weight": 0.8, "cash_weight": 0.2,
                "held_leg_return": round(_ql_held, 6),
                "book_change": round(0.8 * _ql_held, 6),
                "ticket_priced_bar": "2026-11-03", "rows": _ql_rows,
                "thresholds": {"prev_tol_abs": 0.0011, "mismatch_share_max": 0.2}}
    with open(os.path.join(_ql_dir, "QUOTE-fixture.json"), "w", encoding="utf-8") as _fh:
        json.dump(_ql_face, _fh, ensure_ascii=False)
    with open(os.path.join(_ql_dir, "latest.json"), "w", encoding="utf-8") as _fh:
        json.dump({"as_of": "2026-11-04", "file": "QUOTE-fixture.json",
                   "verdict": "QUOTE_AHEAD"}, _fh, ensure_ascii=False)
    # r1512: the panel's own state is an explicit input here, not a read of this
    # machine's lane status -- a leg that depends on tonight's panel would pass or
    # fail by the wall clock rather than by the code.
    _LAG_TRUTH = {"ok": True, "panel_bar": "2026-11-03", "expected": "2026-11-04",
                  "current": False, "writer": "unknown", "upstream": "results/update_status.json"}
    _ql_ok = live_quote_face(_ql_dir, truth=_LAG_TRUTH)
    _ql_lied_dir = tempfile.mkdtemp()
    with open(os.path.join(_ql_lied_dir, "QUOTE-lied.json"), "w", encoding="utf-8") as _fh:
        json.dump(dict(_ql_face, held_leg_return=0.05), _fh, ensure_ascii=False)
    with open(os.path.join(_ql_lied_dir, "latest.json"), "w", encoding="utf-8") as _fh:
        json.dump({"file": "QUOTE-lied.json"}, _fh, ensure_ascii=False)
    _ql_lied = live_quote_face(_ql_lied_dir, truth=_LAG_TRUTH)
    chk("L141 live quote: today's move is re-derived from the payload's own rows through the "
        "single recheck, and a payload whose rows disagree with it is refused",
        _ql_ok.get("status") == "ok"
        and abs(float(_ql_ok.get("held_leg_return") or 0.0) - _ql_held) < 1e-9
        and _ql_lied.get("status") == "drifted"
        and "its rows give" in (_ql_lied.get("detail") or ""),
        "ok=%s held=%r lied=%s" % (_ql_ok.get("status"), _ql_ok.get("held_leg_return"),
                                   _ql_lied.get("status")))
    _behind_rows = [dict(r, quote_date="2026-11-01") for r in _ql_rows]
    _ql_behind_dir = tempfile.mkdtemp()
    with open(os.path.join(_ql_behind_dir, "QUOTE-behind.json"), "w", encoding="utf-8") as _fh:
        json.dump(dict(_ql_face, quote_bar="2026-11-01", rows=_behind_rows,
                       lag_trading_days=None), _fh, ensure_ascii=False)
    with open(os.path.join(_ql_behind_dir, "latest.json"), "w", encoding="utf-8") as _fh:
        json.dump({"file": "QUOTE-behind.json"}, _fh, ensure_ascii=False)
    _ql_behind = live_quote_face(_ql_behind_dir, truth=_LAG_TRUTH)
    _no_new_dir = tempfile.mkdtemp()
    with open(os.path.join(_no_new_dir, "QUOTE-same.json"), "w", encoding="utf-8") as _fh:
        json.dump(dict(_ql_face, verdict="NO_NEW_BAR", quote_bar="2026-11-03",
                       held_leg_return=None, book_change=None), _fh, ensure_ascii=False)
    with open(os.path.join(_no_new_dir, "latest.json"), "w", encoding="utf-8") as _fh:
        json.dump({"file": "QUOTE-same.json"}, _fh, ensure_ascii=False)
    _ql_same = live_quote_face(_no_new_dir, truth=_LAG_TRUTH)
    _behind_txt = "\n".join(live_quote_block(_ql_behind))
    _absent_txt = "\n".join(live_quote_block({"status": "absent"}))
    _same_txt = "\n".join(live_quote_block(_ql_same))
    _ok_txt = "\n".join(live_quote_block(_ql_ok))
    chk("L142 live quote block: a snapshot older than the panel, a missing payload, and a "
        "panel that already ate the day each say so instead of printing a move",
        _ql_behind.get("status") == "behind"
        and _ql_same.get("verdict") == "NO_NEW_BAR"
        and "答不了" in _behind_txt and "答不了" in _absent_txt
        and "没有新答案" in _same_txt
        and "持仓腿今天" not in _behind_txt and "持仓腿今天" not in _absent_txt
        and "持仓腿今天" not in _same_txt,
        "behind=%s same=%s" % (_ql_behind.get("status"), _ql_same.get("verdict")))
    chk("L143 live quote block: the reader sees both the held leg and what it is worth on the "
        "whole book, plus the cash leg declining to be re-priced",
        ("+0.70%" in _ok_txt and "+0.56%" in _ok_txt and "20.00%" in _ok_txt
         and "2/2" in _ok_txt),
        "txt=%s" % " | ".join(x for x in _ok_txt.splitlines() if "持仓腿" in x)[:120])
    # r1512: once the panel carries tonight's session this section's question is gone, and
    # printing the snapshot would put an older day beside a newer one with nothing saying so.
    _CUR_TRUTH = {"ok": True, "panel_bar": "2026-11-04", "expected": "2026-11-04",
                  "current": True, "writer": "quote_face", "quote_symbols": 48,
                  "upstream": "results/update_status.json"}
    _ql_cur = live_quote_face(_ql_dir, truth=_CUR_TRUTH)
    _cur_txt = "\n".join(live_quote_block(_ql_cur))
    _CUR_UNK = dict(_CUR_TRUTH, writer="unknown", quote_symbols=None)
    _cur_unk_txt = "\n".join(live_quote_block(live_quote_face(_ql_dir, truth=_CUR_UNK)))
    chk("L144a live quote: when the panel already carries tonight's close the snapshot is not "
        "printed, and the writer is claimed only when the lane's ledger names it",
        _ql_cur.get("status") == "panel_current"
        and "没有要回答的问题" in _cur_txt and "48 只核心票" in _cur_txt
        and "持仓腿今天" not in _cur_txt and "2026-11-04" in _cur_txt
        and "查不到这一根是谁写的" in _cur_unk_txt and "48 只核心票" not in _cur_unk_txt,
        "status=%s cur=%s unk=%s" % (_ql_cur.get("status"),
                                     "48 只核心票" in _cur_txt,
                                     "查不到这一根是谁写的" in _cur_unk_txt))
    # r2148: the panel bar and the ticket bar are two faces. On 2026-11-26 the panel carried
    # 11-26's close while the order face was priced on 11-25, and this block said "上面那张
    # 票面就是按这根 bar 算的" -- telling the reader the prices were a day fresher than they
    # were. When the two differ, both days are named.
    _cur_ticket_txt = "\n".join(live_quote_block(_ql_cur, ticket_bar="2026-11-03"))
    chk("L144b live quote: when the ticket is priced on an older bar the block names both days",
        ("票面是按 **2026-11-03** 那根 bar 算的" in _cur_ticket_txt
         and "本页的价、仓位、溢价都同一天" not in _cur_ticket_txt
         and "2026-11-04" in _cur_ticket_txt),
        _cur_ticket_txt[:200])
    _cur_agree_txt = "\n".join(live_quote_block(_ql_cur, ticket_bar="2026-11-04"))
    chk("L144c live quote: when the ticket sits on the panel's own bar it still says so",
        "本页的价、仓位、溢价都同一天" in _cur_agree_txt, _cur_agree_txt[:200])
    # a missing record must never read as "current": no status file falls back to the
    # snapshot branch, and a panel behind the calendar stays behind.
    with tempfile.TemporaryDirectory() as _td_ps:
        _tr_nostatus = panel_session_truth(status_path=os.path.join(_td_ps, "nope.json"),
                                           ledger_path=os.path.join(_td_ps, "nope.jsonl"))
        _st = os.path.join(_td_ps, "status.json")
        with open(_st, "w", encoding="utf-8") as _fh:
            json.dump({"data_cutoff": "2026-11-04"}, _fh)
        _lg = os.path.join(_td_ps, "ledger.jsonl")
        with open(_lg, "w", encoding="utf-8") as _fh:
            _fh.write(json.dumps({"session": "2026-11-04", "appended": 2,
                                  "symbols": ["510300", "518880"]}) + "\n")
        _tr_cur = panel_session_truth(now=dt.datetime(2026, 11, 4, 16, 0),
                                      status_path=_st, ledger_path=_lg)
        with open(_st, "w", encoding="utf-8") as _fh:
            json.dump({"data_cutoff": "2026-11-03"}, _fh)
        _tr_lag = panel_session_truth(now=dt.datetime(2026, 11, 4, 16, 0),
                                      status_path=_st, ledger_path=_lg)
    chk("L144b live quote: the panel's own lane decides whether tonight exists, and a "
        "missing status file can never read as current",
        _tr_nostatus.get("ok") is False
        and _tr_cur.get("current") is True and _tr_cur.get("writer") == "quote_face"
        and _tr_cur.get("quote_symbols") == 2
        and _tr_lag.get("current") is False and _tr_lag.get("panel_bar") == "2026-11-03",
        "none=%s cur=%s/%s lag=%s" % (_tr_nostatus.get("ok"), _tr_cur.get("current"),
                                      _tr_cur.get("writer"), _tr_lag.get("current")))
    # r1458: the permission reached the order sheet but not this page. The page is the only
    # face a human reads, so "how big am I allowed to be" has to be on it -- and it has to
    # stay honest when a receipt is missing or two receipts disagree.
    _pf = page.get("permission") or {}
    # r1471: the live sheet now sizes from the executed account, so "over the floor" is no
    # longer the expected state -- the invariant is "a trim exists iff the order is over,
    # and it lands under the floor", not "the page always prints lots to sell".
    _pf_over = (_pf.get("over_cny") or 0) > 0
    chk("L144 permission: the live page carries a floor, and any trim it prints lands under it",
        _pf.get("status") == "ok" and _pf.get("consistency", {}).get("agree") is True
        and _pf.get("k_allowed") is not None and _pf.get("k_order") is not None
        and (_pf.get("trim") is not None) == _pf_over
        and (_pf_over is False or
             ((_pf.get("trim") or {}).get("k_after") is not None
              and _pf["trim"]["k_after"] <= _pf["k_allowed"] + 1e-9)),
        "allowed=%s order=%s after=%s over=%s" % (_pf.get("k_allowed"), _pf.get("k_order"),
                                                  ((_pf.get("trim") or {}).get("k_after")),
                                                  _pf_over))
    _pf_txt = "\n".join(permission_block(_pf))
    # r1644: this leg required the REAPPLY_REQUIRED sentence unconditionally, because that
    # was the verdict when it was written. The ledger now also reports REISSUE_REQUIRED /
    # HOLDING / NOT_ENFORCED, each with its own honest sentence -- the invariant is "the
    # block prints the sentence belonging to the verdict it carries, and no other", read
    # off the same table the renderer reads.
    _fv_now = _pf.get("floor_verdict")
    _fv_seen = [v for v, s in FLOOR_VERDICT_ZH.items() if s in _pf_txt]
    chk("L145 permission block: the live face states its position against the floor and warns "
        "that the next decision bar re-sizes over it, printing lots only when it is over",
        ("超出额度" in _pf_txt and "卖出手数" in _pf_txt if _pf_over
         else "超出额度" not in _pf_txt and "卖出手数" not in _pf_txt)
        and (_fv_now is None or _fv_seen == [_fv_now]),
        "over=%s txt_has_trim=%s verdict=%s printed=%s"
        % (_pf.get("over_cny"), "卖出手数" in _pf_txt, _fv_now, _fv_seen))
    _pf_missing = permission_face(perm_path=os.path.join(tempfile.mkdtemp(), "absent.json"))
    _pf_missing_txt = "\n".join(permission_block(_pf_missing))
    chk("L146 permission block: a missing receipt reads 'cannot verify', never 'no cut needed'",
        _pf_missing.get("status") == "unreadable" and "没有经过额度检查" in _pf_missing_txt
        and "没有超过额度" not in _pf_missing_txt,
        "status=%s" % _pf_missing.get("status"))
    _pf_dir = tempfile.mkdtemp()
    _perm_fix = {"decision_date": "2026-11-11", "ticket_file": "T-fix.json",
                 "k_now": 0.46, "permitted_k": 0.40, "book_amount_cny": 460000.0,
                 "permitted_book_cny": 400000.0, "cut_cny": 60000.0, "cut_pp": 6.0,
                 "keep_allowed": False, "readings": {}}
    _gap_fix = {"permitted_k": 0.39, "trim": {"legs": [], "lots_sell_total": 0}}
    _led_fix = {"assessed": {"floor": 0.40, "verdict": "REAPPLY_REQUIRED"}, "rows": []}
    _p_fix, _g_fix, _l_fix = (os.path.join(_pf_dir, n) for n in ("p.json", "g.json", "l.json"))
    for _path, _obj in ((_p_fix, _perm_fix), (_g_fix, _gap_fix), (_l_fix, _led_fix)):
        with open(_path, "w", encoding="utf-8") as _fh:
            json.dump(_obj, _fh, ensure_ascii=False)
    _pf_conflict = permission_face(_p_fix, _g_fix, _l_fix)
    _pf_conflict_txt = "\n".join(permission_block(_pf_conflict))
    chk("L147 permission block: two receipts quoting different floors stop the page from "
        "claiming obedience (E289 two copies of one number)",
        _pf_conflict.get("consistency", {}).get("agree") is False
        and "两张收据对同一个额度报了不同的数" in _pf_conflict_txt
        and "没有超过额度" not in _pf_conflict_txt,
        "consistency=%s" % json.dumps(_pf_conflict.get("consistency"), ensure_ascii=False))
    # r1559: "the two receipts disagree" and "the reader ran before its input" are different
    # facts and only the first is a contradiction -- the live page spent 11-11 refusing to
    # certify a book that was 3.91pp under its own limit because the cut-gap face was 17
    # minutes older than the permission it reads. Stamps decide which one it is.
    _p_stale = os.path.join(_pf_dir, "p_stale.json")
    _g_stale = os.path.join(_pf_dir, "g_stale.json")
    with open(_p_stale, "w", encoding="utf-8") as _fh:
        json.dump(dict(_perm_fix, generated="2026-11-11T17:43:07+0800"), _fh, ensure_ascii=False)
    with open(_g_stale, "w", encoding="utf-8") as _fh:
        json.dump(dict(_gap_fix, generated="2026-11-11T17:26:41+0800",
                       trim={"legs": [{"symbol": "A", "price": 1.0, "lots_now": 10,
                                       "lots_target": 5, "lots_sell": 5, "sell_cny": 500.0}],
                             "lots_sell_total": 5, "sold_cny": 500.0, "k_after": 0.39,
                             "within": True}), _fh, ensure_ascii=False)
    _pf_stale = permission_face(_p_stale, _g_stale, _l_fix)
    _pf_stale_txt = "\n".join(permission_block(_pf_stale))
    chk("L149 permission block: a reader older than its input is named as STALE, not as two "
        "receipts contradicting each other, and its table is withheld (never sold off an old cap)",
        _pf_stale.get("consistency", {}).get("stale_readers")
        and "下游收据比额度面旧" in _pf_stale_txt
        and "两张收据对同一个额度报了不同的数" not in _pf_stale_txt
        and "卖出手数" not in _pf_stale_txt and "超出额度" in _pf_stale_txt,
        "stale=%s" % json.dumps(_pf_stale.get("consistency", {}).get("stale_readers"),
                                ensure_ascii=False))
    _p_under = os.path.join(_pf_dir, "p_under.json")
    with open(_p_under, "w", encoding="utf-8") as _fh:
        json.dump(dict(_perm_fix, k_now=0.35, cut_cny=0.0, keep_allowed=True), _fh, ensure_ascii=False)
    _pf_under = permission_face(_p_under, os.path.join(_pf_dir, "absent_g.json"),
                                os.path.join(_pf_dir, "absent_l.json"))
    _pf_under_txt = "\n".join(permission_block(_pf_under))
    chk("L148 permission block: a sheet already under the floor says so and prints no sell table",
        "没有超过额度" in _pf_under_txt and "卖出手数" not in _pf_under_txt
        and "超出额度" not in _pf_under_txt,
        "over=%s" % _pf_under.get("over_cny"))

    # r1463: the premium section. Same three ways to lie as the size section above --
    # absent must not read as "nothing paid", a different session must not be pasted onto
    # today's prices, and the named top-premium rows must come off the face, not be written here.
    _pb_fix = {"status": "ok", "artifact": "results/etf_book_premium_leak.json",
               "session": "2026-11-06", "ticket_session": "2026-11-06", "session_match": True,
               "verdict": "ENTRY_PREMIUM_DOMINATES", "verdict_reason": "x",
               "criteria": {"top_pctile": 95.0, "min_history_obs": 2},
               "totals": {"book_amount_cny": 459796.3, "premium_paid_cny": 41696.54,
                          "premium_share_of_order_pct": 9.07, "premium_share_of_nav_pct": 4.17,
                          "n_unverifiable": 0, "book_cagr_pct": 11.46,
                          "years_of_backtest_return_paid": 0.73},
               "stress": {"if_premium_reverts_to_zero_cny": -41696.54,
                          "if_premium_reverts_to_zero_pct_of_nav": -4.17},
               "names": [{"symbol": "159501", "class": "crossborder", "price": 2.069,
                          "iopv": 1.6734, "premium_pct": 23.64,
                          "premium_paid_cny": 17564.64, "market_pctile": 99.9,
                          "market_rank": 2, "market_n": 1639, "status": "OK"}],
               "nav_ruler_history": {"159501": {"symbol": "159501", "n_obs": 1,
                                                "status": "NOT_ENOUGH_OBSERVATIONS"}}}
    _pb_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06"))
    chk("L149 premium block: the live face prints what the order pays above IOPV and names the top-premium row",
        "41,697" in _pb_txt and "159501 第 2" in _pb_txt and "9.07%" in _pb_txt,
        _pb_txt[:80])
    _pb_missing_txt = "\n".join(premium_block({"status": "unreadable",
                                               "artifact": "results/etf_book_premium_leak.json",
                                               "detail": "face absent"}))
    chk("L150 premium block: an absent face reads 'not checked', never 'nothing paid'",
        "没有经过溢价检查" in _pb_missing_txt and "合计" not in _pb_missing_txt)
    _pb_shift = premium_block(dict(_pb_fix, session="2026-11-05"), page_bar="2026-11-06")
    chk("L151 premium block: a face priced on another session says so instead of pasting it on today",
        "两个日子对不上" in "\n".join(_pb_shift))

    # r1503: the page prints TWO yuan totals when the floor has trimmed the sheet since the
    # premium face ran (459,796 published vs 392,727 on the sheet). Unlabelled, a reader
    # either subtracts them or applies "9.07%" to the wrong base.
    _pb_sheet = {"amount_cny": 392727.0,
                 "legs": [{"symbol": "159501", "amount_cny": 78501.0},
                          {"symbol": "888888", "amount_cny": 1000.0}]}
    _pb_own = premium_on_page_sheet(_pb_fix, _pb_sheet)
    chk("L152 premium on this page: recomputed at the face's rates, and both sheets are named",
        _pb_own and abs(_pb_own["paid_cny"] - round(78501.0 * 23.64 / 100.0, 2)) < 0.01
        and abs(_pb_own["share_of_page_pct"] - round(100.0 * _pb_own["paid_cny"] / 392727.0, 4)) < 1e-6
        and _pb_own["unverifiable"] == ["888888"],
        json.dumps(_pb_own, ensure_ascii=False)[:200])
    # r1605: a QDII priced against ANOTHER session's NAV is not an entry premium. The face
    # drops it from the money total; the page must (a) name it with both dates and (b) not
    # file it under "unreadable" -- it was read, and refused.
    _pb_x = dict(_pb_fix, names=[
        {"symbol": "159655", "class": "crossborder", "price": 1.999, "iopv": 1.8543,
         "premium_pct": 7.8035, "premium_paid_cny": None, "nav_session": "2026-11-13",
         "market_pctile": None, "market_rank": None, "market_n": None,
         "status": "CROSS_SESSION_NAV"},
        _pb_fix["names"][0]])
    _pb_x_txt = "\n".join(premium_block(_pb_x, page_bar="2026-11-06"))
    chk("L215 premium block: a name whose NAV belongs to another session is named, counted, "
        "and kept out of the money total",
        "159655" in _pb_x_txt and "2026-11-13" in _pb_x_txt
        and "另一个交易日" in _pb_x_txt and "比不了" in _pb_x_txt, _pb_x_txt[:160])
    _pb_x_own = premium_on_page_sheet(_pb_x, {"amount_cny": 392727.0,
                                              "legs": [{"symbol": "159655", "amount_cny": 78600.0},
                                                       {"symbol": "888888", "amount_cny": 1000.0}]})
    chk("L216 premium on this page: a refused reading is its own bucket, not 'unverifiable'",
        _pb_x_own["cross_session"] == ["159655"] and _pb_x_own["unverifiable"] == ["888888"],
        json.dumps({k: _pb_x_own.get(k) for k in ("cross_session", "unverifiable")},
                   ensure_ascii=False))
    # r1556: the "this lane cannot answer" sentence used to point at the other ruler
    # unconditionally. When that ruler has no record for the name either, the page was
    # telling the reader both "cannot answer" and "already answered" about one symbol.
    _pb_thin_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06"))
    chk("L153 premium block: a thin snapshot lane with no own-history record says BOTH rulers "
        "cannot answer, and never points at a missing answer",
        "159501 两把尺子都答不了" in _pb_thin_txt
        and "这件事由上一段的" not in _pb_thin_txt,
        _pb_thin_txt[-220:])
    _pb_holder = dict(_pb_fix, own_ruler={"159501": {"symbol": "159501", "status": "OK"}})
    _pb_holder_txt = "\n".join(premium_block(_pb_holder, page_bar="2026-11-06"))
    chk("L154 premium block: when the own-history ruler does hold the name, the pointer IS printed",
        "159501 这件事由上一段的" in _pb_holder_txt
        and "两把尺子都答不了" not in _pb_holder_txt,
        _pb_holder_txt[-220:])
    _pb_rev = dict(_pb_fix,
                   own_ruler_summary={"verdict": "SOME_NAMES_ABOVE_OWN_TOP_DECILE",
                                      "n_readable": 1, "n_names": 5,
                                      "in_own_top_decile": [],
                                      "revert_to_own_median_cny": 178.0},
                   stress={"if_premium_reverts_to_zero_cny": -6867.18,
                           "if_premium_reverts_to_zero_pct_of_nav": -0.69,
                           "if_premium_reverts_to_own_median_pct_of_nav": -0.02})
    _pb_rev_txt = "\n".join(premium_block(_pb_rev, page_bar="2026-11-06"))
    chk("L155 premium block: the revert-to-median yuan amount carries its coverage (1/5 readable)",
        "1/5" in _pb_rev_txt, _pb_rev_txt[-260:])
    _pb_own_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09", page_sheet=_pb_sheet))
    chk("L153 premium on this page: the block prints the page's own money and refuses to add the two sheets",
        "按本页这张单重算" in _pb_own_txt and "459,796" in _pb_own_txt
        and "392,727" in _pb_own_txt and "不许相加" in _pb_own_txt
        and "占它那张单" in _pb_own_txt and "888888" in _pb_own_txt,
        "len=%d" % len(_pb_own_txt))
    _pb_same = premium_on_page_sheet(_pb_fix, {"amount_cny": 459796.3, "legs": _pb_sheet["legs"]})
    _pb_same_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06",
                                           page_sheet={"amount_cny": 459796.3,
                                                       "legs": _pb_sheet["legs"]}))
    chk("L154 premium on this page: one sheet, one sentence -- the block stays quiet when both are the same paper",
        _pb_same is None and "按本页这张单重算" not in _pb_same_txt
        and "清单上" in _pb_same_txt, "same=%r" % (_pb_same,))
    _pb_near = premium_on_page_sheet(_pb_fix, {"amount_cny": 459796.3 - 50.0,
                                               "legs": [{"symbol": "159501", "amount_cny": 1.0}]})
    chk("L155 premium on this page: a rounding-sized difference is the same paper, not a second one",
        _pb_near is None, "near=%r" % (_pb_near,))
    # r1665: the closing bullet read "this ticket is not cheap today" no matter which session
    # priced it. On a Saturday the reader is told to judge a Friday rate by their own day.
    _pb_today = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06", page_day="2026-11-06"))
    _pb_sat = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06", page_day="2026-11-14"))
    _pb_noday = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06"))
    _pb_sat_bullet = "\n".join(l for l in _pb_sat.splitlines() if "卖出的理由" in l)
    _pb_noday_bullet = "\n".join(l for l in _pb_noday.splitlines() if "卖出的理由" in l)
    chk("L258 premium block: 'not cheap today' only on the rate's own day, else names that bar",
        "这张单今天（2026-11-06）不便宜" in _pb_today
        and "2026-11-06 那天不便宜" in _pb_sat_bullet and "今天" not in _pb_sat_bullet
        and "2026-11-06 那天不便宜" in _pb_noday_bullet
        and "今天" not in _pb_noday_bullet,
        _pb_sat_bullet or _pb_sat[-160:])
    # r1504: the last round printed the date mismatch as a sentence above the table. A reader
    # who copies a row out of the table still holds an undated number, and the page's sheet
    # (2026-11-09 prices) and the face's rates (2026-11-06) sit in two different tables.
    _pb_hdr = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09", page_sheet=_pb_sheet))
    chk("L156 premium block: each table's header carries its own date, not just a sentence above it",
        "参考价（2026-11-06）" in _pb_hdr and "同一日的 IOPV（2026-11-06）" in _pb_hdr
        and "买溢价 ¥" in _pb_hdr
        and "本页金额（2026-11-09 价）" in _pb_hdr and "溢价率（2026-11-06 读数）" in _pb_hdr
        and "本表每一列——价格、IOPV、溢价率、全市场排名——都是 **2026-11-06** 那一天的读数；"
            "本页这张单的价是 **2026-11-09** 的" in _pb_hdr,
        _pb_hdr[:200])
    _pb_hdr_same = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06"))
    chk("L157 premium block: on the same session the header still dates itself and drops the mismatch line",
        "参考价（2026-11-06）" in _pb_hdr_same and "两个日子对不上" not in _pb_hdr_same
        and "本页这张单的价是" not in _pb_hdr_same, _pb_hdr_same[:160])
    _pb_unbal = [ln for ln in _pb_hdr.splitlines() if ln.count("**") % 2]
    chk("L158 premium block: no line breaks its own bold -- a sentence that bolds its amounts is not bolding twice",
        not _pb_unbal and "****" not in _pb_hdr, "unbalanced=%r" % (_pb_unbal[:1],))
    # r1465: the gap-history section. The ways it can lie are its own: an absent face would
    # otherwise read as "the gap repeats", a face anchored on another session cannot lend its
    # percentiles to today's sheet, and the repeatable money must come off the face.
    _sg_fix = {"status": "ok", "artifact": "results/etf_book_sibling_gap.json", "session": "2026-11-06",
               "today_gain_cny": 9761.9, "repeatable_gain_cny": 1540.1, "one_off_gain_cny": 8221.8,
               "criteria": {"min_days": 120},
               "pairs": [{"leg_symbol": "159501", "sibling_symbol": "159513",
                          "sibling_name": "纳斯达克100ETF大成", "gap_today_pp": 8.6708,
                          "verdict": "PERSISTENT_GAP", "flags": {"today_is_tail": True},
                          "advice": "x",
                          "stats": {"mean_pp": 0.832, "days": 793, "share_days_positive": 0.70,
                                    "today_percentile": 100.0}}]}
    _sg_txt = "\n".join(sibling_gap_block(_sg_fix, page_bar="2026-11-06"))
    chk("L152 sibling gap block: the saving is split into the part that repeats and the part that does not",
        "9,762" in _sg_txt and "1,540" in _sg_txt and "8,222" in _sg_txt and "793" in _sg_txt,
        _sg_txt[:80])
    _sg_missing = "\n".join(sibling_gap_block({"status": "unreadable",
                                               "artifact": "results/etf_book_sibling_gap.json",
                                               "detail": "face absent"}))
    chk("L153 sibling gap block: an absent face never reads as 'the gap repeats'",
        "说不出它会不会天天有" in _sg_missing and "长期收的（" not in _sg_missing
        and "| 这只票 |" not in _sg_missing)
    _sg_shift = "\n".join(sibling_gap_block(dict(_sg_fix, session="2026-11-05"), page_bar="2026-11-06"))
    chk("L154 sibling gap block: a face anchored on another session refuses to lend its percentiles",
        "两个日子对不上" in _sg_shift)
    # r1667: every "today" in this block was priced off the gap face's own session, so a page
    # rebuilt the next day told the reader about "today's premium" while quoting Friday's bar.
    _sg_same = "\n".join(sibling_gap_block(_sg_fix, page_bar="2026-11-06", page_day="2026-11-06"))
    _sg_next = "\n".join(sibling_gap_block(_sg_fix, page_bar="2026-11-06", page_day="2026-11-14"))
    _sg_noday = "\n".join(sibling_gap_block(_sg_fix, page_bar="2026-11-06"))
    chk("L260 sibling gap: the day word follows page_day -- the face's own session says 今天, a later page names the bar",
        ("只有 今天（2026-11-06） 才有" in _sg_same and "今天价差" not in _sg_same
         and "今天（2026-11-06）价差" in _sg_same)
        and ("今天" not in _sg_next and "2026-11-06价差" in _sg_next)
        and ("只有 今天 才有" in _sg_noday),
        _sg_next[:160])
    # r1803: the face stopped calling every unnamed leg "no sibling on this board". Two different
    # findings now reach this block -- a label whose prices say it is NOT one basket, and a label
    # with no second live ticker -- and the page must print each leg's own reason instead of one
    # blanket sentence, plus the line-move sensitivity so a reader can see the call has margin.
    _sg_fam = dict(_sg_fix,
                   criteria={"min_days": 120, "label_family_gap_median_pp": 0.30},
                   label_family_board_session="2026-11-16",
                   skipped_legs=[{"leg_symbol": "512040", "label": "价值ETF",
                                  "verdict": "CANNOT_VERIFY", "why": "the board writes the same label, ..."},
                                 {"leg_symbol": "159655", "label": "标普ETF",
                                  "verdict": "CANNOT_VERIFY", "why": "no other live ticker writes this label"}],
                   label_family=[{"leg_symbol": "512040", "label": "价值ETF",
                                  "same_label_tickers": 3, "live_alternatives": 1,
                                  "gap_median_pp": 0.385, "state": "LABEL_NOT_A_BASKET"},
                                 {"leg_symbol": "159655", "label": "标普ETF",
                                  "same_label_tickers": 1, "live_alternatives": 0,
                                  "gap_median_pp": None, "state": "NO_ALTERNATIVE"}],
                   label_family_sensitivity=[{"line_pp": 0.25, "accepted": ["510760"], "refused": ["512040"]},
                                             {"line_pp": 0.45, "accepted": ["510760", "512040"], "refused": []}])
    _sg_fam_txt = "\n".join(sibling_gap_block(_sg_fam, page_bar="2026-11-06"))
    chk("L403 sibling gap: a leg whose label the prices refuse is not printed as 'no sibling on the board'",
        "价说它们不是同一个篮子" in _sg_fam_txt and "0.385 pp" in _sg_fam_txt
        and "盘口上没有第二只活着的票写同一个指数名" in _sg_fam_txt
        and "线 0.45 pp 时过线的是 510760、512040" in _sg_fam_txt,
        _sg_fam_txt[-320:])
    # r1805: the label census is a second reader of the same ruler, and its ways of lying are
    # its own -- an absent face read as "nothing on the board lies", a family count quoted as a
    # pair count, a material group whose money the page computes itself, and a face built on an
    # older board session lending its premium snapshot to today.
    _lc_fix = {"status": "ok", "artifact": "results/etf_label_census.json", "session": "2026-11-16",
               "board": {"n_rows": 1667, "n_labels": 1190, "n_labels_multi": 88,
                         "n_pairs": 452, "n_pairs_priced": 416},
               "class_counts": {"ONE_BASKET": 71, "NOT_A_BASKET": 11, "MIXED": 5, "UNPRICED": 1},
               "money": {"total_cost_cny": 33762.8, "groups_over_line": 14,
                         "notional_cny": 100000.0},
               "criteria": {"gap_median_pp": 0.30, "material_gap_pp": 0.50, "min_days": 120},
               "groups": [{"labels": ["科创芯片ETF"], "members": ["589130", "589160"],
                           "money": {"cheapest": "589130", "cheapest_premium_pp": -6.6641,
                                     "dearest": "589160", "dearest_premium_pp": 0.0224,
                                     "spread_pp": 6.6865, "cost_cny": 6687.0, "material": True}},
                          {"labels": ["电池ETF"], "members": ["561160", "561910"],
                           "money": {"cheapest": "561160", "cheapest_premium_pp": -0.3176,
                                     "dearest": "561910", "dearest_premium_pp": 0.2136,
                                     "spread_pp": 0.5312, "cost_cny": 531.2, "material": True}}],
               "lying": [{"label": "有色ETF", "class": "NOT_A_BASKET", "n_live": 2,
                          "n_priced": 1, "worst_pair": 1.3376},
                         {"label": "电池ETF", "class": "MIXED", "n_live": 3,
                          "n_priced": 3, "worst_pair": 0.3772}],
               "partial": [{"label": "科创50ETF", "n_live": 12, "n_priced": 55, "n_pairs": 66}],
               "chains": [],
               "caveats": ["one session of premiums and one price history per pair: the group says "
                           "these tickers hold the same basket, it does not say the basket is worth "
                           "its price"]}
    _lc_txt = "\n".join(label_census_block(_lc_fix, page_bar="2026-11-16", page_day="2026-11-16"))
    chk("L404 label census: the board's own counts and the face's money reach the page, and the "
        "money is the face's number rather than the page's own arithmetic",
        "1,190" in _lc_txt and "**88**" in _lc_txt and "**11**" in _lc_txt
        and "33,763" in _lc_txt and "14" in _lc_txt
        and "**￥6,687**" in _lc_txt and "589130" in _lc_txt,
        _lc_txt[:200])
    chk("L405 label census: a family whose name spans two baskets is named and the clique rule is "
        "printed -- connectivity does not make a group, and an unaccepted chain prices no money",
        "电池ETF" in _lc_txt and "推不出 A 与 C 同篮" in _lc_txt and "一分钱都不算" in _lc_txt,
        _lc_txt[:200])
    chk("L406 label census: a family with unpriced pairs says how many it did not see instead of "
        "reading the missing pairs as baskets",
        "55/66 对" in _lc_txt and "「不知道」，不是「同一篮子」" in _lc_txt,
        _lc_txt[:200])
    _lc_missing = "\n".join(label_census_block({"status": "unreadable",
                                                "artifact": "results/etf_label_census.json",
                                                "detail": "face absent"}))
    chk("L407 label census: an absent face says it cannot read and prints no counts -- 'no label "
        "lies' is not a reading of a missing face",
        "读不到盘口名字账" in _lc_missing and "缺面不读成" in _lc_missing
        and "| 盘口（" not in _lc_missing and "33,763" not in _lc_missing,
        _lc_missing[:200])
    _lc_shift = "\n".join(label_census_block(_lc_fix, page_bar="2026-11-14",
                                             page_day="2026-11-14"))
    chk("L408 label census: a face built on an older board session names that session instead of "
        "letting the premium snapshot pass as the page's day",
        "2026-11-16" in _lc_shift and "的盘口建的" in _lc_shift
        and "本页的价是 **2026-11-14**" in _lc_shift,
        _lc_shift[-220:])
    # r1806: the alias face is the mirror question, and it lies in its own ways -- a line that
    # was never measured printed as measured, a family whose premium is partly unreadable
    # printed as a clean number, and a chain of three printed as one family.
    _al_fix = {"status": "ok", "artifact": "results/etf_alias_census.json", "session": "2026-11-16",
               "panel": {"window_days": 250},
               "board": {"n_in_screen": 578, "n_excluded_short_history": 64, "n_pairs": 2086},
               "verdicts": {"SAME_BASKET": 815, "WALKS_APART": 1271, "DAYS_APART": 164667},
               "n_families_total": 42,
               "families": [{"names": ["稀有金属", "稀有金属ETF"], "members": ["159608", "562800"],
                             "n": 2, "n_names": 2, "unreadable": [],
                             "money": {"cheapest": "159608", "cheapest_premium_pp": -4.16,
                                       "dearest": "562800", "dearest_premium_pp": -0.04,
                                       "spread_pp": 4.12, "cost_cny": 4119.0, "material": True}},
                            {"names": ["保证金", "货币ETF"], "members": ["159001", "511660"],
                             "n": 2, "n_names": 2, "unreadable": ["159001"],
                             "money": {"cheapest": "511660", "cheapest_premium_pp": 0.01,
                                       "dearest": "511660", "dearest_premium_pp": 0.01,
                                       "spread_pp": 0.0, "cost_cny": 0.0, "material": False}}],
               "across": {"n_families": 31, "families_over_material_line": 6,
                          "total_cost_cny": 10236.2},
               "year_line_decision": {"value_pp": 1.0, "decision": "KEEP",
                                      "undetermined_band_pp": [1.0, 8.596],
                                      "recovered_at_3pp": 126,
                                      "accepted_same_name_n": 322, "refused_by_rule": 153},
               "calibration": {"available": True,
                               "accepted_same_name": {"n": 322, "accepted_by_rule": 169,
                                                     "refused_by_rule": 153,
                                                     "by_gate": {"YEAR": 149, "BOTH": 4},
                                                     "drift_buckets": {"1.0-1.5": 43,
                                                                       "1.5-2.0": 45,
                                                                       "2.0-3.0": 38,
                                                                       "3.0+": 27}},
                               "refused_same_name": {"n": 24, "accepted_by_rule": 0,
                                                     "refused_by_rule": 24,
                                                     "by_gate": {"DAY": 0, "YEAR": 1,
                                                                 "BOTH": 23},
                                                     "drift_min": 8.596},
                               "year_line_cost": {"1.0": {"year_line_pp": 1.0,
                                                          "same_name_accepted": 169,
                                                          "price_refused_accepted": 0},
                                                  "3.0": {"year_line_pp": 3.0,
                                                          "same_name_accepted": 295,
                                                          "price_refused_accepted": 0}}},
               "chains": [{"names": ["A", "B", "C"], "members": ["1", "2", "3"], "n": 3,
                           "pairs_not_accepted": [["1", "3"]]}],
               "criteria": {"divergent_pp": 0.50, "share_max": 0.20, "drift_pp_max": 1.0,
                            "material_gap_pp": 0.50, "notional_cny": 100000.0},
               "caveats": []}
    _al_txt = "\n".join(alias_census_block(_al_fix, page_bar="2026-11-16", page_day="2026-11-16"))
    chk("L409 alias census: the face's own counts and money reach the page, and the money is the "
        "face's number rather than the page's own arithmetic",
        "**31**" in _al_txt and "2,086" in _al_txt and "**815**" in _al_txt
        and "￥10,236" in _al_txt and "**￥4,119**" in _al_txt, _al_txt[:200])
    chk("L410 alias census: a member whose premium cannot be read is named, so the money line "
        "cannot pass as a complete one",
        "溢价盘口读不到" in _al_txt and "只会少报不会多报" in _al_txt, _al_txt[-400:])
    chk("L411 alias census: a chain of three is printed as a refused chain, not as one family",
        "连通但不是团" in _al_txt and "一分钱都不算" in _al_txt, _al_txt[-400:])
    _al_nocal = "\n".join(alias_census_block(
        dict(_al_fix, calibration={"available": False, "reason": "label census face absent"}),
        page_bar="2026-11-16", page_day="2026-11-16"))
    chk("L412 alias census: an unmeasured line says it is unmeasured instead of implying it was "
        "calibrated",
        "量不了这把尺子" in _al_nocal and "按声明的线跑出来的" in _al_nocal, _al_nocal[-400:])
    _al_missing = "\n".join(alias_census_block({"status": "unreadable",
                                               "artifact": "results/etf_alias_census.json",
                                               "detail": "face absent"}))
    chk("L413 alias census: an absent face prints no counts -- 'no two names are one basket' is "
        "not a reading of a missing face",
        "读不到别名账" in _al_missing and "缺面不读成" in _al_missing
        and "10,236" not in _al_missing, _al_missing[:200])
    _al_shift = "\n".join(alias_census_block(_al_fix, page_bar="2026-11-14",
                                             page_day="2026-11-14"))
    chk("L414 alias census: a family built on an older board session names it rather than "
        "letting one day's premium pass as the page's day",
        "2026-11-16" in _al_shift and "本页的价是 **2026-11-14**" in _al_shift, _al_shift[-260:])
    # r1807: the face's calibration keys used to carry the opposite set under these names, so
    # the page printed "keeps 163" for a rule that kept 159. The leg pins the nouns, the gate
    # split and the two-sided year-line table, because a wrong noun reads perfectly well.
    chk("L415 alias census: each calibration count is named after the side it is on, the gate "
        "that refused is attributed, and loosening the year line prints what it also lets in",
        "本判据收下 169 对、拒掉 153 对" in _al_txt and "（年门）149 对" in _al_txt
        and "买回多少与混进多少同时给" in _al_txt and "年门的线能校到哪一步" in _al_txt
        and "8.6 pp" in _al_txt and "它管住的是线远的那一侧" in _al_txt
        and "线的决定写在这里" in _al_txt
        and "保住 163" not in _al_txt, _al_txt[:200])
    # r1667: five rounds of this defect were all found by eye, so the family becomes a guard.
    _guard_ok, _guard_find = page_day_debt_guard()
    _ghost = ("def ghost_block(x):\n    return '今天的价差'\n\n"
              "def fixed_block(x, page_day=None):\n    return '今天'\n")
    _ghost_ok, _ghost_find = page_day_debt_guard(_ghost)
    _pd_backup = dict(PAGE_DAY_LEDGER)
    try:
        PAGE_DAY_LEDGER["sibling_gap_block"] = ("owed", "pretend it was never repaired")
        _stale_ok, _stale_find = page_day_debt_guard()
        _owed_probe = page_day_debt_owed()
    finally:
        PAGE_DAY_LEDGER.clear()
        PAGE_DAY_LEDGER.update(_pd_backup)
    # r1675: the last real owed row (capital_block) is repaired, so the ledger is empty on
    # purpose -- asserting `page_day_debt_owed()` is truthy would now demand that some block
    # stay unrepaired. The owed() reading is exercised against the fixture row instead.
    chk("L261 page-day debt: a block that says 今天 without taking a day is caught, and a repaired block left on the ledger turns red",
        _guard_ok and any("sibling_gap_block" in x for x in _owed_probe) and not _ghost_ok
        and any("ghost_block" in x for x in _ghost_find)
        and not any("fixed_block" in x for x in _ghost_find)
        and not _stale_ok and any("sibling_gap_block" in x for x in _stale_find),
        "%s / ghost=%s / stale=%s / owed=%s"
        % (_guard_find[:2], _ghost_find[:2], _stale_find[:2], _owed_probe))
    # r1668: the two halves of the same defect get one leg each -- the shared word function,
    # and the census that reads the artifact the reader opens. The next copy of this defect
    # will appear in whichever half is untested, so neither may rely on the other being green.
    chk("L262 reader day word: 今天 only when the page's day IS the bar, otherwise the bar itself",
        day_word("2026-11-13", "2026-11-13") == "今天（2026-11-13）"
        and day_word("2026-11-14", "2026-11-13") == "2026-11-13"
        and day_word(None, "2026-11-13") == "今天"
        and day_word("2026-11-14", None) == "今天"
        and day_word_adj("2026-11-14", "2026-11-13") == "2026-11-13 的"
        and day_word_adj("2026-11-13", "2026-11-13") == "今天（2026-11-13）的",
        "%r/%r/%r" % (day_word("2026-11-14", "2026-11-13"), day_word(None, "2026-11-13"),
                      day_word_adj("2026-11-14", "2026-11-13")))
    _cm_tomorrow = (_cm_days[-1] + _dt.timedelta(days=1)).isoformat()
    _cm_same = "\n".join(cash_money_block(_cmf_v, page_day=_cm_date))
    _cm_later = "\n".join(cash_money_block(_cmf_v, page_day=_cm_tomorrow))
    chk("L263 cash money: the quote is called 今天 only on its own day, and the bar by name after",
        ("今天（%s）的报价" % _cm_date) in _cm_same
        and ("今天（%s）的报价" % _cm_date) not in _cm_later
        and ("%s 的报价" % _cm_date) in _cm_later
        and ("%s能拿到的" % _cm_date) in _cm_later,
        "same_today=%s later_names=%s"
        % (("今天（%s）的报价" % _cm_date) in _cm_same, ("%s 的报价" % _cm_date) in _cm_later))
    # r1669: the same defect in a table header -- on a Saturday this column printed Friday's
    # close under the words 今日报价, and the reader comparing it with the ticket's date had
    # to guess whether the two numbers came from the same session.
    _cl_same = cash_ladder_header("2026-11-13", "2026-11-13")
    _cl_later = cash_ladder_header("2026-11-14", "2026-11-13")
    chk("L267 cash ladder: the quote column says 今天 on its own day and names the bar after",
        ("今天（2026-11-13） 报价") in _cl_same and "今天报价" not in _cl_same
        and "今天" not in _cl_later and "2026-11-13 报价" in _cl_later
        and _cl_later.count("|") == _cl_same.count("|") == 9,
        "same=%r later=%r" % (_cl_same[:30], _cl_later[:30]))
    chk("L268 cash ladder: with no day on either side the old word stands, no date is invented",
        "今天报价" in cash_ladder_header(None, "2026-11-13")
        and "今天报价" in cash_ladder_header("2026-11-14", None),
        "%r" % (cash_ladder_header("2026-11-14", None)[:30],))
    try:
        try:
            from scripts import live_book_day_words as _DW
        except Exception:
            import live_book_day_words as _DW
        _dw_same_doc = {"generated_for_date": "2026-11-13",
                        "quote": {"evidence_cutoff": "2026-11-13", "line": "今天的报价"}}
        _dw_stale_doc = dict(_dw_same_doc, generated_for_date="2026-11-14")
        _dw_nobar_doc = {"generated_for_date": "2026-11-14", "misc": {"line": "今天没有新 bar"}}
        _dw_clean_doc = {"generated_for_date": "2026-11-14",
                         "quote": {"evidence_cutoff": "2026-11-14", "line": "报价 1.26%"}}
        _dw_same = _DW.census(_dw_same_doc, artifact="fixture")
        _dw_stale = _DW.census(_dw_stale_doc, artifact="fixture")
        _dw_nobar = _DW.census(_dw_nobar_doc, artifact="fixture")
        _dw_clean = _DW.census(_dw_clean_doc, artifact="fixture")
        _dw_dead = _DW.census(None, artifact="fixture")
    except Exception as _dw_e:
        _dw_same = _dw_stale = _dw_nobar = _dw_clean = _dw_dead = {"verdict": repr(_dw_e)}
    chk("L264 day-word census: another bar's 今天 is red, and a today-word with no date is not green",
        _dw_same.get("verdict") == "ANCHORED"
        and _dw_stale.get("verdict") == "DAY_WORD_ON_ANOTHER_DAY"
        and _dw_nobar.get("verdict") == "DAY_WORD_WITHOUT_A_BAR"
        and _dw_clean.get("verdict") == "NO_DAY_WORDS"
        and _dw_dead.get("verdict") == "UNREADABLE",
        "same=%s stale=%s nobar=%s clean=%s dead=%s"
        % (_dw_same.get("verdict"), _dw_stale.get("verdict"), _dw_nobar.get("verdict"),
           _dw_clean.get("verdict"), _dw_dead.get("verdict")))
    _ps_fix = {"status": "ok", "artifact": "results/etf_book_positions.json", "asof": "2026-11-06",
               "verdict": "PRINTED_ROWS_UNDERSELL_THE_BOOK", "printed_rows": 3, "book_rows": 4,
               "unexplained_total_cny": 67289.1, "unexplained_unpriced_rows": 0,
               "ledger_action": "kept",
               "ledger_row": {"bar": "2026-11-06", "risk_book_cny": 392400.9, "cash_cny": 607599.1,
                              "holdings": [{"symbol": "159263", "lots": 687, "price": 1.143,
                                            "amount_cny": 78524.1}]},
               "next_order_base": {"bar": "2026-11-06", "risk_book_cny": 392400.9,
                                   "cash_cny": 607599.1, "holdings": 4},
               "base_divergence_total_cny": 381115.4,
               "replay": {"start_bar": "2026-10-09", "bars": 20, "legs_ret": -0.05999355,
                          "cash_interest_cny": 563.81, "identity_holds": True},
               "accrual": {"status": "NO_NEW_BAR", "from_bar": "2026-11-06", "rows": 0},
               "engine_book": {"tail": {"source": "x"},
                               "divergence": {"k_gap": 0.067852, "notional_gap_cny": 67852.0}}}
    _ps_txt = "\n".join(positions_block(_ps_fix, page_bar="2026-11-06"))
    chk("L158 positions block: the account itself (lots, cash) and the lots the sheet never sells reach the page",
        "392,401" in _ps_txt and "607,599" in _ps_txt and "687" in _ps_txt
        and "67,289" in _ps_txt and "381,115" in _ps_txt and "563.81" in _ps_txt,
        _ps_txt[:80])
    _ps_missing = "\n".join(positions_block({"status": "unreadable",
                                             "artifact": "results/etf_book_positions.json",
                                             "detail": "face absent"}))
    chk("L159 positions block: an absent account face is 'cannot say what is held', never an empty account",
        "说不出已经持有多少" in _ps_missing and "| 代码 |" not in _ps_missing)
    _ps_broken = "\n".join(positions_block(
        dict(_ps_fix, replay=dict(_ps_fix["replay"], identity_holds=False)), page_bar="2026-11-06"))
    chk("L160 positions block: an account whose halves do not add back to NAV is printed as a conflict",
        "恒等不成立" in _ps_broken)
    _ps_nobar = "\n".join(positions_block(_ps_fix, page_bar="2026-11-06"))
    chk("L161 positions block: a bar with no accrual is 'nothing booked yet', not a zero-interest day",
        "今天没有新 bar" in _ps_nobar and "入账 0 行" not in _ps_nobar)
    # r1473: the size-limit section. Its ways to lie: an absent face would read as "the limit
    # is a rule", a face anchored on another session cannot lend its split to today, and the
    # three money pieces must be the face's own numbers rather than a re-derivation here.
    _fp_fix = {"status": "ok", "artifact": "results/etf_book_floor_provenance.json",
               "verdict": "FLOOR_IS_A_BETA_RECIPROCAL", "beta_target": 0.2,
               "published_floor": 0.393073, "evidence_cutoff": "2026-11-06",
               "issuing_cell": {"cell": "window_x_universe", "beta": 0.50881115,
                                "k": 0.39307315, "bars": 306,
                                "window": "common (2025-07-09..2026-10-14)",
                                "universe": "graded (equity,commodity,convertible)"},
               "grid": {"full|all": {"cell": "baseline_published", "k": 0.46025345,
                                     "beta": 0.43454318, "bars": 1658},
                        "common|all": {"cell": "window", "k": 0.41266852,
                                       "beta": 0.48465048, "bars": 306},
                        "full|graded": {"cell": "universe", "k": 0.43219501,
                                        "beta": 0.46275407, "bars": 1658},
                        "common|graded": {"cell": "window_x_universe", "k": 0.39307315,
                                          "beta": 0.50881115, "bars": 306}},
               "effects": {"floor_full_all": 0.46025345, "floor_common_graded": 0.39307315,
                           "window_effect_pp": 3.91, "window_effect_cny": 39121.86,
                           "universe_effect_pp": 1.96, "universe_effect_cny": 19595.37,
                           "interaction_pp": 0.85, "total_gap_pp": 6.72,
                           "total_gap_cny": 67180.3, "window_share_of_gap": 0.582,
                           "universe_share_of_gap": 0.292},
               "not_measured": ["a rolling 306-bar beta path is not computed here"]}
    _vt_fix = {"status": "ok", "artifact": "results/etf_book_vol_target_gate.json",
               "verdict": "STILL_REFUSED",
               "reading": "no arm clears it; the wait in r1428 is not a scaling artifact",
               "arms": [{"arm": "unscaled", "vol_target": None, "word": "REFUSED",
                         "reason": "gate CONDITIONAL,REFUSE; ruler FAIL years_for_half",
                         "cagr_pct": 14.2, "sharpe": 0.945, "maxdd_pct": -18.07,
                         "years_for_half_state": "FAIL", "years_for_half_median": 2.0,
                         "years_for_half_line": 3},
                        {"arm": "vt04", "vol_target": 0.04, "word": "REFUSED",
                         "reason": "gate REFUSE; ruler FAIL years_for_half",
                         "cagr_pct": 9.1, "sharpe": 1.1, "maxdd_pct": -8.2,
                         "years_for_half_state": "FAIL", "years_for_half_median": 1.0,
                         "years_for_half_line": 3}],
               "shape": {"reason": "scaling does move this ruler"}}
    _fp_txt = "\n".join(floor_provenance_block(_fp_fix, vt=_vt_fix, page_bar="2026-11-06",
                                               page_day="2026-11-06"))
    chk("L162 floor section: the size limit is printed as a beta reciprocal with the knob that issued it",
        "倒过来的尺子" in _fp_txt and "window_x_universe" in _fp_txt and "306" in _fp_txt
        and "39,122" in _fp_txt and "58%" in _fp_txt and "度" in _fp_txt
        and "签发了今天的额度" in _fp_txt
        and "今天的额度（k=" in _fp_txt
        or ("签发了今天（2026-11-06）的额度" in _fp_txt
            and "今天（2026-11-06）的额度（k=" in _fp_txt)
        or ("签发 2026-11-06 的额度" in _fp_txt),
        _fp_txt[:80])
    chk("L163 floor section: the vol-target sweep is printed arm by arm and never as a pass",
        "仍被拒" in _fp_txt and "不调档（原书）" in _fp_txt and "4% 波动目标" in _fp_txt
        and "STILL_REFUSED" not in _fp_txt and "| 过门 |" not in _fp_txt
        and "没有一档能过门" in _fp_txt)
    _fp_missing = "\n".join(floor_provenance_block(
        {"status": "unreadable", "artifact": "results/etf_book_floor_provenance.json",
         "detail": "face absent"},
        vt={"status": "unreadable", "artifact": "results/etf_book_vol_target_gate.json",
            "detail": "face absent"}))
    chk("L164 floor section: both absent faces read 'cannot say', never 'the limit is a rule'",
        "说不出它是怎么定的" in _fp_missing and "读不到不等于不能" in _fp_missing
        and "| 这一格 |" not in _fp_missing and "| 波动档 |" not in _fp_missing)
    _fp_shift = "\n".join(floor_provenance_block(
        dict(_fp_fix, evidence_cutoff="2026-11-05"), vt=_vt_fix, page_bar="2026-11-06"))
    chk("L165 floor section: a face anchored on another session refuses to lend its split to today",
        "两个日子对不上" in _fp_shift)
    _fp_later = "\n".join(floor_provenance_block(_fp_fix, vt=_vt_fix, page_bar="2026-11-06",
                                                 page_day="2026-11-14"))
    chk("L265 floor section: a later page names the bar the quota was issued on, never 'today'",
        "今天的额度" not in _fp_later and "签发了2026-11-06 的额度" in _fp_later
        and "与2026-11-06 的额度（k=" in _fp_later and "2026-11-06就能" in _fp_later,
        _fp_later[:160])
    _fp_undated = "\n".join(floor_provenance_block(_fp_fix, vt=_vt_fix, page_bar="2026-11-06"))
    chk("L266 floor section: a page with no day keeps the old wording instead of inventing a day",
        "今天的额度" in _fp_undated and "2026-11-06 的额度" not in _fp_undated,
        _fp_undated[:160])
    # r1502: the premium-forward section. Same family of lies as the premium section above:
    # an absent face would read as "no drift", and the rows / verdict / money must come off
    # the producer (etf_book_order.premium_read), never be typed here.
    _pfw_fix = {"status": "ok", "artifact": "results/etf_premium/PREMIUM-FORWARD.json",
                "face_asof": "2026-11-09", "stale": False, "verdict": "MIXED",
                "horizon": 20, "sentence": "sign is not the same across the book",
                "caveat": "this is not a forecast and not a sell order",
                "rows": [{"symbol": "159501", "bucket": "TOP", "mean_pct": 0.4868, "n": 282,
                          "t": 1.6468, "amount_cny": 78501.0, "same_bucket_move_cny": 382.18},
                         {"symbol": "159577", "bucket": "TOP", "mean_pct": -0.954, "n": 124,
                          "t": -2.6, "amount_cny": 78504.0, "same_bucket_move_cny": -749.0}],
                "missing_legs": [], "cny_total": -366.82}
    _pfw_txt = "\n".join(premium_forward_block(_pfw_fix, page_bar="2026-11-09"))
    chk("L166 premium forward block: what the price did after such a reading reaches the page, priced on the ticket's own amounts",
        "159501" in _pfw_txt and "+0.49%" in _pfw_txt and "159577" in _pfw_txt
        and "-0.95%" in _pfw_txt and "+382" in _pfw_txt and "-749" in _pfw_txt
        and "-367" in _pfw_txt and "MIXED" in _pfw_txt and "not a forecast" in _pfw_txt,
        _pfw_txt[:80])
    _pfw_missing = "\n".join(premium_forward_block(
        {"status": "unreadable", "artifact": "results/etf_premium/PREMIUM-FORWARD.json",
         "detail": "face absent"}))
    chk("L167 premium forward block: an absent face is 'not measured yet', never 'no drift'",
        "还没被量过" in _pfw_missing and "| 代码 |" not in _pfw_missing
        and "没有漂移" not in _pfw_missing.replace("不是「没有漂移」", ""),
        _pfw_missing[:80])
    _pfw_shift = "\n".join(premium_forward_block(
        dict(_pfw_fix, face_asof="2026-11-06"), page_bar="2026-11-09"))
    chk("L168 premium forward block: a face anchored on another session refuses to lend its rows to today",
        "两个日子对不上" in _pfw_shift)
    # r1664: the column header said "今日档位" over a reading taken on another session.
    _pfw_hdr_today = "\n".join(premium_forward_block(
        _pfw_fix, page_bar="2026-11-09", page_day="2026-11-09"))
    _pfw_hdr_old = "\n".join(premium_forward_block(
        _pfw_fix, page_bar="2026-11-09", page_day="2026-11-14"))
    chk("L174 premium forward block: 'today's bucket' only on the reading's own day",
        "今日档位" in _pfw_hdr_today
        and "档位（2026-11-09 的读数）" in _pfw_hdr_old
        and "今日档位" not in _pfw_hdr_old,
        _pfw_hdr_old.splitlines()[:1] and _pfw_hdr_old[:200])
    # r1665: the same session also prices the cross-reference to the previous section.
    _pfw_x_today = "\n".join(premium_forward_block(
        _pfw_fix, page_bar="2026-11-09", page_day="2026-11-09"))
    _pfw_x_sat = "\n".join(premium_forward_block(
        _pfw_fix, page_bar="2026-11-09", page_day="2026-11-14"))
    _pfw_x_none = "\n".join(premium_forward_block(_pfw_fix, page_bar="2026-11-09"))
    _pfw_x_bare = "\n".join(premium_forward_block(
        {k: v for k, v in _pfw_fix.items() if k != "face_asof"},
        page_bar="2026-11-09", page_day="2026-11-09"))
    chk("L259 premium forward block: the 'how much extra did we pay today' cross-reference "
        "follows the reading's session, and an unsigned block claims no day at all",
        "上一节说的是**今天（2026-11-09）多付了多少**" in _pfw_x_today
        and "今天多付了多少" not in _pfw_x_sat
        and "2026-11-09 那天多付了多少" in _pfw_x_sat
        and "今天多付了多少" not in _pfw_x_none
        and "2026-11-09 那天多付了多少" in _pfw_x_none
        and "上一节那份溢价读数多付了多少" in _pfw_x_bare
        and "那天多付了多少" not in _pfw_x_bare,
        "\n".join(_pfw_x_bare.splitlines()[:4]))
    _pfw_cut = "\n".join(premium_forward_block(dict(_pfw_fix, missing_legs=["513100"])))
    chk("L169 premium forward block: a leg with no reading is named as unmeasured, not as zero drift",
        "513100" in _pfw_cut and "没量过" in _pfw_cut)
    # r1562: the verdict has a referent (the funds it measured). A replaced leg set turns
    # yesterday's word into a statement about other funds; the page must say that instead of
    # letting two different samples' verdicts read as one continuous series.
    _pfw_swap = "\n".join(premium_forward_block(dict(
        _pfw_fix, sample_changed=True, sample_signature="3600c87ce854",
        sample_legs=["159519", "159655", "510760", "512040", "513690"],
        sample_previous_legs=["159263", "159501", "159577", "513100", "513690"],
        sample_previous_session="2026-11-10")))
    chk("L169b premium forward block: a replaced sample is said out loud and is not comparable across days",
        "样本被换过" in _pfw_swap and "159263" in _pfw_swap and "159519" in _pfw_swap
        and "不能跨日比较" in _pfw_swap, _pfw_swap[-160:])
    _pfw_same = "\n".join(premium_forward_block(dict(
        _pfw_fix, sample_changed=False, sample_signature="3600c87ce854",
        sample_legs=["159519", "159655", "510760", "512040", "513690"])))
    chk("L169c premium forward block: a same sample says so, and never claims a break it does not have",
        "样本与上一次发布相同" in _pfw_same and "3600c87ce854" in _pfw_same
        and "不能跨日比较" not in _pfw_same, _pfw_same[-160:])

    # r1505: the section dates itself ("rate day 11-06 / price day 11-09") but never said WHY
    # the rate is old or whether it catches up. The board is a realtime print, so a missed
    # session is gone -- the page has to name the day and the next moment a same-day read
    # exists, or the reader waits for a number that will never arrive.
    _gap_one = {"status": "ok", "boards_present": ["2026-11-06"], "n_boards": 1,
                "first_board": "2026-11-06", "last_board": "2026-11-06",
                "coverage_starts": "2026-11-06",
                "sessions_expected": ["2026-11-06", "2026-11-09"],
                "missing": ["2026-11-09"], "n_missing": 1, "recoverable": False,
                "why_unrecoverable": "the board is a realtime print taken after the close, so a "
                                     "rerun photographs the session it runs in, not the one it missed",
                "next_capture_session": "2026-11-10", "next_capture_after": "15:30"}
    _gap_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09", page_sheet=_pb_sheet,
                                       board_gap=_gap_one))
    chk("L170 premium block: a missed board session is named as unrecoverable and the next read is dated",
        "这块板缺了 1 个交易日：2026-11-09" in _gap_txt
        and "重跑也拍不回来" in _gap_txt and "一直停在 **2026-11-06**" in _gap_txt
        and "2026-11-10 15:30 之后" in _gap_txt, "len=%d" % len(_gap_txt))
    _gap_none = dict(_gap_one, sessions_expected=["2026-11-06"], missing=[], n_missing=0,
                     last_board="2026-11-06")
    _gap_none_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-06",
                                            board_gap=_gap_none))
    chk("L171 premium block: a board with no holes says so and does not print a gap",
        "没有缺口" in _gap_none_txt and "缺了" not in _gap_none_txt
        and "2026-11-06" in _gap_none_txt, "len=%d" % len(_gap_none_txt))
    _gap_unk = {"status": "unreadable_calendar", "missing": None, "n_missing": None,
                "next_capture_session": "2026-11-10", "next_capture_after": None}
    _gap_unk_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09",
                                           board_gap=_gap_unk))
    chk("L172 premium block: an unreadable calendar reads as unknown, never as zero holes",
        "未知" in _gap_unk_txt and "不是零" in _gap_unk_txt
        and "没有缺口" not in _gap_unk_txt, "len=%d" % len(_gap_unk_txt))
    # r1509: on 2026-11-10 the board was captured again, so the newest session (11-10) jumped
    # past the one the table can use (11-06, the last board at or before the page's price day).
    # The old wording kept saying "these numbers stop at <newest board>" right under a header
    # naming 11-06 -- the page contradicting itself. Two dates, two facts.
    _gap_ahead = dict(_gap_one, boards_present=["2026-11-06", "2026-11-10"], n_boards=2,
                      last_board="2026-11-10", next_capture_session="2026-11-11")
    _gap_ahead_txt = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09",
                                             page_sheet=_pb_sheet, board_gap=_gap_ahead))
    chk("L173 premium block: a board newer than the rate day is named as a second date, "
        "not as where the numbers freeze",
        "一直停在 **2026-11-10**" not in _gap_ahead_txt
        and "板上最新一版是 **2026-11-10**" in _gap_ahead_txt
        and "上面这张表用的是 2026-11-06" in _gap_ahead_txt
        and "2026-11-10 或更晚" in _gap_ahead_txt, "len=%d" % len(_gap_ahead_txt))
    _gap_held = "\n".join(premium_block(_pb_fix, page_bar="2026-11-09",
                                        page_sheet=_pb_sheet, board_gap=_gap_one))
    chk("L174 premium block: while the board has not moved past the rate day, no second date is invented",
        "上面这张表用的是" not in _gap_held and "一直停在 **2026-11-06**" in _gap_held,
        "len=%d" % len(_gap_held))
    # r1511: once the same-evening top-up lands, the table reads the NEWEST board, so a
    # hole behind it is history, not a reason for the numbers above to sit still. The old
    # wording ("these numbers sit at <board> until someone fetches") is then false.
    _gap_behind = dict(_gap_one, boards_present=["2026-11-06", "2026-11-10"], n_boards=2,
                       last_board="2026-11-10", next_capture_session="2026-11-11")
    _pb_fix_10 = dict(_pb_fix, session="2026-11-10", ticket_session="2026-11-10")
    _gap_behind_txt = "\n".join(premium_block(_pb_fix_10, page_bar="2026-11-10",
                                              page_sheet=_pb_sheet, board_gap=_gap_behind))
    chk("L175 premium block: a hole behind the board the table reads is not a freeze",
        "一直停在" not in _gap_behind_txt
        and "曾经漏过 1 个交易日：2026-11-09" in _gap_behind_txt
        and "2026-11-10**，和本页的价同一天" in _gap_behind_txt
        and "2026-11-11 15:30 之后" in _gap_behind_txt, "len=%d" % len(_gap_behind_txt))

    # r1506: the sheet above and the account below disagreed by a leg and the page printed
    # both without saying which came first. The executed face reconciles them from the stack
    # the ticket was netted through -- and when only lot counts exist it must not invent money.
    _tk_fix = {"as_of": "2026-11-09", "swap_stack": {
        "asof": "2026-11-09", "verdict": "NETTED_WITH_RESIDUE",
        "lot_residue_cny": 139.9, "risk_book_before_cny": 392727.2,
        "risk_book_after_cny": 392587.3,
        "actions": [{"side": "SELL", "symbol": "159501", "lots": 382, "price": 2.055,
                     "amount_cny": 78501.0, "why": "swap 159501 -> 159513"},
                    {"side": "SELL", "symbol": "513100", "lots": 367, "price": 2.142,
                     "amount_cny": 78611.4, "why": "swap 513100 -> 159513"},
                    {"side": "BUY", "symbol": "159513", "lots": 925, "price": 1.697,
                     "amount_cny": 156972.5, "why": "merged buy"}],
        "holdings_after": [{"symbol": "159263"}, {"symbol": "159513"},
                           {"symbol": "159577"}, {"symbol": "513690"}]}}
    _ex_fix = executed_face(_tk_fix)
    chk("L173 executed face: sides sum to their own money and the residue is carried",
        _ex_fix.get("status") == "ok" and _ex_fix.get("priced")
        and abs(_ex_fix["sold_cny"] - (78501.0 + 78611.4)) < 0.01
        and abs(_ex_fix["bought_cny"] - 156972.5) < 0.01
        and abs((_ex_fix.get("lot_residue_cny") or 0) - 139.9) < 0.01,
        "sold=%.2f bought=%.2f" % (_ex_fix.get("sold_cny") or 0, _ex_fix.get("bought_cny") or 0))
    _ex_txt = "\n".join(executed_block(
        _ex_fix, sheet_symbols=["159501", "513100", "513690", "159577", "159263"]))
    chk("L174 executed block: names the legs the sheet has and the account does not, and the net cash direction",
        "清单里有、账上没有：159501、513100" in _ex_txt
        and "账上有、清单里没有：159513" in _ex_txt
        and "净现金流入" in _ex_txt  # bought 156,972 < sold 157,112
        and "手数取整留下 ￥139.90" in _ex_txt, "len=%d" % len(_ex_txt))
    _tk_lots = {"as_of": "2026-11-09",
                "positions": {"ledger_row": {"actions": [
                    {"side": "SELL", "symbol": "159501", "lots": 382},
                    {"side": "BUY", "symbol": "159513", "lots": 925}]}}}
    _ex_lots = executed_face(_tk_lots)
    _ex_lots_txt = "\n".join(executed_block(_ex_lots, sheet_symbols=["159501"]))
    chk("L175 executed face: lots without prices read as lots, and the block refuses to print ￥0",
        _ex_lots.get("status") == "ok" and not _ex_lots.get("priced")
        and "手数不是金额" in _ex_lots_txt and "￥0" not in _ex_lots_txt
        and "| 参考价 |" not in _ex_lots_txt, "len=%d" % len(_ex_lots_txt))
    _ex_none_txt = "\n".join(executed_block(executed_face({"as_of": "2026-11-09"})))
    chk("L176 executed block: a ticket with no trade rows says so, never 'nothing was traded'",
        "没有留下成交行" in _ex_none_txt and "| 方向 |" not in _ex_none_txt
        and "没有成交" not in _ex_none_txt.replace("「没有成交」", ""),
        "len=%d" % len(_ex_none_txt))
    # r1585: measured on the live page -- the same paper said「2026-11-12 成交：换手 1.2598」
    # eight lines above「本 bar 未换仓」. A ticket with no rows on a bar the LEDGER filled is
    # a third state, and it has to name the trade that did happen (with its roster).
    _fills = [{"bar": "2026-11-12", "turnover": 1.259772, "cost_bp_of_nav": 12.6,
               "cost_cny": 1273.67,
               "roster": {"entered": ["159519", "510760"], "exited": ["159263", "159501"],
                          "kept": ["513690"], "n_before": 3, "n_after": 3,
                          "scale_before": 0.700775, "scale_after": 0.909384,
                          "source": "engine state at the fill"}}]
    _ex_lf = executed_face({"as_of": "2026-11-12"}, fills=_fills)
    _ex_lf_txt = "\n".join(executed_block(_ex_lf))
    chk("L177 executed face: a bar the ledger filled is not 'this bar did not trade'",
        _ex_lf.get("status") == "ledger_fill"
        and "没有换仓动作" in _ex_lf_txt and "2026-11-12" in _ex_lf_txt
        and "进：159519、510760" in _ex_lf_txt and "出：159263、159501" in _ex_lf_txt
        and "0.7008 → 0.9094" in _ex_lf_txt and "未换仓" not in _ex_lf_txt,
        "len=%d" % len(_ex_lf_txt))
    _ex_lf_bare = "\n".join(executed_block(
        executed_face({"as_of": "2026-11-12"},
                      fills=[dict(_fills[0], roster=None)])))
    chk("L178 executed face: a fill whose receipt has no roster says so instead of reading 0 names",
        "没有记名册" in _ex_lf_bare and "进：" not in _ex_lf_bare, "len=%d" % len(_ex_lf_bare))
    chk("L179 executed face: another bar's fill is not this ticket's fill",
        executed_face({"as_of": "2026-11-10"}, fills=_fills).get("status") == "none")
    # r1590: the receipt section is the LEDGER's book; the sheet below it may be a different,
    # quota-trimmed book (2026-11-12: the receipt turned 12 names, the sheet lists 5). The
    # page has to say so, from the two name sets -- and stay silent when they are the same.
    _fl_fix = {"status": "ok", "pending": None, "fills": _fills, "last_bar": "2026-11-11",
               "last_cash": 0.2992, "n_fills": 1, "cum_cost_bp": 12.6, "cum_cost_cny": 1273.67}
    _split_txt = "\n".join(fill_block(_fl_fix, sheet={
        "order": [{"symbol": "159519"}, {"symbol": "159655"}, {"symbol": "510210"},
                  {"symbol": "512040"}, {"symbol": "513500"}],
        "n_hold": 5, "k_now": 0.432195}))
    chk("L180 the fill receipt names the book it belongs to when the sheet lists another",
        "这条回执不是这张单的成交" in _split_txt and "**3 名**" in _split_txt
        and "**5 名**" in _split_txt and         "重合 1 名" in _split_txt,
        " | ".join([ln for ln in _split_txt.splitlines() if "回执不是" in ln][:1]) or "(no line)")
    _same_txt = "\n".join(fill_block(_fl_fix, sheet={
        "order": [{"symbol": s} for s in ("159519", "510760", "513690")],
        "n_hold": 3, "k_now": 0.909384}))
    chk("L181 the same book prints no divergence sentence",
        "这条回执不是这张单的成交" not in _same_txt and "不是券商回单" in _same_txt,
        "len=%d" % len(_same_txt))
    # r1514: the per-name decomposition of what the floor cut. Three ways to lie: absent
    # reads as "nothing was cut", rows that do not add up to their own total, and another
    # sheet's table pasted onto this page.
    _kg_dir = tempfile.mkdtemp()
    _kg_rows = [{"symbol": "159501", "price": 2.11, "lots_ordered": 372, "lots_at_rule": 436,
                 "short_lots": 64, "short_shares": 6400, "short_cny": 13504.0,
                 "next_lot_dk_pp": 0.0442},
                {"symbol": "159577", "price": 1.659, "lots_ordered": 473, "lots_at_rule": 554,
                 "short_lots": 81, "short_shares": 8100, "short_cny": 13437.9,
                 "next_lot_dk_pp": 0.011}]
    _kg_fix = {"face": "etf_book_k_gap", "bar": "2026-11-10", "decision_bar": "2026-11-10",
               "k_now": 0.393073, "k_rule": 0.460253, "dk_pp": 6.718,
               "nav_sizing_cny": 1000000.0, "nav_account_cny": 1007436.0,
               "permission_floor": 0.393073, "rows": _kg_rows,
               "short_total_cny": 26941.9, "short_share_of_book_pct": 5.85,
               "account_base_gap_cny": 63652.14,
               "cheapest_next_lot": _kg_rows[1], "unpriced_rows": [],
               "ticket_file": "TICKET-2026-11-10.json", "verdict": "FLOOR_CUT_THIS_SHEET"}
    _kg_path = os.path.join(_kg_dir, "k_gap.json")
    with open(_kg_path, "w", encoding="utf-8") as _fh:
        json.dump(_kg_fix, _fh, ensure_ascii=False)
    _kg = k_gap_face(_kg_path, page_bar="2026-11-10", ticket_file="TICKET-2026-11-10.json")
    _kg_txt = "\n".join(k_gap_block(_kg, page_bar="2026-11-10"))
    chk("L177 k-gap face: the live-shaped face passes its own arithmetic check and prints one row per name",
        _kg.get("status") == "ok" and len(_kg.get("rows") or []) == 2
        and "| 159501 |" in _kg_txt and "| 159577 |" in _kg_txt
        and "13,437.90" in _kg_txt
        and _kg_txt.count("**") % 2 == 0 and "****" not in _kg_txt,
        "status=%s bold=%d" % (_kg.get("status"), _kg_txt.count("**")))
    _kg_absent = k_gap_face(os.path.join(_kg_dir, "absent.json"), page_bar="2026-11-10")
    _kg_absent_txt = "\n".join(k_gap_block(_kg_absent))
    chk("L178 k-gap block: a missing decomposition reads 'cut somewhere, we cannot say where', "
        "never a zero table",
        _kg_absent.get("status") == "unreadable" and "不知道裁在哪几名身上" in _kg_absent_txt
        and "再买一手要上调 k" not in _kg_absent_txt,
        "status=%s" % _kg_absent.get("status"))
    _kg_bad = dict(_kg_fix, short_total_cny=30000.0)
    _kg_bad_path = os.path.join(_kg_dir, "bad.json")
    with open(_kg_bad_path, "w", encoding="utf-8") as _fh:
        json.dump(_kg_bad, _fh, ensure_ascii=False)
    _kg_inc = k_gap_face(_kg_bad_path, page_bar="2026-11-10")
    _kg_inc_txt = "\n".join(k_gap_block(_kg_inc))
    chk("L179 k-gap block: rows that do not add up to the face's own total are refused, not printed",
        _kg_inc.get("status") == "inconsistent" and "加不起来的表" in _kg_inc_txt
        and "| 159501 |" not in _kg_inc_txt, "status=%s" % _kg_inc.get("status"))
    _kg_stale = k_gap_face(_kg_path, page_bar="2026-11-11",
                           ticket_file="TICKET-2026-11-10.json")
    _kg_stale_txt = "\n".join(k_gap_block(_kg_stale, page_bar="2026-11-11"))
    chk("L180 k-gap block: another bar's sheet is refused rather than pasted onto today's prices",
        _kg_stale.get("status") == "mismatch" and "不把另一张单的手数贴到这页上" in _kg_stale_txt
        and "| 159577 |" not in _kg_stale_txt, "reason=%s" % _kg_stale.get("mismatch_reason"))
    _kg_other_ticket = k_gap_face(_kg_path, page_bar="2026-11-10",
                                  ticket_file="TICKET-2026-11-11.json")
    chk("L181 k-gap face: a face built from another ticket is caught even when the bar matches",
        _kg_other_ticket.get("status") == "mismatch"
        and "TICKET-2026-11-11" in (_kg_other_ticket.get("mismatch_reason") or ""),
        "reason=%s" % _kg_other_ticket.get("mismatch_reason"))
    # L182-L184 (r1540): the page's own pricing day and the page's data cut are two
    # quantities. Only one of them used to be printed, which is exactly how the suite's
    # stale-page leg ended up comparing the page with itself.
    _pp_ok = dict(page)
    _pp_ok["priced_bar"] = _pp_ok["evidence_cutoff"] = "2026-11-10"
    # r1662: the sheet's own day is part of this fixture now -- a page titled for a later day
    # than its bar is a different sentence (L251), and L182 is about the pair being printed.
    _pp_ok["generated_for_date"] = "2026-11-10"
    _pp_ok_txt = render_md(_pp_ok)
    chk("L182 page: the pricing day and the data cut are printed side by side",
        "定价 2026-11-10" in _pp_ok_txt and "数据截止日也是 2026-11-10" in _pp_ok_txt)
    _pp_off = dict(page)
    _pp_off["priced_bar"] = "2026-11-05"
    _pp_off["evidence_cutoff"] = "2026-11-10"
    _pp_off_txt = render_md(_pp_off)
    chk("L183 page: a page priced on an older bar than its numbers says so outright",
        "本页定价 2026-11-05，但整页数字算到 2026-11-10" in _pp_off_txt
        and "碰巧是同一天" not in _pp_off_txt)
    _pp_none = dict(page)
    _pp_none["priced_bar"] = None
    chk("L184 page: with no pricing day the sentence is not printed at all (no blank claim)",
        "碰巧是同一天" not in render_md(_pp_none)
        and "整页数字算到" not in render_md(_pp_none))
    # L250-L251 (r1662): the coincidence sentence needs the sheet's own day before it may use
    # the word "today". Every Saturday and holiday the page is titled for today while every
    # number sits on the last bar -- there the old wording asserted a coincidence about a day
    # the reader is not having. One leg per side so a fix that just deletes the sentence fails.
    _pp_sameday = dict(_pp_ok, generated_for_date="2026-11-10")
    chk("L250 page: on the bar's own day the coincidence sentence still says 'today'",
        "今天这两个碰巧是同一天" in render_md(_pp_sameday),
        "gen=%s" % _pp_sameday.get("generated_for_date"))
    _pp_weekend = dict(_pp_ok, generated_for_date="2026-11-14")
    _pp_weekend_txt = render_md(_pp_weekend)
    chk("L251 page: a sheet titled for a later day than its bar never says 'today' about it",
        "今天这两个" not in _pp_weekend_txt
        and "却都不是今天" in _pp_weekend_txt
        and "2026-11-14" in _pp_weekend_txt, "bar=%s" % _pp_ok.get("priced_bar"))
    # L252-L255 (r1663): the same sweep one section down. The evening-quote block also said
    # "tonight" and "today", and it is rebuilt on Saturdays while the newest bar is Friday's
    # close. One leg per side, so a fix that only deletes the words fails; one leg for the
    # heading of the branch that is not current, which claimed "yesterday" too.
    _cur_today_txt = "\n".join(live_quote_block(_ql_cur, page_day="2026-11-04"))
    chk("L252 live quote: on the bar's own day the section names that bar, never 'tonight'",
        "2026-11-04 的收盘，面板自己有了" in _cur_today_txt
        and "这一节今天" in _cur_today_txt and "今晚" not in _cur_today_txt,
        "tonight=%s" % ("今晚" in _cur_today_txt))
    _cur_sat_txt = "\n".join(live_quote_block(_ql_cur, page_day="2026-11-14"))
    chk("L253 live quote: a sheet rebuilt after the close never promises tonight, and names the bar",
        "今晚" not in _cur_sat_txt and "这一节今天" not in _cur_sat_txt
        and "2026-11-04" in _cur_sat_txt and "不是今天" in _cur_sat_txt,
        "tonight=%s" % ("今晚" in _cur_sat_txt))
    _same_today_txt = "\n".join(live_quote_block(_ql_same, page_day="2026-11-03"))
    _same_sat_txt = "\n".join(live_quote_block(_ql_same, page_day="2026-11-14"))
    chk("L254 live quote: 'no new answer today' only when today is the bar, else both stops named",
        "这一问今天没有新答案" in _same_today_txt
        and "这一问今天" not in _same_sat_txt and "不是今天" in _same_sat_txt,
        "today=%s sat=%s" % ("这一问今天没有新答案" in _same_today_txt,
                             "这一问今天" in _same_sat_txt))
    _behind_head = "\n".join(live_quote_block(_ql_behind, page_day="2026-11-14"))
    chk("L255 live quote: the not-yet-current heading claims neither yesterday nor today",
        "昨天" not in _behind_head and "今天值多少" not in _behind_head
        and "这本书值多少" in _behind_head, _behind_head.splitlines()[0][:48])
    # L185-L189 (r1541): the page's two days are copied out of the ticket while the page is
    # built, so printed alone they compare one document with itself. Walk the link the page
    # publishes and read the file a reader is about to open -- and an unopened file is not
    # an agreeing one.
    import tempfile as _tf
    _tk_root = _tf.mkdtemp(prefix="tkdays-")

    def _w_ticket(name, doc):
        with open(os.path.join(_tk_root, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    _pg_ref = {"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
               "sources": {"ticket": "t_same.json"}}
    _w_ticket("t_same.json", {"as_of": "2026-11-10", "evidence_cutoff": "2026-11-10",
                              "book_decided_at": "2026-10-14",
                              "reprice": {"priced_bar": "2026-11-10"}})
    _td_same = ticket_days_of(_pg_ref, root=_tk_root)
    chk("L185 ticket link: the named file writes the page's two days -> AGREE",
        _td_same.get("verdict") == "AGREE"
        and _td_same.get("priced_bar") == "2026-11-10", str(_td_same.get("detail"))[:60])
    _w_ticket("t_next.json", {"as_of": "2026-11-11", "evidence_cutoff": "2026-11-11",
                              "reprice": {"priced_bar": "2026-11-11"}})
    _td_next = ticket_days_of({"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
                               "sources": {"ticket": "t_next.json"}}, root=_tk_root)
    chk("L186 ticket link: a ticket that advanced a session -> DIFFERENT_DAYS, not silence",
        _td_next.get("verdict") == "DIFFERENT_DAYS"
        and "2026-11-11" in str(_td_next.get("detail")), str(_td_next.get("detail"))[:80])
    _td_gone = ticket_days_of({"priced_bar": "2026-11-10",
                               "evidence_cutoff": "2026-11-10",
                               "sources": {"ticket": "t_nope.json"}}, root=_tk_root)
    chk("L187 ticket link: a missing file reads UNREADABLE, never agreement",
        _td_gone.get("verdict") == "UNREADABLE" and _td_gone.get("agree") is None,
        str(_td_gone.get("detail"))[:60])
    _td_nopath = ticket_days_of({"priced_bar": "2026-11-10", "sources": {}}, root=_tk_root)
    chk("L188 ticket link: a page that names no ticket file cannot be called consistent",
        _td_nopath.get("verdict") == "UNREADABLE")
    _md_same = "\n".join(ticket_days_block(_td_same))
    _md_gone = "\n".join(ticket_days_block(_td_gone))
    _md_diff = "\n".join(ticket_days_block(_td_next))
    chk("L189 page: the link section says 'agree', 'a different world' or 'unreadable'",
        "对得上" in _md_same and "读不出来" in _md_gone and "对不上" in _md_diff)
    # L190-L195 (r1542): the card is the third paper. It was only ever asked for its PRICING
    # day (`priced_faces`), while its data cut sits on the top level -- so a card priced on
    # today's bar with numbers cut a session earlier still rode along on SAME_DAY.
    def _w_card(name, doc):
        with open(os.path.join(_tk_root, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    _w_card("c_same.json", {"evidence_cutoff": "2026-11-10",
                            "sheet": {"as_of_bar": "2026-11-10",
                                      "book_decided_at": "2026-10-14"}})
    _cd_same = card_days_of({"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
                             "sources": {"card": "c_same.json"}}, root=_tk_root)
    chk("L190 card link: the named card writes the page's two days -> AGREE",
        _cd_same.get("verdict") == "AGREE"
        and _cd_same.get("priced_source") == "sheet.as_of_bar",
        str(_cd_same.get("detail"))[:60])
    _w_card("c_old.json", {"evidence_cutoff": "2026-11-07",
                           "sheet": {"as_of_bar": "2026-11-07"}})
    _cd_old = card_days_of({"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
                            "sources": {"card": "c_old.json"}}, root=_tk_root)
    chk("L191 card link: a card a session behind -> DIFFERENT_DAYS naming both days",
        _cd_old.get("verdict") == "DIFFERENT_DAYS"
        and "2026-11-07" in str(_cd_old.get("detail")), str(_cd_old.get("detail"))[:80])
    _w_card("c_future.json", {"evidence_cutoff": "2026-11-07",
                              "sheet": {"as_of_bar": "2026-11-10"}})
    _cd_future = card_days_of({"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-07",
                               "sources": {"card": "c_future.json"}}, root=_tk_root)
    chk("L192 card: priced off its own numbers' future is PRICED_AFTER_CUT, not a pass",
        ((_cd_future.get("days") or {}).get("verdict")) == "PRICED_AFTER_CUT",
        str((_cd_future.get("days") or {}).get("detail"))[:70])
    _cd_gone = card_days_of({"priced_bar": "2026-11-10", "evidence_cutoff": "2026-11-10",
                             "sources": {"card": "c_nope.json"}}, root=_tk_root)
    chk("L193 card link: a missing file reads UNREADABLE, never agreement",
        _cd_gone.get("verdict") == "UNREADABLE" and _cd_gone.get("agree") is None,
        str(_cd_gone.get("detail"))[:60])
    _cd_nopath = card_days_of({"priced_bar": "2026-11-10", "sources": {}}, root=_tk_root)
    chk("L194 card link: a page that names no card file cannot be called consistent",
        _cd_nopath.get("verdict") == "UNREADABLE")
    _md_c_same = "\n".join(card_days_block(_cd_same))
    _md_c_gone = "\n".join(card_days_block(_cd_gone))
    _md_c_diff = "\n".join(card_days_block(_cd_old))
    chk("L195 page: the card section says 'agree', 'a different world' or 'unreadable'",
        "对得上" in _md_c_same and "读不出来" in _md_c_gone and "对不上" in _md_c_diff)
    shutil.rmtree(_tk_root, ignore_errors=True)
    # ---- r1543: the page says which of its sections are not today's numbers -----------
    chk("L196 section bars: no face reads as 'nothing to say', never as one bar everywhere",
        section_bars_block(None) == [] and section_bars_block({}) == [])
    _sb_doc = {"priced_bar": "2026-11-10",
               "a": {"evidence_cutoff": "2026-11-10"},
               "b": {"evidence_cutoff": "2026-10-30"}}
    _sb_mixed = section_bars_face(_sb_doc)
    _sb_lines = "\n".join(section_bars_block(_sb_mixed))
    chk("L197 section bars: a mixed page names the off-headline section and its day",
        "`b` 2026-10-30" in _sb_lines and "1 个在 2026-11-10" in _sb_lines
        and "不是今天的仓位" in _sb_lines, _sb_lines[:90])
    _sb_one = "\n".join(section_bars_block(section_bars_face(
        {"priced_bar": "2026-11-10", "a": {"evidence_cutoff": "2026-11-10"},
         "b": {"panel_last_bar": "2026-11-10"}})))
    chk("L198 section bars: a page on one bar says so in one line", "全部定价在" in _sb_one,
        _sb_one[:80])
    # r2385: the page must print the count its own face published. n - len(off) also counts
    # a section that carries two dates (n_undated_mixed), so the page read 73 while the
    # face that fed it read 72 -- both directions are pinned here.
    _sb_q = {"headline_bar": "2026-12-01", "n_sections": 5, "n_on_headline": 2,
             "oldest": "2026-11-18", "max_lag_sessions": 9, "unknown_sections": [],
             "off_headline": [{"key": "live_quote", "bar": "2026-11-18", "lag_sessions": 9},
                              {"key": "width_fit", "bar": "2026-11-26", "lag_sessions": 3}]}
    _sb_q_lines = "\n".join(section_bars_block(_sb_q))
    chk("L198b section bars: the page quotes the face's own on-headline count",
        "**2 个在 2026-12-01**" in _sb_q_lines
        and "另有 1 节自己带着不止一个日期" in _sb_q_lines, _sb_q_lines[:140])
    _sb_q1 = dict(_sb_q, n_on_headline=3)
    chk("L198c section bars: when the face says 3 and the arithmetic says 3, no caveat",
        "另有" not in "\n".join(section_bars_block(_sb_q1)))
    _sb_unk = section_bars_face({"priced_bar": "2026-11-10", "a": {"evidence_cutoff": "2026-11-10"},
                                 "scalar-ish": {"value": 1}})
    chk("L199 section bars: a section with no date is counted as unverifiable, not as today",
        "不带任何日期字段" in "\n".join(section_bars_block(_sb_unk)))
    # ---- r2478: what one book day is worth for the sections reading a newer bar --------
    chk("L199b ahead day weight: a missing face prints nothing; a zero-ahead day names the face",
        ahead_day_weight_block(None) == []
        and "没有任何节读着比页头更新" in "\n".join(ahead_day_weight_block(
            {"schema": "etf_book_ahead_day_weight/v1", "n_ahead": 0,
             "verdict": "NO_AHEAD", "evidence_cutoff": "2026-12-04"}))
        and "2026-12-04" in "\n".join(ahead_day_weight_block(
            {"schema": "etf_book_ahead_day_weight/v1", "n_ahead": 0,
             "verdict": "NO_AHEAD", "evidence_cutoff": "2026-12-04"})))
    _adw_moved = {"schema": "etf_book_ahead_day_weight/v1", "n_ahead": 3,
                  "verdict": "AHEAD_DAY_HAS_WEIGHT",
                  "top_money_day": {"path": "/fill/buy_cny", "delta": -12345.0},
                  "top_unit_day": {"path": "/fill/k_now", "delta": 0.0125}}
    _adw_l = "\n".join(ahead_day_weight_block(_adw_moved))
    chk("L199c ahead day weight: a weighted day prints the money leaf, the unit leaf, the caveat",
        "¥12,345" in _adw_l and "/fill/k_now" in _adw_l and "量级参照" in _adw_l, _adw_l[:120])
    chk("L199d ahead day weight: 'measured zero' and 'cannot measure' are different sentences",
        "一个叶子都没变" in "\n".join(ahead_day_weight_block(
            {"schema": "etf_book_ahead_day_weight/v1", "n_ahead": 2,
             "verdict": "AHEAD_DAY_IS_FLAT"}))
        and "量不了" in "\n".join(ahead_day_weight_block(
            {"schema": "etf_book_ahead_day_weight/v1", "n_ahead": 2,
             "verdict": "AHEAD_NOT_COMPARABLE"})))
    chk("L199e ahead day weight: a face with the wrong schema reads as missing, not as an old one",
        ahead_day_weight_face(os.path.join(ROOT, "results", "does-not-exist.json")) is None
        and ahead_day_weight_face(__file__) is None)
    _md_adw = render_md(dict(page, ahead_day_weight=_adw_moved),
                        sb=section_bars_face(page))
    # r2656: the live page can itself carry an ahead section (2026-12-09: three did), and
    # this leg read that as "the scale printed without a face". The comparison side is a
    # page with the face stripped, so the leg tests the branch rather than today's data.
    _page_wo_adw = dict((k, v) for k, v in page.items() if k != "ahead_day_weight")
    chk("L199f page: the scale sits on the rendered page when (and only when) a section is ahead",
        "量级参照" in _md_adw
        and "量级参照" not in render_md(_page_wo_adw, sb=section_bars_face(page)))
    _md_sb = render_md(page, sb=section_bars_face(page))
    chk("L200 page: the dated-sections sentence is on the rendered page, and only with a face",
        "个带日期的节" in _md_sb and "个带日期的节" not in render_md(page))
    # ---- r1573: the page says whether the book may take new money ----------------------
    import tempfile as _tf
    import types as _types
    _adm_dir = _tf.mkdtemp(prefix="ceo_adm_")
    _adm_gate = os.path.join(_adm_dir, "YEAR-GATE.json")
    with open(_adm_gate, "w", encoding="utf-8") as _fh:
        json.dump({"asof": "2026-11-12T06:28:34+0800",
                   "data": {"last": "2026-11-11"},
                   "gate_rules": {"top2_share_max": 0.7},
                   "books": [{"book": "nobond_vt08_adopted", "verdict": "CONDITIONAL",
                              "checks": {"Y4_top2_share": False},
                              "year_metrics": {"top2_share": 0.7067,
                                               "top2_share_full_only": 0.7278,
                                               "positive_years": 7, "years": 7,
                                               "median": 5.61, "worst": 1.9},
                              "margin_to_line": 0.0067,
                              "prior": {"verdict": "ADMIT", "top2_share": 0.6855},
                              "verdict_changed_from_prior": True,
                              "capacity_cny_1day_5pct": 48670000.0}]}, _fh)
    _ad = admission_face("2026-11-11", path=_adm_gate)
    chk("L201 admission: verdict and the bar it was computed on are copied, not re-judged",
        _ad["status"] == "ok" and _ad["verdict"] == "CONDITIONAL"
        and _ad["evidence_cutoff"] == "2026-11-11" and _ad["failed"] == ["Y4_top2_share"],
        "%s @%s" % (_ad.get("verdict"), _ad.get("evidence_cutoff")))
    _ad_md = "\n".join(admission_block(_ad))
    chk("L202 admission: the page prints the gate's own sentences (both calibers, the flip)",
        "准入判决" in _ad_md and "口径并列" in _ad_md and "本判决翻面" in _ad_md, _ad_md[:60])
    _ad_miss = admission_face("2026-11-11", path=os.path.join(_adm_dir, "nope.json"))
    chk("L203 admission: an unreadable gate is 'cannot verify', never a pass",
        _ad_miss["status"] == "unreadable"
        and "不等于准入通过" in "\n".join(admission_block(_ad_miss)), _ad_miss.get("why") or "")
    _adm_gate2 = os.path.join(_adm_dir, "other.json")
    with open(_adm_gate2, "w", encoding="utf-8") as _fh:
        json.dump({"asof": "2026-11-12T06:28:34+0800", "data": {"last": "2026-11-11"},
                   "gate_rules": {"top2_share_max": 0.7}, "books": []}, _fh)
    _ad_other = admission_face("2026-11-11", path=_adm_gate2)
    chk("L204 admission: a gate that never judged this book is 'unevaluated', not a pass",
        _ad_other["status"] == "unevaluated", _ad_other["status"])
    _fake = _types.SimpleNamespace(
        admission_read=lambda last_bar=None, path=None: {
            "readable": True, "found": True, "verdict": "ADMIT", "data_last": "2026-11-11",
            "checks": {}, "year_metrics": {},
            "phase": {"state": "UNADJUDICABLE_PHASE", "median_top2_share": 0.7889,
                      "spread_pp": 9.04, "margin_pp": 8.89, "data_last": "2026-11-09"}},
        admission_md=lambda ad, last_bar=None: ["## 准入判决（这本书能不能吃新增资本）", "",
                                                "- stub", ""])
    _ad_f = admission_face("2026-11-11", order_mod=_fake)
    chk("L205 admission: a phase face on another panel is a panel gap, not a book reversal",
        _ad_f["clash"] and _ad_f["panel_gap"],
        "clash=%s gap=%s" % (_ad_f["clash"], _ad_f["panel_gap"]))
    chk("L206 page: the admission sits above the buy list, not below it",
        "准入判决" in _md and _md.index("准入判决") < _md.index("下单清单"))
    # ---- r1613: the rung sweep behind the verdict (the ladder was already priced) ---------
    _vl_path = os.path.join(_adm_dir, "VT-LADDER.json")
    with open(_vl_path, "w", encoding="utf-8") as _fh:
        json.dump({"face": "etf_book_vt_ladder", "evidence_cutoff": "2026-11-12",
                   "answer": {"answer": "LADDER_HAS_RUNG"},
                   "rungs": [
                       {"rung": "vt08", "vol_target": 0.08, "verdict": "CONDITIONAL",
                        "cagr_pct": 0.1162, "maxdd_pct": -0.1056, "sharpe": 1.142},
                       {"rung": "vt15", "vol_target": 0.15, "verdict": "ADMIT",
                        "cagr_pct": 0.1437, "maxdd_pct": -0.1604, "sharpe": 0.998},
                       {"rung": "none", "vol_target": None, "verdict": "ADMIT",
                        "cagr_pct": 0.1575, "maxdd_pct": -0.1604, "sharpe": 1.012}]}, _fh)
    _vl = vt_ladder_face(path=_vl_path)
    chk("L207 ladder: the highest-Sharpe rung is printed together with its verdict",
        _vl["readable"] and _vl["best_sharpe"]["rung"] == "vt08"
        and _vl["best_sharpe"]["verdict"] == "CONDITIONAL", str(_vl.get("best_sharpe")))
    _vl_md = "\n".join(vt_ladder_block(_vl))
    chk("L208 ladder: the page says clearing the gate and being the better book are different",
        "换档扫描" in _vl_md and "过闸与夏普不是同一档" in _vl_md and "vt15" in _vl_md,
        _vl_md[:80])
    _vl_miss = vt_ladder_face(path=os.path.join(_adm_dir, "nope.json"))
    chk("L209 ladder: an unreadable sweep is 'cannot verify', never 'no other rung'",
        not _vl_miss["readable"]
        and "不等于「没有别的档能过闸」" in "\n".join(vt_ladder_block(_vl_miss)),
        _vl_miss.get("why") or "")
    # ---- r1614: the ladder answers on ONE calendar (path test before adoption) ------------
    _vp_path = os.path.join(_adm_dir, "VT-PHASES.json")
    with open(_vp_path, "w", encoding="utf-8") as _fh:
        json.dump({"face": "etf_book_vt_phases", "evidence_cutoff": "2026-11-12",
                   "hero": "four phases, one gate",
                   "gate_rules": {"top2_share_max": 0.70},
                   "phases": ["2020-01-02", "2020-01-09", "2020-01-16", "2020-01-23"],
                   "answer": {"answer": "NO_RUNG_SURVIVES",
                              "detail": "every rung is refused on at least one phase"},
                   "books": [
                       {"rung": "vt15", "judgement": {
                           "phases": 4, "pass_phases": 1, "top2_min": 0.6702,
                           "top2_max": 0.8415, "spread": 0.1713,
                           "margin_to_line": -0.1415, "verdict": "PHASE_DEPENDENT"}},
                       {"rung": "vt20", "judgement": {
                           "phases": 4, "pass_phases": 2, "top2_min": 0.6646,
                           "top2_max": 0.7966, "spread": 0.1320,
                           "margin_to_line": -0.0966, "verdict": "PHASE_DEPENDENT"}}]}, _fh)
    _vp = vt_phases_face(path=_vp_path)
    chk("L210 phases: the pass count per rung is copied off the face, not recomputed here",
        _vp["readable"] and [(b["rung"], b["pass_phases"]) for b in _vp["books"]]
        == [("vt15", 1), ("vt20", 2)], str([(b["rung"], b["pass_phases"]) for b in _vp["books"]]))
    _vp_md = "\n".join(vt_phases_block(_vp))
    chk("L211 phases: the page says every rung loses at least one calendar, and names the widest",
        "每一档都至少有一条日历被拒" in _vp_md and "vt15" in _vp_md
        and "17.13pp" in _vp_md and "科学债" in _vp_md, _vp_md[:100])
    _vp_miss = vt_phases_face(path=os.path.join(_adm_dir, "nope-vp.json"))
    chk("L212 phases: an unreadable phase face cannot be read as 'the ladder was tested'",
        not _vp_miss["readable"]
        and "不等于「换档已经试过了」" in "\n".join(vt_phases_block(_vp_miss)),
        _vp_miss.get("why") or "")
    # the sign of the margin decides the sentence: a negative margin has already crossed
    # the line, so saying "only 14pp short" would describe the opposite situation.
    _vp_neg = {"readable": True, "line": 0.70, "phases": ["a", "b"],
               "answer": {"answer": "NO_RUNG_SURVIVES"},
               "books": [{"rung": "x", "pass_phases": 1, "phases": 2, "top2_min": 0.67,
                          "top2_max": 0.84, "spread": 0.17, "margin_to_line": -0.14,
                          "verdict": "PHASE_DEPENDENT"}]}
    _vp_pos = {"readable": True, "line": 0.70, "phases": ["a", "b"],
               "answer": {"answer": "RUNG_SURVIVES_PATH_TEST"},
               "books": [{"rung": "y", "pass_phases": 2, "phases": 2, "top2_min": 0.60,
                          "top2_max": 0.62, "spread": 0.02, "margin_to_line": 0.08,
                          "verdict": "ADOPTABLE"}]}
    chk("L213 phases: the margin's sign picks the sentence (crossed vs still inside)",
        "超出闸线 14.00pp" in "\n".join(vt_phases_block(_vp_neg))
        and "仍在线内 8.00pp" in "\n".join(vt_phases_block(_vp_pos)),
        "\n".join(vt_phases_block(_vp_neg))[:120])
    # ---- r1615: the same line, read on a book that makes no decisions ----------------------
    _vp_ref = dict(_vp)
    _vp_ref["reference"] = {"verdict": "REFERENCE_ALSO_REFUSED", "top2_min": 1.4658,
                            "top2_max": 1.4969, "top2_median": 1.4831, "pass_phases": 0,
                            "phases": 4, "cagr_pct": 0.045,
                            "names_alive_at_start": 194,
                            "method": "equal_weight_daily_rebalance_zero_cost"}
    _vp_ref["books"] = [dict(_vp["books"][0], top2_vs_reference=0.5674),
                        dict(_vp["books"][1], top2_vs_reference=0.5371)]
    _vp_ref_md = "\n".join(vt_phases_block(_vp_ref))
    chk("L214 phases: a reference the line also refuses is printed as the ruler's problem",
        "同一个池子等权全持" in _vp_ref_md and "146.6%" in _vp_ref_md
        and "分母是各年净收益之和" in _vp_ref_md and "不构成任何一档被采纳的理由" in _vp_ref_md,
        _vp_ref_md[-260:])
    _vp_ok = dict(_vp)
    _vp_ok["reference"] = {"verdict": "REFERENCE_CLEARS", "pass_phases": 4, "phases": 4,
                           "top2_median": 0.55}
    _vp_ok_md = "\n".join(vt_phases_block(_vp_ok))
    chk("L215 phases: a reference that clears must NOT excuse the rungs",
        "反向对照" in _vp_ok_md and "分母是各年净收益之和" not in _vp_ok_md,
        _vp_ok_md[-200:])
    # ---- r1616: the scale-free companion, read off the face's own block --------------------
    _vp_d2 = dict(_vp_ref)
    _vp_d2["drop_two"] = {
        "verdict": "BOOKS_STAND_WITHOUT_THEIR_TWO_BEST_YEARS",
        "reference_retained": [-0.5371, -0.5314, -0.5093, -0.4996],
        "statistic": "cagr without the two best years over full cagr",
        "book_retained_min": 0.2051, "book_retained_max": 0.6618,
        "more_robust": ["vt15", "vt20"], "less_robust": []}
    _vp_d2_md = "\n".join(vt_phases_block(_vp_d2))
    chk("L216 phases: the scale-free companion is printed with its own numbers",
        "最好的两年换成这本书自己的中位年" in _vp_d2_md
        and "-54%" in _vp_d2_md and "21%" in _vp_d2_md and "66%" in _vp_d2_md
        and "不参与准入" in _vp_d2_md, _vp_d2_md[-320:])
    _vp_d2_ok = dict(_vp_d2)
    _vp_d2_ok["drop_two"] = dict(_vp_d2["drop_two"],
                                 verdict="AT_LEAST_ONE_BOOK_RESTS_ON_TWO_YEARS",
                                 reference_retained=[0.40, 0.42],
                                 book_retained_min=0.30, book_retained_max=0.31)
    _vp_d2_ok_md = "\n".join(vt_phases_block(_vp_d2_ok))
    chk("L217 phases: the sentence follows the verdict, not a constant of the code",
        "被这条线偏爱的那个形态" not in _vp_d2_ok_md
        and "这不是尺子的问题" in _vp_d2_ok_md
        and "最好的两年换成这本书自己的中位年" in _vp_d2_ok_md, _vp_d2_ok_md[-260:])
    # ---- r1658: the third road (de-risk in bad states), read off its own face ------------
    _dk_miss = {"status": "unreadable", "readable": False, "why": "no answer block"}
    _dk_miss_md = "\n".join(derisk_block(_dk_miss))
    chk("L234 derisk: an unreadable face is reported, never as 'nobody tried'",
        "无法核验" in _dk_miss_md and "只在坏状态下减仓" in _dk_miss_md, _dk_miss_md)
    _dk = {"status": "ok", "readable": True, "evidence_cutoff": "2026-11-13",
           "asof": "2026-11-14T03:31:43+0800", "line": 0.70, "n_phases": 4,
           "frozen": {"dd_soft_pct": 8.0, "dd_hard_pct": 15.0},
           "answer": "NO_RULE_CLEARS_BOTH", "closest_rule": "vt08",
           "closest_fails": ["Y4_top2_share"],
           "phase_dependent": ["vt08", "loss_cond_vt", "trend_brake"],
           "phase_stable_pass": [],
           "mechanism": [
               {"rule": "vt08", "de_risk_share": 0.8452, "annual_sum_pp": 81.8427,
                "delta_annual_sum_pp": -29.498, "top2_share": 0.7039, "delta_top2": 0.022,
                "delta_maxdd_pp": 5.48},
               {"rule": "dd_brake", "de_risk_share": 0.4405, "annual_sum_pp": 88.3893,
                "delta_annual_sum_pp": -22.9514, "top2_share": 0.7521, "delta_top2": 0.0702,
                "delta_maxdd_pp": 1.86}],
           "verdicts": {"vt08": "CONDITIONAL", "dd_brake": "CONDITIONAL"},
           "instrument": {"vt08": {"top2_min": 0.6621, "top2_max": 0.786, "spread_pp": 12.39,
                                   "straddles_line": True, "distance_to_line_pp": 3.79},
                          "dd_brake": {"top2_min": 0.741, "top2_max": 0.9181, "spread_pp": 17.71,
                                       "straddles_line": False, "distance_to_line_pp": 4.1}},
           "control_straddles": True, "path": "results/etf_book_derisk_rule/DERISK-RULE.json"}
    _dk_md = "\n".join(derisk_block(_dk))
    chk("L235 derisk: the count, the closest rule's gap and every verdict come off the face",
        "2 条规则" in _dk_md and "差 0.39pp" in _dk_md and "70.39%" in _dk_md
        and _dk_md.count("CONDITIONAL") == 2, _dk_md[:600])
    chk("L236 derisk: 'close but not a rule' is earned by the phase list, not asserted",
        "不是一条规则" in _dk_md and "从头到尾都过不了" in _dk_md, _dk_md[-700:])
    # the counter-intuitive half: cutting exposure moves the share UP, and the sentence
    # must follow the rows rather than be a constant of the code
    chk("L237 derisk: the direction sentence follows delta_top2 (all up here)",
        "每一条减仓规则都让 top-2 年占比往上涨" in _dk_md and "+7.02pp" in _dk_md, _dk_md[-700:])
    _dk_mixed = dict(_dk)
    _dk_mixed["mechanism"] = [dict(_dk["mechanism"][0], delta_top2=0.022),
                              dict(_dk["mechanism"][1], delta_top2=-0.031)]
    _dk_mixed_md = "\n".join(derisk_block(_dk_mixed))
    chk("L238 derisk: a rule that raises the share does not get the 'every rule' sentence",
        "每一条减仓规则都让" not in _dk_mixed_md and "不是每一条都如此" in _dk_mixed_md,
        _dk_mixed_md[-600:])
    # ---- r1572: the promise the ledger made, and the receipt for the fills already paid ---
    _fill_led = os.path.join(_adm_dir, "LEDGER-fill.json")
    _fill_doc = {"seed": {"bar": "2026-10-23", "capital_cny": 1_000_000.0},
                 "bars": [{"bar": "2026-11-11", "nav": 1.01604, "cash": 0.299225,
                           "filled": False, "turn": 0.0}],
                 "book_in_force": {"bar": "2026-11-11"},
                 "pending_fill": {"decided_bar": "2026-11-11", "fills_at_bar": None,
                                  "held_scale": 0.700775, "held_cash": 0.299225,
                                  "pending_scale": 0.909384, "turnover": 1.259772,
                                  "cost_bp_of_nav": 12.6, "cost_cny": 1280.01,
                                  "capital_cny": 1_000_000.0, "names_added": ["A"],
                                  "names_dropped": ["B"], "pending_names": ["A"],
                                  "n_pending": 1},
                 "fill_log": [{"bar": "2026-10-28", "nav": 0.9987, "turnover": 0.5,
                               "cost_bp_of_nav": 5.0, "cost_cny": 499.35,
                               "capital_cny": 1_000_000.0}],
                 "pending_fill_check": {"ok": True, "code": "ok", "problems": []}}
    with open(_fill_led, "w", encoding="utf-8") as _fh:
        json.dump(_fill_doc, _fh)
    _flf = fill_face(path=_fill_led)
    chk("L207 fill: both days and the money are copied off the ledger, not recomputed here",
        _flf["status"] == "ok" and _flf["decided_bar"] == "2026-11-11"
        and _flf["fills_at_bar"] is None and abs(_flf["cost_cny"] - 1280.01) < 0.01
        and _flf["evidence_cutoff"] == "2026-11-11", str(_flf.get("why") or _flf["status"]))
    _fl_md = "\n".join(fill_block(_flf))
    chk("L208 fill: the receipt prints the fill that really paid money, and the running total",
        "2026-10-28 成交" in _fl_md and "CNY 499" in _fl_md and "1 次成交" in _fl_md
        and "5.0bp" in _fl_md, _fl_md[-160:])
    _fl_bad = dict(_flf)
    _fl_bad["check"] = {"ok": False, "code": "defect",
                        "problems": ["held_cash 0.299200 is not the cash printed on "
                                     "2026-11-11 (0.090616)"]}
    _fl_bad_md = "\n".join(fill_block(_fl_bad))
    chk("L209 fill: a failing self-check prints as a defect, not as 'two books, pick one'",
        "对不上" in _fl_bad_md and "不能当同一本书读" in _fl_bad_md
        and "held_cash" in _fl_bad_md, _fl_bad_md[-140:])
    _fl_none = fill_face(path=os.path.join(_adm_dir, "no-ledger.json"))
    _fl_none_md = "\n".join(fill_block(_fl_none))
    chk("L210 fill: an unreadable ledger is 'cannot verify', never 'nothing is pending'",
        _fl_none["status"] == "unreadable" and "无法核验" in _fl_none_md
        and "账本没有待成交的书" not in _fl_none_md
        and "没有任何已记录的成交" not in _fl_none_md, _fl_none_md[:100])
    _fill_empty = os.path.join(_adm_dir, "LEDGER-empty.json")
    with open(_fill_empty, "w", encoding="utf-8") as _fh:
        json.dump(dict(_fill_doc, fill_log=[]), _fh)
    chk("L211 fill: an empty receipt says so instead of leaving the reader to assume",
        "没有任何已记录的成交" in "\n".join(fill_block(fill_face(path=_fill_empty))))
    chk("L212 page: the fill section sits above the buy list, beside the admission",
        "要成交的是什么" in _md and _md.index("要成交的是什么") < _md.index("下单清单"))
    # r1665: the same heading, two page days -- the word 今天 is only allowed on the bar's
    # own day; otherwise the bar is named (a Saturday page read the Friday bar as today).
    _fl_sat = "\n".join(fill_block(_flf, page_day="2026-11-14"))
    _fl_same = "\n".join(fill_block(_flf, page_day=_flf.get("decided_bar")))
    chk("L212b fill: on another day the heading names the bar, it does not call it today",
        ("2026-11-11 那根 bar 之后开盘要成交的是什么" in _fl_sat)
        and ("今天开盘要成交" not in _fl_sat.split("\n")[0]), _fl_sat[:140])
    chk("L212c fill: on the decision bar's own day the heading still says today, and names it",
        ("今天（%s）开盘要成交" % _flf.get("decided_bar")) in _fl_same
        and "那根 bar" not in _fl_same.split("\n")[0],
        _fl_same[:140])
    # r1665b: "nothing is pending" is still a dated reading -- the heading names the bar it
    # looked at, or a Saturday page asks what fills at an open that never happens.
    _fl_nopend = dict(_flf, pending=None, decided_bar=None, last_bar="2026-11-13")
    _fl_nopend_md = "\n".join(fill_block(_fl_nopend, page_day="2026-11-14"))
    chk("L212d fill: with nothing pending the heading still names the bar it read",
        "2026-11-13 那根 bar 之后开盘要成交的是什么" in _fl_nopend_md
        and "账本没有待成交的书" in _fl_nopend_md, _fl_nopend_md[:160])
    _fl_two = "\n".join(fill_block(_flf, sheet={"n_hold": 5, "k_now": 0.432195}))
    chk("L213 fill: two exposures on one page are named as two books, not left adjacent",
        "不是同一本" in _fl_two and "0.9094" in _fl_two and "0.4322" in _fl_two, _fl_two[-160:])
    _fl_one = "\n".join(fill_block(_flf, sheet={"n_hold": 1, "k_now": 0.909384}))
    chk("L214 fill: when the sheet and the ledger hold one book, it says so instead",
        "同一本" in _fl_one and "不是同一本" not in _fl_one, _fl_one[-120:])
    # ---- r1617: the sections that cannot be dated are named, not merely counted ----------
    _sb_unk_out = "\n".join(section_bars_block(_sb_unk))
    chk("L215 section bars: the sections that cannot be dated are named, not just counted",
        "`scalar-ish`" in _sb_unk_out and "1 个节不带任何日期字段" in _sb_unk_out,
        _sb_unk_out[:110])
    # ---- r1618: the ticket-backtest sections each carry the window end they were cut at ---
    _p_cut, _ = build(with_stress=False)
    _cut = _p_cut.get("evidence_cutoff")
    _tk_blocks = ("money_cny", "ticket_book", "same_beta_benchmark")
    _blk_cut = {k: ((_p_cut.get(k) or {}).get("evidence_cutoff")
                    if isinstance(_p_cut.get(k), dict) else None) for k in _tk_blocks}
    chk("L216 section bars: the three ticket-backtest sections each publish the window end "
        "they were cut at, and it is the ticket's own day",
        bool(_cut) and all(v == _cut for v in _blk_cut.values()), "%s vs %s" % (_blk_cut, _cut))
    chk("L217 section bars: a ticket with no cut day leaves those blocks undated, never "
        "copying the headline",
        money_cny({}, 1000000.0).get("evidence_cutoff") is None
        and _with_cutoff({"cagr": 0.1}, {}).get("evidence_cutoff") is None
        and _with_cutoff(None, {"evidence_cutoff": "2026-11-12"}) is None, "")
    _cl = _p_cut.get("cash_ladder") or {}
    _cl_base = next((t for t in (_cl.get("tenors") or [])
                     if t.get("symbol") == _cl.get("base")), {})
    chk("L218 section bars: the cash ladder says which day its quotes were read on, and it "
        "is the same day as its base tenor",
        (not _cl.get("as_of")) or _cl.get("as_of") == _cl_base.get("spot_date"),
        "%s vs %s" % (_cl.get("as_of"), _cl_base.get("spot_date")))
    # mutation leg: the published day is what dates the section. Strip it and the face's own
    # reader must call the section undated -- otherwise the field above is decoration.
    _SB = _section_bars_module()
    _tb_mut = dict(_p_cut.get("ticket_book") or {})
    _tb_mut.pop("evidence_cutoff", None)
    chk("L219 section bars: strip the published cut day and the section reads as undated",
        _SB is not None and _SB.bar_of(_tb_mut)[0] is None
        and _SB.bar_of(_p_cut.get("ticket_book") or {})[0] == _cut, "")
    # r1628: a fixed-window section is named as one, and the line disappears when the audit
    # stops calling it window-bound -- a sentence that prints regardless would be decoration.
    _wb_row = {"key": "sample_window", "bar": "2026-10-26", "lag_sessions": 13,
               "window": ["2020-01-01", "2026-10-26"], "window_bound": True}
    _wb_sb = {"headline_bar": "2026-11-12", "n_sections": 2, "n_on_headline": 1,
              "oldest": "2026-10-26", "max_lag_sessions": 13, "unknown_sections": [],
              "off_headline": [_wb_row]}
    _wb_plain = dict(_wb_sb, off_headline=[dict(_wb_row, window_bound=False)])
    chk("L220 section bars: a fixed-window section is named as one, and only when the audit "
        "says so",
        "固定窗口" in "\n".join(section_bars_block(_wb_sb))
        and "2020-01-01 至 2026-10-26" in "\n".join(section_bars_block(_wb_sb))
        and "固定窗口" not in "\n".join(section_bars_block(_wb_plain)), "")
    # r1629: the audit decides whether a stalled panel's owner is still there; the page prints
    # that sentence verbatim and prints nothing when the audit has nothing to say.
    _debt_sb = dict(_wb_plain, page_computed_debt_sentence="属主 bm-a 的心跳停在 16.9 h 前")
    chk("L221 section bars: the stalled panel's owner-liveness sentence is printed as the "
        "audit states it",
        "属主 bm-a 的心跳停在 16.9 h 前" in "\n".join(section_bars_block(_debt_sb))
        and "属主 bm-a" not in "\n".join(section_bars_block(_wb_plain)), "")
    # r1633: every section can share one stale bar and the page still reads as current. The
    # ticket knows the bar the market expects; that sentence must appear exactly when it is
    # true, and must go away the moment the feed catches up.
    _lag_p = {"priced_bar": "2026-11-12", "feed_status": "stale_feed", "feed_lag_days": 1,
              "expected_bar": "2026-11-13"}
    _lag_out = "\n".join(feed_lag_block(_lag_p))
    chk("L222 feed lag: a day-old page says which bar the market already closed",
        "2026-11-13" in _lag_out and "还没跟上今天的收盘" in _lag_out, _lag_out[:60])
    chk("L223 feed lag: a current page prints nothing (the line is not decoration)",
        feed_lag_block(dict(_lag_p, feed_status="current", feed_lag_days=0)) == []
        and feed_lag_block({"priced_bar": "2026-11-12"}) == [], "")
    chk("L224 feed lag: a stale page with no expected bar still says it is behind, "
        "without inventing a date",
        "还没跟上今天的收盘" in "\n".join(feed_lag_block(dict(_lag_p, expected_bar=None)))
        and "2026-11-13" not in "\n".join(feed_lag_block(dict(_lag_p, expected_bar=None))), "")
    # r1654: two sections the page could not date at all, and both had the day in hand --
    # the permission receipt names the bar its k_now was priced on, the ticket names its own
    # day even when nothing traded. Naming them is not decoration: the section audit's
    # bucket of "no date, unverifiable" is the only part of the page a reader cannot check.
    _perm_dated = None
    with open(os.path.join(_pf_dir, "p_dated.json"), "w", encoding="utf-8") as _fh:
        json.dump(dict(_perm_fix, evidence_cutoff="2026-11-13"), _fh, ensure_ascii=False)
    _perm_dated = permission_face(os.path.join(_pf_dir, "p_dated.json"),
                                 os.path.join(_pf_dir, "g_missing.json"),
                                 os.path.join(_pf_dir, "l_missing.json"))
    chk("L225 permission section carries the bar its k was priced on, never the next "
        "rebalance day",
        _perm_dated.get("evidence_cutoff") == "2026-11-13"
        and _perm_dated.get("decision_date") == "2026-11-11",
        "cutoff=%r decision=%r" % (_perm_dated.get("evidence_cutoff"),
                                   _perm_dated.get("decision_date")))
    _ex_none_dated = executed_face({"as_of": "2026-11-13"})
    _ex_none_bare = executed_face({})
    chk("L226 an untraded bar still names its own day, and a ticket without one invents none",
        _ex_none_dated.get("status") == "none"
        and _ex_none_dated.get("asof") == "2026-11-13"
        and _ex_none_bare.get("asof") is None,
        "dated=%r bare=%r" % (_ex_none_dated.get("asof"), _ex_none_bare.get("asof")))
    _sb_1654 = section_bars_face({"priced_bar": "2026-11-13",
                                 "permission": _perm_dated,
                                 "executed": _ex_none_dated}) or {}
    chk("L227 the section audit can date both, so they leave the unverifiable bucket",
        _sb_1654.get("n_sections") == 2 and not (_sb_1654.get("unknown_sections") or [])
        and _sb_1654.get("n_on_headline") == 2,
        json.dumps({k: _sb_1654.get(k) for k in ("n_sections", "n_on_headline",
                                                 "unknown_sections")}, ensure_ascii=False))
    # r1655: the band table is three rulers on (possibly) two panels, and until now no row
    # said which day it was measured to -- the reader could only assume the page's headline.
    _p_bb, _ = build(with_stress=False)
    _bb_items = list(_p_bb["backtest_band"].items())
    _bb_bars = sorted({str((r or {}).get("priced_bar")) for _, r in _bb_items
                       if (r or {}).get("priced_bar")})
    _md_bb = render_md(_p_bb)
    chk("L228a every priced band row names the bar it was measured to, and the page says it "
        "under the table",
        bool(_bb_items) and all((r or {}).get("priced_bar") for _, r in _bb_items)
        and len(_bb_bars) == 1 and _bb_bars[0] in _md_bb,
        json.dumps({"rows": [k for k, _ in _bb_items], "bars": _bb_bars}, ensure_ascii=False))
    _p_bb2, _ = build(with_stress=False)
    _first_lbl = next(iter(_p_bb2["backtest_band"]))
    _p_bb2["backtest_band"][_first_lbl]["priced_bar"] = "2026-10-30"
    _md_bb2 = render_md(_p_bb2)
    chk("L228b rows sitting on two bars are printed as two days, never averaged into one",
        "2026-10-30" in _md_bb2 and bool(_bb_bars) and _bb_bars[0] in _md_bb2, "")
    _ag_p = _p_bb.get("agreement") or {}
    chk("L229 the two papers' priced days reach the page, so 'same priced bar' is checkable",
        bool(_ag_p.get("card_priced_bar")) and bool(_ag_p.get("ticket_priced_bar"))
        and _ag_p["card_priced_bar"] in _md_bb and _ag_p["ticket_priced_bar"] in _md_bb,
        json.dumps({k: _ag_p.get(k) for k in ("card_priced_bar", "ticket_priced_bar")},
                   ensure_ascii=False))
    _sb_1655 = section_bars_face({"priced_bar": "2026-11-13",
                                  "backtest_band": _p_bb["backtest_band"],
                                  "agreement": _ag_p,
                                  "priced_faces": _p_bb.get("priced_faces") or {}}) or {}
    # r1775: this leg used to pin both sections to the headline it injected (2026-11-13) even
    # though the rows it was handed were priced on 2026-11-16 -- the audit prefers the day a
    # section carries one level down, so the leg passed only while the real rows happened to
    # sit on the injected day, and went red the first time a new bar moved them. Pin the
    # behaviour it is named for instead: each section reports its OWN day, and a headline that
    # disagrees is not stamped onto it.
    _bb_day = _bb_bars[0] if _bb_bars else None
    _ag_day = _ag_p.get("ticket_priced_bar") or _ag_p.get("card_priced_bar")
    chk("L230 the section audit dates the band table and the agreement block from the day "
        "they carry one level down",
        _bb_day is not None and _ag_day is not None
        and (_sb_1655.get("by_key") or {}).get("backtest_band") == _bb_day
        and (_sb_1655.get("by_key") or {}).get("agreement") == _ag_day
        and _bb_day != "2026-11-13"          # the injected headline really does disagree
        and not (_sb_1655.get("unknown_sections") or []),
        json.dumps({k: _sb_1655.get(k) for k in ("by_key", "unknown_sections")},
                   ensure_ascii=False)[:200])

    # r2439: the agreement block carried the ticket's issuance snapshot, so once the card
    # re-ran a bar the page printed "same day" above and "card priced two days ago" in its
    # footer -- and this very audit could not date the block because it disagreed with
    # itself. The block now reads the live faces; the snapshot survives as `as_issued`.
    _ag_issued = {"same_decision_bar": True, "same_priced_bar": False,
                  "card_priced_bar": "2026-11-12", "ticket_priced_bar": "2026-11-13",
                  "card_names": 12}
    _ag_live_pf = {"faces": {"card": "2026-11-13", "ticket": "2026-11-13",
                             "page": "2026-11-13"}, "verdict": "SAME_DAY",
                   "same_day": True, "missing": []}
    _agf = agreement_face(_ag_issued, _ag_live_pf)
    chk("L231 agreement: the block is dated by the live faces, not by the ticket's issuance "
        "snapshot, and the snapshot is kept apart",
        _agf["card_priced_bar"] == "2026-11-13" and _agf["ticket_priced_bar"] == "2026-11-13"
        and _agf["same_priced_bar"] is True
        and "2026-11-12" in str(_agf.get("as_issued_note"))
        and "False" in str(_agf.get("as_issued_note")),
        json.dumps(_agf, ensure_ascii=False)[:160])
    _ag_blind = agreement_face(_ag_issued, {"faces": {"card": None, "ticket": None},
                                            "verdict": "UNKNOWN", "same_day": None})
    chk("L231b agreement: a missing live face leaves the ticket's own day in place and "
        "invents no snapshot",
        _ag_blind["card_priced_bar"] == "2026-11-12" and "as_issued_note" not in _ag_blind,
        json.dumps(_ag_blind, ensure_ascii=False)[:140])
    _sb_ag = section_bars_face({"priced_bar": "2026-11-13",
                                "agreement": _agf}) or {}
    chk("L231c agreement: the audit can date the block now that it states one day",
        (_sb_ag.get("by_key") or {}).get("agreement") == "2026-11-13"
        and "agreement" not in (_sb_ag.get("unknown_sections") or []),
        json.dumps({k: _sb_ag.get(k) for k in ("by_key", "unknown_sections")},
                   ensure_ascii=False)[:140])

    # ---- r1656: the unverifiable bucket was three sections and no action -----------------
    _sg_tmp = os.path.join(ROOT, "results", "_tmp_sg_r1656.json")
    with open(_sg_tmp, "w", encoding="utf-8") as fh:
        json.dump({"session": "2026-11-13", "pairs": [],
                   "verdict_counts": {"CANNOT_VERIFY": 5},
                   "skipped_legs": [{"leg_symbol": "510760"}]}, fh)
    try:
        _sg_t = sibling_gap_face(_sg_tmp)
    finally:
        os.unlink(_sg_tmp)
    chk("L231 a sibling-gap face with no priced pair still carries the day it was built on",
        _sg_t.get("status") == "unreadable" and _sg_t.get("session") == "2026-11-13"
        and (_sg_t.get("verdict_counts") or {}).get("CANNOT_VERIFY") == 5,
        json.dumps({k: _sg_t.get(k) for k in ("status", "session", "verdict_counts")},
                   ensure_ascii=False)[:200])
    _sb_sg = section_bars_face({"priced_bar": "2026-11-13", "sibling_gap": _sg_t}) or {}
    chk("L232 that section is dated by the auditor instead of joining the unverifiable bucket",
        (_sb_sg.get("by_key") or {}).get("sibling_gap") == "2026-11-13"
        and "sibling_gap" not in (_sb_sg.get("unknown_sections") or []),
        json.dumps({k: _sb_sg.get(k) for k in ("by_key", "unknown_sections")},
                   ensure_ascii=False)[:200])
    _sb_blocks = section_bars_face({"priced_bar": "2026-11-13",
                                    "sources": _p_bb.get("sources") or {},
                                    "authority": {"owner_silent_h": 7.4,
                                                  "no_bar_reason": PAGE_NO_BAR_REASONS["authority"]}}) or {}
    _byd = [x.get("key") for x in (_sb_blocks.get("no_bar_by_design") or [])]
    chk("L233 neither the pointer block nor the authority block is chased for a date any more",
        PAGE_NO_BAR_REASONS.get("sources") == "pointer_block"
        and (_p_bb.get("sources") or {}).get("no_bar_reason") == "pointer_block"
        and _byd == ["sources", "authority"]
        and not (_sb_blocks.get("stamp_missing") or []),
        json.dumps({"by_design": _byd, "missing": _sb_blocks.get("stamp_missing")},
                   ensure_ascii=False)[:200])
    # ---- r1659: do-or-wait had a published verdict and no reader -----------------------
    _dw_ok = {"status": "current", "artifact": "results/etf_book_do_or_wait.json",
              "evidence_cutoff": "2026-11-13", "capital_cny": 1000000.0, "max_k": 10,
              "verdict": "NOTHING_OWED_TODAY", "best_k": 0,
              "table": [{"k": 0, "cost_cny_vs_today": 0.0, "carry_cny": 0.0, "t": None,
                         "share_late_helps": None, "baseline": True},
                        {"k": 1, "cost_cny_vs_today": 1798.15, "carry_cny": 0.0,
                         "t": -4.5708, "share_late_helps": 0.41247, "baseline": False}],
              "one_open_late": {"median_cny": -932.3, "t": -4.5708,
                                "share_late_helps": 0.41247}}
    _dw_md = "\n".join(do_or_wait_block(dict(_dw_ok), page_day="2026-11-13"))
    chk("L234 the do-or-wait ladder reaches the page, labelled with its own bar",
        "今天（2026-11-13）动手，还是等几天" in _dw_md and "2026-11-13" in _dw_md,
        _dw_md[:160])
    chk("L235 every rung is the face's own number and the baseline is named",
        "今天（2026-11-13）（基准）" in _dw_md and "+1798" in _dw_md and "-932" in _dw_md,
        _dw_md[:200])
    # r1664: the ladder hands out an instruction, so its day word has to be the reader's day --
    # on a Saturday the face is still priced on Friday's bar.
    _dw_sat = "\n".join(do_or_wait_block(dict(_dw_ok, verdict="DO_TODAY"),
                                         page_day="2026-11-14"))
    chk("L256 do-or-wait: a Saturday page never tells the reader to act 'today' on Friday's bar",
        "今天动手" not in _dw_sat and "2026-11-13 那根 bar 上动手" in _dw_sat
        and "不是今天" in _dw_sat and "2026-11-13（基准）" in _dw_sat
        and "今天（基准）" not in _dw_sat and "比今天贵" not in _dw_sat,
        _dw_sat[:240])
    chk("L257 do-or-wait: on the bar's own day the same block still says today (two-sided)",
        "今天（2026-11-13）动手" in "\n".join(
            do_or_wait_block(dict(_dw_ok, verdict="DO_TODAY"), page_day="2026-11-13"))
        and "今天（2026-11-13）（基准）" in _dw_md and "不是今天" not in _dw_md
        and "比今天（2026-11-13）贵" in _dw_md,
        _dw_md[:240])
    _dw_stale = do_or_wait_block(dict(_dw_ok, status="stale",
                                      stale_receipts=["cut_order_gap"]))
    _dw_stale_md = "\n".join(_dw_stale)
    chk("L236 a stale face prints no rung at all -- the advice was for another sheet",
        "无法核验" in _dw_stale_md and "+1798" not in _dw_stale_md
        and "cut_order_gap" in _dw_stale_md,
        _dw_stale_md[:200])
    # ---- r1309: the capacity level reaches the reader, not only the audit and the daily --
    _sc_ok = {"readable": True, "floor_cny": 20000000.0, "ceiling_cny": 13794151.0,
              "gap_cny": 6205849.0, "share_of_floor": 0.689708,
              "best_reading": "priced_envelope_R20",
              "receipt": "results/etf_book_capacity_floor_gap.json",
              "floor_owner": "scripts/candidate_year_gate.py::CAPACITY_FLOOR_CNY",
              "floor_matches_owner": True,
              "sentence": "即使有一个候选过闸，已定价的最高上限 13,794,151 也只有地板的 69.0%"
                          "（差 6,205,849）"}
    _sc_md = "\n".join(supply_capacity_block(dict(_sc_ok)))
    chk("L258 the supply floor reaches the page with its priced ceiling, share and gap",
        "20,000,000" in _sc_md and "13,794,151" in _sc_md and "69.0%" in _sc_md
        and "6,205,849" in _sc_md and "候选过闸" in _sc_md
        and _sc_md.count("13,794,151") == 1,
        _sc_md[:200])
    _sc_gone = "\n".join(supply_capacity_block(
        {"readable": False, "why": "no capacity receipt at results/x.json"}))
    chk("L259 an unreadable capacity receipt prints unreadable, never a zero gap",
        "读不到" in _sc_gone and "缺口为零" in _sc_gone
        and "20,000,000" not in _sc_gone and "¥0" not in _sc_gone,
        _sc_gone[:200])
    _sc_dis = "\n".join(supply_capacity_block(dict(_sc_ok, floor_matches_owner=False)))
    chk("L260 a floor that disagrees with its owner gate is flagged, not silently preferred",
        "不一致" in _sc_dis and "candidate_year_gate.py::CAPACITY_FLOOR_CNY" in _sc_dis
        and "20,000,000" in _sc_dis,
        _sc_dis[:240])
    _dw_unk = "\n".join(do_or_wait_block(dict(_dw_ok, status="unknown", why="no receipts")))
    chk("L237 an unknown face reads as unverifiable, not as 'nothing owed today'",
        "无法核验" in _dw_unk and "no receipts" in _dw_unk and "没有到期" not in _dw_unk,
        _dw_unk[:200])
    _dw_gone = "\n".join(do_or_wait_block({"status": "unreadable", "detail": "boom"}))
    chk("L238 an unreadable face prints neither the ladder nor a verdict",
        "无法核验" in _dw_gone and "boom" in _dw_gone
        and "| 等几根 bar" not in _dw_gone and "判决" not in _dw_gone,
        _dw_gone[:200])
    _dw_today = "\n".join(do_or_wait_block(dict(_dw_ok, verdict="DO_TODAY"),
                                           page_day="2026-11-13"))
    chk("L239 the two verdicts never share a page: owed-today and nothing-owed read differently",
        "没有到期的事" in _dw_md and "没有到期的事" not in _dw_today
        and "今天（2026-11-13）动手" in _dw_today,
        (_dw_today[:120]))
    _dw_live = do_or_wait_face()
    chk("L240 the face on disk is the one its receipts price (E188: stale must read stale)",
        _dw_live.get("status") in ("current", "stale", "unknown", "unreadable")
        and _dw_live.get("status") == "current",
        json.dumps({k: _dw_live.get(k) for k in ("status", "stale_receipts", "why")},
                   ensure_ascii=False)[:200])
    shutil.rmtree(_adm_dir, ignore_errors=True)

    # r1660: this block had never had a leg, and it carried two generations of numbers plus a
    # row label that pointed at the card's universe for the reader's own book.
    _br_ok = {"status": "ok", "artifact": "results/etf_book_band_ruler.json",
              "verdict": {"state": "ROWS_NOT_COMPARABLE"},
              "dial_prices": {"window": {"price_pp": 4.91}, "universe": {"price_pp": 0.44},
                              "ordering": {"price_pp": -0.56}, "cost": {"price_pp": -0.15}},
              "cells": {"held/causal/ticket": {"full": {"cagr_pp": 7.66},
                                               "ticket_window": {"cagr_pp": 12.59}},
                        "held/causal/card": {"full": {"cagr_pp": 7.22},
                                             "ticket_window": {"cagr_pp": 12.13}}},
              "identity": {"a": {"pass": True}},
              "evidence_cutoff": "2026-11-13",
              "identity_scope": {"page_priced_bar": "2026-11-12",
                                 "priced_on": {"card": "2026-11-12",
                                               "ticket": "2026-11-12"}}}
    _br_band = {"5 名·可执行单口径（本单这份账）": {"full": {"cagr_pct": 7.66},
                                             "priced_bar": "2026-11-13"},
                "12 名·8% 波动目标（生产卡片口径）": {"full": {"cagr_pct": 9.59},
                                              "priced_bar": "2026-11-13"}}
    _br_md = "\n".join(band_ruler_block(dict(_br_ok), _br_band))
    chk("L241 the reader's own book is the ticket universe, not the card's",
        "7.66%" in _br_md and "12.59%" in _br_md and "7.22%" not in _br_md,
        _br_md[:240])
    chk("L242 no number from a previous generation survives in this block",
        "12.78" not in _br_md and "9.60" not in _br_md and "18.35" not in _br_md
        and "4.91" in _br_md and "+1.93" in _br_md,
        _br_md[:240])
    chk("L243 a dial price measured on another bar says which bar, and says it is not this one",
        "2026-11-12" in _br_md and "2026-11-13" in _br_md
        and "量的不是本页这三行" in _br_md,
        _br_md[:240])
    _br_same = dict(_br_ok, identity_scope={"page_priced_bar": "2026-11-13",
                                            "priced_on": {"card": "2026-11-13",
                                                          "ticket": "2026-11-13"}})
    _br_same_md = "\n".join(band_ruler_block(_br_same, _br_band))
    chk("L244 the split caveat is silent when the two bars agree (a daily caveat gets skipped)",
        "量的不是本页这三行" not in _br_same_md and "4.91" in _br_same_md,
        _br_same_md[:240])

    # r2464: the depth ladder block. A missing/drifted face must say "read one grid" instead of
    # printing a ladder, and an ok face must derive every number from its own aggregate (the
    # pp-per-bp ratio included) so a re-priced book cannot leave a typed 0.66 behind.
    _gl_ok = {"status": "ok", "artifact": "results/etf_book_grid_ladder.json",
              "verdict": "LADDER_ROBUST_TO_THREE_GRIDS", "evidence_cutoff": "2026-12-03",
              "aggregate": {"rungs": [{"k": 1, "cost_side_bp": 3.53, "cagr_pct": 12.42},
                                      {"k": 2, "cost_side_bp": 8.60, "cagr_pct": 11.68},
                                      {"k": 3, "cost_side_bp": 13.67, "cagr_pct": 10.96}],
                            "constant_equals_depth_k": 2.28, "cost_bp_per_grid": 5.07,
                            "cost_assumed_bp": 10.0, "cost_assumed_pp": 1.2986,
                            "k_breakeven": {"rel": ">3", "k": 3},
                            "share_notional_k1_dearer_than_const": 0.0,
                            "priced_notional_share": 1.0,
                            "n_priced_names": 121, "n_rebal": 84},
              "criteria": {"min_cagr_keep_pct": 2.0}}
    _gl_md = "\n".join(grid_ladder_block(_gl_ok))
    chk("L244a ladder block: every depth, the constant's depth and the pp-per-grid are read off the face",
        "3.53" in _gl_md and "13.67" in _gl_md and "2.28" in _gl_md and "0.66" in _gl_md
        and ">3" in _gl_md, _gl_md[:240])
    _gl_repriced = {"status": "ok", "artifact": "x", "verdict": "V", "evidence_cutoff": "d",
                    "aggregate": dict(_gl_ok["aggregate"], cost_bp_per_grid=10.14),
                    "criteria": {"min_cagr_keep_pct": 2.0}}
    chk("L244b ladder block: a dearer grid doubles the printed pp/grid (no typed 0.66)",
        "1.32" in "\n".join(grid_ladder_block(_gl_repriced))
        and "0.66" not in "\n".join(grid_ladder_block(_gl_repriced)),
        "\n".join(grid_ladder_block(_gl_repriced))[:240])
    _gl_absent_md = "\n".join(grid_ladder_block({"status": "absent", "artifact": "x"}))
    _gl_drift_md = "\n".join(grid_ladder_block({"status": "drifted", "detail": "STALE 日线有新 bar"}))
    chk("L244c ladder block: missing/drifted face says 'read one grid' and prints no ladder",
        "一格" in _gl_absent_md and "13.67" not in _gl_absent_md
        and "STALE" in _gl_drift_md and "13.67" not in _gl_drift_md,
        (_gl_absent_md + " | " + _gl_drift_md)[:240])

    # r2468: the thin year must reach this page, and a missing/drifted face must say "cannot
    # answer this" instead of printing a matrix built from something else.
    _cdy_ok = {"status": "ok", "artifact": "results/etf_book_cost_depth_year.json",
               "evidence_cutoff": "2026-12-04", "verdict": "DEPTH_EATS_HALF_A_YEAR",
               "spec": {"depths": [1, 2, 3]},
               "aggregate": {"worst_cell": {"year": 2026, "k": 3, "cost_pp": 2.22,
                                            "share_pct": 86.9},
                             "negative_by_depth": []},
               "rows": [
                   {"year": 2025, "gross_pct": 44.97, "partial": False,
                    "cells": {"1": {"cost_pp": 0.42, "share_pct": 0.9},
                              "2": {"cost_pp": 1.00, "share_pct": 2.2},
                              "3": {"cost_pp": 1.57, "share_pct": 3.5}},
                    "step": {"2": {"share_pp": 1.3}, "3": {"share_pp": 1.3}}},
                   {"year": 2026, "gross_pct": 2.55, "partial": True,
                    "cells": {"1": {"cost_pp": 0.55, "share_pct": 21.6},
                              "2": {"cost_pp": 1.39, "share_pct": 54.2},
                              "3": {"cost_pp": 2.22, "share_pct": 86.9}},
                    "step": {"2": {"share_pp": 32.6}, "3": {"share_pp": 32.6}}}]}
    _cdy_md = "\n".join(cost_depth_year_block(_cdy_ok))
    chk("L244d cost-depth-year block: thin year prints its per-step cost and the worst cell",
        "| 2026（未满年） | +2.55 |" in _cdy_md and "k1→2 +32.6" in _cdy_md
        and "86.9%" in _cdy_md and "没有哪一年被成本从正收益做成亏损" in _cdy_md,
        _cdy_md[:240])
    _cdy_absent = "\n".join(cost_depth_year_block({"status": "absent", "artifact": "x"}))
    _cdy_drift = "\n".join(cost_depth_year_block({"status": "drifted",
                                                  "detail": "STALE 页面块与面不一致"}))
    chk("L244e cost-depth-year block: missing/drifted face says 'cannot answer', prints no matrix",
        "无法回答" in _cdy_absent and "86.9" not in _cdy_absent
        and "STALE" in _cdy_drift and "86.9" not in _cdy_drift,
        (_cdy_absent + " | " + _cdy_drift)[:240])

    # r1661: the parse layers behind every number on this page, exercised for the first time.
    # `*_block` legs feed hand-built dicts, so a reader that stops matching its artifact is
    # invisible to them; these legs run the readers against the artifacts actually shipped.
    _rd_survivors, _rd_noisy, _rd_raised = reader_probe()
    chk("L245 every published-artifact reader survives its own artifact",
        (not _rd_raised) and len(_rd_survivors) == len(_REAL_FILE_READERS),
        "%d/%d alive; raised=%s" % (len(_rd_survivors), len(_REAL_FILE_READERS), _rd_raised[:3]))
    chk("L246 no reader prints (the page's stdout is its one-line summary)",
        not _rd_noisy, "noisy=%s" % (_rd_noisy[:3],))

    _rd_absent = os.path.join(ROOT, "results", "_r1661_no_such_artifact.json")
    _rd_dk = derisk_face(path=_rd_absent)
    _rd_pf = premium_forward_face(ticket=_rd_absent,
                                  results_dir=os.path.dirname(_rd_absent))
    chk("L247 a missing artifact reads as a status, not an exception and not an ok",
        _rd_dk.get("status") in _READER_STATUS and _rd_dk.get("readable") is False
        and _rd_pf.get("status") in _READER_STATUS and _rd_pf.get("status") != "ok",
        "derisk=%s premium_forward=%s" % (_rd_dk.get("status"), _rd_pf.get("status")))

    # A green probe is not proof of a working probe: feed it one reader that prints and one
    # that throws, and require that it names both. (r1371: a leg must perturb the class it
    # claims to separate, or it passes for the wrong reason.)
    def _rd_printy():
        print("noise from a reader")
        return {"status": "ok"}

    def _rd_boom():
        raise RuntimeError("reader exploded")

    _rd_saved = globals()["_REAL_FILE_READERS"]
    globals()["_REAL_FILE_READERS"] = (("printy", _rd_printy), ("boom", _rd_boom))
    try:
        _rd2_s, _rd2_n, _rd2_r = reader_probe()
    finally:
        globals()["_REAL_FILE_READERS"] = _rd_saved
    chk("L248 the probe itself names a printing reader and a throwing reader",
        [x[0] for x in _rd2_n] == ["printy"] and [x[0] for x in _rd2_r] == ["boom"]
        and [x[0] for x in _rd2_s] == ["printy"],
        "noisy=%s raised=%s survivors=%s" % (_rd2_n, _rd2_r, _rd2_s))

    # The probe above runs each reader with its own default path; the page's build() passes
    # other paths, which is how a third copy of the same stdout leak survived it (r1661:
    # gap_face printed its receipt only on the build path). Assert on the production path.
    _bl_buf = io.StringIO()
    with contextlib.redirect_stdout(_bl_buf):
        _bl_page, _bl_today = build(with_stress=False)
    chk("L249 the page's own build writes nothing to stdout (readers are not printers)",
        not _bl_buf.getvalue().strip()
        and bool(_bl_page.get("order")) and bool(_bl_today),
        "captured=%r" % (_bl_buf.getvalue().strip()[:120],))

    # r1673: the fleet block. Three states, and the two that lie are the interesting ones:
    # a whole fleet reads as one sentence, and a fleet that cannot be read must not read as
    # healthy. Each leg perturbs the field it claims to separate.
    _fl_all = {"as_of": "2026-11-14 10:56", "verdict": "attention", "rows": [
        {"host": "bm-a", "last_seen": "2026-11-14T10:40:00+08:00", "age_h": 0.3,
         "alive": True, "lanes": ["futures", "heat"], "taken_over": {}},
        {"host": "bm-c", "last_seen": "2026-11-14T10:50:00+08:00", "age_h": 0.1,
         "alive": True, "lanes": ["marks"], "taken_over": {}}]}
    _fl_all_txt = "\n".join(fleet_block(_fl_all))
    chk("L269 fleet block: a fleet whose pulses are all live says so and names no take-over",
        "每台机都在写自己的心跳" in _fl_all_txt and "没有在写自己的心跳" not in _fl_all_txt
        and "没有车道被代跑" in _fl_all_txt and "bm-a" in _fl_all_txt
        and "（未判）" not in _fl_all_txt,
        _fl_all_txt[:120])
    _fl_two = {"as_of": "2026-11-14 10:56", "verdict": "attention", "rows": [
        {"host": "bm-a", "last_seen": "2026-11-13T23:12:03+08:00", "age_h": 11.7,
         "alive": False, "lanes": ["futures", "repo"], "taken_over": {"repo": "bm-c"}},
        {"host": "bm-b", "last_seen": "2026-10-30T12:43:06+08:00", "age_h": 358.2,
         "alive": False, "lanes": ["marks"], "taken_over": {"marks": "bm-c"}},
        {"host": "bm-c", "last_seen": "2026-11-14T10:50:00+08:00", "age_h": 0.1,
         "alive": True, "lanes": ["etf_panel"], "taken_over": {}}]}
    _fl_two_txt = "\n".join(fleet_block(_fl_two))
    chk("L270 fleet block: a stopped pulse is counted, aged in its own unit, and its lanes name the taker",
        "2 台机没有在写自己的心跳" in _fl_two_txt
        and "11.7 小时" in _fl_two_txt and "14.9 天" in _fl_two_txt
        and "bm-c 代跑 repo" in _fl_two_txt and "bm-c 代跑 marks" in _fl_two_txt
        and "其中 2 条车道已由别人代跑：marks、repo" in _fl_two_txt
        and "心跳停了不等于机器死了" in _fl_two_txt
        and "每台机都在写" not in _fl_two_txt,
        _fl_two_txt[:200])
    chk("L271 fleet block: an unreadable board says 'cannot check', never 'all running'",
        "读不到机队面" in "\n".join(fleet_block(None))
        and "都在写" not in "\n".join(fleet_block(None))
        and fleet_state(path=os.path.join(ROOT, "results", "_r1673_no_such_board.json")) is None,
        "unreadable=OK")
    _fl_unk = {"as_of": "x", "rows": [
        {"host": "bm-a", "last_seen": None, "age_h": None, "alive": None,
         "lanes": [], "taken_over": {}}]}
    _fl_unk_txt = "\n".join(fleet_block(_fl_unk))
    chk("L272 fleet block: an unknown pulse is printed as unknown, not as stopped and not as fine",
        "（未判）" in _fl_unk_txt and "没有在写自己的心跳" not in _fl_unk_txt
        and "每台机都在写自己的心跳" not in _fl_unk_txt,
        _fl_unk_txt[:160])
    # the take-over sentence: it may name the silence, it may not perform the autopsy (E254)
    _tk = takeover_authority("bm-c", silence_h=17.5) or {}
    # render_md returns a string (render_* blocks return lists); joining it would put a newline
    # between every character and quietly pass a substrating-free text to the assertions.
    _tk_md = render_md(dict(page, authority=dict(_tk, no_bar_reason="human_ages")))
    chk("L273 take-over sentence names its gate, points at the fleet table for the age, and refuses the death verdict",
        _tk.get("took_over") is True and "超过 6 小时没有更新" in _tk_md
        and "机队实况" in _tk_md
        and "17.5 小时没有更新" not in _tk_md      # one page, one measurement of one age
        and "心跳停了不等于机器死了" in _tk_md
        and "停了，不是旧了" not in _tk_md
        and _tk.get("gate_h") == TAKEOVER_SILENCE_H,
        (_tk.get("why") or "")[:120])

    # ---- the futures sleeve section (r1708) --------------------------------------------
    _fs_fx = {"status": "ok", "readable": True, "evidence_cutoff": "2026-11-13",
              "capital_cny": 1000000.0,
              "book": {"ann_compound_pct": 11.647, "sharpe": 1.118},
              "candidates": ["IC", "IM"],
              "rows": [
                  {"product": "IC", "notional_per_lot_cny": 1275000.0,
                   "cash_lots_at_stated_capital": 0, "lots_that_survive_index_worst": 1,
                   "carry_ann_compound_pct": 8.763, "gap_net_pp": 6.856,
                   "blend_gain_sharpe": 0.325},
                  {"product": "IH", "notional_per_lot_cny": 820020.0,
                   "cash_lots_at_stated_capital": 1, "lots_that_survive_index_worst": 1,
                   "carry_ann_compound_pct": 2.392, "gap_net_pp": None,
                   "blend_gain_sharpe": 0.084}]}
    _fs_md = "\n".join(futures_sleeve_block(_fs_fx))
    # the only buyable contract and both yields are read off the rows, not typed here
    chk("L274 futures sleeve: the one cash-affordable contract and both yields come off the rows",
        "只有 IH" in _fs_md and "2.39%" in _fs_md and "11.65%" in _fs_md
        and "一张都买不起" not in _fs_md, _fs_md[:700])
    # the reverse direction: with no cash-affordable row the sentence has to flip, and it must
    # name the cheapest contract rather than assert a general impossibility
    _fs_none = dict(_fs_fx, rows=[dict(r, cash_lots_at_stated_capital=0) for r in _fs_fx["rows"]])
    _fs_none_md = "\n".join(futures_sleeve_block(_fs_none))
    chk("L275 futures sleeve: with no affordable row the page says so and names the cheapest",
        "一张都买不起" in _fs_none_md and "IH" in _fs_none_md and "只有" not in _fs_none_md
        and "820,020" in _fs_none_md, _fs_none_md[:500])
    # a quoted blend gain buys index beta unless the short leg is named beside it
    chk("L276 futures sleeve: a quoted blend Sharpe is printed with the short-leg caveat, not alone",
        "+0.325" in _fs_md and "空腿" in _fs_md and "不能买" in _fs_md, _fs_md[-900:])
    # and an unreadable face is 'cannot check', never a direction
    _fs_unk = "\n".join(futures_sleeve_block({"status": "unreadable", "readable": False}))
    chk("L277 futures sleeve: an unreadable face says cannot-check, not 'do not switch'",
        "无法核验" in _fs_unk and "不换" not in _fs_unk and "买不起" not in _fs_unk,
        _fs_unk[:240])
    # r1712: the carry point estimate travels with the band the two roll rulers put around it
    _fs_cal = dict(_fs_fx, rows=[
        dict(_fs_fx["rows"][0], carry_caliber={"status": "ok", "published_ann_pct": 2.881,
                                               "calendar_ann_pct": 9.793, "spread_pp": 6.912,
                                               "missed_roll_days": 105}),
        dict(_fs_fx["rows"][1], carry_caliber={"status": "ok", "published_ann_pct": 1.552,
                                               "calendar_ann_pct": 5.324, "spread_pp": 3.772,
                                               "missed_roll_days": 105})])
    _fs_cal_md = "\n".join(futures_sleeve_block(_fs_cal))
    chk("L289 futures sleeve: the widest ruler spread is printed with both readings and the missed days",
        "6.91pp" in _fs_cal_md and "2.88%" in _fs_cal_md and "9.79%" in _fs_cal_md
        and "105 个换月日" in _fs_cal_md and "口径选择，不是测量" in _fs_cal_md, _fs_cal_md[-700:])
    _fs_nocal = dict(_fs_fx, rows=[dict(r, carry_caliber=None) for r in _fs_fx["rows"]])
    _fs_nocal_md = "\n".join(futures_sleeve_block(_fs_nocal))
    chk("L290 futures sleeve: no caliber reading prints no band (an absent ruler is not a 0.00pp band)",
        "口径带" not in _fs_nocal_md and "口径选择，不是测量" not in _fs_nocal_md,
        _fs_nocal_md[-400:])

    # ---- the account-size ladder (r1709) -----------------------------------------------
    _fl_fx = {"status": "ok", "readable": True, "evidence_cutoff": "2026-11-13",
              "declared": {"vol_target": 0.08, "margin_rate": 0.15,
                           "cash_rate_pct": 1.327,
                           "cash_rate_source": "data/repo_daily/GC001.csv yearly mean close"},
              "rows": [
                  {"product": "IC", "one_lot_notional_cny": 1275000.0,
                   "first_affordable_tier_cny": 5000000.0, "read_on_tier_cny": 5000000.0,
                   "net_pct_of_capital": 2.24, "admit": False, "admit_calendar": True,
                   "notional_x_capital_on_tier": 0.255, "stress_loss_pct_of_capital": 11.5},
                  {"product": "IH", "one_lot_notional_cny": 820020.0,
                   "first_affordable_tier_cny": 3000000.0, "read_on_tier_cny": 3000000.0,
                   "net_pct_of_capital": 1.64, "admit": False, "admit_calendar": False,
                   "notional_x_capital_on_tier": 0.273, "stress_loss_pct_of_capital": 9.4}]}
    _fl_md = "\n".join(futures_ladder_block(_fl_fx, book_ann=11.647))
    # two thresholds, both off the rows: borrowed-money stops at one-lot notional, sizing
    # starts at the first tier. A page that prints only one of them answers a different question.
    chk("L278 account ladder: the leverage-free threshold and the sized threshold are both read off the rows",
        "第一个起点" in _fl_md and "第二个起点" in _fl_md
        and "820,020" in _fl_md and "1,275,000" in _fl_md
        and "3,000,000" in _fl_md and "5,000,000" in _fl_md
        and "8% 波动目标" in _fl_md, _fl_md[:900])
    # the yield at that tier is printed against the book's own, and the sentence is not
    # allowed to read as "save up and it works"
    chk("L279 account ladder: the tier's own yield is printed beside the book's, and it is called worse",
        "1.64%/年" in _fl_md and "11.65%" in _fl_md and "低一档" in _fl_md
        and "等到买得起" in _fl_md, _fl_md[:1200])
    # both halves of a disagreeing ruler on the page: all four refused, two admitted on the
    # calendar mask. Printing one half would turn a ruler gap into a decision.
    chk("L280 account ladder: the refused and the calendar-admitted halves are printed together",
        "拒 / 过" in _fl_md and "拒 / 拒" in _fl_md and "能过闸" in _fl_md
        and "还没统一的尺子" in _fl_md, _fl_md[-1200:])
    chk("L281 account ladder: an unreadable face says cannot-check, not 'no size works'",
        "无法核验" in "\n".join(futures_ladder_block({"readable": False}))
        and "没有位置" not in "\n".join(futures_ladder_block({"readable": False})), "unreadable=OK")
    # and the live face must read the published capital file, not just the fixture
    _fl_live = futures_ladder_face()
    chk("L282 account ladder: the live face reads the published capital file and keeps four products",
        _fl_live.get("readable") is True and len(_fl_live.get("rows") or []) == 4
        and _fl_live.get("smallest_affordable_tier_cny") is not None,
        str({k: _fl_live.get(k) for k in ("status", "smallest_affordable_tier_cny")})[:160])

    # r1710: when the split explains the two rulers, the page must stop calling it unresolved,
    # and the numbers it names must come off the split (not typed into the sentence).
    _fl_dil = {"readable": True, "dilution": {
        "verdict": "GAP_IS_ARITHMETIC", "identity_all_hold": True,
        "pairs": {"IC": {"reading": "MISSED_ROLLS_ARE_A_FAKE_LOSS",
                         "missed_roll_days": 105, "missed_roll_days_ann_pct": -146.492,
                         "kept_by_both_ann_pct": 9.837}}},
        "declared": {"vol_target": 0.08, "margin_rate": 0.15},
        "rows": [{"product": "IC", "admit": False, "admit_calendar": True,
                  "one_lot_notional_cny": 1275000.0, "first_affordable_tier_cny": 5000000.0,
                  "net_pct_of_capital": 2.24, "notional_x_capital_on_tier": 0.255,
                  "stress_loss_pct_of_capital": 11.5}]}
    _fl_dil_md = "\n".join(futures_ladder_block(_fl_dil, book_ann=11.647))
    chk("L283 account ladder: an explained ruler gap stops being called unresolved, and the split's own numbers ride in the sentence",
        "不是两种意见" in _fl_dil_md and "还没统一的尺子" not in _fl_dil_md
        and "105" in _fl_dil_md and "-146" in _fl_dil_md and "9.84" in _fl_dil_md, _fl_dil_md[-1400:])
    # the fail-safe direction: a split that does not reproduce the readings must not be used
    # to declare the question settled
    _fl_bad = json.loads(json.dumps(_fl_dil))
    _fl_bad["dilution"]["identity_all_hold"] = False
    chk("L284 account ladder: a split whose identity does not hold leaves the question open",
        "还没统一的尺子" in "\n".join(futures_ladder_block(_fl_bad, book_ann=11.647)),
        "\n".join(futures_ladder_block(_fl_bad, book_ann=11.647))[-600:])

    # r1711: the capital face prices the same tier under both roll masks. The table printed
    # only the published one while the next bullet called that ruler broken -- both must ride.
    _fl_two = json.loads(json.dumps(_fl_dil))
    _fl_two["rows"][0]["net_pct_of_capital_by_mask"] = {"published": 2.24, "calendar": 3.12}
    _fl_two_md = "\n".join(futures_ladder_block(_fl_two, book_ann=11.647))
    chk("L285 account ladder: the tier yield is printed under both roll masks off the row",
        "2.24%（published 口径）" in _fl_two_md and "3.12%（calendar 口径）" in _fl_two_md
        and "2.24% / 3.12%/年" in _fl_two_md, _fl_two_md[:1400])
    # the printed conclusion follows the strongest ruler: a mask that clears the book must
    # stop the page from calling the line a tier below
    _fl_two["rows"][0]["net_pct_of_capital_by_mask"] = {"published": 2.24, "calendar": 12.5}
    _fl_above_md = "\n".join(futures_ladder_block(_fl_two, book_ann=11.647))
    chk("L286 account ladder: when a mask clears the book the 'still a tier below' line flips",
        "低一档" not in _fl_above_md and "不低于这本书" in _fl_above_md, _fl_above_md[:1400])
    # one absent mask is an absent reading, never a reason to borrow the other one
    _fl_one = json.loads(json.dumps(_fl_two))
    _fl_one["rows"][0]["net_pct_of_capital_by_mask"] = {"published": 2.24, "calendar": None}
    _one_md = "\n".join(futures_ladder_block(_fl_one, book_ann=11.647))
    chk("L287 account ladder: an absent mask reading prints '?', not the other mask's number",
        "2.24% / ?/年" in _one_md and "2.24%（published 口径）" in _one_md, _one_md[:1400])
    chk("L288 account ladder: the surviving-days sentence never calls the surviving days removed",
        "都保留" in _fl_dil_md and "都被剔除的日子" not in _fl_dil_md, _fl_dil_md[-1200:])

    # r1713: the strictest ruler. The page has to show whether "passes" belongs to the trade
    # or to the ruler the reader opened -- so the third column and the verdict sentence ride
    # together, and a missing third ruler is a missing reading, never an inherited answer.
    _fl_three = json.loads(json.dumps(_fl_dil))
    _fl_three["rows"][0]["net_pct_of_capital_by_mask"] = {"published": 2.24, "calendar": 3.12,
                                                         "strictest": 3.05}
    _fl_three["rows"][0]["admit_calendar"] = True
    _fl_three["rows"][0]["admit_strictest"] = True
    _three_md = "\n".join(futures_ladder_block(_fl_three, book_ann=11.647))
    chk("L291 account ladder: the strictest ruler rides as a third column and verdict, and when "
        "it agrees with the complete mask the page says the pass is not a choice of ruler",
        "2.24% / 3.12% / 3.05%/年" in _three_md and "同一批过线品种" in _three_md
        and "三把" in _three_md, _three_md[:1800])
    _fl_no3 = json.loads(json.dumps(_fl_three))
    _fl_no3["rows"][0]["net_pct_of_capital_by_mask"] = {"published": 2.24, "calendar": 3.12}
    _fl_no3["rows"][0]["admit_strictest"] = None
    _no3_md = "\n".join(futures_ladder_block(_fl_no3, book_ann=11.647))
    chk("L292 account ladder: a face without the strictest ruler prints two columns and claims "
        "nothing about the third",
        "2.24% / 3.12%/年" in _no3_md and "同一批过线品种" not in _no3_md
        and "strictest" not in _no3_md, _no3_md[:1800])

    # r1714: the one affordable contract has a second use -- hedging the book's index leg.
    # Every number in the block must come off the face row, and the coarse-unit sentence must
    # follow the ratio rather than a fixed opinion about hedging.
    _fh_fx = {"readable": True, "beta": 0.0745, "corr": 0.142,
              "variance_removable_pct": 2.0, "min_unit_notional": 820020.0,
              "splice_days_dropped": 85, "verdict": "UNEXECUTABLE_AT_THIS_SIZE",
              "at_capital": 1000000.0, "unit_over_target": 11.0,
              "capital_for_one_lot": 11001516.0, "vol_delta_pp": -0.10,
              "maxdd_delta_pp": -0.05, "sharpe_delta": -0.020}
    _fh_md = "\n".join(futures_hedge_block(_fh_fx))
    chk("L293 hedge block: beta, variance share, coarse-unit ratio and the account that would fix it all come off the row",
        "0.074" in _fh_md and "2.0%" in _fh_md and "11.0 倍" in _fh_md
        and "1100" in _fh_md and "85 个换月日" in _fh_md, _fh_md[:1400])
    # when the unit is fine, the block must stop saying "not a hedge"
    _fh_fine = json.loads(json.dumps(_fh_fx))
    _fh_fine["unit_over_target"] = 0.5
    _fine_md = "\n".join(futures_hedge_block(_fh_fine))
    chk("L294 hedge block: a fine-grained unit stops calling the only tradeable version a second position",
        "不是对冲" not in _fine_md and "粒度够用" in _fine_md, _fine_md[:1400])
    chk("L295 hedge block: an unreadable face says cannot-check and states no verdict",
        "无法核验" in "\n".join(futures_hedge_block({"readable": False, "why": "no file"}))
        and "不是对冲" not in "\n".join(futures_hedge_block({"readable": False})))

    # r1715: the tail-beta interval face. Every printed number must come off the row.
    _ft_fx = {"readable": True, "cuts_pct": -0.02, "tail_n": 52, "tail_beta": 0.613,
              "tail_ci_lo": 0.110, "tail_ci_hi": 0.833, "share_above_uncond": 0.96,
              "uncond_beta": 0.0745, "dsharpe": -0.021, "dsharpe_lo": -0.099,
              "dsharpe_hi": 0.071, "tail_verdict": "TAIL_BETA_IS_REAL",
              "hedge_verdict": "HEDGE_NOT_MEASURABLE", "resamples": 2000}
    _ft_md = "\n".join(futures_hedge_tail_block(_ft_fx))
    chk("L296 tail block: days, beta, interval and the share of draws above the average all come off the row",
        "52 天" in _ft_md and "0.613" in _ft_md and "[0.110, 0.833]" in _ft_md
        and "96%" in _ft_md and "2000 次" in _ft_md, _ft_md[:1400])
    chk("L297 tail block: a Sharpe interval straddling zero reads as no measurable gain, not a loss",
        "跨过 0" in _ft_md and "亏损" in _ft_md and "HEDGE_NOT_MEASURABLE" in _ft_md, _ft_md[:1400])
    _ft_wide = json.loads(json.dumps(_ft_fx))
    _ft_wide.update({"dsharpe": 0.04, "dsharpe_lo": 0.01, "dsharpe_hi": 0.09,
                     "hedge_verdict": "HEDGE_IMPROVES_SHARPE"})
    _wide_md = "\n".join(futures_hedge_tail_block(_ft_wide))
    chk("L298 tail block: an interval entirely above zero flips the sentence to a gain",
        "整段在 0 以上" in _wide_md and "跨过 0" not in _wide_md, _wide_md[:1400])
    chk("L299 tail block: an unreadable interval says cannot-check and never prints a zero",
        "无法核验" in "\n".join(futures_hedge_tail_block(
            {"readable": True, "cuts_pct": -0.01, "tail_n": 235}))
        and "无法核验" in "\n".join(futures_hedge_tail_block({"readable": False})))

    # r1717: the idle-cash face. Every number in the block must come off the row, the
    # sentence about "big enough" must follow the gain against the frozen line, and a paid
    # headline that loses Sharpe must say so rather than inheriting the ADMIT wording.
    _ic_fx = {"readable": True, "verdict": "ADMIT", "cagr_without_pct": 11.55,
              "cagr_with_pct": 12.13, "gain_pp": 0.58, "sharpe_without": 1.137,
              "sharpe_with": 1.188, "maxdd_without_pct": -10.56, "maxdd_with_pct": -10.47,
              "idle_share_mean": 0.3032, "cny_per_year_on_1m": 5800.0,
              "vehicle_net_pct": 1.7731, "vehicle_published_pct": 1.7689,
              "vehicle_gap_bp": 0.4449, "control_max_rel_err": 1.9e-15,
              "bars": 1662, "bars_with_cash": 1402,
              "criteria": {"C2_cagr_gain_pp": 0.3}, "gates": {"C0_control": True}}
    _ic_md = "\n".join(idle_cash_block(_ic_fx))
    chk("L300 idle cash: both headlines, the gain, idle share and the per-million yuan all come off the row",
        "11.55%/年" in _ic_md and "12.13%/年" in _ic_md and "+0.58 个百分点" in _ic_md
        and "30%" in _ic_md and "¥5,800" in _ic_md and "1.9e-15" in _ic_md, _ic_md[:1600])
    _ic_small = json.loads(json.dumps(_ic_fx))
    _ic_small.update({"cagr_with_pct": 11.70, "gain_pp": 0.15, "verdict": "REJECT"})
    _ic_small_md = "\n".join(idle_cash_block(_ic_small))
    chk("L301 idle cash: a gain under the frozen line flips the sentence to 'changes nothing'",
        "够不着" in _ic_small_md and "该按有息算" not in _ic_small_md, _ic_small_md[:1600])
    _ic_worse = json.loads(json.dumps(_ic_fx))
    _ic_worse.update({"sharpe_with": 1.090, "gates": {"C3_sharpe_must_not_fall": False}})
    _ic_worse_md = "\n".join(idle_cash_block(_ic_worse))
    chk("L302 idle cash: a paid headline that costs Sharpe prints the fall and names the failed gate",
        "1.137 → 1.090" in _ic_worse_md and "C3_sharpe_must_not_fall" in _ic_worse_md,
        _ic_worse_md[:1600])
    _ic_arm = json.loads(json.dumps(_ic_fx))
    _ic_arm.update({"arms": {"declared": {"lag": 1, "cagr_without_pct": 9.12,
                                          "cagr_with_pct": 9.70, "sharpe_with": 0.926,
                                          "maxdd_with_pct": -11.98}},
                    "arm_gap": {"cagr_with_pct": -2.43}})
    _ic_arm_md = "\n".join(idle_cash_block(_ic_arm))
    chk("L303b idle cash: the declared-execution arm is printed beside the as-coded pair "
        "with its gap",
        "9.70%/年" in _ic_arm_md and "低 2.43 个百分点" in _ic_arm_md
        and "0.926" in _ic_arm_md, _ic_arm_md[:1800])
    chk("L303c idle cash: a face without the declared arm says cannot-check and never lets "
        "the as-coded number pass as declared",
        "无法核验" in "\n".join(idle_cash_block(_ic_fx)), _ic_md[:1800])
    chk("L303 idle cash: an unreadable face says cannot-check and prints no headline",
        "无法核验" in "\n".join(idle_cash_block({"readable": False, "why": "no file"}))
        and "12.13" not in "\n".join(idle_cash_block({"readable": False})))
    # L304-L305 (r1719): the page now carries the one window still ahead of the reader. Paired:
    # the line must name both dates off the block (not a page clock), and a block without a
    # forward reading must say so instead of dropping the question in silence.
    _fwd_blk = {"verdict": "TWO_RATES", "cash_amount_cny": 500000.0,
                "spot": {"pct": 1.20, "date": "2026-11-13", "cny": 500000 * 0.012 * 23 / 365},
                "book_rate": {"pct": 1.80, "source": "etf_book_idle_cash.json"},
                "start_session": "2026-11-16", "end_session": "2026-12-09",
                "calendar_days": 23, "start_basis": "exchange_calendar",
                "book": {"pct": 1.80, "cny": 500000 * 0.018 * 23 / 365}}
    try:
        from scripts import etf_book_order as _fwd_ord
    except Exception:                                       # noqa: BLE001
        import etf_book_order as _fwd_ord
    _fwd_win = _fwd_ord.cash_forward_window(_fwd_blk, "2026-12-09",
                                            cal=["2026-11-13", "2026-11-16"])
    _fwd_txt = "\n".join(cash_money_block(
        {"status": "ok", "block": _fwd_blk, "forward": _fwd_win, "next_bar": "2026-12-09"}))
    _fwd_line = "\n".join(_fwd_ord.cash_forward_md(_fwd_win))
    chk("L304 idle cash: the forward window names both dates and says the rate is assumed",
        "2026-11-16" in _fwd_line and "2026-12-09" in _fwd_line
        and "假设利率不动" in _fwd_line and "今天" not in _fwd_line
        and _fwd_line in _fwd_txt, _fwd_line[:400])
    _no_fwd_txt = "\n".join(cash_money_block(
        {"status": "ok", "block": _fwd_blk, "forward": None,
         # r2667: the block is the ticket's, and it says it has no window -- that is a
         # reading, not a missing one. Without the flag the block would be re-derived from
         # next_bar, which is exactly the silent substitute this leg forbids.
         "forward_claimed": True, "next_bar": None}))
    # L304b (r1749): the ticket now prices commission on the window it prints. Paired: a
    # fee-carrying block must reach the page with what the account banks, and a block written
    # before the fee existed must say its figure is gross rather than pass for the net one.
    chk("L304b idle cash: the page carries what the account banks, not just the quote",
        "入账" in _fwd_line and "佣金" in _fwd_line and "毛收" in _fwd_line,
        _fwd_line[-300:])
    _fwd_pre = dict(_fwd_blk)
    _fwd_pre_win = {"verdict": "TWO_RATES", "sentence": "这段窗口付 ¥300。",
                    'cash_amount_cny': 500000.0}
    _fwd_pre_txt = "\n".join(cash_money_block(
        {"status": "ok", "block": _fwd_pre, "forward": _fwd_pre_win, "next_bar": "2026-12-09"}))
    chk("L304c idle cash: a pre-fee block is labelled gross, never read as the net figure",
        "毛收" in _fwd_pre_txt and "重出票据" in _fwd_pre_txt, _fwd_pre_txt[-300:])
    # L304d-e (r1750): the three-rate table answered "一年约赚多少" with gross money, one
    # section below a window that already banks net. Paired: a fee-carrying block names the
    # net under the quotes; a block priced before the fee existed must print no net claim.
    _cmr_lines = "\n".join(cash_money_block(_cmf_r))
    chk("L304d idle cash: the three-rate table names what the account banks under the quotes",
        "毛" in _cmr_lines and "入账" in _cmr_lines
        and format(float(_cmb_r["spot"]["net_annual_cny"]), ",.0f") in _cmr_lines,
        "; ".join(l for l in _cmr_lines.split("\n") if "入账" in l)[:200])
    chk("L304e idle cash: a ticket block priced before the fee existed prints no net claim",
        "入账" not in _cm_lines,
        "; ".join(l for l in _cm_lines.split("\n") if "入账" in l)[:200])
    chk("L304e idle cash: a block priced before the fee existed prints no net claim",
        "入账" not in _lag_lines,
        [l for l in _lag_lines.split("\n") if "入账" in l][:1])

    chk("L305 idle cash: a block with no forward reading says so instead of going silent",
        "下一段窗口付多少" in _no_fwd_txt and "没有" in _no_fwd_txt
        and "今日" not in _no_fwd_txt, _no_fwd_txt[-400:])

    # L309-L312 (r1721): the cash paragraph prints one gap for two causes. Paired: a band
    # that never fires must say so, a band that does fire must say the opposite, the split
    # must name both parts and the commission share, and an unreadable face must print no
    # number at all.
    _cc_fx = {"readable": True, "source": "results/etf_book_cash_caliber_band.json",
              "band_bp": 1.0, "share_in_band_pct": 1.264, "bars": 1662,
              "median_abs_bp": 33.5, "band_50_bp": 33.5, "band_90_bp": 90.4,
              "window_net_pct": 1.7731, "window_gross_pct": 2.0196, "quote_pct": 1.265,
              "quote_date": "2026-11-13", "commission_bp": 24.649,
              "rate_diff_bp": -75.455, "total_bp": -50.806, "commission_share_pct": 48.52,
              "split_readable": True, "control_error_bp": 0.004,
              "verdict": "CALIBER_BAND_IS_DECORATIVE",
              "fee_verdict": "PRINTED_GAP_IS_PARTLY_A_FEE"}
    _cc_md = "\n".join(cash_caliber_block(_cc_fx, page_bar="2026-11-13", page_day="2026-11-13"))
    chk("L309 cash caliber: a band that fires on 1% of days is named decorative, not an alarm",
        "1.26%" in _cc_md and "装饰性的分支" in _cc_md and "不能当警报读" in _cc_md,
        _cc_md[:1600])
    chk("L310 cash caliber: the split names both parts, the fee share, and the wider true gap",
        "+24.65" in _cc_md and "-75.45" in _cc_md and "48.5%" in _cc_md
        and "更远" in _cc_md and "-50.81" in _cc_md and "今天（2026-11-13 的报价）比窗口均值低" in _cc_md,
        _cc_md[:1600])
    _cc_ok = dict(_cc_fx, verdict="CALIBER_BAND_REACHABLE", fee_verdict="PRINTED_GAP_IS_A_RATE_DIFFERENCE",
                  commission_share_pct=2.0, share_in_band_pct=40.0)
    _cc_ok_md = "\n".join(cash_caliber_block(_cc_ok, page_bar="2026-11-13", page_day="2026-11-13"))
    chk("L311 cash caliber: the opposite readings print the opposite sentences",
        "CALIBER_BAND_REACHABLE" in _cc_ok_md and "装饰性的分支" not in _cc_ok_md
        and "不是成本" in _cc_ok_md, _cc_ok_md[:1600])
    # the day word is bound to a bar: a page rebuilt later names the quote's date instead.
    _cc_next = "\n".join(cash_caliber_block(_cc_fx, page_bar="2026-11-14", page_day="2026-11-14"))
    chk("L312a cash caliber: a page rebuilt on a later day names the quote's bar, not today",
        "今天比窗口均值低" not in _cc_next and "2026-11-13 那天比窗口均值低" in _cc_next
        and "不是今天的新报价" in _cc_next, _cc_next[:1600])
    _cc_gone = "\n".join(cash_caliber_block({"readable": False, "why": "no file"}))
    chk("L312 cash caliber: an unreadable face says cannot-check and prints neither number",
        "无法核验" in _cc_gone and "50.81" not in _cc_gone and "24.65" not in _cc_gone, _cc_gone[:800])

    # L313-L315 (r1722): one lot against one leg. Every percentage and every "capital where
    # it becomes a leg" must come off the face row; an empty book must say the 30% line does
    # not hold rather than print an empty list; an unreadable face must print no number.
    _lf_fx = {"readable": True, "leg_max_share": 0.30, "evidence_cutoff": "2026-11-13",
              "one_lot_is_the_book": ["IC", "IH"],
              "expressible_as_a_leg": ["510300", "510050"],
              "undeclared_multiplier": ["AU"],
              "shares_at_1m": {"IC": 1.275, "IH": 0.82},
              "etf_shares_at_1m": {"510300": 0.0004, "510050": 0.0003},
              "capital_needed": {"IC": 4250000.0, "IH": 2733400.0}}
    _lf_md = "\n".join(lot_floor_block(_lf_fx))
    chk("L313 lot floor: both legs, both percentages and both capital thresholds come off the row",
        "IC 一手占 127.5%" in _lf_md and "IH 一手占 82.0%" in _lf_md
        and "4,250,000" in _lf_md and "2,733,400" in _lf_md and "30%" in _lf_md, _lf_md[:1600])
    _lf_empty = json.loads(json.dumps(_lf_fx))
    _lf_empty.update({"one_lot_is_the_book": [], "shares_at_1m": {}, "capital_needed": {}})
    _lf_empty_md = "\n".join(lot_floor_block(_lf_empty))
    chk("L314 lot floor: an empty book says the 30% line does not hold, not an empty list",
        "不成立" in _lf_empty_md and "一手就是整本" not in _lf_empty_md, _lf_empty_md[:1600])
    _lf_gone = "\n".join(lot_floor_block({"readable": False, "why": "no file"}))
    chk("L315 lot floor: an unreadable face says cannot-check and prints no percentage",
        "无法核验" in _lf_gone and "127.5" not in _lf_gone and "%" not in _lf_gone, _lf_gone[:800])

    # L315a-b (r1793): a section that priced two legs on two different bars must name the
    # OLDEST one -- on 11-16 both of these stamped the newer bar over numbers struck three
    # sessions earlier, and nothing on the page said so. The sentence is only for that case:
    # when every leg is on the same bar it must not appear (wallpaper is not a warning).
    _fs_lag = dict(_fs_fx, priced_bar="2026-11-13", evidence_cutoff="2026-11-16",
                   leg_bars={"IC": "2026-11-13", "IH": "2026-11-16"}, legs_behind=["IC"])
    _fs_lag_md = "\n".join(futures_sleeve_block(_fs_lag))
    chk("L315a futures sleeve: a lagging leg is named with the oldest bar, not the newest",
        "不在这根 bar 上" in _fs_lag_md and "2026-11-13" in _fs_lag_md
        and "2026-11-16" in _fs_lag_md and "IC" in _fs_lag_md.split("不在这根 bar 上")[1][:80],
        _fs_lag_md[-900:])
    chk("L315b futures sleeve: no warning when every leg sits on the same bar",
        "不在这根 bar 上" not in _fs_md, _fs_md[-400:])
    _lf_lag = dict(_lf_fx, priced_bar="2026-11-13", leg_bars={"IC": "2026-11-13"},
                   legs_behind=["IC"])
    _lf_lag_md = "\n".join(lot_floor_block(_lf_lag))
    chk("L315c lot floor: a lagging leg is named with the oldest bar",
        "最旧的那一根 2026-11-13" in _lf_lag_md and "IC" in _lf_lag_md, _lf_lag_md[-800:])
    chk("L315d lot floor: no warning when every leg sits on the same bar",
        "最旧的那一根" not in _lf_md, _lf_md[-400:])

    # L316-L317 (r1723): a leg whose panel file no lane refreshes must be named on the page
    # together with the bar it stopped on; an unreadable lane roster must say it cannot tell,
    # never fall silent (silence reads as "everyone writes everything").
    _lf_w = dict(_lf_fx)
    _lf_w["writer_check"] = {"readable": True, "no_declared_writer": ["TS"],
                             "no_declared_writer_bars": ["2026-09-24"]}
    _lf_w_md = "\n".join(lot_floor_block(_lf_w))
    chk("L316 lot floor: a leg nobody writes is named with the bar it stopped on",
        "不在期货更新车道的名单里" in _lf_w_md and "TS" in _lf_w_md
        and "2026-09-24" in _lf_w_md and "不进上面的判决" in _lf_w_md, _lf_w_md[:1600])
    _lf_unknown = dict(_lf_fx)
    _lf_unknown["writer_check"] = {"readable": False, "no_declared_writer": []}
    _lf_u_md = "\n".join(lot_floor_block(_lf_unknown))
    chk("L317 lot floor: an unreadable lane roster says cannot-tell, not nobody-writes",
        "说不出" in _lf_u_md and "无法核验不等于没人写" in _lf_u_md, _lf_u_md[:1600])

    # L318-L320 (r1725): the same question asked of every lane's own roster. Paired legs, the
    # family habit: a file on disk that the roster does not name must be printed with its name
    # (a count cannot be acted on); a lane with no defect must say so rather than print an
    # empty list; an unreadable face must say cannot-check and print no lane verdict.
    _ra_fx = {"readable": True, "lanes": 6, "matched": 4, "not_applicable": 1,
              "unreadable_lanes": [],
              "defects": [{"lane": "astock_daily", "verdict": "ROSTER_OMITS_DISK",
                           "on_disk_not_declared": ["002731", "301139"],
                           "declared_not_on_disk": ["001235"],
                           "declared_n": 5226, "disk_n": 5223}]}
    _ra_md = "\n".join(roster_audit_block(_ra_fx))
    chk("L318 roster audit: the files nobody refreshes are named, both directions",
        "002731" in _ra_md and "301139" in _ra_md and "001235" in _ra_md
        and "5226" in _ra_md and "5223" in _ra_md, _ra_md[:1600])
    _ra_clean = {"readable": True, "lanes": 3, "matched": 3, "not_applicable": 0,
                 "unreadable_lanes": [], "defects": []}
    _ra_clean_md = "\n".join(roster_audit_block(_ra_clean))
    chk("L319 roster audit: a clean board says every lane names its files, no empty list",
        "没有「在维护但不在名单」的成员" in _ra_clean_md
        and "要么把名字补进名单" not in _ra_clean_md, _ra_clean_md[:1600])
    _ra_gone = "\n".join(roster_audit_block({"readable": False, "why": "no file"}))
    chk("L320 roster audit: an unreadable face says cannot-check and names no lane",
        "无法核验" in _ra_gone and "astock_daily" not in _ra_gone, _ra_gone[:800])

    # L321-L322 (r1727): "absent member" is two states with opposite fixes -- quarantined
    # after N failed pulls (never returns on its own) vs queued (arrives next pull). The page
    # must say which one it is, and must not invent one when the lane keeps no log.
    _ra_q = {"readable": True, "lanes": 6, "matched": 5, "not_applicable": 1,
             "unreadable_lanes": [],
             "defects": [{"lane": "astock_daily", "verdict": "DECLARED_BUT_ABSENT",
                          "on_disk_not_declared": [], "declared_not_on_disk":
                          ["001235", "001381"], "declared_n": 5226, "disk_n": 5221,
                          "missing_disposition": {"threshold": 3,
                                                  "quarantined": ["001235", "001381"],
                                                  "pending": [], "unexplained": []}}]}
    _ra_q_md = "\n".join(roster_audit_block(_ra_q))
    chk("L321 roster audit: a quarantined member is named as 'not queued, will not come back'",
        "不是「还没拉」" in _ra_q_md and "3 次" in _ra_q_md and "001235" in _ra_q_md
        and "退役" in _ra_q_md, _ra_q_md[:1600])
    _ra_noq = {"readable": True, "lanes": 6, "matched": 5, "not_applicable": 1,
               "unreadable_lanes": [],
               "defects": [{"lane": "astock_daily", "verdict": "DECLARED_BUT_ABSENT",
                            "on_disk_not_declared": [], "declared_not_on_disk": ["001235"],
                            "declared_n": 5226, "disk_n": 5221,
                            "missing_disposition": None,
                            "missing_disposition_note": "attempts log absent (data/x.json)"}]}
    _ra_noq_md = "\n".join(roster_audit_block(_ra_noq))
    chk("L322 roster audit: no per-member log says cannot-tell, never assumes 'queued'",
        "无法分辨" in _ra_noq_md and "排在待拉队列" not in _ra_noq_md
        and "attempts log absent" in _ra_noq_md, _ra_noq_md[:1600])

    # L323-L324 (r1728): two lanes that used to fall through as silence. A roster published
    # only as a COUNT cannot be called complete (254 == 254 also describes one retired and
    # one added), and its panel's own last bar must ride along; a gitignored panel is ONE
    # machine's copy, so neither agreement nor absence here is the lane's statement.
    _ra_c = {"readable": True, "lanes": 9, "matched": 4, "not_applicable": 1,
             "unreadable_lanes": [], "defects": [],
             "unchecked_lanes": ["options", "ah_panel", "heat"],
             "count_only": [{"lane": "options", "declared_n": 254, "disk_n": 254,
                             "counts_agree": True,
                             "source": "results/options_update_status.json:panel.universe",
                             "panel_newest_bar": "2026-09-30"}],
             "local_copies": []}
    _ra_c_md = "\n".join(roster_audit_block(_ra_c))
    chk("L323 roster audit: a count that agrees is not the same set, and its own bar date rides along",
        "254" in _ra_c_md and "不等于同一批" in _ra_c_md and "2026-09-30" in _ra_c_md
        and "数据不一定新" in _ra_c_md and "没有「在维护但不在名单」的成员" not in _ra_c_md,
        _ra_c_md[:1600])
    _ra_l = {"readable": True, "lanes": 9, "matched": 4, "not_applicable": 1,
             "unreadable_lanes": [], "defects": [], "unchecked_lanes": ["ah_panel", "heat"],
             "count_only": [],
             "local_copies": [
                 {"lane": "ah_panel", "owner": "bm-a", "keying": None,
                  "observed": "DECLARED_BUT_ABSENT", "declared_n": 211,
                  "local_disk_n": 187,
                  "laneside": {"value": 187, "agree": True,
                               "source": "results/ah_panel_status.json:fresh_pairs"},
                  "missing_disposition": {"quarantined": ["00038"], "pending": [],
                                          "unexplained": []}},
                 {"lane": "heat", "owner": "bm-a", "keying": "date"}]}
    _ra_l_md = "\n".join(roster_audit_block(_ra_l))
    chk("L324 roster audit: a gitignored panel is one machine's copy; a date-keyed lane says so",
        "只说明这台机" in _ra_l_md and "bm-a" in _ra_l_md
        and "全部记在车道自己的隔离表里" in _ra_l_md
        and "按日命名" in _ra_l_md and "没有「在维护但不在名单」的成员" not in _ra_l_md,
        _ra_l_md[:1600])

    # L306-L308 (r1720): the marks belong to a book, and it is not always the sheet's book.
    # Paired: two widths must name both numbers and the overlap; equal widths must NOT borrow
    # the receipt sentence; an empty roster must say it cannot tell (never a width of 0).
    _fwd_seed = dict(page["forward"] or {})
    _fwd_seed.update({"nav": 1.0109, "inception": "2026-10-23", "as_of": "2026-11-13",
                      "since_inception_pct": 1.095, "bars": 16})
    _fwd_two = dict(_fwd_seed, book_n_hold=12, ticket_n_hold=5, names_overlap=5,
                    book_bar="2026-11-11")
    _txt_two = render_md(dict(page, forward=_fwd_two))
    chk("L306 forward: a 12-name record under a 5-name sheet names both books and the overlap",
        "**12 名**" in _txt_two and "**5 名**" in _txt_two and "重合 5 名" in _txt_two
        and "2026-11-11" in _txt_two and "不是上面的" in _txt_two,
        "two-width sentence present")
    _fwd_one = dict(_fwd_seed, book_n_hold=5, ticket_n_hold=5, names_overlap=5,
                    book_bar="2026-11-11")
    _txt_one = render_md(dict(page, forward=_fwd_one))
    chk("L307 forward: equal widths read as one book and never borrow the receipt sentence",
        "同一本（都是 5 名）" in _txt_one and "不是上面的" not in _txt_one,
        "same-width sentence present")
    _fwd_none = dict(_fwd_seed, book_n_hold=None, ticket_n_hold=None, names_overlap=None)
    _txt_none = render_md(dict(page, forward=_fwd_none))
    chk("L308 forward: an unreadable roster says it cannot tell, never a width of zero",
        "是不是同一本" in _txt_none and "**0 名**" not in _txt_none
        and "同一本（都是" not in _txt_none,
        "cannot-tell sentence present")

    # r1801: the concentration line priced on the caliber the ticket promises
    _yc_base = {"data": {"last": "2026-11-16"},
                "books": [{"year_metrics": {"top2_share": 0.7084,
                                            "top2_share_full_only": 0.7278}}],
                "decision": {"verdict": "ADMIT",
                             "diagnostics_have_no_veto": ["Y4_top2_share"],
                             "reads": {"oos_sharpe": 1.8105, "oos_sharpe_min": 0.7,
                                       "cagr_after_cost_pct": 11.45, "cagr_min_pct": 6.0,
                                       "impact_max_pct_of_adv": 1.0,
                                       "capacity_veto_lens": "1M",
                                       "capacity_by_capital": {"1M": {"impact_pct_of_adv": 0.319}}}}}
    _yc_keep = dict(_yc_base, caliber={
        "line_top2_share_max_pct": 70.0, "top2_gap_pp": 3.1, "verdict": "CALIBER_KEEPS_Y4",
        "entry_lag0": {"top2_share_pct": 70.84, "passes": False, "cagr_pct": 11.45},
        "entry_lag1": {"top2_share_pct": 73.94, "passes": False, "cagr_pct": 10.42}})
    _yc_md = "\n".join(year_gate_caliber_block(_yc_keep))
    chk("L325 year-gate caliber: all three readings reach the page and the line is named a diagnostic",
        "70.84%" in _yc_md and "72.78%" in _yc_md and "73.94%" in _yc_md
        and "诊断行不是否决行" in _yc_md
        and "CALIBER_KEEPS_Y4" in _yc_md and "不移动判词" in _yc_md,
        "three readings + diagnostic sentence + keeps verdict")

    _yc_flip = dict(_yc_base, caliber={
        "line_top2_share_max_pct": 70.0, "top2_gap_pp": 3.1, "verdict": "CALIBER_FLIPS_Y4",
        "entry_lag0": {"top2_share_pct": 70.84, "passes": True, "cagr_pct": 11.45},
        "entry_lag1": {"top2_share_pct": 73.94, "passes": False, "cagr_pct": 10.42}})
    _yc_flip_md = "\n".join(year_gate_caliber_block(_yc_flip))
    chk("L326 year-gate caliber: a caliber that DOES move the verdict is not printed as 'keeps'",
        "移动了" in _yc_flip_md and "不移动判词" not in _yc_flip_md
        and "闸两边" in _yc_flip_md,
        "flip verdict printed as a move, both-side flag present")

    _yc_miss_md = "\n".join(year_gate_caliber_block({}))
    chk("L327 year-gate caliber: a missing block says cannot-read, never 'the readings agree' or a zero",
        "读不出来" in _yc_miss_md and "0.00%" not in _yc_miss_md
        and "几种算法一样" in _yc_miss_md,
        "cannot-read sentence, no zero substitution")

    _yc_bad = dict(_yc_keep, caliber=dict(_yc_keep["caliber"], top2_gap_pp=9.9))
    _yc_bad_md = "\n".join(year_gate_caliber_block(_yc_bad))
    chk("L328 year-gate caliber: a block whose own difference disagrees with its readings is caught",
        "口径块自己对不上" in _yc_bad_md and _yc_bad_md.count("9.90") == 1
        and "口径让集中度" not in _yc_bad_md and "越往真实成交走" not in _yc_bad_md,
        "contradiction named once, and no downstream sentence reuses the stray figure")

    # the same number lives in two places on one face: the book's own year metrics and the
    # caliber block's lag-0 arm. A table built from two disagreeing copies is not one book.
    _yc_two = dict(_yc_keep, books=[{"year_metrics": {"top2_share": 0.6881,
                                                     "top2_share_full_only": 0.7278}}])
    _yc_two_md = "\n".join(year_gate_caliber_block(_yc_two))
    chk("L329 year-gate caliber: two stored copies of the net-sum that disagree are caught",
        "自己两处对不上" in _yc_two_md and "68.81%" in _yc_two_md
        and "诊断行不是否决行" not in _yc_two_md,
        "cross-copy mismatch named, downstream sentences withheld")

    # the stability face: today's "same basket" list re-asked on the years before it
    _st_face = {"status": "ok", "artifact": "results/etf_alias_stability.json",
                "session": "2026-11-17", "evidence_cutoff": "2026-11-17",
                "sentence": "今天这张盘口有 867 对异名同篮；每窗只留下（T-1y 57.2%）——判词 WINDOW_LUCK。",
                "verdict": "WINDOW_LUCK",
                "stability": {"verdict": "WINDOW_LUCK", "n_pairs": 867,
                              "n_measurable_before": 538, "n_held_every_window": 137,
                              "n_refused_somewhere": 401, "n_not_measurable": 329,
                              "hold_rate": 0.2546,
                              "refused_by_gate": {"DAYS_APART": 35, "WALKS_APART": 394},
                              "per_window": [{"label": "T-1y", "measured": 538, "same_basket": 308,
                                              "share": 0.5725}],
                              "by_trials": {"1": {"pairs": 118, "held_every_window": 79, "rate": 0.6695},
                                            "4": {"pairs": 226, "held_every_window": 19, "rate": 0.0841}},
                              "pooled_per_window_rate": 0.5555,
                              "held_if_windows_were_independent": 139.6},
                "families": {"n_over_material_line": 2, "total_cost_cny": 1311.2,
                             "cost_where_every_pair_held_cny": 694.5},
                "crosscheck": {"note": "同一窗不同宇宙：差在宇宙不在规则"}}
    _st_md = "\n".join(alias_stability_block(_st_face))
    chk("L330 stability: the face's own counts and yuan reach the page, and the date is the face's",
        "867" in _st_md and "137" in _st_md and "538" in _st_md
        and "1,311" in _st_md and "694" in _st_md and "2026-11-17" in _st_md,
        "counts + money + face cutoff on the page")

    chk("L331 stability: the exam-count split is printed, not folded into one rate",
        "1 个历史窗可数的 118 对里过 79 对" in _st_md
        and "4 个历史窗可数的 226 对里过 19 对" in _st_md
        and "139.6" in _st_md,
        "by-trials rows and the independence expectation")

    _st_miss = "\n".join(alias_stability_block({}))
    chk("L332 stability: a missing face says cannot-read and prints no counts",
        "读不到" in _st_md or "读不到稳定性面" in _st_miss,
        "cannot-read sentence")
    chk("L333 stability: a WINDOW_LUCK verdict is not printed as 'still holds'; a missing face is not a pass",
        "只在这一年成立" in _st_md and "换年份仍成立" not in _st_md
        and "867" not in _st_miss and "读不到" in _st_miss,
        "verdict word follows the face; absent face carries no counts")

    # r1816: the capacity block prices the veto's distance; this one asks whether the same
    # twelve names place at the capitals that veto allows. A missing face must read as
    # "cannot verify", never as "it places", and the rung capitals are the gate's own.
    _ct_face = {"status": "ok", "artifact": "results/etf_book_capacity_ticket.json",
                "verdict": "TRADABLE_ON_A_TYPICAL_DAY",
                "sentence": "平常的一天（496,475 元）装得下；最差的一天（340,837 元）装不下。",
                "rungs": [{"tag": "best", "capital_cny": 991420.84,
                           "verdict": "TRADABLE_AT_991420", "n_unfilled": 0},
                          {"tag": "typical", "capital_cny": 496475.93,
                           "verdict": "TRADABLE_AT_496475", "n_unfilled": 0},
                          {"tag": "worst", "capital_cny": 340837.76,
                           "verdict": "RESIDUAL_TOO_BIG_AT_340837", "n_unfilled": 0}],
                "one_lot_floor_cny": 14875.99, "evidence_cutoff": "2026-11-17",
                "ticket_file": "results/etf_book_order/TICKET-2026-11-17-card.json"}
    _ct_md = "\n".join(capacity_ticket_block(_ct_face))
    chk("L334 capacity ticket: the three rungs and the one-lot floor reach the page",
        "496,476" in _ct_md and "340,838" in _ct_md and "14,876" in _ct_md
        and "TRADABLE_ON_A_TYPICAL_DAY" in _ct_md and "2026-11-17" in _ct_md,
        "rung capitals + floor + verdict + face cutoff")
    _ct_miss = "\n".join(capacity_ticket_block({}))
    chk("L335 capacity ticket: a missing face says cannot-read and prints no rung",
        "读不到" in _ct_miss and "496,476" not in _ct_miss
        and "每一名至少一手所需的资本" not in _ct_miss,
        "cannot-read sentence, no capitals, no floor")

    # r1326: the width table ranks the TICKET's decision bar; the page must name that bar,
    # say where it came from, and keep the gate's own reading labelled as another book.
    _wf_row = {"n": 5, "per_name_cny": 200000.0, "adv_weakest_sym": "159519",
               "impact_pct_of_adv": 1.0649, "fits": False, "capital_at_line_cny": 939056.0}
    _wf_face = {"status": "ok", "artifact": "results/etf_book_width_fit.json",
                "verdict": "MIN_WIDTH_THAT_FITS", "min_width": 6,
                "rows": [_wf_row], "sentence": "s", "line_pct": 1.0,
                "decision_bar": "2026-11-11", "panel_last_bar": "2026-11-17",
                "bar_source": "ticket_decision_bar",
                "ticket_agreement": {"status": "AGREES_WITH_TICKET",
                                     "sentence": "宽度 5 与票面同书"},
                "gate_vs_ticket": {"gate_picks": ["159207", "562060", "159549",
                                                  "513800", "513690"],
                                   "ticket_picks": ["510760", "512040", "159655",
                                                    "513690", "159519"],
                                   "shared_names": ["513690"], "shared_n": 1},
                "gate_reads": {"impact_pct_of_adv": 1.0087}}
    _wf_md = "\n".join(width_fit_block(_wf_face))
    chk("L336 width fit: the decision bar, its source and the newer panel bar are all printed",
        "2026-11-11" in _wf_md and "2026-11-17" in _wf_md and "票面自己的决策日" in _wf_md
        and "两根 bar 的数不互换" in _wf_md,
        "two bars named + source sentence")
    chk("L337 width fit: the gate's reading is labelled as its own ranking, never added to this one",
        "1.0087" in _wf_md and "共同名字 **1/5**" in _wf_md and "不得相加" in _wf_md,
        "gate number + shared-name count + no-addition sentence")
    _wf_bad = dict(_wf_face, ticket_agreement={"status": "DISAGREES_WITH_TICKET",
                                               "mismatched": ["width5_impact"],
                                               "sentence": "宽度 5 与票面**不是同一本书**"})
    _wf_bad_md = "\n".join(width_fit_block(_wf_bad))
    chk("L338 width fit: a table priced on another book is printed as a disagreement",
        "DISAGREES_WITH_TICKET" in _wf_bad_md and "不是同一本书" in _wf_bad_md,
        "disagreement verdict + its own sentence on the page")

    # r1873: four axes, one sentence. The block's job is to keep the reader from believing
    # the next axis is the one that does it -- so each number must arrive with the face that
    # measured it, and an axis with no floor must never print a number at all.
    _ca_face = {"status": "ok", "artifact": "results/etf_book_closed_axes.json",
                "verdict": "NO_AXIS_REACHES_THE_FLOOR", "target_pp": 5.0,
                "n_readable": 3, "n_priced": 2,
                "sentence": "座数 6.87pp；去相关 6.98pp；倾斜 7.95pp",
                "evidence_cutoff": "2026-11-19", "generated": "2026-11-20T09:18:00+0800",
                "axes": [{"axis": "seats", "label": "座数", "readable": True, "base_pp": 8.74,
                          "best_pp": 6.87, "move_pp": 1.87, "annual_cost_pp": 2.76,
                          "cost_label": "年化让掉", "artifact": "results/etf_book_seat_mde.json",
                          "cutoff": "2026-11-13"},
                         {"axis": "roster", "label": "历史宽度", "readable": True,
                          "base_pp": None, "best_pp": None, "move_pp": None,
                          "annual_cost_pp": None,
                          "artifact": "results/etf_book_era_roster.json",
                          "cutoff": "2026-11-19"},
                         {"axis": "corr", "label": "去相关", "readable": False,
                          "artifact": "results/etf_book_corr_select.json", "cutoff": None}]}
    _ca_md = "\n".join(closed_axes_block(_ca_face))
    chk("L338a closed axes: every axis carries its own face and cutoff beside its number",
        "6.87pp" in _ca_md and "results/etf_book_seat_mde.json" in _ca_md
        and "2026-11-13" in _ca_md and "NO_AXIS_REACHES_THE_FLOOR" in _ca_md,
        "number + artifact + cutoff + verdict word")
    chk("L338b closed axes: an axis with no single floor prints 无单一地板, never a 0",
        "无单一地板" in _ca_md and "0.00pp" not in _ca_md,
        "no invented floor for the roster axis")
    _ca_miss_md = "\n".join(closed_axes_block({}))
    chk("L338c closed axes: a missing face says cannot-read and never reads as closed",
        "读不到" in _ca_md and "读不到" in _ca_miss_md and "轴都关掉了" in _ca_miss_md
        and "6.87pp" not in _ca_miss_md,
        "cannot-read sentence, missing face names itself, no numbers")

    # r1327: the gate's rule read on this book -- a verdict comparison, and a missing
    # comparison must read as missing, never as agreement.
    _wf_same = dict(_wf_face, gate_vs_ticket=dict(_wf_face["gate_vs_ticket"],
                    same_rule_on_this_book={"status": "SAME_VERDICT",
                                            "sentence": "闸的 1.0087% → 不过线，本册的 1.0649% → 不过线 —— 结论相同"}))
    _wf_same_md = "\n".join(width_fit_block(_wf_same))
    chk("L339 width fit: the verdict the gate would give THIS book is printed side by side, not implied",
        "SAME_VERDICT" in _wf_same_md and "1.0087" in _wf_same_md and "1.0649" in _wf_same_md,
        "same-verdict token + both readings on the page")
    _wf_nosr = "\n".join(width_fit_block(dict(_wf_face, gate_vs_ticket=dict(
        _wf_face["gate_vs_ticket"], same_rule_on_this_book={}))))
    chk("L340 width fit: a missing verdict comparison prints nothing rather than 'agrees'",
        "SAME_VERDICT" not in _wf_nosr and "同一条规矩换读本书" not in _wf_nosr,
        "absent comparison stays absent")

    print("\nSummary: %d/%d PASS%s" % (ok, total, "" if ok == total else " -- %d FAIL" % (total - ok)))
    return 0 if ok == total else 1


def check_ticket_days():
    """Does the ticket this page names carry the same two days the page prints? (r1541)

    Read from the PUBLISHED page artifact, not from a fresh build: the question is what a
    reader of the paper on disk walks into when he follows its link. rc0 AGREE,
    rc1 DIFFERENT_DAYS (a stale or newer ticket behind a page that says otherwise),
    rc2 UNREADABLE (no page artifact, or the named file cannot be opened) -- an unopened
    file is never agreement.
    """
    try:
        with open(os.path.join(ROOT, "docs", "live_book", "latest.json"), "r",
                  encoding="utf-8") as fh:
            ptr = json.load(fh) or {}
        rel = ptr.get("json") or ""
        if not rel:
            print("CHECK_UNREADABLE the page pointer names no json file")
            return 2
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
            doc = json.load(fh) or {}
    except (OSError, ValueError) as exc:
        print("CHECK_UNREADABLE no readable page artifact (%s)" % exc.__class__.__name__)
        return 2
    td = ticket_days_of(doc)
    print("page %s | priced %s | cut %s" % (doc.get("generated_for_date") or "?",
                                            doc.get("priced_bar") or "—",
                                            doc.get("evidence_cutoff") or "—"))
    print("ticket %s | priced %s | cut %s"
          % (td.get("file") or "—", td.get("priced_bar") or "—",
             td.get("evidence_cutoff") or "—"))
    print("verdict %s | %s" % (td.get("verdict"), td.get("detail") or ""))
    if td.get("verdict") == "AGREE":
        return 0
    if td.get("verdict") == "DIFFERENT_DAYS":
        return 1
    return 2


def check_card_days():
    """Does the card this page names carry the same two days the page prints? (r1542)

    Same question as check_ticket_days, asked of the third paper. Read from the PUBLISHED
    page artifact: what a reader of the paper on disk walks into when he follows its card
    link. rc0 AGREE, rc1 DIFFERENT_DAYS (a card priced or cut on another day), rc2
    UNREADABLE (no page artifact, or the named card carries no such day) -- an unopened
    file is never agreement.
    """
    try:
        with open(os.path.join(ROOT, "docs", "live_book", "latest.json"), "r",
                  encoding="utf-8") as fh:
            ptr = json.load(fh) or {}
        rel = ptr.get("json") or ""
        if not rel:
            print("CHECK_UNREADABLE the page pointer names no json file")
            return 2
        with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
            doc = json.load(fh) or {}
    except (OSError, ValueError) as exc:
        print("CHECK_UNREADABLE no readable page artifact (%s)" % exc.__class__.__name__)
        return 2
    cd = card_days_of(doc)
    days = cd.get("days") or {}
    print("page %s | priced %s | cut %s" % (doc.get("generated_for_date") or "?",
                                            doc.get("priced_bar") or "—",
                                            doc.get("evidence_cutoff") or "—"))
    print("card %s | priced %s (%s) | cut %s"
          % (cd.get("file") or "—", cd.get("priced_bar") or "—",
             days.get("priced_source") or "—", cd.get("evidence_cutoff") or "—"))
    print("card-internal %s | %s" % (days.get("verdict") or "—",
                                     days.get("detail") or ""))
    print("verdict %s | %s" % (cd.get("verdict"), cd.get("detail") or ""))
    if cd.get("verdict") == "AGREE":
        return 0
    if cd.get("verdict") == "DIFFERENT_DAYS":
        return 1
    return 2


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        raise SystemExit(run())
    if cmd == "rebuild":
        raise SystemExit(run(rebuild=True))
    if cmd == "selftest":
        raise SystemExit(selftest())
    if cmd == "check-ticket-days":
        raise SystemExit(check_ticket_days())
    if cmd == "check-card-days":
        raise SystemExit(check_card_days())
    print("usage: etf_book_ceo_page.py [run|rebuild|selftest|check-ticket-days|check-card-days]")
    raise SystemExit(2)