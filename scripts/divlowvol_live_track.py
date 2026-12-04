"""What did the published DIVLOWVOL list actually earn?  (dept: 研究+工程)

The sleeve's picks face (`scripts/divlowvol_live_picks.py`) publishes 20 names and
then stops: the file states a rule and a list, never a result.  The CEO page reads
its absence as `欠 1 次调仓` -- a bare count with no cause and no money in it.

This face closes the loop the only way a forward readout can be closed honestly:
take the list **as it was published** (mask video == the `as_of` bar inside the
picks file), enter on the **first bar strictly after** that date (you cannot trade
a close you only knew after it printed), and mark it to the last bar at or before
the panel cutoff.  No re-ranking, no re-judging, no look-ahead.

Three honesty faces ride in every artifact:

  * `qfq` panel -> the per-name return already carries dividends/splits
    (the sleeve is dividend-yield driven, so this matters: a raw-price return
    would systematically understate it).  Disclosed, not assumed.
  * a name with no bar on/after the entry date can't be bought -> it is carried as
    **cash (0 return)** and counted, never silently dropped and never weight-redistributed.
  * a name that stops printing before the cutoff is measured to **its own last bar**
    and counted; the face never invents a price for a suspended stock.

Benchmark = equal weight of **every symbol that has bars on both the entry and the
cutoff dates** in the same panel -- i.e. "what holding the whole market earned in
the same window", which is the only comparison that costs nothing to construct.

A second, closer ruler rides next to it: the **low-vol half** of the same panel,
screened by 60-bar daily-return volatility measured **at the list date** and held
over the same window.  Without it every point of "the sleeve beat the market" reads
as stock-picking skill, when part of it is simply the low-volatility style having a
good fortnight; the difference between the two rulers is what the yield sort itself
contributed.

A stale list is stated, not hidden: if the rule should have re-fired since the
published `as_of`, the face names it in `list_age` together with the reason the
new list is missing (the panel that builds it is not on this machine).

Exit codes: 0 ok / --check ok, 2 mechanism fault (picks or panel unreadable),
3 --check drift (published face no longer matches the panel).
"""

from __future__ import annotations

import argparse
import contextlib
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PICKS = os.path.join(ROOT, "results", "divlowvol_live", "latest.json")
PER = os.path.join(ROOT, "data", "astock_daily", "per")
OUT_JSON = os.path.join(ROOT, "results", "divlowvol_live", "track_latest.json")
OUT_MD = os.path.join(ROOT, "docs", "divlowvol_live")

# A name whose first bar is more than this many sessions after the entry bar is
# treated as unbuyable rather than as a late entry (a month is longer than any
# honest fill window for a monthly sleeve).
MAX_ENTRY_LAG_SESSIONS = 10

# The style ruler: how much of the sleeve's excess is just "low volatility did
# well"?  Volatility is measured on the list date only (bars at or before
# `as_of`), so the ruler cannot see a return the list could not have seen.
VOL_LOOKBACK = 60
VOL_MIN_OBS = 20

# The investable ruler (r2390): the company's own DIV_LOWVOL_P1 sleeve is two
# dividend ETFs {512890, 510880} that a reader can buy on a phone.  Beating an
# *uninvestable* ruler (5,213 equal-weighted stocks, or the low-vol half of them)
# is not the same as beating what the reader could have owned instead.  The pair's
# price face carries no distributions, so this ruler understates its own return --
# the excess over it is an upper bound, and the page has to say so.
DAILY_DIR = os.path.join(ROOT, "data", "daily")
# (file stem, split date): 512890 split 1:2 on 2021-10-25 and the corpus is
# unadjusted (DIV_LOWVOL_P1 section 2.3 froze that event), so earlier bars halve.
PAIR_LEGS = (("sh512890", "2021-10-25"), ("sh510880", None))

# A bar the collector is still filling is not a bar somebody could have traded,
# and it is not evidence that a name was unbuyable (r2390: 19 of 20 names read as
# unbuyable while the panel's last bar existed for one symbol).  The collector's
# own settled dict cannot answer this -- `settled_no_new` only lists symbols that
# settled with NO new bar -- so the face measures the bar's fill itself.
PARTIAL_BAR_RATIO = 0.5

COST_SOURCE = ("knowledge.cost_spec.x1_side_rate / x1_sell_side_rate, fee schedule routed "
               "per symbol by knowledge.rules.fee_schedule_for(code) (stock: +0.1bp transfer "
               "both sides, +5bp stamp tax sell-side only)")


def _cost_rates_bp(code):
    """(buy_bp, sell_bp) for ONE symbol, derived from the canonical fee table.

    Imported, never copied: `knowledge/cost_spec.py` is the single source every
    costed face reads (D-20260930-05), and it derives from the one fee table in
    `knowledge/rules.py`.  A stock pays no stamp tax to buy and 5bp to sell, so a
    rotation is not symmetric -- charging `2 * turnover * one_rate` would be wrong
    by exactly the stamp-tax half.
    """
    try:
        from knowledge import cost_spec
        from knowledge.rules import fee_schedule_for
    except ImportError:  # `python scripts/divlowvol_live_track.py` puts scripts/ on sys.path
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from knowledge import cost_spec
        from knowledge.rules import fee_schedule_for
    fee = fee_schedule_for(str(code))
    return cost_spec.x1_side_rate(fee) * 1e4, cost_spec.x1_sell_side_rate(fee) * 1e4


def cost_block(picks, holdings):
    """What the rebalance that produced THIS list cost, in percentage points.

    The forward readout prices the published list as published; it used to stop
    there and say "no cost applied".  A reader who follows the list does pay, and
    the amount is computable from the list itself: the picks face names which
    names left and which arrived, and a stock is sold with stamp tax and bought
    without it.

    Two scenarios, and the name of the one used always travels with the number:

      * ``ROTATION``    -- the picks file names its own turnover, so the cost is
        the sleeves's steady state: sell the departed names, buy the arrivals.
      * ``FRESH_ENTRY`` -- the file does not say (older generations), so price the
        whole book as bought at the entry bar.  That is the upper bound, and it is
        named rather than silently billed as zero.
    """
    codes = [str(h.get("code")) for h in holdings]
    n = len(codes)
    if not n:
        return {"scenario": "NOT_MEASURABLE", "drag_bp": None, "drag_pct": None,
                "source": COST_SOURCE,
                "why": "the list has no holdings to trade"}
    rates = {c: _cost_rates_bp(c) for c in codes}
    fresh_bp = sum(rates[c][0] for c in codes) / n
    tv = picks.get("turnover") or {}
    added = [str(c) for c in (tv.get("added") or [])]
    removed = [str(c) for c in (tv.get("removed") or [])]
    n_held = int(tv.get("n_held") or n)
    block = {
        "source": COST_SOURCE,
        "basis": ("sleeve only -- the two rulers are left gross and the page says so, "
                  "so the net excess is the conservative reading"),
        "fresh_entry_bp": round(fresh_bp, 4),
        "n_holdings": n,
    }
    if added or removed:
        w_buy = len(added) / float(n_held)
        w_sell = len(removed) / float(n_held)
        buy_bp = (sum(_cost_rates_bp(c)[0] for c in added) / len(added)) if added else 0.0
        sell_bp = (sum(_cost_rates_bp(c)[1] for c in removed) / len(removed)) if removed else 0.0
        drag_bp = w_buy * buy_bp + w_sell * sell_bp
        block.update({
            "scenario": "ROTATION",
            "n_bought": len(added), "n_sold": len(removed), "n_held": n_held,
            "bought_weight": round(w_buy, 6), "sold_weight": round(w_sell, 6),
            "per_side_buy_bp": round(buy_bp, 4), "per_side_sell_bp": round(sell_bp, 4),
        })
    else:
        drag_bp = fresh_bp
        block.update({
            "scenario": "FRESH_ENTRY",
            "n_bought": n, "n_sold": 0, "n_held": n,
            "bought_weight": 1.0, "sold_weight": 0.0,
            "per_side_buy_bp": round(fresh_bp, 4), "per_side_sell_bp": None,
            "why": ("this list does not name its own turnover (older picks generation), "
                    "so the whole book is priced as bought at the entry bar -- the upper "
                    "bound, not a silent zero"),
        })
    block["drag_bp"] = round(drag_bp, 4)
    block["drag_pct"] = round(drag_bp / 100.0, 6)
    return block


def _daily_vol(bars, as_of, dates, lookback=VOL_LOOKBACK, min_obs=VOL_MIN_OBS):
    """Daily return std over the bars at or before `as_of`.  None = not measurable."""
    window = [d for d in dates if d <= as_of][-(lookback + 1):]
    closes = [bars[d] for d in window if d in bars]
    if len(closes) < min_obs + 1:
        return None
    rets = []
    for a, b in zip(closes, closes[1:]):
        if a and a > 0:
            rets.append(b / a - 1.0)
    if len(rets) < min_obs:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return var ** 0.5


