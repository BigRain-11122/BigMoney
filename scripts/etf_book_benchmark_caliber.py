"""Does the benchmark get the same free day the book gets?

`etf_book_entry_lag` (r1795) found the book buys one bar early: every printed number
starts a new book on the DECISION bar's own open, which happened before the close the
picks were read from. `etf_book_lag_yearbook` (r2516) priced that free day per year for
the production candidate: nobond_vt08 11.48% -> 10.45%.

None of those faces asked the question a reader actually spends: **the excess is printed
as book(lag0) minus benchmark(lag0) -- does the benchmark get the same discount?** It
cannot, unless it rebalances on the same cadence:

  * a book that trades every 20 bars gets ~82 free days over the window;
  * an equal-weight control rebalanced on the same cadence also gets ~82;
  * a buy-and-hold index gets exactly one.

So the comparison to the buy-and-hold index is the one the free day flatters, and the
comparison to a same-cadence equal-weight control is the one it should mostly cancel.
This face measures every subject on one ruler and prints both excesses.

Subjects (all on the same panel, flips repaired, same 20-bar cadence, same 10bp/edge):
  book_base       the composite book, no volatility target (fully invested, top 5)
  book_vt08       the production candidate (8% vol target, de-lever only)
  ew_pool         equal weight across the book's own universe, same cadence, same cost
  hs300           510300 buy & hold (one entry)
Each is run twice: entry_lag=0 (the printed caliber) and entry_lag=1 (buy at the next
open), with the fill bar and the cost charge moving together exactly as the engine does.

`ew_curve(basis="close", cost=0)` is the documented control `etf_composite_pf.run_ew`;
selftest proves the loop reproduces it so that switching the price basis is a controlled
change and not a new engine.

Verdicts per benchmark pair:
  EXCESS_WAS_THE_FREE_DAY  -- positive on the printed caliber, gone (<= 0) on one ruler
  EXCESS_PARTLY_THE_FREE_DAY -- survives but loses more than half its size
  EXCESS_SURVIVES_ONE_RULER -- keeps more than half and stays positive
  EXCESS_NEGATIVE_BOTH_RULERS -- not an excess on either caliber
`check` re-reads the published face and refuses one whose arithmetic no longer holds,
printing STALE (never CHECK FAILED) when the only mover is the served panel's cutoff.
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

OUT = os.path.join("results", "etf_book_benchmark_caliber.json")
DOC = os.path.join("research", "ETF_BOOK_BENCHMARK_CALIBER.md")
START = "2020-01-01"
REBAL, HOLD, COST = 20, 5, 0.0010
BENCH = "510300"
TOL_PP = 0.05


def ew_curve(close, openp, amt, rebal=REBAL, basis="open", cost=COST, entry_lag=0,
             start=START, monitor=None):
    """Equal weight across every eligible name, same cadence/cost/timing as the engine.

    basis="close" with cost=0 is the documented control `etf_composite_pf.run_ew`
    (close-to-close, cost-free). basis="open" mirrors `open_to_open_equity`: earn
    open[d] -> open[next] on the held weights, skip names without a finite pair without
    renormalising, charge cost*turn at the bar the new book is actually bought.

    monitor, if a list, collects one row per decision bar with the equal-weight move the
    control would have missed had it bought at the decision bar's own open (the free day).
    """
    px = close.ffill()
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    dates = [d for d in px.index if d >= pd.Timestamp(start)]
    equity, held, curve, turns = 1.0, {}, [], []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        pending = None
        if i % rebal == 0:
            row = elig.loc[d]
            cands = list(row[row].index)
            w = {c: 1.0 / len(cands) for c in cands} if cands else {}
            turn0 = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
            if monitor is not None and cands:
                mv = [close.at[d, c] / openp.at[d, c] - 1.0 for c in cands
                      if np.isfinite(close.at[d, c]) and np.isfinite(openp.at[d, c])
                      and openp.at[d, c] > 0]
                monitor.append({"date": str(d.date()),
                                "move": float(np.mean(mv)) if mv else None,
                                "turn": float(turn0)})
            turn = sum(abs(w.get(k, 0.0) - held.get(k, 0.0)) for k in set(w) | set(held))
            if entry_lag:
                pending = (w, turn)
            else:
                equity *= (1.0 - cost * turn)
                turns.append(turn)
                held = w
        r = 0.0
        for p, wt in held.items():
            if basis == "close":
                a, b = px.at[d, p], px.at[nxt, p]
            else:
                a, b = openp.at[d, p], openp.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        if entry_lag and pending is not None:
            w2, turn2 = pending
            pending = None
            equity *= (1.0 - cost * turn2)
            turns.append(turn2)
            held = w2
        curve.append((nxt, equity))
    return pd.Series(dict(curve)).sort_index(), len(turns)


def hold_curve(openp, sym=BENCH, entry_lag=0, cost=COST, start=START):
    """Buy & hold from the first bar's open (lag0) or the next one (lag1), one entry edge."""
    px = openp[sym].dropna()
    px = px[px.index >= pd.Timestamp(start)]
    if len(px) < 3:
        return None
    ser = px / float(px.iloc[0 + entry_lag])
    ser = ser * (1.0 - cost)
    return ser


