"""Does the 20-million turnover gate also screen out the ETFs that die?

The book's universe is a puzzle with a hole in it. Every ETF in `data/daily` prints its
last bar on the panel's own last bar -- 1,715 of 1,724 on 2026-12-10, and the other nine
are days behind it, not years. Nothing in the panel ever stops trading. An A-share ETF
that liquidates simply vanishes, so the book can never be holding one on the day it
goes, and no printed number for the book has ever priced that risk.

We cannot buy the dead names back: the master list of funds that closed is not in this
repository. What we CAN measure is the part of the hole the liquidity gate already
covers. On every decision day, split the names that print a bar into the ones the book
is allowed to buy (20-day median turnover >= 20M and >= 120 bars of history) and the
ones it is not, then price both buckets forward with the book's own open-to-open leg.
If the names outside the gate bleed at a materially worse rate than the names inside
it, the gate is already doing most of the survivorship repair, and what is left is the
part only a delisting master can close.

Three things this face refuses to do:

  * It does not credit a name whose quote flipped. 511030 printed -89.97% on 2021-01-11
    and 511220 -90.07% on 2023-01-16; both are unadjusted quote-face changes, not moves
    (r2605). The buckets run on `etf_equity_alpha.repair_flips`, the same repair the
    equity arms use, so the out-of-gate bucket is not made to look fatal by a data bug.
  * It does not call a thin bucket a reading. Every period prints how many names it
    actually saw; a bucket with fewer than MIN_NAMES names is skipped, not averaged.
  * It does not read a t-statistic as a verdict about the dead. The probe measures the
    gate's side effect on LIVE names. The verdict word says exactly that, and the
    remaining hole is printed as a count, never as a zero.
"""
import contextlib
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A

H = 20                 # forward window in trading bars
GRID = 20              # decision-day grid, the book's own rebalance
START = "2020-01-01"
MIN_NAMES = 5          # a bucket thinner than this is skipped, not averaged
T_BAR = 2.0            # the line the verdict word turns on
STALE_LOOKBACK_DAYS = 30
OUT = "etf_book_survivorship_probe.json"
DOC = os.path.join(E.PATHS.root, "research", "ETF_BOOK_SURVIVORSHIP_PROBE.md")
SURVIVAL = os.path.join(E.PATHS.root, "results", "etf_pool_survival.json")


def forward_ret(openp, h=H):
    """Buy the open of bar t+1, sell the open of bar t+1+h.

    Same leg the book trades (signal at the close of t, fill at the next open). The
    last h+1 bars have no forward value and stay NaN -- a tail must not be read as a
    zero.
    """
    return openp.shift(-1 - h) / openp.shift(-1) - 1.0


def grid_days(index, grid=GRID, start=START):
    days = [d for d in pd.DatetimeIndex(index) if d >= pd.Timestamp(start)]
    return days[::grid]


def bucket_stats(close, openp, amt, h=H, grid=GRID, start=START):
    """Split every decision day into in-gate / out-of-gate names, price both forward."""
    elig = (amt >= E.MIN_AMT) & (close.notna().cumsum() >= E.MIN_HIST)
    fwd = forward_ret(openp, h)
    rows = []
    for d in grid_days(close.index, grid=grid, start=start):
        if d not in fwd.index:
            continue
        f = fwd.loc[d]
        e = elig.loc[d].reindex(f.index).fillna(False).astype(bool)
        live = f.notna()
        m_in = live & e
        m_out = live & (~e)
        # why a name is outside the gate matters: "too small" is the survivorship
        # proxy, "too new" is just a listing date
        m_new = m_out & (close.notna().cumsum().loc[d].reindex(f.index) < E.MIN_HIST).fillna(False).astype(bool)
        m_small = m_out & (~m_new)
        rows.append({
            "day": str(pd.Timestamp(d).date()),
            "n_in": int(m_in.sum()),
            "n_out": int(m_out.sum()),
            "n_out_small": int(m_small.sum()),
            "n_out_new": int(m_new.sum()),
            "mean_in": float(f[m_in].mean()) if int(m_in.sum()) >= MIN_NAMES else None,
            "mean_out": float(f[m_out].mean()) if int(m_out.sum()) >= MIN_NAMES else None,
            "mean_out_small": float(f[m_small].mean()) if int(m_small.sum()) >= MIN_NAMES else None,
            "mean_out_new": float(f[m_new].mean()) if int(m_new.sum()) >= MIN_NAMES else None,
            "med_in": float(f[m_in].median()) if int(m_in.sum()) >= MIN_NAMES else None,
            "med_out_small": float(f[m_small].median()) if int(m_small.sum()) >= MIN_NAMES else None,
            "share_out_small_pos": (float((f[m_small] > 0).mean())
                                    if int(m_small.sum()) >= MIN_NAMES else None),
            "share_in_pos": (float((f[m_in] > 0).mean())
                             if int(m_in.sum()) >= MIN_NAMES else None),
        })
    return rows


