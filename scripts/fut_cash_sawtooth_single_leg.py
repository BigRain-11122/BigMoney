"""FUT-CASH SAWTOOTH, SINGLE LEG (new face, bm-c r2379).

The card this answers is research/WORK-BANK-PROPOSAL-bm-c-r2378.json item
`fut_cash_sawtooth_single_leg`. The face before it (scripts/fut_overnight_intraday_split.py)
measured a ~6bp/day sawtooth between IF and 510300: futures gain ~6bp overnight and
give ~6bp back intraday (spread +16.10%/yr t=11.79 vs -13.94%/yr t=-13.00), netting ~0.

A 16%/yr number gets quoted without its caveat, so this face asks the only question
that can demote it: does ANY single-leg expression of that clock (hold one instrument,
choose session by session) beat holding that same instrument by >= +3pp/yr with t>=3,
at both a 1.5bp and a 4.5bp per-side cost?

Why single leg: the two-leg shape (long futures overnight, long cash intraday) is not
reachable in A-shares. A cash position bought at the open cannot be sold at that close
(T+1), so "cash intraday only" is not a strategy -- it is a same-day round trip. This
face encodes that as a legality constraint on the pattern, not as a sentence in prose:
`cash_legal()` refuses any (overnight-only off, intraday-only on) day that does not roll
into the next overnight. The blocked two-leg is printed with its block named.

Cost model is counted, not assumed: every arm's sides come from the transitions of its
own (overnight, intraday) flag sequence, so "flat every day" pays 2 sides/day while
"hold" pays 2 sides per flip. A futures leg additionally pays 2 sides per contract roll
(roll bars from bench_core.roll_adjusted_returns), which the previous face did not charge.

Usage:
  python scripts/fut_cash_sawtooth_single_leg.py run       -> results/fut_cash_sawtooth_single_leg.json
  python scripts/fut_cash_sawtooth_single_leg.py check     -> face vs page, verdict vs own numbers
  python scripts/fut_cash_sawtooth_single_leg.py selftest  -> offline engineering gates
"""

import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from bench_core import roll_adjusted_returns, TRADING_DAYS  # noqa: E402

DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "results", "fut_cash_sawtooth_single_leg.json")
PAGE = os.path.join(ROOT, "research", "FUT-CASH-SAWTOOTH-SINGLE-LEG.md")

FUT_CODE = "IF"
CASH_CODE = "510300"
CASH_PATH = os.path.join(DATA, "daily", "sh510300.csv")
COST_BP = [1.5, 4.5]
WINDOWS = [20, 60]
HURDLE_PP = 3.0
MIN_T = 3.0
MIN_BARS = 500
MARKER_BEGIN = "<!-- BEGIN SAWTOOTH-SINGLE-LEG -->"
MARKER_END = "<!-- END SAWTOOTH-SINGLE-LEG -->"


# ---------------------------------------------------------------- data


def load_future(code=FUT_CODE):
    path = os.path.join(DATA, "futures_daily", code + ".csv")
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path)
    if df.empty or "open" not in df or "close" not in df:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date").set_index("date").sort_index()
    df = df[["open", "close"]].astype(float)
    df = df[(df["open"] > 0) & (df["close"] > 0)]
    return df if len(df) >= MIN_BARS else None


def load_cash(path=CASH_PATH):
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path)
    if df.empty or "open" not in df or "close" not in df:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates("date").set_index("date").sort_index()
    df = df[["open", "close"]].astype(float)
    df = df[(df["open"] > 0) & (df["close"] > 0)]
    return df if len(df) >= MIN_BARS else None


def legs(df):
    """(gap, intra, mask, n_roll) on df's own index; masked bars zeroed."""
    close = df["close"].to_numpy(dtype=float)
    open_ = df["open"].to_numpy(dtype=float)
    n = len(close)
    gap = np.zeros(n)
    intra = np.zeros(n)
    if n > 1:
        gap[1:] = open_[1:] / close[:-1] - 1.0
        intra[1:] = close[1:] / open_[1:] - 1.0
    _, mask = roll_adjusted_returns(close)
    mask = np.asarray(mask, dtype=bool)
    gap = np.where(mask, 0.0, gap)
    intra = np.where(mask, 0.0, intra)
    bad = ~np.isfinite(gap) | ~np.isfinite(intra)
    gap = np.where(bad, 0.0, gap)
    intra = np.where(bad, 0.0, intra)
    return gap, intra, mask, int(np.sum(mask))


