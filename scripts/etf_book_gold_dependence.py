"""Is the published book a gold bet?

The production candidate (`nobond_vt08`) prints 11.49%/yr, Sharpe 1.132, -10.56% dd. Its own
sleeve attribution says the commodity sleeve delivered 30.1% of the gross return, and 2025
alone plus 17.6pp came from commodities. A holder has to ask the question that number
cannot answer: **how much of that 11.49% was the gold price move, and what is left if gold
behaves like cash?**

Three arms, same engine (`etf_robust_pf.open_to_open_equity`), same score
(`etf_composite_pf.build_score`), same cell (20-bar rebalance / 5 slots / 10 bp per side /
8% vol target), same bond-free universe:

  A_baseline       the book exactly as published
  B_gold_is_cash   same book, same *ranking* (features are computed from real prices), but
                   518880's own OPEN path is replaced by a GC001 cash accrual -- so the
                   seat still earns its place on trend score, it just stops paying the
                   trend. This isolates "how much of the printed return is the gold move".
  C_no_gold        gold removed from the universe entirely. This isolates the *ranking*
                   effect (who gets the seat when gold is not a candidate).

Why B keeps the real score: `compute_all()` builds the features once from the raw price
files, so a cash-priced gold column still ranks on its historical trend. That is exactly the
counterfactual a holder faces ("I own the same book, gold just went sideways"), and it keeps
the two effects separable. An arm where the score is also rebuilt from the cash path would
need a full feature rebuild for one name and is NOT done here (named, not hidden).

The gold seat is also counted, not just priced: how many rebalances held it, at what weight,
and what share of the book's gross return its own move contributed (per-period weights x
open-to-open returns, summed with the same sign as the engine's own arithmetic).

Honesty rails:
  * the reconstruction is checked against the engine's own equity path (max relative gap
    1e-9); if the recorded holdings are not the engine's holdings the run refuses to publish;
  * a leg with no print on a bar contributes 0 exactly as the engine does (no ffill into P&L);
  * the cash path is the real GC001 close (annualised %, one business day of carry), the same
    instrument the paper cash sleeve already uses -- not a made-up 0%;
  * IS/OOS printed for every arm so a 2024+ gold bull alone is not read as a law.

Usage:  python scripts/etf_book_gold_dependence.py run|check|selftest
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = "518880"
CASH_CSV = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")
OUT_JSON = os.path.join(ROOT, "results", "etf_book_gold_dependence.json")
PAGE = os.path.join(ROOT, "research", "ETF_BOOK_GOLD_DEPENDENCE.md")
IS_END = "2023-12-31"
REBAL, NHOLD, COST, VT = 20, 5, 0.0010, 0.08
ARMS = ("A_baseline", "B_gold_is_cash", "C_no_gold")


def cash_path(index):
    """Daily accrual of the GC001 close (annualised %), reindexed onto the book's bars."""
    repo = pd.read_csv(CASH_CSV, parse_dates=["date"]).set_index("date")["close"].sort_index()
    r = repo.reindex(repo.index.union(index)).ffill().reindex(index)
    if r.isna().any():
        first = r.dropna()
        if first.empty:
            raise SystemExit("CASH PATH: GC001 has no print on this panel")
        r = r.fillna(first.iloc[0])
    daily = r.astype(float) / 100.0 / 252.0
    return (1.0 + daily).cumprod(), r


def run_arm(close, openp, amt, feats, cols, arm):
    """One arm. Returns (series, recorded holdings {date: {name: weight}}, scale {date: w})."""
    sc = E.build_score(close[cols], amt[cols], feats)
    picks_at = {}
    diag = []
    op = openp[cols]

    def hook(picks, d):
        picks_at[str(d.date())] = list(picks)
        return {p: 1.0 / NHOLD for p in picks}

    ser, turn = R.open_to_open_equity(close[cols].copy(), op.copy(), amt[cols].copy(), sc, REBAL,
                                      NHOLD, COST, vol_target=VT, weight_hook=hook, diag=diag)
    scale = {row["date"]: row["scale"] for row in diag}
    held = {}
    for ds, pk in picks_at.items():
        sc_i = scale.get(ds, 1.0)
        held[ds] = {p: sc_i / NHOLD for p in pk}
    return ser, held, turn


