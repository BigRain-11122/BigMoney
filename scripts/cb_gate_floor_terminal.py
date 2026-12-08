# -*- coding: utf-8 -*-
"""cb_gate_floor_terminal -- 那条死区多买的 3.2 年，值多少钱。

``cb_gate_floor_funding`` 把账户地板拆成两臂回答，最后留下一个纯金额的问题没答：
ARM B 里 20% 地板上空带 2017-12-04 就死了、带活到 2021-02-05，22% 地板上空带
2018-10-16 死、带全程活着 —— 「多活 3.2 年」是一句寿命，不是一句钱。本面把它折成
终值：同样的起始本金、同样一条已实现路径，被地板掐死的那个账户最后剩多少钱，
活下来的那个又剩多少钱。

三个口径必须先说清，否则数字会被读成另一个问题：

1. **杀 = 停**。地板是硬授权：触及即停止交易、本金退回。此后不再有策略收益。
   退出后那笔钱有两个去处，本面都印：
     - IDLE（0%）：父面口径，现金收益为零；
     - CASH（实测）：按 ``data/repo_daily/GC003.csv`` 的收盘年化利率折算日息
       （逆回购 3 天期，本面读它自己的日期窗，不假设常数）。
2. **这是同一条路径上的两次规则**，不是两个世界的对比。带比空带赚得少（父面
   ARM A 已证：允许缩仓时带 0 格赢），所以「带赢」只可能来自「空带死了以后带还在
   场里」——本面把这一段的钱单独量出来。
3. **单一路径不是分布**。一天一天地重排收益会毁掉回撤赖以存在的聚簇，所以本面
   用**平稳块自举**（Politis-Romano，平均块长 60 根 bar，两本书共用同一组块索引
   = 配对样本），报的是「同样这条规则换一种收益顺序还成不成立」，不是未来分布。

保险的算法（这是本面的核心恒等式）：

    保费 = 空带死的那一天，带比空带少多少钱（同一时点，两本书都在场）
    赔款 = 带在空带死后继续在场挣到的钱（到窗口末）
    净额 = 赔款 - 保费，折成每 ¥1,000,000 本金的元数

判词只回答「这笔保险划不划算」，不选地板、不选参数、不进试验台账、不写 SEED
（r2289 家族：某一格最好不能变成规则）。

Conventions inherited from the parents, unchanged: REBAL=20, PHASE=0, N_HOLD from the
parent face, COST_BP=10 per side on the traded notional, close-space prices,
delisted names are kept to their last price.
"""

import io
import json
import math
import os
import sys

import numpy as _np

import cb_dual_low as cb
import cb_gate_dial as dial
import cb_gate_hysteresis as H
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj

ROOT = dial.ROOT
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_floor_terminal.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-FLOOR-TERMINAL.md")
REPO_CSV = os.path.join(ROOT, "data", "repo_daily", "GC003.csv")

EMPTY_REFILL_Q = 0.80          # the empty band == the parent comparator
BAND_REFILL_Q = 0.70           # r2595's sweet spot, the primary band
BAND_REFS = (0.75, 0.70, 0.65)  # every narrow band the parent face swept, priced here
FLOORS_PP = tuple(range(10, 36))   # account floors 10% .. 35%
CAPITAL_CNY = 1000000.0
BARS_PER_YEAR = 252.0

# stationary bootstrap (Politis-Romano). 60 bars ~ one quarter, long enough that a
# drawdown inside a block survives the resample; the block-length negative control
# (iid, p=1.0) is what proves the length is load bearing rather than decorative.
BOOT_N = 1000
BOOT_MEAN_BLOCK = 60
BOOT_SEED = 20261208
IID_NEGCTL_SEED = 20261209

MIN_MONEY_CNY = 5000.0         # frozen materiality: 0.5% of capital is the smallest
                               # terminal difference worth naming (a 2,249-yuan "win"
                               # on a million over 19 years is 0.011%/yr = noise)


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


# ------------------------------------------------------------------ cash leg

def load_cash_daily(dates_s, path=REPO_CSV):
    """Daily cash rate from the repo panel, aligned to the equity axis.

    ``data/repo_daily/GC003.csv`` quotes an *annualised* percent (close=1.15 means
    1.15%/yr).  The repo is a 3-day product, so a bar whose quote is missing keeps
    the previous one; a leading gap is 0.0 and is reported as such rather than
    filled with a guess.
    """
    if not os.path.exists(path):
        return None, {"present": False, "why": "repo panel absent -- cash convention unavailable"}
    rate = {}
    with io.open(path, "r", encoding="utf-8") as f:
        head = f.readline()
        for line in f:
            parts = line.strip().split(",")
            if len(parts) < 5 or not parts[0]:
                continue
            try:
                rate[parts[0][:10]] = float(parts[4]) / 100.0
            except (TypeError, ValueError):
                continue
    out = []
    last = None
    n_ffill = 0
    for d in dates_s:
        if d in rate:
            last = rate[d]
        elif last is not None:
            n_ffill += 1
        out.append(0.0 if last is None else last)
    covered = sum(1 for d in dates_s if d in rate)
    return out, {
        "present": True,
        "path": _rel(path),
        "quote": "GC003 close = annualised pct",
        "observed_bars": int(covered),
        "ffilled_bars": int(n_ffill),
        "mean_annual_pct": float(_np.mean(out) * 100.0) if out else 0.0,
    }


# ------------------------------------------------------------------- helpers

def drawdown_path(equity):
    """Running drawdown at every bar, as a negative fraction (0.0 at a new high)."""
    eq = _np.asarray(equity, dtype=float)
    peak = _np.maximum.accumulate(eq)
    return _np.where(peak <= 0, 0.0, eq / peak - 1.0)


def first_breach(dd, floor_pp):
    """Index of the first bar whose drawdown reaches -floor, else None.

    ``floor_pp`` is in PERCENT (20 means a 20% mandate floor).  Mixing that unit
    with the fraction drawdown is the exact bug this docstring exists to prevent:
    ``dd <= -20`` is never true for a drawdown, so every account reads "alive".
    """
    lim = -abs(float(floor_pp)) / 100.0
    hit = _np.nonzero(_np.asarray(dd) <= lim)[0]
    return int(hit[0]) if len(hit) else None