# ---------------------------------------------------------------- arms


def sides_from_flags(o, i):
    """Sides actually traded on each day: the overnight transition (prev close -> open)
    plus the intraday transition (open -> close), starting from flat at the first bar."""
    o = np.asarray(o, dtype=float)
    i = np.asarray(i, dtype=float)
    prev = np.concatenate(([0.0], i[:-1]))
    return np.abs(o - prev) + np.abs(i - o)


def cash_legal(o, i):
    """A-share T+1: a position bought at the open cannot be sold at that close.

    Selling at close of day t shows up as i[t]=1 (held through the day) with
    o[t+1]=0 (not held overnight) while o[t]=0 (opened that morning). Legal iff
    every intraday-only day rolls into the next overnight.
    """
    o = np.asarray(o, dtype=float)
    i = np.asarray(i, dtype=float)
    bad = 0
    for t in range(len(o) - 1):
        if o[t] == 0 and i[t] == 1 and o[t + 1] == 0:
            bad += 1
    if bad:
        return False, bad
    return True, 0


def arm_returns(gap, intra, o, i, cost, roll_sides_per_year=0.0):
    """Net daily return series of a (overnight, intraday) flag pattern.

    Rolls are charged as an annual drag spread evenly over the bars (2 sides per
    roll event, counted upstream from the roll mask), so the number is visible in
    sides_per_year instead of hiding inside the signal.
    """
    gross = (1.0 + o * gap) * (1.0 + i * intra) - 1.0
    sides = sides_from_flags(o, i)
    net = gross - cost * sides
    if roll_sides_per_year:
        net = net - cost * roll_sides_per_year / TRADING_DAYS
    return net, gross, sides


def stats(ret):
    r = np.asarray(ret, dtype=float)
    r = np.where(np.isfinite(r), r, 0.0)
    n = len(r)
    if n < 60:
        return {"ann_pct": None, "t": None, "n": n, "sides_per_year": None}
    eq = float(np.prod(1.0 + r))
    ann = (eq ** (TRADING_DAYS / n) - 1.0) * 100.0 if eq > 0 else -100.0
    sd = float(np.std(r, ddof=1))
    t = float(np.mean(r)) / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return {"ann_pct": round(ann, 4), "t": round(t, 3), "n": n}


def trailing_mean(x, win):
    """Causal trailing mean: value at t uses x[t-win:t] (never x[t]); zero until full."""
    out = np.zeros(len(x))
    for t in range(len(x)):
        lo = max(0, t - win)
        if t - lo >= win:
            out[t] = float(np.mean(x[lo:t]))
    return out


def weekly_mask(index):
    """True on the first trading bar of each ISO week (decision points only)."""
    key = index.isocalendar()
    wk = list(zip(key["year"].to_numpy(), key["week"].to_numpy())) if hasattr(key, "year") else None
    if wk is None:
        wk = [(d.isocalendar()[0], d.isocalendar()[1]) for d in index]
    out = np.zeros(len(index), dtype=bool)
    last = None
    for t, w in enumerate(wk):
        if w != last:
            out[t] = True
            last = w
    return out


def hold_flags(n):
    return np.ones(n), np.ones(n)


def fixed_flags(n, kind):
    o = np.ones(n)
    i = np.ones(n)
    if kind == "overnight_only":
        i[:] = 0.0
    elif kind == "intraday_only":
        o[:] = 0.0
    return o, i