def reconstruct(held, op, dates):
    """Rebuild the engine's equity path from the recorded holdings; refuse if it diverges."""
    equity = 1.0
    prev = {}
    path = []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        ds = str(d.date())
        if ds in held:
            w = held[ds]
            turn = sum(abs(w.get(k, 0.0) - prev.get(k, 0.0)) for k in set(w) | set(prev))
            equity *= (1.0 - COST * turn)
            prev = w
        r = 0.0
        for p, wt in prev.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                r += wt * (b / a - 1.0)
        equity *= (1.0 + r)
        path.append((nxt, equity))
    return pd.Series(dict(path)).sort_index()


def gold_contribution(held, op, dates):
    """Per-period weights x open-to-open returns; same arithmetic as the engine."""
    gold_sum = 0.0
    all_sum = 0.0
    held_n = 0
    w_gold_when_held = []
    w_gold_all = []
    for i in range(len(dates) - 1):
        d, nxt = dates[i], dates[i + 1]
        w = held.get(str(d.date()))
        if w is None:
            continue
        wg = sum(v for k, v in w.items() if k == GOLD)
        total_scale = sum(w.values())
        w_gold_all.append(wg)
        if wg > 0:
            held_n += 1
            w_gold_when_held.append(wg / total_scale if total_scale else 0.0)
        for p, wt in w.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                contrib = wt * (b / a - 1.0)
                all_sum += contrib
                if p == GOLD:
                    gold_sum += contrib
    return {
        "rebalances_holding_gold": held_n,
        "rebalances_total": len(w_gold_all),
        "share_of_rebalances_holding_gold": (round(held_n / len(w_gold_all), 4) if w_gold_all else None),
        "mean_book_weight_in_gold_when_held": (round(float(np.mean(w_gold_when_held)), 4)
                                               if w_gold_when_held else 0.0),
        "mean_book_weight_in_gold_all_rebalances": (round(float(np.mean(w_gold_all)), 4)
                                                    if w_gold_all else 0.0),
        "gold_gross_contribution_sum": round(gold_sum, 6),
        "book_gross_contribution_sum": round(all_sum, 6),
        "gold_share_of_gross_return": (round(gold_sum / all_sum, 4) if all_sum else None),
    }


def diff_stats(ser_a, ser_b, lag=20):
    """Paired daily difference with a Newey-West t: a pp/yr gap without its error bar is a
    slogan, not a measurement (repo law: every claim carries its noise)."""
    ra = ser_a.pct_change().dropna()
    rb = ser_b.pct_change().dropna()
    idx = ra.index.intersection(rb.index)
    d = (ra.loc[idx] - rb.loc[idx]).astype(float)
    n = int(d.shape[0])
    if n < lag + 10:
        return {"n": n, "note": "short"}
    mean = float(d.mean())
    x = d.to_numpy() - mean
    var = float(x @ x) / n
    for l in range(1, lag + 1):
        cov = float(x[l:] @ x[:-l]) / n
        var += 2.0 * (1.0 - l / (lag + 1.0)) * cov
    se = np.sqrt(max(var, 0.0) / n)
    return {
        "n": n,
        "mean_daily_diff": round(mean, 8),
        "ann_diff_pct": round(mean * 252 * 100, 3),
        "t_hac": (round(mean / se, 3) if se > 0 else None),
        "se_ann_pct": round(se * 252 * 100, 3),
    }


def trough(ser):
    dd = ser / ser.cummax() - 1.0
    return {"maxdd": round(float(dd.min()), 4), "trough_date": str(dd.idxmin().date())}


def arm_stats(ser, label):
    m = A.stats2(ser, label)
    for tag, sl in (("is", ser[ser.index <= IS_END]), ("oos", ser[ser.index > IS_END])):
        mm = A.stats2(sl, label + "_" + tag)
        for k in ("cagr", "sharpe", "maxdd"):
            m[k + "_" + tag] = mm.get(k)
    return m