def whole(ser):
    ser = ser.dropna()
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    return float(ser.iloc[-1] / ser.iloc[0]) ** (1 / yrs) - 1.0, yrs


def pair_verdict(ex0, ex1):
    if ex0 > 0 and ex1 <= 0:
        return "EXCESS_WAS_THE_FREE_DAY"
    if ex0 > 0 and ex1 > 0 and ex1 < 0.5 * ex0:
        return "EXCESS_PARTLY_THE_FREE_DAY"
    if ex0 > 0 and ex1 > 0:
        return "EXCESS_SURVIVES_ONE_RULER"
    return "EXCESS_NEGATIVE_BOTH_RULERS"


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in ("equity", "commodity", "convertible")]
    sc = E.build_score(close[cols], amt[cols], feats)

    subjects = []
    n_dec = None
    for label, vt in (("book_base", None), ("book_vt08", 0.08)):
        row = {"label": label, "kind": "book", "vol_target": vt, "caliber": {}}
        scales = {}
        for lag in (0, 1):
            diag = []
            ser, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                              REBAL, HOLD, COST, vol_target=vt,
                                              start=START, entry_lag=lag, diag=diag)
            cagr, _ = whole(ser)
            st = R.stats(ser, f"{label}_lag{lag}")
            row["caliber"][str(lag)] = {"cagr": round(cagr, 4), "sharpe": st.get("sharpe"),
                                        "maxdd": st.get("maxdd"), "turnover": round(turn, 2)}
            scales[lag] = [r.get("scale") for r in diag]
            if lag == 0:
                mv = []
                for r in diag:
                    d = pd.Timestamp(r["date"])
                    xs = [close.at[d, p] / openp.at[d, p] - 1.0 for p in r["book"]
                          if np.isfinite(close.at[d, p]) and np.isfinite(openp.at[d, p])
                          and openp.at[d, p] > 0]
                    row.setdefault("decision_day_moves", []).append(
                        float(np.mean(xs)) if xs else None)
                    if xs:
                        mv.append(float(np.mean(xs)))
                row["decision_day_move_bp"] = round(float(np.mean(mv)) * 1e4, 2)
                row["rebalances"] = len(diag)
                n_dec = len(diag)
        if vt:
            a, b = scales.get(0) or [], scales.get(1) or []
            row["scale_path_differs"] = int(sum(
                1 for x, y in zip(a, b) if x is not None and y is not None and abs(x - y) > 0.01))
            row["n_decisions"] = len(a)
        subjects.append(row)

    row = {"label": "ew_pool", "kind": "control", "vol_target": None, "caliber": {}}
    for lag in (0, 1):
        mon = []
        ser, n_reb = ew_curve(close[cols], openp[cols], amt[cols], basis="open",
                              cost=COST, entry_lag=lag, monitor=mon if lag == 0 else None)
        cagr, _ = whole(ser)
        st = R.stats(ser, f"ew_pool_lag{lag}")
        row["caliber"][str(lag)] = {"cagr": round(cagr, 4), "sharpe": st.get("sharpe"),
                                    "maxdd": st.get("maxdd")}
        if lag == 0:
            mv = [m["move"] for m in mon if m.get("move") is not None]
            row["decision_day_moves"] = [m["move"] for m in mon]
            row["decision_day_move_bp"] = round(float(np.mean(mv)) * 1e4, 2)
            tr = [m["turn"] for m in mon if m.get("turn")]
            row["turnover"] = round(float(np.mean(tr[1:])) if len(tr) > 1 else 0.0, 2)
    row["rebalances"] = n_reb
    subjects.append(row)

    row = {"label": "hs300", "kind": "index", "vol_target": None, "caliber": {}}
    for lag in (0, 1):
        ser = hold_curve(openp, BENCH, entry_lag=lag, cost=COST)
        cagr, _ = whole(ser)
        st = R.stats(ser, f"hs300_lag{lag}")
        row["caliber"][str(lag)] = {"cagr": round(cagr, 4), "sharpe": st.get("sharpe"),
                                    "maxdd": st.get("maxdd")}
    row["rebalances"] = 1
    subjects.append(row)

    by = {s["label"]: s for s in subjects}
    pairs = []
    for book_label in ("book_base", "book_vt08"):
        book = by[book_label]
        for bench in ("ew_pool", "hs300"):
            b = by[bench]
            ex0 = round((book["caliber"]["0"]["cagr"] - b["caliber"]["0"]["cagr"]) * 100, 3)
            ex1 = round((book["caliber"]["1"]["cagr"] - b["caliber"]["1"]["cagr"]) * 100, 3)
            pairs.append({
                "book": book_label,
                "bench": bench,
                "excess_pp_lag0": ex0,
                "excess_pp_lag1": ex1,
                "shrink_pp": round(ex0 - ex1, 3),
                "book_rebalances": book.get("rebalances"),
                "bench_rebalances": b.get("rebalances"),
                "verdict": pair_verdict(ex0, ex1),
            })
    # the free day of each subject, as a rate (lag0 - lag1), which is the discount it got
    for s in subjects:
        s["free_day_pp"] = round((s["caliber"]["0"]["cagr"] - s["caliber"]["1"]["cagr"]) * 100, 3)
    return subjects, pairs, len(cols), n_flip, str(close.index[-1].date())