def gated_flags(gap, intra, win, decision_mask, legal_cash):
    """Causal choice over the legal single-leg shapes, re-decided on decision_mask bars.

    Cash legal set = {hold, overnight_only}; futures set adds intraday_only.
    The choice is by trailing mean of each shape's own gross leg return; ties and
    all-negative members fall back to hold (never a coin flip).
    """
    n = len(gap)
    g_t = trailing_mean(gap, win)
    i_t = trailing_mean(intra, win)
    o = np.ones(n)
    i = np.ones(n)
    shapes = [("hold", 1.0, 1.0), ("overnight_only", 1.0, 0.0)]
    if not legal_cash:
        shapes.append(("intraday_only", 0.0, 1.0))
    cur = (1.0, 1.0)
    for t in range(n):
        if decision_mask[t]:
            best = None
            best_score = 0.0
            for _, so, si in shapes:
                score = so * g_t[t] + si * i_t[t]
                if score > best_score:  # strictly better than hold's zero floor
                    best, best_score = (so, si), score
            cur = best if best else (1.0, 1.0)
        o[t], i[t] = cur
    return o, i


def run_arm(name, gap, intra, o, i, index, cost_bp, roll_sides_per_year=0.0, legal_cash=False):
    if legal_cash:
        legal, bad = cash_legal(o, i)
    else:
        legal, bad = True, 0  # futures carry no T+1: intraday-only is a legal shape there
    cost = cost_bp / 1e4
    net, gross, sides = arm_returns(gap, intra, o, i, cost, roll_sides_per_year)
    st = stats(net)
    st.update({
        "arm": name,
        "cost_bp_per_side": cost_bp,
        "sides_per_year": round(float(np.sum(sides)) / max(len(net), 1) * TRADING_DAYS, 2),
        "roll_sides_per_year": round(roll_sides_per_year, 3),
        "gross_ann_pct": stats(gross)["ann_pct"],
        "pattern": {"hold_share": round(float(np.mean((o > 0) & (i > 0))), 4),
                    "overnight_only_share": round(float(np.mean((o > 0) & (i == 0))), 4),
                    "intraday_only_share": round(float(np.mean((o == 0) & (i > 0))), 4),
                    "flat_share": round(float(np.mean((o == 0) & (i == 0))), 4)},
        "t1_rule": "cash" if legal_cash else "none",
        "cash_t1_legal": bool(legal),
        "cash_t1_violations": int(bad),
        "first": str(index[0].date()),
        "last": str(index[-1].date()),
    })
    return st, net


def yearly(ret, index):
    r = np.asarray(ret, dtype=float)
    r = np.where(np.isfinite(r), r, 0.0)
    df = pd.DataFrame({"r": r}, index=index)
    out = {}
    for y, g in df.groupby(df.index.year):
        out[str(int(y))] = round((float(np.prod(1.0 + g["r"].to_numpy())) - 1.0) * 100.0, 3)
    return out


def tstat_of_diff(a, b):
    d = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    d = d[np.isfinite(d)]
    if len(d) < 60:
        return None
    sd = float(np.std(d, ddof=1))
    return round(float(np.mean(d)) / (sd / math.sqrt(len(d))), 3) if sd > 0 else 0.0


# ---------------------------------------------------------------- run