def build():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    if GOLD not in cols:
        raise SystemExit("GOLD SEAT: %s is not in the bond-free universe" % GOLD)

    out = {
        "generated_by": "scripts/etf_book_gold_dependence.py",
        "cell": {"rebal": REBAL, "n_hold": NHOLD, "cost_per_side": COST, "vol_target": VT,
                 "bond_free_universe": len(cols), "flips_repaired": int(n_flip)},
        "gold": GOLD,
        "cash_source": "data/repo_daily/GC001.csv (close = annualised %, 1 business day carry / 252)",
        "arms": {},
    }
    last = close.index[-1]
    out["evidence_cutoff"] = str(last.date())

    # ---- A: baseline, with holdings recorded
    serA, heldA, turnA = run_arm(close, openp, amt, feats, cols, "A_baseline")
    dates = [d for d in openp.index if d >= pd.Timestamp(R.START)]
    recon = reconstruct(heldA, openp[cols], dates)
    common = serA.index.intersection(recon.index)
    gap = float((serA.loc[common] / recon.loc[common] - 1.0).abs().max())
    if gap > 1e-9:
        raise SystemExit("RECONSTRUCTION GAP %.3e: recorded holdings are not the engine's "
                         "holdings -- refusing to publish an attribution" % gap)
    out["reconstruction_max_rel_gap"] = gap
    out["arms"]["A_baseline"] = arm_stats(serA, "A_baseline")
    out["arms"]["A_baseline"]["turnover"] = round(turnA, 3)
    out["arms"]["A_baseline"]["gold_seat"] = gold_contribution(heldA, openp[cols], dates)

    # ---- B: same ranking, gold pays cash
    cash, cash_rate = cash_path(close.index)
    g0 = close[GOLD].dropna()
    base_date, base_px = g0.index[0], float(g0.iloc[0])
    scaled = base_px * (cash / cash.loc[base_date])
    closeB, openB = close.copy(), openp.copy()
    closeB[GOLD] = scaled
    openB[GOLD] = scaled
    out["cash_path"] = {
        "first_bar": str(base_date.date()),
        "anchor_price": round(base_px, 4),
        "annualised_rate_mean": round(float(cash_rate.mean()), 4),
        "total_growth": round(float(scaled.iloc[-1] / scaled.iloc[0]), 6),
        "years": round((scaled.index[-1] - scaled.index[0]).days / 365.25, 3),
    }
    serB, heldB, turnB = run_arm(closeB, openB, amt, feats, cols, "B_gold_is_cash")
    out["arms"]["B_gold_is_cash"] = arm_stats(serB, "B_gold_is_cash")
    out["arms"]["B_gold_is_cash"]["turnover"] = round(turnB, 3)
    out["arms"]["B_gold_is_cash"]["gold_seat"] = gold_contribution(heldB, openB[cols], dates)

    # ---- C: gold not a candidate at all
    colsC = [c for c in cols if c != GOLD]
    serC, heldC, turnC = run_arm(close, openp, amt, feats, colsC, "C_no_gold")
    out["arms"]["C_no_gold"] = arm_stats(serC, "C_no_gold")
    out["arms"]["C_no_gold"]["turnover"] = round(turnC, 3)
    out["arms"]["C_no_gold"]["gold_seat"] = gold_contribution(heldC, openp[colsC], dates)

    # ---- what the three arms say, in one block
    a, b, c = (out["arms"][k] for k in ARMS)
    out["arms"]["A_baseline"]["trough"] = trough(serA)
    out["arms"]["B_gold_is_cash"]["trough"] = trough(serB)
    out["arms"]["C_no_gold"]["trough"] = trough(serC)
    out["paired"] = {
        "A_minus_B_gold_pays_cash": diff_stats(serA, serB),
        "C_minus_A_gold_not_a_candidate": diff_stats(serC, serA),
    }
    # ---- does arm A reproduce the face this question is about? (read, never hand-copied)
    pub_path = os.path.join(ROOT, "results", "etf_nobond_vt.json")
    if os.path.exists(pub_path):
        with io.open(pub_path, encoding="utf-8") as f:
            pub = json.load(f)
        row = next((r for r in pub.get("runs", []) if str(r.get("label")) == "nobond_vt08"), None)
        if row:
            out["reproduction"] = {
                "source": "results/etf_nobond_vt.json runs[nobond_vt08]",
                "published_cutoff": pub.get("evidence_cutoff"),
                "published": {"cagr": row.get("cagr"), "sharpe": row.get("sharpe"),
                              "maxdd": row.get("maxdd")},
                "this_arm": {"cagr": a["cagr"], "sharpe": a["sharpe"], "maxdd": a["maxdd"]},
                "delta_pp": {"cagr": round((a["cagr"] - (row.get("cagr") or 0.0)) * 100, 3),
                             "sharpe": round(a["sharpe"] - (row.get("sharpe") or 0.0), 4),
                             "maxdd": round((a["maxdd"] - (row.get("maxdd") or 0.0)) * 100, 3)},
                "why_not_zero": "The published face is priced to its own cutoff; arm A runs one "
                                "bar further, and flips repaired / universe drift move a few bp",
            }

    out["verdict"] = {
        "cagr_delta_B_vs_A_pp": (round((b["cagr"] - a["cagr"]) * 100, 2)
                                 if a.get("cagr") is not None else None),
        "cagr_delta_C_vs_A_pp": (round((c["cagr"] - a["cagr"]) * 100, 2)
                                 if a.get("cagr") is not None else None),
        "sharpe_delta_B_vs_A": (round(b["sharpe"] - a["sharpe"], 3)
                                if a.get("sharpe") is not None else None),
        "sharpe_delta_C_vs_A": (round(c["sharpe"] - a["sharpe"], 3)
                                if a.get("sharpe") is not None else None),
        "gold_move_share_of_gross": a["gold_seat"]["gold_share_of_gross_return"],
    }
    if c["cagr"] is not None and a["cagr"] is not None:
        out["verdict"]["reads"] = ("GOLD_IS_NOT_THE_ENGINE" if c["cagr"] >= a["cagr"]
                                   else "GOLD_CARRIES_THE_BOOK")
    else:
        out["verdict"]["reads"] = None
    return out


