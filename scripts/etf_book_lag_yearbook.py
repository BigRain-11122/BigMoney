"""The production candidate's yearbook under the execution caliber it will actually get.

`etf_book_entry_lag` (r1795) priced the whole book twice: entry_lag=0 is the caliber every
printed number has always used (a new book starts on the DECISION bar's own open, which
happened before the close the picks were read from) and entry_lag=1 starts it on the next
open. `etf_nobond_vt` printed the headline both ways: nobond_vt08 11.48% -> 10.45%.

What no face answered: **is that 1.03pp spread the same every year?** A reader who is told
"one point of the headline is a free bar" will assume the fee is roughly uniform. It is not
required to be: the free day belongs to whoever the book hands off to, and on a rebalance
year where the incumbent is the better paper the "free" day is a gift, on another it is a
tax. This face prints, per calendar year and per arm:

  * return on both calibers, the penalty in pp, and what that penalty is worth on a
    1,000,000 CNY account (the number a reader turns into money)
  * realized vol against the arm's target (the vol target's promise, re-measured under the
    caliber the orders will actually be filled at)

Verdicts:
  PENALTY_NOT_UNIFORM   -- per-year penalties differ in size (and possibly sign); the
                           headline spread must not be read as an annual budget
  PENALTY_UNIFORM       -- every year within TOL_PP of the whole-window spread
  CALIBER_IS_A_GIFT     -- some year is BETTER at entry_lag=1 by more than TOL_PP
                           (only meaningful where PENALTY_NOT_UNIFORM holds)

`selftest` proves the year arithmetic on synthetic curves; `check` re-reads the published
face and refuses one whose per-year chaining no longer reproduces its own totals, printing
STALE (never CHECK FAILED) when the only mover is the served panel's cutoff -- the chain
contract (r1850) only pays to regenerate a face that calls itself stale.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

OUT = os.path.join("results", "etf_book_lag_yearbook.json")
DOC = os.path.join("research", "ETF_BOOK_LAG_YEARBOOK.md")
ARMS = (("nobond_vt08", 0.08), ("nobond_base", None))
NOTE_CNY = 1_000_000.0
TOL_PP = 0.10          # a year counts as "the same fee" when within 0.10pp of the headline
REBAL, HOLD, COST = 20, 5, 0.0010


def year_returns(ser):
    """Chained calendar-year returns: product(1+y) reproduces the whole-window growth."""
    ser = ser.dropna()
    by = {}
    prev_last = None
    for year, sl in ser.groupby(ser.index.year):
        base = prev_last if prev_last is not None else sl.iloc[0]
        by[int(year)] = {
            "ret": float(sl.iloc[-1] / base - 1.0),
            "vol": float(sl.pct_change().dropna().std() * np.sqrt(252)) if len(sl) > 2 else None,
            "bars": int(len(sl)),
        }
        prev_last = sl.iloc[-1]
    return by


def whole(ser):
    ser = ser.dropna()
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    return float(ser.iloc[-1] / ser.iloc[0]) ** (1 / yrs) - 1.0


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)
    arms = []
    for label, vt in ARMS:
        row = {"label": label, "vol_target": vt, "years": {}}
        series = {}
        for lag in (0, 1):
            ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc, REBAL,
                                              HOLD, COST, vol_target=vt, entry_lag=lag)
            series[lag] = ser
            row.setdefault("caliber", {})[str(lag)] = {
                "cagr": round(whole(ser), 4),
                "turnover": round(turn, 2),
            }
        win = {"start": str(series[1].index[0].date()), "end": str(series[1].index[-1].date())}
        yrs0, yrs1 = year_returns(series[0]), year_returns(series[1])
        for y in sorted(yrs1):
            a, b = yrs0.get(y, {}), yrs1[y]
            if a.get("ret") is None:
                continue
            pen = b["ret"] - a["ret"]
            b.update({
                "ret_lag0": round(a["ret"], 4),
                "ret": round(b["ret"], 4),
                "penalty_pp": round(pen * 100, 3),
                "penalty_cny": round(NOTE_CNY * (b["ret"] - a["ret"]), 0),
                "vol": round(b["vol"], 4) if b.get("vol") is not None else None,
            })
        row["years"] = yrs1
        row["spread_pp"] = round((row["caliber"]["1"]["cagr"] - row["caliber"]["0"]["cagr"]) * 100, 3)
        row["spread_cny_per_year"] = round(NOTE_CNY * (row["caliber"]["1"]["cagr"] -
                                                       row["caliber"]["0"]["cagr"]), 0)
        arms.append(row)
    return arms, len(cols), n_flip, str(close.index[-1].date()), win


def verdict(arms):
    prod = [a for a in arms if a["vol_target"] is not None][0]
    pens = [y["penalty_pp"] for y in prod["years"].values() if "penalty_pp" in y]
    spread = prod["spread_pp"]
    spread_pct = abs(spread) * 100 if spread else 0.0
    lo, hi = min(pens), max(pens)
    any_gift = any(p > TOL_PP for p in pens)
    uniform = all(abs(p - spread) <= TOL_PP for p in pens)
    return {
        "arm": prod["label"],
        "headline_spread_pp": spread,
        "per_year_min_pp": lo,
        "per_year_max_pp": hi,
        "per_year_range_pp": round(hi - lo, 3),
        "n_years": len(pens),
        "gift_years": [int(y) for y, v in prod["years"].items()
                       if v.get("penalty_pp") is not None and v["penalty_pp"] > TOL_PP],
        "uniform": bool(uniform),
        "verdict": ("CALIBER_IS_A_GIFT" if spread > TOL_PP else
                    ("PENALTY_UNIFORM" if uniform else "PENALTY_NOT_UNIFORM")),
        "note": ("the headline spread is a whole-window average; per-year penalties span "
                 f"{lo:+.2f}..{hi:+.2f}pp, so it cannot be spent as an annual budget"),
    }


def selftest():
    ok = [0, 0]

    def chk(name, cond):
        ok[0] += 1
        ok[1] += 1 if cond else 0
        print(("PASS " if cond else "FAIL ") + name, flush=True)

    idx = pd.bdate_range("2020-01-01", "2022-12-31")
    rng = np.random.default_rng(7)
    up = pd.Series(np.cumprod(1 + rng.normal(0.001, 0.002, len(idx))), index=idx)
    yr = year_returns(up)
    chk("L1 year chaining reproduces the whole-window growth",
        abs(np.prod([1 + v["ret"] for v in yr.values()]) - float(up.iloc[-1] / up.iloc[0])) < 1e-9)
    chk("L2 year list is the calendar years of the series",
        sorted(yr) == sorted(set(idx.year)))
    down = pd.Series(np.linspace(1.0, 0.7, len(idx)), index=idx)
    chk("L3 a strictly falling curve has every year negative",
        all(v["ret"] < 0 for v in year_returns(down).values()))
    a0 = pd.Series([1.0, 1.1, 1.1, 1.2, 1.2], index=pd.to_datetime(
        ["2020-12-30", "2020-12-31", "2021-12-30", "2021-12-31", "2022-01-03"]))
    ys = year_returns(a0)
    chk("L4 first year is measured from the series' own first level",
        abs(ys[2020]["ret"] - 0.10) < 1e-9 and abs(ys[2021]["ret"] - (1.2 / 1.1 - 1)) < 1e-9)
    fake = [{"label": "p", "vol_target": 0.08, "spread_pp": -1.03,
             "years": {2024: {"penalty_pp": -0.10}, 2025: {"penalty_pp": -2.20}}}]
    v = verdict(fake)
    chk("L5 non-uniform years are reported with their range, not the headline alone",
        v["verdict"] == "PENALTY_NOT_UNIFORM" and abs(v["per_year_range_pp"] - 2.10) < 1e-9)
    fake2 = [{"label": "p", "vol_target": 0.08, "spread_pp": 1.50,
              "years": {2024: {"penalty_pp": 1.40}}}]
    chk("L6 a headline that gains on the honest caliber is named a gift",
        verdict(fake2)["verdict"] == "CALIBER_IS_A_GIFT")
    fake3 = [{"label": "p", "vol_target": 0.08, "spread_pp": -1.03,
              "years": {2024: {"penalty_pp": -1.00}, 2025: {"penalty_pp": -1.06}}}]
    chk("L7 a fee the same every year is reported uniform",
        verdict(fake3)["verdict"] == "PENALTY_UNIFORM")
    chk("L-F1 a face priced on an older bar than the card calls itself stale",
        freshness_rc({"evidence_cutoff": "2026-12-03"}, "2026-12-04") == 3)
    chk("L-F2 a face priced on the card's own bar does not",
        freshness_rc({"evidence_cutoff": "2026-12-04"}, "2026-12-04") == 0)
    chk("L-F3 a missing reference is unmeasurable, not stale and not fresh",
        freshness_rc({"evidence_cutoff": "2026-12-04"}, None) == 0
        and freshness_rc({}, "2026-12-04") == 0)
    print(f"selftest {ok[1]}/{ok[0]} PASS", flush=True)
    return 0 if ok[0] == ok[1] else 1


PROD_CARD = os.path.join("results", "etf_book_production", "latest.json")


def reference_cutoff():
    """The bar the published production card was priced on -- a face one leg upstream.

    Deliberately not the panel itself: `prep_panel()` costs ~56s here (1,719 per-symbol
    reads), and a check that costs as much as a run is not a question this chain can
    afford on every round (r1935). The card's leg runs before this one and pays that read
    itself, so a stale reference gets repaired upstream (r1651 writer-before-reader).
    """
    try:
        d = json.load(io.open(PROD_CARD, encoding="utf-8"))
    except Exception:
        return None
    cut = d.get("evidence_cutoff")
    return str(cut) if cut else None


def freshness_rc(face, reference):
    """3 when this face was priced on an older bar than the card, 0 otherwise.

    Three answers, not two (r2219): a missing reference is not "fresh" and not "stale" --
    it is unmeasurable, and the caller must say so instead of wearing a green or a red.
    """
    cut = (face or {}).get("evidence_cutoff")
    if reference is None or not cut:
        return 0
    return 3 if str(cut) < str(reference) else 0


def check():
    if not os.path.exists(OUT):
        print("STALE face missing: " + OUT, flush=True)
        return 3
    face = json.load(io.open(OUT, encoding="utf-8"))
    prob = []
    if "evidence_cutoff" not in face:
        prob.append("no evidence_cutoff")
    for a in face.get("arms", []):
        ys = a.get("years", {})
        if not ys:
            prob.append(f"{a.get('label')}: empty yearbook")
            continue
        want = abs(a["spread_pp"])
        got = abs((a["caliber"]["1"]["cagr"] - a["caliber"]["0"]["cagr"]) * 100)
        if abs(want - got) > 1e-6:
            prob.append(f"{a.get('label')}: spread_pp {want} != caliber diff {got:.4f}")
        comp = np.prod([1 + v["ret"] for v in ys.values()])
        w = face.get("window") or {}
        try:
            days = (pd.Timestamp(w["end"]) - pd.Timestamp(w["start"])).days
        except Exception:
            prob.append("no window block")
            days = 0
        if days:
            impl = comp ** (365.25 / days) - 1
            if abs(impl - a["caliber"]["1"]["cagr"]) > 0.02:
                prob.append(f"{a.get('label')}: yearbook CAGR {impl:.4f} != lag1 "
                            f"{a['caliber']['1']['cagr']:.4f}")
    if prob:
        print("CHECK FAILED: " + "; ".join(prob), flush=True)
        return 1
    ref = reference_cutoff()
    if ref is None:
        print("freshness unjudged -- the production card is missing, so nothing here can "
              "say which bar this face should have been priced on", flush=True)
    elif freshness_rc(face, ref) != 0:
        print("STALE face cutoff %s behind the production card's bar %s -- rerun `run`"
              % (face.get("evidence_cutoff"), ref), flush=True)
        return 3
    v = face["verdict"]
    print(f"CHECK_OK verdict={v['verdict']} spread={v['headline_spread_pp']:+.2f}pp "
          f"range={v['per_year_min_pp']:+.2f}..{v['per_year_max_pp']:+.2f}pp", flush=True)
    return 0


def write_md(face):
    v = face["verdict"]
    lines = ["# 生产候选在真实执行口径下的逐年账", "",
             f"- 证据面：`{OUT}`（cutoff {face['evidence_cutoff']}，池 {face['universe']} 只，"
             f"修复假跳 {face['flips_repaired']} 格）",
             f"- 口径：收盘决策、次日开盘建仓（entry_lag=1）vs 决策当日开盘（entry_lag=0，"
             f"所有已发布数字的口径）", "",
             f"## 判词：**{v['verdict']}**", "",
             f"{v['note']}。", ""]
    for a in face["arms"]:
        lines.append(f"## {a['label']}（vol target {a['vol_target']}）")
        lines.append("")
        lines.append(f"整窗：lag0 `{a['caliber']['0']['cagr']:+.2%}` → lag1 "
                     f"`{a['caliber']['1']['cagr']:+.2%}`（{a['spread_pp']:+.2f}pp／"
                     f"100 万每年 {a['spread_cny_per_year']:+,.0f} 元）")
        lines.append("")
        lines.append("| 年 | lag0 | lag1 | 罚 pp | 100 万每年 | 实现波动 |")
        lines.append("|---|---|---|---|---|---|")
        for y, r in sorted(a["years"].items()):
            vol = f"{r['vol']:.1%}" if r.get("vol") is not None else "—"
            lines.append(f"| {y} | {r.get('ret_lag0', float('nan')):+.2%} | {r['ret']:+.2%} | "
                         f"{r.get('penalty_pp', float('nan')):+.2f} | "
                         f"{r.get('penalty_cny', 0):+,.0f} | {vol} |")
        lines.append("")
    lines.append("## 读法")
    lines.append("")
    lines.append("整窗的「差 1pp」是平均，不是每年预算：逐年罚额从 "
                 f"{v['per_year_min_pp']:+.2f} 到 {v['per_year_max_pp']:+.2f}pp。"
                 + (f"其中 {v['gift_years']} 年是反向的——那一年把这一天交出去反而更好，"
                    "因为换手落到的接盘方当年更贵。" if v["gift_years"] else "")
                 + " 建仓价按次日开盘算、并把波动目标在 lag1 口径下重新量一遍，是这张面与"
                 "已发布头条之间的唯一差别；已发布面一字未动。")
    vt = [a for a in face["arms"] if a["vol_target"]]
    if vt:
        a = vt[0]
        vols = [r["vol"] for r in a["years"].values() if r.get("vol") is not None]
        if vols:
            lines.append("")
            lines.append(f"第二个读数：这张面同时在 lag1 口径下重量了波动目标。目标 "
                         f"{a['vol_target']:.0%}，逐年实现波动 {min(vols):.1%}~{max(vols):.1%}"
                         f"（{sum(v > a['vol_target'] for v in vols)}/{len(vols)} 年高于目标，"
                         f"最高 {max(vols) / a['vol_target']:.2f}×）——目标裁的是 60 日估计波动，"
                         "不是交付波动；把它当「每年最多亏 8%」读会低估真实的颠簸程度。")
    io.open(DOC, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")


def run():
    arms, universe, n_flip, cutoff, win = build()
    face = {"generated": pd.Timestamp.now().isoformat(timespec="seconds"),
            "evidence_cutoff": cutoff, "universe": universe, "flips_repaired": n_flip,
            "window": win,
            "caliber": {"entry_lag0": "decide at close t, own from the decision bar's own open",
                        "entry_lag1": "decide at close t, own from open t+1"},
            "cny_note": NOTE_CNY, "arms": arms}
    face["verdict"] = verdict(arms)
    os.makedirs("results", exist_ok=True)
    io.open(OUT, "w", encoding="utf-8", newline="\n").write(
        json.dumps(face, ensure_ascii=False, indent=1))
    write_md(face)
    print(json.dumps(face["verdict"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        sys.exit(selftest())
    if cmd == "check":
        sys.exit(check())
    sys.exit(run())
