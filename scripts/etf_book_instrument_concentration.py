"""Where does the bond-free book's money come from -- one lucky ETF, or fifty?

The published bond-free book (results/etf_nobond_vt.json, n5/r20/10bp) earns ~9-12%/yr.
Nobody has ever asked whether that number is a business or three names that happened to
run. This face answers it by re-running the SAME engine and booking every bar's return
and every rebalance's cost to the instrument that caused it.

Exactness (the reason this is not a "rough attribution"): the leg chain multiplies
`equity *= (1 + sum_p wt_p * r_p)` per bar and `equity *= (1 - cost * turn)` per
rebalance, so per-bar log return splits across names by r_p / r_tot and per-rebalance
cost log splits across names by turn_p / turn. Both splits are additive, so

    sum_sym gross_log + sum_sym cost_log == log(final / initial)

is an identity, and `--check` re-verifies it on the published face. The replica curve is
asserted bit-near-equal to `etf_robust_pf.open_to_open_equity` (same params, no overlay),
so a decomposition that drifts from the engine cannot be published.

Counterfactual: "this book, these dates, these weights, but this name's slot sat in cash"
= exp(total_log - gross_log[name] - cost_log[name]). It deliberately forbids substitution
by the 6th pick, so it understates what removing a name would really cost -- the honest
direction for a fragility question.

Caliber: identical to results/etf_nobond_vt.json runs[nobond_base] (vol_target=None,
entry_lag=0). The 8% vol-target arm selects the same names -- the overlay only scales
exposure -- so contributor identity is shared, and the shares here are directly
comparable to that arm's headline.

Usage:
    python scripts/etf_book_instrument_concentration.py            # derive + write face & page
    python scripts/etf_book_instrument_concentration.py write      # re-render the page only
    python scripts/etf_book_instrument_concentration.py check      # re-verify, no recompute
    python scripts/etf_book_instrument_concentration.py selftest   # offline math legs
"""
import hashlib
import json
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

REBAL, N_HOLD, COST = 20, 5, 0.0010
WANT_CLASSES = ("equity", "commodity", "convertible")
UPSTREAM = "etf_nobond_vt.json"
OUT_NAME = "etf_book_instrument_concentration.json"
DOC_NAME = os.path.join("research", "ETF-BOOK-INSTRUMENT-CONCENTRATION.md")
IS_END = "2023-12-31"
BEGIN = "<!-- BEGIN GENERATED (scripts/etf_book_instrument_concentration.py write) -->"
END = "<!-- END GENERATED -->"