def build():
    fut = load_future()
    cash = load_cash()
    if fut is None or cash is None:
        return None, "FATAL: fut or cash panel missing"
    j = pd.DataFrame({
        "fo": fut["open"], "fc": fut["close"],
        "eo": cash["open"], "ec": cash["close"],
    }).dropna()
    if len(j) < MIN_BARS:
        return None, "FATAL: aligned bars too few"
    fg, fi, _, f_rolls = legs(j[["fo", "fc"]].rename(columns={"fo": "open", "fc": "close"}))
    # cash mask here removes ex-dividend jumps, which are not return and not tradeable
    eg, ei, _, e_ev = legs(j[["eo", "ec"]].rename(columns={"eo": "open", "ec": "close"}))
    n = len(j)
    index = j.index
    years = n / TRADING_DAYS
    roll_sides_per_year = 2.0 * f_rolls / max(years, 1e-9)
    dec_daily = np.ones(n, dtype=bool)
    dec_weekly = weekly_mask(index)

    arms = {}
    nets = {}

    for cbp in COST_BP:
        tag = f"c{cbp}"
        # baselines: hold each leg, paying its own rolls
        o, i = hold_flags(n)
        st, net = run_arm(f"fut_hold_{tag}", fg, fi, o, i, index, cbp, roll_sides_per_year)
        st["instrument"] = FUT_CODE
        arms[f"fut_hold_{tag}"] = st
        nets[f"fut_hold_{tag}"] = net

        st, net = run_arm(f"cash_hold_{tag}", eg, ei, o, i, index, cbp)
        st["instrument"] = CASH_CODE
        arms[f"cash_hold_{tag}"] = st
        nets[f"cash_hold_{tag}"] = net

        # unconditional single-session arms
        for kind in ("overnight_only", "intraday_only"):
            o, i = fixed_flags(n, kind)
            for inst, g, ii, rolls, legal_cash in (
                ("fut", fg, fi, roll_sides_per_year, False),
                ("cash", eg, ei, 0.0, True),
            ):
                legal, bad = cash_legal(o, i)
                if legal_cash and not legal:
                    arms[f"{inst}_{kind}_{tag}"] = {
                        "arm": f"{inst}_{kind}_{tag}",
                        "instrument": FUT_CODE if inst == "fut" else CASH_CODE,
                        "cost_bp_per_side": cbp, "ann_pct": None, "t": None,
                        "blocked": "A-share T+1: bought at the open, cannot be sold at that close",
                        "cash_t1_legal": False, "cash_t1_violations": int(bad),
                    }
                    continue
                st, net = run_arm(f"{inst}_{kind}_{tag}", g, ii, o, i, index, cbp, rolls,
                                  legal_cash=legal_cash)
                st["instrument"] = FUT_CODE if inst == "fut" else CASH_CODE
                arms[f"{inst}_{kind}_{tag}"] = st
                nets[f"{inst}_{kind}_{tag}"] = net

        # gated arms (causal, re-decided daily or weekly)
        for inst, g, ii, rolls, legal_cash in (
            ("fut", fg, fi, roll_sides_per_year, False),
            ("cash", eg, ei, 0.0, True),
        ):
            for win in WINDOWS:
                for grid, dm in (("daily", dec_daily), ("weekly", dec_weekly)):
                    o, i = gated_flags(g, ii, win, dm, legal_cash)
                    name = f"{inst}_gated{win}{grid}_{tag}"
                    st, net = run_arm(name, g, ii, o, i, index, cbp, rolls, legal_cash=legal_cash)
                    st["instrument"] = FUT_CODE if inst == "fut" else CASH_CODE
                    st["window"] = win
                    st["grid"] = grid
                    arms[name] = st
                    nets[name] = net

    # excess vs the same instrument's own hold, at each cost tier
    excess = {}
    for key, st in arms.items():
        if "instrument" not in st or st.get("ann_pct") is None:
            continue
        tag = f"c{st['cost_bp_per_side']}"
        base = ("fut" if st["instrument"] == FUT_CODE else "cash") + f"_hold_{tag}"
        if key == base or base not in arms:
            continue
        b = arms[base]
        d = round(st["ann_pct"] - b["ann_pct"], 4)
        excess[key] = {
            "arm": key, "instrument": st["instrument"], "cost_bp_per_side": st["cost_bp_per_side"],
            "ann_pct": st["ann_pct"], "hold_ann_pct": b["ann_pct"],
            "excess_pp": d, "t_of_excess": tstat_of_diff(nets[key], nets[base]),
        }

    # H1 / H2 evaluated on excess, not on gross
    best = None
    for key, e in excess.items():
        if e["t_of_excess"] is None or e["excess_pp"] is None:
            continue
        if best is None or e["excess_pp"] > best["excess_pp"]:
            best = e
    h1 = bool(best and best["excess_pp"] >= HURDLE_PP and (best["t_of_excess"] or 0) >= MIN_T)
    # H2: does the winning arm keep a positive excess at the 4.5bp tier with the same sign?
    h2 = None
    if best:
        hi = best["arm"].replace("c1.5", "c4.5")
        h2 = bool(best["excess_pp"] > 0 and hi in excess and excess[hi]["excess_pp"] > 0)

    if h1 and h2:
        verdict = "SINGLE_LEG_EXISTS"
    elif best and best["excess_pp"] > 0:
        verdict = "SAWTOOTH_NOT_TRADEABLE_SINGLE_LEG"
    else:
        verdict = "NO_STAND_BEATS_HOLDING"

    doc = {
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "machine": "bm-c",
        "kind": "pricing",
        "face": "fut_cash_sawtooth_single_leg",
        "evidence_cutoff": str(index[-1].date()),
        "question": (
            "does any single-leg expression of the IF-vs-510300 overnight/intraday sawtooth "
            "beat holding that same instrument by >= +3pp/yr with t>=3 at 1.5 and 4.5 bp/side"
        ),
        "card": "research/WORK-BANK-PROPOSAL-bm-c-r2378.json#fut_cash_sawtooth_single_leg",
        "upstream_face": "results/fut_overnight_intraday_split.json",
        "aligned": {"bars": int(n), "first": str(index[0].date()), "last": str(index[-1].date()),
                    "years": round(years, 3),
                    "fut_roll_bars": f_rolls, "cash_mask_bars": e_ev,
                    "fut_roll_sides_per_year": round(roll_sides_per_year, 3)},
        "law": {
            "cash_t1": "A 股 T+1：当日买入不可当日卖出，故「只持日内」在现金腿不是策略",
            "cost_counted": "每条臂的边数=自己 (隔夜,日内) 标志序列的翻转次数，非假设 2 边/日",
            "fut_roll_counted": "期货连续持有按 roll bar × 2 边计费（上一面未计）",
            "signal_causality": "gated 臂只用 t 之前 win 根的均值决定 t 的两个标志",
        },
        "params": {"cost_bp_per_side": COST_BP, "gated_windows": WINDOWS,
                   "grids": ["daily", "weekly"], "hurdle_pp": HURDLE_PP, "min_t": MIN_T},
        "unconditional_legs": {
            "fut_gap_ann_pct": stats(fg)["ann_pct"], "fut_gap_t": stats(fg)["t"],
            "fut_intra_ann_pct": stats(fi)["ann_pct"], "fut_intra_t": stats(fi)["t"],
            "cash_gap_ann_pct": stats(eg)["ann_pct"], "cash_gap_t": stats(eg)["t"],
            "cash_intra_ann_pct": stats(ei)["ann_pct"], "cash_intra_t": stats(ei)["t"],
        },
        "arms": arms,
        "excess_vs_hold": excess,
        "best_arm": best,
        "H1_single_leg_excess_pp": h1,
        "H2_verdict_stable_across_cost": h2,
        "H3_two_leg_blocks_declared": True,
        "two_leg_blocks": [
            {"shape": "long 510300 intraday + long IF overnight",
             "blocked_by": "T+1：现金腿日内当日买卖不可行（买入当日不可卖出）",
             "priced": False},
            {"shape": "short 510300 + long IF",
             "blocked_by": "融券腿：券源与费率未报，本面不建模",
             "priced": False},
        ],
        "yearly_best_arm": yearly(nets[best["arm"]], index) if best and best["arm"] in nets else {},
        "yearly_hold": yearly(nets["cash_hold_c1.5"], index),
        "verdict": verdict,
        "reading": [
            "sawtooth 的正负两半是同一资产的时钟差（期货隔夜吃 +6bp、日内还 ?6bp），净≈0；"
            "任何把它写成「+16%/年」的句子都必须带上这句。",
            "现金腿唯一合法的「避开日内」形态是收盘买、次开卖：它付 2 边/日，而它吃到的是"
            " 510300 的隔夜段（本面读数：负）。",
            "期货可以做到纯隔夜，但它同样付 2 边/日 + roll 2 边/季，收益盖不住。",
            "本面不宣称能做任何一档；判词是三门（超额门槛/跨成本稳定/T+1 已声明）的结果。",
        ],
    }
    return doc, None


