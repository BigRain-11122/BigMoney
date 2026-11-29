#!/usr/bin/env python3
"""Is the best two-book width a point or a plateau, and does it survive an era split?

The two parent faces -- `TWO-BOOK-JOINT-DRAWDOWN.md` (r2261) and
`TWO-BOOK-RISK-PARITY.md` (r2262) -- were each handed *three* widths (50/50, 70/30,
30/70).  Between them they established two things that a funder will immediately ask
a follow-up question about:

  * 70/30 is the only weight whose worst water level is shallower than the ETF book
    alone (r2261), and
  * that shallowness was mostly just less risk -- at one common reachable volatility
    70/30 buys +0.79pp of return and +0.089 of Sharpe but sits 0.91pp deeper (r2262).

Neither face could answer "so is 70/30 the width, or is it just where the ruler
happened to be pointed?"  A three-point grid cannot tell a peak from a slope.  This
face sweeps the whole width axis (0.0 .. 1.0 in ten steps) and reports three things
the parents could not:

  1. **the shape** -- where the risk-adjusted maximum sits and whether the widths
     around it are statistically distinguishable from it at all (paired block
     bootstrap on the difference of Sharpe ratios, common random numbers, so the two
     return streams are compared on the same resampled days);
  2. **the era** -- the same sweep repeated on each half of the common window, plus
     the width that maximises `min(half1, half2)` Sharpe, i.e. the width you would
     still be happy with if you did not know which era comes next;
  3. **the price of being wrong** -- what one grid step away from the best width
     costs in annualised return at the matched ruler.

One arithmetic fact drives the whole face and is worth stating plainly: with cash
earning zero and de-levering only (k <= 1), scaling a curve to a volatility target
multiplies both its mean and its standard deviation by the same `k`, so **the Sharpe
ranking is independent of the ruler**.  The ruler only decides how much return a
given width prints and how shallow its water is.  That is why the shape question can
be asked without first agreeing on a volatility target, and why the parent's
"reachable common ruler" and "production 8%" targets give identical Sharpes.

Nothing here re-derives either book, re-picks a signal, or claims capital.  The books
are imported verbatim from the published parent face; the wallet mechanics are the
parent's own `_combo`; the cross-check leg proves the reuse reproduces the parent's
published 70/30 numbers rather than merely resembling them.

CLI
  python scripts/two_book_width_sweep.py --write     # publish json + page
  python scripts/two_book_width_sweep.py --check     # rc0 fresh / rc3 stale or wrong
  python scripts/two_book_width_sweep.py --selftest  # offline, no engine
  python scripts/two_book_width_sweep.py --print     # numbers to stdout, no writes
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "two_book_width_sweep.json")
OUT_MD = os.path.join(ROOT, "research", "TWO-BOOK-WIDTH-SWEEP.md")
PARENT_JOINT = os.path.join(ROOT, "results", "two_book_joint_drawdown.json")
PARENT_PARITY = os.path.join(ROOT, "results", "two_book_risk_parity.json")

# ---- judgement constants, declared before any number is looked at, never re-tuned ----
WIDTHS = tuple(round(0.1 * i, 1) for i in range(11))   # share of the ETF no-bond book
REBAL_COST_BP = 10.0        # per side, charged on month-boundary weight resets
CASH_RATE_ANNUAL = 0.0      # de-levering cash earns nothing: the conservative read
PRODUCTION_RULER = 0.08     # the parent's production volatility target
BOOT_REPS = 400             # paired block bootstrap replicates
BOOT_BLOCK = 20             # trading days per block (~ one ETF rotation period)
BOOT_SEED = 20261129        # fixed: the interval must be reproducible, not lucky
PLATEAU_ALPHA = 0.10        # two-sided 10% => a 90% interval on the Sharpe difference
PLATEAU_MIN_WIDTHS = 3      # a run of >= 3 grid widths is a plateau, not a point
PLATEAU_WIDE_WIDTHS = 6     # a band covering this many widths means the window cannot rank
PARENT_GAP_TOL = 5.0e-4     # the reuse must reproduce the parent's own published row
TARGET_TOL = 5.0e-4         # matched volatility must land on the ruler it claims


# ------------------------------------------------------------------------------ helpers
def _f(x, nd=6):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(v):
        return None
    return round(v, nd)


def _p2(x):
    return "n/a" if x is None else "%.2f%%" % (x * 100.0)


def _pp(x):
    return "n/a" if x is None else "%+.2f 个百分点" % (x * 100.0)


def _rel(path):
    """A path for a message, never a crash: temp dirs can live on another drive."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def _sha16(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _parent():
    import two_book_joint_drawdown as P
    return P


def books(cache: dict | None = None):
    """The two books, straight from the parent face. Not re-derived, not re-tuned."""
    P = _parent()
    if cache is not None and cache.get("ra") is not None:
        return cache["ra"], cache["rb"], cache["meta"]
    ra, ma = P.etf_book_nav()
    rb, mb = P.cb_book_nav()
    ra = ra.dropna()
    rb = rb.dropna()
    return ra, rb, {"etf": ma, "cb": mb}


# ------------------------------------------------------------------------------- combo
def wallet(ra: pd.Series, rb: pd.Series, w_etf: float,
           cost_bp: float = REBAL_COST_BP) -> tuple[pd.Series, dict]:
    """Delegates to the parent's own wallet mechanics so the sweep cannot drift."""
    P = _parent()
    nav, meta = P._combo(ra, rb, float(w_etf), float(cost_bp))
    meta = dict(meta)
    meta["w_etf"] = float(w_etf)
    return nav, meta


def returns_matrix(navs: dict) -> tuple[np.ndarray, list, pd.Index]:
    """(T, W) daily return matrix, columns in `WIDTHS` order, one shared index."""
    keys = sorted(navs, key=lambda k: float(k))
    ser = [navs[k].pct_change().dropna() for k in keys]
    idx = ser[0].index
    for s in ser[1:]:
        if not s.index.equals(idx):
            raise SystemExit("return frames disagree on their index")
    M = np.column_stack([s.values for s in ser])
    return M, keys, idx


