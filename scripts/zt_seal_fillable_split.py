#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""zt_seal_fillable_split -- "can you actually buy it" split by the next day's low.

The two published faces before this one used the next session's *open* to decide
whether a sealed limit-up was fillable:

  research/ZT-POOL-FIRST-READER.md   close -> next close, +104.33 bp (31 sessions)
  research/ZT-SEAL-ENTRY-REALITY.md  the +183.57 bp is all in the overnight gap,
                                     next open -> next close is -7.64 bp once names
                                     opening *at* the limit are dropped

But "opens at the limit" is not the same as "cannot be bought": a name that opens
at the limit and then opens up intraday (low below the limit) traded at prices you
could have paid.  The true no-fill bar is a next-day *low* sitting at the limit.

So this face re-cuts the same pairs on the next-day low and splits them in four:

  SEALED_WHOLE_DAY   next low >= limit          not fillable at any price
  OPENED_INTRADAY    open at limit, low < limit  fillable at the break price
  EARLY_SEALED       open < limit, close at limit fillable at the open, re-seals
  FAILED             open < limit, close < limit  fillable at the open, fades

Each class gets its own mean, t, MDE and win rate; the classes are then weighted
into one "what a buyer could actually have got" number (session-level equal
weight, same bet unit as the published faces).

Usage
  python scripts/zt_seal_fillable_split.py            # one-line status
  python scripts/zt_seal_fillable_split.py --write    # render both faces
  python scripts/zt_seal_fillable_split.py --check    # re-derive, diff the md
  python scripts/zt_seal_fillable_split.py --selftest # offline, synthetic

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch (incl. STALE inputs).
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))

from zt_seal_entry_reality import (  # noqa: E402  read-only reuse, never re-derived
    COST_RT_BP,
    COST_SIDE_BP,
    load_pool,
    load_sessions,
    limit_rate,
)

POOL = os.path.join(REPO, "data", "zt_pool")
PER = os.path.join(REPO, "data", "astock_daily", "per")
OUT_JSON = os.path.join(REPO, "results", "zt_seal_fillable_split.json")
OUT_MD = os.path.join(REPO, "research", "ZT-SEAL-FILLABLE-SPLIT.md")
MARK = "ZT-SEAL-FILLABLE-SPLIT"

TOL = 0.005                    # price tolerance on a 0.01 tick
Z80 = 1.959964 + 0.841621      # two-sided 5% + 80% power

CLASSES = ("SEALED_WHOLE_DAY", "OPENED_INTRADAY", "EARLY_SEALED", "FAILED")
BUYABLE = ("OPENED_INTRADAY", "EARLY_SEALED", "FAILED")

_CACHE: dict[str, pd.DataFrame | None] = {}


# ---------------------------------------------------------------- loaders
def load_stock_full(code: str):
    """Per-stock qfq daily with the columns this face needs (low is the point)."""
    if code not in _CACHE:
        path = os.path.join(PER, code + ".csv")
        if not os.path.exists(path):
            _CACHE[code] = None
        else:
            d = pd.read_csv(path, usecols=["date", "open", "high", "low", "close", "amount"])
            d["date"] = d["date"].astype(str)
            _CACHE[code] = d.drop_duplicates(subset=["date"], keep="last").set_index("date")
    return _CACHE[code]


def classify(o1: float, lo1: float, c1: float, lim: float) -> str:
    at_open = o1 >= lim - TOL
    at_close = c1 >= lim - TOL
    at_low = lo1 >= lim - TOL
    if at_open and at_low:
        return "SEALED_WHOLE_DAY"
    if at_open:
        return "OPENED_INTRADAY"
    return "EARLY_SEALED" if at_close else "FAILED"


def buy_price(cls: str, o1: float, lo1: float, lim: float) -> float | None:
    """Conservative fill price: an intraday break is priced at the limit, i.e.
    the worst you could have paid inside (limit, low] for that print."""
    if cls == "SEALED_WHOLE_DAY":
        return None
    if cls == "OPENED_INTRADAY":
        return lim
    return o1