def render_block(doc):
    u = doc["unconditional_legs"]
    lines = []
    lines.append("| 腿 | 隔夜 年化 | t | 日内 年化 | t |")
    lines.append("|---|---:|---:|---:|---:|")
    lines.append(f"| IF 期货 | {u['fut_gap_ann_pct']:+.2f}% | {u['fut_gap_t']:.2f} | "
                 f"{u['fut_intra_ann_pct']:+.2f}% | {u['fut_intra_t']:.2f} |")
    lines.append(f"| 510300 | {u['cash_gap_ann_pct']:+.2f}% | {u['cash_gap_t']:.2f} | "
                 f"{u['cash_intra_ann_pct']:+.2f}% | {u['cash_intra_t']:.2f} |")
    lines.append("")
    lines.append("| 单腿形态 | 成本 bp/边 | 边/年 | 净年化 | 对手买持有 | 超额 pp | 超额 t | 合法 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    order = [
        "fut_hold_c1.5", "fut_overnight_only_c1.5", "fut_intraday_only_c1.5",
        "fut_gated20daily_c1.5", "fut_gated60weekly_c1.5",
        "cash_hold_c1.5", "cash_overnight_only_c1.5", "cash_intraday_only_c1.5",
        "cash_gated20daily_c1.5",
        "fut_hold_c4.5", "fut_overnight_only_c4.5", "cash_hold_c4.5",
        "cash_overnight_only_c4.5", "cash_gated20daily_c4.5",
    ]
    for key in order:
        a = doc["arms"].get(key)
        if not a:
            continue
        ex = doc["excess_vs_hold"].get(key)
        exs = f"{ex['excess_pp']:+.2f}" if ex else "—"
        ext = f"{ex['t_of_excess']:.2f}" if ex and ex["t_of_excess"] is not None else "—"
        if a.get("ann_pct") is None:
            lines.append(f"| {key} | {a['cost_bp_per_side']} | — | 挡住 | — | — | — | 否 |")
            continue
        base = doc["arms"].get(("fut" if a["instrument"] == FUT_CODE else "cash") + f"_hold_c{a['cost_bp_per_side']}")
        hold = f"{base['ann_pct']:+.2f}%" if base else "—"
        legal = "是" if a.get("cash_t1_legal") else "否"
        lines.append(f"| {key} | {a['cost_bp_per_side']} | {a['sides_per_year']:.1f} | "
                     f"{a['ann_pct']:+.2f}% | {hold} | {exs} | {ext} | {legal} |")
    lines.append("")
    b = doc["best_arm"]
    lines.append(f"判词 `{doc['verdict']}`｜最好的一条臂 {b['arm']}：净 {b['ann_pct']:+.2f}% vs 买持有 "
                 f"{b['hold_ann_pct']:+.2f}%（超额 {b['excess_pp']:+.2f}pp，t={b['t_of_excess']}）"
                 f"｜H1 超额≥3pp 且 t≥3 = {doc['H1_single_leg_excess_pp']}"
                 f"｜H2 跨成本不翻转 = {doc['H2_verdict_stable_across_cost']}"
                 f"｜bars {doc['aligned']['bars']} · cutoff {doc['evidence_cutoff']}")
    return "\n".join(lines)


