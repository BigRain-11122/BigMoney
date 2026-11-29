"""How many independent bets does a five-slot book actually carry?

The published book holds five equal-weight ETFs and is read as a diversified
portfolio. But the six factors are all cross-sectional price-shape scores, so the
five names they pick can be the same asset class over and over (every defensive
rebalance picks five bond/cash funds — that is ONE bet, not five). Nothing this
desk has printed answers "how many independent bets", so a reader cannot tell
whether 10.4% vol is a diversified number or a single trend's number.

This face answers it three ways and, because the answer only matters if it can be
acted on, also prices the obvious repair:

  * class_bets = 1 / sum(p_class^2) over the five slots (slots, not money --
    every slot is 1/5 of the book). Five bonds -> 1.00; 3 equity + 2 commodity
    -> 1.92; five different classes -> 5.00.
  * ret_bets = participation ratio (sum L)^2 / sum L^2 of the eigenvalues of the
    held names' daily covariance over the holding window. Five names that move
    together -> ~1; five independent names -> ~5.
  * div_ratio = sum(w_i * sigma_i) / sigma_portfolio over the same window. 5
    independent names of equal vol -> ~2.24; one bet -> 1.00.

  * Arms: A = published top-5 (select_hook None, bit-identical to the engine),
    B = at most 2 slots per asset class, C = at most 1 slot per asset class
    (back-filled from the score when the universe cannot supply five distinct
    classes). Same engine, same cost, same execution -- only the selection rule
    differs, so the difference is the price of diversity and nothing else.

    Every arm is also priced at the PUBLISHED book's own volatility (constant
    daily leverage, no financing cost -- the gift goes to the diversifying arms),
    because a rule that shows a lower CAGR while it also carries less risk has
    not been shown to be worse. A verdict that read only CAGR would be measuring
    one of the three dimensions it needs (r2157).

Caliber notes (honest):
  * ret_bets/div_ratio use close-to-close daily returns inside the holding
    window while the book itself trades open-to-open; the covariance structure is
    the question, not the entry price, and the two calibers differ by one bar.
  * the class map is keyword-first then a realised-vol cut (A.classify), the same
    map the published attribution face uses, so equity ETFs that are really cash
    funds are not miscounted (r-2212 family).
  * capacity/costs follow the published cell: 8 bp per side, rebal 20, n_hold 5.

usage:
  python scripts/etf_book_effective_bets.py run      # rebuild face + page
  python scripts/etf_book_effective_bets.py check    # self-consistency only
  python scripts/etf_book_effective_bets.py selftest
"""

import hashlib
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

import etf_composite_pf as E          # noqa: E402
import etf_robust_pf as R             # noqa: E402
import etf_equity_alpha as A          # noqa: E402

FACE = "etf_book_effective_bets"
OUT = os.path.join(ROOT, "results", FACE + ".json")
DOC = os.path.join(ROOT, "research", "ETF-BOOK-EFFECTIVE-BETS.md")

REBAL = 20
N_HOLD = 5
COST = E.COST
IS_END = "2023-12-31"

# verdict thresholds, frozen before any number was read.
# The comparison is on the SAME-VOLATILITY CAGR (each arm scaled to the published
# book's vol), because a lower raw CAGR paired with a lower vol is not evidence of
# a worse rule. Drawdown is compared at the arm's own scale -- that is what a
# reader actually holds.
SAME_VOL_TOL = 0.002       # a diversifying arm within 0.2 pp of the book is "not worse"
DD_GAIN_MIN = 0.010        # and it must buy back at least one point of drawdown
SAME_VOL_COSTLY = 0.010    # giving up a point of same-vol CAGR is a real price

MARK_START = "<!-- AUTO:BETS -->"
MARK_END = "<!-- /AUTO:BETS -->"


# ----------------------------------------------------------------- geometry

def neff_from_counts(counts):
    """1 / sum(p^2) over slot counts. Five slots in one class -> 1.0."""
    tot = float(sum(counts))
    if tot <= 0:
        return float("nan")
    return 1.0 / sum((c / tot) ** 2 for c in counts if c > 0)


