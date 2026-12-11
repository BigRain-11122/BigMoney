"""A-share short-horizon reversal: is it stock selection, or industry rotation?

Motivation
----------
`results/stock_composite_pf.json` concluded the A-share composite book earns no
excess over the equal-weight universe on this panel (8.5% vs 8.1% full window,
12.8% vs 17.7% out of sample), and the factor IC table is short-horizon reversal
plus low volatility.  That leaves one question the composite book never answers:
**the reversal edge may be a bet on beaten-down sectors, not on beaten-down
names**.  If it is, then neutralising industry membership must destroy it -- and
if it survives, the book has a real cross-sectional edge to build on.

Method
------
Point-in-time industry membership comes from
`data/basic/sw_stock_classify_2021.xls`, which is an *event* table
(`股票代码`, `计入日期`, `行业代码`, `更新日期`) rather than a snapshot: a
classification re-assigned in 2021 is therefore invisible in 2020.  For every
panel date we take the latest `计入日期 <= d` row (ties broken by `更新日期`).
Industry level 1 is the first 2 digits of the 6-digit SW code (38 groups).

Three arms share one panel, one eligibility rule, one cost and one execution
engine (imported from `scripts/stock_composite_pf.py`, not re-implemented):
  ARM_MARKET      rank of -20d return across the whole eligible universe
  ARM_IND_DEMEAN  -20d return demeaned inside each level-1 industry, then ranked
  ARM_IND_RANK    -20d return ranked inside each level-1 industry

Cost 20bp per side on turnover, 20 names, 10- and 20-day rebalance.  Controls:
equal-weight eligible universe and CSI300, both renormalised to their own first
level (a slice starts at the level the book had already reached).

Pre-declared verdict rules
--------------------------
Written before the run; `check` re-derives them rather than trusting this text.

    arm_has_edge(arm) = OOS cagr >= ew_oos_cagr + 5.0pp  AND  OOS sharpe >= ew_oos_sharpe

    INDUSTRY_NEUTRAL_REVERSAL_EARNS_EXCESS
        at least one industry-neutral arm satisfies arm_has_edge
    REVERSAL_IS_INDUSTRY_ROTATION
        the market arm satisfies arm_has_edge but neither neutral arm does
    REVERSAL_HAS_NO_EDGE_ANYWHERE
        no arm satisfies arm_has_edge
    MIXED
        everything else (e.g. neutral arms earn but the market arm does not,
        which would mean neutralisation *creates* the edge rather than preserving it)

Honest limits
-------------
- The published `stock_composite_pf.json` face was priced on a 793-name panel; the
  panel on disk now holds 5,124 names.  The equal-weight control is re-derived
  here on today's panel, so its reading is not comparable line-for-line with the
  old face; the reproduction gate prints both.
- Execution is close-to-close (the engine's convention), not next-open.
- Industry level 1 is coarse (38 groups); a level-2 pass is a different question.
- ETF survivor bias is not present here (individual stocks), but the panel is
  restricted to names still listed today -- delisted stocks are absent, which
  biases every arm upward and reversal/industry arms unevenly.
"""
import hashlib
import importlib.util
import io
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import numpy as np
import pandas as pd

from config import PATHS