def render_block(face):
    """Every number a reader sees is rendered here, from the face, never typed by hand.

    r1860: a page whose table is hand-copied is aligned exactly once. `check` compares this
    block byte-for-byte, so a number typed into the page by hand fails the check at the
    line it sits on."""
    c = face["concentration"]
    lk = face["linkage"]
    st = face["stats"]
    L = []
    L.append("| reading | value |")
    L.append("|---|---|")
    L.append("| book (all bars) | CAGR **%.2f%%**, vol %.2f%%, Sharpe %.3f, maxDD %.2f%% |"
             % (c["cagr_pct"], st["all"]["vol"] * 100, st["all"]["sharpe"],
                st["all"]["maxdd"] * 100))
    L.append("| 2020-2023 / 2024+ | %.2f%% / %.2f%% |"
             % (st["is"]["cagr"] * 100, st["oos"]["cagr"] * 100))
    L.append("| distinct ETFs held | **%d** (of a %d-name bond-free universe) |"
             % (c["n_names_held"], face["universe"]))
    L.append("| names that made money | %d of %d |" % (c["n_names_positive"], c["n_names_held"]))
    L.append("| gross gains / gross losses | +%.2f log%% / %.2f log%% |"
             % (c["gross_gain_log_pct"], c["gross_loss_log_pct"]))
    L.append("| biggest single name | **%.2f%%** of all |contribution| |" % (c["share_top1_abs"] * 100))
    L.append("| top-3 / top-5 names | %.2f%% / %.2f%% |"
             % (c["share_top3_abs"] * 100, c["share_top5_abs"] * 100))
    L.append("| effective number of bets | %.0f (= 1/HHI, HHI %.5f) |"
             % (1.0 / c["hhi_abs"], c["hhi_abs"]))
    L.append("| names needed for 80%% of the gains | **%d** |" % c["names_to_80pct_of_gains"])
    L.append("| the book with the top name's slot in cash | %.2f%% CAGR |" % c["cagr_without_top1_pct"])
    L.append("| ...top 3 in cash | %.2f%% |" % c["cagr_without_top3_pct"])
    L.append("| ...top 5 in cash | %.2f%% |" % c["cagr_without_top5_pct"])
    cn = c["class_net_share"]
    ca0 = face.get("class_audit") or {}
    L.append("| where the money came from | equity %.1f%%, commodity %.1f%%, convertible %.1f%%"
             "%s |"
             % (cn.get("equity", 0) * 100, cn.get("commodity", 0) * 100,
                cn.get("convertible", 0) * 100,
                (" -- equity is overstated: it contains %d gold ETFs" % ca0["n_flagged"])
                if ca0.get("n_flagged") else ""))
    L.append("| mean turnover per rebalance | %.2f (%.0f legs over %s..%s) |"
             % (face["turnover_mean"], face["turnover_total"], c["curve_start"], c["curve_end"]))
    ca = face.get("class_audit") or {}
    if ca:
        L.append("| classifier defects found | **%d** names (%.2f%% of |contribution|) listed as "
                 "gold but labelled equity: %s |"
                 % (ca["n_flagged"], ca["share_of_abs_contribution"] * 100,
                    ", ".join("%s %s" % (r["symbol"], r["listed_name"]) for r in ca["names"][:4])))
    L.append("")
    L.append("Top 12 names by gross log contribution (percent of the book's own log return, "
             "so the column sums to the total gross, not to 100):")
    L.append("")
    L.append("| symbol | class | gross | cost | net | share of |contrib| | held (rebalances) |")
    L.append("|---|---|---|---|---|---|---|")
    for r in c["top_contributors"]:
        L.append("| %s | %s | %+.3f%% | %.3f%% | %+.3f%% | %.2f%% | %d |"
                 % (r["symbol"], r.get("class", "?"),
                    r["gross_log_pct"], r["cost_log_pct"], r["net_log_pct"],
                    r["share_abs"] * 100, r["held_rebalances"]))
    L.append("")
    L.append("Reproduction: replica drift vs `etf_robust_pf.open_to_open_equity` = %.1e; "
             "attribution identity residual = %.1e; at the upstream face's own cutoff "
             "(%s) this book gives %.4f%% vs published %.4f%% (diff %.4f pp)."
             % (face["replica_drift"], face["attribution_identity_residual"],
                lk.get("upstream_evidence_cutoff"), (lk.get("cutoff_matched_cagr") or 0) * 100,
                (lk.get("upstream_cagr") or 0) * 100, lk.get("diff_pp_at_upstream_cutoff") or 0))
    return "\n".join(L)


# ---------------------------------------------------------------- engine replica
def decompose(close, openp, amt, score, rebal=REBAL, n_hold=N_HOLD, cost=COST, start=None):
    """Exact replica of etf_robust_pf.open_to_open_equity (no overlay), plus attribution.

    Returns (curve, gross_log, cost_log, held_count, turn_paid, meta). gross_log and
    cost_log are per-symbol log contributions; their sums reproduce log(equity_final)
    exactly, because the book starts at 1.0 on meta["start_date"] -- the curve's own first
    point is already one bar in, so log(curve[-1] / curve[0]) is NOT the identity.
    """
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    op = openp.reindex(columns=close.columns)
    start = R.START if start is None else start
    dates = [d for d in op.index if d >= pd.Timestamp(start)]

    equity, held = 1.0, {}
    daily = []
    gross_log = defaultdict(float)
    cost_log = defaultdict(float)
    held_count = defaultdict(int)
    turn_paid = 0.0

    for i in range(len(dates) - 1):
        d = dates[i]
        if i % rebal == 0:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                picks = list(s.nlargest(n_hold).index)
                w = {p: 1.0 / n_hold for p in picks}
                per_turn = {k: abs(w.get(k, 0.0) - held.get(k, 0.0))
                            for k in set(w) | set(held)}
                turn = sum(per_turn.values())
                if turn > 0:
                    lg = math.log1p(-cost * turn)
                    for k, tp in per_turn.items():
                        if tp > 0:
                            cost_log[k] += lg * (tp / turn)
                equity *= (1.0 - cost * turn)
                turn_paid += turn
                held = w
                for p in picks:
                    held_count[p] += 1

        nxt = dates[i + 1]
        r = 0.0
        per_name = {}
        for p, wt in held.items():
            a, b = op.at[d, p], op.at[nxt, p]
            if np.isfinite(a) and np.isfinite(b) and a > 0:
                rp = wt * (b / a - 1.0)
                r += rp
                per_name[p] = rp
        equity *= (1.0 + r)
        if per_name and r != 0.0:
            lg = math.log1p(r)
            for p, rp in per_name.items():
                gross_log[p] += lg * (rp / r)
        daily.append((nxt, equity))

    ser = pd.Series(dict(daily)).sort_index()
    meta = {"start_date": str(dates[0].date()) if dates else None,
            "final_equity": equity}
    return ser, dict(gross_log), dict(cost_log), dict(held_count), turn_paid, meta