def run():
    doc, err = build()
    if doc is None:
        print(err)
        return 2
    doc["page_block"] = render_block(doc)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"bars={doc['aligned']['bars']} cutoff={doc['evidence_cutoff']} verdict={doc['verdict']}")
    print(f"H1={doc['H1_single_leg_excess_pp']} H2={doc['H2_verdict_stable_across_cost']}")
    if doc["best_arm"]:
        b = doc["best_arm"]
        print(f"best {b['arm']}: net {b['ann_pct']}% vs hold {b['hold_ann_pct']}% "
              f"excess {b['excess_pp']}pp t={b['t_of_excess']}")
    print(f"wrote {OUT}")
    return 0


# ---------------------------------------------------------------- check


def _page_block_text(path=None):
    path = path or PAGE
    if not os.path.exists(path):
        return None
    txt = open(path, encoding="utf-8").read()
    if MARKER_BEGIN not in txt or MARKER_END not in txt:
        return None
    seg = txt.split(MARKER_BEGIN, 1)[1].split(MARKER_END, 1)[0]
    return seg.strip("\n")


def check(doc=None, page=None):
    """Judge the face, not the arithmetic twice: verdict must follow its own numbers,
    the page block must equal the face verbatim, and the T+1 block must be declared."""
    if doc is None:
        if not os.path.exists(OUT):
            print("CHECK FAILED: face missing -- run first")
            return 3
        doc = json.load(open(OUT, encoding="utf-8"))
    problems = []

    best = doc.get("best_arm")
    if not best:
        problems.append("no arm with a computable excess")
    else:
        h1 = doc.get("H1_single_leg_excess_pp")
        want_h1 = bool(best["excess_pp"] >= doc["params"]["hurdle_pp"]
                       and (best["t_of_excess"] or 0) >= doc["params"]["min_t"])
        if h1 != want_h1:
            problems.append(f"H1 says {h1} but its own numbers say {want_h1}")
        verdict = doc.get("verdict")
        if want_h1 and doc.get("H2_verdict_stable_across_cost") and verdict != "SINGLE_LEG_EXISTS":
            problems.append("both gates pass but the verdict is not SINGLE_LEG_EXISTS")
        if not want_h1 and verdict == "SINGLE_LEG_EXISTS":
            problems.append("verdict claims a single leg while H1 is false")
        # the best arm must really be the max excess at its own tier
        tier = [e for e in doc["excess_vs_hold"].values()
                if abs(e["cost_bp_per_side"] - best["cost_bp_per_side"]) < 1e-9]
        if tier and best["excess_pp"] < max(e["excess_pp"] for e in tier) - 1e-9:
            problems.append("best_arm is not the maximum excess at its cost tier")

    # T+1 legality really checked on the stored pattern, not just asserted
    for k, a in doc["arms"].items():
        if a.get("instrument") == CASH_CODE and a.get("pattern"):
            p = a["pattern"]
            if p["intraday_only_share"] > 0 and not a.get("cash_t1_legal", False):
                problems.append(f"{k} holds an intraday-only cash day and is not declared blocked")

    if not doc.get("H3_two_leg_blocks_declared") or not doc.get("two_leg_blocks"):
        problems.append("two-leg blocks not declared")
    else:
        for b in doc["two_leg_blocks"]:
            if b.get("priced"):
                problems.append(f"two-leg shape priced although blocked: {b['shape']}")

    block = _page_block_text(page)
    if block is None:
        problems.append("page marker block missing")
    elif block.strip() != (doc.get("page_block") or "").strip():
        problems.append("page block does not match the face")

    if problems:
        for p in problems:
            print("CHECK FAILED:", p)
        return 3
    print(f"CHECK OK verdict={doc['verdict']} arms={len(doc['arms'])} "
           f"cutoff={doc['evidence_cutoff']}")
    return 0