def lowvol_half_bench(panel, as_of, entry, cutoff, dates,
                      lookback=VOL_LOOKBACK, min_obs=VOL_MIN_OBS):
    """Equal weight of the low-vol half of the panel, held over the same window.

    The all-market ruler answers "did holding anything make money"; this one
    answers "did holding *this style* make money", which is the closest ruler the
    sleeve can be held to.  Membership is decided at the list date (no look-ahead)
    and priced on the same entry/cutoff bars as the sleeve.
    """
    vols = {}
    for code, bars in panel.items():
        v = _daily_vol(bars, as_of, dates, lookback, min_obs)
        if v is not None:
            vols[code] = v
    if not vols:
        return {"n": 0, "ret_pct": None, "vol_median": None, "n_screened": 0,
                "why": "no symbol had %d bars at or before the list date" % (min_obs + 1)}
    ordered = sorted(vols.values())
    mid = len(ordered) // 2
    median = (ordered[mid] if len(ordered) % 2
              else (ordered[mid - 1] + ordered[mid]) / 2.0)
    rets = []
    for code, v in vols.items():
        if v > median:
            continue
        bars = panel[code]
        p0, p1 = bars.get(entry), bars.get(cutoff)
        if p0 and p1 and p0 > 0:
            rets.append(p1 / p0 - 1.0)
    return {"n": len(rets),
            "ret_pct": (round(sum(rets) / len(rets) * 100.0, 4) if rets else None),
            "vol_median": round(median, 8),
            "vol_lookback": lookback,
            "n_screened": len(vols),
            "why": (None if rets else
                    "the low-vol half has no symbol priced on both bars")}


def _leg_window(bars, entry, cutoff, dates, max_lag=MAX_ENTRY_LAG_SESSIONS):
    """(entry_date, exit_date, ret) for one leg, on the sleeve's own date axis.

    Both legs are priced over the same window the sleeve was priced over, and the
    same fill window applies, so the comparison is a window comparison and not a
    "pick the friendliest bar" exercise.
    """
    i0 = next((i for i, d in enumerate(dates) if d >= entry), None)
    if i0 is None:
        return None, None, None
    e = None
    for i in range(i0, min(i0 + max_lag + 1, len(dates))):
        if dates[i] in bars:
            e = dates[i]
            break
    if e is None:
        return None, None, None
    x = None
    for d in reversed(dates):
        if d <= cutoff and d in bars:
            x = d
            break
    if x is None or x < e:
        return None, None, None
    p0, p1 = bars[e], bars[x]
    if not p0 or p0 <= 0:
        return None, None, None
    return e, x, p1 / p0 - 1.0


def etf_pair_bench(entry, cutoff, dates, daily_dir=None, legs=None):
    """Equal weight of the dividend pair the company itself pre-registered.

    The all-market and low-vol-half rulers are both impossible to own (thousands
    of names), so a sleeve can beat them while still losing to the two ETFs on the
    reader's phone.  This is that ruler.  Both legs must be priced on the same
    window; a half-priced pair is reported unmeasurable, never as a one-legged
    return dressed up as a pair.
    """
    daily_dir = daily_dir or DAILY_DIR
    legs = PAIR_LEGS if legs is None else legs
    priced, why = [], []
    for stem, split_from in legs:
        bars = _read_bars(os.path.join(daily_dir, stem + ".csv"))
        if not bars:
            why.append("%s: data/daily has no readable daily file" % stem)
            continue
        adjusted = False
        if split_from and any(d < split_from for d in bars):
            bars = {d: (p * 0.5 if d < split_from else p) for d, p in bars.items()}
            adjusted = True
        e, x, r = _leg_window(bars, entry, cutoff, dates)
        if r is None:
            why.append("%s: cannot be entered or exited inside the window" % stem)
            continue
        priced.append({"leg": stem, "entry": e, "exit": x,
                       "ret_pct": round(r * 100.0, 4),
                       "split_adjusted": adjusted})
    sessions = len([d for d in dates if entry <= d <= cutoff])
    out = {"what": ("dividend pair 50/50 equal weight (512890+510880, the instrument pair "
                    "frozen by DIV_LOWVOL_P1), same entry/mark window"),
           "n_legs": len(priced), "legs": priced, "sessions": sessions,
           "ret_pct": None, "why": None}
    if len(priced) != len(legs):
        out["why"] = "; ".join(why) or "neither leg is priced on both window ends"
        return out
    out["ret_pct"] = round(sum(l["ret_pct"] for l in priced) / float(len(priced)), 4)
    return out


def _bar_coverage(panel, date, prev_date=None):
    """(symbols with a bar on `date`, symbols with a bar on `prev_date`)."""
    n = sum(1 for bars in panel.values() if date in bars)
    m = sum(1 for bars in panel.values() if prev_date in bars) if prev_date else n
    return n, m


def _read_bars(path):
    """date -> (close) for one symbol file, in file order (already ascending)."""
    bars = {}
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            head = fh.readline().strip().split(",")
            try:
                i_date = head.index("date")
                i_close = head.index("close")
            except ValueError:
                return bars
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                parts = line.split(",")
                try:
                    bars[parts[i_date]] = float(parts[i_close])
                except (IndexError, ValueError):
                    continue
    except OSError:
        return {}
    return bars


def load_panel(per_dir=PER):
    panel = {}
    for path in glob.glob(os.path.join(per_dir, "*.csv")):
        code = os.path.basename(path)[:-4]
        bars = _read_bars(path)
        if bars:
            panel[code] = bars
    return panel


def window_dates(panel):
    all_dates = set()
    for bars in panel.values():
        all_dates.update(bars)
    return sorted(all_dates)


def entry_bar_after(as_of, dates):
    for d in dates:
        if d > as_of:
            return d
    return None


def measure_name(bars, entry, cutoff, dates):
    """Return (entry_date, exit_date, ret) with the three honesty faces applied."""
    if not bars:
        return None, None, None
    # first bar on/after the entry bar
    idx = None
    for i, d in enumerate(dates):
        if d >= entry:
            idx = i
            break
    if idx is None:
        return None, None, None
    entry_date = dates[idx]
    lag = idx - dates.index(entry) if entry in dates else 0
    if lag > MAX_ENTRY_LAG_SESSIONS:
        return None, None, None  # unbuyable: no bar inside the fill window
    if entry_date not in bars:
        return None, None, None
    p0 = bars[entry_date]
    exit_date, p1 = entry_date, None
    for d in dates:
        if d < entry_date or d > cutoff:
            continue
        if d in bars:
            exit_date, p1 = d, bars[d]
    if p1 is None or p0 == 0:
        return None, None, None
    return entry_date, exit_date, p1 / p0 - 1.0


def _awaiting_face(picks, as_of, cutoff, dates, filling=False, coverage=None):
    """The list is published, the sensor bar has not printed yet.  No numbers.

    Two causes share this shape: the clock has not started at all (AWAITING_FIRST_BAR),
    and the clock has started but the collector is still filling the day
    (PANEL_STILL_FILLING).  Both print no return, because a half-collected bar is not
    a price somebody could have traded -- and publishing one makes every per-name
    field move under the reader's feet (r2390: check went rc3 every few minutes).

    Every measurement field is None or 0 and the status says why, so a reader
    cannot read a missing return as a flat one.  The rule's firing date travels
    with the list (`entry_date`) because that is when the sleeve should have
    rotated -- printing it is what tells the reader how late the list is.
    """
    holdings = picks.get("picks") or picks.get("holdings") or []
    return {
        "face": "DIVLOWVOL-LIVE-TRACK",
        "status": ("PANEL_STILL_FILLING" if filling else "AWAITING_FIRST_BAR"),
        "sleeve": picks.get("rule"),
        "list_as_of": as_of,
        "entry_bar": None,
        "cutoff": cutoff,
        "window_sessions": 0,
        "n_picks": len(holdings),
        "n_measured": 0,
        "n_unbuyable": 0,
        "unbuyable": [],
        "panel_bar_coverage": coverage,
        "provisional_window": bool(filling),
        "n_measured_to_earlier_bar": 0,
        "measured_to_earlier_bar": [],
        "weights_sum": round(sum(float(h.get("weight") or 0.0) for h in holdings), 6),
        "portfolio_ret_pct": None,
        "benchmark": {
            "what": "equal weight of every symbol with a bar on both entry_bar and cutoff",
            "n": 0,
            "ret_pct": None,
        },
        "excess_pp": None,
        "style_benchmark": {
            "what": ("equal weight of the low-vol half measured at the list date, "
                     "held over the same window"),
            "n": 0,
            "ret_pct": None,
            "vol_median": None,
            "n_screened": 0,
            "why": "no window has opened yet, so no style return exists",
        },
        "style_excess_pp": None,
        "etf_pair_benchmark": {
            "what": ("dividend pair 50/50 equal weight (512890+510880, the instrument pair "
                     "frozen by DIV_LOWVOL_P1)"),
            "n_legs": 0,
            "legs": [],
            "ret_pct": None,
            "sessions": 0,
            "why": "no window has opened yet, so no pair return exists",
        },
        "etf_pair_excess_pp": None,
        "etf_pair_excess_net_pp": None,
        "cost": cost_block(picks, holdings),
        "portfolio_ret_net_pct": None,
        "excess_net_pp": None,
        "style_excess_net_pp": None,
        "best": None,
        "worst": None,
        "list_age": {
            "next_rule_entry": picks.get("entry_date"),
            "rebalance_due": False,
            "awaiting_first_bar": True,
            "why_no_new_list": (
                ("%s 这一天的面板还在长（这根 bar 只有 %s 只股票有价、前一根 %s 只），"
                 "半成品不算读数" % (cutoff, (coverage or {}).get("n_symbols"),
                                     (coverage or {}).get("n_symbols_prev")))
                if filling else
                ("这一份就是新一代名单（规则发射月 %s），面板最后一根 bar 就是它的 as_of，"
                 "名单之后还没有可成交的 bar" % (picks.get("entry_date") or as_of))),
            "why_no_new_list_id": (
                ("the %s bar is still being collected (%s of %s symbols), so no reading "
                 "exists yet" % (cutoff, (coverage or {}).get("n_symbols"),
                                 (coverage or {}).get("n_symbols_prev")))
                if filling else
                ("this IS the current generation (rule fired %s); the panel ends on its own "
                 "as_of bar, so the first tradeable bar has not printed yet"
                 % (picks.get("entry_date") or as_of))),
        },
        "caliber": {
            "panel": "data/astock_daily/per (sina qfq -- dividends embedded in the return)",
            "entry": "first bar strictly after list_as_of (no same-bar entry)",
            "exit": "last bar at or before cutoff, per name",
            "unbuyable": "no bar inside the fill window -> carried as cash 0%, counted",
            "cost": ("照实收在袖面上（两条尺子保持毛口径）：买入 %.3fbp / 卖出 %.3fbp 每边，"
                     "印花税只收卖出侧；费率单源 = knowledge.cost_spec（按代码路由费率表）"
                     % (_cost_rates_bp("600000")[0], _cost_rates_bp("600000")[1])),
        },
        "rows": [{"code": str(h.get("code")), "weight": float(h.get("weight") or 0.0),
                  "entry": None, "exit": None, "ret_pct": None, "unbuyable": False}
                 for h in holdings],
    }