def neff_from_cov(series):
    """Participation ratio of the covariance eigenvalues (equal weights).

    series: T x N DataFrame of daily returns. Returns (n_eff, div_ratio, vol).
    """
    r = series.dropna(how="any")
    if len(r) < max(5, r.shape[1] + 1) or r.shape[1] == 0:
        return float("nan"), float("nan"), float("nan")
    cov = np.cov(r.values, rowvar=False)
    if np.ndim(cov) == 0:
        return 1.0, 1.0, float(math.sqrt(float(cov) * 252))
    lam = np.linalg.eigvalsh(cov)
    lam = lam[lam > 0]
    if len(lam) == 0:
        return float("nan"), float("nan"), float("nan")
    neff = float(lam.sum() ** 2 / (lam ** 2).sum())
    w = np.full(r.shape[1], 1.0 / r.shape[1])
    port_var = float(w @ cov @ w)
    vol = math.sqrt(max(port_var, 0.0) * 252)
    sig = np.sqrt(np.clip(np.diag(cov), 0, None) * 252)
    div = float(w @ sig) / vol if vol > 0 else float("nan")
    return neff, div, vol


# ----------------------------------------------------------------- selection

def make_select(cls_map, cap, record=None):
    """Engine select_hook: greedy by score with a per-class slot cap.

    cap=None reproduces the plain nlargest rule exactly. When the capped pass
    cannot fill n_hold slots the remainder is back-filled from the score, and
    `record` (a list) is told so -- a silent fallback would read as "we capped"
    when we did not.
    """
    def hook(row, held, n_hold, d):
        s = row.dropna().sort_values(ascending=False)
        if len(s) < n_hold:
            return list(s.index)
        picks, cnt = [], {}
        for name in s.index:
            if len(picks) >= n_hold:
                break
            c = cls_map.get(name, "unclassified")
            if cap is None or cnt.get(c, 0) < cap:
                picks.append(name)
                cnt[c] = cnt.get(c, 0) + 1
        short = len(picks) < n_hold
        if short:
            for name in s.index:
                if len(picks) >= n_hold:
                    break
                if name in picks:
                    continue
                picks.append(name)
                c = cls_map.get(name, "unclassified")
                cnt[c] = cnt.get(c, 0) + 1
        if record is not None:
            record.append({"date": str(pd.Timestamp(d).date()),
                           "picks": picks,
                           "classes": [cls_map.get(p, "unclassified") for p in picks],
                           "backfilled": short,
                           "top_score": float(s.iloc[0]) if len(s) else float("nan")})
        return picks
    return hook


def stats_of(ser):
    if ser is None or len(ser) < 2:
        return {}
    r = ser.pct_change().dropna()
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    cagr = (ser.iloc[-1] / ser.iloc[0]) ** (1.0 / yrs) - 1.0
    vol = float(r.std() * math.sqrt(252))
    sharpe = float(r.mean() / r.std() * math.sqrt(252)) if r.std() > 0 else float("nan")
    eq = ser / ser.cummax()
    mdd = float(eq.min() - 1.0)
    worst_year = float(min((g.iloc[-1] / g.iloc[0] - 1.0)
                           for _, g in ser.groupby(ser.index.year)))
    return {"cagr": round(float(cagr), 6), "vol": round(vol, 6),
            "sharpe": round(sharpe, 4), "maxdd": round(mdd, 6),
            "worst_year": round(worst_year, 6), "years": round(yrs, 4),
            "bars": int(len(ser))}


def sub_stats(ser, lo=None, hi=None):
    s = ser
    if lo:
        s = s[s.index >= lo]
    if hi:
        s = s[s.index <= hi]
    return stats_of(s)


# ----------------------------------------------------------------- panel

def load():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    close = close.dropna(how="all")
    openp = openp.reindex(columns=close.columns)
    amt = amt.reindex(columns=close.columns)
    score = E.build_score(close, amt, feats)
    return close, openp, amt, score, cls, int(n_flip)