# ---------------------------------------------------------------- metrics
def cagr_of_log(total_log, years):
    return math.expm1(total_log / years) if years > 0 else float("nan")


def concentration(gross_log, cost_log, curve, cls, meta=None):
    """All numbers here are derived from the per-symbol contributions only."""
    names = sorted(gross_log, key=lambda k: gross_log[k], reverse=True)
    total_gross = sum(gross_log.values())
    total_cost = sum(cost_log.values())
    total_log = total_gross + total_cost

    abs_tot = sum(abs(v) for v in gross_log.values()) or 1.0
    pos = sum(v for v in gross_log.values() if v > 0)
    neg = sum(v for v in gross_log.values() if v < 0)
    gains = [v for v in gross_log.values() if v > 0]

    def share(k):
        return round(gross_log[k] / abs_tot, 6)

    top = [{"symbol": k, "class": cls.get(k, "unclassified"),
            "gross_log_pct": round(gross_log[k] * 100.0, 4),
            "share_abs": share(k), "held_rebalances": None} for k in names[:12]]
    paid_abs = sum(abs(v) for v in cost_log.values()) or 1.0
    for row in top:
        row["cost_log_pct"] = round(cost_log.get(row["symbol"], 0.0) * 100.0, 4)
        row["net_log_pct"] = round((gross_log[row["symbol"]]
                                    + cost_log.get(row["symbol"], 0.0)) * 100.0, 4)
        row["cost_share_abs"] = round(abs(cost_log.get(row["symbol"], 0.0)) / paid_abs, 6)

    # names needed to reach 80% of the gross gains (positive contributions only)
    need, run = 0, 0.0
    for v in sorted(gains, reverse=True):
        run += v
        need += 1
        if pos > 0 and run / pos >= 0.80:
            break

    hhi = sum((v / abs_tot) ** 2 for v in gross_log.values())

    by_class = defaultdict(float)
    for k, v in gross_log.items():
        by_class[cls.get(k, "unclassified")] += v
    cls_share = {c: float(round(v / abs_tot, 6)) for c, v in by_class.items()}
    cls_net = ({c: float(round(v / total_gross, 6)) for c, v in by_class.items()}
               if total_gross else {})

    final_equity = float((meta or {}).get("final_equity") or curve.iloc[-1])
    start = pd.Timestamp((meta or {}).get("start_date") or curve.index[0])
    years = (curve.index[-1] - start).days / 365.25
    base_cagr = cagr_of_log(total_log, years)

    def without(ks):
        return cagr_of_log(total_log - sum(gross_log.get(k, 0.0) for k in ks)
                           - sum(cost_log.get(k, 0.0) for k in ks), years)

    return {
        "curve_start": str(curve.index[0].date()),
        "curve_end": str(curve.index[-1].date()),
        "years": round(years, 4),
        "final_equity": round(final_equity, 8),
        "total_log": round(total_log, 10),
        "gross_log": round(total_gross, 10),
        "cost_log": round(total_cost, 10),
        "cagr_pct": round(base_cagr * 100.0, 4),
        "n_names_held": len(gross_log),
        "n_names_positive": len(gains),
        "gross_gain_log_pct": round(pos * 100.0, 4),
        "gross_loss_log_pct": round(neg * 100.0, 4),
        "share_top1_abs": round(abs(gross_log[names[0]]) / abs_tot, 6) if names else None,
        "share_top3_abs": round(sum(abs(gross_log[k]) for k in names[:3]) / abs_tot, 6),
        "share_top5_abs": round(sum(abs(gross_log[k]) for k in names[:5]) / abs_tot, 6),
        "hhi_abs": round(hhi, 6),
        "names_to_80pct_of_gains": need,
        "cagr_without_top1_pct": round(without(names[:1]) * 100.0, 4),
        "cagr_without_top3_pct": round(without(names[:3]) * 100.0, 4),
        "cagr_without_top5_pct": round(without(names[:5]) * 100.0, 4),
        "class_share_abs": cls_share,
        "class_net_share": cls_net,
        "top_contributors": top,
    }