def kill_account(equity, floor_pp, cash_rate, capital=CAPITAL_CNY):
    """Terminal money for one account under a hard mandate floor (``floor_pp`` in %).

    Returns both post-kill conventions; ``breach_bar`` is ``None`` when the account
    never touched the floor, and then both conventions coincide with the strategy's
    own terminal equity.
    """
    eq = _np.asarray(equity, dtype=float)
    dd = drawdown_path(eq)
    b = first_breach(dd, floor_pp)
    n = len(eq)
    if b is None:
        idle = float(eq[-1])
        return {
            "breach_bar": None, "breach_years": None, "breach_date": None,
            "idle_multiple": idle, "cash_multiple": idle, "idle_cny": idle * capital,
            "cash_cny": idle * capital, "alive_full_window": True,
        }
    years_after = (n - 1 - b) / BARS_PER_YEAR
    rate = _np.asarray(cash_rate, dtype=float)[b + 1:]
    growth = float(_np.prod(1.0 + rate)) if len(rate) else 1.0
    return {
        "breach_bar": int(b), "breach_years": b / BARS_PER_YEAR, "breach_date": None,
        "idle_multiple": float(eq[b]), "cash_multiple": float(eq[b] * growth),
        "idle_cny": float(eq[b]) * capital, "cash_cny": float(eq[b] * growth) * capital,
        "alive_full_window": False, "years_after_kill": float(years_after),
        "cash_growth_after_kill": growth,
    }


def insurance_leg(empty_eq, band_eq, floor_pp, cash_rate, capital=CAPITAL_CNY):
    """Same-convention terminal difference, plus its decomposition.

    The number that decides the question is ``net_cny_cash`` = the band's terminal
    money minus the empty band's, **both** earning the cash leg after their own kill.
    Comparing a cash-earning band with an idle empty band would smuggle in the cash
    rate as if it were part of the insurance.

    The decomposition (only meaningful when the empty band dies first, which is the
    only case where there is anything to insure):

        premium = empty_equity_at_cut - band_equity_at_cut      (band behind at the cut)
        payout  = band_cash_terminal  - band_equity_at_cut      (band's forward earnings)
        net     = payout - premium - empty_equity_at_cut*(g-1)   (g = cash growth after cut)

    The last term is the cash the empty band would have earned while out of the
    market; naming it keeps the identity exact instead of letting it hide in "net".
    """
    e = kill_account(empty_eq, floor_pp, cash_rate, capital)
    b = kill_account(band_eq, floor_pp, cash_rate, capital)
    net_cash = (b["cash_multiple"] - e["cash_multiple"]) * capital
    net_idle = (b["idle_multiple"] - e["idle_multiple"]) * capital
    if e["breach_bar"] is None and b["breach_bar"] is None:
        return {
            "floor_pp": float(floor_pp), "both_alive": True,
            "premium_cny": 0.0, "payout_cny": 0.0,
            "net_cny_cash": float(net_cash), "net_cny_idle": float(net_idle),
            "opportunity_cny": 0.0, "identity_residual_cny": 0.0,
            "premium_pp_per_year": 0.0, "worth_it": None,
            "empty": e, "band": b,
        }
    # the cut is whichever book dies first; if only the band dies, the "insurance"
    # reads negative and that is the honest answer
    if e["breach_bar"] is None or (b["breach_bar"] is not None and b["breach_bar"] < e["breach_bar"]):
        cut = b["breach_bar"]
    else:
        cut = e["breach_bar"]
    eq_e = float(_np.asarray(empty_eq, dtype=float)[cut])
    eq_b = float(_np.asarray(band_eq, dtype=float)[cut])
    premium = (eq_e - eq_b) * capital
    payout = (b["cash_multiple"] - eq_b) * capital
    opportunity = eq_e * (e["cash_multiple"] / eq_e - 1.0) * capital if eq_e else 0.0
    residual = net_cash - (payout - premium - opportunity)
    years = cut / BARS_PER_YEAR
    prem_pp = 0.0
    if years > 0 and eq_e > 0 and eq_b > 0:
        prem_pp = (math.pow(eq_e / eq_b, 1.0 / years) - 1.0) * 100.0
    return {
        "floor_pp": float(floor_pp), "both_alive": False, "cut_bar": int(cut),
        "premium_cny": float(premium), "payout_cny": float(payout),
        "net_cny_cash": float(net_cash), "net_cny_idle": float(net_idle),
        "opportunity_cny": float(opportunity), "identity_residual_cny": float(residual),
        "premium_pp_per_year": float(prem_pp),
        "worth_it": bool(net_cash > 0), "empty": e, "band": b,
    }


# --------------------------------------------------------------- bootstrap

def stationary_bootstrap_indices(n, rng, mean_block=BOOT_MEAN_BLOCK):
    """Politis-Romano stationary bootstrap: geometric block lengths, wrapped circle.

    Returns an (n,) index vector.  ``mean_block <= 1`` degenerates to iid, which is
    exactly the negative control that shows the block length is load bearing.
    """
    p = 1.0 / max(float(mean_block), 1e-9)
    out = _np.empty(n, dtype=_np.int64)
    i = int(rng.integers(0, n))
    for t in range(n):
        out[t] = i
        if rng.random() < p:
            i = int(rng.integers(0, n))
        else:
            i = (i + 1) % n
    return out


def bootstrap_matrix(n, n_paths=BOOT_N, mean_block=BOOT_MEAN_BLOCK, seed=BOOT_SEED):
    rng = _np.random.default_rng(seed)
    return _np.stack([stationary_bootstrap_indices(n, rng, mean_block) for _ in range(n_paths)])