def _load_scpf():
    """Import the sibling stock engine by path (no package __init__ required)."""
    p = os.path.join(BASE, "scripts", "stock_composite_pf.py")
    spec = importlib.util.spec_from_file_location("_scpf_engine", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SC = _load_scpf()

SW_XLS = os.path.join(PATHS.basic_dir, "sw_stock_classify_2021.xls")
OUT_JSON = os.path.join(PATHS.results_dir, "stock_industry_neutral_reversal.json")
OUT_MD = os.path.join(BASE, "research", "STOCK_INDUSTRY_NEUTRAL_REVERSAL.md")

EDGE_PP = 0.05           # 5.0pp OOS excess threshold (pre-declared)
PUB_PREC = 4             # published precision, decimals


# --------------------------------------------------------------------------
# point-in-time industry membership
# --------------------------------------------------------------------------
def load_pit_industry(dates, symbols):
    """Return DataFrame(date x symbol) of level-1 SW industry code, as of each date.

    `dates` must be the panel index (sorted).  `symbols` the panel columns.
    A date before a stock's first 计入日期 gets NaN (no industry known yet).
    """
    raw = pd.read_excel(SW_XLS)
    raw = raw.copy()
    raw["sym"] = raw["股票代码"].astype(int).astype(str).str.zfill(6)
    code = raw["行业代码"].astype(str).str.zfill(6)
    raw["l1"] = code.str[:2]
    raw["dt"] = pd.to_datetime(raw["计入日期"])
    raw["upd"] = pd.to_datetime(raw["更新日期"])
    # Same (symbol, 计入日期) can appear more than once; keep the newest update.
    raw = raw.sort_values(["sym", "dt", "upd"]).drop_duplicates(["sym", "dt"], keep="last")

    wanted = set(symbols)
    raw = raw[raw["sym"].isin(wanted)]

    dates = pd.DatetimeIndex(dates)
    out = pd.DataFrame(index=dates, columns=list(symbols), dtype=object)
    last_date = dates[-1]
    for sym, g in raw.groupby("sym", sort=False):
        s = pd.Series(g["l1"].values, index=pd.DatetimeIndex(g["dt"].values))
        s = s[s.index <= last_date]
        if s.empty:
            continue
        # as-of join: union -> ffill -> restrict to panel dates
        out[sym] = s.reindex(s.index.union(dates)).ffill().reindex(dates).values
    return out


# --------------------------------------------------------------------------
# score arms
# --------------------------------------------------------------------------
def arm_market(rev):
    """Whole-market rank of the reversal signal, scaled to [-1, 1]."""
    return (rev.rank(axis=1, pct=True) - 0.5) * 2.0


def industry_demean(rev, ind):
    """Signal minus its level-1 industry mean, on every date (residuals).

    Exposed separately from the rank so `selftest` can pin that each industry's
    residuals sum to zero -- a property the ranked arm no longer preserves.
    """
    out = pd.DataFrame(np.nan, index=rev.index, columns=rev.columns, dtype=float)
    for d in rev.index:
        row_ind = ind.loc[d]
        row_rev = rev.loc[d]
        ok = row_ind.notna() & row_rev.notna()
        if not ok.any():
            continue
        codes = row_ind[ok]
        vals = row_rev[ok]
        resid = vals - vals.groupby(codes).transform("mean")
        out.loc[d, resid.index] = resid.values
    return out


def industry_rank(rev, ind):
    """Signal ranked inside each level-1 industry, scaled to [-1, 1]."""
    out = pd.DataFrame(np.nan, index=rev.index, columns=rev.columns, dtype=float)
    for d in rev.index:
        row_ind = ind.loc[d]
        row_rev = rev.loc[d]
        ok = row_ind.notna() & row_rev.notna()
        if not ok.any():
            continue
        codes = row_ind[ok]
        vals = row_rev[ok]
        r = vals.groupby(codes).rank(pct=True)
        out.loc[d, r.index] = (r - 0.5) * 2.0
    return out


def arm_industry(rev, ind, mode):
    """Industry-neutral score.

    mode='demean': subtract the industry mean, then rank the residuals across the
                   whole market (so the edge is measured, not the scale).
    mode='rank'  : rank the signal inside each industry and use that rank.
    """
    if mode == "demean":
        resid = industry_demean(rev, ind)
        return (resid.rank(axis=1, pct=True) - 0.5) * 2.0
    if mode == "rank":
        return industry_rank(rev, ind)
    raise ValueError(mode)


# --------------------------------------------------------------------------
# backtest with holdings snapshots (byte-identical to SC.run_portfolio)
# --------------------------------------------------------------------------
def run_with_holdings(close, amt, score, rebal, start=None, n_hold=None):
    """Same arithmetic as `SC.run_portfolio`, plus the rebalance-date holdings.

    `selftest` pins that the equity curve and turnover match `SC.run_portfolio`
    bit-for-bit on a random score, so this is not a second engine.
    """
    start = SC.START if start is None else start
    n_hold = SC.N_HOLD if n_hold is None else n_hold
    hist = close.notna().cumsum()
    elig = (amt >= SC.MIN_AMT) & (hist >= SC.MIN_HIST)
    score = score.where(elig)
    px = close.ffill()
    ret = px.pct_change()
    dates = [d for d in px.index if d >= pd.Timestamp(start)]
    rebal_days = set(dates[::rebal])
    equity, held, curve, turns, nreb, snaps = 1.0, {}, [], 0.0, 0, []
    for i, d in enumerate(dates[:-1]):
        if d in rebal_days:
            s = score.loc[d].dropna()
            if len(s) >= n_hold:
                new = {p: 1.0 / n_hold for p in s.nlargest(n_hold).index}
                turn = sum(abs(new.get(k, 0.0) - held.get(k, 0.0)) for k in set(new) | set(held))
                equity *= (1.0 - SC.COST * turn)
                turns += turn
                nreb += 1
                held = new
                snaps.append((d, list(new)))
        if held:
            nd = dates[i + 1]
            r = 0.0
            for p, w in held.items():
                rp = ret.at[nd, p] if p in ret.columns else np.nan
                if np.isfinite(rp):
                    r += w * rp
            equity *= (1.0 + r)
        curve.append((d, equity))
    return pd.Series(dict(curve)), (turns / nreb if nreb else 0.0), snaps


# --------------------------------------------------------------------------
# industry concentration of the held book
# --------------------------------------------------------------------------
def concentration(snaps, ind):
    hhis, tops, nind = [], [], []
    for d, syms in snaps:
        row = ind.loc[d]
        codes = [row.get(s) for s in syms]
        codes = [c for c in codes if isinstance(c, str) and c]
        if not codes:
            continue
        vc = pd.Series(codes).value_counts(normalize=True)
        hhis.append(float((vc ** 2).sum()))
        tops.append(float(vc.iloc[0]))
        nind.append(int(len(vc)))
    if not hhis:
        return {"rebalances": 0}
    return {
        "rebalances": len(hhis),
        "hhi_median": round(float(np.median(hhis)), 4),
        "hhi_mean": round(float(np.mean(hhis)), 4),
        "top_industry_share_median": round(float(np.median(tops)), 4),
        "industries_held_median": int(np.median(nind)),
        "industries_held_max": int(max(nind)),
        "raw_hhi": hhis,
        "raw_top": tops,
    }


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------
def build(with_holdings=True, quiet=False):
    prices = SC.load_universe()
    close = pd.DataFrame({s: p["close"] for s, p in prices.items()}).sort_index().replace(0.0, np.nan)
    openp = pd.DataFrame({s: p["open"] for s, p in prices.items()}).sort_index()
    vol = pd.DataFrame({s: p["volume"] for s, p in prices.items()}).sort_index()
    amt = (close * vol).rolling(20, min_periods=10).median()
    if not quiet:
        print("panel:", close.shape, close.index.min().date(), close.index.max().date())

    rev = -close.pct_change(20)          # 20-day reversal, positive = laggard
    rev = rev.loc[rev.index >= pd.Timestamp(SC.START)]

    ind = load_pit_industry(rev.index, rev.columns)
    if not quiet:
        cov = ind.notna().any(axis=1)
        print("industry coverage: %d/%d dates have at least one classified name; "
              "names classified on the last date: %d/%d"
              % (int(cov.sum()), len(ind), int(ind.iloc[-1].notna().sum()), ind.shape[1]))

    arms = {
        "ARM_MARKET": arm_market(rev),
        "ARM_IND_DEMEAN": arm_industry(rev, ind, "demean"),
        "ARM_IND_RANK": arm_industry(rev, ind, "rank"),
    }

    runs = []
    conc = {}
    for name, score in arms.items():
        for rebal in SC.REBAL:
            if with_holdings:
                ser, turn, snaps = run_with_holdings(close, amt, score, rebal)
                conc["%s_r%d" % (name, rebal)] = concentration(snaps, ind)
            else:
                ser, turn = SC.run_portfolio(close, openp, amt, score, rebal)
            for lbl, sl in (("full", ser), ("is_2020_2023", ser[ser.index <= SC.IS_END]),
                            ("oos_2024_plus", ser[ser.index > SC.IS_END])):
                m = SC.metrics(sl, "%s_r%d_%s" % (name, rebal, lbl))
                m["turnover_per_rebal"] = round(turn, 3)
                runs.append(m)
                if not quiet:
                    print(m)

    # ---- controls: equal-weight eligible universe, CSI300 -------------------
    hist = close.notna().cumsum()
    elig = (amt >= SC.MIN_AMT) & (hist >= SC.MIN_HIST)
    px = close.ffill()
    ret = px.pct_change()
    dates = [d for d in px.index if d >= pd.Timestamp(SC.START)]
    rbd = set(dates[::20])
    eq, held, curve = 1.0, [], []
    for i, d in enumerate(dates[:-1]):
        if d in rbd:
            held = elig.loc[d][elig.loc[d]].index.tolist()
        if held:
            r = ret.loc[dates[i + 1], held].mean()
            if np.isfinite(r):
                eq *= (1.0 + r)
        curve.append((d, eq))
    ew = pd.Series(dict(curve))

    controls = {}
    for lbl, sl in (("full", ew), ("is_2020_2023", ew[ew.index <= SC.IS_END]),
                    ("oos_2024_plus", ew[ew.index > SC.IS_END])):
        m = SC.metrics(sl, "ew_universe_%s" % lbl)
        controls["ew_universe_%s" % lbl] = m
        if not quiet:
            print(m)

    bench = None
    bp = os.path.join(PATHS.basic_dir, "csi300.csv")
    if os.path.exists(bp):
        bench = pd.read_csv(bp, parse_dates=["date"]).set_index("date")["close"]
    if bench is not None:
        b = bench[bench.index >= pd.Timestamp(SC.START)]
        b = b / b.iloc[0]
        for lbl, sl in (("full", b), ("is_2020_2023", b[b.index <= SC.IS_END]),
                        ("oos_2024_plus", b[b.index > SC.IS_END])):
            m = SC.metrics(sl, "csi300_%s" % lbl)
            controls["csi300_%s" % lbl] = m
            if not quiet:
                print(m)

    # ---- verdicts ----------------------------------------------------------
    ew_oos = controls["ew_universe_oos_2024_plus"]

    def edge(arm_key):
        m = [r for r in runs if r["label"] == "%s_r20_oos_2024_plus" % arm_key]
        if not m:
            return None
        m = m[0]
        return {
            "arm": arm_key,
            "oos_cagr": m.get("cagr"),
            "oos_sharpe": m.get("sharpe"),
            "excess_pp_vs_ew": round(float(m.get("cagr", 0)) - float(ew_oos.get("cagr", 0)), 4),
            "passes": bool(
                float(m.get("cagr", -9)) - float(ew_oos.get("cagr", 0)) >= EDGE_PP
                and float(m.get("sharpe", -9)) >= float(ew_oos.get("sharpe", 9))
            ),
        }

    edges = {k: edge(k) for k in ("ARM_MARKET", "ARM_IND_DEMEAN", "ARM_IND_RANK")}
    market_ok = edges["ARM_MARKET"]["passes"]
    neutral_ok = [edges[k]["passes"] for k in ("ARM_IND_DEMEAN", "ARM_IND_RANK")]
    if any(neutral_ok):
        verdict = "INDUSTRY_NEUTRAL_REVERSAL_EARNS_EXCESS"
    elif market_ok:
        verdict = "REVERSAL_IS_INDUSTRY_ROTATION"
    elif not any(neutral_ok) and not market_ok:
        verdict = "REVERSAL_HAS_NO_EDGE_ANYWHERE"
    else:  # pragma: no cover - exhaustive above
        verdict = "MIXED"

    out = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": str(close.index[-1].date()),
        "panel_digest": _panel_digest(close, openp, vol),
        "panel": {"names": int(close.shape[1]), "bars": int(close.shape[0]),
                  "first": str(close.index.min().date()), "last": str(close.index.max().date())},
        "params": {
            "signal": "-20d return (rev_20)",
            "n_hold": SC.N_HOLD, "rebal": list(SC.REBAL),
            "cost_per_side": SC.COST, "min_amt": SC.MIN_AMT, "min_hist": SC.MIN_HIST,
            "is_end": SC.IS_END, "start": SC.START,
            "execution": "close-to-close (engine convention)",
            "industry_source": "data/basic/sw_stock_classify_2021.xls (point-in-time)",
            "industry_level": "SW level 1 (first 2 of 6 digits)",
            "edge_threshold_pp": EDGE_PP,
        },
        "verdict": verdict,
        "verdict_rules": {
            "arm_has_edge": "OOS cagr >= ew_oos_cagr + %.1fpp AND OOS sharpe >= ew_oos_sharpe" % (EDGE_PP * 100),
            "INDUSTRY_NEUTRAL_REVERSAL_EARNS_EXCESS": "at least one industry-neutral arm has edge",
            "REVERSAL_IS_INDUSTRY_ROTATION": "market arm has edge, neither neutral arm does",
            "REVERSAL_HAS_NO_EDGE_ANYWHERE": "no arm has edge",
            "MIXED": "otherwise (e.g. neutralisation creates the edge)",
        },
        "edges": edges,
        "runs": runs,
        "controls": controls,
        "concentration": conc,
        "metric_basis": "equity-curve slices renormalised to each slice own first level",
    }
    return out