def published_picks_dates(picks_dir=None):
    """Every `PICKS-YYYY-MM-DD.json` on disk, oldest first.

    Read from the directory rather than from `latest.json`: after a rotation the
    newest file is the *new* list, and this face has to be able to say which
    generation it is looking at (r2385 family -- a cause printed on a page must
    be re-derived from the inputs that can move, never carried as prose).
    """
    picks_dir = picks_dir or os.path.dirname(PICKS)
    out = []
    for path in glob.glob(os.path.join(picks_dir, "PICKS-*.json")):
        stem = os.path.basename(path)[len("PICKS-"):-len(".json")]
        if len(stem) == 10 and stem[4] == "-" and stem[7] == "-":
            out.append(stem)
    return sorted(out)


def list_gap_note(as_of, next_due, panel_last, newer=None):
    """Why this page tracks the generation it tracks -- computed, not asserted.

    The old wording said "the panel is a bm-b lane product and this machine does
    not have it". That was true the day it was written and became false the day
    the local panel reached the list date, but the sentence kept printing. Each
    branch below is a fact about files on disk today.
    """
    if newer:
        return ("换仓日 %s 之后已发布新一代名单（as_of %s）；本页只追 %s 那一代，"
                "新一代开跑后由它自己的页面接管" % (next_due or as_of, newer, as_of),
                "a newer list (as_of %s) has been published; this page keeps the %s "
                "generation" % (newer, as_of))
    if next_due:
        return ("换仓日 %s 已过，而 results/divlowvol_live/PICKS-%s.json 不在盘上——"
                "本机面板覆盖到 %s，缺的是那一次名单生成（scripts/divlowvol_live_picks.py run），"
                "不是面板" % (next_due, next_due, panel_last),
                "the rule should have re-fired on %s and results/divlowvol_live/PICKS-%s.json "
                "is not on disk; the local panel reaches %s, so what is missing is the picks "
                "run, not the panel" % (next_due, next_due, panel_last))
    return ("还没有到下一个换仓日（本页截止 %s）" % panel_last,
            "no month-start has passed since publication (cutoff %s)" % panel_last)


def build(picks_path=PICKS, per_dir=PER, cutoff=None, progress_path=None):
    with io.open(picks_path, encoding="utf-8") as fh:
        picks = json.load(fh)
    panel = load_panel(per_dir)
    if not panel:
        raise RuntimeError("PANEL_MISSING: %s has no readable symbol csv" % per_dir)
    dates = window_dates(panel)
    if cutoff is None:
        cutoff = dates[-1]

    as_of = picks.get("as_of")

    # Is the cutoff bar still being filled?  Decided before a single name is priced:
    # a half-collected day yields a page whose every per-name field moves while the
    # collector writes, which is a reading nobody can hold in their hand.
    prev_date = dates[-2] if len(dates) > 1 else None
    cov_n, cov_prev = _bar_coverage(panel, cutoff, prev_date)
    coverage = {"bar": cutoff, "n_symbols": cov_n,
                "prev_bar": prev_date, "n_symbols_prev": cov_prev}
    if bool(prev_date) and cov_n < PARTIAL_BAR_RATIO * cov_prev:
        return _awaiting_face(picks, as_of, cutoff, dates, filling=True,
                              coverage=coverage), dates

    entry = entry_bar_after(as_of, dates)
    if entry is None:
        # A list published on the panel's own last bar has no next bar yet.  That is
        # the normal state for a day or two after a rotation (r2323: the locally
        # rebuilt panel finally produced the 2026-11-02 list on 2026-11-30), not a
        # mechanism fault -- the honest face is "the forward clock has not started",
        # and inventing a same-bar entry would book money no reader could have had.
        return _awaiting_face(picks, as_of, cutoff, dates), dates

    holdings = picks.get("picks") or picks.get("holdings") or []
    rows, missing, partial = [], [], []
    w_total = 0.0
    for h in holdings:
        code = str(h.get("code"))
        w = float(h.get("weight") or 0.0)
        w_total += w
        e, x, r = measure_name(panel.get(code, {}), entry, cutoff, dates)
        if e is None:
            missing.append(code)
            rows.append({"code": code, "weight": w, "entry": None, "exit": None,
                         "ret_pct": None, "unbuyable": True})
            continue
        if x < cutoff:
            partial.append({"code": code, "last_bar": x})
        rows.append({"code": code, "weight": w, "entry": e, "exit": x,
                     "ret_pct": round(r * 100.0, 4), "unbuyable": False})

    # Book return: unbuyable names sit in cash (0%), weights kept as published so
    # the sleeve's own weights are what the money follows.
    port = 0.0
    for row in rows:
        if row["ret_pct"] is not None:
            port += row["weight"] * (row["ret_pct"] / 100.0)

    # Benchmark: every symbol with a bar on BOTH the entry bar and the cutoff.
    bench_rets = []
    for code, bars in panel.items():
        p0 = bars.get(entry)
        p1 = bars.get(cutoff)
        if p0 and p1 and p0 > 0:
            bench_rets.append(p1 / p0 - 1.0)
    bench = sum(bench_rets) / len(bench_rets) if bench_rets else None

    # Second ruler: the low-vol half of the same panel, decided on the list date and
    # held over the same window.  Splitting "the style earned this" from "the yield
    # sort earned this" is impossible against the all-market benchmark alone.
    style_bench = lowvol_half_bench(panel, as_of, entry, cutoff, dates)

    # Third ruler and the only investable one: the pair a reader can buy today.
    pair_bench = etf_pair_bench(entry, cutoff, dates)

    # The rule fires monthly on month-start; name the gap if a month-start has
    # passed since publication without a new list.
    month_starts = [d for i, d in enumerate(dates)
                    if d > as_of and (i > 0 and dates[i][:7] != dates[i - 1][:7])]
    next_due = month_starts[0] if month_starts else None

    scored = [r for r in rows if r["ret_pct"] is not None]
    best = max(scored, key=lambda r: r["ret_pct"]) if scored else None
    worst = min(scored, key=lambda r: r["ret_pct"]) if scored else None

    window_sessions = len([d for d in dates if entry <= d <= cutoff])
    newer = [d for d in published_picks_dates(os.path.dirname(picks_path)) if d > as_of]
    gap_zh, gap_en = list_gap_note(as_of, next_due, dates[-1],
                                   newer=(newer[-1] if newer else None))

    # Cost of the rotation that produced this list.  The forward readout used to
    # say "no cost applied"; the reader who follows the list does pay, and the
    # amount is computable from the list itself, so it is priced here instead of
    # left as prose.  The rulers stay gross and the page says which side was
    # charged -- charging all three legs would cancel out of the excess and hide
    # the sleeve's own bill.
    cost = cost_block(picks, holdings)
    port_net = port * 100.0 - cost["drag_pct"]



    out = {
        "face": "DIVLOWVOL-LIVE-TRACK",
        "status": "RESEARCH_READOUT_ZERO_JUDGED_CLAIMS",
        "sleeve": picks.get("rule"),
        "list_as_of": as_of,
        "entry_bar": entry,
        "cutoff": cutoff,
        "window_sessions": window_sessions,
        # Entry and mark bar are the same bar -> the number is buy-and-mark on one
        # close, not a holding period.  Flagged so a reader cannot read 0.00% as
        # "the list went nowhere" (it has not gone anywhere yet).
        "degenerate_interval": window_sessions <= 1,
        "n_picks": len(holdings),
        "n_measured": len(scored),
        "n_unbuyable": len(missing),
        "unbuyable": missing,
        "panel_bar_coverage": coverage,
        "provisional_window": False,
        "n_measured_to_earlier_bar": len(partial),
        "measured_to_earlier_bar": partial,
        "weights_sum": round(w_total, 6),
        "portfolio_ret_pct": round(port * 100.0, 4),
        "benchmark": {
            "what": "equal weight of every symbol with a bar on both entry_bar and cutoff",
            "n": len(bench_rets),
            "ret_pct": round(bench * 100.0, 4) if bench is not None else None,
        },
        "excess_pp": (round((port - bench) * 100.0, 4) if bench is not None else None),
        "style_benchmark": style_bench,
        "style_excess_pp": (round((port - style_bench["ret_pct"] / 100.0) * 100.0, 4)
                            if style_bench.get("ret_pct") is not None else None),
        "etf_pair_benchmark": pair_bench,
        "etf_pair_excess_pp": (round(port * 100.0 - pair_bench["ret_pct"], 4)
                               if pair_bench.get("ret_pct") is not None else None),
        "cost": cost,
        "portfolio_ret_net_pct": round(port_net, 4),
        "excess_net_pp": (round(port_net - bench * 100.0, 4) if bench is not None else None),
        "style_excess_net_pp": (round(port_net - style_bench["ret_pct"], 4)
                                if style_bench.get("ret_pct") is not None else None),
        "etf_pair_excess_net_pp": (round(port_net - pair_bench["ret_pct"], 4)
                                   if pair_bench.get("ret_pct") is not None else None),
        "best": ({"code": best["code"], "ret_pct": best["ret_pct"]} if best else None),
        "worst": ({"code": worst["code"], "ret_pct": worst["ret_pct"]} if worst else None),
        "list_age": {
            "next_rule_entry": next_due,
            "rebalance_due": bool(next_due),
            "panel_last_bar": dates[-1],
            "why_no_new_list": gap_zh,
            "why_no_new_list_id": gap_en,
        },
        "caliber": {
            "panel": "data/astock_daily/per (sina qfq -- dividends embedded in the return)",
            "entry": "first bar strictly after list_as_of (no same-bar entry)",
            "exit": "last bar at or before cutoff, per name",
            "unbuyable": "no bar inside the fill window -> carried as cash 0%, counted",
            "cost": ("charged on the sleeve only (the two rulers stay gross, so the net "
                     "excess is the conservative reading); per-side rates from "
                     "knowledge.cost_spec routed per symbol -- see the `cost` block"),
            "etf_pair": ("the only ruler the reader can actually buy: 512890+510880 equal "
                         "weight, the pair frozen by DIV_LOWVOL_P1. Its price face carries "
                         "no distributions, so its return is a lower bound and the excess "
                         "over it is an upper bound -- discount it accordingly"),
        },
        "rows": rows,
    }
    return out, dates