def _path_terminal(returns_matrix, idx_matrix, cash_daily_matrix, floors_pp):
    """Terminal multiple for every (path, floor) under both post-kill conventions.

    ``returns_matrix`` is (paths, n) daily net returns; both books are resampled with
    the *same* ``idx_matrix`` so the difference is paired.
    """
    eq = _np.cumprod(1.0 + returns_matrix, axis=1)
    peak = _np.maximum.accumulate(eq, axis=1)
    dd = _np.where(peak <= 0, 0.0, eq / peak - 1.0)
    n_paths = eq.shape[0]
    out = {}
    cash_cum = _np.cumprod(1.0 + cash_daily_matrix, axis=1)
    for f in floors_pp:
        hit = dd <= -(abs(f) / 100.0)
        any_hit = hit.any(axis=1)
        b = _np.argmax(hit, axis=1).astype(_np.int64)
        rows = _np.arange(n_paths)
        eq_at = eq[rows, b]
        # cash growth strictly after the breach bar
        tail = _np.where(
            _np.arange(eq.shape[1])[None, :] > b[:, None],
            cash_daily_matrix, 0.0,
        )
        growth = _np.cumprod(1.0 + tail, axis=1)[:, -1]
        term_idle = _np.where(any_hit, eq_at, eq[:, -1])
        term_cash = _np.where(any_hit, eq_at * growth, eq[:, -1])
        out[f] = {
            "killed": any_hit,
            "breach_bar": b,
            "years_alive": b / BARS_PER_YEAR,
            "idle": term_idle,
            "cash": term_cash,
        }
    del cash_cum
    return out


def _summ(x):
    x = _np.asarray(x, dtype=float)
    if x.size == 0:
        return {"n": 0}
    q = _np.percentile(x, [5, 25, 50, 75, 95])
    return {
        "n": int(x.size), "mean": float(x.mean()), "median": float(q[2]),
        "p05": float(q[0]), "p25": float(q[1]), "p75": float(q[3]), "p95": float(q[4]),
        "min": float(x.min()), "max": float(x.max()),
    }


# ------------------------------------------------------------------- build

def _price_one_band(panel, pcts, eq_empty, cash_daily, dates_s, refill_q, boot_n, idx, cash_mat):
    """Price one band against the empty band: realised path, then blocks."""
    eq_band = [float(x) for x in H.replay_hyst(
        panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=refill_q)["equity"]]
    print("[run] band %.2f replayed n=%d" % (refill_q, len(eq_band)), flush=True)

    legs = []
    for f in FLOORS_PP:
        leg = insurance_leg(eq_empty, eq_band, f, cash_daily)
        leg["empty"]["breach_date"] = (dates_s[leg["empty"]["breach_bar"]]
                                       if leg["empty"]["breach_bar"] is not None else None)
        leg["band"]["breach_date"] = (dates_s[leg["band"]["breach_bar"]]
                                      if leg["band"]["breach_bar"] is not None else None)
        legs.append(leg)
    single = _single_path_verdict(legs)

    r_empty = _np.diff(_np.log(_np.asarray(eq_empty, dtype=float)), prepend=0.0)
    r_band = _np.diff(_np.log(_np.asarray(eq_band, dtype=float)), prepend=0.0)
    r_empty[0] = 0.0
    r_band[0] = 0.0
    boot_empty = _path_terminal(r_empty[idx], idx, cash_mat, FLOORS_PP)
    boot_band = _path_terminal(r_band[idx], idx, cash_mat, FLOORS_PP)

    boot = {}
    for f in FLOORS_PP:
        e, b = boot_empty[f], boot_band[f]
        diff_cash = (b["cash"] - e["cash"]) * CAPITAL_CNY
        diff_idle = (b["idle"] - e["idle"]) * CAPITAL_CNY
        boot["%d" % f] = {
            "floor_pp": float(f),
            "kill_rate_empty": float(e["killed"].mean()),
            "kill_rate_band": float(b["killed"].mean()),
            "years_alive_empty": _summ(e["years_alive"]),
            "years_alive_band": _summ(b["years_alive"]),
            "terminal_cash_cny_empty": _summ(e["cash"] * CAPITAL_CNY),
            "terminal_cash_cny_band": _summ(b["cash"] * CAPITAL_CNY),
            "terminal_idle_cny_empty": _summ(e["idle"] * CAPITAL_CNY),
            "terminal_idle_cny_band": _summ(b["idle"] * CAPITAL_CNY),
            "net_cny_cash": _summ(diff_cash),
            "net_cny_idle": _summ(diff_idle),
            "band_wins_share_cash": float((diff_cash > 0).mean()),
            "band_wins_share_idle": float((diff_idle > 0).mean()),
            "band_loses_share_cash": float((diff_cash < 0).mean()),
        }
    return {
        "refill_q": float(refill_q),
        "band_pp": float((H.GATE_Q - refill_q) * 100.0),
        "metrics_full_window": _metrics_block(eq_band, dates_s),
        "single_path": legs,
        "single_path_reading": single,
        "bootstrap": boot,
        "_boot_empty": boot_empty,
        "_eq_band": eq_band,
        "_r_band": r_band,
    }