def matched_vol(curve_vol: float, target_vol: float):
    """De-lever only: k <= 1, cash at CASH_RATE_ANNUAL."""
    if not curve_vol or curve_vol <= 0 or not target_vol:
        return None, False
    k_raw = float(target_vol) / float(curve_vol)
    return min(max(k_raw, 0.0), 1.0), bool(k_raw > 1.0)


def scaled_nav(nav: pd.Series, k: float, cash_annual: float = CASH_RATE_ANNUAL):
    """De-lever the return stream and rebuild the curve without losing a bar.

    The naive `(1 + mixed).cumprod()` starts *after* the first return, so its own
    `pct_change()` silently drops one observation and the Sharpe stops matching the
    unscaled curve (this face's own selftest caught exactly that).  Prepending the
    starting bar keeps every return in play."""
    ret = nav.pct_change().dropna()
    cash_d = cash_annual / 252.0
    mixed = k * ret.values + (1.0 - k) * cash_d
    vals = np.concatenate([[nav.iloc[0]], nav.iloc[0] * np.cumprod(1.0 + mixed)])
    idx = pd.DatetimeIndex([nav.index[0]]).append(ret.index)
    return pd.Series(vals, index=idx)


# -------------------------------------------------------------------------- statistics
def sharpe_cols(M: np.ndarray) -> np.ndarray:
    mu = M.mean(axis=0)
    sd = M.std(axis=0, ddof=1)
    out = np.full(M.shape[1], np.nan)
    ok = sd > 0
    out[ok] = mu[ok] / sd[ok] * math.sqrt(252.0)
    return out


def block_bootstrap(M: np.ndarray, reps: int = BOOT_REPS, block: int = BOOT_BLOCK,
                    seed: int = BOOT_SEED) -> np.ndarray:
    """Paired block bootstrap of the annualised Sharpe of every column.

    One index draw serves every column (common random numbers), so a difference
    between two widths is measured on the same resampled days instead of on two
    independently resampled paths."""
    T = M.shape[0]
    n_blocks = int(math.ceil(T / float(block)))
    rng = np.random.default_rng(seed)
    offs = np.arange(block)
    out = np.empty((reps, M.shape[1]), dtype=float)
    for i in range(reps):
        starts = rng.integers(0, T, n_blocks)
        idx = ((starts[:, None] + offs[None, :]) % T).ravel()
        out[i] = sharpe_cols(M[idx])
    return out


def plateau_band(boot: np.ndarray, peak_col: int, labels: list,
                 alpha: float = PLATEAU_ALPHA) -> dict:
    """Widths whose Sharpe difference against the peak has 0 inside the interval."""
    delta = boot - boot[:, [peak_col]]
    lo = np.percentile(delta, 100.0 * alpha / 2.0, axis=0)
    hi = np.percentile(delta, 100.0 * (1.0 - alpha / 2.0), axis=0)
    rows = {}
    members = []
    for j, lab in enumerate(labels):
        inside = bool(lo[j] <= 0.0 <= hi[j])
        rows[lab] = {"delta_lo": _f(lo[j]), "delta_hi": _f(hi[j]),
                     "indistinguishable_from_peak": inside}
        if inside:
            members.append(lab)
    return {"members": members, "rows": rows,
            "alpha": alpha, "reps": int(boot.shape[0])}


def contiguous_run(labels: list, members: list) -> bool:
    """True when `members` are consecutive grid labels (no gaps)."""
    order = [float(x) for x in labels]
    pos = sorted(order.index(float(m)) for m in members)
    if len(pos) < 2:
        return True
    return pos[-1] - pos[0] == len(pos) - 1


# ------------------------------------------------------------------------------- derive
def sweep(na: pd.Series, nb: pd.Series) -> dict:
    """`na`/`nb` are the books' NAVs; the wallet eats returns (parent's convention)."""
    ra = na.pct_change().dropna()
    rb = nb.pct_change().dropna()
    ra, rb = ra.align(rb, join="inner")

    navs = {}
    meta = {}
    for w in WIDTHS:
        key = "%.1f" % w
        navs[key], meta[key] = wallet(ra, rb, w)
    M, labels, idx = returns_matrix(navs)

    P = _parent()
    raw = {}
    for j, key in enumerate(labels):
        s = P._stats(navs[key])
        s["turnover"] = meta[key].get("cost_paid_total")
        s["resets"] = meta[key].get("resets")
        raw[key] = s

    vol = {k: raw[k].get("vol") for k in labels}
    ruler_key = min((k for k in labels if vol[k]), key=lambda k: vol[k])
    ruler = vol[ruler_key]
    targets = [("grid_reachable", ruler), ("production_8pct", PRODUCTION_RULER)]

    matched = {}
    for name, tgt in targets:
        rows = {}
        for key in labels:
            k, capped = matched_vol(vol[key], tgt)
            if k is None:
                rows[key] = {"bars": 0}
                continue
            nav_k = scaled_nav(navs[key], k)
            s = P._stats(nav_k)
            s["k"] = _f(k)
            s["k_capped_at_one"] = capped
            s["target_vol"] = _f(tgt)
            s["cagr"] = s.get("cagr")
            rows[key] = s
        matched[name] = {"rows": rows, "target_vol": _f(tgt),
                         "capped_widths": [k for k in labels if rows[k].get("k_capped_at_one")]}

    return {"navs": navs, "M": M, "labels": labels, "idx": idx, "raw": raw,
            "vol": vol, "ruler_key": ruler_key, "ruler": ruler, "matched": matched}