def render_md(face):
    if face.get("status") in ("AWAITING_FIRST_BAR", "PANEL_STILL_FILLING"):
        filling = face.get("status") == "PANEL_STILL_FILLING"
        cov = face.get("panel_bar_coverage") or {}
        lines = [
            ("# DIVLOWVOL 名单前向实绩 · %s 面板还在长（名单 as_of %s）"
             % (face["cutoff"], face["list_as_of"]))
            if filling else
            ("# DIVLOWVOL 名单前向实绩 · 尚未开跑（名单 as_of %s）" % face["list_as_of"]),
            "",
            ("> 机械读数（零判据零记账）· **%s 这一天的面板还在长**：%s/%s 只有价，"
             "等采集器写完再印读数" % (face["cutoff"], cov.get("n_symbols"),
                                       cov.get("n_symbols_prev")))
            if filling else
            ("> 机械读数（零判据零记账）· **前向时钟还没开始**：面板最后一根 bar 就是名单的 as_of，"
             "名单公布后还没有可成交的 bar"),
            "",
            "## 一句话",
            "",
            ("- 名单已公布 **%d 只**（等权 %.2f%%/只），但 **%s 这根 bar 只到 %s 只股票**、"
             "前一根有 %s 只：这一天还不是一个能下单的价格面，所以**本页不印任何收益**——"
             "不是 0%%，是这一天还没被采完。"
             % (face["n_picks"], (face["weights_sum"] / face["n_picks"] * 100.0) if face["n_picks"] else 0.0,
                face["cutoff"], cov.get("n_symbols"), cov.get("n_symbols_prev")))
            if filling else
            ("- 名单已公布 **%d 只**（等权 %.2f%%/只），规则发射月是 **%s**；"
             "按「名单公布后的第一根 bar」口径进场，这一天还没到，所以**这段没有收益可报**——"
             "不是 0%%，是还没开始。"
             % (face["n_picks"], (face["weights_sum"] / face["n_picks"] * 100.0) if face["n_picks"] else 0.0,
                face["list_age"]["next_rule_entry"] or "（未载）")),
            "",
            "## 名单（%d 只）" % len(face["rows"]),
            "",
            "| 代码 | 权重 |",
            "|---|---|",
        ]
        for row in sorted(face["rows"], key=lambda r: r["code"]):
            lines.append("| %s | %.1f%% |" % (row["code"], row["weight"] * 100))
        lines += [
            "",
            ("## 为什么这一页没有数字" if filling else "## 为什么是「还没开始」而不是「0%」"),
            "",
            ("- **%s 这根 bar 只到了 %s 只股票**（前一根 %s 只）：采集器还在写，"
             "这一天的缺价说的是采集进度，不是这些名字当天无法成交。"
             % (face["cutoff"], cov.get("n_symbols"), cov.get("n_symbols_prev")))
            if filling else
            ("- 名单 as_of **%s**、面板最后 bar **%s**：两者同一天，说明名单是在面板尾部生成的，"
             "它之后没有任何 bar 可以定价。" % (face["list_as_of"], face["cutoff"])),
            "- 进场口径是「名单公布后的第一根 bar」（不能拿自己公布当天的收盘价进场），"
            "下一根 bar 一落地，本页自动变成实绩读数。",
            "- 第三条尺子**能直接买到的对**（512890+510880 等权）同样没有可比窗口，所以这一页不印它。",
            "",
            "## 口径（读数字前先读这段）",
            "",
        ]
        for key, val in face["caliber"].items():
            lines.append("- `%s`：%s" % (key, val))
        lines += [
            "",
            "出处：`results/divlowvol_live/track_latest.json`（本页由 `scripts/divlowvol_live_track.py run` 生成）。",
            "",
        ]
        return "\n".join(lines)
    band = face["benchmark"]["ret_pct"]
    degenerate = bool(face.get("degenerate_interval"))
    style = face.get("style_benchmark") or {}
    style_ret = style.get("ret_pct")
    if degenerate:
        style_line = ("- 低波半区那条尺子同样只在同一根 bar 上买与标，此刻也没有间隔可报。")
    elif style_ret is not None:
        style_line = (
            "- 同一窗口里**低波半区等权**（名单日按 %s 日收益波动率取中位数以下一半，"
            "%s 只可筛 / %s 只可定价）是 **%+.2f%%** → 相对**风格**超额 **%+.2fpp**。"
            "全市场那条回答「持有任何东西赚没赚」，这一条回答「低波这个风格赚没赚」，"
            "两者之差才是股息率排序自己的贡献。"
            % (style.get("vol_lookback"), style.get("n_screened"), style.get("n"),
               style_ret, face.get("style_excess_pp") or 0.0))
    else:
        style_line = ("- **低波半区尺子这次不可测**：%s（不拿全市场尺子冒充风格尺子）。"
                      % (style.get("why") or "no reason recorded"))
    if (not degenerate) and style_ret is not None and (face.get("window_sessions") or 0) < 10:
        style_line += ("　窗口只有 %d 根 bar：这两个数只说明「这段哪一类跌得少」，"
                       "不是选股能力的判决。" % face["window_sessions"])
    # Third ruler: the pair the reader could actually buy instead.  Beating two
    # uninvestable rulers is not the same as beating two ETFs on a phone.
    pair = face.get("etf_pair_benchmark") or {}
    pair_ret = pair.get("ret_pct")
    if degenerate:
        pair_line = ("- **能直接买到的对**（512890+510880 等权）同样只在同一根 bar 上买与标，"
                     "此刻没有间隔可报。")
    elif pair_ret is not None:
        pair_line = (
            "- 同一窗口里**能直接买到的对**（512890+510880 等权，公司自己 P1 冻结的器械对）是 "
            "**%+.2f%%** → 相对它的超额 **%+.2fpp**（毛）/ **%+.2fpp**（扣成本）。"
            "这个对的价面不含分红，所以它的收益是下界、这条超额是**上界**——要打折读。"
            % (pair_ret, face.get("etf_pair_excess_pp") or 0.0,
               face.get("etf_pair_excess_net_pp") or 0.0))
    else:
        pair_line = ("- **能直接买到的对这次不可测**：%s（不拿半条腿冒充一对）。"
                     % (pair.get("why") or "no reason recorded"))
    # Cost line: the sleeve's own bill, named with the legs it was charged on.  The
    # old caliber said "no cost applied" -- true of the readout, false of the reader
    # who follows the list.
    cost = face.get("cost") or {}
    if cost.get("scenario") == "ROTATION":
        cost_line = (
            "- 这一代名单换掉 **%d 只 / %d 只**（卖出 %.0f%%、买入 %.0f%%）：单边买 "
            "**%.2fbp**、卖 **%.2fbp**（含 5bp 印花税，只收卖出侧）→ 这次换仓的成本是 "
            "**%.2fbp = %.2fpp**；扣完成本这段是 **%+.2f%%**，对全市场 **%+.2fpp**、"
            "对低波半区 **%+.2fpp**（三条尺子都没扣成本，所以这些超额是保守读数）。"
            % (cost.get("n_sold") or 0, cost.get("n_held") or face["n_picks"],
               (cost.get("sold_weight") or 0.0) * 100, (cost.get("bought_weight") or 0.0) * 100,
               cost.get("per_side_buy_bp") or 0.0, cost.get("per_side_sell_bp") or 0.0,
               cost.get("drag_bp") or 0.0, cost.get("drag_pct") or 0.0,
               face.get("portfolio_ret_net_pct") or 0.0,
               face.get("excess_net_pp") or 0.0, face.get("style_excess_net_pp") or 0.0))
    elif cost.get("scenario") == "FRESH_ENTRY" and not degenerate:
        cost_line = (
            "- 成本：这份名单没有记录自己的换手，所以按**从现金进场**定价（整本 100%% 买入，"
            "**%.2fbp**）——这是上界，不是零成本；扣完 **%+.2f%%**，对全市场 **%+.2fpp**。"
            % (cost.get("fresh_entry_bp") or 0.0, face.get("portfolio_ret_net_pct") or 0.0,
               face.get("excess_net_pp") or 0.0))
    else:
        cost_line = "- 成本：这一行还没有持有间隔，换仓成本落在这里没有收益可以对冲，故不印数。"
    headline = (
        "- 名单里的 **%d 只**都在**同一根 bar（%s）**上买与标：还没有持有间隔可报——"
        "这不是「走平 0%%」，是「还没走」。全市场等权那条腿同理，超额此刻无意义。"
        % (face["n_measured"], face["entry_bar"])
        if degenerate else
        "- 名单里的 **%d 只**（按发布权重等权）这段赚 **%+.2f%%**；同一窗口里**全市场等权**（%s 只都有价的那批）"
        "是 **%+.2f%%** → 超额 **%+.2fpp**。"
        % (face["n_measured"], face["portfolio_ret_pct"], face["benchmark"]["n"],
           band if band is not None else float("nan"), face["excess_pp"] or 0.0))
    lines = [
        "# DIVLOWVOL 名单前向实绩 · %s" % face["cutoff"],
        "",
        ("> 机械读数（零判据零记账）· 名单 as_of **%s** · 进场 **%s** · 标记同一根 bar"
         "（窗口只有 %d 根，没有持有间隔）"
         % (face["list_as_of"], face["entry_bar"], face["window_sessions"]))
        if degenerate else
        ("> 机械读数（零判据零记账）· 名单 as_of **%s** · 进场 **%s** · 出场 **%s**（%d 个交易日）"
         % (face["list_as_of"], face["entry_bar"], face["cutoff"], face["window_sessions"])),
        "",
        "\u26a0 **%s \u8fd9\u4e00\u5929\u9762\u677f\u8fd8\u5728\u957f**\uff1a\u8fd9\u6839 bar \u53ea\u6709 %d \u53ea\u80a1\u7968\u6709\u4ef7"
        "\uff08\u524d\u4e00\u6839 %d \u53ea\uff09\uff0c\u672c\u9875\u7684\u6570\u5b57\u662f\u534a\u6210\u54c1\u3001\u4e0d\u662f\u8bfb\u6570\u3002"
        % (face["cutoff"], (face.get("panel_bar_coverage") or {}).get("n_symbols"),
           (face.get("panel_bar_coverage") or {}).get("n_symbols_prev"))
        if face.get("provisional_window") else "",
        "",
        "## 一句话",
        "",
        headline,
        "",
        style_line,
        "",
        pair_line,
        "",
        cost_line,
        "",
        "## 逐只（%d 只）" % len(face["rows"]),
        "",
        "| 代码 | 权重 | 进场 | 出场 | 这段 |",
        "|---|---|---|---|---|",
    ]
    for row in sorted(face["rows"], key=lambda r: (r["ret_pct"] is None, -(r["ret_pct"] or 0))):
        if row["ret_pct"] is None:
            lines.append("| %s | %.1f%% | — | — | %s |"
                         % (row["code"], row["weight"] * 100,
                            "面板还没有这一天的 bar"
                            if face.get("provisional_window")
                            else "买不到（窗口内无价）"))
        else:
            lines.append("| %s | %.1f%% | %s | %s | %+.2f%% |"
                         % (row["code"], row["weight"] * 100, row["entry"], row["exit"], row["ret_pct"]))
    best, worst = face["best"], face["worst"]
    degenerate = bool(face.get("degenerate_interval"))
    lines += [
        "",
        ("- 这一行**没有持有间隔可报**：进场那根 bar 就是标记 bar（%s），所有名字都在同一根 bar 上"
         "买与标，名次无意义" % face["entry_bar"]) if degenerate else
        ("- 最好 **%s %+.2f%%** ｜ 最差 **%s %+.2f%%**"
         % (best["code"], best["ret_pct"], worst["code"], worst["ret_pct"])
         if best and worst else ""),
        "",
        "## 名单为什么是 %s 的" % face["list_as_of"],
        "",
        "- 规则按月首换仓；%s。" % face["list_age"]["why_no_new_list"],
        "- 这一页追的是**已发布名单的持有期收益**，不是策略当期的信号。",
        "",
        "## 口径（读数字前先读这段）",
        "",
    ]
    for key, val in face["caliber"].items():
        lines.append("- `%s`：%s" % (key, val))
    lines += [
        "",
        "- 未定稿面：名单里 **%d 只**的最后一根 bar 早于 cutoff（停牌/退市），按它自己的最后价计，没编价。"
        % face["n_measured_to_earlier_bar"],
        "",
        "出处：`results/divlowvol_live/track_latest.json`（本页由 `scripts/divlowvol_live_track.py run` 生成；"
        "`check` 子命令会把页上的数与面板逐位重推对账）。",
        "",
    ]
    return "\n".join(l for l in lines if l is not None)