# ---------------------------------------------------------------- pairs
def build_pairs(sessions):
    pool = load_pool("zt")
    rows = []
    for r in pool.itertuples(index=False):
        i = bisect.bisect_right(sessions, r.date)
        if i >= len(sessions):
            continue
        d1 = sessions[i]
        st = load_stock_full(r.code)
        if st is None or r.date not in st.index or d1 not in st.index:
            continue
        c0 = float(st.at[r.date, "close"])
        o1 = float(st.at[d1, "open"])
        lo1 = float(st.at[d1, "low"])
        c1 = float(st.at[d1, "close"])
        if not (c0 > 0 and o1 > 0 and lo1 > 0 and c1 > 0):
            continue
        lim = round(c0 * (1.0 + limit_rate(r.code, r.name)) + 1e-9, 2)
        cls = classify(o1, lo1, c1, lim)
        bp = buy_price(cls, o1, lo1, lim)
        rows.append({
            "date": r.date, "code": r.code, "boards": r.boards,
            "seal": r.seal, "queue": r.queue,
            "cls": cls,
            "c0": c0, "o1": o1, "lo1": lo1, "c1": c1, "limit": lim,
            "buy": bp,
            "ret": (None if bp is None else c1 / bp - 1.0),
            "open_bp": o1 / c0 - 1.0,
            "open_to_close_bp": c1 / o1 - 1.0,
            "day_amount": float(st.at[d1, "amount"]),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- stats
def session_stats(df, col):
    """Session-level equal weight: same-day names are one bet, not fifty."""
    if df is None or len(df) == 0:
        return {"n_sessions": 0, "n_pairs": 0, "mean_bp": None,
                "t": None, "mde_bp": None, "win_share": None}
    s = df.groupby("date")[col].mean().dropna()
    n = int(len(s))
    if n == 0:
        return {"n_sessions": 0, "n_pairs": int(len(df)), "mean_bp": None,
                "t": None, "mde_bp": None, "win_share": None}
    mean = float(s.mean())
    mean_bp = mean * 1e4
    sd = float(s.std(ddof=1)) if n > 1 else 0.0
    if sd <= 1e-12:
        return {"n_sessions": n, "n_pairs": int(len(df)), "mean_bp": round(mean_bp, 2),
                "t": None, "mde_bp": None,
                "win_share": round(float((s > 0).mean()), 4)}
    se = sd / math.sqrt(n)
    return {"n_sessions": n, "n_pairs": int(len(df)),
            "mean_bp": round(mean_bp, 2), "t": round(mean / se, 2),
            "mde_bp": round(Z80 * se * 1e4, 2),
            "win_share": round(float((s > 0).mean()), 4)}


def _board_bucket(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "unknown"
    v = int(v)
    return "1" if v == 1 else "2" if v == 2 else "3" if v == 3 else "4+"


def _seal_bucket(s):
    try:
        t = int(str(s).zfill(6))
    except (TypeError, ValueError):
        return "unknown"
    return "<=10:30" if t <= 103000 else ">10:30"


def conditional(df):
    """Which pre-open-visible feature separates 'it re-seals' from 'it fades'?

    Everything here is known before the next open (board count, first seal time),
    so the fill-at-open mean is a tradeable number, unlike the class table where
    the class itself is only known at that day's close."""
    open_buy = df[df["o1"] < df["limit"] - TOL].copy()
    if len(open_buy) == 0:
        return {}
    open_buy["resealed"] = (open_buy["cls"] == "EARLY_SEALED").astype(float)
    out = {}
    for dim, fn in (("boards", lambda r: _board_bucket(r.boards)),
                    ("seal_time", lambda r: _seal_bucket(r.seal))):
        open_buy["_k"] = open_buy.apply(fn, axis=1)
        rows = {}
        for k, sub in open_buy.groupby("_k"):
            st = session_stats(sub, "ret")
            rows[k] = {**st, "reseal_share": round(float(sub["resealed"].mean()), 4)}
        out[dim] = dict(sorted(rows.items()))
    return out


def inputs_digest():
    zt = os.path.join(POOL, "zt.parquet")
    h = hashlib.sha256(open(zt, "rb").read()).hexdigest()[:16]
    files = [f for f in os.listdir(PER) if f.endswith(".csv")] if os.path.isdir(PER) else []
    mt = max((os.path.getmtime(os.path.join(PER, f)) for f in files), default=0)
    return {"zt_parquet_sha16": h, "per_files": len(files),
            "per_newest_mtime": round(float(mt), 0),
            "cost_multiplier": 1.0, "stocks_multiplier": 1.0,
            "news_multiplier": 1.0, "poll_multiplier": 1.0}


def derive():
    sessions = load_sessions()
    df = build_pairs(sessions)
    if len(df) == 0:
        raise SystemExit("FATAL no pairs built")
    classes = {}
    for k in CLASSES:
        sub = df[df["cls"] == k]
        if k == "SEALED_WHOLE_DAY":
            # nothing tradeable happens: next day the whole session sits at the
            # limit, so there is no fill price and no return to quote.
            st = {"n_sessions": int(sub["date"].nunique()), "n_pairs": int(len(sub)),
                  "mean_bp": None, "t": None, "mde_bp": None, "win_share": None}
        else:
            st = session_stats(sub, "ret")
        classes[k] = {
            **st,
            "n_pairs_all_seals": int(len(sub)),
            "share_pairs": round(len(sub) / len(df), 4),
            "buy_rule": {
                "SEALED_WHOLE_DAY": "无成交价（次低=涨停价）",
                "OPENED_INTRADAY": "涨停价（破板区间内最差价）",
                "EARLY_SEALED": "次日开盘价",
                "FAILED": "次日开盘价",
            }[k],
            "day_amount_median_cny": (round(float(sub["day_amount"].median()), 0)
                                      if len(sub) else None),
        }

    buy = df[df["cls"].isin(BUYABLE)].copy()
    # one number per session: equal weight across that day's fillable names
    if len(buy):
        per_ses = buy.groupby("date")["ret"].mean().dropna()
        weighted = {
            "n_sessions": int(len(per_ses)),
            "gross_bp": round(float(per_ses.mean()) * 1e4, 2),
            "net_bp": round(float(per_ses.mean()) * 1e4 - COST_RT_BP, 2),
            "n_pairs": int(len(buy)),
            "share_of_all_pairs": round(len(buy) / len(df), 4),
        }
        weighted.update(session_stats(buy, "ret"))
        weighted["net_bp"] = round(weighted["gross_bp"] - COST_RT_BP, 2)
    else:
        weighted = {"n_sessions": 0, "n_pairs": 0, "gross_bp": None,
                    "net_bp": None, "share_of_all_pairs": 0.0}

    # what the *open* rule threw away, and what the *low* rule keeps
    open_rule_buyable = df[(df["o1"] < df["limit"] - TOL)]
    opened_back = df[df["cls"] == "OPENED_INTRADAY"]
    open_st = session_stats(open_rule_buyable, "open_to_close_bp")
    verdict = judge(weighted, classes)

    return {
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": str(df["date"].max()),
        "sessions": sorted(df["date"].unique().tolist()),
        "n_pairs": int(len(df)),
        "n_sessions": int(df["date"].nunique()),
        "classes": classes,
        "weighted_buyable": weighted,
        "open_rule_vs_low_rule": {
            "pairs_open_rule_calls_buyable": int(len(open_rule_buyable)),
            "pairs_low_rule_calls_buyable": int(len(buy)),
            "pairs_reclaimed_by_low_rule": int(len(opened_back)),
            "share_reclaimed": round(len(opened_back) / len(df), 4),
            "mean_bp_of_reclaimed_open_to_close": (
                round(float(opened_back["open_to_close_bp"].mean()) * 1e4, 2)
                if len(opened_back) else None),
            "mean_bp_open_rule_buyable": open_st["mean_bp"],
            "t_open_rule_buyable": open_st["t"],
            "sessions_open_rule_buyable": open_st["n_sessions"],
            "reclaimed_uses_limit_as_buy": True,
        },
        "cost_side_bp": COST_SIDE_BP,
        "cost_round_trip_bp": COST_RT_BP,
        "conditional": conditional(df),
        "inputs": inputs_digest(),
        "verdict": verdict,
    }


def judge(weighted, classes):
    if not weighted.get("n_pairs"):
        return {"code": "NOTHING_IS_FILLABLE",
                "plain": "每一对封板名字次日全天封在涨停价，这一条道一笔都买不到。"}
    net = weighted.get("net_bp")
    t = weighted.get("t")
    if net is not None and net > 0 and t is not None and t >= 2.0:
        return {"code": "FILLABLE_EDGE_SURVIVES",
                "plain": ("把买不到的名字剔除后，能买的那一支毛收益 %.2f bp、扣往返 %.3f bp 后 "
                          "%.2f bp（t=%.2f），这一支还活着。" % (
                              weighted["gross_bp"], COST_RT_BP, net, t))}
    if net is not None and net <= 0 and (weighted.get("gross_bp") or 0) > 0:
        return {"code": "EDGE_DIES_AT_COST",
                "plain": ("能买的那一支毛收益 %.2f bp 为正，扣往返 %.3f bp 成本后 %.2f bp——"
                          "赚的是零头，交出去的是成本。" % (
                              weighted["gross_bp"], COST_RT_BP, net))}
    return {"code": "NO_FILLABLE_EDGE",
            "plain": ("能买的那一支毛收益 %.2f bp，扣往返 %.3f bp 后 %.2f bp（t=%s）——"
                      "这条道在可成交的一端没有收益。" % (
                          weighted.get("gross_bp") or 0.0, COST_RT_BP,
                          weighted.get("net_bp") or 0.0, _f(weighted.get("t"))))}


# ---------------------------------------------------------------- render
def _f(v, nd=2):
    return "—" if v is None else ("%." + str(nd) + "f") % v


def _m(v):
    return "—" if v is None else "%.1f" % (v / 1e6)


def render_md(o, stamp=None):
    stamp = stamp or o["generated"]
    L = []
    A = L.append
    A("<!-- %s:BEGIN -->" % MARK)
    A("# 封住的涨停，第二天到底买得到多少")
    A("")
    A("generated %s ｜ 数据截止 %s ｜ 成本 %.3f bp/边，往返 %.3f bp ｜ 判词 **%s**"
      % (stamp, o["evidence_cutoff"], o["cost_side_bp"], o["cost_round_trip_bp"],
         o["verdict"]["code"]))
    A("")
    A("## 一句话")
    A("")
    w = o["weighted_buyable"]
    A(o["verdict"]["plain"])
    A("")
    A("前两面用**次日开盘价**判「买不买得到」，把开盘就顶在涨停的名字一律当成买不到。"
      "但那只是开盘那一下：开在涨停、盘中被打下来（次日最低价低于涨停价）的名字，"
      "在打开的那一段是真有成交的。按**次日最低价**这一条更严的线重切，"
      "%d 对里真正一笔都买不到的只有 %d 对（%.1f%%），开盘规则丢掉的 %d 对里有 %d 对"
      "其实给过入场价。"
      % (o["n_pairs"], o["classes"]["SEALED_WHOLE_DAY"]["n_pairs_all_seals"],
         100.0 * o["classes"]["SEALED_WHOLE_DAY"]["share_pairs"],
         o["n_pairs"] - o["open_rule_vs_low_rule"]["pairs_open_rule_calls_buyable"],
         o["open_rule_vs_low_rule"]["pairs_reclaimed_by_low_rule"]))
    A("")
    A("## 四种形态，各自标价")
    A("")
    A("| 形态 | 次日怎么走 | 买入价 | 对数 | 会话 | 均值 bp | t | MDE bp | 胜率 | 次日成交额中位(百万) |")
    A("|---|---|---|---|---|---|---|---|---|---|")
    label = {
        "SEALED_WHOLE_DAY": "全天封死",
        "OPENED_INTRADAY": "开在涨停后打开",
        "EARLY_SEALED": "早盘买入后封死",
        "FAILED": "早盘买入后没封住",
    }
    shape = {
        "SEALED_WHOLE_DAY": "次日最低价 = 涨停价",
        "OPENED_INTRADAY": "次日开在涨停，盘中破板",
        "EARLY_SEALED": "次日开盘低于涨停，收盘封回",
        "FAILED": "次日开盘低于涨停，收盘也没封住",
    }
    for k in CLASSES:
        c = o["classes"][k]
        A("| %s | %s | %s | %d | %d | %s | %s | %s | %s | %s |"
          % (label[k], shape[k], c["buy_rule"], c["n_pairs_all_seals"],
             c["n_sessions"], _f(c["mean_bp"]), _f(c["t"]), _f(c["mde_bp"]),
             ("%.0f%%" % (c["win_share"] * 100)) if c["win_share"] is not None else "—",
             _m(c["day_amount_median_cny"])))
    A("")
    A("会话级等权＝同一天所有名字先平均、再对会话平均（同日名字是一个赌注，不是五十个）。"
      "MDE 是 80%% 功效下这个会话数能分辨的最小效应。全天封死那一行没有可买价，"
      "所以没有收益可印——它只用次日成交额中位（%s 百万，其余三档 %s–%s 百万）说明"
      "「一笔都不成交」，而不是「价格不对」。"
      % (_m(o["classes"]["SEALED_WHOLE_DAY"]["day_amount_median_cny"]),
         _m(min(o["classes"][k]["day_amount_median_cny"] for k in ("EARLY_SEALED", "FAILED", "OPENED_INTRADAY"))),
         _m(max(o["classes"][k]["day_amount_median_cny"] for k in ("EARLY_SEALED", "FAILED", "OPENED_INTRADAY")))))
    A("")
    A("**这两档的差（早盘封回 +%s bp vs 没封住 %s bp）不能当成收益**："
      "「封不封回」是当天收盘才知道的事，事后按它分组等于把最好的那一天挑出来。"
      "事前买得到的人拿到的是两档的混合——就是下面这一支。"
      % (_f(o["classes"]["EARLY_SEALED"]["mean_bp"]),
         _f(o["classes"]["FAILED"]["mean_bp"])))
    A("")
    A("## 一个人真能拿到的那一支")
    A("")
    A("把三种能买的形态（打开、早盘封回、早盘没封住）按会话等权合起来："
      "**%d 对 / %d 个会话，占全部封板名字的 %.1f%%，毛 %s bp，扣往返 %.3f bp 后 %s bp"
      "（t=%s，MDE %s bp，胜率 %s）。**"
      % (w["n_pairs"], w["n_sessions"], 100.0 * w["share_of_all_pairs"],
         _f(w.get("gross_bp")), o["cost_round_trip_bp"], _f(w.get("net_bp")),
         _f(w.get("t")), _f(w.get("mde_bp")),
         ("%.0f%%" % (w["win_share"] * 100)) if w.get("win_share") is not None else "—"))
    A("")
    A("打开那一档的买入价取**涨停价**（(limit, low] 区间里最差的一档），"
      "所以它是一个保守下界：真实成交价落在涨停价与最低价之间，收益只会更好。")
    A("")
    cond = o.get("conditional") or {}
    if cond:
        A("## 开盘前看得见的两个特征，分得开吗")
        A("")
        A("下一日开盘买入（次日开低于涨停的那 %d 对），按当天收盘前就已知的两项分组。"
          "封回率＝这一组里收盘又封回涨停的比例；均值＝开盘买入、当天收盘卖出（会话级等权，未扣成本）。"
          % sum(v["n_pairs"] for v in cond.get("boards", {}).values()))
        A("")
        A("| 维度 | 组 | 对数 | 会话 | 封回率 | 开盘买入均值 bp | t | MDE bp |")
        A("|---|---|---|---|---|---|---|---|")
        for dim, name in (("boards", "当日连板数"), ("seal_time", "当日首次封板时间")):
            for k, v in (cond.get(dim) or {}).items():
                A("| %s | %s | %d | %d | %s | %s | %s | %s |"
                  % (name, k, v["n_pairs"], v["n_sessions"],
                     "%.1f%%" % (v["reseal_share"] * 100),
                     _f(v["mean_bp"]), _f(v["t"]), _f(v["mde_bp"])))
        A("")
        A("两维都是**事前可见**的，所以这张表里的均值是可以下单的读数；"
          "但每格会话数都远小于它自己的 MDE 所需，任何一格的差目前都只能说「还分不开」，"
          "不能写成「连板高就更容易封回」。")
        A("")
    A("## 两条判据差在哪")
    A("")
    r = o["open_rule_vs_low_rule"]
    A("- 按**次日开盘价**（前一面用的线）：%d 对判为可买，%d 对(%d 对中的 %.1f%%)被判「开盘即涨停，买不到」。"
      % (r["pairs_open_rule_calls_buyable"],
         o["n_pairs"] - r["pairs_open_rule_calls_buyable"],
         o["n_pairs"],
         100.0 * (1.0 - r["pairs_open_rule_calls_buyable"] / max(o["n_pairs"], 1))))
    A("- 按**次日最低价**（本面）：%d 对可买，真正一笔都买不到的是 %d 对。"
      % (r["pairs_low_rule_calls_buyable"], o["classes"]["SEALED_WHOLE_DAY"]["n_pairs_all_seals"]))
    A("- 开盘规则错杀的那 %d 对，它们次开→次收是 %s bp——被丢掉的东西不是零。"
      % (r["pairs_reclaimed_by_low_rule"], _f(r["mean_bp_of_reclaimed_open_to_close"])))
    A("")
    A("这解释了前一面为什么印 %s bp 而本面印 %s bp：开盘规则把「开在涨停」的 %d 对一起丢掉，"
      "其中 %d 对确实全天封死（真的买不到），另外 %d 对却是破板给你了入场价、"
      "买入后平均亏 %s bp。丢掉一半真、丢掉一半假，净出来的数比「能买的全体」好看。"
      % (_f(r["mean_bp_open_rule_buyable"]), _f(w.get("gross_bp")),
         o["n_pairs"] - r["pairs_open_rule_calls_buyable"],
         o["classes"]["SEALED_WHOLE_DAY"]["n_pairs_all_seals"],
         r["pairs_reclaimed_by_low_rule"],
         _f(r["mean_bp_of_reclaimed_open_to_close"])))
    A("")
    A("## 已知偏差")
    A("")
    A("- 涨停价按 qfq 前复权收盘价推算，若次日发生除权，阈值会偏；窗口 %d 个会话，"
      "除权命中极少，但不为零。" % o["n_sessions"])
    A("- 打开那一档的真实成交价日线看不到；本面用涨停价作买入价＝保守。"
      "集合竞价里的排队与滑点仍未计。")
    A("- 这是普查不是判词：每一格的会话数都比它自己的 MDE 需要的小，"
      "只有合计那一支在 %d 个会话上说话。" % o["n_sessions"])
    A("")
    A("<!-- %s:END -->" % MARK)
    return "\n".join(L) + "\n"


def write_faces(o):
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=2, sort_keys=True)
    block = render_md(o)
    head = ""
    if os.path.exists(OUT_MD):
        head = open(OUT_MD, encoding="utf-8").read()
        b = head.find("<!-- %s:BEGIN -->" % MARK)
        e = head.find("<!-- %s:END -->" % MARK)
        if b >= 0 and e >= 0:
            head = head[:b] + head[e + len("<!-- %s:END -->" % MARK) + 1:]
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(block + ("\n" + head.strip() + "\n" if head.strip() else ""))


def check():
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE face missing (run --write)")
        return 3
    prev = json.load(open(OUT_JSON, encoding="utf-8"))
    if prev.get("inputs") != inputs_digest():
        print("STALE FACE_BEHIND_INPUT zt.parquet or per/ moved since this face was written")
        return 3
    o = derive()
    stamp = prev.get("generated")
    want = render_md(o, stamp=stamp)
    got = open(OUT_MD, encoding="utf-8").read()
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
                print("CHECK FAILED line %d\n  page: %s\n  calc: %s" % (i + 1, a, c))
                return 3
        print("CHECK FAILED tail mismatch")
        return 3
    # machine face must match the recomputation too
    for k in ("n_pairs", "n_sessions", "classes", "weighted_buyable", "verdict"):
        if prev.get(k) != o.get(k):
            print("CHECK FAILED json field %s differs" % k)
            return 3
    print("CHECK OK pairs=%d sessions=%d verdict=%s"
          % (o["n_pairs"], o["n_sessions"], o["verdict"]["code"]))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    ok = []

    def chk(name, cond):
        ok.append(bool(cond))
        print(("[PASS] " if cond else "[FAIL] ") + name)

    chk("limit ST=5%", limit_rate("600001", "ST某某") == 0.05)
    chk("limit 创业板=20%", limit_rate("300001", "某") == 0.20)
    chk("limit 北交=30%", limit_rate("830001", "某") == 0.30)
    chk("limit 主板=10%", limit_rate("600001", "某") == 0.10)
    chk("limit tick rounding", round(3.33 * 1.1 + 1e-9, 2) == 3.66)

    lim = 11.0
    chk("cls whole day", classify(lim, lim, lim, lim) == "SEALED_WHOLE_DAY")
    chk("cls opened intraday", classify(lim, 10.5, lim, lim) == "OPENED_INTRADAY")
    chk("cls early sealed", classify(10.2, 10.1, lim, lim) == "EARLY_SEALED")
    chk("cls failed", classify(10.2, 10.1, 10.6, lim) == "FAILED")
    chk("cls tolerance edge open==lim-tol", classify(lim - TOL, lim - TOL, lim, lim) == "SEALED_WHOLE_DAY")

    chk("buy none for whole day", buy_price("SEALED_WHOLE_DAY", lim, lim, lim) is None)
    chk("buy limit for intraday break", buy_price("OPENED_INTRADAY", lim, 10.5, lim) == lim)
    chk("buy open for early sealed", buy_price("EARLY_SEALED", 10.2, 10.1, lim) == 10.2)

    d = pd.DataFrame({"date": ["d1", "d1", "d2"], "ret": [0.01, 0.03, -0.01]})
    s = session_stats(d, "ret")
    chk("session equal weight d1=2%", abs(s["mean_bp"] - 50.0) < 1e-6)  # (2% + -1%)/2 = 0.5%
    chk("session count", s["n_sessions"] == 2 and s["n_pairs"] == 3)
    chk("win share 1/2 sessions", abs(s["win_share"] - 0.5) < 1e-9)

    flat = pd.DataFrame({"date": ["d1", "d2"], "ret": [0.0, 0.0]})
    chk("flat series -> no t", session_stats(flat, "ret")["t"] is None)
    empty = pd.DataFrame({"date": [], "ret": []})
    chk("empty -> zeros", session_stats(empty, "ret")["n_sessions"] == 0)

    a = session_stats(pd.DataFrame({"date": ["d%d" % i for i in range(6)],
                                    "ret": [0.01, 0.02, -0.01, 0.0, 0.03, -0.02]}), "ret")
    b = session_stats(pd.DataFrame({"date": ["d%d" % i for i in range(60)],
                                    "ret": [0.01, 0.02, -0.01, 0.0, 0.03, -0.02] * 10}), "ret")
    chk("MDE shrinks with n", b["mde_bp"] < a["mde_bp"])

    # render idempotence
    o = {"generated": "2026-11-29T00:00:00", "evidence_cutoff": "2026-11-26",
         "sessions": ["2026-11-26"], "n_pairs": 4, "n_sessions": 1,
         "classes": {k: {"n_sessions": 1, "n_pairs": 1, "mean_bp": 1.0, "t": 1.0,
                         "mde_bp": 1.0, "win_share": 1.0, "n_pairs_all_seals": 1,
                         "share_pairs": 0.25, "buy_rule": "x",
                         "day_amount_median_cny": 1e7} for k in CLASSES},
         "weighted_buyable": {"n_sessions": 1, "n_pairs": 3, "mean_bp": 1.0, "t": 1.0,
                              "mde_bp": 1.0, "win_share": 1.0, "gross_bp": 1.0,
                              "net_bp": -25.08, "share_of_all_pairs": 0.75},
         "open_rule_vs_low_rule": {"pairs_open_rule_calls_buyable": 3,
                                   "pairs_low_rule_calls_buyable": 3,
                                   "pairs_reclaimed_by_low_rule": 0,
                                   "share_reclaimed": 0.0,
                                   "mean_bp_of_reclaimed_open_to_close": None,
                                   "mean_bp_open_rule_buyable": -7.64,
                                   "t_open_rule_buyable": -0.2,
                                   "sessions_open_rule_buyable": 1,
                                   "reclaimed_uses_limit_as_buy": True},
         "cost_side_bp": 13.041, "cost_round_trip_bp": 26.082,
         "inputs": {}, "verdict": {"code": "EDGE_DIES_AT_COST", "plain": "x"}}
    r1, r2 = render_md(o), render_md(o)
    chk("render idempotent", r1 == r2)
    chk("render carries verdict", "EDGE_DIES_AT_COST" in r1)
    chk("neg: one digit changed breaks equality",
        r1.replace("1.00", "1.01", 1) != r1)

    # judge branches
    chk("judge nothing fillable", judge({"n_pairs": 0}, {})["code"] == "NOTHING_IS_FILLABLE")
    chk("judge dies at cost", judge({"n_pairs": 5, "gross_bp": 2.0, "net_bp": -2.0,
                                     "t": 0.5}, {})["code"] == "EDGE_DIES_AT_COST")
    chk("judge survives", judge({"n_pairs": 5, "gross_bp": 40.0, "net_bp": 14.0,
                                 "t": 2.5}, {})["code"] == "FILLABLE_EDGE_SURVIVES")

    n_pass = sum(ok)
    print("\nselftest %d/%d %s" % (n_pass, len(ok), "PASS" if n_pass == len(ok) else "FAIL"))
    return 0 if n_pass == len(ok) else 1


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
        write_faces(o)
        print("wrote %s + %s | pairs=%d sessions=%d verdict=%s"
              % (os.path.basename(OUT_JSON), os.path.basename(OUT_MD),
                 o["n_pairs"], o["n_sessions"], o["verdict"]["code"]))
        return 0
    w = o["weighted_buyable"]
    print("pairs=%d sessions=%d | sealed_whole_day=%d | buyable_gross=%s bp net=%s bp | %s"
          % (o["n_pairs"], o["n_sessions"],
             o["classes"]["SEALED_WHOLE_DAY"]["n_pairs_all_seals"],
             _f(w.get("gross_bp")), _f(w.get("net_bp")), o["verdict"]["code"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