def build(panel=None, panel_path=dial.PANEL_PATH, boot_n=BOOT_N):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    dec = anat_cheapness(panel)
    med, dates_s = dec["med"], dec["dates_s"]
    pcts = H.pct_series(med, H.LOOKBACK)

    eq_empty = [float(x) for x in H.replay_hyst(
        panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=EMPTY_REFILL_Q)["equity"]]
    print("[run] empty band replayed n=%d" % len(eq_empty), flush=True)

    cash_annual, cash_meta = load_cash_daily(dates_s)
    cash_daily = _np.asarray(cash_annual, dtype=float) / BARS_PER_YEAR

    n = len(eq_empty)
    idx = bootstrap_matrix(n, n_paths=boot_n, mean_block=BOOT_MEAN_BLOCK, seed=BOOT_SEED)
    cash_mat = _np.broadcast_to(cash_daily[None, :], idx.shape)

    bands = {}
    for q in BAND_REFS:
        bands["%.2f" % q] = _price_one_band(
            panel, pcts, eq_empty, cash_daily, dates_s, q, boot_n, idx, cash_mat)
        r = bands["%.2f" % q]
        print("[run] band %.2f done: single-path paid %d/%d, boot net median %s"
              % (q, r["single_path_reading"]["floors_paid"],
                 r["single_path_reading"]["floors_total"],
                 [int(round(r["bootstrap"]["%d" % f]["net_cny_cash"]["median"]))
                  for f in (18, 20, 22, 25, 30)]), flush=True)

    primary = bands["%.2f" % BAND_REFILL_Q]

    # ---- negative controls (on the primary band)
    neg = {}
    r_empty = _np.diff(_np.log(_np.asarray(eq_empty, dtype=float)), prepend=0.0)
    r_empty[0] = 0.0

    same_e = _path_terminal(r_empty[idx], idx, cash_mat, (20, 22))
    same_b = _path_terminal(r_empty[idx], idx, cash_mat, (20, 22))
    d = max(float(_np.max(_np.abs(same_b[f]["cash"] - same_e[f]["cash"]))) for f in (20, 22))
    neg["N1_same_book_placebo"] = {
        "max_abs_terminal_dev_multiple": d,
        "ok": bool(d == 0.0),
        "why": "two identical books must price identically; anything else is the machine talking",
    }

    idx_iid = bootstrap_matrix(n, n_paths=boot_n, mean_block=1.0, seed=IID_NEGCTL_SEED)
    iid_e = _path_terminal(r_empty[idx_iid], idx_iid, cash_mat, (20,))
    iid_b = _path_terminal(primary["_r_band"][idx_iid], idx_iid, cash_mat, (20,))
    neg["N2_iid_forgets_clustering"] = {
        "kill_rate_empty": float(iid_e[20]["killed"].mean()),
        "kill_rate_band": float(iid_b[20]["killed"].mean()),
        "block_kill_rate_empty": float(primary["_boot_empty"][20]["killed"].mean()),
        "block_kill_rate_band": float(primary["bootstrap"]["%d" % 20]["kill_rate_band"]),
        "why": ("iid resampling breaks the serial dependence that builds a drawdown, so it "
                "reports a lower kill rate than blocks at the same n -- the block length is "
                "load bearing, not decorative"),
    }
    neg["N2_iid_forgets_clustering"]["ok"] = bool(
        neg["N2_iid_forgets_clustering"]["kill_rate_empty"]
        < neg["N2_iid_forgets_clustering"]["block_kill_rate_empty"] + 1e-12)

    # N3 monotone life: within one book, a deeper floor cannot be breached earlier,
    # and must not be reached more often.  The cross-book version of this statement is
    # FALSE -- two different paths can each own the deeper global drawdown at a
    # different time -- so it is not asserted.  (The first draft of this leg did assert
    # it and failed on a correct face, which is exactly what a control is for.)
    mono_ok = True
    for side in ("empty", "band"):
        last = -1
        for l in primary["single_path"]:
            b = l[side]["breach_bar"]
            v = 10 ** 9 if b is None else b
            if v < last:
                mono_ok = False
            last = v
        seq = [primary["bootstrap"]["%d" % f]["kill_rate_" + side] for f in FLOORS_PP]
        if any(seq[i + 1] > seq[i] + 1e-12 for i in range(len(seq) - 1)):
            mono_ok = False
    neg["N3_deeper_floor_never_dies_earlier"] = {
        "ok": bool(mono_ok),
        "why": ("within one book, a deeper floor is breached no earlier and kills no more "
                "often; across two books that is not a monotone statement and is not claimed"),
        "kill_rate_empty_by_floor": {str(f): primary["bootstrap"]["%d" % f]["kill_rate_empty"]
                                     for f in FLOORS_PP},
        "kill_rate_band_by_floor": {str(f): primary["bootstrap"]["%d" % f]["kill_rate_band"]
                                    for f in FLOORS_PP},
    }

    # the decomposition must close exactly, else the premium/payout story is fiction
    resid = max(abs(l.get("identity_residual_cny", 0.0))
                for r in bands.values() for l in r["single_path"])
    neg["N4_decomposition_closes"] = {
        "max_abs_residual_cny": float(resid),
        "ok": bool(resid <= 1e-6),
        "why": "net == payout - premium - opportunity, to the yuan",
    }

    out = {
        "generated": _now(),
        "face": "cb_gate_floor_terminal",
        "question": ("the dead band buys 3.2 more years of life for 0.53pp of yearly return -- "
                     "what is that worth in terminal money?"),
        "evidence_cutoff": dates_s[-1],
        "source_face": "results/cb_gate_hysteresis.json (same cells, replayed here for equity)",
        "spec": {
            "empty_refill_q": EMPTY_REFILL_Q,
            "band_refs": list(BAND_REFS),
            "primary_band_refill_q": BAND_REFILL_Q,
            "keep": float(H.KEEP),
            "gate_q": float(H.GATE_Q),
            "floors_pp": list(FLOORS_PP),
            "capital_cny": CAPITAL_CNY,
            "bars_per_year": BARS_PER_YEAR,
            "conventions": ["idle (0%)", "cash (measured repo)"],
            "bootstrap": {
                "method": "stationary (Politis-Romano), geometric blocks, circular wrap",
                "n_paths": int(boot_n),
                "mean_block_bars": BOOT_MEAN_BLOCK,
                "seed": BOOT_SEED,
                "paired": True,
                "iid_negctl_seed": IID_NEGCTL_SEED,
            },
        },
        "panel": {
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min())[:10],
            "last_bar": str(panel["date"].max())[:10],
            "bars_on_equity_axis": int(n),
            "years": n / BARS_PER_YEAR,
        },
        "cash_leg": cash_meta,
        "headline": {
            "empty_band": _metrics_block(eq_empty, dates_s),
            "bands": {k: v["metrics_full_window"] for k, v in bands.items()},
        },
        "bands": {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")}
                  for k, v in bands.items()},
        "negative_controls": neg,
        "verdict": _verdict(bands, neg),
        "note": ("nothing here is a parameter recommendation: a floor is a property of the "
                 "account, not of the strategy, so this face reports money as a function of the "
                 "floor (r2289 family: one cell being best cannot become a rule)."),
    }
    out["reading"] = _reading(out)
    return out


def anat_cheapness(panel):
    med, _n_obs, cdates = anat.cheapness_series(panel)
    return {"med": med, "cdates": cdates, "dates_s": [str(d)[:10] for d in cdates]}


def _metrics_block(equity, dates_s):
    import datetime as _dt
    dobs = [_dt.date.fromisoformat(d) for d in dates_s]
    return inj._metrics([float(x) for x in equity], dobs)


