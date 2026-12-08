#!/usr/bin/env python
"""three_book_breadth -- how many independent bets are the three books really?

r2605 measured the breadth INSIDE one book: the ETF robustness grid's "18 positive
cells" are nine books printed twice (n_eff 1.284 at the daily level).  The company
publishes three capital books, so the next question a risk budget actually cares
about is the same one one level up: do the three books add up to three bets, or does
the "three books" story collapse the same way?

This face measures it on the SAME common window and the SAME published series that
`three_book_wallet` uses -- it imports that module's loaders and never re-derives a
book:

  * eigenvalue participation ratio of the daily correlation matrix
        PR = (sum l_i)^2 / sum l_i^2        -> 1 = one bet, 3 = three equal bets
  * the same on monthly returns (84 observations, a coarser ruler)
  * diversification ratio of an equal-risk blend (each book scaled to 8% vol, 1/3
    each): DR = 8% / blend_vol
  * circular block bootstrap CI of PR (block = 20 bars, 2000 draws, fixed seed)
  * 60-day rolling PR (does the breadth hold on every stretch of the window?)
  * per-calendar-year PR
  * stress conditionality: on the ETF book's worst 5% days, what do the convertible
    and carry books do -- a hedge that only works on ordinary days is not a hedge
  * company-level composition: r2605's within-book n_eff (read from its own face,
    never hardcoded) times this face's cross-book PR, under an explicit block
    independence assumption

Offline negative controls live in `selftest`: three iid streams must read ~3 bets,
three copies of one stream must read exactly 1.

Honesty lines this face refuses to bury:
  * PR is a variance-structure summary, not a tail measure.  The stress block is the
    separate answer to "do they fall together when the ETF book bleeds".
  * the three series keep their own published execution lags (etf next-open, cb
    next-close, carry close-to-close); this face does not re-time them.
  * carry is the hedged excess, gross of the hedge leg's cost (parent caliber).
  * the company-level product x*y is an estimate that assumes the three books'
    streams are mutually uncorrelated at the daily level; PR composes
    multiplicatively only under that assumption.
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import numpy as np
import pandas as pd

import three_book_wallet as W

FACE = os.path.join(ROOT, "results", "three_book_breadth.json")
DOC = os.path.join(ROOT, "research", "THREE-BOOK-BREADTH.md")
RESMD = os.path.join(ROOT, "results", "three_book_breadth.md")
SCHEMA = "three-book-breadth/v1"

ORDER = ["etf", "cb", "carry"]
TZ = timezone(timedelta(hours=8))
STRESS_Q = 0.05          # "worst 5% days of the ETF book"
BLOCK = 20               # circular block bootstrap block length, bars
REPS = 2000              # bootstrap draws
SEED = 20261208          # fixed so reruns are byte-identical
ROLL = 60                # rolling PR window, bars
NEAR_THREE = 2.5         # verdict thresholds on the daily PR
ABOUT_TWO = 1.75
STRESS_CORR_LINE = 0.30  # conditional corr above this = hedges co-move in stress


def _now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _plain(o):
    """numpy scalars/arrays -> plain python for json.dump."""
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return _plain(o.tolist())
    return o


# ------------------------------------------------------------------ maths
def corr_matrix(df) -> np.ndarray:
    """Pearson correlation matrix of a DataFrame's columns.  Raises on zero variance:
    a constant series has no correlation, and silently printing NaN would let a
    degenerate book read as 'independent'."""
    a = np.asarray(df, dtype=float)
    if a.ndim == 1:
        a = a[:, None]
    sd = a.std(axis=0, ddof=1)
    if np.any(~np.isfinite(sd)) or np.any(sd <= 0):
        raise ValueError("corr_matrix: a series has zero variance")
    return np.corrcoef(a.T)


def pr_of_values(vals) -> float:
    v = np.asarray(vals, dtype=float)
    s1 = float(v.sum())
    s2 = float((v * v).sum())
    return s1 * s1 / s2 if s2 > 0 else float("nan")


def eigen_of(M: np.ndarray) -> dict:
    v = np.linalg.eigvalsh(np.asarray(M, dtype=float))
    v = np.sort(v)[::-1]
    pr = pr_of_values(v)
    return {
        "values": [round(float(x), 9) for x in v],
        "participation": round(float(pr), 6),
        "first_share": round(float(v[0] / v.sum()), 6),
    }


def monthly_returns(df) -> pd.DataFrame:
    g = (1.0 + df).groupby([df.index.year, df.index.month]).prod() - 1.0
    g.index = g.index.set_names(["year", "month"])
    return g


def bootstrap_pr(df, block=BLOCK, reps=REPS, seed=SEED) -> dict:
    """Circular block bootstrap of the daily PR.  Blocks keep each book's own
    autocorrelation and the within-block cross structure; only the alignment across
    distant blocks is scrambled, which is exactly the null this CI needs."""
    arr = np.asarray(df, dtype=float)
    n = len(arr)
    nb = int(math.ceil(n / block))
    rng = np.random.default_rng(seed)
    prs = np.empty(reps, dtype=float)
    for i in range(reps):
        starts = rng.integers(0, n, nb)
        idx = np.concatenate([np.arange(s, s + block) % n for s in starts])[:n]
        prs[i] = pr_of_values(np.linalg.eigvalsh(np.corrcoef(arr[idx].T)))
    return {
        "block": block,
        "reps": reps,
        "seed": seed,
        "pr_p05": round(float(np.quantile(prs, 0.05)), 4),
        "pr_p50": round(float(np.quantile(prs, 0.50)), 4),
        "pr_p95": round(float(np.quantile(prs, 0.95)), 4),
    }


def rolling_pr(df, win=ROLL) -> dict:
    arr = np.asarray(df, dtype=float)
    out = []
    for i in range(len(arr) - win + 1):
        out.append(pr_of_values(np.linalg.eigvalsh(np.corrcoef(arr[i:i + win].T))))
    s = np.asarray(out, dtype=float)
    return {
        "window": win,
        "samples": int(len(s)),
        "p05": round(float(np.quantile(s, 0.05)), 4),
        "p50": round(float(np.quantile(s, 0.50)), 4),
        "p95": round(float(np.quantile(s, 0.95)), 4),
        "share_pr_ge_2_5": round(float((s >= NEAR_THREE).mean()), 4),
    }


def by_year(df) -> dict:
    out = {}
    for y, g in df.groupby(df.index.year):
        if len(g) < 60:
            continue
        M = corr_matrix(g)
        e = eigen_of(M)
        out[str(int(y))] = {
            "bars": int(len(g)),
            "pr": e["participation"],
            "corr_etf_cb": round(float(M[0, 1]), 4),
            "corr_etf_carry": round(float(M[0, 2]), 4),
            "corr_cb_carry": round(float(M[1, 2]), 4),
        }
    return out


def _cond_corr(sub, a, b):
    x = sub[a].to_numpy(dtype=float)
    y = sub[b].to_numpy(dtype=float)
    sx, sy = x.std(ddof=1), y.std(ddof=1)
    if not np.isfinite(sx) or not np.isfinite(sy) or sx <= 0 or sy <= 0:
        return None
    return round(float(np.corrcoef(x, y)[0, 1]), 4)


def stress_block(df, scaled, q=STRESS_Q) -> dict:
    """Conditional reading on the ETF book's worst `q` days.  Two rulers, because the
    three books are not in the same units:
      * native: etf/cb in bp/day of NAV, carry in index points per lot per day
        (carry's published unit -- printing it as 'bp' would be a unit lie);
      * scaled: every book scaled to the same 8% vol budget, so the numbers are
        comparable risk-normalized %/day.  This is the ruler the verdict uses."""
    etf = df["etf"]
    thr = float(np.quantile(etf.to_numpy(dtype=float), q))
    mask = etf <= thr
    sub = df[mask]
    ssub = scaled[mask]
    n = len(df)
    native_units = {
        "etf": "bp/day (NAV fraction)",
        "cb": "bp/day (NAV fraction)",
        "carry": "index points per lot per day",
    }
    native = {}
    for k in ORDER:
        mult = 1.0 if k == "carry" else 10000.0
        native[k] = {
            "cond": round(float(sub[k].mean()) * mult, 2),
            "uncond": round(float(df[k].mean()) * mult, 2),
        }
    ris = {}
    for k in ORDER:
        ris[k] = {
            "cond_mean_pct": round(float(ssub[k].mean()) * 100.0, 4),
            "cond_median_pct": round(float(ssub[k].median()) * 100.0, 4),
            "uncond_mean_pct": round(float(scaled[k].mean()) * 100.0, 4),
        }
    base = corr_matrix(df)
    cond_corr = {
        "etf_cb": _cond_corr(sub, "etf", "cb"),
        "etf_carry": _cond_corr(sub, "etf", "carry"),
        "cb_carry": _cond_corr(sub, "cb", "carry"),
    }
    win = {k: round(float((sub[k] > 0).mean()), 4) for k in ("cb", "carry")}
    pos = {k: ris[k]["cond_mean_pct"] > 0 for k in ("cb", "carry")}
    if cond_corr["etf_cb"] is not None and (
            cond_corr["etf_cb"] > STRESS_CORR_LINE
            or (cond_corr["etf_carry"] or 0.0) > STRESS_CORR_LINE):
        sv = "HEDGES_CO_MOVE_IN_STRESS"
    elif pos["cb"] and pos["carry"]:
        sv = "HEDGES_LEAN_AGAINST_STRESS"
    elif pos["cb"] or pos["carry"]:
        sv = "HEDGES_MIXED_IN_STRESS"
    else:
        sv = "HEDGES_NEUTRAL_IN_STRESS"
    return {
        "q": q,
        "rule": "ETF daily return <= its %.0f%% quantile" % (q * 100),
        "n_days": int(mask.sum()),
        "n_bars": int(n),
        "threshold_ret": round(thr, 6),
        "native_units": native_units,
        "native": native,
        "scaled_8pct": {
            "units": "%/day at 8% vol (each book scaled to the same risk budget)",
            "by_book": ris,
        },
        "cond_corr": cond_corr,
        "uncond_corr": {
            "etf_cb": round(float(base[0, 1]), 4),
            "etf_carry": round(float(base[0, 2]), 4),
            "cb_carry": round(float(base[1, 2]), 4),
        },
        "hedge_win_pct": win,
        "verdict": sv,
        "verdict_thresholds": {
            "corr_line": STRESS_CORR_LINE,
            "rules": "cond corr(etf,cb) or cond corr(etf,carry) > line -> CO_MOVE; "
                     "else both scaled conditional means > 0 -> LEAN; one of two -> "
                     "MIXED; neither -> NEUTRAL",
        },
    }


def company_breadth(pr: float, cutoff: str) -> dict:
    """Compose the company-level count from r2605's within-book n_eff and this
    face's cross-book PR.  The within-book number is READ from its published face,
    never hardcoded; a missing face or a different cutoff degrades honestly."""
    rel = os.path.join(ROOT, "results", "etf_robust_grid_books.json")
    out = {
        "within_book_n_eff": None,
        "source": "results/etf_robust_grid_books.json",
        "source_cutoff": None,
        "cross_book_bets": round(float(pr), 4),
        "estimate": None,
        "assumption": "block independence: the three books' stream sets are mutually "
                      "uncorrelated at the daily level; PR composes multiplicatively "
                      "only under that assumption",
    }
    try:
        with open(rel, encoding="utf-8") as fh:
            src = json.load(fh)
        n_eff = float(src["independence"]["n_eff"])
        out["within_book_n_eff"] = round(n_eff, 4)
        out["source_cutoff"] = src.get("evidence_cutoff")
        if src.get("evidence_cutoff") == cutoff:
            out["estimate"] = round(n_eff * float(pr), 4)
        else:
            out["note"] = ("source cutoff %s != this cutoff %s: estimate withheld"
                           % (src.get("evidence_cutoff"), cutoff))
    except Exception as exc:  # noqa: BLE001 - degrade honestly, do not fake a number
        out["note"] = "source face unreadable: %s" % exc
    return out


def verdict_of(pr: float) -> str:
    if pr >= NEAR_THREE:
        return "THREE_BOOKS_NEARLY_THREE_BETS"
    if pr >= ABOUT_TWO:
        return "THREE_BOOKS_ABOUT_TWO_BETS"
    return "THREE_BOOKS_ONE_AND_A_BIT"


# ------------------------------------------------------------------ build
def build(write=True, quiet=False):
    series, metas = W.load_books()
    aligned, idx = W.align(series)
    if len(idx) < 500:
        raise SystemExit("three_book_breadth: common window too short (%d bars)" % len(idx))
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    n = len(df)
    cutoff = str(df.index[-1].date())

    M = corr_matrix(df)
    eig = eigen_of(M)
    mdf = monthly_returns(df)
    Mm = corr_matrix(mdf)
    eigm = eigen_of(Mm)

    scaled = {}
    for k in ORDER:
        scaled[k], _ = W.vol_scale(df[k])
    sdf = pd.DataFrame(scaled)[ORDER]
    blend = sdf.mean(axis=1)
    vol_blend = float(W.daily_vol(blend))
    dr = round(float(W.TARGET_VOL) / vol_blend, 4) if vol_blend > 0 else None
    dr_check = (round(float(np.mean([W.daily_vol(sdf[k]) for k in ORDER])) / vol_blend, 4)
                if vol_blend > 0 else None)
    blend_stats = W.stats(blend)

    face = {
        "schema": SCHEMA,
        "face": "three_book_breadth",
        "generated": _now_iso(),
        "evidence_cutoff": cutoff,
        "question": "do the three books add up to three independent bets?",
        "window": {
            "first": str(df.index[0].date()),
            "last": cutoff,
            "bars": int(n),
            "months": int(len(mdf)),
            "why": "intersection of the three books' own published series "
                   "(same window as three_book_wallet)",
        },
        "inputs": {
            k: {
                kk: vv for kk, vv in (metas.get(k) or {}).items()
                if isinstance(vv, (str, int, float, bool)) or vv is None
            } for k in ORDER
        },
        "correlation": {
            "order": ORDER,
            "daily": {"matrix": [[round(float(x), 6) for x in row] for row in M]},
            "monthly": {"matrix": [[round(float(x), 6) for x in row] for row in Mm]},
        },
        "eigen": {"daily": eig, "monthly": eigm},
        "diversification": {
            "caliber": "each book scaled to 8% vol, equal risk weights (1/3 each)",
            "blend_vol_pct": round(vol_blend * 100.0, 4),
            "dr": dr,
            "dr_from_scaled_vols": dr_check,
            "vol_cut_pct": round((1.0 - vol_blend / float(W.TARGET_VOL)) * 100.0, 4),
            "equal_risk_blend_stats": {
                k: blend_stats.get(k) for k in
                ("cagr", "vol", "sharpe", "maxdd", "worst_year", "neg_years")
            },
            "note": "reference point only -- not a wallet; the wallet face owns sizing",
        },
        "bootstrap": bootstrap_pr(df),
        "rolling": rolling_pr(df),
        "by_year": by_year(df),
        "stress": stress_block(df, sdf),
        "company_breadth": company_breadth(eig["participation"], cutoff),
        "verdict": verdict_of(eig["participation"]),
        "provenance": {
            "script": "scripts/three_book_breadth.py",
            "parents": {
                "three_book_wallet": "results/three_book_wallet.json (loaders reused)",
                "etf_robust_grid_books": "results/etf_robust_grid_books.json (n_eff)",
            },
            "ann_days": W.ANN_DAYS,
        },
    }

    cb = face["company_breadth"]
    sc = face["stress"]["scaled_8pct"]["by_book"]
    face["sentence"] = (
        "三本书在日收益层面约等于 %.2f 个独立赌注（相关矩阵特征值参与率，"
        "bootstrap 90%% 带 %.2f~%.2f）；压力日（ETF 最差 %.0f%% 的 %d 天）按 8%% 风险口径："
        "可转债 %+.2f%%/日、carry %+.2f%%/日（无条件 %+.2f%% / %+.2f%%）-> %s。"
        "书内 n_eff %s（r2605 面读数）x 书间 %.2f = 公司级约 %s 个独立赌注（块独立假设下）。"
        % (
            eig["participation"], face["bootstrap"]["pr_p05"], face["bootstrap"]["pr_p95"],
            STRESS_Q * 100, face["stress"]["n_days"],
            sc["cb"]["cond_mean_pct"], sc["carry"]["cond_mean_pct"],
            sc["cb"]["uncond_mean_pct"], sc["carry"]["uncond_mean_pct"],
            face["stress"]["verdict"],
            ("%.3f" % cb["within_book_n_eff"]) if cb["within_book_n_eff"] is not None else "n/a",
            eig["participation"],
            ("%.2f" % cb["estimate"]) if cb["estimate"] is not None else "n/a",
        )
    )
    face = _plain(face)

    if write:
        os.makedirs(os.path.dirname(FACE), exist_ok=True)
        with open(FACE, "w", encoding="utf-8") as fh:
            json.dump(face, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        md = render_md(face)
        with open(DOC, "w", encoding="utf-8") as fh:
            fh.write(md)
        with open(RESMD, "w", encoding="utf-8") as fh:
            fh.write(md)
    if not quiet:
        print(face["sentence"])
    return face


# ------------------------------------------------------------------ check
def _live_view():
    series, _ = W.load_books()
    aligned, idx = W.align(series)
    df = pd.DataFrame({k: aligned[k] for k in ORDER})[ORDER]
    M = corr_matrix(df)
    e = eigen_of(M)
    return {"last": str(df.index[-1].date()), "n": int(len(df)), "corr": M,
            "pr": e["participation"]}


def verify_face(face: dict, live: dict) -> dict:
    """Separate 'my own cutoff moved' (STALE, rc0) from 'the digits differ on the
    same ruler' (CHECK FAILED, rc1).  r1934's rule, kept verbatim."""
    failures = []
    stale = None
    win = face.get("window") or {}
    if win.get("last") != live["last"]:
        stale = ("STALE_PANEL: face last=%s live last=%s (panel advanced under this "
                 "face; rerun to refresh)" % (win.get("last"), live["last"]))

    ed = (face.get("eigen") or {}).get("daily") or {}
    vals = ed.get("values") or []
    if len(vals) != 3:
        failures.append("eigen.daily.values is not length 3")
    else:
        pr_internal = pr_of_values(vals)
        if abs(pr_internal - float(ed.get("participation") or 0.0)) > 1e-5:
            failures.append("participation %.6f != PR(eigenvalues) %.6f"
                            % (float(ed.get("participation") or 0.0), pr_internal))
        if min(vals) < -1e-8:
            failures.append("eigenvalue below zero: %.3e" % min(vals))
        if max(vals) > 3.0 + 1e-6:
            failures.append("eigenvalue above n: %.6f" % max(vals))

    cm = ((face.get("correlation") or {}).get("daily") or {}).get("matrix")
    if not cm or len(cm) != 3 or any(len(r) != 3 for r in cm):
        failures.append("correlation.daily.matrix missing or not 3x3")
    else:
        M = np.asarray(cm, dtype=float)
        if not np.allclose(M, M.T, atol=1e-9):
            failures.append("correlation matrix not symmetric")
        if float(np.max(np.abs(np.diag(M) - 1.0))) > 1e-9:
            failures.append("correlation diagonal not 1")
        ev = np.linalg.eigvalsh(M)
        if float(ev.min()) < -1e-8:
            failures.append("correlation matrix not PSD (min eig %.3e)" % ev.min())

    b = face.get("bootstrap") or {}
    lo, md, hi = (b.get("pr_p05"), b.get("pr_p50"), b.get("pr_p95"))
    if None in (lo, md, hi) or not (1.0 - 1e-9 <= lo <= md <= hi <= 3.0 + 1e-6):
        failures.append("bootstrap bounds not ordered inside [1, 3]: %s" % (b,))

    stress = face.get("stress") or {}
    nd = stress.get("n_days")
    if not isinstance(nd, int) or not (math.floor(STRESS_Q * win.get("bars", 0))
                                       <= nd <= math.ceil(STRESS_Q * win.get("bars", 0)) + 1):
        failures.append("stress.n_days %s not within one day of %.0f%% of bars"
                        % (nd, STRESS_Q * 100))
    if stress.get("verdict") not in ("HEDGES_CO_MOVE_IN_STRESS",
                                     "HEDGES_LEAN_AGAINST_STRESS",
                                     "HEDGES_MIXED_IN_STRESS",
                                     "HEDGES_NEUTRAL_IN_STRESS"):
        failures.append("stress.verdict missing or unknown: %s" % stress.get("verdict"))

    if face.get("verdict") != verdict_of(float(ed.get("participation") or 0.0)):
        failures.append("verdict %s does not match participation %s"
                        % (face.get("verdict"), ed.get("participation")))

    for y, row in (face.get("by_year") or {}).items():
        if not (1.0 - 1e-6 <= float(row.get("pr", 0.0)) <= 3.0 + 1e-6):
            failures.append("by_year[%s].pr out of [1,3]: %s" % (y, row.get("pr")))

    if stale is None:
        if abs(float(ed.get("participation") or 0.0) - float(live["pr"])) > 2e-5:
            failures.append("participation %.6f != live %.6f on the same cutoff"
                            % (float(ed.get("participation") or 0.0), float(live["pr"])))
        if cm and len(cm) == 3:
            M = np.asarray(cm, dtype=float)
            d = float(np.max(np.abs(M - np.asarray(live["corr"], dtype=float))))
            if d > 3e-6:
                failures.append("correlation matrix differs from live by %.2e" % d)
        if win.get("bars") != live["n"]:
            failures.append("window.bars %s != live %s" % (win.get("bars"), live["n"]))

    return {"failures": failures, "stale": stale}


def check(quiet=False):
    with open(FACE, encoding="utf-8") as fh:
        face = json.load(fh)
    live = _live_view()
    v = verify_face(face, live)
    if v["stale"]:
        print(v["stale"])
        return 0
    if v["failures"]:
        print("CHECK FAILED (%d):" % len(v["failures"]))
        for f in v["failures"]:
            print(" -", f)
        return 1
    if not quiet:
        print("CHECK OK: PR %.3f, %d bars, cutoff %s"
              % (face["eigen"]["daily"]["participation"], face["window"]["bars"],
                 face["evidence_cutoff"]))
    return 0


# ------------------------------------------------------------------ render
def render_md(face):
    e = face["eigen"]["daily"]
    em = face["eigen"]["monthly"]
    c = face["correlation"]
    d = face["diversification"]
    b = face["bootstrap"]
    r = face["rolling"]
    s = face["stress"]
    cb = face["company_breadth"]
    out = []
    out.append("# 三本书到底几个独立赌注 · three_book_breadth\n")
    out.append("> 自动生成 %s · 证据截至 **%s** · `%s`\n"
               % (face["generated"], face["evidence_cutoff"], face["schema"]))
    out.append("**verdict** `%s`\n" % face["verdict"])
    out.append("%s\n" % face["sentence"])
    out.append("## 1. 口径\n")
    out.append("- 窗口：%s → %s，**%d 根 bar / %d 个月**（三本书各自发布序列的交集，与 "
               "`three_book_wallet` 同一窗口）"
               % (face["window"]["first"], face["window"]["last"],
                  face["window"]["bars"], face["window"]["months"]))
    out.append("- 序列、执行 lag 全部沿用父面：etf 次日开盘成交 / cb 次日收盘 / carry 收盘到收盘"
               "（本面不重新定价任何一本书）")
    out.append("- 有效赌注 = 相关矩阵特征值的参与率 `PR = (Σλ)² / Σλ²`：1 = 一个赌注，3 = 三个等权独立赌注\n")
    out.append("## 2. 相关矩阵与特征值\n")
    out.append("| | etf | cb | carry |")
    out.append("|---|---|---|---|")
    names = face["correlation"]["order"]
    for i, nm in enumerate(names):
        out.append("| **%s** | %s |" % (nm, " | ".join("%.3f" % x for x in c["daily"]["matrix"][i])))
    out.append("")
    out.append("| 尺子 | λ1 | λ2 | λ3 | PR（有效赌注） | 第一主成分占比 |")
    out.append("|---|---|---|---|---|---|")
    out.append("| 日收益 | %s | **%.3f** | %.3f |" % (
        " | ".join("%.3f" % x for x in e["values"]), e["participation"], e["first_share"]))
    out.append("| 月收益 | %s | **%.3f** | %.3f |" % (
        " | ".join("%.3f" % x for x in em["values"]), em["participation"], em["first_share"]))
    out.append("")
    out.append("## 3. 稳定性\n")
    out.append("- 分块 bootstrap（block=%d，%d 次）：PR 90%% 带 **%.2f ~ %.2f**（中位 %.2f）"
               % (b["block"], b["reps"], b["pr_p05"], b["pr_p95"], b["pr_p50"]))
    out.append("- %d 日滚动 PR：中位 **%.2f**（p05 %.2f / p95 %.2f），PR≥%.1f 的窗口占 **%.1f%%**"
               % (r["window"], r["p50"], r["p05"], r["p95"], NEAR_THREE,
                  r["share_pr_ge_2_5"] * 100))
    out.append("- 逐年：")
    out.append("")
    out.append("| 年 | bars | PR | corr(etf,cb) | corr(etf,carry) | corr(cb,carry) |")
    out.append("|---|---|---|---|---|---|")
    for y, row in sorted((face.get("by_year") or {}).items()):
        out.append("| %s | %d | %.3f | %.3f | %.3f | %.3f |"
                   % (y, row["bars"], row["pr"], row["corr_etf_cb"],
                      row["corr_etf_carry"], row["corr_cb_carry"]))
    out.append("")
    out.append("## 4. 分散比（等风险 1/3 混合，参照点）\n")
    out.append("- 混合波动 **%.2f%%**（每本先各自缩放到 8%% 波动），分散比 DR = 8%% / %.2f%% = **%.3f**"
               "（从三本自身波动复核 %.3f，两把尺子同答）"
               % (d["blend_vol_pct"], d["blend_vol_pct"], d["dr"] or 0.0,
                  d["dr_from_scaled_vols"] or 0.0))
    out.append("- 波动削减 **%.1f%%**；等风险混合参照读数：CAGR %.2f%% / Sharpe %.3f / 最大回撤 %.2f%%"
               "（参照点，不是钱包，钱包尺寸归 `three_book_wallet`）"
               % (d["vol_cut_pct"],
                  (d["equal_risk_blend_stats"].get("cagr") or 0.0) * 100.0,
                  d["equal_risk_blend_stats"].get("sharpe") or 0.0,
                  (d["equal_risk_blend_stats"].get("maxdd") or 0.0) * 100.0))
    out.append("")
    out.append("## 5. 压力日：对冲是不是只在好天气里有效\n")
    out.append("- 规则：%s，共 **%d / %d 天**（阈值日收益 %.2f%%）"
               % (s["rule"], s["n_days"], s["n_bars"], s["threshold_ret"] * 100.0))
    out.append("- 两把尺子分开印：**原生单位**（三本书不是一个量纲）与 **8% 风险口径**（每本缩放到同一风险预算后才可比）")
    out.append("")
    out.append("| 书 | 原生单位（压力日 / 无条件） | 8% 风险口径 %/日（压力日均值 / 压力日中位 / 无条件） |")
    out.append("|---|---|---|")
    nu, sc = s["native_units"], s["scaled_8pct"]["by_book"]
    for k in ORDER:
        fmt = ".2f" if k == "carry" else ".1f"
        out.append("| %s | %s（%s） | %+.3f%% / %+.3f%% / %+.3f%% |" % (
            k,
            (("%" + fmt + " / %" + fmt) % (s["native"][k]["cond"], s["native"][k]["uncond"])),
            nu[k],
            sc[k]["cond_mean_pct"], sc[k]["cond_median_pct"], sc[k]["uncond_mean_pct"]))
    out.append("")
    cc, uc = s["cond_corr"], s["uncond_corr"]
    out.append("| 相关 | 压力日 | 无条件 |")
    out.append("|---|---|---|")
    out.append("| corr(etf,cb) | %s | %.3f |" % (
        "n/a" if cc["etf_cb"] is None else "%.3f" % cc["etf_cb"], uc["etf_cb"]))
    out.append("| corr(etf,carry) | %s | %.3f |" % (
        "n/a" if cc["etf_carry"] is None else "%.3f" % cc["etf_carry"], uc["etf_carry"]))
    out.append("")
    out.append("- 压力日里可转债为正的比例 **%.1f%%**、carry 为正 **%.1f%%** → `%s`"
               % (s["hedge_win_pct"]["cb"] * 100, s["hedge_win_pct"]["carry"] * 100,
                  s["verdict"]))
    out.append("")
    out.append("## 6. 公司级组合（块独立假设下）\n")
    out.append("- 书内：r2605 的 ETF 稳健网格 18 格 = 9 本，n_eff **%s**（读数取自其发布面）"
               % ("%.3f" % cb["within_book_n_eff"] if cb["within_book_n_eff"] is not None else "n/a"))
    out.append("- 书间：本面 PR **%.3f**" % cb["cross_book_bets"])
    out.append("- 公司级 ≈ %s 个独立赌注 —— %s"
               % (("%.2f" % cb["estimate"]) if cb["estimate"] is not None else "不成立",
                  cb["assumption"]))
    if cb.get("note"):
        out.append("- 诚实注记：%s" % cb["note"])
    out.append("")
    out.append("## 7. 诚实限制\n")
    out.append("1. PR 量的是**方差结构**，不是尾部同跌：低相关不保证压力日不一起掉，所以第 5 节单独看压力日条件读数。")
    out.append("2. bootstrap 假设分块平稳（block=%d）；更长记忆会被切成块内/块间两段处理。" % b["block"])
    out.append("3. 年度 PR 只有 60~250 个观测支撑，逐年表看方向，不当判据。")
    out.append("4. 三本书的序列末端日期由交集决定；某本书停更会整段缩短窗口（窗口两端已印在 §1）。")
    out.append("5. `x*y` 组合只在**块独立**假设下成立；三本书若有共同的宏观/流动性因子，真实公司级赌注数更少。")
    out.append("6. 8% 缩放用的是**全窗波动**（父面 `three_book_wallet` 的口径，本面沿用）：§4 的等风险参照读数不是可交易轨迹，真实实施要滚动估计波动并把缩放误差计进成本。")
    out.append("7. 压力日的门是**全窗 5% 分位**（事后才知道哪些天最差）；§5 回答的是「条件在已实现的最差日上，另外两本做了什么」，不是可预知的事件日。")
    out.append("")
    out.append("## 8. 复现\n")
    out.append("```\npython scripts/three_book_breadth.py run\npython scripts/three_book_breadth.py check     # 同尺重推；自己 cutoff 动了喊 STALE\npython scripts/three_book_breadth.py selftest  # 离线负控（iid→3、同一条→1）\n```")
    out.append("")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ selftest
def selftest():
    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # 1-3 analytic PR values
    leg("PR(identity 3) == 3", abs(pr_of_values([1, 1, 1]) - 3.0) < 1e-12)
    leg("PR(all-ones 3) == 1",
        abs(pr_of_values(np.linalg.eigvalsh(np.ones((3, 3))) ) - 1.0) < 1e-12)
    M = np.array([[1.0, -1.0, 0.0], [-1.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    # eigen [2, 1, 0] -> PR = (2+1+0)^2 / (4+1+0) = 9/5
    leg("PR(x,-x,y) == 9/5", abs(pr_of_values(np.linalg.eigvalsh(M)) - 1.8) < 1e-12)

    # 4-5 iid vs identical
    rng = np.random.default_rng(7)
    a = rng.standard_normal((20000, 3))
    pr_iid = pr_of_values(np.linalg.eigvalsh(np.corrcoef(a.T)))
    leg("PR(3 iid n=20000) in [2.85,3.0]", 2.85 <= pr_iid <= 3.0)
    b = rng.standard_normal(2000)
    same = np.column_stack([b, b, b])
    leg("PR(one stream printed 3x) == 1",
        abs(pr_of_values(np.linalg.eigvalsh(np.corrcoef(same.T))) - 1.0) < 1e-9)

    # 6 diversification ratio
    idx = pd.date_range("2020-01-01", periods=2500, freq="B")
    one = pd.Series(rng.standard_normal(2500) * 0.01, index=idx)
    sf = pd.DataFrame({"etf": one, "cb": one, "carry": one})
    blend = sf.mean(axis=1)
    dr_ident = float(W.daily_vol(one)) / float(W.daily_vol(blend))
    leg("DR(3 copies) == 1", abs(dr_ident - 1.0) < 1e-9)
    ind = pd.DataFrame({k: pd.Series(rng.standard_normal(2500) * 0.01, index=idx)
                        for k in ORDER})
    dr_ind = float(np.mean([W.daily_vol(ind[k]) for k in ORDER])) / float(
        W.daily_vol(ind.mean(axis=1)))
    leg("DR(3 independent) ~ sqrt(3)", abs(dr_ind - math.sqrt(3.0)) < 0.06)

    # 7 monthly fold
    two = pd.DataFrame({"x": [0.01, 0.02, -0.01, 0.03]}, index=pd.to_datetime(
        ["2020-01-30", "2020-01-31", "2020-02-03", "2020-02-04"]))
    mm = monthly_returns(two)
    jan = (1.01 * 1.02) - 1.0
    feb = (0.99 * 1.03) - 1.0
    leg("monthly fold == compound per month",
        abs(mm.loc[(2020, 1), "x"] - jan) < 1e-12 and abs(mm.loc[(2020, 2), "x"] - feb) < 1e-12)

    # 8 stress selection and conditional means (20 bars, the two worst = decile)
    e = [-0.03, -0.02] + [0.01] * 18
    c = [0.02, 0.01] + [0.004, -0.004] * 9
    k = [-0.001, -0.002] + [0.0006, -0.0006] * 9
    sd = pd.DataFrame({"etf": e, "cb": c, "carry": k}, index=idx[:20])
    st = stress_block(sd, sd, q=0.1)
    leg("stress picks the worst decile (2 days) and reads its means",
        st["n_days"] == 2
        and abs(st["scaled_8pct"]["by_book"]["cb"]["cond_mean_pct"] - 1.5) < 1e-6
        and abs(st["native"]["cb"]["cond"] - 150.0) < 1e-6
        and st["hedge_win_pct"]["cb"] == 1.0)

    # 9 bootstrap determinism + ordering
    bb1 = bootstrap_pr(sd, block=2, reps=50, seed=11)
    bb2 = bootstrap_pr(sd, block=2, reps=50, seed=11)
    leg("block bootstrap deterministic under fixed seed",
        bb1 == bb2 and bb1["pr_p05"] <= bb1["pr_p50"] <= bb1["pr_p95"])

    # 10 rolling PR on iid
    rp = rolling_pr(ind, win=200)
    leg("rolling PR median in [2.6,3.0]", 2.6 <= rp["p50"] <= 3.0)

    # 11-12 verify_face: tampered digits fail, advanced cutoff only goes stale
    fake = {
        "window": {"last": "2026-12-07", "bars": 3},
        "eigen": {"daily": {"values": [1.2, 0.9, 0.9], "participation": 2.941176}},
        "correlation": {"daily": {"matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]}},
        "bootstrap": {"pr_p05": 2.5, "pr_p50": 2.8, "pr_p95": 3.0},
        "stress": {"n_days": 1, "verdict": "HEDGES_NEUTRAL_IN_STRESS"},
        "verdict": "THREE_BOOKS_NEARLY_THREE_BETS",
        "by_year": {"2026": {"pr": 3.0}},
    }
    live_ok = {"last": "2026-12-07", "n": 3, "pr": 3.0, "corr": np.eye(3)}
    bad = json.loads(json.dumps(fake))
    bad["eigen"]["daily"]["participation"] = 1.5
    leg("verify_face catches a tampered PR",
        len(verify_face(bad, live_ok)["failures"]) > 0)
    live_new = {"last": "2026-12-08", "n": 3, "pr": 2.2, "corr": np.eye(3) * 0.5 + 0.5}
    v = verify_face(fake, live_new)
    leg("verify_face turns an advanced cutoff into STALE, not failure",
        bool(v["stale"]) and not v["failures"])

    # 13 verdict boundaries
    leg("verdict mapping 2.9 / 2.0 / 1.3",
        verdict_of(2.9) == "THREE_BOOKS_NEARLY_THREE_BETS"
        and verdict_of(2.0) == "THREE_BOOKS_ABOUT_TWO_BETS"
        and verdict_of(1.3) == "THREE_BOOKS_ONE_AND_A_BIT")

    # 14 correlation PSD guard on a computed matrix
    leg("computed corr matrix is PSD",
        float(np.linalg.eigvalsh(corr_matrix(ind)).min()) >= -1e-10)

    # 15 by_year only keeps full-ish years
    yr = by_year(ind)
    leg("by_year keeps years with >=60 bars and skips the rest",
        len(yr) >= 5 and all(row["bars"] >= 60 for row in yr.values()))

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("%d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def run():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "show"])
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check()
    if a.cmd == "show":
        with open(FACE, encoding="utf-8") as fh:
            print(json.dumps(json.load(fh).get("sentence"), ensure_ascii=False))
        return 0
    build()
    return 0


if __name__ == "__main__":
    sys.exit(run())