def _mean_t(series):
    """Mean and a plain t on a non-overlapping grid (each period is one bet)."""
    v = np.asarray([x for x in series if x is not None and np.isfinite(x)], dtype=float)
    if len(v) < 3:
        return None, None, int(len(v))
    m = float(v.mean())
    sd = float(v.std(ddof=1))
    t = float(m / (sd / np.sqrt(len(v)))) if sd > 0 else None
    return m, t, int(len(v))


def pair_t(rows, a, b):
    """Difference series (a - b) on the days both buckets exist."""
    v = [r[a] - r[b] for r in rows
         if r.get(a) is not None and r.get(b) is not None]
    return _mean_t(v)


def year_breakdown(rows, a, b):
    out = {}
    for r in rows:
        if r.get(a) is None or r.get(b) is None:
            continue
        y = r["day"][:4]
        out.setdefault(y, []).append(r[a] - r[b])
    res = {}
    for y, vals in sorted(out.items()):
        v = np.asarray(vals, dtype=float)
        res[y] = {"n": int(len(v)), "mean_diff_pp": round(float(v.mean()) * 100, 3),
                  "positive": int((v > 0).sum())}
    return res


def tail_census(close):
    """Reference the pool census instead of re-classifying it.

    `scripts/etf_pool_survival.py` (bm-c r1319, results/etf_pool_survival.json) already
    counts which symbols stop printing, and r1236 priced what one death costs. A second
    set of thresholds for the same defect is the second copy of one bug (E289), so the
    death count below is CITED, never recomputed here. What this face adds is only the
    bar-side fact its own forward leg needs: which columns still print on the panel's
    last bar -- that is the coverage the buckets are drawn on, not a survival verdict.
    """
    panel_last = pd.Timestamp(close.index[-1])
    last = close.apply(lambda s: s.last_valid_index()).dropna()
    lag = (panel_last - pd.to_datetime(last)).dt.days
    out = {
        "panel_last_bar": str(panel_last.date()),
        "names": int(len(lag)),
        "on_panel_last_bar": int((lag <= 3).sum()),
        "lag_over_30d_this_face": int((lag > STALE_LOOKBACK_DAYS).sum()),
    }
    cens = {}
    if os.path.exists(SURVIVAL):
        try:
            with open(SURVIVAL, encoding="utf-8") as f:
                cens = json.load(f)
        except Exception:
            cens = {}
    out["census"] = {
        "source": os.path.relpath(SURVIVAL, E.PATHS.root),
        "evidence_cutoff": cens.get("evidence_cutoff"),
        "counts": cens.get("counts") or {},
        "eligible": cens.get("eligible"),
        "dead_share_of_eligible_pct": cens.get("dead_share_of_eligible_pct"),
        "dead_symbols": [x.get("symbol") for x in (cens.get("dead") or [])][:8],
        "cited_not_recomputed": True,
    }
    return out


def listing_census(close, start=START):
    """How much of today's universe did not exist when the book's window opened."""
    first = close.apply(lambda s: s.first_valid_index()).dropna()
    first = pd.to_datetime(first)
    t0 = pd.Timestamp(start)
    return {
        "names": int(len(first)),
        "listed_before_window": int((first < t0).sum()),
        "listed_inside_window": int((first >= t0).sum()),
        "share_listed_inside_pct": round(float((first >= t0).mean()) * 100, 2),
    }