# --------------------------------------------------------------------------
# check: re-derive and compare at published precision
# --------------------------------------------------------------------------
def _pub(x):
    return round(float(x), PUB_PREC)


def _panel_digest(close, openp, vol):
    """Content fingerprint of the panel the readings were priced on (r2611).

    The updater keeps writing names for hours after a `run`, so the cutoff alone
    cannot tell "inputs moved" from "the code is non-deterministic".  Hash the
    matrices themselves -- NaN normalised to one sentinel so a rewrite that
    changes nothing hashes the same.
    """
    h = hashlib.sha256()
    for name, df in (("close", close), ("open", openp), ("vol", vol)):
        h.update(name.encode("ascii"))
        h.update(str(list(df.shape)).encode("ascii"))
        h.update("\x1f".join(df.columns.astype(str)).encode("utf-8"))
        a = np.ascontiguousarray(df.to_numpy(dtype="float64", copy=True))
        a[~np.isfinite(a)] = -1.0e308
        h.update(a.tobytes())
    return h.hexdigest()[:16]


def _stale_reason(pub, cur):
    """Return (kind, msg) when the two faces are not comparable, else None.

    STALE_CUTOFF   the panel grew another bar
    STALE_CONTENT  same cutoff, but the panel bytes underneath moved
    Legacy faces without a digest stay comparable (backward compatible).
    """
    pc, cc = pub.get("evidence_cutoff"), cur.get("evidence_cutoff")
    if pc != cc:
        return ("STALE_CUTOFF", "evidence_cutoff %s -> %s" % (pc, cc))
    pd, cd = pub.get("panel_digest"), cur.get("panel_digest")
    if pd and cd and pd != cd:
        return ("STALE_CONTENT",
                "panel moved under the same cutoff %s (%s -> %s) -- the updater "
                "filled names after publish; re-run to republish" % (cc, pd, cd))
    return None


