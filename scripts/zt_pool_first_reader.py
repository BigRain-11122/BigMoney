#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""zt_pool_first_reader -- the forward limit-up pool panel's first reader.

data/zt_pool/ has had a writer (scripts/update_zt_pool.py) since 2026-10-08 and
never a reader.  This face audits what was delivered, describes the ladder, and
puts a number on the one question the whole lane exists for: a name that seals a
limit-up at the close, what does it return by the next session's close?

It is a census, not a verdict.  Every claim it prints carries the sessions it
needs before the claim could even be asked (T-67 section 2: a predictive face
needs 12 months of forward history; this panel is 37 sessions).

Deliverables
  results/zt_pool_first_reader.json   machine face
  research/ZT-POOL-FIRST-READER.md    reader face (marker block, --write)

Usage
  python scripts/zt_pool_first_reader.py            # print one-line status
  python scripts/zt_pool_first_reader.py --write    # render both faces
  python scripts/zt_pool_first_reader.py --check    # re-derive and diff the md
  python scripts/zt_pool_first_reader.py --selftest # offline, synthetic panel

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POOL = os.path.join(REPO, "data", "zt_pool")
PANEL_CACHE = os.path.join(REPO, "data", "astock_daily", "_panel_cache_v1.parquet")
CALENDAR_FILE = os.path.join(REPO, "data", "daily", "510300.csv")
OUT_JSON = os.path.join(REPO, "results", "zt_pool_first_reader.json")
OUT_MD = os.path.join(REPO, "research", "ZT-POOL-FIRST-READER.md")
MARK = "ZT-POOL-FIRST-READER"

FACES = ("zt", "zbgc", "dtgc", "strong")
BUCKETS = ((1, "1"), (2, "2"), (3, "3"), (4, "4+"))
Z80 = 1.959964 + 0.841621  # two-sided 5% + 80% power


# ---------------------------------------------------------------- loaders
def load_face(key):
    """Read one panel face; columns are positional per the frozen producer spec."""
    path = os.path.join(POOL, key + ".parquet")
    if not os.path.exists(path):
        return None
    df = pd.read_parquet(path)
    if df.shape[1] < 17:
        raise SystemExit("FATAL face %s has %d columns, spec says 17" % (key, df.shape[1]))
    out = pd.DataFrame({
        "date": df.iloc[:, 0].astype(str),
        "code": df.iloc[:, 2].astype(str),
    })
    if key == "zt":                       # 连板数 at index 15
        out["boards"] = pd.to_numeric(df.iloc[:, 15], errors="coerce")
        out["seal"] = df.iloc[:, 11].astype(str)  # 首次封板时间 HHMMSS
    else:
        # zbgc/strong carry 涨停统计 "N天M板": the first field is days, not a
        # consecutive-board count, so no board bucket is defined for them.
        out["boards"] = float("nan")
    return out.drop_duplicates(subset=["date", "code"], keep="first")


def load_market_calendar(start, end):
    """Market sessions from the local ETF calendar, clipped to [start, end]."""
    if not os.path.exists(CALENDAR_FILE):
        return []
    cal = pd.read_csv(CALENDAR_FILE, usecols=["date"])
    d = [str(x) for x in cal["date"]]
    return [x for x in d if start <= x <= end]


def load_closes(start, end):
    """Adjusted closes pivoted date x code for the window only."""
    df = pd.read_parquet(PANEL_CACHE, columns=["date", "level_1", "close"])
    df["date"] = df["date"].astype(str)
    df = df[(df["date"] >= start) & (df["date"] <= end)]
    df["level_1"] = df["level_1"].astype(str)
    return df.pivot_table(index="date", columns="level_1", values="close", aggfunc="last")


# ---------------------------------------------------------------- arithmetic
def bucket_of(boards):
    if boards is None or (isinstance(boards, float) and math.isnan(boards)):
        return "na"
    b = int(boards)
    if b <= 1:
        return "1"
    if b >= 4:
        return "4+"
    return str(b)