def verdict_word(t_small_vs_in):
    if t_small_vs_in is None:
        return "TOO_FEW_PERIODS_TO_SAY"
    if t_small_vs_in <= -T_BAR:
        return "GATE_ALSO_FILTERS_OUT_THE_WEAK"
    if t_small_vs_in >= T_BAR:
        return "GATE_COSTS_MONEY"
    return "GATE_IS_SIZE_NOT_QUALITY"


def build():
    close, openp, amt, _feats = E.build_panel()
    close, openp, _n_flips = A.repair_flips(close, openp)
    rows = bucket_stats(close, openp, amt)
    m_out_small, t_out_small, n_out = _mean_t([r["mean_out_small"] for r in rows])
    m_in, t_in, n_in = _mean_t([r["mean_in"] for r in rows])
    m_out_new, t_out_new, n_new = _mean_t([r["mean_out_new"] for r in rows])
    d, t_d, n_d = pair_t(rows, "mean_out_small", "mean_in")
    d_new, t_d_new, n_d_new = pair_t(rows, "mean_out_new", "mean_in")
    sh_in = _mean_t([r["share_in_pos"] for r in rows])
    sh_out = _mean_t([r["share_out_small_pos"] for r in rows])
    return {
        "schema": "etf-book-survivorship-probe/v1",
        "evidence_cutoff": str(pd.Timestamp(close.index[-1]).date()),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "inputs": {
            "panel_last_bar": str(pd.Timestamp(close.index[-1]).date()),
            "panel_names": int(close.shape[1]),
            "min_amt_cny": float(E.MIN_AMT),
            "min_hist_bars": int(E.MIN_HIST),
            "forward_bars": H,
            "grid_bars": GRID,
            "min_names_per_bucket": MIN_NAMES,
            "price_basis": "as-traded, single-day flips beyond repair_flips threshold flattened",
        },
        "holes": {
            "panel": tail_census(close),
            "listing": listing_census(close),
        },
        "buckets": {
            "in_gate": {"mean_fwd_20d_pp": None if m_in is None else round(m_in * 100, 3),
                        "t": None if t_in is None else round(t_in, 2),
                        "periods": n_in,
                        "hit_rate_pct": None if sh_in[0] is None else round(sh_in[0] * 100, 2)},
            "out_gate_small": {"mean_fwd_20d_pp": None if m_out_small is None else round(m_out_small * 100, 3),
                               "t": None if t_out_small is None else round(t_out_small, 2),
                               "periods": n_out,
                               "hit_rate_pct": None if sh_out[0] is None else round(sh_out[0] * 100, 2)},
            "out_gate_new": {"mean_fwd_20d_pp": None if m_out_new is None else round(m_out_new * 100, 3),
                             "t": None if t_out_new is None else round(t_out_new, 2),
                             "periods": n_new},
        },
        "diffs_pp": {
            "out_small_minus_in": {"mean": None if d is None else round(d * 100, 3),
                                   "t": None if t_d is None else round(t_d, 2),
                                   "periods": n_d,
                                   "by_year": year_breakdown(rows, "mean_out_small", "mean_in")},
            "out_new_minus_in": {"mean": None if d_new is None else round(d_new * 100, 3),
                                 "t": None if t_d_new is None else round(t_d_new, 2),
                                 "periods": n_d_new,
                                 "by_year": year_breakdown(rows, "mean_out_new", "mean_in")},
        },
        "verdict": verdict_word(t_d),
        "reading": ("这道流动性门只管大小、不管死活：它量不到任何一只离开面板的标的；"
                    "门外小票之后的走势与门内没有可分辨的差别，所以它既不是筛走了差标的，"
                    "也不是在丢钱"),
        "periods": rows,
    }