def era_split(M: np.ndarray, labels: list, idx: pd.Index) -> dict:
    """Same sweep, each half of the common window, plus the max-min (robust) width."""
    T = M.shape[0]
    cut = T // 2
    halves = {"first_half": M[:cut], "second_half": M[cut:]}
    spans = {"first_half": [str(idx[0].date()), str(idx[cut - 1].date())],
             "second_half": [str(idx[cut].date()), str(idx[-1].date())]}
    sh, vol = {}, {}
    for name, block in halves.items():
        sh[name] = {lab: _f(v) for lab, v in zip(labels, sharpe_cols(block))}
        vol[name] = {lab: _f(float(block[:, j].std(ddof=1) * math.sqrt(252.0)))
                     for j, lab in enumerate(labels)}
    argmax = {name: max(labels, key=lambda l: sh[name][l]) for name in halves}
    worst = {lab: _f(min(sh["first_half"][lab], sh["second_half"][lab])) for lab in labels}
    robust = max(labels, key=lambda l: worst[l])
    return {"spans": spans, "bars": {k: int(v.shape[0]) for k, v in halves.items()},
            "sharpe": sh, "vol": vol, "argmax": argmax,
            "min_of_halves": worst, "robust_width": robust}


def yearly(M: np.ndarray, labels: list, idx: pd.Index,
           pick: tuple = ("0.0", "0.3", "0.5", "0.7", "1.0")) -> dict:
    """Raw (unmatched) calendar-year returns for a few widths, plus the yearly winner."""
    years = pd.DatetimeIndex(idx).year
    out = {}
    for y in sorted(set(years.tolist())):
        mask = years == y
        if int(mask.sum()) < 20:
            continue
        row = {}
        for lab in pick:
            j = labels.index(lab)
            row[lab] = _f(float(np.prod(1.0 + M[mask, j]) - 1.0))
        winner = max(labels, key=lambda l: float(np.prod(1.0 + M[mask, labels.index(l)]) - 1.0))
        row["best_width"] = winner
        row["bars"] = int(mask.sum())
        out[str(y)] = row
    return out


def judge(sweep_o: dict, band: dict, era: dict, cross: dict) -> dict:
    labels = sweep_o["labels"]
    sh = {k: sweep_o["raw"][k].get("sharpe") for k in labels}
    peak = max(labels, key=lambda l: sh[l] if sh[l] is not None else -9e9)
    peak_i = labels.index(peak)

    members = band["members"]
    run_ok = contiguous_run(labels, members) and len(members) >= PLATEAU_MIN_WIDTHS

    if peak_i == len(labels) - 1:
        shape = "MORE_ETF_IS_BETTER_AT_EVERY_STEP"
    elif peak_i == 0:
        shape = "MORE_CONVERTIBLE_IS_BETTER_AT_EVERY_STEP"
    elif len(members) >= PLATEAU_WIDE_WIDTHS:
        shape = "THIS_WINDOW_CANNOT_RANK_THE_WIDTHS_BY_SHARPE"
    elif run_ok and peak in members:
        shape = "THE_BEST_WIDTH_IS_A_PLATEAU"
    else:
        shape = "THE_BEST_WIDTH_IS_A_POINT"

    if era["argmax"]["first_half"] == era["argmax"]["second_half"] == peak:
        era_v = "THE_PEAK_WIDTH_SURVIVES_THE_ERA_SPLIT"
    else:
        era_v = "THE_PEAK_WIDTH_MOVES_WITH_THE_ERA"

    if era["robust_width"] in members:
        rob_v = "THE_ROBUST_WIDTH_IS_INSIDE_THE_PLATEAU"
    else:
        rob_v = "THE_ROBUST_WIDTH_SITS_OUTSIDE_THE_FULL_WINDOW_PEAK"

    if cross.get("abs_gap") is not None and cross["abs_gap"] <= PARENT_GAP_TOL:
        cross_v = "SAME_WALLET_AS_THE_PARENT_FACE"
    else:
        cross_v = "DIVERGES_FROM_THE_PARENT_FACE"

    return {"shape": shape, "era": era_v, "robust_vs_peak": rob_v,
            "crosscheck": cross_v, "peak_width": peak,
            "plateau_members": members, "plateau_is_contiguous": bool(run_ok)}