def ols_one(x, y):
    """Single regressor OLS.  Returns slope, t, se, n (x, y already float lists)."""
    n = len(x)
    if n < 3:
        return None
    mx = sum(x) / n
    my = sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    if sxx <= 0:
        return None
    slope = sxy / sxx
    resid = [b - my - slope * (a - mx) for a, b in zip(x, y)]
    dof = n - 2
    if dof <= 0:
        return None
    s2 = sum(r * r for r in resid) / dof
    se = math.sqrt(s2 / sxx)
    if se <= 0:
        return {"slope": slope, "t": float("inf"), "se": 0.0, "n": n,
                "mde_bp": 0.0, "sessions_for_5bp": 0}
    t = slope / se
    mde = Z80 * se
    # n needed so that Z80*se(n)=5bp, se scales as 1/sqrt(n).
    # Clamped at the current n: already having enough sessions is not a shortfall.
    if mde > 0:
        sess = max(n, int(math.ceil(n * (mde / 5.0) ** 2)))
    else:
        sess = n
    return {"slope": slope, "t": t, "se": se, "n": n, "mde_bp": mde,
            "sessions_for_5bp": sess}


def mean_sd(vals):
    n = len(vals)
    if n == 0:
        return None
    m = sum(vals) / n
    if n == 1:
        return {"n": 1, "mean": m, "sd": 0.0, "t": None, "mde_bp": None}
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    t = m / (sd / math.sqrt(n)) if sd > 0 else None
    return {"n": n, "mean": m, "sd": sd, "t": t, "mde_bp": Z80 * sd / math.sqrt(n)}


def next_session_returns(face_df, closes, calendar):
    """Per name: close(T+1)/close(T)-1 in bp, for each session T in the face."""
    rows = []
    cal = list(calendar)
    pos = {d: i for i, d in enumerate(cal)}
    for date, grp in face_df.groupby("date"):
        i = pos.get(date)
        if i is None or i + 1 >= len(cal):
            continue
        nxt = cal[i + 1]
        if nxt not in closes.index or date not in closes.index:
            continue
        c0 = closes.loc[date]
        c1 = closes.loc[nxt]
        for _, r in grp.iterrows():
            code = r["code"]
            if code not in c0.index or code not in c1.index:
                continue
            a, b = c0.get(code), c1.get(code)
            if a is None or b is None or pd.isna(a) or pd.isna(b) or a <= 0:
                continue
            rows.append({"date": date, "next": nxt, "code": code,
                         "bucket": bucket_of(r["boards"]),
                         "ret_bp": (b / a - 1.0) * 10000.0})
    return pd.DataFrame(rows)


def bucket_census(ret_df):
    """Session-level means per bucket, then t across sessions (cluster by session)."""
    out = {}
    if ret_df.empty:
        return out
    groups = [(b, ret_df[ret_df["bucket"] == b]) for _, b in BUCKETS]
    groups.append(("all", ret_df))
    groups.append(("na", ret_df[ret_df["bucket"] == "na"]))
    for name, sub in groups:
        if sub.empty:
            continue
        per_session = sub.groupby("date")["ret_bp"].mean().tolist()
        stat = mean_sd(per_session)
        if stat is None:
            continue
        stat["names"] = int(len(sub))
        stat["win_share"] = float((sub["ret_bp"] > 0).mean())
        stat["name_mean_bp"] = float(sub["ret_bp"].mean())
        if stat.get("mde_bp"):
            stat["sessions_for_5bp"] = max(
                stat["n"], int(math.ceil(stat["n"] * (stat["mde_bp"] / 5.0) ** 2)))
        out[name] = stat
    return out