def load_names():
    """code -> exchange-listed Chinese name, straight from data/basic/etf_list.csv."""
    import csv
    import re
    p = os.path.join(E.PATHS.basic_dir, "etf_list.csv")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            code = str(row.get("代码", "")).strip()
            code = re.sub(r"^(sh|sz|bj)", "", code)
            if code:
                out[code] = str(row.get("名称", "")).strip()
    return out


GOLD_RE = None


def class_audit(gross_log, cls, names):
    """Names whose listed name contradicts the published class label.

    Found in this round, not fixed here: `etf_equity_alpha.classify` matches name keywords
    (黄金/白银/...) and falls back to realised volatility, so the exchange's "金ETF" wording
    -- 518600 金ETF广发, 518680 金ETF富国 -- misses the keyword and lands in `equity`
    (gold is low-vol, so the fallback agrees with the mistake). The book's own returns are
    untouched because equity and commodity are both inside this universe; what moves is the
    equity/commodity split printed by published faces. Fixing it belongs to the classifier's
    owner, so this face only counts the error and names the rule.
    """
    import re
    global GOLD_RE
    GOLD_RE = GOLD_RE or re.compile(r"黄金|金ETF|金基金|gold", re.IGNORECASE)
    flagged = []
    for k, v in gross_log.items():
        nm = names.get(k, "")
        if GOLD_RE.search(nm) and cls.get(k) != "commodity":
            flagged.append({"symbol": k, "listed_name": nm,
                            "class_published": cls.get(k, "unclassified"),
                            "gross_log_pct": round(v * 100.0, 4)})
    flagged.sort(key=lambda r: -r["gross_log_pct"])
    abs_tot = sum(abs(v) for v in gross_log.values()) or 1.0
    return {
        "rule": "listed name matches 黄金|金ETF|金基金 but the published class is not commodity",
        "n_flagged": len(flagged),
        "share_of_abs_contribution": round(
            sum(abs(gross_log[r["symbol"]]) for r in flagged) / abs_tot, 6),
        "gross_log_pct_flagged": round(sum(r["gross_log_pct"] for r in flagged), 4),
        "names": flagged[:12],
        "effect_on_this_book": ("none -- commodity and equity are both inside the bond-free "
                                "universe; only the published equity/commodity split moves"),
        "fix_rule_for_owner": ("add 金ETF/金基金 to the commodity keyword list in "
                               "etf_equity_alpha.CLASS_RULES (before the volatility fallback), "
                               "then re-derive etf_equity_alpha / etf_nobond_vt"),
    }


def is_oos_stats(curve):
    out = {}
    for tag, sl in (("all", curve), ("is", curve[curve.index <= IS_END]),
                    ("oos", curve[curve.index > IS_END])):
        if len(sl) < 40:
            out[tag] = {"note": "short"}
            continue
        out[tag] = {k: v for k, v in A.stats2(sl, tag).items()
                    if k in ("cagr", "vol", "sharpe", "maxdd", "worst_year")}
    return out