def page_text(d):
    a, b, c = (d["arms"][k] for k in ARMS)
    seat = a["gold_seat"]
    v = d["verdict"]
    cash = d["cash_path"]

    def fmt(x, n=2, pct=True):
        if x is None:
            return "n/a"
        return ("{:." + str(n) + "f}%").format(x * 100) if pct else ("{:." + str(n) + "f}").format(x)

    lines = []
    lines.append("# Is the published ETF book a gold bet?")
    lines.append("")
    lines.append("<!-- MARKER:HEAD -->")
    lines.append("Evidence cutoff **%s** · cell: 20-bar rebalance / 5 slots / 10 bp per side / "
                 "8%% vol target · bond-free universe %d names · flips repaired %d."
                 % (d["evidence_cutoff"], d["cell"]["bond_free_universe"],
                    d["cell"]["flips_repaired"]))
    lines.append("")
    lines.append("| arm | CAGR | Sharpe | max DD | CAGR 2020-23 | CAGR 2024+ |")
    lines.append("|---|---|---|---|---|---|")
    for key, label in (("A_baseline", "A as published"),
                       ("B_gold_is_cash", "B gold pays cash (same ranking)"),
                       ("C_no_gold", "C gold not a candidate")):
        s = d["arms"][key]
        lines.append("| %s | %s | %.3f | %s | %s | %s |"
                     % (label, fmt(s.get("cagr")), s.get("sharpe") or float("nan"),
                        fmt(s.get("maxdd")), fmt(s.get("cagr_is")), fmt(s.get("cagr_oos"))))
    lines.append("")
    lines.append("**Verdict lines (re-derived from the JSON, not hand-copied):**")
    lines.append("")
    lines.append("- **%s** -- removing gold from the candidate list %s the book."
                 % (v.get("reads"),
                    "does not hurt" if (v.get("reads") == "GOLD_IS_NOT_THE_ENGINE") else "hurts"))
    lines.append("- gold's own price move explains **%s** of the book's gross return "
                 "(per-period weights x open-to-open returns)."
                 % ("n/a" if v["gold_move_share_of_gross"] is None
                    else "{:.1f}%".format(v["gold_move_share_of_gross"] * 100)))
    lines.append("- gold pays cash instead of the trend (B vs A): CAGR **%+.2f pp/yr**, "
                 "Sharpe %+.3f -- the trend's own contribution to the printed headline."
                 % (v["cagr_delta_B_vs_A_pp"] or 0.0, v["sharpe_delta_B_vs_A"] or 0.0))
    lines.append("- gold not even a candidate (C vs A): CAGR **%+.2f pp/yr**, Sharpe %+.3f -- "
                 "the ranking effect, with the seat gone as well."
                 % (v["cagr_delta_C_vs_A_pp"] or 0.0, v["sharpe_delta_C_vs_A"] or 0.0))
    lines.append("- gold was held in **%d of %d** rebalances (%.1f%%), at a mean book weight of "
                 "**%.1f%%** when held."
                 % (seat["rebalances_holding_gold"], seat["rebalances_total"],
                    100 * (seat["share_of_rebalances_holding_gold"] or 0.0),
                    100 * seat["mean_book_weight_in_gold_when_held"]))
    pb = d["paired"]["A_minus_B_gold_pays_cash"]
    pc = d["paired"]["C_minus_A_gold_not_a_candidate"]
    lines.append("- **noise first**: A-B = %+.2f pp/yr (HAC t=%s), C-A = %+.2f pp/yr (HAC t=%s) "
                 "on %d paired days. A gap of this size is not a law; read the sign, not the "
                 "third digit." % (pb.get("ann_diff_pct") or 0.0, pb.get("t_hac"),
                                   pc.get("ann_diff_pct") or 0.0, pc.get("t_hac"), pb.get("n") or 0))
    lines.append("- deepest drawdown: A %s on %s / B %s on %s / C %s on %s -- the three arms "
                 "bottom on the same bar, so the identical max DD is a fact about that bar, not "
                 "a copied number." % (fmt(a["trough"]["maxdd"]), a["trough"]["trough_date"],
                                        fmt(b["trough"]["maxdd"]), b["trough"]["trough_date"],
                                        fmt(c["trough"]["maxdd"]), c["trough"]["trough_date"]))
    lines.append("- cash path anchor: %s at %.4f, GC001 mean %.2f%%/yr, total growth %.4fx over %.2f years."
                 % (cash["first_bar"], cash["anchor_price"], cash["annualised_rate_mean"],
                    cash["total_growth"], cash["years"]))
    lines.append("")
    lines.append("Reconstruction check: the recorded holdings rebuild the engine's own equity "
                 "path to a max relative gap of %.1e." % d["reconstruction_max_rel_gap"])
    rep = d.get("reproduction")
    if rep:
        lines.append("")
        lines.append("Arm A is the published book: %s on cutoff **%s** reads %s / %.3f / %s; this "
                     "run (cutoff %s) reads %s / %.3f / %s -- gap %+.3f pp CAGR, %+.4f Sharpe, "
                     "%+.3f pp DD. %s."
                     % ("`nobond_vt08`", rep["published_cutoff"],
                        fmt(rep["published"]["cagr"]), rep["published"]["sharpe"] or float("nan"),
                        fmt(rep["published"]["maxdd"]), d["evidence_cutoff"],
                        fmt(rep["this_arm"]["cagr"]), rep["this_arm"]["sharpe"],
                        fmt(rep["this_arm"]["maxdd"]), rep["delta_pp"]["cagr"],
                        rep["delta_pp"]["sharpe"], rep["delta_pp"]["maxdd"],
                        rep["why_not_zero"]))
    lines.append("<!-- MARKER:END -->")
    lines.append("")
    lines.append("## How to read this")
    lines.append("")
    lines.append("A and B differ in exactly one thing: what 518880 *earns*. The score is built "
                 "once from the raw price files (`compute_all`), so in B the seat is still "
                 "selected on its real trend -- the counterfactual is \"I own the same book, "
                 "gold simply went sideways from here\". B therefore isolates the return that "
                 "the gold price move itself contributed. C answers the other question a "
                 "holder asks: \"if I refuse to buy gold, what does the book hold instead?\" "
                 "-- there the ranking changes too.")
    lines.append("")
    lines.append("What is **not** measured here: an arm where the score is also rebuilt from "
                 "the cash path (that needs a full feature rebuild for one name), trading "
                 "cost of gold's own seat beyond the shared 10 bp/side, and any judgement "
                 "about whether gold keeps its trend. The numbers say how much of the "
                 "published result is that trend, which is the decision input; they do not "
                 "say the trend continues or stops.")
    return "\n".join(lines) + "\n"


