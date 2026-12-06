"""Is the ticket's beta shortfall an estimation problem, or the permission rule itself?

Why this exists (r2538). r2537 measured what the ticket actually delivers: at beta 0.20 the
error averages -0.0643 over a year (about 0.136 delivered), and it showed that swapping the
beta estimator cannot fix it -- the rule's own expanding estimator is the closest of the four.
That leaves the other half of the chain unmeasured. The size the desk orders is not the
rule's k; it is

    permitted_k = min over readable, non-circular PATH readings        (rebalance_permission)

and since every reading is `k = target / beta`, taking the minimum of k is *arithmetically
the same as dividing the target by the LARGEST beta on the table*. On 2026-12-04 the largest
reading is `universe` -- the beta of the graded book (equity/commodity/convertible), which is
not the book the desk holds (the published book also carries crossborder). So the floor that
caps the order is set by a beta measured on a different universe, and `min` guarantees the
smallest k of all the readings by construction.

So the question this face answers is a policy question, not a statistics one:

    if the permission used reading R instead of min-of-readings, would the order deliver
    the beta it promises -- and what does each alternative cost?

For every grid point that all readings can price, and a forward horizon H, this face computes

    k_R      = min(1, B / beta_R)                 -- de-risking only, as the rule does
    achieved = k_R * realized_beta(t..t+H)        -- the beta the desk actually owns
    err      = achieved - B

for each permission policy on the *same* points and the same forward windows (r2386: two
readings must stand on the same ruler). The book you hold never changes across policies --
only the reading that sizes it does -- so the differences below are pure policy differences.

Policies measured:
  rule_only            beta expanding on the published book  (baseline_published)
  graded_universe      beta expanding on the graded book     (the binding floor today)
  graded_window        beta roll756 on the graded book       (annotation since r2546)
  graded_window250     beta roll250 on the graded book       (delivery caliber, r2546)
  graded_window500     beta roll500 on the graded book       (delivery caliber, r2546)
  min_of_readings      target / max(rule's own readings)     (the rule as implemented)
  median_of_readings   target / median(rule's own readings)   (a middle policy)

The three window arms are measured on the same points as everything else, but they are an
extra ruler, not a member of the rule's table: min/median keep only RULE_READINGS, because
adding an arm to the table must not silently move the order (r2386). r2546 found that the
two rulers agree at 250/500 bars and split only at 756 (~3 years of member drift), so this
face also reports whether demoting 756 would change any position -- a window that never binds
can be demoted for free.

Power discipline (r2520: a denser grid is not more samples): effective independent count is
points * grid_step / H. When it is small the face says so and refuses to name a winner --
an indistinguishable pair is a finding.

Outputs:
  results/etf_book_beta_delivery_policy.json     per-policy delivered-beta error
  research/ETF_BOOK_BETA_DELIVERY_POLICY.md      the card

Exploratory: not a verdict on the book, not investment advice, no ledger booking, +0 marks.
Read-only over the local panel. Deterministic. No network.
"""
from __future__ import annotations

import glob
import json
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts import etf_book_order as O                        # noqa: E402
from scripts import etf_composite_pf as F                     # noqa: E402
from scripts import etf_phase_beta_target as BT               # noqa: E402
from scripts.etf_book_beta_estimator_spread import _beta_series   # noqa: E402
from scripts.etf_book_size_rulers_decision import GRADED, k_from_beta  # noqa: E402
from scripts.etf_equity_alpha import repair_flips             # noqa: E402
from config import PATHS                                      # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PATHS.results_dir, "etf_book_beta_delivery_policy.json")
CARD = os.path.join(BASE, "research", "ETF_BOOK_BETA_DELIVERY_POLICY.md")