def arm(close, openp, amt, score, cls_series, cap, record=None):
    cls_map = {c: str(v) for c, v in cls_series.items()}
    hook = make_select(cls_map, cap, record)
    ser, turn = R.open_to_open_equity(close, openp, amt, score, REBAL, N_HOLD, COST,
                                     select_hook=hook)
    return ser, float(turn)


def bets_census(close, openp, record):
    """Per-rebalance class bets + per-holding-window return bets."""
    rows = []
    for i, rec in enumerate(record):
        picks = rec["picks"]
        counts = {}
        for c in rec["classes"]:
            counts[c] = counts.get(c, 0) + 1
        cb = neff_from_counts(list(counts.values()))
        top_class_share = max(counts.values()) / float(len(picks))
        d = pd.Timestamp(rec["date"])
        nxt = pd.Timestamp(record[i + 1]["date"]) if i + 1 < len(record) else None
        win = close.loc[d:nxt] if nxt is not None else close.loc[d:]
        win = win[picks] if all(p in win.columns for p in picks) else None
        rb, dr, vol = (float("nan"), float("nan"), float("nan"))
        if win is not None and len(win) > 6:
            r = win.pct_change().iloc[1:]
            rb, dr, vol = neff_from_cov(r)
        rows.append({"date": rec["date"], "n_slots": len(picks),
                     "classes": counts, "class_bets": round(cb, 4),
                     "top_class_share": round(top_class_share, 4),
                     "ret_bets": None if not np.isfinite(rb) else round(rb, 4),
                     "div_ratio": None if not np.isfinite(dr) else round(dr, 4),
                     "window_vol": None if not np.isfinite(vol) else round(vol, 6),
                     "backfilled": rec["backfilled"]})
    return rows


def summarize(rows):
    cb = [r["class_bets"] for r in rows]
    rb = [r["ret_bets"] for r in rows if r["ret_bets"] is not None]
    dr = [r["div_ratio"] for r in rows if r["div_ratio"] is not None]
    def q(xs):
        if not xs:
            return {}
        s = pd.Series(xs)
        return {"n": int(len(xs)), "median": round(float(s.median()), 4),
                "p10": round(float(s.quantile(0.10)), 4),
                "p90": round(float(s.quantile(0.90)), 4),
                "min": round(float(s.min()), 4), "max": round(float(s.max()), 4)}
    single_bet = sum(1 for v in cb if v <= 1.0001)
    return {"class_bets": q(cb), "ret_bets": q(rb), "div_ratio": q(dr),
            "class_bets_are_one": single_bet,
            "class_bets_are_one_pct": round(single_bet / float(len(rows)), 4) if rows else 0.0,
            "n_rebalances": len(rows),
            "backfilled_rebalances": sum(1 for r in rows if r["backfilled"])}


# ----------------------------------------------------------------- verdict

def lever_cagr(ser, target_vol):
    """CAGR the same daily returns would have earned when scaled to target_vol.

    Constant daily leverage k = target_vol / realised_vol. No financing cost, no
    cap on k -- every one of those omissions favours the arm being scaled, so a
    losing reading here is a real loss, not an artefact.
    """
    r = ser.pct_change().dropna()
    if len(r) < 30:
        return float("nan"), float("nan")
    v = float(r.std() * math.sqrt(252))
    if not v > 0:
        return float("nan"), float("nan")
    k = float(target_vol) / v
    lev = (1.0 + k * r).cumprod()
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    if lev.iloc[-1] <= 0 or yrs <= 0:
        return float("nan"), k
    return float(lev.iloc[-1] ** (1.0 / yrs) - 1.0), k