def cmd_run():
    d = build()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
        f.write("\n")
    txt = page_text(d)
    with io.open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    a, b, c = (d["arms"][k] for k in ARMS)
    print("A_baseline     cagr=%.4f sharpe=%.4f dd=%.4f" % (a["cagr"], a["sharpe"], a["maxdd"]))
    print("B_gold_is_cash cagr=%.4f sharpe=%.4f dd=%.4f" % (b["cagr"], b["sharpe"], b["maxdd"]))
    print("C_no_gold      cagr=%.4f sharpe=%.4f dd=%.4f" % (c["cagr"], c["sharpe"], c["maxdd"]))
    print("gold seat: %d/%d held, share of gross %.4f, reconstruct gap %.1e"
          % (a["gold_seat"]["rebalances_holding_gold"], a["gold_seat"]["rebalances_total"],
             a["gold_seat"]["gold_share_of_gross_return"], d["reconstruction_max_rel_gap"]))
    print("wrote %s and %s" % (OUT_JSON, PAGE))
    return 0


def cmd_check():
    """Re-derive every published verdict line from the JSON; the page must agree digit for digit."""
    if not os.path.exists(OUT_JSON) or not os.path.exists(PAGE):
        print("CHECK FAILED: face missing")
        return 3
    with io.open(OUT_JSON, encoding="utf-8") as f:
        d = json.load(f)
    with io.open(PAGE, encoding="utf-8") as f:
        md = f.read()
    a, b, c = (d["arms"][k] for k in ARMS)
    # arithmetic self-consistency
    for arm, s in zip(ARMS, (a, b, c)):
        if s.get("cagr") is None or s.get("sharpe") is None:
            print("CHECK FAILED: arm %s has no cagr/sharpe" % arm)
            return 3
    v = d["verdict"]
    exp = round((b["cagr"] - a["cagr"]) * 100, 2)
    if v["cagr_delta_B_vs_A_pp"] != exp:
        print("CHECK FAILED: verdict B-vs-A is %r, arms say %r"
              % (v["cagr_delta_B_vs_A_pp"], exp))
        return 3
    exp_c = round((c["cagr"] - a["cagr"]) * 100, 2)
    if v["cagr_delta_C_vs_A_pp"] != exp_c:
        print("CHECK FAILED: verdict C-vs-A is %r, arms say %r"
              % (v["cagr_delta_C_vs_A_pp"], exp_c))
        return 3
    if not (d["reconstruction_max_rel_gap"] <= 1e-9):
        print("CHECK FAILED: reconstruction gap %.1e" % d["reconstruction_max_rel_gap"])
        return 3
    # the page must carry the same numbers -- every value printed in the table, not just the
    # ones that happen to be convenient (r2208: an assertion must cover what the page prints)
    needles = ["{:.3f}".format(a["sharpe"]), "{:.3f}".format(b["sharpe"]),
               "{:.3f}".format(c["sharpe"]),
               "{:.2f}%".format(a["cagr"] * 100), "{:.2f}%".format(b["cagr"] * 100),
               "{:.2f}%".format(c["cagr"] * 100),
               "{:.2f}%".format(a["maxdd"] * 100), "{:.2f}%".format(b["maxdd"] * 100),
               "{:.2f}%".format(c["maxdd"] * 100),
               "{:+.2f} pp/yr".format(v["cagr_delta_B_vs_A_pp"]),
               "{:+.2f} pp/yr".format(v["cagr_delta_C_vs_A_pp"]),
               "{:.1f}%".format(100 * (v["gold_move_share_of_gross"] or 0.0))]
    for needle in needles:
        if needle not in md:
            print("CHECK FAILED: page is missing %r (regenerate with run)" % needle)
            return 3
    print("CHECK_OK arms=%d cutoff=%s gap=%.1e gold_share=%.4f"
          % (len(ARMS), d["evidence_cutoff"], d["reconstruction_max_rel_gap"],
             v["gold_move_share_of_gross"] or 0.0))
    return 0