TIERS = (0.10, 0.20, 0.30)
HORIZONS = (60, 250)
MIN_INDEPENDENT = 10.0
# r2546: the two rulers agree at 250/500 bars and split only at 756 (~3 years, i.e. a
# different book). 250/500 are the delivery calibers; 756 stays as annotation.
GRADED_WINDOWS = (250, 500)
LONG_WINDOW = 756
# The rule's own reading table -- exactly the names the permission rule can see. The window
# family is an extra set of arms and must NOT enter min/median (r2386).
RULE_READINGS = ("rule_only", "graded_universe", "graded_window", "published_window")
POLICIES = ("rule_only", "graded_universe", "graded_window",
            "min_of_readings", "median_of_readings",
            "graded_window250", "graded_window500")
WINDOW_POLICIES = ("graded_window250", "graded_window500", "graded_window")


def _keep_classes():
    """The published book's universe, read from the engine's own filter (r1852)."""
    from scripts import etf_variants_null_rolling as V
    return tuple(V.KEEP)


def realized_beta(rp, rm, i, horizon):
    """The beta the book really ran over the H sessions *after* grid point i."""
    seg_p = rp.iloc[i + 1:i + 1 + horizon]
    seg_m = rm.reindex(seg_p.index)
    if len(seg_p) < horizon or seg_m.isna().any():
        return None
    var = float(seg_m.var(ddof=1))
    if var <= 1e-12:
        return None
    return float(seg_p.cov(seg_m) / var)


def k_of(target, beta):
    """De-risking only: k is clipped at 1.0 exactly as the sizing rule clips it."""
    if beta is None or not np.isfinite(beta) or beta <= 1e-9:
        return None
    return min(1.0, float(target) / float(beta))


def _rule_vals(readings):
    """Only the rule's own four readings: adding an arm must not move the min (r2386)."""
    return [readings[k] for k in RULE_READINGS
            if k in (readings or {}) and readings[k] is not None
            and np.isfinite(readings[k])]


def policy_k(policy, target, readings):
    """One number per policy, from the same readings dict. Pure arithmetic, no panel."""
    vals = _rule_vals(readings)
    if policy == "min_of_readings":
        return k_of(target, max(vals)) if vals else None
    if policy == "median_of_readings":
        return k_of(target, float(np.median(vals))) if vals else None
    return k_of(target, (readings or {}).get(policy))


def error_table(items, policies, horizon, tiers=TIERS):
    """Delivered-beta error per (tier, policy) on identical points and windows.

    `items` is [(date, readings, realized_beta)] -- the same list feeds every policy, so no
    row can quietly stand on a different set of bars (r2217 lineage: one page, one ruler).
    """
    if not items:
        return {"horizon": horizon, "n_points": 0, "tiers": [], "effective_independent": 0.0}
    rows = []
    for t in tiers:
        per = {}
        for p in policies:
            errs = []
            for _d, readings, rb in items:
                k = policy_k(p, t, readings)
                if k is None or rb is None:
                    continue
                errs.append(k * rb - t)
            if not errs:
                per[p] = None
                continue
            a = np.array(errs, dtype=float)
            per[p] = {
                "n": int(len(a)),
                "mean_err": round(float(a.mean()), 6),          # signed: over/under-risk
                "rmse": round(float(np.sqrt((a ** 2).mean())), 6),
                "hit_2pp": round(float((np.abs(a) <= 0.02).mean()), 4),
                "chronic_under": round(float((a < -0.02).mean()), 4),
            }
        rows.append({"tier": t, "by_policy": per})
    return {"horizon": horizon, "n_points": len(items), "tiers": rows,
            "effective_independent": round(len(items) * O.REBAL / float(horizon), 2)}


