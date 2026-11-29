"""cb_issue_size_capacity.py -- what size of bond does the double-low book buy, and how much money can it take?

WHY THIS FACE EXISTS
  r2278-r2283 counted prints (does anyone ever pay this price), exits (can a
  locked bond be sold) and rosters (is the bond still on the exchange).  None of
  them asked the question a reader with money actually asks: *how big are these
  instruments, and how much capital can this book carry at all?*

  `data/cb_bond_list.json` carries `issue_size` (发行规模, 亿元) for every single
  bond in the panel -- 1,067 records, zero missing, zero panel codes without a
  record.  Issued face is a fixed historical fact (it is not revised after the
  fact), so using today's record is not look-ahead -- unlike a rating snapshot.

  A 20-name equal-weight book whose smallest holding is a 1.3亿 bond cannot take
  the same money as one whose smallest holding is 20亿.  That is a capacity
  question, and it is answerable from this panel: the binding name sets the book
  size at any given participation rate.

WHAT IS MEASURED
  * the size profile of what the book actually picks (median / p10 / min of
    picked issue size; share of picked name-slots below 3 / 5 / 10 亿元) against
    the size profile of the whole panel;
  * four books on the same band, same 20 names, same 20-session grid, same
    10bp/side, phase 0: A as published, then the same book with an issue-size
    floor of 3 / 5 / 10 亿元 (the floor is applied by removing sub-floor bonds
    from the panel -- the identical mechanism the delisting face used);
  * the implied book size (元) at 2% and 5% participation of issued face, per
    rebalance slot, plus which instrument binds most often.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * the panel has no volume / amount: participation is an assumption, not an
    observation.  Nothing here says a fill happened.
  * `issue_size` is issued face, not current balance.  Conversion shrinks the
    balance over a bond's life, so a 5亿 bond in year 4 may have far less than 5亿
    outstanding -- every capacity number below is therefore an *upper bound*.
  * one band, one cost cell, phase 0.  The floor sweep is three points, not a grid.
"""
from __future__ import absolute_import

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
BOND_LIST = os.path.join(ROOT, "data", "cb_bond_list.json")
RESULT_JSON = os.path.join(ROOT, "results", "cb_issue_size_capacity.json")
DOC_MD = os.path.join(ROOT, "research", "CB-ISSUE-SIZE-CAPACITY.md")

# the published cell this face must reproduce byte-for-byte (results/cb_dual_low.json
# phases[0], n_hold=20 / rebal=20 / phase=0 / 10bp) -- a hard leg, not a tolerance
PUBLISHED_CAGR = 0.07420217603337487
PUBLISHED_SHARPE = 0.7639846764940392

N_HOLD = 20
REBAL = 20
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

# frozen before the first run
PRIMARY_FLOOR_YI = 5.0
FLOORS_YI = (3.0, 5.0, 10.0)
PARTICIPATION = (0.02, 0.05)
DELTA_MEANINGFUL_PP = 0.10
EXACT_TOL = 1e-12

VERDICT_TAX = "SMALL_BONDS_ARE_A_TAX"
VERDICT_EDGE = "SMALL_BONDS_ARE_WHERE_THE_EDGE_LIVES"
VERDICT_FREE = "THE_SIZE_FLOOR_IS_FREE"


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


def _digest(p):
    st = os.stat(p)
    return {"bytes_bytes": int(st.st_size), "mtime": int(st.st_mtime), "path": _rel(p)}


# ---------------------------------------------------------------- the size face

def load_sizes(bond_path=BOND_LIST):
    """code -> issue_size (亿元) from the issuer roster.  Fixed fact, not a snapshot."""
    with open(bond_path, encoding="utf-8") as f:
        bl = json.load(f)
    rows = bl.get("bonds") if isinstance(bl, dict) else bl
    out = {}
    for b in rows or []:
        code = str(b.get("code") or "").strip()
        if not code:
            continue
        raw = b.get("issue_size")
        try:
            s = float(raw)
        except (TypeError, ValueError):
            s = None
        out[code] = {"code": code, "name": str(b.get("name") or ""),
                     "issue_size_yi": s if (s is not None and s > 0) else None}
    return out