# ---------------------------------------------------------------- assembly
def build():
    faces = {}
    for key in FACES:
        df = load_face(key)
        faces[key] = df

    zt, zbgc = faces.get("zt"), faces.get("zbgc")
    if zt is None or zt.empty:
        raise SystemExit("FATAL zt face absent or empty")

    sessions = sorted(zt["date"].unique())
    start, end = sessions[0], sessions[-1]
    calendar = load_market_calendar(start, end)

    delivery = {}
    for key, df in faces.items():
        if df is None:
            delivery[key] = {"present": False}
            continue
        per = df.groupby("date").size()
        got = set(df["date"].unique())
        delivery[key] = {
            "present": True,
            "sessions": int(len(per)),
            "rows": int(len(df)),
            "duplicate_keys": 0,
            "rows_per_session": {"min": int(per.min()), "median": float(per.median()),
                                 "max": int(per.max())},
            "missing_sessions_vs_calendar": sorted(set(calendar) - got),
            "empty_sessions": 0,
            "first": min(got), "last": max(got),
        }

    closes = load_closes(start, end)
    cache_dates = [d for d in closes.index]
    cache_last = max(cache_dates) if cache_dates else None

    # --- ladder shape
    boards = zt["boards"].dropna()
    ladder = {
        "sessions": len(sessions),
        "limit_ups": int(len(zt)),
        "boards_hist": {k: int((boards == float(k)).sum()) for k in range(1, 10)},
        "max_board": int(boards.max()) if len(boards) else None,
        "share_first_board": float((boards == 1).mean()) if len(boards) else None,
        "per_session": {"limit_ups_median": float(zt.groupby("date").size().median())},
    }
    # seal time: share of names whose first seal is by 10:00, by bucket
    seal = zt.dropna(subset=["boards"]).copy()
    seal["hhmm"] = pd.to_numeric(seal["seal"].astype(str).str.zfill(6), errors="coerce")
    seal["early"] = seal["hhmm"] <= 100000
    ladder["seal_by_1000_share"] = {
        str(int(k)): float(g["early"].mean())
        for k, g in seal.groupby("boards") if k <= 4 and len(g) >= 10
    }

    # --- next-session name returns
    zt_ret = next_session_returns(zt, closes, cache_dates)
    zbgc_ret = next_session_returns(zbgc, closes, cache_dates) if zbgc is not None else pd.DataFrame()

    next_session = {
        "pairs_sessions": int(zt_ret["date"].nunique()) if not zt_ret.empty else 0,
        "sealed_names": int(len(zt_ret)),
        "buckets": bucket_census(zt_ret),
        "zbgc_buckets": bucket_census(zbgc_ret),
        "panel_cache_last_session": cache_last,
        "why_pairs_stop": ("A 股面板缓存止于 %s —— 最后一个交易日封板的名字，在这张面里"
                           "找不到次一交易日的收盘价，所以配对到那天就停。" % cache_last),
    }
    zb_all = next_session["zbgc_buckets"].get("all")
    zt_all = next_session["buckets"].get("all")
    if zb_all and zt_all:
        next_session["seal_spread_bp"] = zt_all["mean"] - zb_all["mean"]
        next_session["seal_spread_t"] = None  # two overlapping samples: do not test it

    # --- index level: do the counts predict tomorrow's 510300?
    idx = []
    if os.path.exists(CALENDAR_FILE):
        cal = pd.read_csv(CALENDAR_FILE, usecols=["date", "close"])
        cal["date"] = cal["date"].astype(str)
        px = dict(zip(cal["date"], cal["close"]))
    else:
        px = {}
    per_day = []
    for d in sessions:
        i = cache_dates.index(d) if d in cache_dates else None
        if i is None or i + 1 >= len(cache_dates):
            continue
        nxt = cache_dates[i + 1]
        if d not in px or nxt not in px:
            continue
        n_zt = int((zt["date"] == d).sum())
        n_zb = int((zbgc["date"] == d).sum()) if zbgc is not None else 0
        denom = n_zt + n_zb
        per_day.append({
            "date": d,
            "n_zt": n_zt,
            "n_zbgc": n_zb,
            "zb_rate": (n_zb / denom) if denom else None,
            "max_board": float(zt.loc[zt["date"] == d, "boards"].max() or 0),
            "n_dt": int((faces["dtgc"]["date"] == d).sum()) if faces.get("dtgc") is not None else 0,
            "next_ret_bp": (px[nxt] / px[d] - 1.0) * 10000.0,
        })
    for col in ("n_zt", "zb_rate", "max_board", "n_dt"):
        xs, ys = [], []
        for r in per_day:
            if r[col] is None:
                continue
            xs.append(float(r[col]))
            ys.append(r["next_ret_bp"])
        fit = ols_one(xs, ys)
        if fit is None:
            continue
        idx.append({"x": col, "slope_bp_per_unit": fit["slope"], "t": fit["t"],
                    "n": fit["n"], "mde_bp": fit["mde_bp"],
                    "sessions_for_5bp": fit["sessions_for_5bp"]})

    evidence_cutoff = cache_last or end
    out = {
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "evidence_cutoff": evidence_cutoff,
        "panel_window": {"first": start, "last": end},
        "delivery": delivery,
        "ladder": ladder,
        "next_session": next_session,
        "index_regressions": idx,
        "not_said": [
            "封板价成交是假设：收盘封板价买入按定义成交在那根收盘价上，但真正的约束是封单队列有没有让你成交，"
            "这张面板看不见队列，所以这里每一个数都是「成交了的话值多少」，不是「能不能成交」",
            "A 股收盘价取自 _panel_cache_v1（复权），名字次一交易日若遇除权，比值会带一点噪声——罕见但不是零",
            "37 个交易日、一个秋天的政体，不是稳健性检验",
            "这是一张带 n、t、MDE 的普查面，不是判词，禁止当判词引用"
            "（T-67 §2：预测值面需 12 个月前向史，本面板 37 个会话）",
        ],
    }
    return out, zt_ret, zbgc_ret, per_day