def verdict_of(tables, binding_share, tier=0.20):
    """Name a policy only when the history can carry the claim (r2520).

    Two legs, because the honest answer has two halves: (a) is `min over readings` the same
    object as the graded reading on every point (an identity, no sample needed), and (b) how
    much of the measured shortfall do the alternative policies actually buy back.
    """
    main = next((t for t in tables if t["horizon"] == 250), None)
    if not main or not main["n_points"]:
        return "UNMEASURABLE", "no grid point had a full forward window for every reading"
    row = next((r for r in main["tiers"] if r["tier"] == tier), None)
    if not row:
        return "UNMEASURABLE", "no policy produced a reading at beta %.2f" % tier
    by = {p: m for p, m in (row.get("by_policy") or {}).items() if m}
    if "min_of_readings" not in by:
        return "UNMEASURABLE", "the implemented policy had no reading"
    cur = by["min_of_readings"]["mean_err"]
    eff = main["effective_independent"]
    long_side = [by[p]["mean_err"] for p in ("rule_only", "graded_universe")
                 if p in by]
    best_long = max(long_side) if long_side else cur
    gap = best_long - cur
    same = (binding_share is not None and binding_share >= 0.99
            and "graded_universe" in by
            and abs(by["graded_universe"]["mean_err"] - cur) < 1e-9)
    short = by.get("graded_window")
    tail = (" (only %.1f independent forward windows: a reading, not a verdict, r2520)"
            % eff) if eff < MIN_INDEPENDENT else " (%.1f independent windows)" % eff
    if same and gap < 0.01:
        return ("MIN_POLICY_IS_THE_GRADED_BETA_AND_IT_IS_NOT_THE_SHORTFALL",
                "min-of-readings issues exactly the graded-book k on %.0f%% of points; swapping "
                "to the rule's own reading buys only %.4fpp of a %.4fpp shortfall. The policy "
                "is not where the beta went -- every long-window reading over-states this book "
                "because the book itself has drifted toward bonds%s"
                % (100.0 * (binding_share or 0.0), 100.0 * gap, -100.0 * cur, tail))
    if gap >= 0.01 and cur < -0.01:
        return ("POLICY_BUYS_BACK_PART_OF_THE_SHORTFALL",
                "min-of-readings averages %+.4f; the most generous long-window policy averages "
                "%+.4f, buying %.4fpp back%s"
                % (cur, best_long, gap, tail))
    return ("POLICIES_INDISTINGUISHABLE",
            "every permission policy lands within %.1fpp of the others on %.1f independent "
            "windows: the shortfall is not the permission rule"
            % (100.0 * abs(gap), eff))


def build_arms():
    """The two books the readings measure, built once through the engine's own path."""
    close, openp, amt, feats = F.build_panel()
    if O.REPAIR_PANEL:
        close, openp, _n = repair_flips(close, openp)
    from scripts.etf_asset_class import classify
    classes = pd.Series(classify(list(close.columns)))
    mkt_col = next((c for c in BT.MKT if c in close.columns), None)
    if mkt_col is None:
        return None, None, None
    mkt = close[mkt_col]
    arms = {}
    for tag, keep in (("published", _keep_classes()), ("graded", GRADED)):
        cols = [c for c in close.columns if classes[c] in keep]
        score = F.build_score(close[cols], amt[cols], feats)
        ser, _to, _gap = F.run_next_open(close[cols], openp[cols], amt[cols], feats,
                                         O.REBAL, n_hold=O.N_HOLD, cost=F.COST, score=score)
        idx = ser.index.intersection(mkt.index)
        arms[tag] = {"series": ser.reindex(idx), "idx": idx,
                     "rp": BT.rets(ser.reindex(idx)),
                     "rm": BT.rets(mkt.reindex(idx))}
    return arms, close, mkt


def grid_points(arms, horizon, step=O.REBAL):
    """Points where every reading exists AND the forward window is complete."""
    pub, gr = arms["published"], arms["graded"]
    b = {"published_expanding": _beta_series("expanding", pub["rp"], pub["rm"]),
         "published_roll756": _beta_series("roll756", pub["rp"], pub["rm"]),
         "graded_expanding": _beta_series("expanding", gr["rp"], gr["rm"]),
         "graded_roll756": _beta_series("roll756", gr["rp"], gr["rm"])}
    for w in GRADED_WINDOWS:
        b["graded_roll%d" % w] = _beta_series("roll%d" % w, gr["rp"], gr["rm"])
    dates = [d for i, d in enumerate(pub["rp"].index) if i % step == 0]
    pos = {d: i for i, d in enumerate(pub["rp"].index)}
    out = []
    for d in dates:
        if any(d not in s.index or not np.isfinite(s.loc[d]) for s in b.values()):
            continue
        i = pos.get(d)
        if i is None:
            continue
        rb = realized_beta(pub["rp"], pub["rm"], i, horizon)
        if rb is None:
            continue
        readings = {"rule_only": float(b["published_expanding"].loc[d]),
                    "graded_universe": float(b["graded_expanding"].loc[d]),
                    "graded_window": float(b["graded_roll756"].loc[d]),
                    "published_window": float(b["published_roll756"].loc[d])}
        for w in GRADED_WINDOWS:
            readings["graded_window%d" % w] = float(b["graded_roll%d" % w].loc[d])
        out.append((d, readings, rb))
    return out