def panel_check():
    """Cheap gate: has the panel under the published face moved? (r2743)

    I/O only -- no replay.  A full `check` re-derives the entire book (~17 min),
    which cannot be a per-round chain tax; this reads the panel, stamps its
    digest and lets the chain pay one `run` only when the panel really moved.
    """
    pub = json.load(io.open(OUT_JSON, encoding="utf-8"))
    prices = SC.load_universe()
    close = pd.DataFrame({s: p["close"] for s, p in prices.items()}).sort_index().replace(0.0, np.nan)
    openp = pd.DataFrame({s: p["open"] for s, p in prices.items()}).sort_index()
    vol = pd.DataFrame({s: p["volume"] for s, p in prices.items()}).sort_index()
    cur = {"evidence_cutoff": str(close.index[-1].date()),
           "panel_digest": _panel_digest(close, openp, vol)}
    stale = _stale_reason(pub, cur)
    if stale is not None:
        print("STALE: %s" % stale[1])
        return 3
    print("panel OK: cutoff=%s digest=%s names=%d bars=%d"
          % (cur["evidence_cutoff"], cur["panel_digest"], close.shape[1], close.shape[0]))
    return 0


def check():
    pub = json.load(io.open(OUT_JSON, encoding="utf-8"))
    cur = build(with_holdings=False, quiet=True)
    drift = []
    stale = _stale_reason(pub, cur)
    if stale is not None:
        # Inputs moved: not a defect, the chain's cue to re-derive (r1850/r2475).
        # rc=3 so a driver can tell heal from red.
        print("STALE: %s" % stale[1])
        print("check STALE (%s) -- re-run `run` to republish against the new panel" % stale[0])
        return 3
    pmap = {r["label"]: r for r in pub["runs"]}
    cmap = {r["label"]: r for r in cur["runs"]}
    for lbl, r in cmap.items():
        if lbl not in pmap:
            continue
        for k in ("cagr", "sharpe", "maxdd", "vol"):
            if k in r and k in pmap[lbl] and _pub(r[k]) != _pub(pmap[lbl][k]):
                drift.append("%s.%s %s -> %s" % (lbl, k, _pub(pmap[lbl][k]), _pub(r[k])))
    for lbl, r in cur["controls"].items():
        p = pub["controls"].get(lbl)
        if not p:
            continue
        for k in ("cagr", "sharpe", "maxdd"):
            if k in r and k in p and _pub(r[k]) != _pub(p[k]):
                drift.append("control.%s.%s %s -> %s" % (lbl, k, _pub(p[k]), _pub(r[k])))
    if pub.get("verdict") != cur["verdict"]:
        drift.append("verdict %s -> %s" % (pub.get("verdict"), cur["verdict"]))
    if drift:
        print("STALE / MISMATCH (%d):" % len(drift))
        for d in drift[:40]:
            print("  " + d)
        return 1
    print("check OK: verdict=%s names=%d bars=%d cutoff=%s"
          % (cur["verdict"], cur["panel"]["names"], cur["panel"]["bars"], cur["evidence_cutoff"]))
    return 0