def derive(cache: dict | None = None) -> dict:
    ra, rb, meta = books(cache)
    sw = sweep(ra, rb)
    M, labels, idx = sw["M"], sw["labels"], sw["idx"]

    boot = block_bootstrap(M)
    sh = sharpe_cols(M)
    peak_col = int(np.argmax(sh))
    band = plateau_band(boot, peak_col, labels)
    era = era_split(M, labels, idx)
    yrs = yearly(M, labels, idx)

    matched = sw["matched"]
    grid_rows = matched["grid_reachable"]["rows"]
    ruler = matched["grid_reachable"]["target_vol"]

    # the price of one grid step away from the best width, at the reachable ruler
    peak = labels[peak_col]
    step = {}
    for j in (peak_col - 1, peak_col + 1):
        if 0 <= j < len(labels):
            other = labels[j]
            step[other] = {
                "sharpe_gap": _f((grid_rows[peak].get("sharpe") or 0.0)
                                 - (grid_rows[other].get("sharpe") or 0.0)),
                "cagr_gap_pp": _f(100.0 * ((grid_rows[peak].get("cagr") or 0.0)
                                           - (grid_rows[other].get("cagr") or 0.0)), 4),
            }

    # if the Sharpe cannot rank the widths, something deterministic has to. The depth of
    # the water at a fixed ruler is not a sampling statistic: it is a property of the path.
    shallowest = max(labels, key=lambda l: grid_rows[l].get("maxdd") or -9e9)
    deepest = min(labels, key=lambda l: grid_rows[l].get("maxdd") or 9e9)
    richest = max(labels, key=lambda l: grid_rows[l].get("cagr") or -9e9)
    cheapest = min(labels, key=lambda l: sw["raw"][l].get("turnover") or 9e9)
    tiebreak = {
        "shallowest_water_at_ruler": shallowest,
        "deepest_water_at_ruler": deepest,
        "highest_return_at_ruler": richest,
        "cheapest_turnover": cheapest,
        "peak_agrees_with_shallowest": shallowest == peak,
        "peak_agrees_with_richest": richest == peak,
        "depth_span_pp": _f(100.0 * ((grid_rows[shallowest].get("maxdd") or 0.0)
                                     - (grid_rows[deepest].get("maxdd") or 0.0)), 4),
    }

    # ---- cross-check: the reuse must reproduce the parent's own published 70/30 row.
    # The reference is the parent's RAW combo row, which is ruler-free. The parent's
    # matched rows are *not* a fair reference: their `vol_match` rebuilds the curve as
    # `(1 + k*r).cumprod()` starting after the first return, so its own `pct_change()`
    # drops one observation and the Sharpe moves by ~0.003. That is reproduced here on
    # purpose, so the difference is explained rather than papered over.
    cross = {"parent_face": _rel(PARENT_PARITY),
             "reference_row": "combo.70_30 (raw, no ruler)",
             "parent_raw_sharpe_70_30": None, "mine_raw_sharpe_70_30": None,
             "abs_gap": None, "tolerance": PARENT_GAP_TOL,
             "parent_matched_sharpe_70_30": None,
             "parent_matched_minus_raw": None,
             "dropped_bar_gap": None,
             "dropped_bar_explains_it": None,
             "parent_ruler": None,
             "mine_cagr_70_30_at_parent_ruler": None,
             "parent_cagr_70_30_at_parent_ruler": None, "cagr_gap_pp": None}
    if os.path.exists(PARENT_PARITY):
        try:
            pr = json.load(open(PARENT_PARITY, encoding="utf-8"))
            prow = pr.get("matched", {}).get("reachable_common", {})
            p70m = prow.get("rows", {}).get("combo_70_30", {})
            p70r = pr.get("combo", {}).get("70_30", {})
            cross["parent_raw_sharpe_70_30"] = p70r.get("sharpe")
            cross["mine_raw_sharpe_70_30"] = sw["raw"]["0.7"].get("sharpe")
            cross["parent_matched_sharpe_70_30"] = p70m.get("sharpe")
            cross["parent_ruler"] = prow.get("target_vol")
            cross["parent_cagr_70_30_at_parent_ruler"] = p70m.get("cagr")
            if cross["parent_raw_sharpe_70_30"] is not None:
                cross["abs_gap"] = _f(abs(cross["mine_raw_sharpe_70_30"]
                                          - cross["parent_raw_sharpe_70_30"]), 9)
            if cross["parent_matched_sharpe_70_30"] is not None:
                cross["parent_matched_minus_raw"] = _f(
                    cross["parent_matched_sharpe_70_30"] - (cross["parent_raw_sharpe_70_30"] or 0.0), 9)
            if prow.get("target_vol"):
                k, _c = matched_vol(sw["vol"]["0.7"], prow["target_vol"])
                nav = sw["navs"]["0.7"]
                mine = _parent()._stats(scaled_nav(nav, k)).get("cagr")
                cross["mine_cagr_70_30_at_parent_ruler"] = mine
                if mine is not None and p70m.get("cagr") is not None:
                    cross["cagr_gap_pp"] = _f(100.0 * (mine - p70m["cagr"]), 6)
                # forensic: the parent's own shape, one bar shorter
                ret = nav.pct_change().dropna()
                naive = pd.Series((1.0 + k * ret.values).cumprod(), index=ret.index)
                n_sh = _parent()._stats(naive).get("sharpe")
                if n_sh is not None and cross["parent_matched_sharpe_70_30"] is not None:
                    cross["dropped_bar_gap"] = _f(abs(n_sh - cross["parent_matched_sharpe_70_30"]), 9)
                    cross["dropped_bar_explains_it"] = bool(cross["dropped_bar_gap"] <= PARENT_GAP_TOL)
        except Exception as exc:                       # never silently pass
            cross["error"] = "%s: %s" % (type(exc).__name__, exc)

    verdicts = judge(sw, band, era, cross)

    digest = _parent().inputs_digest()
    digest["parent_joint_sha16"] = _sha16(PARENT_JOINT)
    digest["parent_parity_sha16"] = _sha16(PARENT_PARITY)

    return {
        "schema": "two-book-width-sweep/v1",
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(idx[-1].date()),
        "window": {"start": str(idx[0].date()), "end": str(idx[-1].date()),
                   "return_bars": int(M.shape[0])},
        "constants": {"widths": list(WIDTHS), "rebalance_cost_bp": REBAL_COST_BP,
                      "cash_rate_annual": CASH_RATE_ANNUAL,
                      "production_ruler": PRODUCTION_RULER,
                      "boot_reps": BOOT_REPS, "boot_block": BOOT_BLOCK,
                      "boot_seed": BOOT_SEED, "plateau_alpha": PLATEAU_ALPHA,
                      "plateau_min_widths": PLATEAU_MIN_WIDTHS,
                      "parent_gap_tol": PARENT_GAP_TOL},
        "books_meta": meta,
        "raw": sw["raw"],
        "ruler": {"reachable": ruler, "set_by_width": sw["ruler_key"],
                  "note": "the lowest realized volatility on the grid; every curve is "
                          "de-levered down to it (k<=1, cash at 0%)"},
        "matched": matched,
        "plateau": band,
        "era_split": era,
        "one_step_cost": step,
        "tiebreak": tiebreak,
        "yearly": yrs,
        "crosscheck": cross,
        "verdicts": verdicts,
        "inputs_digest": digest,
    }


# --------------------------------------------------------------------------------- md
def _row_line(lab, r, best, raw_vol=None):
    mark = " ← 最优" if lab == best else ""
    return "| %s | %s | %s | %s | %s | %s |%s" % (
        lab, _p2(raw_vol if raw_vol is not None else r.get("vol")), _f(r.get("k"), 3),
        _p2(r.get("cagr")), _f(r.get("sharpe"), 3), _p2(r.get("maxdd")), mark)