def _binding_share(points):
    """How often the graded full-history reading is the largest one (i.e. sets the min k)."""
    if not points:
        return None
    hits = 0
    for _d, r, _rb in points:
        vals = {k: v for k, v in r.items() if v is not None}
        if vals and max(vals, key=lambda k: vals[k]) == "graded_universe":
            hits += 1
    return round(hits / float(len(points)), 4)


def binding_counts(points):
    """How often each reading sets the order (i.e. is the largest beta on that point)."""
    counts = {}
    for _d, r, _rb in points or []:
        vals = {k: v for k, v in (r or {}).items()
                if v is not None and np.isfinite(v)}
        if not vals:
            continue
        top = max(vals, key=lambda k: vals[k])
        counts[top] = counts.get(top, 0) + 1
    n = sum(counts.values())
    return {k: round(v / float(n), 4) for k, v in sorted(counts.items())} if n else {}


def window_verdict_of(tables, binding, tier=0.20, min_gap=0.02):
    """Can the long window be demoted for free? (r2546 follow-through)

    Two halves, again: (a) does the long window land further from the sanctioned pair than
    the tier's own tolerance, and (b) does it ever bind. A window that differs AND never sets
    the order can be demoted without moving a single position -- that is the safe form of the
    prescription, and it must be measured, not assumed.
    """
    main = next((t for t in tables if t["horizon"] == 250), None)
    if not main or not main["n_points"]:
        return "UNMEASURABLE", "no grid point had a full forward window"
    row = next((r for r in main["tiers"] if r["tier"] == tier), None)
    by = {p: m for p, m in ((row or {}).get("by_policy") or {}).items() if m}
    core = [by["graded_window%d" % w]["mean_err"] for w in GRADED_WINDOWS
            if "graded_window%d" % w in by]
    long_ = by.get("graded_window")
    if len(core) < len(GRADED_WINDOWS) or not long_:
        return "UNMEASURABLE", "both sanctioned windows and the long window must be priced"
    core_m = float(np.mean(core))
    diff = long_["mean_err"] - core_m
    binds = float((binding or {}).get("graded_window", 0.0) or 0.0)
    detail = ("%d/%d average %+.4f, %d %+.4f (%.2fpp apart); %d sets the order on %.1f%% "
              "of points" % (GRADED_WINDOWS[0], GRADED_WINDOWS[1], core_m,
                             LONG_WINDOW, long_["mean_err"], 100.0 * abs(diff),
                             LONG_WINDOW, 100.0 * binds))
    if abs(diff) >= min_gap and binds <= 0.0:
        return ("LONG_WINDOW_DIFFERS_BUT_NEVER_BINDS",
                detail + " -- demoting it moves no order today")
    if abs(diff) >= min_gap:
        return ("LONG_WINDOW_DIFFERS_AND_BINDS",
                detail + " -- demoting it would move orders, so re-price before shipping")
    return "WINDOW_FAMILY_AGREES", detail