# --------------------------------------------------------------------------
# render: Chinese CEO page
# --------------------------------------------------------------------------
def render():
    d = json.load(io.open(OUT_JSON, encoding="utf-8"))
    ew = d["controls"]["ew_universe_full"]
    ewo = d["controls"]["ew_universe_oos_2024_plus"]
    dm = [r for r in d["runs"] if r["label"] == "ARM_IND_DEMEAN_r20_full"][0]
    rk = [r for r in d["runs"] if r["label"] == "ARM_IND_RANK_r20_full"][0]
    mk = [r for r in d["runs"] if r["label"] == "ARM_MARKET_r20_full"][0]
    dmo = [r for r in d["runs"] if r["label"] == "ARM_IND_DEMEAN_r20_oos_2024_plus"][0]
    rko = [r for r in d["runs"] if r["label"] == "ARM_IND_RANK_r20_oos_2024_plus"][0]
    mko = [r for r in d["runs"] if r["label"] == "ARM_MARKET_r20_oos_2024_plus"][0]
    c = d["concentration"]
    lines = []
    A = lines.append
    A("# 反转的收益，是选股还是选行业？")
    A("")
    A("> 数据截止 **%s**。本页由 `scripts/stock_industry_neutral_reversal.py` 生成，"
      "读数全部来自 `results/stock_industry_neutral_reversal.json`；`--check` 负责重算逐位比对。" % d["evidence_cutoff"])
    A("")
    A("**一句话**：把每只股票的行业归属按住不动（申万一级、按时点归属），"
      "再问同一个 20 日反转信号还有没有钱——判词 **%s**。" % d["verdict"])
    A("")
    A("## 一、三个臂，同一份面板、同一份成本")
    A("")
    A("面板 **%d 只股票 / %d 根日线**（%s → %s），20 只等权，20bp 一边，10 日与 20 日调仓。"
      % (d["panel"]["names"], d["panel"]["bars"], d["panel"]["first"], d["panel"]["last"]))
    A("")
    A("| 臂 | 全窗年化 | 全窗夏普 | 全窗回撤 | 样本外年化 | 样本外夏普 | 样本外回撤 |")
    A("|---|---|---|---|---|---|---|")
    for lbl, f, o in (("全市场排序", mk, mko), ("行业内去均值", dm, dmo), ("行业内排序", rk, rko)):
        A("| %s | %+.2f%% | %.3f | %.2f%% | %+.2f%% | %.3f | %.2f%% |"
          % (lbl, f["cagr"] * 100, f["sharpe"], f["maxdd"] * 100,
             o["cagr"] * 100, o["sharpe"], o["maxdd"] * 100))
    A("| 同池等权（对照） | %+.2f%% | %.3f | %.2f%% | %+.2f%% | %.3f | %.2f%% |"
      % (ew["cagr"] * 100, ew["sharpe"], ew["maxdd"] * 100,
         ewo["cagr"] * 100, ewo["sharpe"], ewo["maxdd"] * 100))
    A("")
    A("## 二、行业中性化付了多少钱")
    A("")
    A("| 臂 | 样本外超额（对同池等权） | 是否过 5pp 门 | 持仓行业集中度 HHI（中位） | 最大行业占比（中位） | 持有行业数（中位） |")
    A("|---|---|---|---|---|---|")
    for lbl, key, e in (("全市场排序", "ARM_MARKET_r20", d["edges"]["ARM_MARKET"]),
                        ("行业内去均值", "ARM_IND_DEMEAN_r20", d["edges"]["ARM_IND_DEMEAN"]),
                        ("行业内排序", "ARM_IND_RANK_r20", d["edges"]["ARM_IND_RANK"])):
        cc = c.get(key, {})
        A("| %s | %+.2fpp | %s | %s | %s | %s |"
          % (lbl, e["excess_pp_vs_ew"] * 100, "是" if e["passes"] else "否",
             cc.get("hhi_median", "—"), cc.get("top_industry_share_median", "—"),
             cc.get("industries_held_median", "—")))
    A("")
    A("HHI 越接近 1 越集中（全押一个行业）。如果行业中性臂的 HHI 明显低于全市场臂，"
      "说明它确实按行业分散了；钱少了多少，就是「分散」的价钱。")
    A("")
    A("## 三、怎么读这个判词")
    A("")
    A("- 判词 **%s** 由文件头预声明的规则算出，`check` 重算而不是自证。" % d["verdict"])
    A("- 门是「样本外年化至少比同池等权多 5pp，且夏普不降」。这是**预声明**的线，不是看过结果后调出来的。")
    A("- 这是**同一份面板**的三次重放，不是三份独立历史；它们高度相关，"
      "所以不能把三个臂当成三条独立证据去数。")
    A("")
    A("## 四、局限（如实写）")
    A("")
    A("- 已发布的 `stock_composite_pf.json` 是在 793 只的旧面板上读的，"
      "今天盘上的面板有 %d 只；本页的等权对照是**今天**重算的，与旧面不能逐行相减。" % d["panel"]["names"])
    A("- 执行口径是收盘对收盘（引擎惯例），不是次日开盘。")
    A("- 申万一级只有 38 个组，更细的二级行业是另一个问题，本页没答。")
    A("- 面板只含今天仍在交易的股票，退市股缺席，所有臂都因此偏高，"
      "而反转与行业臂偏高得不一样多——这是本页无法消除的偏差。")
    A("")
    A("## 五、这张面的尺子")
    A("")
    A("- 面里记了面板内容指纹 `panel_digest` = `%s`（close/open/vol 三矩阵，"
      "非有限值归一后取 sha256 前 16 位）。面板重写但内容不变时指纹不动——量的是内容，"
      "不是写入时间。" % d.get("panel_digest", "—"))
    A("- `panel-check` 只读面板、不算回测（约 2 分钟），回答「面板有没有动」；"
      "`check` 会整张重推（约 17 分钟）才比读数。链上挂的是前者：只有它报 STALE 才付一次 `run`。")
    A("- 2026-12-11 06:51 首次发布后，采集器又补写了约 770 只票的日线（截止日仍是 12-10），"
      "30 个读数因此移动；旧检查把「输入移动」读成「读数错」。本版把两件事分开："
      "**STALE = 重推，MISMATCH = 缺陷**。")
    A("")
    io.open(OUT_MD, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("rendered", OUT_MD, os.path.getsize(OUT_MD), "bytes")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------
def _selftest():
    ok = 0
    fail = []

    def leg(name, cond):
        nonlocal ok
        if cond:
            ok += 1
            print("  PASS %s" % name)
        else:
            fail.append(name)
            print("  FAIL %s" % name)

    # L1: as-of industry -- a re-assignment in 2021 is invisible in 2020
    dates = pd.DatetimeIndex(["2020-01-02", "2021-01-04", "2022-01-04"])
    raw = pd.DataFrame({
        "股票代码": [1, 1],
        "计入日期": pd.to_datetime(["2015-01-01", "2021-01-01"]),
        "行业代码": ["480101", "220101"],
        "更新日期": pd.to_datetime(["2015-01-01", "2021-01-01"]),
    })
    import tempfile
    tmp = os.path.join(tempfile.gettempdir(), "_sw_pit_test.xlsx")
    raw.to_excel(tmp, index=False)
    global SW_XLS
    saved = SW_XLS
    SW_XLS = tmp
    ind = load_pit_industry(dates, ["000001"])
    SW_XLS = saved
    leg("L1 pit: 2020 sees 48", ind.loc[dates[0], "000001"] == "48")
    leg("L2 pit: 2022 sees 22", ind.loc[dates[2], "000001"] == "22")
    leg("L3 pit: no forward leak", ind.loc[dates[0], "000001"] != "22")

    # L4: same-(sym, 计入日期) duplicates keep the newest 更新日期
    raw2 = pd.DataFrame({
        "股票代码": [2, 2],
        "计入日期": pd.to_datetime(["2015-01-01", "2015-01-01"]),
        "行业代码": ["110101", "440101"],
        "更新日期": pd.to_datetime(["2015-01-01", "2020-01-01"]),
    })
    tmp2 = os.path.join(tempfile.gettempdir(), "_sw_pit_test2.xlsx")
    raw2.to_excel(tmp2, index=False)
    SW_XLS = tmp2
    ind2 = load_pit_industry(pd.DatetimeIndex(["2022-01-04"]), ["000002"])
    SW_XLS = saved
    leg("L4 pit: duplicate date keeps newest update", ind2.iloc[0, 0] == "44")

    # L5: industry demean leaves each industry with zero cross-sectional mean
    rev = pd.DataFrame(
        [[1.0, 3.0, 10.0, 20.0]],
        index=pd.DatetimeIndex(["2020-01-02"]), columns=list("ABCD"))
    indx = pd.DataFrame([["11", "11", "22", "22"]],
                        index=rev.index, columns=list("ABCD"))
    resid = industry_demean(rev, indx)
    leg("L5 demean: industry 11 residuals sum to zero", abs(float(resid.loc[:, ["A", "B"]].sum(axis=1).iloc[0])) < 1e-12)
    leg("L6 demean: industry 22 residuals sum to zero", abs(float(resid.loc[:, ["C", "D"]].sum(axis=1).iloc[0])) < 1e-12)
    sc = arm_industry(rev, indx, "demean")
    leg("L7 demean arm: ordering kept inside industry (A < B)", float(sc.loc[:, "A"].iloc[0]) < float(sc.loc[:, "B"].iloc[0]))

    # L8: industry rank is monotone inside the industry and bounded
    rk = arm_industry(rev, indx, "rank")
    leg("L8 rank: bounded in [-1,1]", bool(((rk >= -1 - 1e-12) & (rk <= 1 + 1e-12)).all().all()))
    leg("L9 rank: A < B inside industry", float(rk.loc[:, "A"].iloc[0]) < float(rk.loc[:, "B"].iloc[0]))

    # L10: market rank is bounded and monotone
    mr = arm_market(rev)
    leg("L10 market rank: A is smallest", float(mr.loc[:, "A"].iloc[0]) == float(mr.min(axis=1).iloc[0]))
    leg("L11 market rank: monotone with signal", bool((mr.loc[:, "A"].iloc[0] < mr.loc[:, "D"].iloc[0])))

    # L12: run_with_holdings equals SC.run_portfolio on a random score
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2020-01-01", periods=120)
    syms = ["S%02d" % i for i in range(40)]
    close = pd.DataFrame(
        100 * np.exp(np.cumsum(rng.normal(0, 0.01, (120, 40)), axis=0)),
        index=idx, columns=syms)
    amt = pd.DataFrame(5e8, index=idx, columns=syms)   # everyone eligible
    score = pd.DataFrame(rng.normal(0, 1, (120, 40)), index=idx, columns=syms)
    a, ta, _ = run_with_holdings(close, amt, score, 20)
    b, tb = SC.run_portfolio(close, None, amt, score, 20)
    leg("L12 engine identity: curve matches", bool(np.allclose(a.values, b.values, rtol=0, atol=1e-15)))
    leg("L13 engine identity: turnover matches", abs(ta - tb) < 1e-12)

    # L14: concentration of a fully concentrated book is HHI 1
    ind_c = pd.DataFrame([["11"] * 20], index=idx[:1], columns=syms[:20])
    cc = concentration([(idx[0], syms[:20])], ind_c)
    leg("L14 concentration: single industry -> HHI 1", abs(cc["hhi_median"] - 1.0) < 1e-12)
    # L15: an even two-industry book has HHI .5
    ind_c2 = pd.DataFrame([["11"] * 10 + ["22"] * 10], index=idx[:1], columns=syms[:20])
    cc2 = concentration([(idx[0], syms[:20])], ind_c2)
    leg("L15 concentration: two even industries -> HHI .5", abs(cc2["hhi_median"] - 0.5) < 1e-12)

    # L16: metrics renormalises a slice to its own first level (r2688)
    s = pd.Series(1.01 ** np.arange(40), index=pd.bdate_range("2020-01-01", periods=40))
    m = SC.metrics(s, "t")
    leg("L16 metrics: slice growth measured from its own first level",
        abs(m["total"] - (float(s.iloc[-1]) / float(s.iloc[0]) - 1)) < 1e-4)

    # L17: cost arithmetic -- one full 100% turnover costs exactly COST
    idx3 = pd.bdate_range("2020-01-01", periods=300)   # clears MIN_HIST=250
    eq_series, turn1, _ = run_with_holdings(
        pd.DataFrame(1.0, index=idx3, columns=["A", "B"]),
        pd.DataFrame(5e8, index=idx3, columns=["A", "B"]),
        pd.DataFrame([[2.0, 1.0]] * 300, index=idx3, columns=["A", "B"]), 20, n_hold=2)
    leg("L17 cost: two rebalances, one side of total turnover", abs(turn1 - 0.5) < 1e-12)
    leg("L18 cost: equity drops by exactly one side of cost",
        abs(float(eq_series.iloc[-1]) - (1.0 - SC.COST)) < 1e-12)

    # L19-L24: the staleness gate keeps three questions apart (r2611/r2475).
    c1 = pd.DataFrame([[1.0, np.nan], [2.0, 3.0]], index=idx[:2], columns=["A", "B"])
    c2 = c1.copy()
    leg("L19 digest: identical panels hash the same",
        _panel_digest(c1, c1, c1) == _panel_digest(c2, c2, c2))
    c3 = c1.copy()
    c3.iloc[0, 0] = 1.000001
    leg("L20 digest: one-cell change moves it",
        _panel_digest(c1, c1, c1) != _panel_digest(c3, c1, c1))
    r21 = _stale_reason({"evidence_cutoff": "2026-12-10", "panel_digest": "aaaa"},
                        {"evidence_cutoff": "2026-12-10", "panel_digest": "bbbb"})
    leg("L21 gate: same cutoff + moved panel -> STALE_CONTENT (not MISMATCH)",
        r21 is not None and r21[0] == "STALE_CONTENT")
    r22 = _stale_reason({"evidence_cutoff": "2026-12-09", "panel_digest": "aaaa"},
                        {"evidence_cutoff": "2026-12-10", "panel_digest": "aaaa"})
    leg("L22 gate: cutoff move -> STALE_CUTOFF", r22 is not None and r22[0] == "STALE_CUTOFF")
    leg("L23 gate: identical faces -> comparable",
        _stale_reason({"evidence_cutoff": "2026-12-10", "panel_digest": "a"},
                      {"evidence_cutoff": "2026-12-10", "panel_digest": "a"}) is None)
    leg("L24 gate: legacy face without digest stays comparable",
        _stale_reason({"evidence_cutoff": "2026-12-10"},
                      {"evidence_cutoff": "2026-12-10", "panel_digest": "a"}) is None)

    print("\nselftest %d/%d PASS" % (ok, ok + len(fail)))
    if fail:
        print("FAILED:", fail)
        return 1
    return 0


def main(argv):
    if not argv or argv[0] == "run":
        out = build()
        with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print("saved", OUT_JSON)
        return 0
    if argv[0] == "check":
        return check()
    if argv[0] in ("panel-check", "panel_check"):
        return panel_check()
    if argv[0] == "render":
        return render()
    if argv[0] == "--selftest" or argv[0] == "selftest":
        return _selftest()
    print("usage: run | check | panel-check | render | --selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