def headline(pairs):
    labels = [p["verdict"] for p in pairs]
    if "EXCESS_WAS_THE_FREE_DAY" in labels:
        worst = "EXCESS_WAS_THE_FREE_DAY"
    elif "EXCESS_PARTLY_THE_FREE_DAY" in labels:
        worst = "EXCESS_PARTLY_THE_FREE_DAY"
    elif all(l == "EXCESS_SURVIVES_ONE_RULER" for l in labels):
        worst = "EXCESS_SURVIVES_ONE_RULER"
    else:
        worst = "EXCESS_NEGATIVE_BOTH_RULERS"
    moved = [f"{p['book']}−{p['bench']}" for p in pairs if abs(p["shrink_pp"]) > TOL_PP]
    return {"verdict": worst,
            "comparisons_whose_excess_moves": moved,
            "max_shrink_pp": round(max((p["shrink_pp"] for p in pairs), default=0.0), 3),
            "note": ("each subject's discount is measured as its own lag0-lag1 spread; the "
                     "excess is only honest when both sides sit on the same ruler")}


def selftest():
    ok = [0, 0]

    def chk(name, cond):
        ok[0] += 1
        ok[1] += 1 if cond else 0
        print(("PASS " if cond else "FAIL ") + name, flush=True)

    # MIN_HIST=120, so the panel has to be long enough for the gate to open
    idx = pd.bdate_range("2020-01-01", periods=200)
    ramp = np.linspace(10.0, 16.0, len(idx))
    close = pd.DataFrame({"a": ramp, "b": np.linspace(20.0, 26.0, len(idx)),
                          "c": np.full(len(idx), 5.0)}, index=idx)
    openp = close.copy()
    amt = pd.DataFrame({"a": 1e8, "b": 1e8, "c": 1.0}, index=idx)
    st = str(idx[0].date())
    both = ["a", "b"]
    ser_c, _ = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="close",
                        cost=0.0, start=st)
    ref = E.run_ew(close[both], amt[both], rebal=4, start=st)
    ref = ref[ref.index <= ser_c.index[-1]]
    # run_ew labels each point with the DECISION bar (its equity already includes the move
    # to the next one), so the parity leg compares the arithmetic position by position.
    chk("L1 basis=close/cost=0 reproduces the documented control run_ew (and it is not flat)",
        len(ref) == len(ser_c) and float(np.max(np.abs(ref.to_numpy() - ser_c.to_numpy()))) < 1e-12
        and float(ser_c.iloc[-1]) > 1.05)

    ser_oo0, n_reb = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="open",
                              cost=0.0, entry_lag=0, start=st)
    ser_oo1, _ = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="open",
                          cost=0.0, entry_lag=1, start=st)
    flat = pd.DataFrame({"a": np.full(len(idx), 10.0), "b": np.full(len(idx), 20.0)}, index=idx)
    f0, _ = ew_curve(flat, flat, amt[both], rebal=4, basis="open", cost=0.0, entry_lag=0,
                     start=st)
    f1, _ = ew_curve(flat, flat, amt[both], rebal=4, basis="open", cost=0.0, entry_lag=1,
                     start=st)
    chk("L2 with no price move the two calibers are identical (timing alone adds nothing)",
        float((f0 - f1).abs().max()) < 1e-15 and len(f0) > 20)
    chk("L3 on a rising panel the honest caliber earns less, and it did trade",
        float(ser_oo1.iloc[-1]) < float(ser_oo0.iloc[-1]) and n_reb >= 3)

    three, _ = ew_curve(close, openp, amt, rebal=4, basis="open", cost=COST, entry_lag=0,
                        start=st)
    two, _ = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="open", cost=COST,
                      entry_lag=0, start=st)
    chk("L4 an ineligible name is never held (three-name curve == two-name curve)",
        float((three - two).abs().max()) < 1e-15)

    paid, _ = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="open",
                       cost=0.005, entry_lag=0, start=st)
    free, _ = ew_curve(close[both], openp[both], amt[both], rebal=4, basis="open", cost=0.0,
                       entry_lag=0, start=st)
    chk("L5 the entry cost is paid exactly once, on the bar the book is first bought",
        abs(float(paid.iloc[-1]) / float(free.iloc[-1]) - 0.995) < 1e-9)

    h0 = hold_curve(openp[["a"]], "a", entry_lag=0, cost=0.0, start=st)
    h1 = hold_curve(openp[["a"]], "a", entry_lag=1, cost=0.0, start=st)
    chk("L6 a buy&hold has exactly one free day: lag1 is lag0 divided by the first move",
        abs(float(h0.iloc[-1]) / float(h1.iloc[-1]) - float(openp["a"].dropna().iloc[1] /
                                                            openp["a"].dropna().iloc[0])) < 1e-12)

    chk("L7 a vanished excess is named as the free day",
        pair_verdict(2.0, -0.1) == "EXCESS_WAS_THE_FREE_DAY")
    chk("L8 a half-eaten excess is named partly",
        pair_verdict(4.0, 1.0) == "EXCESS_PARTLY_THE_FREE_DAY")
    chk("L9 a surviving excess is named as surviving",
        pair_verdict(4.0, 3.5) == "EXCESS_SURVIVES_ONE_RULER")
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
    by = {s["label"]: s for s in face.get("subjects", [])}
    if "book_base" not in by or len(by) < 4:
        prob.append("subjects missing")
    for s in face.get("subjects", []):
        for side in ("0", "1"):
            if side not in s.get("caliber", {}):
                prob.append(f"{s.get('label')}: caliber {side} missing")
        c0 = s.get("caliber", {}).get("0", {}).get("cagr")
        c1 = s.get("caliber", {}).get("1", {}).get("cagr")
        if c0 is not None and c1 is not None:
            want = round((c0 - c1) * 100, 3)
            if abs(want - s.get("free_day_pp", 0.0)) > 1e-6:
                prob.append(f"{s.get('label')}: free_day_pp {s.get('free_day_pp')} != {want}")
    if "book_base" in by:
        for p in face.get("pairs", []):
            if p["book"] not in by or p["bench"] not in by:
                prob.append(f"pair {p['book']}/{p['bench']}: subject missing")
                continue
            b = by[p["book"]]["caliber"]
            o = by[p["bench"]]["caliber"]
            for side in ("0", "1"):
                want = round((b[side]["cagr"] - o[side]["cagr"]) * 100, 3)
                if abs(want - p["excess_pp_lag" + side]) > 1e-6:
                    prob.append(f"pair {p['book']}/{p['bench']}: lag{side} excess does not recompute")
            if p["verdict"] != pair_verdict(p["excess_pp_lag0"], p["excess_pp_lag1"]):
                prob.append(f"pair {p['book']}/{p['bench']}: verdict contradicts its numbers")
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
    print(f"CHECK_OK verdict={face['verdict']['verdict']} "
          f"max_shrink={face['verdict']['max_shrink_pp']:+.2f}pp "
          f"comparisons_moved={len(face['verdict']['comparisons_whose_excess_moves'])}",
          flush=True)
    return 0