def verdict_of(arms, census):
    a = arms.get("A_published") or {}
    if not a:
        return "NO_ARMS", "the published arm did not run"
    one_pct = census["class_bets_are_one_pct"]
    if one_pct < 0.02:
        return "ALREADY_DIVERSIFIED", (
            "only %.0f%% of rebalances put the five slots in one class -- the book was "
            "not a single bet to begin with" % (one_pct * 100.0))
    # judge every capped arm on same-vol CAGR + its own drawdown, not on raw CAGR
    best = None
    for k in ("B_cap2", "C_cap1"):
        c = arms.get(k)
        if not c or c.get("same_vol_cagr") is None:
            continue
        d_same = c["same_vol_cagr"] - a["cagr"]
        d_dd = c["maxdd"] - a["maxdd"]          # both negative; less negative = better
        if best is None or d_same > best[1]:
            best = (k, d_same, d_dd, c["maxdd"] - a["maxdd"], c["sharpe"] - a["sharpe"])
    if best is None:
        return "NO_ARMS", "no capped arm carried a same-vol reading"
    k, d_same, d_dd, _, d_sr = best
    if d_same >= -SAME_VOL_TOL and d_dd >= DD_GAIN_MIN:
        return "FREE_DIVERSIFICATION", (
            "%s at the book's own volatility earns %+.2f pp CAGR and buys back %+.2f pp of "
            "drawdown (sharpe %+.3f) -- capping slots costs nothing a holder can feel" % (
                k, d_same * 100, d_dd * 100, d_sr))
    if d_same >= -SAME_VOL_TOL:
        return "DIVERSITY_BUYS_RISK_NOT_RETURN", (
            "%s at the book's own volatility earns %+.2f pp CAGR with a %+.2f pp drawdown "
            "(sharpe %+.3f): the raw CAGR is lower only because the arm carries less risk -- "
            "diversity is bought with leverage, not with return" % (
                k, d_same * 100, d_dd * 100, d_sr))
    if d_same < -SAME_VOL_COSTLY:
        return "CONCENTRATION_IS_THE_EDGE", (
            "even at the book's own volatility %s gives up %+.2f pp of CAGR for a %+.2f pp "
            "drawdown change -- the concentration is what pays, not the slots" % (
                k, d_same * 100, d_dd * 100))
    return "CAP_IS_COSMETIC", (
        "%s moves same-vol CAGR by %+.2f pp and drawdown by %+.2f pp -- inside noise, so "
        "the slot rule is not where the risk lives" % (k, d_same * 100, d_dd * 100))


# ----------------------------------------------------------------- render

def render_block(face):
    lines = []
    lines.append(MARK_START)
    lines.append("### arms (same engine, same 8 bp/side, rebal 20, n_hold 5)")
    lines.append("")
    lines.append("| arm | rule | cagr | vol | sharpe | maxdd | worst year | turnover | at book vol (k) |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    label = {"A_published": "published top-5",
             "B_cap2": "at most 2 slots per class",
             "C_cap1": "at most 1 slot per class"}
    for k in ("A_published", "B_cap2", "C_cap1"):
        a = face["arms"].get(k)
        if not a:
            lines.append("| %s | %s | - | - | - | - | - | - | - |" % (k, label[k]))
            continue
        sv = a.get("same_vol_cagr")
        kk = a.get("same_vol_k")
        svs = "%.2f%% (%.2fx)" % (sv * 100, kk) if sv is not None else "-"
        lines.append("| %s | %s | %.2f%% | %.2f%% | %.3f | %.2f%% | %.2f%% | %.3f | %s |" % (
            k, label[k], a["cagr"] * 100, a["vol"] * 100, a["sharpe"],
            a["maxdd"] * 100, a["worst_year"] * 100, a["turnover"], svs))
    lines.append("")
    lines.append("### how many bets, really")
    lines.append("")
    cen = face["census"]
    cb, rb, dr = cen["class_bets"], cen["ret_bets"], cen["div_ratio"]
    lines.append("| measure | median | p10 | p90 | min | max | n |")
    lines.append("|---|---|---|---|---|---|---|")
    for name, d in (("class bets (slots)", cb), ("return bets (cov)", rb),
                    ("diversification ratio", dr)):
        if not d:
            lines.append("| %s | - | - | - | - | - | 0 |" % name)
            continue
        lines.append("| %s | %.2f | %.2f | %.2f | %.2f | %.2f | %d |" % (
            name, d["median"], d["p10"], d["p90"], d["min"], d["max"], d["n"]))
    lines.append("")
    lines.append("Five slots in one class count as **1.00** bet by construction; five slots in "
                 "five classes count as **5.00**. Reformulations cannot move a slot-based "
                 "number without changing the class map, which is the published map.")
    lines.append("")
    lines.append("**%d of %d rebalances (%.1f%%) put all five slots in a single asset class.**" % (
        cen["class_bets_are_one"], cen["n_rebalances"], cen["class_bets_are_one_pct"] * 100.0))
    lines.append("")
    lines.append("### verdict")
    lines.append("")
    lines.append("`%s` -- %s" % (face["verdict"], face["verdict_reason"]))
    lines.append(MARK_END)
    return "\n".join(lines)