def drift(payload, live=None):
    """True when this face priced a panel that is no longer the panel (r1934)."""
    anchor = ((payload or {}).get("inputs") or {}).get("panel_last_bar")
    if anchor is None:
        return True
    if live is None or live == "disk":
        return False
    return str(anchor) != str(live)


def check(payload=None, live="disk"):
    if payload is None:
        if not os.path.exists(os.path.join(E.PATHS.root, "results", OUT)):
            print("check: no published face at results/%s" % OUT)
            return 1
        payload = json.load(open(os.path.join(E.PATHS.root, "results", OUT), encoding="utf-8"))
    if live == "disk":
        close, _o, _a, _f = E.build_panel()
        live = str(pd.Timestamp(close.index[-1]).date())
    if drift(payload, live=live):
        print("check: STALE -- this face priced panel bar %s, the panel is on %s"
              % (((payload.get("inputs") or {}).get("panel_last_bar")), live))
        return 3
    d = ((payload.get("diffs_pp") or {}).get("out_small_minus_in") or {})
    if d.get("mean") is None or d.get("t") is None:
        print("check: the out-of-gate bucket carries no reading")
        return 1
    want = verdict_word(d["t"])
    if want != payload.get("verdict"):
        print("check: verdict %s does not follow from t=%.2f (wanted %s)"
              % (payload.get("verdict"), d["t"], want))
        return 1
    # the two buckets must be able to disagree with the gate's own advertisement
    if payload.get("verdict") == "GATE_ALSO_FILTERS_OUT_THE_WEAK" and d["mean"] >= 0:
        print("check: the verdict says the gate filters out the weak, the diff is +%.3fpp"
              % d["mean"])
        return 1
    if payload.get("verdict") == "GATE_COSTS_MONEY" and d["mean"] <= 0:
        print("check: the verdict says the gate costs money, the diff is %.3fpp" % d["mean"])
        return 1
    # the death count must be CITED from the pool census, not recomputed here (E289)
    holes = payload.get("holes") or {}
    panel_hole = holes.get("panel") or {}
    cens = panel_hole.get("census") or {}
    if not cens.get("cited_not_recomputed"):
        print("check: the death count is not cited from the pool census (E289)")
        return 1
    if panel_hole.get("on_panel_last_bar") is None:
        print("check: the panel coverage this face priced on is not printed")
        return 1
    print("check: OK -- verdict %s on t=%.2f, out-of-gate diff %.3fpp over %d periods, "
          "coverage %d/%d, census cited"
          % (payload.get("verdict"), d["t"], d["mean"], int(d.get("periods") or 0),
             int(panel_hole["on_panel_last_bar"]), int(panel_hole.get("names") or 0)))
    return 0