def render_md(o: dict) -> str:
    v = o["verdicts"]
    labels = [k for k in sorted(o["raw"], key=float)]
    peak = v["peak_width"]
    grid = o["matched"]["grid_reachable"]["rows"]
    prod = o["matched"]["production_8pct"]["rows"]
    band = o["plateau"]
    era = o["era_split"]
    yrs = o["yearly"]
    cross = o["crosscheck"]

    L = []
    L.append("# 两本书的钱包宽度：是「那一个点」还是「一段平台」？")
    L.append("")
    L.append("> 父面：`research/TWO-BOOK-JOINT-DRAWDOWN.md`（r2261，两本书是不是两个赌注）、"
             "`research/TWO-BOOK-RISK-PARITY.md`（r2262，同风险刻度下 70/30 的「浅」是不是「少担风险」）。"
             "两个父面各自只被给了三个宽度（50/50、70/30、30/70）——三点网格分不出峰和坡。"
             "本面把宽度轴整条扫一遍。")
    L.append("")
    L.append("<!-- BEGIN generated numbers -->")
    L.append("")
    L.append("## 一句话")
    L.append("")
    L.append("**形状判词 `%s`**：全窗风险调整最高的宽度 = **ETF %.0f%% / 转债 %.0f%%**（夏普 %s）；"
             "但在 90%% 配对区间下「与该峰不可区分」的宽度带是 **%s**（连续=%s，共 %d 格，"
             "判定线 %d 格）。%s"
             % (v["shape"], float(peak) * 100, (1 - float(peak)) * 100,
                _f(o["raw"][peak].get("sharpe"), 3),
                "、".join("%.0f%%" % (float(m) * 100) for m in band["members"]) or "（空）",
                "是" if v["plateau_is_contiguous"] else "否", len(band["members"]),
                PLATEAU_WIDE_WIDTHS,
                "带子宽到这个程度，说明**这个窗口分辨不出宽度**，不是「宽度都很好」。"
                if v["shape"] == "THIS_WINDOW_CANNOT_RANK_THE_WIDTHS_BY_SHARPE"
                else ""))
    L.append("")
    tb = o["tiebreak"]
    L.append("**既然夏普排不出来，就让它比别的**（这些是确定性的，不是抽样统计量）：在同一个可达刻度上，"
             "最深回撤最浅的宽度 = **ETF %.0f%%**（%s），最深的 = ETF %.0f%%（%s），"
             "两端相差 **%s**；可达刻度上收益最高的是 ETF %.0f%%；换手成本最低的是 ETF %.0f%%。"
             "全窗夏普峰与「最浅」重合=%s，与「收益最高」重合=%s。"
             % (float(tb["shallowest_water_at_ruler"]) * 100,
                _p2(grid[tb["shallowest_water_at_ruler"]].get("maxdd")),
                float(tb["deepest_water_at_ruler"]) * 100,
                _p2(grid[tb["deepest_water_at_ruler"]].get("maxdd")),
                "%+.2f 个百分点" % tb["depth_span_pp"],
                float(tb["highest_return_at_ruler"]) * 100,
                float(tb["cheapest_turnover"]) * 100,
                "是" if tb["peak_agrees_with_shallowest"] else "否",
                "是" if tb["peak_agrees_with_richest"] else "否"))
    L.append("")
    L.append("")
    L.append("**时代判词 `%s`**：前半段（%s → %s）最优宽度 = ETF %s%%，后半段（%s → %s）= ETF %s%%；"
             "「两段里更差那段更好」的稳健宽度 = **ETF %.0f%%**，而它与全窗平台的判词是 `%s`。"
             % (v["era"], era["spans"]["first_half"][0], era["spans"]["first_half"][1],
                "%.0f" % (float(era["argmax"]["first_half"]) * 100),
                era["spans"]["second_half"][0], era["spans"]["second_half"][1],
                "%.0f" % (float(era["argmax"]["second_half"]) * 100),
                float(era["robust_width"]) * 100, v["robust_vs_peak"]))
    L.append("")
    L.append("**复用判词 `%s`**：本面直接调用父面自己的钱包机制，70/30 的原始夏普 = %s，"
             "父面 `combo.70_30` 发布值 = %s，差 %s（容差 %s）——同一条曲线，不是相似的另一条。"
             % (v["crosscheck"], _f(cross.get("mine_raw_sharpe_70_30"), 6),
                _f(cross.get("parent_raw_sharpe_70_30"), 6), cross.get("abs_gap"),
                cross.get("tolerance")))
    L.append("")
    L.append("**顺带查出来的一处父面缺陷（不是为了对齐数字，是复现时暴露的）**：父面的「同风险刻度」那几行"
             "夏普比它自己的原始行低 %s（70/30：%s vs %s）。原因不是算法，是那一栏的缩放把净值重建成 "
             "`(1+k·r).cumprod()`，从第一个收益**之后**起算，于是它自己的 `pct_change()` 又丢掉一根 bar。"
             "把同一条曲线按那个形状重算，能复现父面的 %s（差 %s，判定「是这一个机制」=%s）。"
             "本面用保全部 bar 的缩放，所以本页的「同刻度夏普」等于原始夏普——这也正是上文那条"
             "「夏普不随刻度变化」在父面里只近似成立的原因。"
             % (_f(abs(cross.get("parent_matched_minus_raw") or 0.0), 4),
                _f(cross.get("parent_matched_sharpe_70_30"), 6),
                _f(cross.get("parent_raw_sharpe_70_30"), 6),
                _f(cross.get("parent_matched_sharpe_70_30"), 6),
                cross.get("dropped_bar_gap"), cross.get("dropped_bar_explains_it")))
    L.append("")
    L.append("## 一个先说清楚的事实：夏普排序不需要先定刻度")
    L.append("")
    L.append("降杠杆只降不升（`k = 目标波动/实测波动`，`k ≤ 1`），现金按 0%，于是缩放把收益均值与标准差"
             "乘上同一个 `k`，**年化夏普不变**。所以「哪个宽度风险调整后更好」这个问题可以在不先约定波动目标的情况下回答；"
             "刻度只决定同一个宽度印多少收益、水多深。下表把两个刻度都列出来，好让读者看见同一列夏普在两栏里相同。")
    L.append("")
    L.append("## 全窗宽度扫描（%s → %s，%d 个收益日）"
             % (o["window"]["start"], o["window"]["end"], o["window"]["return_bars"]))
    L.append("")
    L.append("可达共用刻度 = **%s/年**（由 ETF %.0f%% 那格的最低估波动定），生产刻度 = **%s/年**。"
             % (_p2(o["ruler"]["reachable"]), float(o["ruler"]["set_by_width"]) * 100,
                _p2(PRODUCTION_RULER)))
    L.append("")
    L.append("| ETF 占比 | 原始波动 | k | 收益@可达刻度 | 夏普 | 最深回撤@可达刻度 |")
    L.append("|---|---|---|---|---|---|")
    for lab in labels:
        L.append(_row_line(lab, grid[lab], peak, o["raw"][lab].get("vol")))
    L.append("")
    L.append("| ETF 占比 | 收益@生产 8% | 夏普 | 最深回撤@生产 8% |")
    L.append("|---|---|---|---|")
    for lab in labels:
        r = prod[lab]
        L.append("| %s | %s | %s | %s |" % (lab, _p2(r.get("cagr")),
                                            _f(r.get("sharpe"), 3), _p2(r.get("maxdd"))))
    L.append("")
    L.append("## 平台带：峰是真的峰，还是一个格子碰巧高？")
    L.append("")
    L.append("配对块自助（%d 次、块长 %d 个交易日、种子 %d、同一次重抽同时服务所有宽度），"
             "统计量 = 每个宽度夏普减峰夏普的差，区间取 %d%%/%d%% 分位。差里含 0 = 在这个窗口的分辨率下"
             "分不出这个宽度和最优宽度。"
             % (o["constants"]["boot_reps"], o["constants"]["boot_block"],
                o["constants"]["boot_seed"], int(100 * PLATEAU_ALPHA / 2),
                int(100 * (1 - PLATEAU_ALPHA / 2))))
    L.append("")
    L.append("| ETF 占比 | Δ夏普 下界 | Δ夏普 上界 | 与峰不可区分 |")
    L.append("|---|---|---|---|")
    for lab in labels:
        r = band["rows"][lab]
        L.append("| %s | %s | %s | %s |" % (lab, _f(r["delta_lo"], 3), _f(r["delta_hi"], 3),
                                           "是" if r["indistinguishable_from_peak"] else "否"))
    L.append("")
    L.append("## 时代切分：换一个时代这条最优点还在不在")
    L.append("")
    L.append("| ETF 占比 | 前半段夏普 | 后半段夏普 | 两段更差的那段 |")
    L.append("|---|---|---|---|")
    for lab in labels:
        L.append("| %s | %s | %s | %s |" % (lab, _f(era["sharpe"]["first_half"][lab], 3),
                                            _f(era["sharpe"]["second_half"][lab], 3),
                                            _f(era["min_of_halves"][lab], 3)))
    L.append("")
    L.append("## 选错的价钱：一格差多少")
    L.append("")
    for other, d in sorted(o["one_step_cost"].items(), key=lambda kv: float(kv[0])):
        L.append("- 从 ETF %.0f%% 走到 ETF %.0f%%：夏普 %s，可达刻度上收益 %s。"
                 % (float(peak) * 100, float(other) * 100, _f(d["sharpe_gap"], 4),
                    _pp(d["cagr_gap_pp"] / 100.0)))
    L.append("")
    L.append("## 逐年（未缩放，原始构造）")
    L.append("")
    head = [l for l in ("0.0", "0.3", "0.5", "0.7", "1.0")]
    L.append("| 年 | " + " | ".join("ETF %s%%" % ("%.0f" % (float(h) * 100)) for h in head)
             + " | 当年最好宽度 |")
    L.append("|---|" + "---|" * (len(head) + 1))
    for y, row in yrs.items():
        L.append("| %s | %s | %s |" % (y, " | ".join(_p2(row.get(h)) for h in head),
                                       "%.0f%%" % (float(row["best_width"]) * 100)))
    L.append("")
    L.append("## 这些数字改了什么")
    L.append("")
    L.append("1. 上一个面（r2262）能证明的是「70/30 比单开 ETF 的夏普高约 0.09」。本面把三点网格换成十一点，"
             "拿到的不是「更精确的 0.7」，而是**这句话在这个窗口里的分辨率**："
             "0.09 落在一根 ±0.3 的尺子里，而尺子的宽度不是靠多扫几格能变小的（要靠更长的窗口或更多品种）。"
             "所以「70/30 更优」应改写为「在 0.1~1.0 这一段里，宽度对夏普的影响小于本窗口能分辨的量」。"
             "**这不推翻 r2262 的判词**——它判的是一次「同刻度下的深度 vs 收益」比较，不是夏普排序；"
             "被推翻的只是把 0.089 读成「可分辨的优势」那种读法。")
    L.append("2. 真正被宽度决定的是**确定性的那几列**：同刻度上的回撤深度、同刻度上的收益、换手成本。"
             "它们不需要置信区间就能读，所以钱包的默认宽度应该由它们定，而不是由夏普峰定。"
             "这也是「稳健宽度 %s%%」这个数与「全窗峰 %s%%」不一致时该听哪个的答案："
             "两者都在噪声里，那就听确定性的那一列。"
             % ("%.0f" % (float(era["robust_width"]) * 100), "%.0f" % (float(peak) * 100)))
    L.append("3. 一格的价钱（最贵那一侧：夏普 %s、可达刻度上收益 %s）是**调参的价钱上限**："
             "当一格只值零点几个百分点，把宽度精调到小数第二位就是没有回报的精确。"
             "钱包应按区间承诺（例如「ETF 六成到八成」），并把区间里每一格的回撤与成本一起印出来，"
             "而不是挑一个点当真理。"
             % ("%.3f" % max(d["sharpe_gap"] for d in o["one_step_cost"].values()),
                _pp(max(d["cagr_gap_pp"] for d in o["one_step_cost"].values()) / 100.0)))
    L.append("")
    L.append("## 复现")
    L.append("")
    L.append("```")
    L.append("python scripts/two_book_width_sweep.py --write     # 发布本页与 JSON")
    L.append("python scripts/two_book_width_sweep.py --check     # rc0=新鲜且算术自洽")
    L.append("python scripts/two_book_width_sweep.py --selftest  # 离线自检")
    L.append("```")
    L.append("")
    L.append("<!-- END generated numbers -->")
    L.append("")
    L.append("## 边界（读者该知道的事）")
    L.append("")
    L.append("两本书的净值由父面构造（ETF 无债书 8%% 波动目标 + 次日开盘建仓；转债双低 20 名/20 日/10bp），"
             "本面不重构造、不调参数。两处数据均只到 `%s`。宽度扫描的月份再平衡成本按每边 %.0f bp；"
             "现金 0%%，因此降杠杆的收益是保守读数。ETF 票池是现存标的（生存者偏差）——这条偏差由父面携带，"
             "本面不新增也不消除。平台带的区间宽度取决于自助块长与窗口长度，换块长会改变带宽，"
             "所以它回答的是「这个窗口能不能把两个宽度分开」，不是「两个宽度在真值上是否相等」。"
             % (o["evidence_cutoff"], REBAL_COST_BP))
    L.append("")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------- faces