def write_doc(face, path=None):
    path = path or DOC
    block = render_block(face)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            txt = f.read()
        i, j = txt.find(MARK_START), txt.find(MARK_END)
        if i >= 0 and j > i:
            txt = txt[:i] + block + txt[j + len(MARK_END):]
        else:
            txt = txt.rstrip() + "\n\n" + block + "\n"
    else:
        txt = ("# How many bets is this book really making?\n\n"
               "Five equal-weight slots read as a diversified portfolio. The six factors are "
               "all cross-sectional price shape, so a defensive rebalance can fill all five "
               "slots with bond and cash funds -- one bet wearing five tickers. This page "
               "measures how many independent bets the book actually carries and prices the "
               "obvious repair: a per-class slot cap on the same engine, same cost, same "
               "execution.\n\n"
               "Method: class bets = `1 / sum(p_class^2)` over the slots; return bets = "
               "participation ratio of the held names' daily covariance eigenvalues; "
               "diversification ratio = `sum(w_i sigma_i) / sigma_portfolio`. Class map = the "
               "published `A.classify` (keyword then realised-vol cut).\n\n"
               + block + "\n")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    return path


def doc_problems(face, path=None):
    path = path or DOC
    probs = []
    if not os.path.exists(path):
        return ["page missing: " + path]
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    i, j = txt.find(MARK_START), txt.find(MARK_END)
    if i < 0 or j < i:
        return ["marker block missing"]
    want = render_block(face)
    got = txt[i:j + len(MARK_END)]
    if want.strip() != got.strip():
        wl, gl = want.strip().splitlines(), got.strip().splitlines()
        for k in range(min(len(wl), len(gl))):
            if wl[k] != gl[k]:
                return ["DOC_DRIFT line %d: page=%r face=%r" % (k + 1, gl[k], wl[k])]
        return ["DOC_DRIFT length %d vs %d" % (len(gl), len(wl))]
    # arithmetic must agree with the arms it prints
    a = face["arms"].get("A_published")
    c = face["arms"].get("C_cap1")
    if a and c:
        v, why = verdict_of(face["arms"], face["census"])
        if v != face["verdict"]:
            return ["VERDICT_DRIFT: recompute says %s, face says %s" % (v, face["verdict"])]
        if not why:
            return ["VERDICT_DRIFT: reason empty"]
    return []


# ----------------------------------------------------------------- run