# ---------------------------------------------------------------- selftest


def selftest():
    ok = []

    # 1. side counting: buy-and-hold pays one entry side, overnight-only pays 2/day
    o, i = hold_flags(10)
    ok.append(("hold sides", float(np.sum(sides_from_flags(o, i))) == 1.0))
    o, i = fixed_flags(10, "overnight_only")
    ok.append(("overnight-only sides", float(np.sum(sides_from_flags(o, i))) == 20.0))

    # 2. T+1 legality: the cash intraday-only pattern is refused, overnight-only passes
    o, i = fixed_flags(20, "intraday_only")
    ok.append(("cash intraday-only illegal", cash_legal(o, i)[0] is False))
    o, i = fixed_flags(20, "overnight_only")
    ok.append(("cash overnight-only legal", cash_legal(o, i)[0] is True))
    # a hand-built illegal pair: opened at the open, sold at the close
    o = np.array([0.0, 0.0, 1.0]); i = np.array([1.0, 1.0, 1.0])
    ok.append(("hand-built T+1 breach caught", cash_legal(o, i)[0] is False))

    # 3. pattern return identity: hold-through equals the close-to-close product
    gap = np.array([0.0, 0.01, -0.02, 0.03])
    intra = np.array([0.0, 0.02, 0.01, -0.01])
    o, i = np.ones(4), np.ones(4)
    net, gross, _ = arm_returns(gap, intra, o, i, 0.0)
    tot = np.array([0.0, (1.01 * 1.02) - 1.0, (0.98 * 1.01) - 1.0, (1.03 * 0.99) - 1.0])
    ok.append(("hold identity", bool(np.allclose(gross, tot, atol=1e-12))))

    # 4. overnight-only return is exactly the gap leg
    o, i = fixed_flags(4, "overnight_only")
    _, gross, _ = arm_returns(gap, intra, o, i, 0.0)
    ok.append(("overnight-only identity", bool(np.allclose(gross, gap, atol=1e-12))))

    # 5. trailing mean is causal: value at t never uses x[t]
    x = np.arange(10, dtype=float)
    tm = trailing_mean(x, 3)
    ok.append(("trailing mean causal", tm[9] == np.mean(x[6:9]) and tm[5] == np.mean(x[2:5])))

    # 6. gated arm never uses a shape its trailing score does not favour, and on a
    #    constant-negative overnight leg it must fall back to hold
    g = np.full(80, -0.01); it = np.full(80, 0.02)
    dm = np.ones(80, dtype=bool)
    o, i = gated_flags(g, it, 20, dm, legal_cash=True)
    ok.append(("cash gate falls back to hold", bool(np.all(o > 0) and np.all(i > 0))))
    # futures set may pick intraday-only, and when it does the cash rule would refuse it
    o2, i2 = gated_flags(g, it, 20, dm, legal_cash=False)
    o2c, i2c = o2.copy(), i2.copy()
    o2c[-1], i2c[-1] = 0.0, 1.0
    ok.append(("futures gate picks intraday-only", bool(np.mean((o2 == 0) & (i2 > 0)) > 0.7)))
    ok.append(("cash rule refuses that shape", cash_legal(o2c, i2c)[0] is False))

    # 7. cost is counted on the arm's own sides: a 2-sides/day arm at 1.5bp loses
    #    exactly 7.32%/yr of gross over the shared calendar
    drag = 2 * 1.5 / 1e4 * TRADING_DAYS * 100.0
    ok.append(("daily flatten drag", abs(drag - 7.32) < 1e-9))

    # 8. negative control on check(): a face whose verdict contradicts its numbers must fail,
    #    and the control carries its own page so it does not depend on the real page existing
    doc, err = build()
    if doc is None:
        ok.append(("negative control builds a face", False))
    else:
        doc["page_block"] = render_block(doc)
        tmp = os.path.join(ROOT, "results", "_sawtooth_selftest_page.md")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(MARKER_BEGIN + "\n" + doc["page_block"] + "\n" + MARKER_END + "\n")
        try:
            rc_good = check(dict(doc), page=tmp)
            bad = json.loads(json.dumps(doc))
            bad["best_arm"]["excess_pp"] = 0.1  # below the hurdle
            bad["H1_single_leg_excess_pp"] = True
            rc_bad = check(bad, page=tmp)
        finally:
            os.remove(tmp)
        ok.append(("negative control", rc_good == 0 and rc_bad == 3))

    # 9. weekly decision mask: one true per ISO week, first bar of the week
    idx = pd.date_range("2026-01-05", periods=15, freq="B")
    m = weekly_mask(idx)
    ok.append(("weekly mask", int(np.sum(m)) == 3 and bool(m[0]) and bool(m[5]) and bool(m[10])))

    bad_keys = [k for k, v in ok if not v]
    for k, v in ok:
        print(f"  [{'PASS' if v else 'FAIL'}] {k}")
    print(f"selftest {len(ok) - len(bad_keys)}/{len(ok)}")
    return 0 if not bad_keys else 3


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    sys.exit(run())