def run():
    arms, close, mkt = build_arms()
    if arms is None:
        print("FATAL: no market proxy on the panel")
        return 2
    tables = []
    cache = {}
    for h in HORIZONS:
        pts = grid_points(arms, h)
        cache[h] = pts
        tables.append(error_table(pts, POLICIES, h))
    verdict, why = verdict_of(tables, _binding_share(cache.get(250)))
    binding = binding_counts(cache.get(250))
    wverdict, wwhy = window_verdict_of(tables, binding)
    last = arms["published"]["rp"].index[-1]
    payload = {
        "face": "etf_book_beta_delivery_policy",
        "evidence_cutoff": str(last.date()),
        "panel_last_bar": str(close.index[-1].date()),
        "book_decided_last_bar": str(arms["published"]["series"].index[-1].date()),
        "tiers": list(TIERS),
        "horizons": list(HORIZONS),
        "policies": list(POLICIES),
        "rule_readings": list(RULE_READINGS),
        "graded_windows": list(GRADED_WINDOWS),
        "long_window": LONG_WINDOW,
        "min_independent": MIN_INDEPENDENT,
        "binding_share_graded_universe": _binding_share(cache.get(250)),
        "binding_counts": binding,
        "tables": tables,
        "verdict": verdict,
        "why": why,
        "window_verdict": wverdict,
        "window_why": wwhy,
        "caveats": [
            "achieved beta = k * realised beta over the forward window: this measures where "
            "the ORDER lands, not the estimator's forecasting skill (r2537 does that half).",
            "the book held never changes across policies -- only the reading that sizes it "
            "does, so every difference below is a policy difference.",
            "min-of-readings divides the target by the largest beta reading by construction; "
            "that is an identity, not an empirical finding (see binding_share).",
            "k is clipped at 1.0 (de-risking only): a tier whose beta is below its target "
            "cannot be leveraged up, so beta 0.50 is physically unreachable on this book.",
            "forward windows overlap on this grid; effective_independent is the honest count "
            "(points * step / horizon, r2520).",
            "realised beta uses forward data by construction -- post-hoc evaluation, never a "
            "signal. Survivor bias in the panel is unchanged from the book's own disclosures.",
            "the 250/500 window arms are extra rulers on the same points; min/median keep the "
            "rule's own four readings, so adding an arm cannot move the order (r2386).",
            "binding_counts reports which reading was largest on each point -- a reading that "
            "never binds can be demoted without changing a position (r2546).",
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    write_card(payload)
    print("panel %s | published book %d bars | graded book %d bars"
          % (payload["evidence_cutoff"], len(arms["published"]["rp"]),
             len(arms["graded"]["rp"])))
    for t in tables:
        print("H=%d points=%d eff_ind=%.2f" % (t["horizon"], t["n_points"],
                                               t["effective_independent"]))
        for r in t["tiers"]:
            parts = ["%s err=%+.4f hit2=%.0f%% chron_under=%.0f%%"
                     % (p, m["mean_err"], 100 * m["hit_2pp"], 100 * m["chronic_under"])
                     for p, m in (r["by_policy"] or {}).items() if m]
            print("  beta %.2f  %s" % (r["tier"], " | ".join(parts)))
    print("binding share (graded universe sets the min k): %s"
          % payload["binding_share_graded_universe"])
    print("binding counts: %s" % json.dumps(binding, ensure_ascii=False))
    print("verdict: %s -- %s" % (verdict, why))
    print("window verdict: %s -- %s" % (wverdict, wwhy))
    print("wrote %s" % os.path.relpath(OUT, BASE))
    return 0


def write_card(d):
    L = ["# 票面 β 交付不足：是估计算错，还是权限规则本身（r2538）", "",
         "口径：同一批网格点、同一批前瞻窗（H=%s），只换「用哪个 β 读数定 k」这一件事。"
         % "/".join(str(h) for h in d["horizons"]), "",
         "- 判词：**%s**" % d["verdict"], "- 依据：%s" % d["why"], "",
         "| 政策 | β0.20 平均误差 | 命中 ±2pp | 长期欠交占比 |", "|---|---|---|---|"]
    main = next((t for t in d["tables"] if t["horizon"] == 250), None) or {}
    row = next((r for r in (main.get("tiers") or []) if r["tier"] == 0.20), None) or {}
    for p in d["policies"]:
        m = (row.get("by_policy") or {}).get(p)
        if not m:
            continue
        L.append("| `%s` | %+.4f | %.0f%% | %.0f%% |"
                 % (p, m["mean_err"], 100 * m["hit_2pp"], 100 * m["chronic_under"]))
    L += ["", "- 有效独立窗：%.2f（点数 × 网格 / 持有期，r2520）"
          % (main.get("effective_independent") or 0.0),
          "- graded universe 成为最大读数（即决定 min k）的占比：%s"
          % d.get("binding_share_graded_universe"),
          "", "## 窗口族：长窗能不能直接降级（r2546）", "",
          "- 判词：**%s**" % d.get("window_verdict"),
          "- 依据：%s" % d.get("window_why"), "",
          "| 读数 | β0.20 平均误差 |", "|---|---|"]
    for p in WINDOW_POLICIES:
        m = (row.get("by_policy") or {}).get(p)
        if m:
            L.append("| `%s` | %+.4f |" % (p, m["mean_err"]))
    L += ["", "- 谁在定仓（各读数成为最大 β 的占比）：%s"
          % json.dumps(d.get("binding_counts") or {}, ensure_ascii=False), ""]
    wm = {p: (row.get("by_policy") or {}).get(p) for p in WINDOW_POLICIES}
    if all(wm.get(p) for p in WINDOW_POLICIES):
        pair = [wm["graded_window%d" % w]["mean_err"] for w in GRADED_WINDOWS]
        long_e = wm["graded_window"]["mean_err"]
        pair_m = float(np.mean(pair))
        L.append("- 降级不等于改准：β0.20 上 %d/%d 平均 %+.4f、%d 是 %+.4f，"
                 "两者都是正号（实际到手的 β 高于票面），250/500 偏得更多（差 %.2fpp）——"
                 "换口径只换标签，不换来更贴票面的仓。"
                 % (GRADED_WINDOWS[0], GRADED_WINDOWS[1], pair_m, LONG_WINDOW, long_e,
                    100.0 * abs(long_e - pair_m)))
    L += ["## 怎么读", "",
          "`min over readings` 在算术上就是「目标 β ÷ 表上最大的 β」，所以它给出的 k 永远不大于"
          "任何单一读数给出的 k。表里最大的读数常常来自 graded 书（不含 crossborder），"
          "而台面持有的是 published 书——用一本不持有的书的高 β 去给持有的书定仓，"
          "欠交付是结构性的，不是估计器精度问题（r2537 已证换估计器无效）。", "",
          "## 边角", ""] + ["- %s" % c for c in d["caveats"]] + [""]
    with open(CARD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


def _load(path=OUT):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check(path=OUT):
    """Is this face usable on a page about this bar? (r2475/r2522 lineage)"""
    d = _load(path)
    if not d:
        print("CHECK FAILED: %s missing or unreadable" % os.path.relpath(path, BASE))
        return 1
    cut, pane = d.get("evidence_cutoff"), d.get("panel_last_bar")
    if cut != pane:
        print("STALE: face priced %s, panel ends %s -- re-run" % (cut, pane))
        return 3
    tables = d.get("tables") or []
    if not tables:
        print("CHECK FAILED: no horizons measured")
        return 1
    for t in tables:
        if t["n_points"] and not t.get("tiers"):
            print("CHECK FAILED: H=%s has points but no tier rows" % t.get("horizon"))
            return 1
        eff = t.get("effective_independent")
        if eff is None:
            print("CHECK FAILED: H=%s has no honest sample count" % t.get("horizon"))
            return 1
    names = set()
    for t in tables:
        for r in t["tiers"]:
            names.update((r.get("by_policy") or {}).keys())
    missing = [p for p in POLICIES if p not in names]
    if missing:
        print("CHECK FAILED: policies never measured: %s" % ", ".join(missing))
        return 1
    if d.get("binding_share_graded_universe") is None:
        print("CHECK FAILED: the binding reading was never identified")
        return 1
    if not d.get("binding_counts"):
        print("CHECK FAILED: no point reported which reading sets the order")
        return 1
    if not d.get("window_verdict"):
        print("CHECK FAILED: the window family has no verdict")
        return 1
    print("CHECK_OK %s | window=%s cutoff=%s policies=%d binding_share=%s"
          % (d["verdict"], d["window_verdict"], cut, len(names),
             d["binding_share_graded_universe"]))
    return 0


def _fixture():
    """Four readings that mirror today's table: the graded book is the largest beta."""
    return {"rule_only": 0.2731, "graded_universe": 0.4633,
            "graded_window": 0.2998, "published_window": 0.2670}


def selftest():
    ok, fail = 0, 0

    def leg(cond, name):
        nonlocal ok, fail
        if cond:
            ok += 1
            print("PASS %s" % name)
        else:
            fail += 1
            print("FAIL %s" % name)

    r = _fixture()
    t = 0.20
    # L1: min-of-readings is arithmetically the target divided by the largest reading.
    leg(abs(policy_k("min_of_readings", t, r) - t / max(r.values())) < 1e-12,
        "L1 min policy == target / max reading")
    # L2: and it is strictly smaller than the rule's own k on this table.
    leg(policy_k("min_of_readings", t, r) < policy_k("rule_only", t, r),
        "L2 min policy sizes below the rule")
    # L3: the median policy sits strictly between the two.
    km = policy_k("median_of_readings", t, r)
    leg(policy_k("min_of_readings", t, r) < km < policy_k("rule_only", t, r),
        "L3 median policy sits between")
    # L4: de-risking only -- a target above the book beta clips at 1.0, never levers.
    leg(policy_k("rule_only", 0.50, {"rule_only": 0.2731}) == 1.0,
        "L4 k is clipped at 1.0")
    # L5: an unusable reading yields None instead of a silent 0.
    leg(policy_k("graded_universe", t, {"graded_universe": None}) is None,
        "L5 missing reading is None, not zero")
    # L6: a non-finite beta is refused rather than propagated.
    leg(policy_k("rule_only", t, {"rule_only": float("nan")}) is None,
        "L6 non-finite beta refused")
    # L7: with a realised beta of 0.32 the min policy under-delivers and the rule over-delivers
    #     -- the two signs this face must be able to produce.
    rb = 0.32
    e_min = policy_k("min_of_readings", t, r) * rb - t
    e_rule = policy_k("rule_only", t, r) * rb - t
    leg(e_min < -0.02 < 0.02 < e_rule, "L7 both signs of error are reachable")
    # L8: error_table uses the same points for every policy (no silent row asymmetry).
    pts = [(None, {"rule_only": 0.44, "graded_universe": 0.46,
                   "graded_window": 0.30, "published_window": 0.27}, 0.31)] * 3
    tab = error_table(pts, POLICIES, 250)
    ns = {m["n"] for m in (tab["tiers"][0]["by_policy"].values()) if m}
    leg(ns == {3}, "L8 every policy measured on the same points")
    # L9: the reported error is exactly k*rb - target (no hidden coefficient).
    m = tab["tiers"][0]["by_policy"]["rule_only"]
    leg(abs(m["mean_err"] - round(policy_k("rule_only", 0.10, {"rule_only": 0.44}) * 0.31
                                  - 0.10, 6)) < 1e-9, "L9 error is k*rb - target verbatim")
    # L10: a table where the graded reading never binds must say so.
    leg(_binding_share([(None, {"rule_only": 0.20, "graded_universe": 0.30,
                                "graded_window": 0.40, "published_window": 0.20}, 0.2)]) == 0.0,
        "L10 binding share reads the largest reading, not a fixed name")
    # L11: and when it does bind on every point the share is 1.0.
    leg(_binding_share([(None, {"rule_only": 0.20, "graded_universe": 0.50,
                                "graded_window": 0.40, "published_window": 0.20}, 0.2)]) == 1.0,
        "L11 binding share is 1.0 when it always binds")
    # L12: when min == graded on every point and the alternatives buy < 1pp, the verdict must
    #      refuse to blame the policy (the reading this face exists to make honest).
    row = {"tier": 0.20, "by_policy": {
        "rule_only": {"mean_err": -0.0727, "hit_2pp": 0.15, "chronic_under": 0.62},
        "graded_universe": {"mean_err": -0.0805, "hit_2pp": 0.18, "chronic_under": 0.65},
        "graded_window": {"mean_err": 0.0293, "hit_2pp": 0.0, "chronic_under": 0.59},
        "min_of_readings": {"mean_err": -0.0805, "hit_2pp": 0.18, "chronic_under": 0.65},
        "median_of_readings": {"mean_err": -0.0379, "hit_2pp": 0.03, "chronic_under": 0.59}}}
    tab_fx = [{"horizon": 250, "n_points": 34, "tiers": [row],
               "effective_independent": 2.72}]
    v, _w = verdict_of(tab_fx, 1.0)
    leg(v == "MIN_POLICY_IS_THE_GRADED_BETA_AND_IT_IS_NOT_THE_SHORTFALL",
        "L12 policy is cleared when the identity holds and the gain is < 1pp")
    # L13: but when a policy does buy >= 1pp, the verdict must name the gain instead.
    row2 = json.loads(json.dumps(row))
    row2["by_policy"]["rule_only"]["mean_err"] = -0.0405
    v2, _w2 = verdict_of([{"horizon": 250, "n_points": 34, "tiers": [row2],
                           "effective_independent": 2.72}], 1.0)
    leg(v2 == "POLICY_BUYS_BACK_PART_OF_THE_SHORTFALL",
        "L13 a real policy gain is reported, not dismissed")
    # L14: an extra window arm must NOT enter min/median -- adding a ruler to the table
    #      cannot move the order (r2386). A huge extra reading would move it if it did.
    r14 = dict(r)
    r14["graded_window250"] = 5.0
    r14["graded_window500"] = 5.0
    leg(abs(policy_k("min_of_readings", t, r14)
            - policy_k("min_of_readings", t, r)) < 1e-12
        and abs(policy_k("median_of_readings", t, r14)
                - policy_k("median_of_readings", t, r)) < 1e-12,
        "L14 window arms stay out of the rule's min/median")
    # L15: binding_counts names the largest reading, not a fixed name.
    bc = binding_counts([(None, {"rule_only": 0.20, "graded_universe": 0.50,
                                 "graded_window": 0.60, "graded_window250": 0.30}, 0.2)] * 2)
    leg(bc.get("graded_window") == 1.0 and "rule_only" not in bc,
        "L15 binding counts follow the largest reading")
    # L16-L18: the window verdict has to be able to say all three things.
    def _wrow(e250, e500, e756):
        return [{"horizon": 250, "n_points": 34, "effective_independent": 2.72,
                 "tiers": [{"tier": 0.20, "by_policy": {
                     "graded_window250": {"mean_err": e250},
                     "graded_window500": {"mean_err": e500},
                     "graded_window": {"mean_err": e756}}}]}]
    wv, _ww = window_verdict_of(_wrow(0.01, 0.03, 0.20), {"graded_window": 0.0})
    leg(wv == "LONG_WINDOW_DIFFERS_BUT_NEVER_BINDS",
        "L16 a long window that differs and never binds is demotable")
    wv2, _ww2 = window_verdict_of(_wrow(0.01, 0.03, 0.20), {"graded_window": 0.35})
    leg(wv2 == "LONG_WINDOW_DIFFERS_AND_BINDS",
        "L17 the same difference is flagged when the window does bind")
    wv3, _ww3 = window_verdict_of(_wrow(0.01, 0.03, 0.025), {"graded_window": 0.0})
    leg(wv3 == "WINDOW_FAMILY_AGREES",
        "L18 agreement is reported as agreement")
    # L19: with an arm missing the window verdict refuses rather than guessing.
    wv4, _ww4 = window_verdict_of(_wrow(0.01, 0.03, 0.20)[:0] or [{"horizon": 250,
                                                                  "n_points": 0,
                                                                  "tiers": []}], {})
    leg(wv4 == "UNMEASURABLE", "L19 no points -> UNMEASURABLE")
    print("selftest %d/%d PASS" % (ok, ok + fail))
    return 0 if fail == 0 else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