# r2450: the "why no new list" sentence quotes the symbol count of the bar it is
# still filling, so it moves every time the collector writes another symbol -- while
# the decision it explains (rebalance_due / awaiting_first_bar / panel_last_bar) does
# not.  Keeping it inside the byte-identical core made every check of a FILLING face
# read rc3 "drift" for a panel that was merely growing (r1861 family: "the face is
# moving" is not "the face is wrong").  The prose is compared by name below.
_LIST_AGE_PROSE = ("why_no_new_list", "why_no_new_list_id")


def _payload(face):
    """The part of the face that cannot move while the collector writes.

    The benchmark is an equal weight over *every* symbol that has bars on both the
    entry bar and the cutoff.  That membership grows while the A-share collector is
    still filling symbols, so it is compared separately (named, never silently
    accepted) instead of being part of the byte-identical core.  Same for the
    progress sentence in `list_age`: only its settled keys belong in the core.
    """
    drop = {"benchmark", "excess_pp", "style_benchmark", "style_excess_pp",
            "excess_net_pp", "style_excess_net_pp",
            "etf_pair_benchmark", "etf_pair_excess_pp", "etf_pair_excess_net_pp",
            "panel_bar_coverage"}
    core = {k: v for k, v in face.items() if k not in drop}
    age = core.get("list_age")
    if isinstance(age, dict):
        core["list_age"] = {k: v for k, v in age.items() if k not in _LIST_AGE_PROSE}
    return json.dumps(core, ensure_ascii=False, sort_keys=True)