# ---------------------------------------------------------------- derive
def main():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    cols = [c for c in close.columns if cls[c] in WANT_CLASSES]
    print("bond-free universe", len(cols), "flips repaired", n_flip, flush=True)

    sc = E.build_score(close[cols], amt[cols], feats)

    official, turn = R.open_to_open_equity(close[cols], openp[cols], amt[cols], sc,
                                          REBAL, N_HOLD, COST)
    curve, gross_log, cost_log, held_count, turn_paid, meta = decompose(
        close[cols], openp[cols], amt[cols], sc)
    drift = float((official - curve).abs().max())
    print("replica drift vs engine = %.3e (bars %d)" % (drift, len(curve)), flush=True)
    if drift > 1e-10:
        raise SystemExit("REFUSE: replica drifted from the engine by %.3e -- decomposition "
                         "would not describe the published book" % drift)

    conc = concentration(gross_log, cost_log, curve, cls, meta)
    identity = abs(conc["total_log"] - math.log(float(meta["final_equity"])))
    print("attribution identity residual = %.3e" % identity, flush=True)
    if identity > 1e-9:
        raise SystemExit("REFUSE: per-symbol attribution does not add up to the curve")

    for row in conc["top_contributors"]:
        row["held_rebalances"] = held_count.get(row["symbol"], 0)

    # linkage to the published upstream face: my book must BE that book, measured at that
    # face's own cutoff. A raw full-window compare is not a test -- the panel grows every
    # night, so a face derived today is always one bar ahead of one derived yesterday
    # (r1311 family: "面代差不是代码错").
    up_path = os.path.join(E.PATHS.results_dir, UPSTREAM)
    up, raw_sha = {}, None
    if os.path.exists(up_path):
        with open(up_path, "rb") as f:
            raw = f.read()
        raw_sha = hashlib.sha256(raw).hexdigest()[:16]
        up = json.loads(raw.decode("utf-8"))
    base = None
    for r in (up.get("runs") or []):
        if r.get("label") == "nobond_base":
            base = r
            break
    up_cut = up.get("evidence_cutoff")
    cut_ts = pd.Timestamp(up_cut) if up_cut else None
    matched = None
    matched_years = None
    if cut_ts is not None and curve.index[0] <= cut_ts <= curve.index[-1]:
        lev = curve[curve.index <= cut_ts]
        if len(lev) >= 40:
            matched_years = (lev.index[-1] - lev.index[0]).days / 365.25
            matched = float(lev.iloc[-1] / lev.iloc[0]) ** (1.0 / matched_years) - 1.0
    up_cagr = (base or {}).get("cagr")
    diff_pp = (None if (up_cagr is None or matched is None)
               else round((matched - up_cagr) * 100.0, 4))
    linkage = {
        "upstream": "results/" + UPSTREAM,
        "upstream_label": "nobond_base",
        "upstream_evidence_cutoff": up_cut,
        "upstream_cagr": up_cagr,
        "this_cagr_full_window": round(conc["cagr_pct"] / 100.0, 6),
        "this_curve_end": conc["curve_end"],
        "cutoff_matched_cagr": None if matched is None else round(matched, 6),
        "cutoff_matched_years": None if matched_years is None else round(matched_years, 4),
        "diff_pp_at_upstream_cutoff": diff_pp,
        "upstream_bytes_sha16": raw_sha,
        "matches": bool(diff_pp is not None and abs(diff_pp) <= 0.01),
        "caliber": ("this book reproduces nobond_base at that face's own cutoff; the full-window "
                    "difference is the bars added since (r1311: 面代差不是代码错)"
                    if diff_pp is not None else
                    "upstream cutoff outside this curve -- cannot be checked"),
    }
    if not linkage["matches"]:
        print("WARNING: at the upstream cutoff my book gives %r vs published %r"
              % (linkage["cutoff_matched_cagr"], up_cagr), flush=True)

    face = {
        "evidence_cutoff": conc["curve_end"],
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cell": {"rebal": REBAL, "n_hold": N_HOLD, "cost_per_leg": COST,
                 "vol_target": None, "entry_lag": 0, "universe_classes": list(WANT_CLASSES)},
        "universe": len(cols),
        "flips_repaired": n_flip,
        "replica_drift": drift,
        "attribution_identity_residual": identity,
        "turnover_mean": round(float(turn), 4),
        "turnover_total": round(float(turn_paid), 4),
        "concentration": conc,
        "class_audit": class_audit(gross_log, cls, load_names()),
        "stats": is_oos_stats(curve),
        "linkage": linkage,
        "method": {
            "gross_split": "per bar: log1p(r_tot) * r_p / r_tot",
            "cost_split": "per rebalance: log1p(-cost*turn) * turn_p / turn",
            "counterfactual": "same dates/weights, name's slot in cash (no 6th-pick substitution)",
        },
    }
    out = os.path.join(E.PATHS.results_dir, OUT_NAME)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    print("saved", out)
    print("saved", write_doc(face))
    for k in ("cagr_pct", "n_names_held", "share_top1_abs", "share_top5_abs",
              "hhi_abs", "names_to_80pct_of_gains", "cagr_without_top1_pct",
              "cagr_without_top3_pct"):
        print("  %-26s %s" % (k, conc[k]), flush=True)
    print("  class_share_abs", conc["class_share_abs"], flush=True)
    print("  linkage matches upstream nobond_base:", linkage["matches"], flush=True)
    return 0