def run(write=True):
    close, openp, amt, score, cls, n_flip = load()
    cutoff = str(pd.Timestamp(close.index[-1]).date())

    recA = []
    serA, turnA = arm(close, openp, amt, score, cls, None, recA)
    print("A done: bars=%d last=%s" % (len(serA), cutoff), flush=True)

    recB = []
    serB, turnB = arm(close, openp, amt, score, cls, 2, recB)
    print("B done", flush=True)
    recC = []
    serC, turnC = arm(close, openp, amt, score, cls, 1, recC)
    print("C done", flush=True)

    arms = {}
    vol_anchor = None
    for k, ser, turn in (("A_published", serA, turnA), ("B_cap2", serB, turnB),
                         ("C_cap1", serC, turnC)):
        s = stats_of(ser)
        s["turnover"] = round(turn, 4)
        s["is"] = sub_stats(ser, None, IS_END)
        s["oos"] = sub_stats(ser, "2024-01-01", None)
        arms[k] = s
        if k == "A_published":
            vol_anchor = s["vol"]
    if vol_anchor:
        for k, ser in (("A_published", serA), ("B_cap2", serB), ("C_cap1", serC)):
            sv, kk = lever_cagr(ser, vol_anchor)
            arms[k]["same_vol_cagr"] = None if not np.isfinite(sv) else round(sv, 6)
            arms[k]["same_vol_k"] = None if not np.isfinite(kk) else round(kk, 4)

    rows = bets_census(close, openp, recA)
    census = summarize(rows)
    current = rows[-1] if rows else None

    v, why = verdict_of(arms, census)
    face = {
        "face": FACE,
        "generated": pd.Timestamp.now(tz="Asia/Shanghai").isoformat(timespec="seconds"),
        "evidence_cutoff": cutoff,
        "inputs": {"panel_names": int(close.shape[1]), "bars": int(close.shape[0]),
                   "flips_repaired": n_flip, "cost_per_side": COST,
                   "rebal": REBAL, "n_hold": N_HOLD,
                   "start": str(pd.Timestamp(serA.index[0]).date())},
        "arms": arms,
        "census": census,
        "current_book": current,
        "criteria": {"same_vol_tol": SAME_VOL_TOL, "dd_gain_min": DD_GAIN_MIN,
                     "same_vol_costly": SAME_VOL_COSTLY},
        "verdict": v,
        "verdict_reason": why,
        "honest": [
            "return bets and the diversification ratio are close-to-close while the book "
            "trades open-to-open; one bar of difference, the covariance structure is the question",
            "the 'at book vol' column is constant daily leverage with zero financing cost and "
            "no leverage cap -- both omissions favour the diversifying arms, so a reading that "
            "still loses there is a real loss",
            "class labels come from a keyword map plus a realised-vol cut: a Chinese ETF "
            "whose name carries no class word is bucketed by its own 60-bar vol, so the count "
            "is a measurement not a fact",
            "the arms share one price history: three readings of one sample, not three "
            "independent experiments",
            "the universe is today's listing (survivors); a name the source never served "
            "could not have been picked",
            "back-filled rebalances are counted and printed -- a capped rule that quietly "
            "refilled its slots would read as more diverse than it is",
        ],
        "elapsed_sec": None,
    }
    # digest of the page block so a hand edit is detectable even without a rerun
    face["page_block_sha256"] = hashlib.sha256(
        render_block(face).encode("utf-8")).hexdigest()[:16]

    if write:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            json.dump(face, f, ensure_ascii=False, indent=1)
        write_doc(face)
    print("verdict:", v, "--", why)
    for k in ("A_published", "B_cap2", "C_cap1"):
        a = arms[k]
        print("  %-12s cagr=%6.2f%% vol=%5.2f%% sr=%.3f mdd=%6.2f%% turn=%.2f" % (
            k, a["cagr"] * 100, a["vol"] * 100, a["sharpe"], a["maxdd"] * 100, a["turnover"]))
    print("  class bets median %.2f  one-bet share %.1f%%  ret bets median %.2f" % (
        census["class_bets"]["median"], census["class_bets_are_one_pct"] * 100,
        census["ret_bets"]["median"] if census["ret_bets"] else float("nan")))
    return face


def check(path=None):
    path = path or OUT
    if not os.path.exists(path):
        print("CHECK FAILED: face missing " + path)
        return 3
    with open(path, encoding="utf-8") as f:
        face = json.load(f)
    probs = doc_problems(face)
    if probs:
        for p in probs:
            print("CHECK FAILED:", p)
        return 3
    print("CHECK OK: page block matches face; verdict recomputes to", face["verdict"])
    return 0


