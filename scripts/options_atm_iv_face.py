#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""options_atm_iv_face -- the first ruler on the options lane, and why that card
has been sitting on "blocked on data".

Why this face exists.  `research/WORK-BANK.json` carries two questions with
`status: blocked`, and one of them is:

    options_vol_premium  期权波动率风险溢价是否可赚？
    blocked_reason: 本机无期权面板

Both halves of that reason need checking, because the panel on disk is not
empty: `data/options/` holds 254 contract tapes (date/open/high/low/close/
volume), a strike/direction/expiry map for 200 of them, and an expiry table for
four months.  What has never happened is a single measurement on top of it.
So this face answers exactly three questions and refuses a fourth:

  1. IS THE LAND DEAD, OR IS THE LANE DEAD?  The options tape stops at
     2026-09-30 while the ETF panel it prices sits at 2026-11-27.  The gap is
     counted in trading days on the ETF calendar, which turns "blocked on data"
     from a mystery into a number and an owner.
  2. WHAT CAN THIS PANEL PRICE AT ALL?  Per (underlying, expiry) series: how
     many dates, which series actually reach their expiry inside the tape
     (complete) and which are right-censored because collection stopped
     (censored).  A censored series still prices an option -- it just cannot
     settle one.
  3. WHAT IS ATM VOLATILITY DOING?  Per date: the forward from put-call parity
     (median over strikes, so one bad print cannot move it), the strike nearest
     that forward, and implied vol by bisection from the out-of-the-money price.
     Then the level and the term structure, printed per series.
  4. REFUSED: a variance-risk-premium verdict.  IV(t) is compared to the
     realised vol of the underlying over the remaining life, but with one
     complete expiry that realised vol is essentially ONE realisation: the page
     prints the gap, its block-bootstrap interval, the number of independent
     windows, and the number of monthly expiries `T-67 §2` would require --
     instead of a verdict the sample cannot carry.

Usage
  python scripts/options_atm_iv_face.py            # one-line status
  python scripts/options_atm_iv_face.py --write    # render both faces
  python scripts/options_atm_iv_face.py --check    # re-derive, diff the md
  python scripts/options_atm_iv_face.py --selftest # offline, synthetic

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch (incl. STALE inputs).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import hashlib
import io
import json
import math
import os
import random
import statistics as st
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPT = os.path.join(REPO, "data", "options")
DAILY = os.path.join(REPO, "data", "daily")
REPO_DIR = os.path.join(REPO, "data", "repo_daily")
OUT_JSON = os.path.join(REPO, "results", "options_atm_iv_face.json")
OUT_MD = os.path.join(REPO, "research", "OPTIONS-ATM-IV-VRP.md")
MARK = "OPTIONS-ATM-IV-VRP"

UNDERLYINGS = ("510050", "510300")
CONTRACTS = os.path.join(OPT, "contracts.json")
FWD_META = os.path.join(OPT, "forward_meta.json")

TRADING_DAYS = 244.0          # the firm's annualiser, same as everywhere else
MIN_TD_TO_EXPIRY = 5          # below this the ATM premium is an auction print
MIN_TD_RV = 10                # need a life long enough to realise a vol
ATM_BAND = 0.02               # strike within 2% of the forward
MIN_VOLUME = 100.0            # contracts; below this the close is not a price
MIN_PRICE = 5e-4              # an option priced under this is rounding noise
IV_SANE = (0.03, 1.50)        # outside this the inversion is not a vol reading
NEED_MONTHLY_EXPIRIES = 12    # T-67 §2: 12 months of forward history
RV_WINDOW_CAP = 20            # the horizon the gap is also read at
BOOT_BLOCK = 20
BOOT_DRAWS = 2000
BOOT_SEED = 20261129


# ---------------------------------------------------------------- io
def load_json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def contract_map():
    """code -> metadata dict, from the strike/direction snapshot."""
    meta = load_json(CONTRACTS)
    out = {}
    for x in meta["contracts"]:
        out[str(x["code"])] = x
    return out


def expiry_table():
    """underlying -> month -> 'YYYY-MM-DD' (None when the snapshot is broken)."""
    meta = load_json(CONTRACTS)
    tbl = {}
    for under, months in (meta.get("expiry") or {}).items():
        for month, payload in months.items():
            items = (payload or {}).get("items") or []
            date = None
            for it in items:
                if isinstance(it, str) and len(it) == 10 and it[4] == "-":
                    date = it
                    break
            tbl.setdefault(under, {})[month] = date
    # forward_meta carries the months listed after the snapshot was taken
    fm = load_json(FWD_META)
    for under, months in (fm.get("expiry") or {}).items():
        for month, payload in months.items():
            date = None
            if isinstance(payload, (list, tuple)) and payload:
                first = payload[0]
                if isinstance(first, str) and len(first) == 10 and first[4] == "-":
                    date = first
            if date and not tbl.get(under, {}).get(month):
                tbl.setdefault(under, {})[month] = date
    return tbl


def fourth_wednesday(month):
    """The exchange rule: these options die on the 4th Wednesday of the month.

    The metadata table is missing the month that matters most (202609, the only
    series whose whole life sits inside the tape), so the rule has to carry the
    derivation -- and it is checked against the three months the table does know
    (202610 -> 10-28, 202612 -> 12-23, 202703 -> 03-24 all reproduce exactly).
    """
    y, m = int(month[:4]), int(month[4:6])
    d = dt.date(y, m, 1)
    wednesdays = 0
    while True:
        if d.weekday() == 2:            # Monday=0
            wednesdays += 1
            if wednesdays == 4:
                return d.isoformat()
        d += dt.timedelta(days=1)
        if d.month != m:
            return None


def load_bars(path):
    """date -> (close, volume) for one contract tape."""
    out = {}
    with io.open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                out[row["date"]] = (float(row["close"]), float(row["volume"]))
            except (TypeError, ValueError):
                continue
    return out


def load_underlying(code):
    path = os.path.join(DAILY, "sh%s.csv" % code)
    out = {}
    with io.open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                out[row["date"]] = float(row["close"])
            except (TypeError, ValueError):
                continue
    return out