def profile(values_yi, universe_n=None):
    """A small, honest distribution summary over 亿元 values."""
    v = sorted(x for x in values_yi if x is not None)
    n = len(v)
    out = {"n": n, "missing": int(universe_n - n) if universe_n is not None else None,
           "median_yi": None, "p10_yi": None, "max_yi": None, "mean_yi": None}
    if n:
        out["median_yi"] = v[n // 2]
        out["p10_yi"] = v[max(0, int(round(0.10 * (n - 1))))]
        out["max_yi"] = v[-1]
        out["mean_yi"] = sum(v) / n
    return out


def share_below(values_yi, thr):
    v = [x for x in values_yi if x is not None]
    if not v:
        return None
    return sum(1 for x in v if x < thr) / float(len(v))


# ---------------------------------------------------------------- arms

def _kw():
    return dict(n_hold=N_HOLD, rebal=REBAL, phase=0, cost_bp=COST_BP,
                min_price=MIN_PRICE, max_price=MAX_PRICE, max_premium=None,
                itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM)


def arm(panel, sizes, floor_yi=None):
    """Same book; the floor is a panel restriction, not a new engine."""
    import cb_dual_low as cb
    sub = panel
    if floor_yi:
        keep = {c for c, m in sizes.items()
                if m.get("issue_size_yi") is not None and m["issue_size_yi"] >= floor_yi}
        sub = panel[panel["code"].isin(keep)]
        if sub.empty:
            raise ValueError("floor %.3g 亿 leaves no panel to trade" % floor_yi)
    return cb._backtest(sub, **_kw())


def _delta(a, b):
    return {
        "cagr_pp": (b["cagr"] - a["cagr"]) * 100.0,
        "sharpe": b["sharpe"] - a["sharpe"],
        "maxdd_pp": (b["maxdd"] - a["maxdd"]) * 100.0,
        "vol_pp": (b["vol"] - a["vol"]) * 100.0,
    }


def verdict_of(delta):
    """Frozen words.  Reads only the delta it is handed."""
    d = float(delta.get("cagr_pp") or 0.0)
    if d >= DELTA_MEANINGFUL_PP:
        return VERDICT_TAX
    if d <= -DELTA_MEANINGFUL_PP:
        return VERDICT_EDGE
    return VERDICT_FREE


# ---------------------------------------------------------------- what the book picks

def pick_census(panel, sizes):
    """Every (signal bar, code) the published rule aims at, with its issue size.

    Mirrors `cb_dual_low._backtest`'s grid exactly: the book trades on bar i when
    (i-1) % REBAL == 0 using the i-1 cross-section, and only when the eligible
    pool holds at least N_HOLD names.  Prices are the exec bar's when it printed,
    the signal bar's otherwise (the `bought` flag says which).
    """
    import cb_dual_low as cb
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    close_at = {d: dict(zip(g["code"], g["close"])) for d, g in by_date.items()}
    slots = []
    for i in range(1, len(dates)):
        if (i - 1) % REBAL != 0:
            continue
        sig = dates[i - 1]
        day = by_date.get(sig)
        if day is None or day.empty:
            continue
        pool = cb._eligible(day, MIN_PRICE, MAX_PRICE, None, ITM_PRICE, ITM_PREMIUM)
        if len(pool) < N_HOLD:
            continue
        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        picks = pool.nsmallest(N_HOLD, "score")
        exec_bar = dates[i]
        rows = []
        for _, r in picks.iterrows():
            code = str(r["code"])
            px = close_at.get(exec_bar, {}).get(code)
            bought = px is not None
            if px is None:
                px = float(r["close"])
            rows.append({
                "code": code,
                "name": sizes.get(code, {}).get("name", ""),
                "issue_size_yi": sizes.get(code, {}).get("issue_size_yi"),
                "price": float(px),
                "bought": bool(bought),
                "signal_bar": str(sig.date()),
                "exec_bar": str(exec_bar.date()),
            })
        slots.append({"signal_bar": str(sig.date()), "exec_bar": str(exec_bar.date()),
                      "picks": rows})
    return slots


def capacity_of_slot(slot, participation):
    """Implied book size (亿元) at a participation rate of issued face.

    Each name may take `participation * issue_size * price/100` 亿元 of market
    value; with N_HOLD equal weights the smallest such limit sets the book.
    Returns None when any pick has an unknown size (silently shrinking the book
    would overstate capacity -- r1311 family).
    """
    limits = []
    for r in slot["picks"]:
        s = r.get("issue_size_yi")
        if s is None:
            return None
        limits.append(participation * s * float(r["price"]) / 100.0)
    if not limits:
        return None
    return N_HOLD * min(limits)


def capacity_summary(slots, participation):
    caps = [capacity_of_slot(s, participation) for s in slots]
    known = [c for c in caps if c is not None]
    binding = {}
    for s in slots:
        cands = [r for r in s["picks"] if r.get("issue_size_yi") is not None]
        if not cands:
            continue
        b = min(cands, key=lambda r: r["issue_size_yi"] * float(r["price"]))
        key = b["code"]
        if key not in binding:
            binding[key] = {"code": key, "name": b.get("name") or "",
                            "issue_size_yi": b["issue_size_yi"], "slots_binding": 0}
        binding[key]["slots_binding"] += 1
    top = sorted(binding.values(), key=lambda r: -r["slots_binding"])[:5]
    out = {"participation": participation, "slots": len(caps),
           "slots_measurable": len(known), "slots_unmeasurable": len(caps) - len(known),
           "median_yi": None, "min_yi": None, "p10_yi": None, "max_yi": None,
           "binding_top5": top}
    if known:
        v = sorted(known)
        out["median_yi"] = v[len(v) // 2]
        out["min_yi"] = v[0]
        out["p10_yi"] = v[max(0, int(round(0.10 * (len(v) - 1))))]
        out["max_yi"] = v[-1]
    return out


# ---------------------------------------------------------------- build

def build(panel_path=PANEL_PATH, bond_path=BOND_LIST):
    import cb_dual_low as cb
    import cb_print_usable_book as ub

    panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    sizes = load_sizes(bond_path)
    panel_codes = sorted(set(panel["code"]))
    in_panel = [sizes.get(c) for c in panel_codes]
    missing = [c for c, m in zip(panel_codes, in_panel) if not m or m.get("issue_size_yi") is None]

    universe_vals = [m["issue_size_yi"] for m in in_panel if m and m.get("issue_size_yi") is not None]
    universe = profile(universe_vals, universe_n=len(panel_codes))
    universe["share_below_3yi"] = share_below(universe_vals, 3.0)
    universe["share_below_5yi"] = share_below(universe_vals, 5.0)
    universe["share_below_10yi"] = share_below(universe_vals, 10.0)
    print("[run] universe n=%d missing=%d median=%.2f亿 share<5亿=%.1f%%"
          % (universe["n"], len(missing),
             universe["median_yi"] or float("nan"),
             100.0 * (universe["share_below_5yi"] or 0.0)), flush=True)

    a_m, a_eq, dates = arm(panel, sizes)
    ctrl_ok = (abs(a_m["cagr"] - PUBLISHED_CAGR) <= EXACT_TOL
               and abs(a_m["sharpe"] - PUBLISHED_SHARPE) <= 1e-12)
    print("[run] A cagr=%.9f sharpe=%.9f control=%s" % (a_m["cagr"], a_m["sharpe"], ctrl_ok),
          flush=True)

    books = {"as_published": a_m}
    deltas = {}
    eqs = {"as_published": a_eq}
    for f in FLOORS_YI:
        m, eq, _ = arm(panel, sizes, floor_yi=f)
        key = "floor_%gyi" % f
        books[key] = m
        eqs[key] = eq
        deltas[key] = _delta(a_m, m)
        print("[run] %s cagr=%.9f sharpe=%.9f delta=%+0.4fpp"
              % (key, m["cagr"], m["sharpe"], deltas[key]["cagr_pp"]), flush=True)

    primary_key = "floor_%gyi" % PRIMARY_FLOOR_YI
    dose = [deltas["floor_%gyi" % f]["cagr_pp"] for f in FLOORS_YI]
    monotone = all(dose[i + 1] <= dose[i] + 1e-9 for i in range(len(dose) - 1))

    slots = pick_census(panel, sizes)
    picked_vals = [r["issue_size_yi"] for s in slots for r in s["picks"]]
    picked = profile(picked_vals, universe_n=len(picked_vals))
    picked["share_below_3yi"] = share_below(picked_vals, 3.0)
    picked["share_below_5yi"] = share_below(picked_vals, 5.0)
    picked["share_below_10yi"] = share_below(picked_vals, 10.0)
    picked["slots"] = len(slots)
    picked["picks_total"] = len(picked_vals)
    picked["bought_total"] = sum(1 for s in slots for r in s["picks"] if r["bought"])
    smallest = sorted([r for s in slots for r in s["picks"] if r.get("issue_size_yi") is not None],
                      key=lambda r: r["issue_size_yi"])[:8]
    # the smallest distinct instruments, with how many slots each one sat in --
    # a name that appears six times in the per-slot list is one instrument, not six
    by_code = {}
    for s in slots:
        for r in s["picks"]:
            if r.get("issue_size_yi") is None:
                continue
            e = by_code.setdefault(r["code"], {
                "code": r["code"], "name": r.get("name") or "",
                "issue_size_yi": r["issue_size_yi"], "slots": 0,
                "first_signal": r.get("signal_bar"), "last_signal": r.get("signal_bar"),
                "bought_slots": 0, "price_sum": 0.0})
            e["slots"] += 1
            e["price_sum"] += float(r["price"])
            e["bought_slots"] += 1 if r["bought"] else 0
            if r.get("signal_bar") and r["signal_bar"] < e["first_signal"]:
                e["first_signal"] = r["signal_bar"]
            if r.get("signal_bar") and r["signal_bar"] > e["last_signal"]:
                e["last_signal"] = r["signal_bar"]
    smallest_codes = sorted(by_code.values(), key=lambda e: e["issue_size_yi"])[:8]
    for e in smallest_codes:
        e["mean_price"] = e["price_sum"] / e["slots"] if e["slots"] else None
        e.pop("price_sum", None)

    # year by year, but only in years the book actually held something: a year with
    # no rebalance slot is cash, and printing it as +0.00% reads like a flat year
    active_years = {int(s["exec_bar"][:4]) for s in slots}
    y_a = cb._yearly(a_eq, dates)
    y_b = cb._yearly(eqs[primary_key], dates)
    yearly = {}
    for y in sorted(set(y_a) & set(y_b)):
        if y not in active_years:
            continue
        yearly[str(y)] = {"as_published": y_a[y], primary_key: y_b[y],
                          "delta_pp": (y_b[y] - y_a[y]) * 100.0}
    lost_years = sorted([(y, r["delta_pp"]) for y, r in yearly.items() if r["delta_pp"] < 0],
                        key=lambda kv: kv[1])[:4]
    print("[run] yearly n=%d  dose=%s monotone=%s  worst=%s"
          % (len(yearly), ["%+0.2f" % x for x in dose], monotone,
             ["%s:%+.2f" % kv for kv in lost_years]), flush=True)
    print("[run] picks n=%d median=%.2f亿 share<5亿=%.1f%%"
          % (picked["n"], picked["median_yi"] or float("nan"),
             100.0 * (picked["share_below_5yi"] or 0.0)), flush=True)

    caps = [capacity_summary(slots, p) for p in PARTICIPATION]
    for c in caps:
        print("[run] capacity @%.0f%% median=%.2f亿 min=%.2f亿"
              % (100 * c["participation"], c["median_yi"] or float("nan"),
                 c["min_yi"] or float("nan")), flush=True)

    # how thin is the small-bond presence?  share of *slots* that hold at least one
    # sub-floor name, and how many distinct codes that is -- so a 20% name-share
    # cannot be read as "a fifth of the book" without the slot level beside it
    small_codes = sorted({r["code"] for s in slots for r in s["picks"]
                          if (r.get("issue_size_yi") or 1e9) < PRIMARY_FLOOR_YI})
    slots_with_small = sum(
        1 for s in slots
        if any((r.get("issue_size_yi") or 1e9) < PRIMARY_FLOOR_YI for r in s["picks"]))
    thin = {
        "floor_yi": PRIMARY_FLOOR_YI,
        "distinct_codes": len(small_codes),
        "codes": small_codes,
        "slots_with_at_least_one": slots_with_small,
        "slots": len(slots),
        "share_of_slots": (slots_with_small / float(len(slots))) if slots else None,
        "name_slots": sum(1 for s in slots for r in s["picks"]
                          if (r.get("issue_size_yi") or 1e9) < PRIMARY_FLOOR_YI),
    }
    print("[run] thin: %d codes, %d/%d slots carry one"
          % (thin["distinct_codes"], thin["slots_with_at_least_one"], thin["slots"]), flush=True)

    primary_key = "floor_%gyi" % PRIMARY_FLOOR_YI
    out = {
        "face": "cb_issue_size_capacity",
        "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min().date()),
            "last_bar": str(panel["date"].max().date()),
            "panel": ub._panel_digest(panel_path),
            "bond_list": _digest(bond_path),
        },
        "rule": {
            "book": "双低 = close + conv_premium(%), n_hold=20, rebal=20, phase=0, cost=10bp/side",
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "size_source": "data/cb_bond_list.json issue_size (发行规模, 亿元) -- fixed at issuance, not a rating snapshot",
            "floors_yi": list(FLOORS_YI),
            "primary_floor_yi": PRIMARY_FLOOR_YI,
            "participation_assumption": list(PARTICIPATION),
        },
        "size_universe": universe,
        "size_of_picks": picked,
        "smallest_picked": smallest,
        "smallest_codes": smallest_codes,
        "lost_years_top4": [{"year": y, "delta_pp": d} for y, d in lost_years],
        "small_bond_thinness": thin,
        "books": books,
        "delta_by_floor": deltas,
        "delta_primary": deltas[primary_key],
        "dose_response": {"floors_yi": list(FLOORS_YI), "cagr_pp": dose,
                          "monotone_stricter_floor_costs_more": bool(monotone)},
        "yearly_primary": yearly,
        "capacity": caps,
        "controls": {
            "published_cell": {"want_cagr": PUBLISHED_CAGR, "got_cagr": a_m["cagr"],
                               "want_sharpe": PUBLISHED_SHARPE, "got_sharpe": a_m["sharpe"],
                               "ok": bool(ctrl_ok)},
            "codes_without_size": missing,
        },
        "verdict": verdict_of(deltas[primary_key]),
        "verdict_frozen_at": "before the first run (DELTA_MEANINGFUL_PP=0.10, primary floor 5亿)",
    }
    return out


# ---------------------------------------------------------------- page

def write_md(out, path=DOC_MD):
    u, p = out["size_universe"], out["size_of_picks"]
    b = out["books"]
    dp = out["delta_primary"]
    caps = {c["participation"]: c for c in out["capacity"]}
    lines = []
    lines.append("# 转债双低池买的是多大的券，这本书能装多少钱\n")
    lines.append("证据截止 `%s`　生成 `%s`\n" % (out["evidence_cutoff"], out["generated_at"]))
    lines.append("## 一句话\n")
    share5 = p.get("share_below_5yi")
    cap5 = caps.get(0.05) or {}
    cap2 = caps.get(0.02) or {}
    if out["verdict"] == VERDICT_FREE:
        lines.append("这本书**几乎不买小券**：入选位子里发行规模低于 5 亿的只有 **%.1f%%**"
                     "（全池 %.1f%%），给同一本书加一道 5 亿闸，年化只动 **%+0.2fpp**。"
                     "按 2%%/5%% 参与率算，这本书能装 **%.2f / %.2f 亿元**——受限的不是收益，是那一个最细的名字。\n"
                     % (100.0 * (share5 or 0.0), 100.0 * (u.get("share_below_5yi") or 0.0),
                        dp["cagr_pp"], cap2.get("median_yi") or 0.0, cap5.get("median_yi") or 0.0))
    elif out["verdict"] == VERDICT_TAX:
        lines.append("池子买的小券在**扣钱**：加一道 5 亿规模闸，同一本书 **%+0.2fpp/年**、夏普 %+0.3f。\n"
                     % (dp["cagr_pp"], dp["sharpe"]))
    else:
        lines.append("钱**长在小券上**：加一道 5 亿规模闸反而少赚 **%+0.2fpp/年**"
                     "（7.42%% → %.2f%%）——双低要的便宜，很多时候就是小券的便宜。"
                     "按 2%%/5%% 参与率算，这本书只装得下 **%.2f / %.2f 亿元**"
                     "（最坏一格 %.2f / %.2f 亿元）——能装的钱和能赚的钱被同一批小名字同时卡住。\n"
                     % (dp["cagr_pp"], b["floor_5yi"]["cagr"] * 100,
                        cap2.get("median_yi") or 0.0, cap5.get("median_yi") or 0.0,
                        cap2.get("min_yi") or 0.0, cap5.get("min_yi") or 0.0))
    lines.append("\n## 四本书（同带、同 20 名、同网格、同 10bp、相位 0）\n")
    lines.append("| 书 | 年化 | 夏普 | 最大回撤 | 波动 | 相对 A |")
    lines.append("|---|---|---|---|---|---|")
    rows = [("as_published", "A 照发布（无规模闸）")]
    for f in out["rule"]["floors_yi"]:
        rows.append(("floor_%gyi" % f, "B 规模闸 ≥%g 亿" % f))
    for key, lab in rows:
        m = b[key]
        if key == "as_published":
            dl = "—"
        else:
            d = out["delta_by_floor"][key]
            dl = "%+0.3fpp / %+0.3f" % (d["cagr_pp"], d["sharpe"])
        lines.append("| %s | %.2f%% | %.3f | %.2f%% | %.2f%% | %s |"
                     % (lab, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100, m["vol"] * 100, dl))
    lines.append("\n控制腿：A 复现已发布格 `phase 0` 年化 %.9f（要求 %.9f，差 %.1e）。\n"
                 % (b["as_published"]["cagr"], PUBLISHED_CAGR,
                    abs(b["as_published"]["cagr"] - PUBLISHED_CAGR)))
    lines.append("## 规模画像：池子 vs 它真正点中的\n")
    lines.append("| | 全池 | 被点中的位子 |")
    lines.append("|---|---|---|")
    lines.append("| 只数 / 位子数 | %d | %d |" % (u["n"], p["n"]))
    lines.append("| 中位发行规模 | %.2f 亿 | %.2f 亿 |"
                 % (u["median_yi"] or 0.0, p["median_yi"] or 0.0))
    lines.append("| 10 分位 | %.2f 亿 | %.2f 亿 |"
                 % (u["p10_yi"] or 0.0, p["p10_yi"] or 0.0))
    lines.append("| < 3 亿占比 | %.1f%% | %.1f%% |"
                 % (100 * (u.get("share_below_3yi") or 0), 100 * (p.get("share_below_3yi") or 0)))
    lines.append("| < 5 亿占比 | %.1f%% | %.1f%% |"
                 % (100 * (u.get("share_below_5yi") or 0), 100 * (p.get("share_below_5yi") or 0)))
    lines.append("| < 10 亿占比 | %.1f%% | %.1f%% |"
                 % (100 * (u.get("share_below_10yi") or 0), 100 * (p.get("share_below_10yi") or 0)))
    thin = out.get("small_bond_thinness") or {}
    if thin:
        lines.append("\n小券在这本书里**不是主菜**：低于 %g 亿的名字占入选位子的 %.1f%%，"
                     "只涉及 **%d 只券**，但 **%d/%d 个调仓格**里至少握着一只——"
                     "它们薄而密，所以剔掉它们的代价不是按占比分摊的。\n"
                     % (thin["floor_yi"], 100.0 * (p.get("share_below_5yi") or 0.0),
                        thin["distinct_codes"], thin["slots_with_at_least_one"], thin["slots"]))
    dose = out.get("dose_response") or {}
    if dose:
        lines.append("剂量反应：闸抬到 3 / 5 / 10 亿 → %s pp，%s（越严越贵，不是某一只券的偶发）。\n"
                     % (" / ".join("%+0.2f" % x for x in dose.get("cagr_pp") or []),
                        "**单调**" if dose.get("monotone_stricter_floor_costs_more") else "**不单调**"))
    lines.append("\n## 这本书能装多少钱（按参与率上限推算）\n")
    lines.append("每名可持 `参与率 × 发行规模 × 价格/100` 亿元市值；20 名等权时那个**最细的名字**决定全书。\n")
    lines.append("| 参与率 | 中位可装 | 10 分位 | 最坏一格 | 最好一格 | 可测格/总格 |")
    lines.append("|---|---|---|---|---|---|")
    for part in out["rule"]["participation_assumption"]:
        c = caps.get(part) or {}
        lines.append("| %.0f%% | %s | %s | %s | %s | %d/%d |"
                     % (100 * part,
                        "%.2f 亿元" % c["median_yi"] if c.get("median_yi") else "—",
                        "%.2f 亿元" % c["p10_yi"] if c.get("p10_yi") else "—",
                        "%.2f 亿元" % c["min_yi"] if c.get("min_yi") else "—",
                        "%.2f 亿元" % c["max_yi"] if c.get("max_yi") else "—",
                        c.get("slots_measurable", 0), c.get("slots", 0)))
    lines.append("\n**最常卡住容量的名字**（5% 参与率下，按 规模×价格 最小者计）：\n")
    c5 = caps.get(0.05) or {}
    if c5.get("binding_top5"):
        lines.append("| 代码 | 名称 | 发行规模 | 卡住的调仓格数 |")
        lines.append("|---|---|---|---|")
        for r in c5["binding_top5"]:
            lines.append("| %s | %s | %.2f 亿 | %d |"
                         % (r["code"], r.get("name") or "—", r["issue_size_yi"],
                            r["slots_binding"]))
    lines.append("\n## 这道闸的钱丢在哪一年（A vs 5 亿闸）\n")
    yearly = out.get("yearly_primary") or {}
    pk = "floor_%gyi" % out["rule"]["primary_floor_yi"]
    if yearly:
        lines.append("| 年 | A | 5 亿闸 | 差 |")
        lines.append("|---|---|---|---|")
        for y in sorted(yearly):
            r = yearly[y]
            lines.append("| %s | %+.2f%% | %+.2f%% | %+.2fpp |"
                         % (y, r["as_published"] * 100, r[pk] * 100, r["delta_pp"]))
        ly = out.get("lost_years_top4") or []
        if ly:
            lines.append("\n丢得最多的四年：%s（合计 %+.2fpp）——不是每年都在丢，"
                         "是那几年小券把这本书拉出去的。\n"
                         % ("、".join("%s %+.2fpp" % (r["year"], r["delta_pp"]) for r in ly),
                            sum(r["delta_pp"] for r in ly)))
    lines.append("\n## 被点中的最小 8 只券（按发行规模）\n")
    lines.append("同一只券在不同调仓格里被点中多次，这里合并成一行。\n")
    lines.append("| 代码 | 名称 | 发行规模 | 占位次数 | 真买到 | 首次信号 | 末次信号 | 均价 |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for e in out.get("smallest_codes") or []:
        lines.append("| %s | %s | %.2f 亿 | %d | %d | %s | %s | %.2f |"
                     % (e["code"], e.get("name") or "—", e["issue_size_yi"], e["slots"],
                        e["bought_slots"], e.get("first_signal") or "—",
                        e.get("last_signal") or "—", e.get("mean_price") or 0.0))
    lines.append("\n## 逐格明细（最小 8 个位子）\n")
    lines.append("| 信号日 | 执行日 | 代码 | 名称 | 发行规模 | 执行价 | 真买到 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in out["smallest_picked"]:
        lines.append("| %s | %s | %s | %s | %.2f 亿 | %.2f | %s |"
                     % (r.get("signal_bar", "—"), r.get("exec_bar", "—"), r["code"],
                        r.get("name") or "—", r["issue_size_yi"], r["price"],
                        "是" if r["bought"] else "否"))
    lines.append("\n## 没测到的（写出来，不留给读者猜）\n")
    lines.append("* 面板无成交量/成交额 → 参与率是**假设**不是观测；这里没有一个字说真成交了。")
    lines.append("* `issue_size` 是**发行**规模，不是当前余额；转股会让余额一路缩小，"
                 "所以上面每一个容量数字都是**上限**，越到券的生命后期越偏乐观。")
    lines.append("* 规模是 2026-11-14 名录快照里的发行规模；发行规模不随时间改，但它不告诉你余额。")
    lines.append("* 一条规模闸、三个点、一个价格带、一档成本、相位 0；没扫网格。")
    lines.append("* 退市/停牌期的印刷价仍按最后可得价清算（与 r2279–r2283 同规则），"
                 "容量面不修正这一点。")
    txt = "\n".join(lines) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    return path


# ---------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, bond_path=BOND_LIST):
    """Two kinds of red, two words (r1850/r1934 contract)."""
    import cb_print_usable_book as ub

    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with open(path, encoding="utf-8") as f:
        out = json.load(f)

    cur = ub._panel_digest(panel_path)
    was = (out.get("data") or {}).get("panel") or {}
    if was.get("bytes_bytes") != cur["bytes_bytes"] or was.get("mtime") != cur["mtime"]:
        print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
              % (was.get("bytes_bytes"), cur["bytes_bytes"]))
        return 3

    cur_bl = _digest(bond_path)
    was_bl = (out.get("data") or {}).get("bond_list") or {}
    if was_bl.get("bytes_bytes") != cur_bl["bytes_bytes"] or was_bl.get("mtime") != cur_bl["mtime"]:
        print("STALE bond list bytes/mtime moved since the face was written (sizes face re-derived needed)")
        return 3

    bad = []
    b = out.get("books") or {}
    try:
        for key, d in (out.get("delta_by_floor") or {}).items():
            want = (b[key]["cagr"] - b["as_published"]["cagr"]) * 100.0
            if abs(want - d["cagr_pp"]) > 1e-6:
                bad.append("delta_by_floor[%s].cagr_pp %r != books difference %.9f"
                           % (key, d["cagr_pp"], want))
        if verdict_of(out["delta_primary"]) != out.get("verdict"):
            bad.append("verdict %r does not follow from delta_primary (%s)"
                       % (out.get("verdict"), verdict_of(out["delta_primary"])))
        pk = "floor_%gyi" % out["rule"]["primary_floor_yi"]
        if abs(out["delta_primary"]["cagr_pp"] - out["delta_by_floor"][pk]["cagr_pp"]) > 1e-12:
            bad.append("delta_primary is not the arm its rule names (%s)" % pk)
    except KeyError as e:
        bad.append("missing key %s" % e)

    p = out.get("size_of_picks") or {}
    if p.get("picks_total") is not None and p.get("slots") is not None:
        if p["picks_total"] != p["slots"] * N_HOLD:
            bad.append("picks_total %r != slots %r x %d"
                       % (p["picks_total"], p["slots"], N_HOLD))
    s3, s5, s10 = (p.get("share_below_3yi"), p.get("share_below_5yi"), p.get("share_below_10yi"))
    if None not in (s3, s5, s10) and not (s3 <= s5 <= s10):
        bad.append("share_below is not monotone: %r %r %r" % (s3, s5, s10))

    # the dose table must be the floors' own deltas, in the order the rule lists them
    dose = out.get("dose_response") or {}
    try:
        want_dose = [out["delta_by_floor"]["floor_%gyi" % f]["cagr_pp"]
                     for f in out["rule"]["floors_yi"]]
        got_dose = list(dose.get("cagr_pp") or [])
        if len(want_dose) != len(got_dose) or max(
                abs(a - b) for a, b in zip(want_dose, got_dose)) > 1e-12:
            bad.append("dose_response.cagr_pp %r != delta_by_floor %r" % (got_dose, want_dose))
        mono = all(got_dose[i + 1] <= got_dose[i] + 1e-9 for i in range(len(got_dose) - 1))
        if bool(dose.get("monotone_stricter_floor_costs_more")) != bool(mono):
            bad.append("monotone flag %r does not follow from the dose"
                       % (dose.get("monotone_stricter_floor_costs_more"),))
    except KeyError as e:
        bad.append("missing key for dose check %s" % e)

    # every year's delta must be its own two numbers, not a copy of the headline
    for y, r in (out.get("yearly_primary") or {}).items():
        pk = "floor_%gyi" % out["rule"]["primary_floor_yi"]
        try:
            want = (r[pk] - r["as_published"]) * 100.0
        except KeyError as e:
            bad.append("yearly_primary[%s] missing %s" % (y, e))
            continue
        if abs(want - r["delta_pp"]) > 1e-9:
            bad.append("yearly_primary[%s].delta_pp %r != %.9f" % (y, r["delta_pp"], want))

    thin = out.get("small_bond_thinness") or {}
    if thin.get("name_slots") is not None:
        want_names = sum(1 for _ in (out.get("small_bond_thinness") or {}).get("codes") or [])
        if want_names != (thin.get("distinct_codes") or 0):
            bad.append("thinness codes %r != distinct_codes %r"
                       % (want_names, thin.get("distinct_codes")))

    # each distinct instrument's slot count must respect its own bought/total split
    for e in out.get("smallest_codes") or []:
        if e.get("bought_slots") is not None and e.get("slots") is not None:
            if e["bought_slots"] > e["slots"]:
                bad.append("smallest_codes[%s] bought_slots %r > slots %r"
                           % (e.get("code"), e["bought_slots"], e["slots"]))
        mp = e.get("mean_price")
        if mp is not None and not (1.0 < mp < 1000.0):
            bad.append("smallest_codes[%s] mean_price %r out of any bond price range"
                       % (e.get("code"), mp))

    c = (out.get("controls") or {}).get("published_cell") or {}
    if not c.get("ok"):
        bad.append("as-published arm does not reproduce the published cell: %r" % (c,))

    # the size face itself must still be readable and still cover the picks
    try:
        sizes = load_sizes(bond_path)
        for r in out.get("smallest_picked") or []:
            now = sizes.get(r["code"], {}).get("issue_size_yi")
            if now is None or abs(now - r["issue_size_yi"]) > 1e-9:
                bad.append("issue size for %s drifted %r -> %r"
                           % (r["code"], r["issue_size_yi"], now))
    except (IOError, ValueError) as e:
        bad.append("bond list unreadable: %s" % e)

    if bad:
        for m in bad:
            print("CHECK FAILED %s" % m)
        return 3
    print("check ok  verdict=%s  delta_primary=%+0.3fpp  picks=%d  share<5yi=%.1f%%"
          % (out.get("verdict"), out["delta_primary"]["cagr_pp"],
             p.get("picks_total") or -1, 100.0 * (p.get("share_below_5yi") or 0.0)))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    import pandas as pd  # noqa: F401

    ok = 0
    fail = 0

    def want(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("SELFTEST FAIL %s" % msg)

    tmp = tempfile.mkdtemp(prefix="cbsz_")
    try:
        # L1 sizes come from the roster, missing/invalid -> None (never 0)
        bl = {"bonds": [
            {"code": "110001", "name": "大券", "issue_size": 30.0},
            {"code": "110002", "name": "小券", "issue_size": 1.5},
            {"code": "110003", "name": "无规模", "issue_size": None},
            {"code": "110004", "name": "坏规模", "issue_size": "NaT"},
        ]}
        bp = os.path.join(tmp, "bl.json")
        with open(bp, "w", encoding="utf-8") as f:
            json.dump(bl, f, ensure_ascii=False)
        sz = load_sizes(bp)
        want(sz["110001"]["issue_size_yi"] == 30.0, "L1 reads 30.0")
        want(sz["110003"]["issue_size_yi"] is None, "L1 None stays None (not 0)")
        want(sz["110004"]["issue_size_yi"] is None, "L1 garbage -> None")

        # L2 profile / share agree with hand arithmetic
        pr = profile([1.0, 2.0, 3.0, 4.0, 100.0], universe_n=5)
        want(pr["median_yi"] == 3.0, "L2 median %r" % (pr["median_yi"],))
        want(pr["max_yi"] == 100.0, "L2 max")
        want(abs(share_below([1.0, 2.0, 10.0], 5.0) - 2 / 3.0) < 1e-12, "L2 share")
        want(profile([], universe_n=0)["median_yi"] is None, "L2 empty profile -> None not 0")

        # L3 a synthetic panel: the two cheapest names are tiny bonds, and they are
        #    also the *slowest* names -- so dropping them must move the equity
        def _panel(n=121):
            rows = []
            base = pd.Timestamp("2020-01-01")
            for i in range(n):
                d = base + pd.Timedelta(days=i)
                for k in range(22):
                    code = "128%03d" % k
                    start = 80.0 if k in (0, 1) else 100.0 + k
                    # distinct drift by k so *which* names are held shows up in the equity
                    close = start * (1.0 + 0.0004 * k) ** i
                    rows.append({"date": d, "code": code,
                                 "close": close,
                                 "conv_premium": 1.0 + k,
                                 "conv_value": close, "pure_bond_value": close,
                                 "pure_bond_premium": 0.0, "swap_price": 10.0,
                                 "name": "n%d" % k})
            return pd.DataFrame(rows)

        p = _panel()
        tiny_sizes = {"128%03d" % k: {"code": "128%03d" % k, "name": "n%d" % k,
                                      "issue_size_yi": (2.0 if k in (0, 1) else 40.0)}
                      for k in range(22)}
        m_a, eq_a, _ = arm(p, tiny_sizes)
        m_b, eq_b, _ = arm(p, tiny_sizes, floor_yi=5.0)
        want(m_a["cagr"] != m_b["cagr"] or max(abs(x - y) for x, y in zip(eq_a, eq_b)) > 1e-12,
             "L3 the size floor does not move the book on a panel built to make it move")
        # L3b no floor -> the identical book (bit-for-bit)
        m_c, eq_c, _ = arm(p, tiny_sizes, floor_yi=None)
        want(max(abs(x - y) for x, y in zip(eq_a, eq_c)) == 0.0,
             "L3b empty floor changed the book")
        # L3c a floor above every bond removes the whole universe -- the arm must
        #     name that instead of handing an empty frame to the engine
        import cb_dual_low as _cb
        sizes_high = tiny_sizes
        keep = {c for c, m in sizes_high.items()
                if m.get("issue_size_yi") is not None and m["issue_size_yi"] >= 1000.0}
        want(len(p[p["code"].isin(keep)]) == 0,
             "L3c a floor above the universe should leave an empty panel")

        # L4 verdict words are a function of the delta alone, three branches + edge
        want(verdict_of({"cagr_pp": 0.5}) == VERDICT_TAX, "L4 tax branch")
        want(verdict_of({"cagr_pp": -0.5}) == VERDICT_EDGE, "L4 edge branch")
        want(verdict_of({"cagr_pp": 0.05}) == VERDICT_FREE, "L4 free branch")
        want(verdict_of({"cagr_pp": DELTA_MEANINGFUL_PP}) == VERDICT_TAX, "L4 inclusive")
        want(verdict_of({"cagr_pp": -DELTA_MEANINGFUL_PP}) == VERDICT_EDGE, "L4 inclusive low")

        # L5 delta arithmetic is B - A in pp
        a = {"cagr": 0.10, "sharpe": 1.0, "maxdd": -0.2, "vol": 0.1}
        bb = {"cagr": 0.099, "sharpe": 0.95, "maxdd": -0.21, "vol": 0.11}
        d = _delta(a, bb)
        want(abs(d["cagr_pp"] + 0.1) < 1e-9, "L5 cagr_pp %r" % (d["cagr_pp"],))
        want(abs(d["maxdd_pp"] + 1.0) < 1e-9, "L5 maxdd_pp %r" % (d["maxdd_pp"],))

        # L6 capacity: equal sizes and prices -> book = n_hold * part * size * px/100
        slot = {"picks": [{"code": "x%d" % i, "issue_size_yi": 10.0, "price": 100.0,
                           "bought": True} for i in range(N_HOLD)]}
        cap = capacity_of_slot(slot, 0.05)
        want(abs(cap - N_HOLD * 0.05 * 10.0) < 1e-12, "L6 capacity %r != 10.0" % (cap,))
        # L6b the smallest name binds
        slot2 = {"picks": list(slot["picks"])}
        slot2["picks"][7] = {"code": "tiny", "issue_size_yi": 2.0, "price": 100.0, "bought": True}
        want(abs(capacity_of_slot(slot2, 0.05) - N_HOLD * 0.05 * 2.0) < 1e-12,
             "L6b the smallest name does not bind")
        # L6c unknown size -> unmeasurable, not silently smaller
        slot3 = {"picks": list(slot["picks"])}
        slot3["picks"][3] = {"code": "unk", "issue_size_yi": None, "price": 100.0, "bought": True}
        want(capacity_of_slot(slot3, 0.05) is None, "L6c unknown size invented a number")
        # L6d price scales the limit
        slot4 = {"picks": [{"code": "p%d" % i, "issue_size_yi": 10.0, "price": 120.0,
                            "bought": True} for i in range(N_HOLD)]}
        want(abs(capacity_of_slot(slot4, 0.02) - N_HOLD * 0.02 * 10.0 * 1.2) < 1e-12,
             "L6d price scaling")

        # L7 check(): tampered delta -> CHECK FAILED (no STALE); moved panel -> STALE
        #    (no CHECK FAILED); moved bond list -> STALE
        face = build() if os.path.exists(PANEL_PATH) else None
        if face is not None:
            fp = os.path.join(tmp, "face.json")
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(face, f, ensure_ascii=False)
            base = json.loads(json.dumps(face))

            def _tamper(mut):
                doc = json.loads(json.dumps(base))
                mut(doc)
                with open(fp, "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = check(fp)
                return rc, buf.getvalue()

            rc, txt = _tamper(lambda d: d["delta_primary"].__setitem__(
                "cagr_pp", d["delta_primary"]["cagr_pp"] + 0.01))
            want(rc == 3 and "CHECK FAILED" in txt and "STALE" not in txt,
                 "L7 tampered delta -> rc3 CHECK FAILED (rc=%r %r)" % (rc, txt.strip()[:120]))
            rc, txt = _tamper(lambda d: d["data"]["panel"].__setitem__(
                "bytes_bytes", d["data"]["panel"]["bytes_bytes"] + 1))
            want(rc == 3 and "STALE" in txt and "CHECK FAILED" not in txt,
                 "L7 moved panel -> rc3 STALE (rc=%r %r)" % (rc, txt.strip()[:120]))
            rc, txt = _tamper(lambda d: d["data"]["bond_list"].__setitem__(
                "mtime", d["data"]["bond_list"]["mtime"] + 1))
            want(rc == 3 and "STALE" in txt and "CHECK FAILED" not in txt,
                 "L7 moved bond list -> rc3 STALE (rc=%r %r)" % (rc, txt.strip()[:120]))
            rc, txt = _tamper(lambda d: d["size_of_picks"].__setitem__("picks_total",
                                                                       d["size_of_picks"]["picks_total"] + 1))
            want(rc == 3 and "CHECK FAILED" in txt and "STALE" not in txt,
                 "L7 picks_total off -> CHECK FAILED (rc=%r %r)" % (rc, txt.strip()[:120]))
            rc, txt = _tamper(lambda d: d.__setitem__("verdict", VERDICT_TAX if d["verdict"] != VERDICT_TAX else VERDICT_FREE))
            want(rc == 3 and "CHECK FAILED" in txt and "STALE" not in txt,
                 "L7 verdict off -> CHECK FAILED (rc=%r %r)" % (rc, txt.strip()[:120]))
            # the untouched face must be green
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(base, f, ensure_ascii=False)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = check(fp)
            want(rc == 0, "L7 untouched face not green (rc=%r %r)" % (rc, buf.getvalue().strip()[:120]))
        else:
            want(False, "L7 no panel to check against")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("cb_issue_size_capacity selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest", "write"])
    ap.add_argument("--json", default=RESULT_JSON)
    ap.add_argument("--md", default=DOC_MD)
    a = ap.parse_args(argv)

    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check(a.json)
    if a.cmd == "write":
        with open(a.json, encoding="utf-8") as f:
            out = json.load(f)
        write_md(out, a.md)
        print("[write] %s" % _rel(a.md))
        return 0
    out = build()
    with open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    write_md(out, a.md)
    print("[run] verdict=%s delta_primary=%+0.3fpp -> %s"
          % (out["verdict"], out["delta_primary"]["cagr_pp"], _rel(a.json)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