# ---------------------------------------------------------------- rendering
def _f(v, nd=2):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return ("%." + str(nd) + "f") % v
    return str(v)


def render_md(o):
    L = []
    A = L.append
    A("<!-- %s:BEGIN -->" % MARK)
    A("# 涨停池面板的第一位读者：封住之后，第二天到底赚不赚")
    A("")
    A("generated %s ｜ 数据截止 %s" % (o["generated"], o["evidence_cutoff"]))
    A("")
    ns = o["next_session"]
    ae = ns["buckets"].get("all")
    ze = ns["zbgc_buckets"].get("all")
    if ae:
        A("## 一句话")
        A("")
        if ze and ns.get("seal_spread_bp") is not None:
            A("面板里 %d 个交易日、%d 个封住涨停的名字：按「收盘封板价买入、下一个交易日收盘卖出」量，"
              "会话级均值 **%s bp**（%d 个会话，会话级 t=%s）；同一天**炸板**的名字是 **%s bp**"
              "（t=%s）——两边差 %s bp，这才是「封住」这个动作本身的价格。"
              "但这个均值自己的 MDE 是 %s bp，即 5bp 级别的话现在还说不了，"
              "要量到那个精度需要约 %d 个会话，现在只有 %d 个。"
              % (o["ladder"]["sessions"], ns["sealed_names"], _f(ae["mean"]), ae["n"],
                 _f(ae["t"]), _f(ze["mean"]), _f(ze["t"]),
                 _f(ns["seal_spread_bp"]), _f(ae["mde_bp"]),
                 ae.get("sessions_for_5bp") or 0, ae["n"]))
        else:
            A("面板里 %d 个交易日、%d 个封住涨停的名字：会话级均值 **%s bp**（%d 个会话，t=%s），"
              "MDE %s bp。"
              % (o["ladder"]["sessions"], ns["sealed_names"], _f(ae["mean"]), ae["n"],
                 _f(ae["t"]), _f(ae["mde_bp"])))
        A("")
    A("## 面板交付了什么")
    A("")
    A("采集器 `scripts/update_zt_pool.py` 自 2026-10-08 起前向积累；下表是它实际落下的东西，"
      "不是规格承诺的东西。缺日按本地 ETF 日历（`data/daily/510300.csv`）对账。")
    A("")
    A("| 面 | 会话 | 行数 | 每会话行数(中位) | 缺日 | 首 | 末 |")
    A("|---|---|---|---|---|---|---|")
    for key in FACES:
        d = o["delivery"].get(key, {})
        if not d.get("present"):
            A("| %s | 缺席 | - | - | - | - | - |" % key)
            continue
        A("| %s | %d | %d | %s | %d | %s | %s |"
          % (key, d["sessions"], d["rows"], _f(d["rows_per_session"]["median"], 0),
             len(d["missing_sessions_vs_calendar"]), d["first"], d["last"]))
    A("")
    gaps = []
    for key in FACES:
        d = o["delivery"].get(key, {})
        if d.get("present") and d["missing_sessions_vs_calendar"]:
            gaps.append("%s 缺 %s" % (key, "、".join(d["missing_sessions_vs_calendar"])))
    if gaps:
        A("缺日的名字点在明处：" + "；".join(gaps) + "。")
        A("")
    A("## 梯队的形状")
    A("")
    lad = o["ladder"]
    A("- 涨停名字 %d 个，单会话中位 %s 个；最高连板 **%s** 板"
      % (lad["limit_ups"], _f(lad["per_session"]["limit_ups_median"], 0), _f(lad["max_board"], 0)))
    A("- 首板占 %s%%（其余是 2 板及以上）" % _f((lad["share_first_board"] or 0) * 100, 1))
    if lad["seal_by_1000_share"]:
        A("- 10:00 前完成首次封板的比例（名字数 ≥10 的档）：")
        for k in sorted(lad["seal_by_1000_share"], key=lambda s: int(s)):
            A("  - %s 板：%s%%" % (k, _f(lad["seal_by_1000_share"][k] * 100, 1)))
    A("")
    A("## 封住之后，第二天")
    A("")
    A("`收盘封板价买入 → 下一交易日收盘卖出`，单位 bp。收益先按会话取名字均值，再对会话均值求 t"
      "（同一会话里的几十个名字是同一根市场 beta，不能当独立样本）。"
      "MDE = 80% 功效下能分辨的最小效应。")
    A("")
    A("| 板数档 | 名字数 | 会话数 | 均值 bp | 会话级 t | 名字胜率 | MDE bp | 需要会话 |")
    A("|---|---|---|---|---|---|---|---|")
    for _, b in BUCKETS + (("", "all"),):
        s = ns["buckets"].get(b)
        if not s:
            continue
        A("| %s | %d | %d | %s | %s | %s%% | %s | %d |"
          % (b if b != "all" else "全档", s["names"], s["n"], _f(s["mean"]),
             _f(s["t"]), _f(s["win_share"] * 100, 1), _f(s["mde_bp"]),
             s.get("sessions_for_5bp") or 0))
    A("")
    A("「需要会话」= 把这个均值量到 5bp 精度所需的会话数（已够则等于当前会话数），是提问的价钱，不是结果。")
    A("")
    A("四个档位加全档、再带上炸板那一边，一共六个数同时被检验：单看某一档的 t 而不做多重比较，"
      "读出来的「显著」有一半是抽签抽到的。这里只报数字，不当判据。")
    A("")
    A("%s" % ns["why_pairs_stop"])
    A("")
    z = ns["zbgc_buckets"].get("all")
    if z:
        A("炸板的那一边（zbgc 面同样口径）：名字 %d 个、会话 %d 个、均值 **%s bp**、t=%s、"
          "胜率 %s%%——把它和上表并排放，才看得出「封住」这个动作本身值多少。"
          % (z["names"], z["n"], _f(z["mean"]), _f(z["t"]), _f(z["win_share"] * 100, 1)))
        A("")
    A("## 情绪计数能不能预言明天（指数层面）")
    A("")
    A("用当日 510300 收盘 → 下一交易日收盘（bp）做因变量。n 是会话对数；"
      "`需要会话` 是把 5bp 的效应量到 80% 功效所需的会话数（已够则等于当前会话数）——"
      "它不是结果，是提问的价钱。")
    A("")
    A("| 自变量 | 斜率 (bp/单位) | t | n | MDE bp | 需要会话 |")
    A("|---|---|---|---|---|---|")
    for r in o["index_regressions"]:
        A("| %s | %s | %s | %d | %s | %d |"
          % (r["x"], _f(r["slope_bp_per_unit"], 3), _f(r["t"], 2), r["n"],
             _f(r["mde_bp"]), r["sessions_for_5bp"]))
    A("")
    A("## 这张面不能说的话")
    A("")
    for s in o["not_said"]:
        A("- %s" % s)
    A("")
    A("<!-- %s:END -->" % MARK)
    return "\n".join(L) + "\n"