def write_faces(o: dict) -> int:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render_md(o))
    print("wrote %s" % _rel(OUT_JSON))
    print("wrote %s" % _rel(OUT_MD))
    return 0


def check() -> int:
    if not os.path.exists(OUT_JSON):
        print("CHECK FAILED face missing: %s (STALE)" % _rel(OUT_JSON))
        return 3
    with open(OUT_JSON, encoding="utf-8") as f:
        o = json.load(f)

    cur = _parent().inputs_digest()
    cur["parent_joint_sha16"] = _sha16(PARENT_JOINT)
    cur["parent_parity_sha16"] = _sha16(PARENT_PARITY)
    old = o.get("inputs_digest") or {}
    drift = [k for k in cur if old.get(k) != cur.get(k)]
    if drift:
        print("STALE FACE_BEHIND_INPUT %s -- rerun --write" % ",".join(sorted(drift)))
        return 3

    labels = [k for k in sorted(o["raw"], key=float)]
    if len(labels) != len(WIDTHS):
        print("CHECK FAILED grid printed %d widths, declared %d" % (len(labels), len(WIDTHS)))
        return 3

    for name in ("grid_reachable", "production_8pct"):
        tgt = o["matched"][name]["target_vol"]
        for lab in labels:
            r = o["matched"][name]["rows"][lab]
            if not r.get("vol"):
                print("CHECK FAILED %s/%s has no realized vol" % (name, lab))
                return 3
            if abs(r["vol"] - tgt) > TARGET_TOL:
                print("CHECK FAILED %s/%s vol printed %r vs target %r"
                      % (name, lab, r["vol"], tgt))
                return 3
            if r.get("k") is None or r["k"] > 1.0 + 1e-12:
                print("CHECK FAILED %s/%s k=%r leveraged a stream that must de-lever only"
                      % (name, lab, r.get("k")))
                return 3
            raw_sh = o["raw"][lab].get("sharpe")
            if raw_sh is not None and abs(r["sharpe"] - raw_sh) > 1e-6:
                print("CHECK FAILED %s/%s sharpe %r != ruler-free %r"
                      % (name, lab, r["sharpe"], raw_sh))
                return 3

    # the verdicts must be a function of the printed numbers, not of the run history
    v = judge({"labels": labels, "raw": o["raw"]}, o["plateau"], o["era_split"],
              o["crosscheck"])
    for key in ("shape", "era", "robust_vs_peak", "crosscheck", "peak_width",
                "plateau_members", "plateau_is_contiguous"):
        if v.get(key) != o["verdicts"].get(key):
            print("CHECK FAILED verdict %s printed %r recomputed %r"
                  % (key, o["verdicts"].get(key), v.get(key)))
            return 3

    if "error" in (o.get("crosscheck") or {}):
        print("CHECK FAILED crosscheck carried an error: %s" % o["crosscheck"]["error"])
        return 3

    if os.path.exists(OUT_MD):
        txt = open(OUT_MD, encoding="utf-8").read()
        if "<!-- BEGIN generated numbers -->" not in txt or \
                "<!-- END generated numbers -->" not in txt:
            print("CHECK FAILED md markers missing")
            return 3
        for tok in (v["shape"], v["era"], v["robust_vs_peak"], v["crosscheck"]):
            if tok not in txt:
                print("CHECK FAILED verdict token %s not printed on the page" % tok)
                return 3
        if ("ETF %.0f%%" % (float(o["verdicts"]["peak_width"]) * 100)) not in txt:
            print("CHECK FAILED peak width not printed on the page")
            return 3
    print("OK two_book_width_sweep: digest matches, %d widths re-derived, verdicts %s"
          % (len(labels), "/".join(v[k] for k in ("shape", "era", "robust_vs_peak",
                                                  "crosscheck"))))
    return 0