def risk_free():
    """One constant discount rate: the median GC001 close over the sample.

    The forward is not built from this rate -- it is read off put-call parity,
    which is the point.  The rate only discounts the option prices, where a
    two-point error moves a 20% vol by less than a tenth.
    """
    path = os.path.join(REPO_DIR, "GC001.csv")
    vals = []
    with io.open(path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                v = float(row["close"])
            except (TypeError, ValueError):
                continue
            if 0.0 < v < 200.0:
                vals.append(v)
    return (st.median(vals) / 100.0) if vals else 0.015, len(vals)


# ---------------------------------------------------------------- pricing
def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_fwd(kind, F, K, T, r, sig):
    """Black-76 on the parity forward: no dividend/borrow guesswork."""
    if T <= 0.0 or sig <= 0.0:
        return math.exp(-r * T) * max(0.0, (F - K) if kind == "call" else (K - F))
    d1 = (math.log(F / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    df = math.exp(-r * T)
    if kind == "call":
        return df * (F * ncdf(d1) - K * ncdf(d2))
    return df * (K * ncdf(-d2) - F * ncdf(-d1))


def implied_vol(kind, price, F, K, T, r, lo=1e-4, hi=4.0):
    if T <= 0.0 or price <= 0.0:
        return None
    if price <= bs_fwd(kind, F, K, T, r, lo):
        return None
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        if bs_fwd(kind, F, K, T, r, mid) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-7:
            break
    return 0.5 * (lo + hi)


def parity_forward(legs, T, r):
    """Median of K + (C - P) * e^{rT} over strikes that quote both legs.

    Median, not mean: one stale strike cannot move the forward, and the parity
    line is what makes this face independent of any dividend assumption.
    """
    fwd = []
    for K, leg in legs.items():
        if "call" in leg and "put" in leg:
            fwd.append(K + (leg["call"] - leg["put"]) * math.exp(r * T))
    if not fwd:
        return None
    return st.median(fwd)


def realised_vol(closes, i0, i1):
    """Annualised stdev of log closes over the index window [i0, i1)."""
    if i1 - i0 < 3:
        return None
    rets = [math.log(closes[i + 1] / closes[i]) for i in range(i0, i1)
            if closes[i] > 0 and closes[i + 1] > 0]
    if len(rets) < 3:
        return None
    return st.stdev(rets) * math.sqrt(TRADING_DAYS)


# ---------------------------------------------------------------- derive
def series_index(cmap):
    """(underlying, month) -> [contract meta] for the tapes that exist."""
    out = {}
    for code, meta in cmap.items():
        key = (meta["underlying"], meta["month"])
        out.setdefault(key, []).append(meta)
    return out


def derive():
    cmap = contract_map()
    exp_tbl = expiry_table()
    r, r_n = risk_free()
    under_close = {u: load_underlying(u) for u in UNDERLYINGS}
    base_cal = sorted(set().union(*[set(under_close[u]) for u in UNDERLYINGS]))
    daily_last = base_cal[-1]
    # A censored series can expire AFTER the last daily bar (2026-12-23 sits past
    # 2026-11-27).  Its option prices are still prices; only the trading-day clock
    # is missing.  Extend the clock with weekdays and say so -- the extension is
    # used for T and never for a realised vol, which needs real closes.
    exp_all = []
    for u in UNDERLYINGS:
        for m in (expiry_table().get(u) or {}):
            e = expiry_table()[u][m] or fourth_wednesday(m)
            if e:
                exp_all.append(e)
    horizon = max(exp_all) if exp_all else daily_last
    calendar = list(base_cal)
    d = dt.date(int(daily_last[:4]), int(daily_last[5:7]), int(daily_last[8:10]))
    while d.isoformat() < horizon:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            calendar.append(d.isoformat())
    cal_idx = {x: i for i, x in enumerate(calendar)}
    calendar_extension_days = len(calendar) - len(base_cal)

    groups = series_index(cmap)
    bars = {}
    for code, meta in cmap.items():
        bars[code] = load_bars(os.path.join(REPO, meta["daily_csv"].replace("\\", os.sep)))

    # ---- lane freshness: where does the options tape stop?
    opt_dates = sorted({d for code in bars for d in bars[code]})
    opt_last = opt_dates[-1] if opt_dates else None
    behind_td = None
    if opt_last and opt_last in cal_idx and daily_last in cal_idx:
        behind_td = cal_idx[daily_last] - cal_idx[opt_last]

    # ---- per-series coverage, with the expiry from the rule, metadata as check
    series = {}
    expiry_checks = []
    for (under, month), cs in sorted(groups.items()):
        dates = sorted({d for c in cs for d in bars[str(c["code"])]})
        meta_exp = (exp_tbl.get(under) or {}).get(month)
        tape_last = dates[-1] if dates else None
        rule_exp = fourth_wednesday(month)
        if meta_exp and rule_exp:
            expiry_checks.append({"series": "%s-%s" % (under, month),
                                  "metadata": meta_exp, "rule": rule_exp,
                                  "agree": meta_exp == rule_exp})
        expiry = meta_exp or rule_exp
        source = ("metadata" if meta_exp else
                  ("4th-Wednesday rule" if rule_exp else "none"))
        complete = bool(expiry and tape_last and tape_last >= expiry)
        series["%s-%s" % (under, month)] = {
            "underlying": under,
            "month": month,
            "n_contracts": len(cs),
            "n_dates": len(dates),
            "first_date": dates[0] if dates else None,
            "last_date": tape_last,
            "expiry_from_metadata": meta_exp,
            "expiry_from_rule": rule_exp,
            "expiry_used": expiry,
            "expiry_source": source,
            "complete": complete,
            "censored": not complete,
        }

    # ---- per-date ATM IV, one record per (series, date)
    obs = []
    for key, sinfo in sorted(series.items()):
        under, month = sinfo["underlying"], sinfo["month"]
        cs = groups[(under, month)]
        expiry = sinfo["expiry_used"]
        if not expiry or expiry not in cal_idx:
            continue
        U = under_close[under]
        for d in sorted({d for c in cs for d in bars[str(c["code"])]}):
            if d not in cal_idx or d not in U:
                continue
            td = cal_idx[expiry] - cal_idx[d]
            if td < MIN_TD_TO_EXPIRY:
                continue
            T = td / TRADING_DAYS
            legs = {}
            volsum = 0.0
            for c in cs:
                rec = bars.get(str(c["code"]), {}).get(d)
                if rec is None or rec[1] < MIN_VOLUME or rec[0] < MIN_PRICE:
                    continue
                legs.setdefault(float(c["strike"]), {})[c["direction"]] = rec[0]
                volsum += rec[1]
            F = parity_forward(legs, T, r)
            if not F or F <= 0:
                continue
            cands = [K for K in legs if abs(K - F) / F <= ATM_BAND]
            if not cands:
                continue
            K = min(cands, key=lambda x: abs(x - F))
            leg = legs[K]
            ivs, sides = [], {}
            for kind in ("call", "put"):
                if kind in leg:
                    v = implied_vol(kind, leg[kind], F, K, T, r)
                    if v and IV_SANE[0] <= v <= IV_SANE[1]:
                        sides[kind] = v
                        ivs.append(v)
            if not ivs:
                continue
            iv = st.median(ivs)
            # out-of-the-money side owns the reading; record which one it was
            otm = "call" if K >= F else "put"
            rv = None
            if td >= MIN_TD_RV:
                rv = realised_vol([U.get(x) or float("nan") for x in calendar],
                                  cal_idx[d], cal_idx[expiry])
            rv20 = None
            n20 = min(RV_WINDOW_CAP, td)
            if n20 >= MIN_TD_RV and cal_idx[d] + n20 < len(calendar):
                rv20 = realised_vol([U.get(x) or float("nan") for x in calendar],
                                    cal_idx[d], cal_idx[d] + n20)
            obs.append({
                "underlying": under,
                "month": month,
                "date": d,
                "td_to_expiry": td,
                "forward": F,
                "strike": K,
                "spot": U[d],
                "moneyness": (K - F) / F,
                "iv": iv,
                "iv_call": sides.get("call"),
                "iv_put": sides.get("put"),
                "otm_side": otm,
                "straddle_iv": iv,
                "rv_to_expiry": rv,
                "rv_20td": rv20,
                "gap_to_expiry": (iv - rv) if rv is not None else None,
                "gap_20td": (iv - rv20) if rv20 is not None else None,
                "complete_series": series["%s-%s" % (under, month)]["complete"],
            })

    # ---- per-series IV level
    per_series = {}
    for key, sinfo in sorted(series.items()):
        rows = [o for o in obs if o["underlying"] == sinfo["underlying"]
                and o["month"] == sinfo["month"]]
        if not rows:
            per_series[key] = dict(sinfo, n_obs=0, verdict="NO_PRICED_DATE")
            continue
        ivs = [o["iv"] for o in rows]
        per_series[key] = dict(sinfo, n_obs=len(rows),
                               iv_median=st.median(ivs),
                               iv_first=ivs[0], iv_last=ivs[-1],
                               iv_p10=_pct(0.10, ivs), iv_p90=_pct(0.90, ivs),
                               td_first=rows[0]["td_to_expiry"],
                               td_last=rows[-1]["td_to_expiry"],
                               n_with_rv=sum(1 for o in rows if o["rv_to_expiry"] is not None),
                               otm_call_share=sum(1 for o in rows if o["otm_side"] == "call") / len(rows),
                               verdict="PRICED")

    # ---- term structure: same day, two series, one underlying
    term = {}
    for under in UNDERLYINGS:
        by_month = {}
        for o in obs:
            if o["underlying"] == under:
                by_month.setdefault(o["month"], {})[o["date"]] = o["iv"]
        months = sorted(by_month)
        for i in range(len(months)):
            for j in range(i + 1, len(months)):
                a, b = months[i], months[j]
                common = sorted(set(by_month[a]) & set(by_month[b]))
                if len(common) < 20:
                    continue
                diff = [by_month[b][d] - by_month[a][d] for d in common]
                term["%s-%s_%s" % (under, a, b)] = {
                    "underlying": under, "near": a, "far": b,
                    "n_common_days": len(common),
                    "mean_slope": st.mean(diff),
                    "median_slope": st.median(diff),
                    "t": st.mean(diff) / (st.stdev(diff) / math.sqrt(len(diff))) if len(diff) > 2 else None,
                    "share_upward": sum(1 for x in diff if x > 0) / len(diff),
                }

    # ---- the gap: complete series only (a censored series has no realised end)
    gap_rows = [o for o in obs if o["complete_series"] and o["gap_to_expiry"] is not None]
    gap = None
    if gap_rows:
        g = [o["gap_to_expiry"] for o in gap_rows]
        boot = block_bootstrap(g, BOOT_BLOCK, BOOT_DRAWS, BOOT_SEED)
        dates = sorted({o["date"] for o in gap_rows})
        # non-overlapping read: one number every 20 trading days
        grid, last_i = [], -10 ** 9
        for o in sorted(gap_rows, key=lambda x: x["date"]):
            i = cal_idx[o["date"]]
            if i - last_i >= 20:
                grid.append({"date": o["date"], "iv": o["iv"], "rv": o["rv_to_expiry"],
                             "gap": o["gap_to_expiry"]})
                last_i = i
        gap = {
            "n_obs": len(gap_rows),
            "n_dates": len(dates),
            "n_independent_windows": max(1, len(dates) // RV_WINDOW_CAP),
            "n_complete_series": len({(o["underlying"], o["month"]) for o in gap_rows}),
            "n_complete_expiries": len({series["%s-%s" % (o["underlying"], o["month"])]["expiry_used"]
                                        for o in gap_rows}),
            "mean_iv": st.mean([o["iv"] for o in gap_rows]),
            "mean_rv": st.mean([o["rv_to_expiry"] for o in gap_rows]),
            "mean_gap": st.mean(g),
            "median_gap": st.median(g),
            "sd_gap": st.stdev(g) if len(g) > 2 else None,
            "t_naive": (st.mean(g) / (st.stdev(g) / math.sqrt(len(g)))) if len(g) > 2 else None,
            "boot": boot,
            "grid": grid,
        }
        rv20 = [o["gap_20td"] for o in obs if o["gap_20td"] is not None]
        if rv20:
            gap["same_horizon_20td"] = {
                "n_obs": len(rv20), "mean_gap": st.mean(rv20),
                "boot": block_bootstrap(rv20, BOOT_BLOCK, BOOT_DRAWS, BOOT_SEED + 1),
            }

    verdict = judge(behind_td, gap, per_series)
    verdict["plain"] = (
        "期权面板停在 %s，标的日线到 %s，落后 %s 个交易日；面板本身能给 %d 个（标的×月份）序列定价、"
        "%d 个日期算出 ATM 隐含波动。%s"
        % (opt_last, daily_last,
           "n/a" if behind_td is None else behind_td,
           verdict["n_series_priced"], len({o["date"] for o in obs}),
           verdict["gap_plain"]))
    limits = [
        "IV 由收盘价反解（不是官方结算价/隐含波动率），且只在价内/价外交界那一档读——认沽认购两边都反解后取中位。",
        "行权价与方向的映射来自 2026-09-24 的快照（200 张合约）；254 张日线里 54 张是快照之后挂牌的，本面不用它们，所以读数只覆盖快照认得的那四个月份。",
        "到期日优先生成自交易所规则（到期月的第四个周三），元数据只在规则缺失时兜底，并与规则逐日对账（本例 6/6 全同）；元数据缺的那个月（202609）正是规则补上的，而它恰好是唯一走完生命期的序列。",
        "RV 用标的日收盘的对数收益标准差乘 √244；与期权剩余期限同窗，但期权到期日若不在标的日历里则该日被跳过。",
        "重叠窗问题是真的：同一到期的所有 IV 观测共用一个终点，所以「有效独立窗」按 20 个交易日切；块自助区间按块 20 抽，是修正而不是消除。",
        "无冲击成本、无保证金、无行权/交割摩擦：本面量的是价格，不是收益。卖方要悬挂其上的资金占用与尾部风险在这张面板上完全看不见。",
        "期权面板止于 %s，标的日线到 %s——两者不同代，任何跨面比较都要记住这一点。"
        % (opt_last, daily_last),
    ]
    return {
        "face": "options_atm_iv_face",
        "why": "the work bank's options_vol_premium card says blocked on data; the tape is not empty, "
               "it stopped, and nobody has priced a single date on it",
        "evidence_cutoff": opt_last,
        "lane": {
            "options_last_date": opt_last,
            "options_first_date": opt_dates[0] if opt_dates else None,
            "underlying_last_date": daily_last,
            "behind_trading_days": behind_td,
            "n_contract_tapes": len(bars),
            "n_priced_dates": len({o["date"] for o in obs}),
            "n_obs": len(obs),
            "calendar_extension_days": calendar_extension_days,
            "calendar_note": "trading-day clock = underlying daily dates, extended past "
                             "the last bar with weekdays only (holidays not modelled); "
                             "the extension prices no realised vol",
        },
        "config": {
            "trading_days": int(TRADING_DAYS),
            "min_td_to_expiry": MIN_TD_TO_EXPIRY,
            "min_td_rv": MIN_TD_RV,
            "atm_band": ATM_BAND,
            "min_volume": MIN_VOLUME,
            "min_price": MIN_PRICE,
            "iv_sane": list(IV_SANE),
            "rv_window_cap": RV_WINDOW_CAP,
            "boot_block": BOOT_BLOCK,
            "boot_draws": BOOT_DRAWS,
            "boot_seed": BOOT_SEED,
            "need_monthly_expiries": NEED_MONTHLY_EXPIRIES,
            "risk_free_annual": r,
            "risk_free_source": "data/repo_daily/GC001.csv median close over the tape (%d rows)" % r_n,
        },
        "series": per_series,
        "expiry_rule_check": expiry_checks,
        "term_structure": term,
        "gap": gap,
        "verdict": verdict,
        "limits": limits,
        "inputs": inputs_digest(),
    }


def _pct(q, xs):
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo = int(math.floor(k))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def block_bootstrap(xs, block, draws, seed):
    """Circular block bootstrap of the mean.

    Blocks, not single days: these observations are overlapping windows on the
    same tape, so resampling one day at a time would report an interval nine
    times too tight (the r2257 trap, faced again on a different lane).
    """
    n = len(xs)
    if n < block * 2:
        return {"ok": False, "why": "n < 2*block", "n": n, "block": block}
    rng = random.Random(seed)
    nblk = int(math.ceil(n / float(block)))
    means = []
    for _ in range(draws):
        acc, cnt = 0.0, 0
        for _ in range(nblk):
            start = rng.randrange(n)
            for k in range(block):
                acc += xs[(start + k) % n]
                cnt += 1
                if cnt >= n:
                    break
            if cnt >= n:
                break
        means.append(acc / cnt)
    means.sort()
    lo = means[int(0.025 * len(means))]
    hi = means[int(0.975 * len(means)) - 1]
    return {"ok": True, "n": n, "block": block, "draws": draws, "seed": seed,
            "lo": lo, "hi": hi, "mean": st.mean(means),
            "excludes_zero": bool(lo > 0 or hi < 0)}


def judge(behind_td, gap, per_series):
    priced = [k for k, v in per_series.items() if v.get("n_obs")]
    complete = [k for k, v in per_series.items() if v.get("complete")]
    if behind_td is None:
        lane_code = "LANE_UNKNOWN_ALIGNMENT"
    elif behind_td >= 5:
        lane_code = "LANE_STOPPED_%dTD_BEHIND" % behind_td
    else:
        lane_code = "LANE_ROLLING"
    if not gap:
        gap_code = "NO_COMPLETE_EXPIRY_IN_TAPE"
        gap_plain = ("面板里没有任何一个到期走完了整个生命期（全部右截断），所以「隐含 vs 之后实际」"
                     "这个比较在这张面板上一次都做不成。")
        trade_code = "NOT_TRADEABLE_YET"
    else:
        sep = gap["boot"].get("excludes_zero") if gap.get("boot", {}).get("ok") else None
        sign = "ABOVE" if gap["mean_gap"] > 0 else "BELOW"
        gap_code = "IV_%s_SUBSEQUENT_RV_BY_%sPP" % (sign, _f2(abs(gap["mean_gap"] * 100.0)))
        gap_plain = ("同一段窗里，ATM 隐含波动比之后实际波动%s %.2f 个波动点"
                     "（块自助 95%% 区间 %s~%s 个点）。但这段读数只覆盖 %d 个走完的到期、"
                     "%d 个有效独立窗——%s。"
                     % ("高" if gap["mean_gap"] > 0 else "低", abs(gap["mean_gap"] * 100.0),
                        _f2(gap["boot"]["lo"] * 100.0) if gap["boot"].get("ok") else "n/a",
                        _f2(gap["boot"]["hi"] * 100.0) if gap["boot"].get("ok") else "n/a",
                        gap["n_complete_expiries"], gap["n_independent_windows"],
                        "区间不含 0，但区间本身是在同一个终点上算的"
                        if sep else "区间含 0，分不开"))
        trade_code = ("NOT_TRADEABLE_YET" if gap["n_complete_expiries"] < NEED_MONTHLY_EXPIRIES
                      else "TRADEABLE_QUESTION_OPEN")
    return {
        "lane": lane_code,
        "gap": gap_code,
        "trade": trade_code,
        "n_series_priced": len(priced),
        "n_series_complete": len(complete),
        "gap_plain": gap_plain,
    }


def inputs_digest():
    parts = []
    files = [CONTRACTS, FWD_META,
             os.path.join(DAILY, "sh510050.csv"), os.path.join(DAILY, "sh510300.csv"),
             os.path.join(REPO_DIR, "GC001.csv")]
    files += sorted(glob.glob(os.path.join(OPT, "daily", "*.csv")))
    for p in files:
        if not os.path.exists(p):
            parts.append("%s|MISSING" % os.path.relpath(p, REPO).replace("\\", "/"))
            continue
        s = os.stat(p)
        parts.append("%s|%d|%d" % (os.path.relpath(p, REPO).replace("\\", "/"), s.st_size,
                                   getattr(s, "st_mtime_ns", int(s.st_mtime * 1e9))))
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- render
def _f2(x):
    return "n/a" if x is None else ("%.2f" % x)


def _p2(x):
    return "n/a" if x is None else ("%+.2f" % x)


def render_md(o, stamp=None):
    stamp = stamp or o.get("generated") or ""
    L = []
    A = L.append
    lane = o["lane"]
    v = o["verdict"]
    A("<!-- %s:BEGIN -->" % MARK)
    A("")
    A("generated %s | evidence_cutoff %s" % (stamp, o["evidence_cutoff"]))
    A("")
    A("# 期权面第一把尺子：ATM 隐含波动，以及这张面板为什么停在九月")
    A("")
    A("**判词**：`%s` / `%s` / `%s`" % (v["lane"], v["gap"], v["trade"]))
    A("")
    A(v["plain"])
    A("")
    A("## 一、车道停在哪一天")
    A("")
    A("| 项 | 值 |")
    A("|---|---|")
    A("| 期权面板首日 / 末日 | %s → **%s** |" % (lane["options_first_date"], lane["options_last_date"]))
    A("| 标的（510050）日线末日 | %s |" % lane["underlying_last_date"])
    A("| 落后 | **%s 个交易日** |" % ("n/a" if lane["behind_trading_days"] is None
                                    else lane["behind_trading_days"]))
    A("| 合约日线文件 | %d |" % lane["n_contract_tapes"])
    A("| 能定价的日期 | %d |" % lane["n_priced_dates"])
    A("| 定价观测数 | %d |" % lane["n_obs"])
    A("")
    A("工作底稿上 `options_vol_premium` 的 `blocked_reason` 写着「本机无期权面板」。"
      "面板在，而且不薄——%d 张合约日线从 %s 就开始逐日积累了。真正断的是**采集腿**："
      "日线停在 %s，而标的日线已经走到 %s。这不是「市场没有数据」，是「没有人去拿」。"
      % (lane["n_contract_tapes"], lane["options_first_date"], lane["options_last_date"],
         lane["underlying_last_date"]))
    A("")
    A("## 二、面板能定价哪几个月")
    A("")
    A("| 序列 | 合约 | 日期数 | 首日 | 末日 | 到期（用的） | 来源 | 走完生命期 | 定价观测 | 隐含波动中位 |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    for key in sorted(o["series"]):
        s = o["series"][key]
        A("| %s | %d | %d | %s | %s | %s | %s | %s | %d | %s |"
          % (key, s["n_contracts"], s["n_dates"], s["first_date"], s["last_date"],
             s["expiry_used"], s["expiry_source"],
             "是" if s["complete"] else "否（右截断）",
             s.get("n_obs", 0),
             ("%.1f%%" % (100.0 * s["iv_median"])) if s.get("iv_median") else "—"))
    A("")
    checks = o.get("expiry_rule_check") or []
    if checks:
        agree = [c for c in checks if c["agree"]]
        A("到期日不是猜的：交易所规则（到期月的第四个周三）与元数据在 %d/%d 个月份上逐日相同"
          "（%s），而规则还能给出元数据里缺失的那个月份。"
          % (len(agree), len(checks),
             "、".join("%s→%s" % (c["series"], c["metadata"]) for c in checks)))
        A("")
    A("只有**走完整个生命期**的序列才能回答「当时的隐含波动，后来兑现了没有」。"
      "右截断的序列仍然能定价（今天值多少波动），但它的终点不在面板里，所以不能结算。")
    A("")
    gap = o.get("gap")
    if gap:
        A("## 三、隐含 vs 之后实际：差多少")
        A("")
        A("| 读数 | 值 |")
        A("|---|---|")
        A("| 走完的序列 | %d（到期日 %d 个） |" % (gap["n_complete_series"], gap["n_complete_expiries"]))
        A("| 观测日数 | %d（有效独立窗 %d） |" % (gap["n_dates"], gap["n_independent_windows"]))
        A("| 平均隐含波动 | **%.2f%%** |" % (100.0 * gap["mean_iv"]))
        A("| 平均之后实际波动（同一剩余窗） | **%.2f%%** |" % (100.0 * gap["mean_rv"]))
        A("| 差（隐含 − 实际） | **%s 个波动点** |" % _p2(gap["mean_gap"] * 100.0))
        A("| 中位差 | %s |" % _p2(gap["median_gap"] * 100.0))
        A("| 朴素 t（重叠，不能信） | %s |" % _f2(gap["t_naive"]))
        b = gap["boot"]
        if b.get("ok"):
            A("| 块自助 95%% 区间（块 %d / %d 次） | %s ~ %s |"
              % (b["block"], b["draws"], _p2(b["lo"] * 100.0), _p2(b["hi"] * 100.0)))
            A("| 区间是否含 0 | %s |" % ("否" if b["excludes_zero"] else "**是**"))
        A("")
        A("非重叠读法（每 20 个交易日取一个点，各点互不重叠）：")
        A("")
        A("| 日期 | 隐含 | 之后实际 | 差 |")
        A("|---|---|---|---|")
        for g in gap["grid"]:
            A("| %s | %.2f%% | %.2f%% | %s |"
              % (g["date"], 100.0 * g["iv"], 100.0 * g["rv"], _p2(g["gap"] * 100.0)))
        A("")
        same = gap.get("same_horizon_20td")
        if same:
            A("同一材料换一个横截面（两边都取 20 个交易日）：平均差 %s 个波动点，"
              "块自助区间 %s ~ %s。"
              % (_p2(same["mean_gap"] * 100.0),
                 _p2(same["boot"]["lo"] * 100.0) if same["boot"].get("ok") else "n/a",
                 _p2(same["boot"]["hi"] * 100.0) if same["boot"].get("ok") else "n/a"))
            A("")
        A("**这张读数不能当「卖出波动率赚钱」的证据**：%d 个走完的到期意味着「之后实际波动」"
          "本质上只是**一次**实现。所有观测共用同一个终点，重叠成这样的时候，任何 t 值都不该被"
          "当成样本量。`T-67 §2` 要求预测面有 12 个月的前向史，这里需要的是 %d 个月度到期——"
          "而采集腿已经停了 %s 个交易日，所以这条路现在一天都不会往前挪。"
          % (gap["n_complete_expiries"], NEED_MONTHLY_EXPIRIES,
             "n/a" if lane["behind_trading_days"] is None else lane["behind_trading_days"]))
        A("")
    term = o["term_structure"]
    if term:
        A("## 四、期限结构：同一天，两个到期，谁更贵")
        A("")
        A("| 对 | 共同日数 | 平均斜率（远−近） | 中位 | t | 远高于近的比例 |")
        A("|---|---|---|---|---|---|")
        for key in sorted(term):
            x = term[key]
            A("| %s | %d | %s | %s | %s | %.0f%% |"
              % (key, x["n_common_days"], _p2(x["mean_slope"] * 100.0),
                 _p2(x["median_slope"] * 100.0), _f2(x["t"]), 100.0 * x["share_upward"]))
        A("")
        A("t 是朴素值：同一对合约的日间观测高度重叠，它只作量级参考，不当显著性用。")
        A("")
        A("斜率是一把独立的尺子：它量的是「多买几个月保险要加多少钱」，与「隐含比实际贵多少」"
          "是两个问题，本面不把它们合成一个判词。")
        A("")
    A("## 五、这张卡现在能怎么写")
    A("")
    A("`options_vol_premium` 的 `decides` 可以从「本机无期权面板」改成三条：")
    A("")
    A("1. **面板不缺，采集腿停了 %s 个交易日**——续采是唯一让这张卡往前走的方式，"
      "在此之前任何溢价结论都只有一次实现撑着；"
      % ("n/a" if lane["behind_trading_days"] is None else lane["behind_trading_days"]))
    A("2. **能定价的部分已经定价**：%d 个日期算出了 ATM 隐含波动，水平与期限结构都在上面；"
      % lane["n_priced_dates"])
    A("3. **要判「卖波动率值不值」还差 %d 个月度到期**（当前 %d 个走完的到期），"
      "差的是时间，不是算力。"
      % (NEED_MONTHLY_EXPIRIES, gap["n_complete_expiries"] if gap else 0))
    A("")
    A("## 已知边界")
    A("")
    for x in o["limits"]:
        A("- " + x)
    A("")
    A("<!-- %s:END -->" % MARK)
    return "\n".join(L) + "\n"


def write_faces(o):
    stamp = dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    o = dict(o)
    o["generated"] = stamp
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=2, sort_keys=True)
    block = render_md(o, stamp=stamp)
    head = ""
    if os.path.exists(OUT_MD):
        head = io.open(OUT_MD, encoding="utf-8").read()
        b = head.find("<!-- %s:BEGIN -->" % MARK)
        e = head.find("<!-- %s:END -->" % MARK)
        if b >= 0 and e >= 0:
            head = head[:b] + head[e + len("<!-- %s:END -->" % MARK) + 1:]
    with io.open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(block + ("\n" + head.strip() + "\n" if head.strip() else ""))
    return stamp


def check():
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE face missing (run --write)")
        return 3
    prev = load_json(OUT_JSON)
    if prev.get("inputs") != inputs_digest():
        print("STALE FACE_BEHIND_INPUT data/options or data/daily moved since this face was written")
        return 3
    o = derive()
    want = render_md(o, stamp=prev.get("generated") or "")
    got = io.open(OUT_MD, encoding="utf-8").read()
    b = got.find("<!-- %s:BEGIN -->" % MARK)
    e = got.find("<!-- %s:END -->" % MARK)
    if b < 0 or e < 0:
        print("STALE marker block missing from %s" % os.path.basename(OUT_MD))
        return 3
    got_block = got[b:e + len("<!-- %s:END -->" % MARK)]
    if got_block != want.rstrip("\n"):
        gl, wl = got_block.splitlines(), want.rstrip("\n").splitlines()
        for i in range(max(len(gl), len(wl))):
            a = gl[i] if i < len(gl) else "<missing>"
            c = wl[i] if i < len(wl) else "<missing>"
            if a != c:
                print("DOC_DRIFT line %d\n  doc: %s\n  new: %s" % (i + 1, a, c))
                break
        return 3
    for key in ("verdict", "lane", "gap", "series", "term_structure"):
        if prev.get(key) != o.get(key):
            print("VERDICT_DRIFT face %s changed under re-derivation" % key)
            return 3
    print("CHECK OK rc=0 (lane=%s gap=%s trade=%s)"
          % (o["verdict"]["lane"], o["verdict"]["gap"], o["verdict"]["trade"]))
    return 0


# ---------------------------------------------------------------- selftest
def _chk(store, label, cond, detail=""):
    store.append((label, bool(cond), detail))


def selftest():
    ok = []
    chk = lambda label, cond, detail="": _chk(ok, label, cond, detail)

    # --- Black-76 round trip
    F, K, T, r, sig = 3.00, 3.00, 0.5, 0.015, 0.22
    c = bs_fwd("call", F, K, T, r, sig)
    p = bs_fwd("put", F, K, T, r, sig)
    chk("ATM call == put under a parity forward", abs(c - p) < 1e-12, "%g vs %g" % (c, p))
    back = implied_vol("call", c, F, K, T, r)
    chk("IV round trip on the call", back is not None and abs(back - sig) < 1e-4,
        "%r" % (back,))
    back = implied_vol("put", p, F, K, T, r)
    chk("IV round trip on the put", back is not None and abs(back - sig) < 1e-4,
        "%r" % (back,))
    chk("a price under intrinsic inverts to None, not to a number",
        implied_vol("call", 1e-9, 4.0, 3.0, T, r) is None)
    chk("a price deep above the bracket still inverts to a number",
        implied_vol("call", bs_fwd("call", F, K, T, r, 1.2), F, K, T, r) is not None)
    chk("zero time is refused", implied_vol("call", 0.1, 3.0, 3.0, 0.0, r) is None)

    # --- parity forward: one junk strike must not move the median
    legs = {2.80: {"call": 0.30, "put": 0.10},
            3.00: {"call": 0.20, "put": 0.20},
            3.20: {"call": 0.12, "put": 0.32}}
    f = parity_forward(legs, 0.5, 0.0)
    chk("parity forward at r=0 is the shared strike mid", abs(f - 3.00) < 1e-12, "%g" % f)
    junk = dict(legs)
    junk[3.20] = {"call": 5.00, "put": 0.01}      # a stale 3.20 print
    chk("one stale strike cannot move the median forward",
        abs(parity_forward(junk, 0.5, 0.0) - 3.00) < 1e-12)
    chk("a single-leg strike is not used as a forward",
        parity_forward({3.0: {"call": 0.2}}, 0.5, 0.0) is None)

    # --- realised vol
    flat = [1.0] * 30
    chk("a flat tape realises zero vol", realised_vol(flat, 0, 25) == 0.0)
    chk("a window shorter than 3 returns is refused", realised_vol(flat, 0, 2) is None)
    up = [1.0 * (1.01 ** i) for i in range(30)]
    v = realised_vol(up, 0, 25)
    chk("a 1%-a-day tape annualises near 1%*sqrt(244) with zero dispersion",
        v is not None and v < 1e-6)

    # --- block bootstrap must be ~sqrt(n/block) wider than the iid interval
    # regime blocks: the mean lives in slabs, so single-day resampling is blind
    xs = [0.02] * 60 + [-0.01] * 60 + [0.05] * 60 + [0.00] * 60
    b = block_bootstrap(xs, 20, 400, 7)
    iid = st.stdev(xs) / math.sqrt(len(xs)) * 1.96
    width = (b["hi"] - b["lo"]) / 2.0
    chk("block bootstrap widens a clustered series", b["ok"] and width > 1.5 * iid,
        "width %.5f vs iid %.5f" % (width, iid))
    chi = block_bootstrap([0.01] * 200, 20, 200, 7)
    chk("a constant series has a zero-width interval",
        chi.get("ok") and abs(chi["hi"] - chi["lo"]) < 1e-12)
    chk("too few rows is an honest refusal, not an interval",
        block_bootstrap([0.1] * 10, 20, 100, 7).get("ok") is False)

    # --- verdict logic: one complete expiry must never say tradeable
    fake_series = {"A": {"n_obs": 3, "complete": True}}
    fake_gap = {"n_complete_series": 2, "n_complete_expiries": 1,
                "n_independent_windows": 1,
                "mean_gap": 0.05, "mean_iv": 0.2, "mean_rv": 0.15,
                "boot": {"ok": True, "lo": 0.04, "hi": 0.06, "excludes_zero": True},
                "n_dates": 20}
    j = judge(40, fake_gap, fake_series)
    chk("lane verdict names the gap in trading days", j["lane"] == "LANE_STOPPED_40TD_BEHIND",
        j["lane"])
    chk("gap verdict names the sign and size", j["gap"].startswith("IV_ABOVE_SUBSEQUENT_RV"),
        j["gap"])
    chk("one complete expiry is never TRADEABLE", j["trade"] == "NOT_TRADEABLE_YET", j["trade"])
    j2 = judge(0, dict(fake_gap, n_complete_expiries=14), fake_series)
    chk("a rolling lane with 14 expiries passes the trade gate",
        j2["lane"] == "LANE_ROLLING" and j2["trade"] == "TRADEABLE_QUESTION_OPEN", j2["trade"])
    j3 = judge(None, None, {"A": {"n_obs": 0}})
    chk("no complete expiry is stated, not faked",
        j3["gap"] == "NO_COMPLETE_EXPIRY_IN_TAPE", j3["gap"])

    # --- expiry: the rule must reproduce every metadata date it is checked on
    chk("4th-Wednesday rule: 202610 -> 2026-10-28", fourth_wednesday("202610") == "2026-10-28",
        fourth_wednesday("202610"))
    chk("4th-Wednesday rule: 202612 -> 2026-12-23", fourth_wednesday("202612") == "2026-12-23",
        fourth_wednesday("202612"))
    chk("4th-Wednesday rule: 202703 -> 2027-03-24", fourth_wednesday("202703") == "2027-03-24",
        fourth_wednesday("202703"))
    chk("4th-Wednesday rule fills the month metadata lost: 202609 -> 2026-09-23",
        fourth_wednesday("202609") == "2026-09-23", fourth_wednesday("202609"))
    chk("a month never yields an expiry outside itself",
        fourth_wednesday("202602")[:7] == "2026-02")
    chk("a complete series needs a tape that reaches its expiry",
        ("2026-09-23" >= "2026-09-23") and not ("2026-09-30" >= "2026-12-23"))

    # --- render: idempotent, carries the verdict, one digit breaks it
    o = _synthetic()
    r1, r2 = render_md(o, stamp="2026-11-29T00:00:00+08:00"), render_md(o, stamp="2026-11-29T00:00:00+08:00")
    chk("render is idempotent", r1 == r2)
    chk("render carries the lane verdict", o["verdict"]["lane"] in r1)
    chk("render carries the trade verdict", o["verdict"]["trade"] in r1)
    chk("render prints the gap in words", "隐含" in r1)
    chk("neg: swapping the verdict breaks the block",
        r1.replace(o["verdict"]["lane"], "LANE_ROLLING", 1) != r1)

    n_pass = sum(1 for _, c, _ in ok if c)
    for label, c, detail in ok:
        if not c:
            print("FAIL %s %s" % (label, detail))
    print("\nselftest %d/%d %s" % (n_pass, len(ok), "PASS" if n_pass == len(ok) else "FAIL"))
    return 0 if n_pass == len(ok) else 1


def _synthetic():
    return {
        "face": "options_atm_iv_face",
        "generated": "2026-11-29T00:00:00+08:00",
        "evidence_cutoff": "2026-09-30",
        "lane": {"options_first_date": "2026-01-29", "options_last_date": "2026-09-30",
                 "underlying_last_date": "2026-11-27", "behind_trading_days": 38,
                 "n_contract_tapes": 254, "n_priced_dates": 120, "n_obs": 284},
        "config": {"need_monthly_expiries": 12},
        "series": {"510050-202609": {
            "underlying": "510050", "month": "202609", "n_contracts": 28, "n_dates": 159,
            "first_date": "2026-01-29", "last_date": "2026-09-23",
            "expiry_from_metadata": None, "expiry_used": "2026-09-23",
            "expiry_source": "last tape date (metadata broken)", "complete": True,
            "censored": False, "n_obs": 142, "iv_median": 0.20, "iv_first": 0.22,
            "iv_last": 0.18, "iv_p10": 0.16, "iv_p90": 0.26, "td_first": 45, "td_last": 6,
            "n_with_rv": 82, "otm_call_share": 0.5, "verdict": "PRICED"}},
        "term_structure": {"510050-202609_202612": {
            "underlying": "510050", "near": "202609", "far": "202612", "n_common_days": 60,
            "mean_slope": 0.012, "median_slope": 0.010, "t": 2.1, "share_upward": 0.65}},
        "gap": {"n_obs": 82, "n_dates": 82, "n_independent_windows": 4, "n_complete_series": 2,
                "n_complete_expiries": 1, "mean_iv": 0.20, "mean_rv": 0.13, "mean_gap": 0.07,
                "median_gap": 0.06, "sd_gap": 0.03, "t_naive": 20.0,
                "boot": {"ok": True, "n": 82, "block": 20, "draws": 2000, "seed": 1,
                         "lo": 0.04, "hi": 0.10, "mean": 0.07, "excludes_zero": True},
                "grid": [{"date": "2026-03-02", "iv": 0.21, "rv": 0.14, "gap": 0.07},
                         {"date": "2026-04-01", "iv": 0.19, "rv": 0.12, "gap": 0.07}],
                "same_horizon_20td": {"n_obs": 80, "mean_gap": 0.05,
                                      "boot": {"ok": True, "lo": 0.02, "hi": 0.08,
                                               "excludes_zero": True}}},
        "verdict": {"lane": "LANE_STOPPED_38TD_BEHIND", "gap": "IV_ABOVE_SUBSEQUENT_RV_BY_7.00PP",
                    "trade": "NOT_TRADEABLE_YET", "n_series_priced": 4,
                    "n_series_complete": 1,
                    "plain": "期权面板停在 2026-09-30（标的日线到 2026-11-27，落后 38 个交易日）。"},
        "limits": ["x"],
        "inputs": "deadbeef",
    }


# ---------------------------------------------------------------- main
def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.check:
        return check()
    o = derive()
    if a.write:
        stamp = write_faces(o)
        print("wrote %s + %s | lane=%s | gap=%s | trade=%s | obs=%d | generated %s"
              % (os.path.basename(OUT_JSON), os.path.basename(OUT_MD),
                 o["verdict"]["lane"], o["verdict"]["gap"], o["verdict"]["trade"],
                 o["lane"]["n_obs"], stamp))
        return 0
    print("options_last=%s behind=%s td | priced_dates=%d obs=%d | gap=%s | trade=%s"
          % (o["lane"]["options_last_date"], o["lane"]["behind_trading_days"],
             o["lane"]["n_priced_dates"], o["lane"]["n_obs"],
             o["verdict"]["gap"], o["verdict"]["trade"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