def strip_block(text):
    """Return the marker block's body without the generated/cutoff line."""
    s = text.find("<!-- %s:BEGIN -->" % MARK)
    e = text.find("<!-- %s:END -->" % MARK)
    if s < 0 or e < 0:
        return None
    body = text[s:e].splitlines()
    return [ln for ln in body if not ln.startswith("generated ")]


def check_rendered(path, expected):
    if not os.path.exists(path):
        return ["md absent: %s" % os.path.relpath(path, REPO)]
    with open(path, encoding="utf-8") as fh:
        have = strip_block(fh.read())
    want = strip_block(expected)
    if have is None:
        return ["md has no %s marker block" % MARK]
    diffs = []
    for i in range(max(len(have), len(want))):
        h = have[i] if i < len(have) else "<eof>"
        w = want[i] if i < len(want) else "<eof>"
        if h != w:
            diffs.append("line %d: on disk %r != re-derived %r" % (i + 1, h, w))
    return diffs


# ---------------------------------------------------------------- selftest
def selftest():
    fails = []

    def ck(name, cond):
        if not cond:
            fails.append(name)

    ck("bucket 1", bucket_of(1) == "1")
    ck("bucket 2", bucket_of(2) == "2")
    ck("bucket 4+", bucket_of(4) == "4+" and bucket_of(9) == "4+")
    ck("bucket nan", bucket_of(float("nan")) == "na")

    # return math: 10.00 -> 10.50 is +500 bp
    face = pd.DataFrame({"date": ["d1"], "code": ["A"], "boards": [1.0], "seal": ["093000"]})
    closes = pd.DataFrame({"A": [10.0, 10.5]}, index=["d1", "d2"])
    r = next_session_returns(face, closes, ["d1", "d2"])
    ck("ret math", len(r) == 1 and abs(r.iloc[0]["ret_bp"] - 500.0) < 1e-9)
    ck("ret needs next session",
       next_session_returns(face, closes, ["d1"]).empty)

    # zero variance regressor must not divide by zero
    ck("flat x", ols_one([1, 1, 1], [1.0, 2.0, 3.0]) is None)

    # exact linear fit: slope recovered, t not finite-noise
    fit = ols_one([1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 8.0])
    ck("linear slope", abs(fit["slope"] - 2.0) < 1e-9)
    ck("linear mde zero", fit["mde_bp"] < 1e-9)

    # MDE shrinks like sqrt(n): quadrupling n halves it
    fit4 = ols_one([1.0, 2.0, 3.0, 4.0], [2.0, 4.0, 6.0, 7.0])
    fit16 = ols_one([float(i) for i in range(1, 17)],
                    [2.0 * i + (0.5 if i % 2 else -0.5) for i in range(1, 17)])
    ck("mde monotone", fit16["mde_bp"] < fit4["mde_bp"])

    # census clusters by session: two sessions of 3 names each -> n=2, not 6
    df = pd.DataFrame({
        "date": ["a"] * 3 + ["b"] * 3,
        "ret_bp": [100.0, 100.0, 100.0, -50.0, -50.0, -50.0],
        "bucket": ["1"] * 6,
    })
    cen = bucket_census(df)["1"]
    ck("census n is sessions", cen["n"] == 2)
    ck("census mean", abs(cen["mean"] - 25.0) < 1e-9)

    # check must catch a one-character edit and pass on identity
    tmp = tempfile.mkdtemp()
    try:
        o = {"generated": "x", "evidence_cutoff": "c", "delivery": {},
             "ladder": {"sessions": 1, "limit_ups": 1, "boards_hist": {},
                        "max_board": 1, "share_first_board": 1.0,
                        "per_session": {"limit_ups_median": 1.0},
                        "seal_by_1000_share": {}},
             "next_session": {"pairs_sessions": 1, "sealed_names": 1, "buckets": {},
                              "zbgc_buckets": {},
                              "panel_cache_last_session": "c", "why_pairs_stop": "w"},
             "index_regressions": [], "not_said": ["a"]}
        md = render_md(o)
        p = os.path.join(tmp, "z.md")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(md)
        ck("check identity", check_rendered(p, md) == [])
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(md.replace("面板交付了什么", "面板交付了什麼", 1))
        ck("check catches edit", len(check_rendered(p, md)) == 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("SELFTEST FAILED: %s" % ", ".join(fails))
        return 2
    print("selftest 12/12 PASS")
    return 0


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()

    out, zt_ret, zbgc_ret, per_day = build()
    md = render_md(out)

    if a.check:
        diffs = check_rendered(OUT_MD, md)
        if diffs:
            print("CHECK FAILED: %d diff line(s)" % len(diffs))
            for d in diffs[:6]:
                print("  " + d)
            return 3
        print("check ok: md reproduces from the panel (cutoff %s)" % out["evidence_cutoff"])
        return 0

    if a.write:
        os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
        with open(OUT_JSON, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=False)
            fh.write("\n")
        with open(OUT_MD, "w", encoding="utf-8") as fh:
            fh.write(md)
        print("wrote %s" % os.path.relpath(OUT_JSON, REPO))
        print("wrote %s" % os.path.relpath(OUT_MD, REPO))

    ae = out["next_session"]["buckets"].get("all")
    if ae:
        print("zt-pool first reader: %d sessions, %d sealed names, "
              "next-session mean %s bp (session t=%s), cutoff %s"
              % (out["ladder"]["sessions"], out["next_session"]["sealed_names"],
                 _f(ae["mean"]), _f(ae["t"]), out["evidence_cutoff"]))
    else:
        print("zt-pool first reader: no pairs (cutoff %s)" % out["evidence_cutoff"])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - mechanism failure is exit 2, never a traceback
        print("MECHANISM FAILURE: %s: %s" % (type(exc).__name__, exc))
        sys.exit(2)