# ----------------------------------------------------------------- selftest

def _synth(n_bars=300, n_names=8, seed=3):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2021-01-01", periods=n_bars)
    cols = ["c%d" % k for k in range(n_names)]
    close = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (n_bars, n_names)), axis=0)),
                         index=idx, columns=cols)
    return close


def selftest():
    ok = 0
    fails = []

    def leg(name, cond, detail=""):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS", name)
        else:
            fails.append(name)
            print("  FAIL", name, detail)

    # 1. slot-count geometry
    leg("five slots one class = 1.00 bet", abs(neff_from_counts([5]) - 1.0) < 1e-12)
    leg("3+2 in two classes = 1.923", abs(neff_from_counts([3, 2]) - 1.0 / (0.36 + 0.16)) < 1e-12)
    leg("five distinct classes = 5.00", abs(neff_from_counts([1, 1, 1, 1, 1]) - 5.0) < 1e-12)

    # 2. covariance geometry: identical series -> 1 bet; independent -> ~5
    idx = pd.bdate_range("2022-01-03", periods=400)
    base = np.random.default_rng(11).normal(0, 0.01, 400)
    same = pd.DataFrame({c: base for c in list("abcde")}, index=idx)
    n_same, d_same, _ = neff_from_cov(same)
    leg("perfectly correlated names = 1 bet", abs(n_same - 1.0) < 1e-6, "got %.4f" % n_same)
    leg("perfectly correlated names div_ratio = 1", abs(d_same - 1.0) < 1e-6, "got %.4f" % d_same)
    ind = pd.DataFrame(np.random.default_rng(12).normal(0, 0.01, (400, 5)), index=idx,
                       columns=list("abcde"))
    n_ind, d_ind, _ = neff_from_cov(ind)
    leg("independent names ~5 bets", 4.0 < n_ind < 6.0, "got %.3f" % n_ind)
    leg("independent names div_ratio in (1.7,2.6)", 1.7 < d_ind < 2.6, "got %.3f" % d_ind)

    # 3. the cap hook
    cls = {"a": "equity", "b": "equity", "c": "equity", "d": "equity", "e": "equity",
           "f": "bond", "g": "commodity", "h": "convertible", "i": "money"}
    row = pd.Series({"a": 9.0, "b": 8.0, "c": 7.0, "d": 6.0, "e": 5.0, "f": 4.0,
                     "g": 3.0, "h": 2.0, "i": 1.0})
    rec = []
    picks = make_select(cls, 1, rec)(row, [], 5, pd.Timestamp("2024-01-02"))
    cs = [cls[p] for p in picks]
    leg("cap1 fills five distinct classes", len(set(cs)) == 5 and len(picks) == 5, str(cs))
    leg("cap1 takes the best of each class", picks[0] == "a" and "f" in picks, str(picks))

    # back-fill must be reported, not hidden
    cls2 = {k: ("equity" if k in "abcde" else "bond") for k in "abcdefghij"}
    row2 = pd.Series({k: 10.0 - i for i, k in enumerate("abcdefghij")})
    rec2 = []
    picks2 = make_select(cls2, 1, rec2)(row2, [], 5, pd.Timestamp("2024-01-02"))
    leg("cap1 with two classes back-fills to five", len(picks2) == 5, str(picks2))
    leg("back-fill is reported, not silent", bool(rec2) and rec2[-1]["backfilled"] is True)

    # 4. plain rule must equal nlargest (cap=None is a no-op)
    recA = []
    plain = make_select(cls, None, recA)(row, [], 5, pd.Timestamp("2024-01-02"))
    leg("cap=None equals plain top-5", plain == ["a", "b", "c", "d", "e"], str(plain))
    leg("cap=None never reports back-fill", recA[-1]["backfilled"] is False)

    # 5. verdict logic, every branch reached, plus the r2157 control: a lower RAW
    #    cagr with less risk must NOT be read as a worse rule.
    def mk(sv, dd, sr=0.94):
        return {"A_published": {"cagr": 0.09, "maxdd": -0.10, "sharpe": 0.94,
                                "same_vol_cagr": 0.09},
                "B_cap2": {"cagr": 0.075, "maxdd": dd, "sharpe": sr, "same_vol_cagr": sv},
                "C_cap1": {"cagr": 0.069, "maxdd": -0.13, "sharpe": 0.94,
                           "same_vol_cagr": 0.07}}
    cen_hi = {"class_bets_are_one_pct": 0.40}
    leg("same-vol gain + better dd -> FREE_DIVERSIFICATION",
        verdict_of(mk(0.092, -0.08), cen_hi)[0] == "FREE_DIVERSIFICATION")
    leg("same-vol gain but worse dd -> DIVERSITY_BUYS_RISK_NOT_RETURN",
        verdict_of(mk(0.092, -0.12), cen_hi)[0] == "DIVERSITY_BUYS_RISK_NOT_RETURN")
    leg("same-vol loss -> CONCENTRATION_IS_THE_EDGE",
        verdict_of(mk(0.070, -0.08), cen_hi)[0] == "CONCENTRATION_IS_THE_EDGE")
    leg("same-vol flat + dd flat -> CAP_IS_COSMETIC",
        verdict_of(mk(0.085, -0.10), cen_hi)[0] == "CAP_IS_COSMETIC")
    leg("already diverse -> ALREADY_DIVERSIFIED",
        verdict_of(mk(0.092, -0.08), {"class_bets_are_one_pct": 0.0})[0] == "ALREADY_DIVERSIFIED")
    leg("a lower raw cagr alone never decides the verdict (r2157)",
        verdict_of(mk(0.092, -0.08), cen_hi)[0] != "CONCENTRATION_IS_THE_EDGE")

    # 6. the leverage reading must move a quiet series up to the anchor vol
    idx2 = pd.bdate_range("2023-01-02", periods=500)
    r2 = pd.DataFrame({"r": np.random.default_rng(21).normal(0, 0.005, 500)}, index=idx2)
    s2 = (1.0 + r2["r"]).cumprod()
    sv2, k2 = lever_cagr(s2, 0.10)
    leg("lever_cagr returns a finite cagr", np.isfinite(sv2), str(sv2))
    leg("lever_cagr scaling factor is vol-anchor over own vol",
        abs(k2 - 0.10 / (r2["r"].iloc[1:].std() * math.sqrt(252))) < 1e-9, "k=%.4f" % k2)

    # 6. render is not hand-copied: block must carry the verdict token
    block = render_block({"arms": {"A_published": {"cagr": 0.09, "vol": 0.1, "sharpe": 0.9,
                                                   "maxdd": -0.1, "worst_year": 0.01,
                                                   "turnover": 1.2}},
                          "census": {"class_bets": {"median": 1.0, "p10": 1.0, "p90": 1.0,
                                                    "min": 1.0, "max": 1.0, "n": 84},
                                     "ret_bets": {"median": 1.5, "p10": 1.0, "p90": 2.0,
                                                  "min": 1.0, "max": 2.5, "n": 84},
                                     "div_ratio": {"median": 1.1, "p10": 1.0, "p90": 1.3,
                                                   "min": 1.0, "max": 1.4, "n": 84},
                                     "class_bets_are_one": 40, "class_bets_are_one_pct": 0.476,
                                     "n_rebalances": 84, "backfilled_rebalances": 0},
                          "verdict": "FREE_DIVERSIFICATION", "verdict_reason": "test"})
    leg("render carries the verdict token", "`FREE_DIVERSIFICATION`" in block)
    leg("render states the one-bet share", "40 of 84" in block)

    print("\nSELFTEST %d/%d" % (ok, ok + len(fails)))
    if fails:
        print("FAILED:", fails)
        return 1
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        face = run(write=True)
        return check()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: run | check | selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main())