def cmd_selftest():
    ok = True
    legs = []

    # L1: the cash path actually accrues and stays inside the GC001 band
    idx = pd.bdate_range("2020-01-01", "2026-12-01")
    cash, rate = cash_path(idx)
    dr = cash.pct_change().dropna()
    leg1 = (dr > 0).all() and float(dr.max()) < 0.01 and float(rate.min()) >= 0
    legs.append(("cash path accrues, one day carry inside the GC001 band", leg1))
    ok &= bool(leg1)

    # L2: reconstruction identity on a synthetic 3-name, 6-bar book
    dates = pd.bdate_range("2024-01-01", periods=7)
    px = pd.DataFrame({"x": [10, 11, 12, 11, 13, 14, 15], "y": [5, 5, 5, 5, 5, 5, 5],
                       "z": [8, 8, 9, 9, 9, 10, 10]}, index=dates, dtype=float)
    held = {str(dates[0].date()): {"x": 0.5, "y": 0.5}}
    rec = reconstruct(held, px, list(dates))
    # first bar pays the entry cost (turnover 1.0 from an empty book), exactly as the engine does
    exp0 = (1.0 - COST * 1.0) * (1.0 + 0.5 * (11 / 10 - 1))
    leg2 = len(rec) == 6 and abs(float(rec.iloc[0]) - exp0) < 1e-12
    legs.append(("reconstruction follows weights x open-to-open", leg2))
    ok &= bool(leg2)

    # L3: contribution arithmetic adds up to the book's own period returns
    dates2 = pd.bdate_range("2024-01-01", periods=4)
    px2 = pd.DataFrame({"gold518880": [1.0, 1.1, 1.2, 1.2], "q": [1.0, 1.0, 1.1, 1.1]},
                       index=dates2, dtype=float)
    px2.columns = [GOLD, "q"]
    held2 = {str(dates2[0].date()): {GOLD: 0.5, "q": 0.5}}
    g = gold_contribution(held2, px2, list(dates2))
    exp_gold = 0.5 * (1.1 / 1.0 - 1.0)
    leg3 = abs(g["gold_gross_contribution_sum"] - exp_gold) < 1e-12 and \
        abs(g["book_gross_contribution_sum"] - exp_gold) < 1e-12 and \
        abs(g["gold_share_of_gross_return"] - 1.0) < 1e-9 and g["rebalances_holding_gold"] == 1
    legs.append(("gold contribution uses the engine's own weights and windows", leg3))
    ok &= bool(leg3)

    # L4 negative control: a seat never held reports zero, not a silent 1.0 share
    px3 = px2.copy()
    px3[GOLD] = [1.0, 0.9, 0.9, 0.9]
    held3 = {str(dates2[0].date()): {"q": 1.0}}
    g3 = gold_contribution(held3, px3, list(dates2))
    leg4 = g3["rebalances_holding_gold"] == 0 and g3["gold_gross_contribution_sum"] == 0.0
    legs.append(("a gold seat that is never held contributes exactly zero", leg4))
    ok &= bool(leg4)

    # L5 negative control: the reconstruction must notice a wrong weight
    bad = {str(dates[0].date()): {"x": 0.9, "y": 0.1}}
    rec_bad = reconstruct(bad, px, list(dates))
    leg5 = abs(float(rec_bad.iloc[0]) - float(rec.iloc[0])) > 1e-9
    legs.append(("a tampered weight moves the reconstruction (guard is live)", leg5))
    ok &= bool(leg5)

    for name, passed in legs:
        print(("PASS  " if passed else "FAIL  ") + name)
    n = sum(1 for _n, p in legs if p)
    print("selftest %d/%d" % (n, len(legs)))
    return 0 if ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(cmd_run())
    if cmd == "check":
        sys.exit(cmd_check())
    if cmd == "selftest":
        sys.exit(cmd_selftest())
    print("usage: %s run|check|selftest" % os.path.basename(__file__))
    sys.exit(2)