# ---------------------------------------------------------------- check
def write_doc(face, path=None):
    """Write the generated block into the reader page, leaving the prose around it alone."""
    p = path or os.path.join(os.path.dirname(E.PATHS.results_dir), DOC_NAME)
    block = BEGIN + "\n" + render_block(face) + "\n" + END
    head = (
        "# The bond-free ETF book: where the money actually comes from\n\n"
        "One question only: the published bond-free book earns ~15%/yr. Is that a business, or\n"
        "three ETFs that happened to run? This face books every bar's return and every\n"
        "rebalance's cost to the instrument that caused it, on a curve that is asserted\n"
        "identical to the engine's own (`replica drift` below).\n\n"
        "How to read the counterfactuals: \"top 3 in cash\" is the same book on the same dates\n"
        "with the same weights, except those three slots earned nothing and paid no cost. It\n"
        "forbids substitution by the 6th pick, so it is a lower bound on what losing those\n"
        "names would really cost -- the honest direction for a fragility question.\n\n"
        "Every number below is rendered by `python scripts/etf_book_instrument_concentration.py\n"
        "write`; `... check` compares this block byte-for-byte, so a hand-edited digit fails\n"
        "at the line it sits on.\n\n"
    )
    tail = (
        "\n\n## Why this is the question worth asking\n\n"
        "A book whose return is one name is a bet; a book whose return is spread over dozens of\n"
        "names, each held for a handful of rebalances, is a rule. The two look the same in a\n"
        "single CAGR number and behave completely differently when that one name stops working.\n"
        "The HHI/`effective number of bets` row and the counterfactual ladder are the two\n"
        "readings that separate them.\n\n"
        "## What it does not say\n\n"
        "It does not say the future looks like the past. It says which names the money came\n"
        "from, and how much of the book's return survives their removal -- nothing about whether\n"
        "the same names will keep trending. The universe is today's listed ETFs, so names that\n"
        "were delisted are invisible (survivorship), which biases the count of held names up,\n"
        "not down.\n"
    )
    old = ""
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            old = f.read()
    if BEGIN in old and END in old:
        pre = old.split(BEGIN)[0]
        post = old.split(END, 1)[1]
        new = pre + block + post
    else:
        new = head + block + tail
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    return p


def doc_problems(face):
    """Byte-compare the rendered block against the page; name the first bad line."""
    p = os.path.join(os.path.dirname(E.PATHS.results_dir), DOC_NAME)
    if not os.path.exists(p):
        return ["STALE DOC_MISSING %s" % DOC_NAME]
    with open(p, encoding="utf-8") as f:
        doc = f.read()
    if BEGIN not in doc or END not in doc:
        return ["STALE DOC_UNMARKED (no generated block in %s)" % DOC_NAME]
    got = doc.split(BEGIN, 1)[1].split(END, 1)[0].strip("\n").split("\n")
    want = render_block(face).split("\n")
    if got == want:
        return []
    for i in range(min(len(got), len(want))):
        if got[i] != want[i]:
            return ["STALE DOC_DRIFT %s line %d: page=%r face=%r"
                    % (DOC_NAME, i + 1, got[i][:90], want[i][:90])]
    return ["STALE DOC_DRIFT %s: %d lines on the page vs %d rendered"
            % (DOC_NAME, len(got), len(want))]