def _single_path_verdict(legs):
    """Summarise the realised path: how many floors the band pays for, and the money."""
    paid = [l for l in legs if l.get("worth_it") is True]
    unpaid = [l for l in legs if l.get("worth_it") is False]
    both = [l for l in legs if l.get("both_alive")]
    if both and not paid and not unpaid:
        v = "NO_INSURANCE_EVENT"
    elif not paid:
        v = "BAND_NEVER_PAYS_FOR_ITSELF"
    elif not unpaid and not both:
        v = "BAND_PAYS_ON_EVERY_FLOOR"
    else:
        v = "BAND_PAYS_ON_SOME_FLOORS"
    nets = sorted(l["net_cny_cash"] for l in (paid + unpaid)) or [0.0]
    return {
        "verdict": v,
        "floors_paid": len(paid), "floors_unpaid": len(unpaid),
        "floors_both_alive": len(both), "floors_total": len(legs),
        "net_cny_min": float(nets[0]), "net_cny_max": float(nets[-1]),
        "net_cny_median": float(nets[len(nets) // 2]),
        "max_identity_residual_cny": float(max(
            (abs(l.get("identity_residual_cny", 0.0)) for l in legs), default=0.0)),
    }


def _verdict(bands, neg):
    """The word has to be earned at the band-and-floor level, not the band level.

    A band "pays" only where the resampled median net is positive AND it wins the
    majority of paths: a positive median with a minority win share is a lottery
    ticket with a nice average, which is the opposite of insurance.
    """
    if not all(bool(x.get("ok")) for x in neg.values()):
        return "NEGATIVE_CONTROL_FAILED"
    cells = []
    for key, r in bands.items():
        for f in FLOORS_PP:
            row = r["bootstrap"]["%d" % f]
            cells.append((key, f, row["net_cny_cash"]["median"],
                          row["band_wins_share_cash"]))
    pays = [c for c in cells if c[2] >= MIN_MONEY_CNY and c[3] > 0.5]
    if not pays:
        return "NO_BAND_PAYS_FOR_ITSELF"
    if len(pays) == len(cells):
        return "EVERY_BAND_PAYS_ON_EVERY_FLOOR"
    return "SOME_BAND_PAYS_ON_SOME_FLOORS"


def _reading(o):
    cells = []
    for key in o["spec"]["band_refs"]:
        k = "%.2f" % key
        r = o["bands"][k]
        for f in FLOORS_PP:
            row = r["bootstrap"]["%d" % f]
            cells.append({
                "band_refill_q": r["refill_q"], "floor_pp": f,
                "net_median_cny": row["net_cny_cash"]["median"],
                "win_share": row["band_wins_share_cash"],
                "kill_gap": row["kill_rate_empty"] - row["kill_rate_band"],
            })
    pays = [c for c in cells
            if c["net_median_cny"] >= MIN_MONEY_CNY and c["win_share"] > 0.5]
    best = max(cells, key=lambda c: c["net_median_cny"])
    empty_rd = o["headline"]["empty_band"]
    return {
        "cells_priced": len(cells),
        "cells_that_pay": len(pays),
        "materiality_cny": MIN_MONEY_CNY,
        "bands_priced": len(o["spec"]["band_refs"]),
        "floors_priced": len(FLOORS_PP),
        "best_cell": best,
        "empty_band_cagr": empty_rd["cagr"],
        "empty_band_maxdd": empty_rd["maxdd"],
        "why_two_conventions": ("idle is the parent's convention (cash earns zero) and is "
                                "reported beside the measured repo rate so the answer cannot be "
                                "read as an artefact of a zero interest rate"),
        "why_two_arms": ("arm A (sizing allowed) already showed the band never wins; this face "
                         "only prices accounts whose floor is a hard mandate -- exit means stop"),
    }


# ------------------------------------------------------------------- writers

def write_json(o, path=RESULT_JSON):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    return path


def write_md(o, path=DOC_MD):
    L = []
    rd = o["reading"]
    L.append("# cb_gate_floor_terminal -- 那条死区多买的 3.2 年，值多少钱\n\n")
    L.append("证据截止 %s；本金按 ¥%s 记；现金腿读 `%s`（本面自己的日期窗，均值 %.3f%%/年）。\n\n"
             % (o["evidence_cutoff"], format(int(CAPITAL_CNY), ","),
                o["cash_leg"].get("path", "(缺席)"),
                o["cash_leg"].get("mean_annual_pct", 0.0)))

    L.append("## 先说结论\n\n")
    L.append("- **判词 `%s`**：%d 个（带 × 地板）格子里，%d 格这笔保险划算（门槛 = 净额中位 ≥ ¥%s 且带赢份额 > 50%%）。\n"
             % (o["verdict"], rd["cells_priced"], rd["cells_that_pay"],
                format(int(rd["materiality_cny"]), ",")))
    L.append("- 空带（refill=0.80）年化 %.2f%%、最大回撤 %.2f%%、夏普 %.3f。\n"
             % (o["headline"]["empty_band"]["cagr"] * 100,
                o["headline"]["empty_band"]["maxdd"] * 100,
                o["headline"]["empty_band"]["sharpe"]))
    for k in o["spec"]["band_refs"]:
        key = "%.2f" % k
        m = o["headline"]["bands"][key]
        L.append("- 带 refill=%.2f（宽 %.0fpp）：年化 %.2f%%（%+.2fpp）、回撤 %.2f%%（%+.2fpp）、"
                 "夏普 %.3f（%+.3f）。\n"
                 % (k, (o["spec"]["gate_q"] - k) * 100,
                    m["cagr"] * 100, (m["cagr"] - o["headline"]["empty_band"]["cagr"]) * 100,
                    m["maxdd"] * 100, (m["maxdd"] - o["headline"]["empty_band"]["maxdd"]) * 100,
                    m["sharpe"], m["sharpe"] - o["headline"]["empty_band"]["sharpe"]))
    best = rd["best_cell"]
    L.append("- 最好的一格是 refill=%.2f × %d%% 地板：净额中位 %s 元、带赢份额 %.1f%%。\n"
             % (best["band_refill_q"], best["floor_pp"],
                format(int(round(best["net_median_cny"])), ","), best["win_share"] * 100))

    for k in o["spec"]["band_refs"]:
        key = "%.2f" % k
        b = o["bands"][key]
        sp = b["single_path_reading"]
        L.append("\n## 单一路径 · refill=%.2f（宽 %.0fpp）\n\n" % (k, b["band_pp"]))
        L.append("已实现的那一条路径上：%d 道地板里 %d 道保险划算、%d 道两本书都活着、%d 道不划算。\n\n"
                 % (sp["floors_total"], sp["floors_paid"], sp["floors_both_alive"],
                    sp["floors_unpaid"]))
        L.append("| 地板 | 空带死日 | 空带活多久 | 带死日 | 带活多久 | 保费(元) | 赔款(元) | 净额(元) | 保费(pp/年) | 划算？ |\n")
        L.append("|---|---|---|---|---|---|---|---|---|---|\n")
        for l in b["single_path"]:
            e, bb = l["empty"], l["band"]
            L.append("| %d%% | %s | %s | %s | %s | %s | %s | **%s** | %.2f | %s |\n" % (
                int(l["floor_pp"]),
                e["breach_date"] or "—",
                ("%.2f年" % e["breach_years"]) if e["breach_years"] else "全程",
                bb["breach_date"] or "—",
                ("%.2f年" % bb["breach_years"]) if bb["breach_years"] else "全程",
                format(int(round(l["premium_cny"])), ",") if not l.get("both_alive") else "—",
                format(int(round(l["payout_cny"])), ",") if not l.get("both_alive") else "—",
                format(int(round(l["net_cny_cash"])), ",") if not l.get("both_alive") else "—",
                l["premium_pp_per_year"],
                ("是" if l["worth_it"] else "否") if l.get("worth_it") is not None else "未触发",
            ))

    L.append("\n## 块自举（同一条规则换一种收益顺序）\n\n")
    L.append("平均块长 %d 根 bar、%d 条路径、两本书共用同一组块索引（配对）。\n\n"
             % (o["spec"]["bootstrap"]["mean_block_bars"], o["spec"]["bootstrap"]["n_paths"]))
    for k in o["spec"]["band_refs"]:
        key = "%.2f" % k
        L.append("\n### refill=%.2f\n\n" % k)
        L.append("| 地板 | 空带被杀率 | 带被杀率 | 净额中位(元) | 净额 p05 | 净额 p95 | 带赢份额 |\n")
        L.append("|---|---|---|---|---|---|---|\n")
        for f in FLOORS_PP:
            r = o["bands"][key]["bootstrap"]["%d" % f]
            L.append("| %d%% | %.1f%% | %.1f%% | %s | %s | %s | %.1f%% |\n" % (
                f, r["kill_rate_empty"] * 100, r["kill_rate_band"] * 100,
                format(int(round(r["net_cny_cash"]["median"])), ","),
                format(int(round(r["net_cny_cash"]["p05"])), ","),
                format(int(round(r["net_cny_cash"]["p95"])), ","),
                r["band_wins_share_cash"] * 100,
            ))

    L.append("\n## 两条口径必须分开印\n\n")
    L.append("IDLE（现金零收益）是父面的口径；CASH 用逆回购 3 天期实测利率。"
             "把两个数合成一个，等于先替账户决定它退出以后还能不能吃利息。"
             "判词只认 CASH——把吃息的带和不吃息的空带比，会把利率当成保险的一部分。\n")

    L.append("\n## 负控（四条都实跑）\n\n")
    n1 = o["negative_controls"]["N1_same_book_placebo"]
    n2 = o["negative_controls"]["N2_iid_forgets_clustering"]
    n3 = o["negative_controls"]["N3_deeper_floor_never_dies_earlier"]
    n4 = o["negative_controls"]["N4_decomposition_closes"]
    L.append("- **N1 同一本书跑两遍**：最大偏差 %.3e 倍（须恒为 0）→ %s。\n"
             % (n1["max_abs_terminal_dev_multiple"], "PASS" if n1["ok"] else "FAIL"))
    L.append("- **N2 iid 自举**：空带被杀率 %.3f vs 块自举 %.3f（iid 毁掉回撤聚簇，会把死的概率说得更低）→ %s。\n"
             % (n2["kill_rate_empty"], n2["block_kill_rate_empty"], "PASS" if n2["ok"] else "FAIL"))
    L.append("- **N3 更深的地板不会更早死**：同一本书里地板越深，被击穿的 bar 不能更早、被杀率不能更高（跨两本书的版本是假命题，不宣称）→ %s。\n"
             % ("PASS" if n3["ok"] else "FAIL"))
    L.append("- **N4 分解闭合**：净额 = 赔款 − 保费 − 机会成本，残差 %.3e 元 → %s。\n"
             % (n4["max_abs_residual_cny"], "PASS" if n4["ok"] else "FAIL"))

    L.append("\n## 这面不做什么\n\n")
    L.append("- 不选地板、不进试验台账、不写 SEED、不改父面旋钮。\n")
    L.append("- 不宣称「带更好」：允许缩仓时父面已证带 0 格赢（SIZING_NEVER_PREFERS_THE_BAND），"
             "本面的钱只在**地板是硬授权、退出即停**这一种账户上成立。\n")
    L.append("- 不把单一路径当分布：块自举重排的是净收益序列（成本随之而来），不是重跑策略；"
             "它回答「换一种收益顺序还成不成立」，不是未来分布。\n")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(L))
    return path


# --------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=dial.PANEL_PATH, boot_n=None):
    """Re-derive the published face from the panel and confirm it still agrees."""
    if not os.path.exists(path):
        print("CHECK FAILED: no face at %s" % _rel(path))
        return 2
    with io.open(path, "r", encoding="utf-8") as f:
        o = json.load(f)

    panel = cb._load_panel()
    dec = anat_cheapness(panel)
    dates_s = dec["dates_s"]
    if dates_s[-1] != o["evidence_cutoff"]:
        print("STALE: panel tail %s != published %s" % (dates_s[-1], o["evidence_cutoff"]))
        return 1

    pcts = H.pct_series(dec["med"], H.LOOKBACK)
    eq_empty = [float(x) for x in H.replay_hyst(
        panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=EMPTY_REFILL_Q)["equity"]]
    cash_annual, _meta = load_cash_daily(dates_s)
    cash_daily = _np.asarray(cash_annual, dtype=float) / BARS_PER_YEAR

    bad = []
    # the empty band's own headline must re-derive (a face whose numbers moved is stale)
    m0 = _metrics_block(eq_empty, dates_s)
    for k in ("cagr", "sharpe", "maxdd"):
        if abs(m0[k] - o["headline"]["empty_band"][k]) > 1e-9:
            bad.append("empty_band %s %.12f != %.12f"
                       % (k, m0[k], o["headline"]["empty_band"][k]))

    n_legs = 0
    for key in o["spec"]["band_refs"]:
        k = "%.2f" % key
        pub_band = o["bands"][k]
        eq_band = [float(x) for x in H.replay_hyst(
            panel, pcts, keep=H.KEEP, gate_q=H.GATE_Q, refill_q=float(key))["equity"]]
        m = _metrics_block(eq_band, dates_s)
        for kk in ("cagr", "sharpe", "maxdd"):
            if abs(m[kk] - pub_band["metrics_full_window"][kk]) > 1e-9:
                bad.append("band %s %s %.12f != %.12f"
                           % (k, kk, m[kk], pub_band["metrics_full_window"][kk]))
        for pub in pub_band["single_path"]:
            n_legs += 1
            f = int(pub["floor_pp"])
            got = insurance_leg(eq_empty, eq_band, f, cash_daily)
            for kk in ("premium_cny", "payout_cny", "net_cny_cash", "net_cny_idle"):
                if abs(float(got[kk]) - float(pub[kk])) > 1e-6:
                    bad.append("band %s floor %d%% %s %.6f != %.6f"
                               % (k, f, kk, got[kk], pub[kk]))
            if bool(got.get("worth_it")) != bool(pub.get("worth_it")):
                bad.append("band %s floor %d%% worth_it %s != %s"
                           % (k, f, got.get("worth_it"), pub.get("worth_it")))

    if bad:
        print("CHECK FAILED: %d disagreement(s)" % len(bad))
        for x in bad[:12]:
            print("  " + x)
        return 1
    print("CHECK_OK: %d bands x %d floors (%d legs) re-derived, panel tail %s, verdict %s"
          % (len(o["spec"]["band_refs"]), len(FLOORS_PP), n_legs,
             o["evidence_cutoff"], o["verdict"]))
    return 0


# ------------------------------------------------------------------ selftest


def _synth_eq(n=800, cagr=0.08, vol=0.16, seed=11, dd_at=None, dd=-0.25):
    """Deterministic synthetic equity: a drift plus a dip planted at ``dd_at``."""
    rng = _np.random.default_rng(seed)
    r = rng.normal(cagr / BARS_PER_YEAR, vol / math.sqrt(BARS_PER_YEAR), n)
    if dd_at is not None:
        # plant a drawdown of ``dd`` over 40 bars starting at dd_at
        span = 40
        step = (1.0 + dd) ** (1.0 / span) - 1.0
        r[dd_at:dd_at + span] = step
    return list(_np.cumprod(1.0 + r))


def selftest():
    ok = [0, 0]

    def leg(name, cond, detail=""):
        ok[1] += 1
        if cond:
            ok[0] += 1
        print("[%d/%d] %s %s%s" % (ok[0], ok[1], "PASS" if cond else "FAIL", name,
                                    (" | " + detail) if detail else ""))

    n = 500
    flat_cash = [0.0] * n

    # L1 drawdown_path: 0.0 at a new high, negative below it
    eq = [1.0, 1.1, 1.21, 1.089, 1.2]
    dd = drawdown_path(eq)
    leg("L1 drawdown path is 0 at highs and negative below",
        abs(dd[0]) < 1e-12 and abs(dd[1]) < 1e-12 and abs(dd[3] - (1.089 / 1.21 - 1.0)) < 1e-12,
        "dd=%s" % [round(float(x), 4) for x in dd])

    # L2 first_breach is the FIRST bar, not any bar
    leg("L2 first_breach returns the first crossing",
        first_breach([-0.05, -0.15, -0.30, -0.10], 20) == 2,
        "got=%s" % first_breach([-0.05, -0.15, -0.30, -0.10], 20))

    # L3 never breached -> both conventions coincide with the strategy's own terminal
    eq_ok = _synth_eq(300, cagr=0.10, vol=0.02, seed=3)
    k = kill_account(eq_ok, 50, flat_cash)
    leg("L3 an untouched floor leaves the strategy's own terminal",
        k["breach_bar"] is None and abs(k["idle_multiple"] - eq_ok[-1]) < 1e-12
        and abs(k["cash_multiple"] - eq_ok[-1]) < 1e-12,
        "idle=%.6f cash=%.6f" % (k["idle_multiple"], k["cash_multiple"]))

    # L4 cash convention: a killed account compounds at the cash rate for the rest
    eq_dip = _synth_eq(400, cagr=0.02, vol=0.01, seed=5, dd_at=100, dd=-0.30)
    cash = [0.01 / BARS_PER_YEAR] * 400     # 1%/yr
    k = kill_account(eq_dip, 20, cash)
    exp = k["idle_multiple"] * (1.0 + 0.01 / BARS_PER_YEAR) ** (399 - k["breach_bar"])
    leg("L4 cash convention compounds only after the kill bar",
        k["breach_bar"] is not None and abs(k["cash_multiple"] - exp) < 1e-12,
        "breach=%s cash=%.6f exp=%.6f" % (k["breach_bar"], k["cash_multiple"], exp))

    # L5 the identity: net == payout - premium, and premium is zero when both die together
    e_eq = _synth_eq(600, cagr=0.06, vol=0.12, seed=7, dd_at=200, dd=-0.25)
    b_eq = _synth_eq(600, cagr=0.06, vol=0.12, seed=7, dd_at=200, dd=-0.25)
    lg = insurance_leg(e_eq, b_eq, 20, flat_cash)
    leg("L5 identical books price at exactly zero net (the same-book placebo)",
        abs(lg["net_cny_cash"]) < 1e-9 and abs(lg["premium_cny"]) < 1e-9,
        "net=%.3e premium=%.3e" % (lg["net_cny_cash"], lg["premium_cny"]))

    # L6 a book that never dies is worth exactly its own terminal (no invented payout)
    alive = _synth_eq(600, cagr=0.15, vol=0.01, seed=9)
    lg2 = insurance_leg(alive, alive, 30, flat_cash)
    leg("L6 two surviving books are not an insurance event",
        lg2["both_alive"] is True and lg2["net_cny_cash"] == 0.0 and lg2["worth_it"] is None)

    # L7 stationary bootstrap: mean block 1 == iid; block > 1 keeps runs.
    # iid can still land on a coincidentally sequential pair (p=1/n), so the
    # assertion is "short runs vs long runs", not "exactly one".
    rng = _np.random.default_rng(1)
    iid = stationary_bootstrap_indices(2000, rng, mean_block=1.0)
    run_iid = max(len(list(g)) for g in _runs(iid))
    rng = _np.random.default_rng(1)
    blk = stationary_bootstrap_indices(2000, rng, mean_block=50)
    run_blk = max(len(list(g)) for g in _runs(blk))
    leg("L7 block length is load bearing (iid short runs, block long runs)",
        run_iid <= 5 and run_blk >= 20, "iid=%d blk=%d" % (run_iid, run_blk))

    # L8 bootstrap indices are in range and cover the circle
    leg("L8 bootstrap indices stay inside the sample",
        int(blk.min()) >= 0 and int(blk.max()) < 2000 and len(blk) == 2000)

    # L9 bootstrap determinism: same seed, same indices
    a = bootstrap_matrix(300, n_paths=5, mean_block=10, seed=42)
    b = bootstrap_matrix(300, n_paths=5, mean_block=10, seed=42)
    leg("L9 bootstrap is deterministic under a fixed seed", bool(_np.array_equal(a, b)))

    # L10 deeper hole dies first at the same floor (the monotone control).
    # Both dips are planted on the SAME bar so only the depth differs -- planting
    # them at different dates would test "earlier dip", which is a different statement.
    shallow = _synth_eq(900, cagr=0.05, vol=0.10, seed=13, dd_at=300, dd=-0.18)
    deep = _synth_eq(900, cagr=0.05, vol=0.10, seed=13, dd_at=300, dd=-0.35)
    ks = kill_account(shallow, 25, flat_cash)
    kd = kill_account(deep, 25, flat_cash)
    leg("L10 the deeper hole is the first to die (same bar, different depth)",
        kd["breach_bar"] is not None and ks["breach_bar"] is not None
        and kd["breach_bar"] <= ks["breach_bar"],
        "deep=%s shallow=%s" % (kd["breach_bar"], ks["breach_bar"]))

    # L11 _summ on a constant vector
    s = _summ([3.0] * 10)
    leg("L11 _summ is exact on a constant vector",
        s["median"] == 3.0 and s["mean"] == 3.0 and s["p05"] == 3.0 and s["n"] == 10)

    # L12 the cash loader reads the quote as an annualised percent, not a decimal
    cash_map, meta = load_cash_daily(["2011-05-13", "2011-05-16"])
    leg("L12 cash loader divides percent by 100",
        meta.get("present") is False or abs(cash_map[0] - 0.00625) < 1e-12,
        "first=%s meta_present=%s" % (cash_map[0] if cash_map else None, meta.get("present")))

    # L13 verdict words are pinned: no floor pays -> the honest word, not a polite one
    fake = [{"floor_pp": float(f), "worth_it": False, "both_alive": False,
             "net_cny_cash": -1.0} for f in (10, 20)]
    leg("L13 all-negative legs read 'never pays'", _single_path_verdict(fake)["verdict"]
        == "BAND_NEVER_PAYS_FOR_ITSELF")

    # L14 a failed negative control refuses to produce a verdict
    def _fake_band(net, win):
        return {"refill_q": 0.70,
                "bootstrap": {"%d" % f: {"band_wins_share_cash": win,
                                         "net_cny_cash": {"median": net}}
                              for f in FLOORS_PP}}

    v = _verdict({"0.70": _fake_band(1.0, 0.9)}, {"N1": {"ok": False}})
    leg("L14 a broken control cannot print a winning verdict", v == "NEGATIVE_CONTROL_FAILED")

    # L15 the sweep verdict is earned at the cell level: a positive median with a
    # minority win share is a lottery ticket, not insurance, and must not read "pays"
    leg("L15 a positive median with a minority win share is not a win",
        _verdict({"0.70": _fake_band(10000.0, 0.40)}, {"N1": {"ok": True}})
        == "NO_BAND_PAYS_FOR_ITSELF",
        _verdict({"0.70": _fake_band(10000.0, 0.40)}, {"N1": {"ok": True}}))

    # L16 and the honest positive: median above materiality AND majority of paths wins
    leg("L16 a paying band reads 'pays'",
        _verdict({"0.70": _fake_band(10000.0, 0.60)}, {"N1": {"ok": True}})
        == "EVERY_BAND_PAYS_ON_EVERY_FLOOR")

    # L17 a positive-but-immaterial median is not a win (1 yuan on a million is noise)
    leg("L17 materiality gate: 1 yuan on a million is not a win",
        _verdict({"0.70": _fake_band(1.0, 0.60)}, {"N1": {"ok": True}})
        == "NO_BAND_PAYS_FOR_ITSELF",
        "materiality=%.0f" % MIN_MONEY_CNY)

    # L18 floor units: a 20% floor is -0.20 on the drawdown axis, not -20
    leg("L18 floor is read as percent, not as a fraction",
        first_breach([-0.05, -0.25], 20) == 1 and first_breach([-0.05, -0.15], 20) is None,
        "pct=%s" % first_breach([-0.05, -0.25], 20))

    print("\nSummary: %d/%d PASS" % (ok[0], ok[1]))
    return 0 if ok[0] == ok[1] else 1


def _runs(idx):
    """Yield runs of consecutive integers (for the block-length leg)."""
    if len(idx) == 0:
        return
    start = 0
    for i in range(1, len(idx)):
        if idx[i] != idx[start] + (i - start):
            yield idx[start:i]
            start = i
    yield idx[start:]


# ---------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        o = build()
        write_json(o)
        write_md(o)
        print("wrote %s" % _rel(RESULT_JSON))
        print("wrote %s" % _rel(DOC_MD))
        print("verdict=%s" % o["verdict"])
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest" or cmd == "--selftest":
        return selftest()
    if cmd == "--check":
        return check()
    print("usage: cb_gate_floor_terminal.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