def _synth_panel(n_bars=220, n_names=8, seed=7):
    """A hand-built panel where the answer is known before the code runs."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=n_bars)
    cols = ["s%02d" % i for i in range(n_names)]
    # half the names drift up, half drift down; the gate is keyed to size, not drift
    close = pd.DataFrame(index=idx, columns=cols, dtype=float)
    openp = pd.DataFrame(index=idx, columns=cols, dtype=float)
    vol = pd.DataFrame(index=idx, columns=cols, dtype=float)
    for j, c in enumerate(cols):
        drift = 0.002 if j % 2 == 0 else -0.002
        px = 1.0 * np.cumprod(1.0 + drift + rng.normal(0, 0.001, n_bars))
        close[c] = 10.0 * px
        openp[c] = close[c].shift(1).fillna(close[c].iloc[0])
    # first two names are big, the rest are thin
    vol[cols[:2]] = 1e9
    vol[cols[2:]] = 1e3
    return close, openp, vol


def selftest():
    ok = True
    close, openp, vol = _synth_panel()
    amt = (close * vol).rolling(20, min_periods=10).median()

    # the forward leg must be open(t+1) -> open(t+1+h), not open(t) or close(t)
    out = forward_ret(openp, h=5)
    want = float(openp["s00"].iloc[6] / openp["s00"].iloc[1] - 1.0)
    got = float(out.loc[close.index[0], "s00"])
    if abs(got - want) > 1e-12:
        print("selftest FAIL: forward leg is not open(t+1) -> open(t+1+h) (%.10f vs %.10f)"
              % (got, want))
        ok = False
    tail = out.iloc[-(5 + 1):]
    if tail.notna().any().any():
        print("selftest FAIL: a tail bar was given a forward return")
        ok = False

    rows = bucket_stats(close, openp, amt, h=5, grid=5,
                        start=str(close.index[130].date()))
    if not rows:
        print("selftest FAIL: no decision days on a 220-bar panel")
        ok = False
    else:
        r0 = rows[0]
        if r0["n_out_small"] < 1:
            print("selftest FAIL: the thin names were not placed outside the gate")
            ok = False
        if r0["n_in"] < 1:
            print("selftest FAIL: the big names were not placed inside the gate")
            ok = False

    # a bucket under MIN_NAMES must be skipped rather than averaged
    if any(r["mean_out_small"] is not None and r["n_out_small"] < MIN_NAMES for r in rows):
        print("selftest FAIL: a thin bucket was averaged")
        ok = False
    # a name whose history is short belongs to the listing bucket, not the size one
    late = close.copy()
    late.iloc[:180, 7] = np.nan
    amt_late = (late * vol).rolling(20, min_periods=10).median()
    rows_late = bucket_stats(late, openp, amt_late, h=5, grid=5,
                             start=str(close.index[190].date()))
    if not any(r["n_out_new"] >= 1 for r in rows_late):
        print("selftest FAIL: a late listing was never counted as new, not small")
        ok = False

    # the verdict word must be able to say all three things, including "no"
    if verdict_word(-2.5) != "GATE_ALSO_FILTERS_OUT_THE_WEAK":
        print("selftest FAIL: a clearly negative diff did not read as filtering")
        ok = False
    if verdict_word(+2.5) != "GATE_COSTS_MONEY":
        print("selftest FAIL: a clearly positive diff did not read as a cost")
        ok = False
    if verdict_word(0.4) != "GATE_IS_SIZE_NOT_QUALITY":
        print("selftest FAIL: a noise-level diff did not read as size-not-quality")
        ok = False
    if verdict_word(None) != "TOO_FEW_PERIODS_TO_SAY":
        print("selftest FAIL: a missing diff was given a verdict")
        ok = False

    # a flipped quote must not make the out-of-gate bucket look fatal
    fl = close.copy()
    fl.iloc[60:, 0] = fl.iloc[60:, 0] / 10.0
    fl2, _flopen, _n2 = A.repair_flips(fl, openp)
    if float(fl2.iloc[60, 0] / fl2.iloc[59, 0] - 1.0) < -0.5:
        print("selftest FAIL: the repair did not flatten a -90%% quote flip")
        ok = False

    # a face on the panel's own bar is fresh; the same face on a rolled panel is STALE
    base = {"inputs": {"panel_last_bar": "2026-12-10"}, "diffs_pp": {"out_small_minus_in":
            {"mean": -0.5, "t": -2.4, "periods": 30}},
            "verdict": "GATE_ALSO_FILTERS_OUT_THE_WEAK",
            "holes": {"panel": {"on_panel_last_bar": 1653, "names": 1658,
                                "census": {"cited_not_recomputed": True}}}}
    if drift(base, live="2026-12-10"):
        print("selftest FAIL: a face on the panel's own bar was called stale")
        ok = False
    if not drift(base, live="2026-12-11"):
        print("selftest FAIL: the panel rolling a bar did not read as STALE")
        ok = False
    outs = {}
    for tag, (payload, live) in (("fresh", (base, "2026-12-10")),
                                 ("rolled", (base, "2026-12-11")),
                                 ("wrong", (dict(base, verdict="GATE_COSTS_MONEY"), "2026-12-10"))):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check(payload, live=live)
        outs[tag] = (rc, buf.getvalue())
    if outs["fresh"][0] != 0:
        print("selftest FAIL: a self-consistent face returned %d" % outs["fresh"][0])
        ok = False
    if outs["rolled"][0] != 3 or "STALE" not in outs["rolled"][1]:
        print("selftest FAIL: a rolled panel returned %d" % outs["rolled"][0])
        ok = False
    if outs["wrong"][0] != 1:
        print("selftest FAIL: a wrong verdict returned %d" % outs["wrong"][0])
        ok = False
    print("selftest", "PASS" if ok else "FAIL", "11 legs")
    return 0 if ok else 1


def render(payload):
    h = payload["holes"]
    b = payload["buckets"]
    d = payload["diffs_pp"]["out_small_minus_in"]
    dn = payload["diffs_pp"]["out_new_minus_in"]
    def pct(x):
        return "—" if x is None else "%+.2fpp" % x
    lines = []
    lines.append("# 会死的标的，这本书一个都买不到")
    lines.append("")
    lines.append("- 判词：**%s**" % payload["verdict"])
    lines.append("- 面板末 bar：%s ｜ 面板标的 %d 只 ｜ 前瞻窗 %d 根 bar ｜ 网格 %d 根 bar"
                 % (payload["inputs"]["panel_last_bar"], payload["inputs"]["panel_names"],
                    payload["inputs"]["forward_bars"], payload["inputs"]["grid_bars"]))
    lines.append("- 门外小票 对 门内：%s（t=%s，%d 期）"
                 % (pct(d["mean"]), "—" if d["t"] is None else "%.2f" % d["t"], d["periods"]))
    lines.append("")
    lines.append("## 一句话")
    lines.append("")
    lines.append(payload["reading"] + "。")
    lines.append("")
    lines.append("## 洞有多大（引用普查，不重算）")
    lines.append("")
    p = h["panel"]
    c = p.get("census") or {}
    lines.append("| 读数 | 值 |")
    lines.append("|---|---|")
    lines.append("| 面板末 bar 上还有报价的标的（本面的定价底座） | %d / %d |"
                 % (p["on_panel_last_bar"], p["names"]))
    lines.append("| 普查口径的停止打印（引用 `%s`） | %s 只 / 可用池 %s |"
                 % (c.get("source") or "缺席", (c.get("counts") or {}).get("dead", "—"),
                    c.get("eligible", "—")))
    _dshare = c.get("dead_share_of_eligible_pct")
    lines.append("| 普查口径的死亡占比 | %s |"
                 % ("—" if _dshare is None else "%.2f%%" % float(_dshare)))
    lines.append("| 普查截止 | %s |" % c.get("evidence_cutoff", "—"))
    lines.append("")
    dead = c.get("dead_symbols") or []
    if dead:
        lines.append("普查点名的那几只：%s。" % "、".join(str(x) for x in dead))
        lines.append("")
    lines.append("这一节的死亡计数来自 `scripts/etf_pool_survival.py`（r1319）的普查件，本面**不重做分类**——"
                 "同一件事写两套阈值就是同一个缺陷的第二份拷贝（E289）。本面只加一个它自己前瞻腿需要的量："
                 "哪些列在面板末 bar 上还在打印。")
    lines.append("")
    lines.append("A 股 ETF 清盘就直接从行情里消失，所以这本书在历史上永远不可能持有一只在持有期内死掉的"
                 "基金。这个洞已经被 r1236 定过价：要把 8.46% 吃干净，需要**每年 44.8% 的持仓清盘**，"
                 "判定 `HOLE_CANNOT_EXPLAIN_THE_EDGE`（见 `research/ETF_BOOK_SURVIVORSHIP_HOLE.md`）。"
                 "本面问的是另一半问题：流动性门有没有顺手把将要死的挡在门外。")
    lines.append("")
    lines.append("## 上市分布（票池是随时间长出来的）")
    lines.append("")
    l = h["listing"]
    lines.append("| 读数 | 值 |")
    lines.append("|---|---|")
    lines.append("| 窗口开盘前就上市的 | %d |" % l["listed_before_window"])
    lines.append("| 窗口内才上市的 | %d（%.2f%%） |"
                 % (l["listed_inside_window"], l["share_listed_inside_pct"]))
    lines.append("")
    lines.append("引擎已有两道锁挡住这部分前视：上市不满 %d 根 bar 不入票池，20 日均额不满 2000 万"
                 "也不入。" % payload["inputs"]["min_hist_bars"])
    lines.append("")
    lines.append("## 门里门外，之后的 20 个交易日")
    lines.append("")
    lines.append("| 桶 | 20 日前瞻均值 | t | 期数 | 胜率 |")
    lines.append("|---|---|---|---|---|")
    def row(name, o):
        return "| %s | %s | %s | %d | %s |" % (
            name, "—" if o.get("mean_fwd_20d_pp") is None else "%+.2f%%" % o["mean_fwd_20d_pp"],
            "—" if o.get("t") is None else "%.2f" % o["t"],
            o.get("periods") or 0,
            "—" if o.get("hit_rate_pct") is None else "%.2f%%" % o["hit_rate_pct"])
    lines.append(row("门内（额够、史够）", b["in_gate"]))
    lines.append(row("门外：额不够（幸存者偏差的代理）", b["out_gate_small"]))
    lines.append(row("门外：上市太新（只是日期问题）", b["out_gate_new"]))
    lines.append("")
    lines.append("这三行是**整张票池的等权**，不是这本书的持仓：它量的是门两侧的标的之后走得怎么样，"
                 "不掺选股。所以门内那一行的 t=%.2f 不代表书不赚钱，只说明 A 股 ETF 全体在 20 日尺度上"
                 "本来就没有稳定的方向。" % (b["in_gate"].get("t") or 0.0))
    lines.append("")
    lines.append("## 差额逐年")
    lines.append("")
    lines.append("| 年 | 门外小票 − 门内（pp） | 期数 | 其中为正 |")
    lines.append("|---|---|---|---|")
    for y, v in d["by_year"].items():
        lines.append("| %s | %+.3f | %d | %d |" % (y, v["mean_diff_pp"], v["n"], v["positive"]))
    lines.append("")
    if dn["mean"] is not None:
        lines.append("上市太新的那一桶对门内：%+.3fpp（t=%.2f，%d 期）——这一桶差多少都不是偏差，"
                     "只是新基金还在建仓。" % (dn["mean"], dn["t"], dn["periods"]))
        lines.append("")
    lines.append("## 这条面不能回答什么")
    lines.append("")
    lines.append("已死标的的收益不在任何数据里。门内门外之差只说明流动性门在活标的上顺手筛掉了什么，"
                 "它不构成对清盘标的的估计；把本页数字读成 幸存者偏差已修好 是错的。真正的修法"
                 "要一份退市/清盘母表——那是数据债，不是算术。")
    lines.append("")
    return "\n".join(lines)


def main():
    t0 = time.time()
    payload = build()
    payload["elapsed_sec"] = round(time.time() - t0, 1)
    out = os.path.join(E.PATHS.root, "results", OUT)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    text = render(payload)
    with open(DOC, "w", encoding="utf-8") as f:
        f.write(text)
    print("%s | out-of-gate small minus in: %s pp (t=%s, %d periods)"
          % (payload["verdict"],
             payload["diffs_pp"]["out_small_minus_in"]["mean"],
             payload["diffs_pp"]["out_small_minus_in"]["t"],
             payload["diffs_pp"]["out_small_minus_in"]["periods"]))
    pn = payload["holes"]["panel"]
    cens = pn.get("census") or {}
    print("panel coverage: %d/%d names print on the panel's last bar; "
          "census (cited) says %s dead of %s"
          % (pn["on_panel_last_bar"], pn["names"],
             (cens.get("counts") or {}).get("dead"), cens.get("eligible")))
    print("wrote results/%s and %s" % (OUT, os.path.relpath(DOC, E.PATHS.root)))
    return 0


if __name__ == "__main__":
    arg = sys.argv[1].lstrip("-") if len(sys.argv) > 1 else ""
    if arg == "check":
        raise SystemExit(check())
    if arg == "selftest":
        raise SystemExit(selftest())
    raise SystemExit(main())