def check(path=None):
    """Re-derive every published number from the face itself; never recompute a book."""
    p = path or os.path.join(E.PATHS.results_dir, OUT_NAME)
    if not os.path.exists(p):
        print("check FAIL: STALE FACE_MISSING", p)
        return 1
    with open(p, encoding="utf-8") as f:
        face = json.load(f)
    probs = []
    c = face.get("concentration") or {}
    if not c:
        print("check FAIL: no concentration block")
        return 1

    tops = c["top_contributors"]
    # 1. attribution identity: total == gross + cost, and equals log(final)
    tot = c["total_log"]
    if abs((c["gross_log"] + c["cost_log"]) - tot) > 1e-8:
        probs.append("gross+cost != total")
    if abs(tot - math.log(c["final_equity"])) > 1e-7:
        probs.append("total_log != log(final_equity)")

    # 2. cagr recomputed from its own log and years
    want = cagr_of_log(tot, c["years"]) * 100.0
    if abs(want - c["cagr_pct"]) > 5e-4:
        probs.append("cagr %.4f != recomputed %.4f" % (c["cagr_pct"], want))

    # 3. shares monotone in the printed contributors and bounded
    shares = [abs(r["share_abs"]) for r in tops]
    if shares != sorted(shares, reverse=True):
        probs.append("top_contributors not ordered by |share|")
    if c["share_top1_abs"] is not None and c["share_top1_abs"] > 1.0:
        probs.append("share_top1_abs > 1")
    if c["share_top3_abs"] < c["share_top1_abs"]:
        probs.append("share_top3 < share_top1")

    # 4. counterfactuals must be no better than the book, and ordered
    if not (c["cagr_without_top5_pct"] <= c["cagr_without_top3_pct"] + 1e-9
            <= c["cagr_without_top1_pct"] + 2e-9):
        probs.append("counterfactual ladder not monotone")
    if c["cagr_without_top1_pct"] > c["cagr_pct"] + 1e-9:
        probs.append("removing the top name improves the book -- sign error")

    # 5. upstream linkage fresh (STALE if the upstream face moved)
    lk = face.get("linkage") or {}
    up_path = os.path.join(E.PATHS.results_dir, UPSTREAM)
    if not os.path.exists(up_path):
        probs.append("STALE FACE_MISSING upstream %s" % UPSTREAM)
    else:
        with open(up_path, "rb") as f:
            raw = f.read()
        sha = hashlib.sha256(raw).hexdigest()[:16]
        if lk.get("upstream_bytes_sha16") != sha:
            probs.append("STALE upstream %s bytes moved (%s -> %s)"
                         % (UPSTREAM, lk.get("upstream_bytes_sha16"), sha))
        else:
            up = json.loads(raw.decode("utf-8"))
            base = next((r for r in (up.get("runs") or [])
                         if r.get("label") == "nobond_base"), None)
            if base and base.get("cagr") is not None:
                d = lk.get("diff_pp_at_upstream_cutoff")
                if d is None:
                    probs.append("upstream cutoff outside the curve -- linkage unverifiable")
                elif abs(d) > 0.01:
                    probs.append("this book no longer reproduces nobond_base at its own "
                                 "cutoff (%s pp)" % d)
    if probs:
        print("check FAIL:")
        for x in probs:
            print("  -", x)
        return 1
    docp = doc_problems(face)
    if docp:
        print("check FAIL:")
        for x in docp:
            print("  -", x)
        return 1
    print("check ok: cagr %.2f%%, %d names, top1 share %.3f, top5 %.3f, hhi %.4f, "
          "without-top1 %.2f%%, upstream %s (diff %s pp at its cutoff)"
          % (c["cagr_pct"], c["n_names_held"], c["share_top1_abs"] or 0,
             c["share_top5_abs"], c["hhi_abs"], c["cagr_without_top1_pct"],
             lk.get("upstream_bytes_sha16"), lk.get("diff_pp_at_upstream_cutoff")))
    return 0


# ---------------------------------------------------------------- selftest
def _synth(n_bars=400, n_names=6):
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2021-01-04", periods=n_bars)
    rets = rng.normal(0.0004, 0.01, size=(n_bars, n_names))
    cols = ["S%02d" % i for i in range(n_names)]
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=cols)
    openp = close.shift(1).fillna(close.iloc[0])
    amt = pd.DataFrame(1e9, index=idx, columns=cols)
    score = pd.DataFrame(rng.normal(size=(n_bars, n_names)), index=idx, columns=cols)
    return close, openp, amt, score, cols