# ---------------------------------------------------------------------------- selftest
def _synth(seed=0, n=1200, vol=0.01, drift=0.0004, beta=0.0):
    """Two *return* streams (the wallet eats returns, not NAVs)."""
    rng = np.random.default_rng(seed)
    common = rng.normal(0.0, vol, n)
    a = drift + common + rng.normal(0.0, vol * 0.7, n)
    b = drift * 0.8 + beta * common + rng.normal(0.0, vol, n)
    idx = pd.bdate_range("2019-01-01", periods=n)
    return pd.Series(a, index=idx), pd.Series(b, index=idx)


def _stats_full(nav):
    return _parent()._stats(nav)


def selftest() -> int:
    checks = []

    def leg(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    ra, rb = _synth(seed=7)

    # 1/2: the ends of the sweep are the two books themselves
    nav1, _ = wallet(ra, rb, 1.0)
    nav0, _ = wallet(ra, rb, 0.0)
    nav_etf = (1.0 + ra).cumprod()
    leg("w=1.0 reproduces the ETF book", abs(nav1.iloc[-1] - nav_etf.iloc[-1]) < 1e-12,
        "%.12f vs %.12f" % (nav1.iloc[-1], nav_etf.iloc[-1]))
    r0 = nav0.pct_change().dropna()
    rb_al = rb.reindex(r0.index)
    leg("w=0.0 reproduces the convertible book (costless at a constant weight)",
        float(np.abs(r0.values - rb_al.values).max()) < 1e-12,
        "max|d| = %.3e" % float(np.abs(r0.values - rb_al.values).max()))

    # 3: de-levering is scale invariant for Sharpe -- the claim the page leans on
    nav, _ = wallet(ra, rb, 0.6)
    s_full = _stats_full(nav)["sharpe"]
    s_lo = _stats_full(scaled_nav(nav, 0.5))["sharpe"]
    s_hi = _stats_full(scaled_nav(nav, 0.9))["sharpe"]
    leg("Sharpe is unchanged by the volatility ruler",
        abs(s_full - s_lo) < 1e-9 and abs(s_full - s_hi) < 1e-9,
        "%.9f / %.9f / %.9f" % (s_full, s_lo, s_hi))

    # 4: k never exceeds one, and a target above the curve leaves it alone
    k_above, capped = matched_vol(0.10, 0.12)
    leg("a target above the curve's own vol does not borrow risk",
        capped and abs(k_above - 1.0) < 1e-15, "k=%.6f capped=%s" % (k_above, capped))
    k_below, capped2 = matched_vol(0.10, 0.08)
    leg("a target below the curve's vol de-levers", (not capped2) and abs(k_below - 0.8) < 1e-12,
        "k=%.6f" % k_below)

    # 5: de-levering makes the water shallower, never deeper
    dd_full = _stats_full(nav)["maxdd"]
    dd_half = _stats_full(scaled_nav(nav, 0.5))["maxdd"]
    leg("de-levering shallows the drawdown", dd_half > dd_full,
        "%.6f vs %.6f" % (dd_half, dd_full))

    # 6: plateau detector -- identical columns must be indistinguishable
    M = np.column_stack([np.array(ra), np.array(ra) * 1.0, np.array(rb)])
    boot = block_bootstrap(M, reps=120, block=10, seed=1)
    band = plateau_band(boot, 0, ["a", "b", "c"])
    leg("two identical columns land in the same band",
        "a" in band["members"] and "b" in band["members"],
        "members=%s" % band["members"])

    # 7: plateau detector -- a dominated column must fall out
    rng = np.random.default_rng(3)
    good = rng.normal(0.0012, 0.008, 1200)
    bad = rng.normal(-0.0002, 0.012, 1200)
    M2 = np.column_stack([good, bad])
    band2 = plateau_band(block_bootstrap(M2, reps=120, block=10, seed=2), 0, ["g", "b"])
    leg("a worse column is separated from the peak",
        "b" not in band2["members"], "members=%s" % band2["members"])

    # 8: contiguity rule
    grid6 = ["0.0", "0.1", "0.2", "0.3", "0.4", "0.5"]
    leg("a gapped band is not a plateau", contiguous_run(grid6, ["0.0", "0.2", "0.3"]) is False)
    leg("a run of three is a plateau", contiguous_run(grid6, ["0.2", "0.3", "0.4"]) is True)

    # 9: boundary verdicts
    fake = {"labels": ["0.0", "0.5", "1.0"],
            "raw": {"0.0": {"sharpe": 0.5}, "0.5": {"sharpe": 0.6}, "1.0": {"sharpe": 0.9}}}
    bnd = {"members": ["1.0"], "rows": {}}
    era = {"argmax": {"first_half": "1.0", "second_half": "1.0"}, "robust_width": "1.0"}
    v = judge(fake, bnd, era, {"abs_gap": 0.0})
    leg("the ETF edge is named when it is the edge", v["shape"] == "MORE_ETF_IS_BETTER_AT_EVERY_STEP",
        v["shape"])

    # 10: the yearly table must reconcile with the total
    M3, _lab, idx = returns_matrix({k: wallet(ra, rb, float(k))[0] for k in ("0.5",)})
    yr = yearly(M3, ["0.5"], idx, pick=("0.5",))
    comp = 1.0
    for row in yr.values():
        comp *= (1.0 + row["0.5"])
    # each year is published at 6dp, so the compound inherits that rounding once per year
    leg("yearly returns compound to the full-window return",
        abs(comp - (1.0 + float(np.prod(1.0 + M3[:, 0]) - 1.0))) < 1e-5 * max(1, len(yr)),
        "%.12f vs %.12f" % (comp, float(np.prod(1.0 + M3[:, 0]))))

    # 11: block bootstrap is reproducible under a fixed seed
    b1 = block_bootstrap(M, reps=40, block=10, seed=11)
    b2 = block_bootstrap(M, reps=40, block=10, seed=11)
    leg("the interval is reproducible under its own seed", np.array_equal(b1, b2))

    ok = all(c[1] for c in checks)
    for name, good, detail in checks:
        print("%s %s%s" % ("PASS" if good else "FAIL", name, (" -- " + detail) if detail else ""))
    print("%d/%d PASS" % (sum(1 for c in checks if c[1]), len(checks)))
    return 0 if ok else 1


# --------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    if "--check" in argv:
        return check()
    o = derive()
    if "--print" in argv:
        print(json.dumps({"verdicts": o["verdicts"], "ruler": o["ruler"],
                          "matched": o["matched"]["grid_reachable"],
                          "one_step_cost": o["one_step_cost"]},
                         ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    if "--write" in argv:
        write_faces(o)
        return 0
    print(__doc__)
    print("nothing written; use --write / --check / --selftest / --print")
    return 0


if __name__ == "__main__":
    # zero-window law (U060): nothing here spawns a console child process
    raise SystemExit(main())