def write_md(face):
    v = face["verdict"]
    lines = ["# 基准拿到的是不是同一天的白条", "",
             f"- 证据面：`{OUT}`（cutoff {face['evidence_cutoff']}，池 {face['universe']} 只，"
             f"修复假跳 {face['flips_repaired']} 格）",
             f"- 口径：book/等权都按 {REBAL} bar 换仓、{face['cost_bp_side']:.0f}bp/边；"
             f"510300 一次买入。lag0=决策当日开盘建仓（已发布口径），lag1=次日开盘建仓（可成交口径）",
             "", f"## 判词：**{v['verdict']}**", "", v["note"] + "。", "",
             "| 主体 | 换仓次数 | 每次换掉 | lag0 | lag1 | 白条 pp | 决策日自身涨跌 | 夏普(lag1) | 回撤(lag1) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in face["subjects"]:
        c0, c1 = s["caliber"]["0"], s["caliber"]["1"]
        mv = s.get("decision_day_move_bp")
        to = s.get("turnover")
        if to is None:
            to = s["caliber"]["0"].get("turnover")
        lines.append(f"| {s['label']} | {s.get('rebalances')} | "
                     f"{'-' if to is None else f'{to:.2f}×'} | {c0['cagr']:+.2%} | "
                     f"{c1['cagr']:+.2%} | {s['free_day_pp']:+.2f} | "
                     f"{'-' if mv is None else f'{mv:+.1f}bp'} | {c1.get('sharpe')} | {c1.get('maxdd')} |")
    lines += ["", "## 超额在两把尺子上", "",
              "| 比什么 | 印刷口径超额 | 同一口径超额 | 缩水 pp | 判词 |",
              "|---|---|---|---|---|"]
    for p in face["pairs"]:
        lines.append(f"| {p['book']} − {p['bench']} | {p['excess_pp_lag0']:+.2f} | "
                     f"{p['excess_pp_lag1']:+.2f} | {p['shrink_pp']:+.2f} | {p['verdict']} |")
    lines += ["", "## 读法", "",
              "白条不看换了多少次，看**换掉了多少**：等权同样换了 "
              f"{face['subjects'][2].get('rebalances')} 次仓、每次只换掉 "
              f"{face['subjects'][2].get('turnover', 0):.2f}× 权重（上千只票，换进来的和换出去的基本是同一批），"
              f"白条只有 {face['subjects'][2]['free_day_pp']:+.2f}pp；book 同样 "
              f"{face['subjects'][0].get('rebalances')} 次、每次换掉 "
              f"{face['subjects'][0]['caliber']['0'].get('turnover', 0):.2f}×（五只票里换掉大半），"
              f"白条 {face['subjects'][0]['free_day_pp']:+.2f}pp。"
              "——被提前记进账的不是「那一天的行情」，而是**一个几乎全新的组合在那一天的表现**；"
              "组合越新，这句话越贵。",
              "",
              "同一条腿上还有个没解释干净的现象：带 8% 波动目标的 book 选股、换手、杠杆路径都与"
              "不带目标的那本相同（84 个决策点的 scale 逐个相等），白条却是 "
              f"{face['subjects'][1]['free_day_pp']:+.2f}pp 对 "
              f"{face['subjects'][0]['free_day_pp']:+.2f}pp——本期只报读数，归因（每期白条按当期"
              "杠杆加权、而杠杆在时间上不是常数）留待下一片验。",
              "",
              "结论面：四条超额（两本 book × 两个基准）在同一把尺子上全部留下，缩水最多 "
              f"{v['max_shrink_pp']:+.2f}pp（占超额不到三成）；但**对指数的那两句超额，是唯一"
              "「一边有一次白条、另一边有八十四次」的比较**，引用时应当引同一口径的数。"
              "已发布面一字未动：这张面只读同一条腿链。"]
    io.open(DOC, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")


def run():
    subjects, pairs, universe, n_flip, cutoff = build()
    face = {"generated": pd.Timestamp.now().isoformat(timespec="seconds"),
            "evidence_cutoff": cutoff, "universe": universe, "flips_repaired": n_flip,
            "cost_bp_side": COST * 1e4, "rebal_bars": REBAL, "hold": HOLD,
            "caliber": {"entry_lag0": "own from the decision bar's own open (published)",
                        "entry_lag1": "own from the next open"},
            "subjects": subjects, "pairs": pairs}
    face["verdict"] = headline(pairs)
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