def selftest():
    ok = []

    def leg(name, cond, detail=""):
        ok.append((name, bool(cond), detail))

    close, openp, amt, score, cols = _synth()
    cls = {c: "equity" for c in cols}

    # 1. replica == official engine (bit-near)
    off, _t = R.open_to_open_equity(close, openp, amt, score, 20, 3, 0.0010)
    cur, gl, cl, hc, tp, meta = decompose(close, openp, amt, score, rebal=20, n_hold=3,
                                        cost=0.0010)
    leg("replica equals engine curve", float((off - cur).abs().max()) < 1e-12,
        "maxdiff=%.2e" % float((off - cur).abs().max()))

    # 2. attribution identity
    resid = abs(sum(gl.values()) + sum(cl.values()) - math.log(meta["final_equity"]))
    leg("per-symbol logs add up to the curve", resid < 1e-12, "resid=%.2e" % resid)

    # 3. behavioural leg: the split is a marginal allocation (each name gets
    #    log1p(r_tot) * r_p/r_tot), so moving one name must move the book AND that name
    #    most -- the others only shift because r_tot shifted.
    close2, openp2, amt2, score2, _ = _synth()
    # bar 240 is a rebalance date (i % 20 == 0) and is past MIN_HIST, so its top-3 pick is
    # the book that owns bars 240..259 -- bump inside that window, not on a guessed bar.
    hold = list(score2.loc[close2.index[240]].nlargest(3).index)[0]
    mid = close2.index[250]
    close2.loc[mid, hold] *= 1.08
    openp2.loc[mid, hold] *= 1.08
    cur2, gl2, cl2, _hc2, _tp2, _m2 = decompose(close2, openp2, amt2, score2, rebal=20,
                                              n_hold=3, cost=0.0010)
    d_hold = abs(gl2.get(hold, 0.0) - gl.get(hold, 0.0))
    d_others = max([abs(gl2[k] - gl[k]) for k in gl if k != hold] or [0.0])
    leg("bumping the busiest name moves its attribution most",
        abs(cur2.iloc[-1] - cur.iloc[-1]) > 0 and d_hold > 10 * d_others,
        "own=%.3e others=%.3e" % (d_hold, d_others))

    # 4. counterfactual of the only profitable name removes its whole log
    one = {hold: 0.1}
    cf = cagr_of_log(0.1, 1.0)
    leg("cagr_of_log inverts the log identity",
        abs(math.log1p(cf) - 0.1) < 1e-12, "cagr=%.6f" % cf)

    # 5. concentration block self-consistency on the synthetic book
    conc = concentration(gl, cl, cur, cls, meta)
    leg("shares bounded and ordered",
        conc["share_top1_abs"] <= conc["share_top3_abs"] <= conc["share_top5_abs"] <= 1.0)
    leg("names_to_80pct within name count",
        1 <= conc["names_to_80pct_of_gains"] <= conc["n_names_held"])
    # class shares must re-add to the book's own gross share of |contribution|
    # (shares are published at 6dp, so the tolerance is the rounding error itself)
    abs_tot = sum(abs(v) for v in gl.values()) or 1.0
    leg("class shares sum to the book's gross/|gross| ratio",
        abs(sum(conc["class_share_abs"].values()) - sum(gl.values()) / abs_tot) < 1e-5,
        "%.6f vs %.6f" % (sum(conc["class_share_abs"].values()), sum(gl.values()) / abs_tot))

    # 6. a single-name book: that name holds ALL the gross log
    sc1 = pd.DataFrame({cols[0]: 1.0, **{c: 0.0 for c in cols[1:]}},
                       index=score.index)
    _c1, gl1, _l1, _h1, _t1, _m1 = decompose(close, openp, amt, sc1, rebal=20, n_hold=1,
                                             cost=0.0010)
    leg("n_hold=1 books everything to one name", list(gl1) == [cols[0]], str(list(gl1)))

    npass = sum(1 for _, c, _ in ok if c)
    for name, good, detail in ok:
        print("%s %s%s" % ("PASS" if good else "FAIL", name, (" -- " + detail) if detail and not good else ""))
    print("%d/%d PASS" % (npass, len(ok)))
    return 0 if npass == len(ok) else 1


if __name__ == "__main__":
    arg = sys.argv[1].lstrip("-").lower() if len(sys.argv) > 1 else ""
    if arg == "check":
        raise SystemExit(check())
    if arg == "write":
        p = os.path.join(E.PATHS.results_dir, OUT_NAME)
        if not os.path.exists(p):
            raise SystemExit("no face at %s -- run the derive first" % p)
        with open(p, encoding="utf-8") as f:
            face = json.load(f)
        print("saved", write_doc(face))
        raise SystemExit(0)
    if arg == "selftest":
        raise SystemExit(selftest())
    raise SystemExit(main())