def write_outputs(face, out_json=OUT_JSON, out_md_dir=OUT_MD):
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        fh.write("")
    os.makedirs(out_md_dir, exist_ok=True)
    if face.get("status") == "PANEL_STILL_FILLING":
        md_path = os.path.join(out_md_dir, "FILLING-%s.md" % face["cutoff"])
    elif face.get("status") == "AWAITING_FIRST_BAR":
        # never overwrite the dated page of a list that DID run (r2323: TRACK-<cutoff>.md
        # for the previous generation still names the same cutoff bar)
        md_path = os.path.join(out_md_dir, "AWAITING-%s.md" % face["list_as_of"])
    else:
        md_path = os.path.join(out_md_dir, "TRACK-%s.md" % face["cutoff"])
        # track_latest.json belongs to whichever list is current, so a rotation
        # overwrites the outgoing generation's numbers.  Keep every measured
        # readout on disk under the bar it was marked on: the money a list earned
        # is the one thing a forward lane must not be able to lose by rotating.
        arch_dir = os.path.join(os.path.dirname(out_json), "tracks")
        os.makedirs(arch_dir, exist_ok=True)
        arch = os.path.join(arch_dir, "TRACK-%s.json" % face["cutoff"])
        with io.open(arch, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(face, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
            fh.write("")
    with io.open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(face) + "\n")
    return out_json, md_path


def cmd_check(face):
    """Re-derive from the panel and compare to the published face (drift = rc3)."""
    try:
        with io.open(OUT_JSON, encoding="utf-8") as fh:
            published = json.load(fh)
    except OSError:
        print("CHECK_FAIL published face missing: %s" % OUT_JSON)
        return 3
    if _payload(published) != _payload(face):
        for key in sorted(set(published) | set(face)):
            if key in ("benchmark", "excess_pp"):
                continue
            if json.dumps(published.get(key), ensure_ascii=False, sort_keys=True) != \
               json.dumps(face.get(key), ensure_ascii=False, sort_keys=True):
                print("CHECK_DRIFT key=%s published=%r derived=%r"
                      % (key, published.get(key), face.get(key)))
        return 3
    bench_note = ""
    pub_bench = published.get("benchmark") or {}
    if pub_bench.get("n") != face["benchmark"]["n"]:
        # the collector was still writing symbols between run and check: name the
        # movement rather than judging it green (which would read as "clean") or
        # red (which would train the reader to ignore a real drift).
        bench_note = (" BENCH_PANEL_MOVED n %s->%s ret %s->%s"
                      % (pub_bench.get("n"), face["benchmark"]["n"],
                         pub_bench.get("ret_pct"), face["benchmark"]["ret_pct"]))
    pub_style = published.get("style_benchmark") or {}
    if pub_style.get("n_screened") != face["style_benchmark"].get("n_screened"):
        bench_note += (" STYLE_PANEL_MOVED screened %s->%s n %s->%s"
                       % (pub_style.get("n_screened"),
                          face["style_benchmark"].get("n_screened"),
                          pub_style.get("n"), face["style_benchmark"].get("n")))
    # the coverage count moves because the collector is writing the very bar it
    # counts: name the movement instead of judging it (r1861 "the face is moving"
    # is not "the face is wrong").
    pub_cov = published.get("panel_bar_coverage") or {}
    der_cov = face.get("panel_bar_coverage") or {}
    if pub_cov.get("n_symbols") != der_cov.get("n_symbols"):
        bench_note += (" COVERAGE_MOVED %s->%s of %s"
                       % (pub_cov.get("n_symbols"), der_cov.get("n_symbols"),
                          der_cov.get("n_symbols_prev")))
    # The progress sentence quotes that same growing count; name it once, never as
    # drift.  Its settled keys (rebalance_due / awaiting_first_bar / panel_last_bar)
    # stay in the byte-identical core, so a real state change above still returns 3.
    pub_age = published.get("list_age") or {}
    der_age = face.get("list_age") or {}
    moved = [k for k in _LIST_AGE_PROSE if pub_age.get(k) != der_age.get(k)]
    if moved and pub_age and der_age:
        bench_note += (" LIST_AGE_PROSE_MOVED %s (the sentence quotes the filling bar)"
                       % ",".join(moved))
    pub_pair = published.get("etf_pair_benchmark") or {}
    if face.get("status") != "AWAITING_FIRST_BAR" and \
            pub_pair.get("ret_pct") != face["etf_pair_benchmark"].get("ret_pct"):
        # a leg file can be extended between run and check; name the movement
        bench_note += (" ETF_PAIR_MOVED ret %s->%s"
                       % (pub_pair.get("ret_pct"),
                          face["etf_pair_benchmark"].get("ret_pct")))
    if face.get("status") in ("AWAITING_FIRST_BAR", "PANEL_STILL_FILLING"):
        # r2323: no numbers exist yet, so the settled sentence must not try to print one
        print("CHECK_OK %s awaiting first bar after as_of %s (cutoff %s, %d names)%s"
              % (face["face"], face["list_as_of"], face["cutoff"], face["n_picks"],
                 bench_note))
        return 0
    print("CHECK_OK %s window %s..%s n=%d ret=%+.2f%% net=%+.2f%% (cost %s %.2fbp) "
          "bench=%+.2f%%%s"
          % (face["face"], face["entry_bar"], face["cutoff"], face["n_measured"],
             face["portfolio_ret_pct"], face.get("portfolio_ret_net_pct") or 0.0,
             (face.get("cost") or {}).get("scenario"),
             (face.get("cost") or {}).get("drag_bp") or 0.0,
             face["benchmark"]["ret_pct"] or float("nan"),
             bench_note))
    return 0


def _selftest():
    """Hermetic fixtures: the three honesty faces + the window rules."""
    import tempfile
    import shutil

    tmp = tempfile.mkdtemp(prefix="dlvt_")
    per = os.path.join(tmp, "per")
    os.makedirs(per)
    dates = ["2026-10-01", "2026-10-02", "2026-10-19", "2026-10-20",
             "2026-10-21", "2026-11-02", "2026-11-18", "2026-11-19"]
    # A: 10% over the window; B: -20%; C: unbuyable (no bar after 10-19);
    # D: stops printing on 11-02 (measured to its own last bar)
    series = {"A": (100.0, 110.0), "B": (100.0, 80.0), "C": (50.0, 60.0), "D": (200.0, 220.0)}
    rows_by_code = {}
    for code, (p0, p1) in series.items():
        rows = []
        for i, d in enumerate(dates):
            if code == "C" and d > "2026-10-19":
                continue  # unbuyable: never prints after the list date
            if code == "D" and d > "2026-11-02":
                continue  # stops printing mid-window
            px = p0 + (p1 - p0) * (i / (len(dates) - 1))
            rows.append("%s,%.4f,%.4f,%.4f,%.4f,1,1,1,0.1" % (d, px, px, px, px))
        rows_by_code[code] = rows
    for code, rows in rows_by_code.items():
        with io.open(os.path.join(per, code + ".csv"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("date,open,high,low,close,volume,amount,outstanding_share,turnover\n")
            fh.write("\n".join(rows) + "\n")
    picks = {"as_of": "2026-10-19", "rule": "fixture rule",
             "picks": [{"code": "A", "weight": 0.25}, {"code": "B", "weight": 0.25},
                       {"code": "C", "weight": 0.25}, {"code": "D", "weight": 0.25}]}
    picks_path = os.path.join(tmp, "picks.json")
    with io.open(picks_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(picks))

    legs, failed = [], 0

    def leg(name, cond, detail=""):
        nonlocal failed
        leg.t += 1
        if cond:
            legs.append("%d/%d PASS %s" % (leg.t, leg.t, name))
        else:
            failed += 1
            legs.append("%d FAIL %s %s" % (leg.t, name, detail))
    leg.t = 0

    face, _dates = build(picks_path, per)
    rows = {r["code"]: r for r in face["rows"]}

    # expectations are derived from the fixture series, never hand-copied
    def px(code, i):
        p0, p1 = series[code]
        return p0 + (p1 - p0) * (i / (len(dates) - 1))
    exp_a = px("A", 7) / px("A", 3) - 1.0
    exp_b = px("B", 7) / px("B", 3) - 1.0
    exp_d = px("D", 5) / px("D", 3) - 1.0
    exp_port = 0.25 * exp_a + 0.25 * exp_b + 0.25 * exp_d
    exp_bench = (exp_a + exp_b) / 2.0

    leg("entry bar is the first bar STRICTLY after list_as_of",
        face["entry_bar"] == "2026-10-20", face["entry_bar"])
    leg("a name that never prints after the list date is unbuyable, not dropped",
        rows["C"]["ret_pct"] is None and rows["C"].get("unbuyable") is True and "C" in face["unbuyable"])
    leg("an unbuyable name is carried as cash: A/B/D weights only",
        abs(face["portfolio_ret_pct"] - exp_port * 100) < 5e-4,
        (face["portfolio_ret_pct"], exp_port * 100))
    leg("a name that stops printing is measured to its own last bar",
        rows["D"]["exit"] == "2026-11-02" and face["n_measured_to_earlier_bar"] == 1,
        (rows["D"]["exit"], face["n_measured_to_earlier_bar"]))
    leg("benchmark counts only symbols with bars on both entry and cutoff",
        face["benchmark"]["n"] == 2 and abs(face["benchmark"]["ret_pct"] - exp_bench * 100) < 5e-4,
        (face["benchmark"]["n"], face["benchmark"]["ret_pct"], exp_bench * 100))
    leg("excess is portfolio minus the same-window benchmark",
        abs(face["excess_pp"] - (face["portfolio_ret_pct"] - face["benchmark"]["ret_pct"])) < 5e-4,
        (face["excess_pp"], face["portfolio_ret_pct"], face["benchmark"]["ret_pct"]))
    leg("the next rule month-start is named when the list is stale",
        face["list_age"]["next_rule_entry"] == "2026-11-02" and face["list_age"]["rebalance_due"] is True,
        face["list_age"])
    leg("face carries no judged claims and no wall clock in its payload",
        face["status"] == "RESEARCH_READOUT_ZERO_JUDGED_CLAIMS" and "generated" not in _payload(face))
    # drift detection: change the published face and --check must reject it
    out_json = os.path.join(tmp, "track.json")
    md_dir = os.path.join(tmp, "docs")
    write_outputs(face, out_json, md_dir)
    global OUT_JSON
    keep = OUT_JSON
    try:
        OUT_JSON = out_json
        leg("--check passes on the face just written", cmd_check(face) == 0)
        with io.open(out_json, encoding="utf-8") as fh:
            published = json.load(fh)
        published["portfolio_ret_pct"] = round(published["portfolio_ret_pct"] + 0.01, 4)
        with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(published, ensure_ascii=False, indent=1, sort_keys=True))
        leg("--check reports drift when a number is edited (rc3)", cmd_check(face) == 3)
    finally:
        OUT_JSON = keep
    leg("md page states the caliber and the stale-list cause",
        "口径" in render_md(face) and "为什么是" in render_md(face))

    # --- style ruler: the low-vol half, decided at the list date ---
    # A second hermetic panel with 22 bars, so the screening defaults exercise at a
    # smaller lookback.  L* alternate 0.1%/0.2% a day, H* 5%/4% -- the median splits
    # them cleanly, which is what the leg has to see.
    lb_dates = ["2026-09-%02d" % d for d in range(1, 23)]

    def _series(amp):
        return {d: 100.0 * (1.0 + (amp if i % 2 == 0 else -amp))
                for i, d in enumerate(lb_dates)}

    lb_panel = {"L1": _series(0.001), "L2": _series(0.002),
                "H1": _series(0.05), "H2": _series(0.04)}
    lb_entry, lb_cut = lb_dates[10], lb_dates[20]
    sb = lowvol_half_bench(lb_panel, lb_dates[9], lb_entry, lb_cut, lb_dates,
                           lookback=8, min_obs=4)
    leg("the style ruler screens the low-vol half and prices only those names",
        sb["n_screened"] == 4 and sb["n"] == 2, sb)
    exp_style = ((lb_panel["L1"][lb_cut] / lb_panel["L1"][lb_entry] - 1.0)
                 + (lb_panel["L2"][lb_cut] / lb_panel["L2"][lb_entry] - 1.0)) / 2.0
    leg("the style ruler prices that half on the same entry/cutoff bars",
        sb["ret_pct"] is not None and abs(sb["ret_pct"] - exp_style * 100) < 5e-4,
        (sb["ret_pct"], exp_style * 100))
    lb_after = {k: dict(v) for k, v in lb_panel.items()}
    for code, series_c in lb_after.items():
        for i, d in enumerate(lb_dates):
            if i >= 10:
                series_c[d] = 1000.0 if (len(code) + i) % 2 else 1.0
    sb2 = lowvol_half_bench(lb_after, lb_dates[9], lb_entry, lb_cut, lb_dates,
                            lookback=8, min_obs=4)
    leg("the style ruler decides membership on the list date only (no look-ahead)",
        sb2["vol_median"] == sb["vol_median"] and sb2["n_screened"] == sb["n_screened"]
        and sb2["n"] == sb["n"], (sb["vol_median"], sb2["vol_median"]))
    leg("a face whose style ruler cannot be measured says so instead of borrowing the market ruler",
        "低波半区" in render_md(face)
        and ("不可测" in render_md(face) or face["style_benchmark"]["ret_pct"] is not None),
        face["style_benchmark"].get("why"))

    # r2323: a list published ON the panel's last bar has no next bar. That is the
    # normal state for a day after a rotation, so it must read AWAITING_FIRST_BAR
    # (rc0, no numbers) instead of a mechanism fault.
    await_picks = os.path.join(tmp, "picks_awaiting.json")
    with io.open(await_picks, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"as_of": "2026-11-19", "rule": "fixture rule",
                             "picks": [{"code": "A", "weight": 1.0}]}))
    af, _ad = build(await_picks, per)
    leg("a list on the panel's last bar reads AWAITING_FIRST_BAR, not a fault",
        af["status"] == "AWAITING_FIRST_BAR" and af["entry_bar"] is None
        and af["portfolio_ret_pct"] is None and af["n_picks"] == 1, af["status"])
    leg("the awaiting page says the clock has not started and prints no return",
        "还没开始" in render_md(af) and "%+" not in render_md(af), render_md(af)[:80])
    af_json = os.path.join(tmp, "await.json")
    af_md_dir = os.path.join(tmp, "docs_await")
    write_outputs(af, af_json, af_md_dir)
    leg("an awaiting page never overwrites the dated page of a list that ran",
        os.path.exists(os.path.join(af_md_dir, "AWAITING-2026-11-19.md"))
        and not os.path.exists(os.path.join(af_md_dir, "TRACK-2026-11-19.md")))
    _keep_out = OUT_JSON
    try:
        globals()["OUT_JSON"] = af_json
        leg("--check on an awaiting face settles green (no number to print)",
            cmd_check(af) == 0)
    finally:
        globals()["OUT_JSON"] = _keep_out

    # r2386 (2026-12-01 rotation): three things a forward lane must not get wrong.
    leg("a measured face keeps its own copy under the bar it was marked on",
        os.path.exists(os.path.join(tmp, "tracks", "TRACK-%s.json" % face["cutoff"])))
    note = face["list_age"]["why_no_new_list"]
    leg("the stale-list cause names the missing picks file instead of claiming the panel is absent",
        ("PICKS-2026-11-02.json" in note) and ("本机没有" not in note)
        and ("换仓日 2026-11-02 已过" in note), note)
    deg_picks = os.path.join(tmp, "picks_deg.json")
    with io.open(deg_picks, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"as_of": "2026-11-18", "rule": "fixture rule",
                             "picks": [{"code": "A", "weight": 1.0}]}))
    df, _dd = build(deg_picks, per, cutoff="2026-11-19")
    leg("entry bar == mark bar reads 'no holding interval', not a flat 0.00% with a ranking",
        df["degenerate_interval"] is True and df["window_sessions"] == 1
        and "还没有持有间隔可报" in render_md(df) and "最好" not in render_md(df),
        (df["entry_bar"], df["window_sessions"]))

    # --- cost layer (r2388): the reader who follows the list pays, so price it ---
    # The fixture picks carry no turnover -> the face must price a FRESH ENTRY and
    # say so, never bill zero.  Then the same list WITH turnover must charge the
    # sell leg its stamp tax.
    buy_bp, sell_bp = _cost_rates_bp("600351")
    leg("a stock pays stamp tax on the sell side and not on the buy side",
        abs((sell_bp - buy_bp) - 5.0) < 1e-6, (buy_bp, sell_bp))
    leg("a list that does not name its turnover is priced as a fresh entry and says so",
        face["cost"]["scenario"] == "FRESH_ENTRY"
        and abs(face["cost"]["drag_bp"] - face["cost"]["fresh_entry_bp"]) < 1e-9
        and face["cost"].get("why")
        and face["cost"]["drag_bp"] > 0, face["cost"])
    rot_picks = json.loads(json.dumps(picks))
    rot_picks["turnover"] = {"added": ["A", "B"], "removed": ["C", "D"], "n_held": 4,
                             "n_changed": 4, "one_way_turnover": 0.5}
    rot_path = os.path.join(tmp, "picks_rot.json")
    with io.open(rot_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rot_picks))
    rf, _rd = build(rot_path, per)
    exp_drag = 0.5 * _cost_rates_bp("A")[0] + 0.5 * _cost_rates_bp("C")[1]
    leg("a rotation charges both legs at their own rates, weighted by the names traded",
        rf["cost"]["scenario"] == "ROTATION" and abs(rf["cost"]["drag_bp"] - exp_drag) < 1e-6,
        (rf["cost"].get("drag_bp"), exp_drag))
    leg("net return is gross minus the cost block and the net excess keeps the gross ruler",
        abs(rf["portfolio_ret_net_pct"]
            - (rf["portfolio_ret_pct"] - rf["cost"]["drag_pct"])) < 5e-4
        and abs(rf["excess_net_pp"]
                - (rf["portfolio_ret_net_pct"] - rf["benchmark"]["ret_pct"])) < 5e-4,
        (rf["portfolio_ret_pct"], rf["portfolio_ret_net_pct"], rf["cost"]["drag_bp"]))
    leg("the page prints the sleeve's own bill, not 'no cost applied'",
        "成本" in render_md(rf) and "none applied" not in render_md(rf)
        and ("%.2fbp" % rf["cost"]["drag_bp"]) in render_md(rf), render_md(rf)[:120])
    leg("a dead-on waiting page prints the cost basis without any signed return",
        "印花税" in render_md(af) and "%+" not in render_md(af), render_md(af)[:80])

    # --- investable ruler (r2390): the pair the reader could actually own ---
    pd_dir = os.path.join(tmp, "daily")
    os.makedirs(pd_dir, exist_ok=True)
    pair_dates = ["2021-10-21", "2021-10-22", "2021-10-25", "2021-10-26"]
    hdr = "date,open,high,low,close,volume,amount\n"
    with io.open(os.path.join(pd_dir, "sh510880.csv"), "w", encoding="utf-8",
                 newline="\n") as fh:
        fh.write(hdr)
        for d, p in zip(pair_dates, (100.0, 101.0, 102.0, 103.0)):
            fh.write("%s,%.4f,%.4f,%.4f,%.4f,1,1\n" % (d, p, p, p, p))
    with io.open(os.path.join(pd_dir, "sh512890.csv"), "w", encoding="utf-8",
                 newline="\n") as fh:
        fh.write(hdr)
        for d, p in zip(pair_dates, (1.6390, 1.6300, 0.8010, 0.8000)):
            fh.write("%s,%.4f,%.4f,%.4f,%.4f,1,1\n" % (d, p, p, p, p))
    pb = etf_pair_bench(pair_dates[0], pair_dates[2], pair_dates, daily_dir=pd_dir)
    exp_l1 = (0.8010 / (1.6390 * 0.5) - 1.0) * 100.0
    exp_l2 = (102.0 / 100.0 - 1.0) * 100.0
    leg("the pair ruler halves the pre-split leg so a 1:2 split is not read as a -51% day",
        pb["n_legs"] == 2 and pb["legs"][0]["split_adjusted"] is True
        and abs(pb["legs"][0]["ret_pct"] - exp_l1) < 5e-3
        and abs(pb["ret_pct"] - (exp_l1 + exp_l2) / 2.0) < 5e-3, pb)
    pb_cut = etf_pair_bench(pair_dates[0], pair_dates[1], pair_dates, daily_dir=pd_dir)
    leg("the pair ruler prices to the cutoff bar, not to the newest bar on disk",
        abs(pb_cut["legs"][0]["ret_pct"] - ((1.6300 / 1.6390) - 1.0) * 100.0) < 5e-3
        and pb_cut["legs"][0]["exit"] == pair_dates[1], pb_cut["legs"])
    pb_none = etf_pair_bench(pair_dates[0], pair_dates[2], pair_dates,
                             daily_dir=os.path.join(tmp, "no_daily"))
    leg("an unreadable leg makes the pair unmeasurable with a reason, never a one-legged number",
        pb_none["ret_pct"] is None and pb_none["n_legs"] == 0 and bool(pb_none["why"]), pb_none)
    leg("the page names the buyable pair and says its excess is an upper bound",
        ("512890" in render_md(face))
        and ("\u4e0a\u754c" in render_md(face) or "\u4e0d\u53ef\u6d4b" in render_md(face)),
        face["etf_pair_benchmark"])
    leg("the awaiting page says the buyable pair has not started either",
        "\u80fd\u76f4\u63a5\u4e70\u5230\u7684\u5bf9" in render_md(af)
        and "%+" not in render_md(af), render_md(af)[:80])

    # --- half-filled panel (r2390) ---
    leg("bar coverage counts symbols, not bars",
        _bar_coverage({"A": {"d1": 1, "d2": 2}, "B": {"d1": 1}}, "d2", "d1") == (1, 2))
    per_half = os.path.join(tmp, "per_half")
    os.makedirs(per_half, exist_ok=True)
    for code in ("A", "B", "C", "D"):
        with io.open(os.path.join(per_half, code + ".csv"), "w", encoding="utf-8",
                     newline="\n") as fh:
            fh.write("date,open,high,low,close,volume,amount\n")
            for i, d in enumerate(dates):
                if code != "A" and i >= len(dates) - 1:
                    continue
                px = 10.0 + i
                fh.write("%s,%.4f,%.4f,%.4f,%.4f,1,1\n" % (d, px, px, px, px))
    pf, _pd = build(picks_path, per_half, cutoff=dates[-1])
    pg, _pgd = build(picks_path, per_half, cutoff=dates[-4])
    leg("a last bar that only one symbol has prints no reading at all",
        pf["status"] == "PANEL_STILL_FILLING" and pf["portfolio_ret_pct"] is None
        and pf["etf_pair_benchmark"]["ret_pct"] is None, (pf["status"], pf["portfolio_ret_pct"]))
    leg("a complete bar is measured normally (the guard does not eat good days)",
        pg["status"] == "RESEARCH_READOUT_ZERO_JUDGED_CLAIMS"
        and pg["portfolio_ret_pct"] is not None, pg["status"])
    leg("a half-filled page says the panel is growing and prints no signed number",
        "\u9762\u677f\u8fd8\u5728\u957f" in render_md(pf)
        and "%+" not in render_md(pf) and "\u4e70\u4e0d\u5230" not in render_md(pf),
        render_md(pf)[:120])
    fdir = os.path.join(tmp, "docs_filling")
    write_outputs(pf, os.path.join(tmp, "filling.json"), fdir)
    leg("the filling page has its own filename so it cannot overwrite a measured page",
        os.path.exists(os.path.join(fdir, "FILLING-%s.md" % pf["cutoff"]))
        and not os.path.exists(os.path.join(fdir, "TRACK-%s.md" % pf["cutoff"])), pf["status"])

    # --- r2450: a growing filling bar is movement, not drift ---
    # Every write of another symbol re-renders the progress sentence.  If that
    # sentence stayed in the byte-identical core, a check run while the collector
    # was still writing returned rc3 "drift" forever (the leg was resident red).
    prose_json = os.path.join(tmp, "filling_prose.json")
    prose_pub = json.loads(json.dumps(pf))
    prose_pub["list_age"]["why_no_new_list"] = "（采集器又写了 481 只股票之后的旧句）"
    prose_pub["list_age"]["why_no_new_list_id"] = "the bar moved by 481 symbols"
    with io.open(prose_json, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(prose_pub, ensure_ascii=False))
    keep_out = OUT_JSON
    text = io.StringIO()
    try:
        globals()["OUT_JSON"] = prose_json
        with contextlib.redirect_stdout(text):
            prose_rc = cmd_check(pf)
    finally:
        globals()["OUT_JSON"] = keep_out
    leg("a filling bar that grew between run and check reads 0 and names the movement",
        prose_rc == 0 and "LIST_AGE_PROSE_MOVED" in text.getvalue(),
        (prose_rc, text.getvalue()[:120]))

    # ...but the settled keys of the same block still return 3, so the guard is
    # not simply switched off.
    core_json = os.path.join(tmp, "filling_core.json")
    core_pub = json.loads(json.dumps(pf))
    core_pub["list_age"]["panel_last_bar"] = "1999-01-01"
    with io.open(core_json, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(core_pub, ensure_ascii=False))
    text2 = io.StringIO()
    try:
        globals()["OUT_JSON"] = core_json
        with contextlib.redirect_stdout(text2):
            core_rc = cmd_check(pf)
    finally:
        globals()["OUT_JSON"] = keep_out
    leg("a settled list_age key that moved still reads 3 (the guard is not switched off)",
        core_rc == 3 and "LIST_AGE_PROSE_MOVED" not in text2.getvalue(),
        (core_rc, text2.getvalue()[:120]))

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join(legs))
    print("selftest %d/%d %s" % (leg.t - failed, leg.t, "PASS" if not failed else "FAIL"))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--picks", default=PICKS)
    ap.add_argument("--per", default=PER)
    ap.add_argument("--cutoff", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return _selftest()
    try:
        face, _ = build(a.picks, a.per, a.cutoff)
    except (OSError, RuntimeError, ValueError) as exc:
        print("MECHANISM_FAULT %s" % exc)
        return 2
    if a.cmd == "check":
        return cmd_check(face)
    write_outputs(face)
    print(json.dumps({k: face[k] for k in
                      ("face", "list_as_of", "entry_bar", "cutoff", "window_sessions",
                       "n_measured", "n_unbuyable", "portfolio_ret_pct", "benchmark", "excess_pp")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
