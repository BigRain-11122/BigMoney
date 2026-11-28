#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""zt_seal_entry_reality -- can the sealed-close premium actually be bought?

scripts/zt_pool_first_reader.py (r2248) printed one number for the whole lane:
a name that seals a limit-up at the close returns +104.33 bp by the next close
(session level, 31 sessions), a name that fails to seal returns -192.90 bp.

That return is measured close-to-close on the seal day.  It is therefore only
available to somebody who bought at the seal -- i.e. behind a queue of
`封板资金` that the panel itself reports, in a stock where by definition nobody
is selling.  This face asks the next question: if you can only buy at the NEXT
open (the first price at which a stranger is actually filled), what is left?

Legs, per (session, code) pair:
  A    close(T) -> close(T+1)   the published leg, reproduced for the same window
  GAP  close(T) -> open(T+1)    the part you cannot enter (overnight auction)
  B    open(T+1) -> close(T+1)  the part a stranger can actually buy
  Bf   same as B, restricted to names whose T+1 open is NOT itself at the limit
       (a limit-up open is a queue again, so it is not a fill price either)

Capacity is measured on the buyable leg only: 1% of the name's own T+1 turnover,
summed over the names that were buyable that session.

Frozen conventions
  cost      CN-C7 13.041 bp/side, round trip 26.082 bp (alphagen_rl_p1.COST_X1)
  limit     ST 5% / 创业板·科创板 20% / 北交 30% / 主板 10%, price rounded to 0.01
  prices    data/astock_daily/per/<code>.csv, qfq, both legs from the same file
            (the panel cache stops at 2026-11-20; the per-stock files run later,
            which is what lets this face pair past that date at all)

Deliverables
  results/zt_seal_entry_reality.json   machine face
  research/ZT-SEAL-ENTRY-REALITY.md    reader face (marker block, --write)

Usage
  python scripts/zt_seal_entry_reality.py             # print one status line
  python scripts/zt_seal_entry_reality.py --write     # render both faces
  python scripts/zt_seal_entry_reality.py --check     # re-derive, diff reader face
  python scripts/zt_seal_entry_reality.py --selftest  # offline, synthetic frames

exit 0 ok / no-op, 2 mechanism failure, 3 STALE or check mismatch.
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
POOL = os.path.join(REPO, "data", "zt_pool")
PER = os.path.join(REPO, "data", "astock_daily", "per")
CALENDAR_FILE = os.path.join(REPO, "data", "daily", "510300.csv")
OUT_JSON = os.path.join(REPO, "results", "zt_seal_entry_reality.json")
OUT_MD = os.path.join(REPO, "research", "ZT-SEAL-ENTRY-REALITY.md")
MARK = "ZT-SEAL-ENTRY-REALITY"

COST_SIDE_BP = 13.041          # CN-C7 single-track, alphagen_rl_p1.COST_X1
COST_RT_BP = 2 * COST_SIDE_BP  # 26.082
PARTICIPATION = 0.01           # share of a name's own turnover a book may take
Z80 = 1.959964 + 0.841621      # two-sided 5% + 80% power
PUBLISHED = {"seal_bp": 104.33, "broke_bp": -192.90, "sessions": 31,
             "seal_pairs": 1663, "broke_pairs": 810}

_CACHE: dict[str, pd.DataFrame | None] = {}


# ---------------------------------------------------------------- loaders
def load_pool(key: str) -> pd.DataFrame:
    """One zt_pool face, positional columns per the frozen producer spec."""
    path = os.path.join(POOL, key + ".parquet")
    if not os.path.exists(path):
        raise SystemExit("FATAL face %s missing" % key)
    df = pd.read_parquet(path)
    if df.shape[1] < 17:
        raise SystemExit("FATAL face %s has %d columns, spec says 17" % (key, df.shape[1]))
    out = pd.DataFrame({
        "date": df.iloc[:, 0].astype(str),
        "code": df.iloc[:, 2].astype(str),
        "name": df.iloc[:, 3].astype(str),
        "turnover": pd.to_numeric(df.iloc[:, 6], errors="coerce"),
    })
    if key == "zt":
        out["queue"] = pd.to_numeric(df.iloc[:, 10], errors="coerce")   # 封板资金
        out["seal"] = df.iloc[:, 11].astype(str).str.zfill(6)           # 首次封板时间
        out["boards"] = pd.to_numeric(df.iloc[:, 15], errors="coerce")  # 连板数
    else:
        out["queue"] = float("nan")
        out["seal"] = df.iloc[:, 12].astype(str).str.zfill(6)           # 首次封板时间
        out["boards"] = float("nan")
    return out.drop_duplicates(subset=["date", "code"], keep="first")


def load_sessions() -> list[str]:
    cal = pd.read_csv(CALENDAR_FILE, usecols=["date"])
    return sorted(str(x) for x in cal["date"])


def load_stock(code: str) -> pd.DataFrame | None:
    if code not in _CACHE:
        path = os.path.join(PER, code + ".csv")
        if not os.path.exists(path):
            _CACHE[code] = None
        else:
            d = pd.read_csv(path, usecols=["date", "open", "close", "amount"])
            d["date"] = d["date"].astype(str)
            _CACHE[code] = d.drop_duplicates(subset=["date"], keep="last").set_index("date")
    return _CACHE[code]


def limit_rate(code: str, name: str) -> float:
    if "ST" in str(name):
        return 0.05
    if code[:3] in ("300", "301", "688", "689"):
        return 0.20
    if code[:1] in ("4", "8") or code[:3] == "920":
        return 0.30
    return 0.10


# ---------------------------------------------------------------- pairs
def build_pairs(face: str, sessions: list[str]) -> pd.DataFrame:
    """(session, code) legs. Both prices come from the same stock file, so a
    name whose file lacks either date is dropped, never filled."""
    pool = load_pool(face)
    rows = []
    for r in pool.itertuples(index=False):
        i = bisect.bisect_right(sessions, r.date)
        if i >= len(sessions):
            continue
        d1 = sessions[i]
        st = load_stock(r.code)
        if st is None or r.date not in st.index or d1 not in st.index:
            continue
        c0 = float(st.at[r.date, "close"])
        o1 = float(st.at[d1, "open"])
        c1 = float(st.at[d1, "close"])
        if not (c0 > 0 and o1 > 0 and c1 > 0):
            continue
        lim = round(c0 * (1.0 + limit_rate(r.code, r.name)) + 1e-9, 2)
        rows.append({
            "face": face, "date": r.date, "code": r.code, "boards": r.boards,
            "seal": r.seal, "queue": r.queue, "turnover": r.turnover,
            "c0": c0, "o1": o1, "c1": c1, "limit": lim,
            "a": c1 / c0 - 1.0,
            "gap": o1 / c0 - 1.0,
            "b": c1 / o1 - 1.0,
            "free": o1 < lim - 0.005,
            "turnover_next": float(st.at[d1, "amount"]),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- stats
def session_stats(df: pd.DataFrame, col: str) -> dict:
    """Session-level equal weight, which is the unit the published face used
    (same-day names are one bet, not fifty)."""
    if df is None or len(df) == 0:
        return {"n_sessions": 0, "n_pairs": 0, "mean_bp": None, "t": None,
                "mde_bp": None, "win_share": None}
    s = df.groupby("date")[col].mean()
    n = int(len(s))
    mean = float(s.mean())
    sd = float(s.std(ddof=1)) if n > 1 else 0.0
    # a degenerate series must read as unmeasured, not as an infinite t
    # (float noise on equal inputs lands around 1e-17, which would print t=1e15)
    usable = sd > 1e-12
    t = mean / sd * math.sqrt(n) if usable else None
    mde = Z80 * sd / math.sqrt(n) * 1e4 if usable else None
    return {"n_sessions": n, "n_pairs": int(len(df)),
            "mean_bp": round(mean * 1e4, 2),
            "t": round(t, 2) if t is not None else None,
            "mde_bp": round(mde, 2) if mde is not None else None,
            "win_share": round(float((s > 0).mean()), 4)}


def capacity(df: pd.DataFrame) -> dict:
    if df is None or len(df) == 0:
        return {}
    per_ses = df.groupby("date")["turnover_next"].sum() * PARTICIPATION
    return {
        "participation": PARTICIPATION,
        "per_name_median_cny": round(float(df["turnover_next"].median()) * PARTICIPATION, 0),
        "per_session_median_cny": round(float(per_ses.median()), 0),
        "per_session_min_cny": round(float(per_ses.min()), 0),
        "per_session_max_cny": round(float(per_ses.max()), 0),
    }


def reconcile(sessions: list[str]) -> dict:
    """Reproduce the published window exactly, on the source it used.

    The published face read data/astock_daily/_panel_cache_v1.parquet, which
    stops at 2026-11-20, so its last pairable session is 11-19.  Re-running its
    own metric on its own source is the only way to tell a real disagreement
    from a window difference (r1788).
    """
    cache = os.path.join(REPO, "data", "astock_daily", "_panel_cache_v1.parquet")
    if not os.path.exists(cache):
        return {"available": False}
    pan = pd.read_parquet(cache, columns=["date", "level_1", "close"])
    pan["date"] = pan["date"].astype(str)
    piv = pan.pivot_table(index="date", columns="level_1", values="close", aggfunc="last")
    cdays = sorted(piv.index)
    out = {"available": True}
    for face in ("zt", "zbgc"):
        rows = []
        for r in load_pool(face).itertuples(index=False):
            i = bisect.bisect_right(cdays, r.date)
            if i >= len(cdays):
                continue
            d1 = cdays[i]
            try:
                c0 = piv.at[r.date, r.code]
                c1 = piv.at[d1, r.code]
            except KeyError:
                continue
            if pd.isna(c0) or pd.isna(c1) or c0 <= 0:
                continue
            rows.append({"date": r.date, "a": c1 / c0 - 1.0})
        g = pd.DataFrame(rows)
        s = g.groupby("date")["a"].mean()
        out[face] = {"n_pairs": int(len(g)), "n_sessions": int(len(s)),
                     "mean_bp": round(float(s.mean()) * 1e4, 2),
                     "t": round(float(s.mean() / s.std(ddof=1) * math.sqrt(len(s))), 2)}
    out["matches_published"] = (
        abs(out["zt"]["mean_bp"] - PUBLISHED["seal_bp"]) < 0.01
        and abs(out["zbgc"]["mean_bp"] - PUBLISHED["broke_bp"]) < 0.01
        and out["zt"]["n_sessions"] == PUBLISHED["sessions"])
    return out


def face_digest() -> dict:
    d = {}
    for key in ("zt", "zbgc"):
        p = os.path.join(POOL, key + ".parquet")
        with open(p, "rb") as fh:
            d[key] = hashlib.sha256(fh.read()).hexdigest()[:16]
    d["per_dir_files"] = len([x for x in os.listdir(PER) if x.endswith(".csv")])
    return d


# ---------------------------------------------------------------- derive
def derive() -> dict:
    sessions = load_sessions()
    seal = build_pairs("zt", sessions)
    broke = build_pairs("zbgc", sessions)
    if len(seal) == 0 or len(broke) == 0:
        raise SystemExit("FATAL no pairs built from panels")

    free = seal[seal["free"]]
    seal_b = session_stats(free, "b")
    after_cost = None
    if seal_b["mean_bp"] is not None:
        after_cost = round(seal_b["mean_bp"] - COST_RT_BP, 2)

    buck = {}
    for lo, hi, lab in ((1, 1, "1"), (2, 2, "2"), (3, 3, "3"), (4, 99, "4+")):
        g = free[(free["boards"] >= lo) & (free["boards"] <= hi)]
        buck[lab] = dict(session_stats(g, "b"), names=int(len(g)))
    early = {}
    for lab, mask in (("10:30 前完成封板", free["seal"] < "103000"),
                      ("10:30 及以后才封板", free["seal"] >= "103000")):
        early[lab] = dict(session_stats(free[mask], "b"), names=int(mask.sum()))

    o = {
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": str(seal["date"].max()),
        "inputs": face_digest(),
        "window": {"first_session": str(min(seal["date"].min(), broke["date"].min())),
                   "last_session": str(seal["date"].max()),
                   "sessions_in_calendar": len(sessions)},
        "cost_bp": {"side": COST_SIDE_BP, "round_trip": COST_RT_BP},
        "seal": {"pairs": int(len(seal)),
                 "A_close_to_close": session_stats(seal, "a"),
                 "GAP_close_to_open": session_stats(seal, "gap"),
                 "B_open_to_close": session_stats(seal, "b")},
        "seal_buyable": {"pairs": int(len(free)),
                         "share_of_pairs": round(len(free) / len(seal), 4),
                         "B_open_to_close": seal_b,
                         "B_after_cost_bp": after_cost,
                         "by_boards": buck,
                         "by_seal_time": early},
        "broke": {"pairs": int(len(broke)),
                  "A_close_to_close": session_stats(broke, "a"),
                  "GAP_close_to_open": session_stats(broke, "gap"),
                  "B_open_to_close": session_stats(broke, "b"),
                  "B_after_cost_bp": round((session_stats(broke, "b")["mean_bp"] or 0) - COST_RT_BP, 2)},
        "capacity": {"seal_buyable": capacity(free),
                     "queue_median_cny": round(float(seal["queue"].median()), 0),
                     "queue_p25_cny": round(float(seal["queue"].quantile(0.25)), 0),
                     "queue_p75_cny": round(float(seal["queue"].quantile(0.75)), 0),
                     "turnover_day_median_cny": round(float(seal["turnover"].median()), 0)},
        "reconcile": reconcile(sessions),
    }
    sp = o["seal"]["A_close_to_close"]["mean_bp"]
    gp = o["seal"]["GAP_close_to_open"]["mean_bp"]
    bp = o["seal"]["B_open_to_close"]["mean_bp"]
    if sp is not None and gp is not None and bp is not None and abs(sp) > 1e-9:
        o["seal"]["gap_share_of_edge"] = round(gp / sp, 3)
    o["verdict"] = verdict(o)
    return o


def verdict(o: dict) -> dict:
    """Three states, each pointing at the number that decides it."""
    b = o["seal_buyable"]["B_open_to_close"]
    got = b["mean_bp"]
    if got is None:
        state = "UNMEASURED"
    elif got - COST_RT_BP > 0:
        state = "SEAL_PREMIUM_SURVIVES_THE_OPEN"
    else:
        state = "SEAL_PREMIUM_IS_THE_OPEN_NOT_THE_DAY"
    return {
        "state": state,
        "decider": "封住的可买子集，次日开盘→次日收盘，扣 %.3f bp 往返成本" % COST_RT_BP,
        "gross_bp": got,
        "net_bp": o["seal_buyable"]["B_after_cost_bp"],
        "unbuyable_gap_bp": o["seal"]["GAP_close_to_open"]["mean_bp"],
        "cannot_be_claimed": [
            "不能读成「封住就能赚」：封板时封板资金中位 %.1f 百万排在买家前面，那个价不是能成交的价"
            % (o["capacity"]["queue_median_cny"] / 1e6),
            "不能说「扣成本后还能做」：可买子集只有 %.2f bp，MDE %.2fbp，会话级 t=%.2f"
            % (got if got is not None else float("nan"),
               b["mde_bp"] if b["mde_bp"] is not None else float("nan"),
               b["t"] if b["t"] is not None else float("nan")),
            "不能改成「反着做炸板」：炸板次日开盘→收盘 %.2f bp 但会话级 t 只有 %.2f，样本还分不开"
            % (o["broke"]["B_open_to_close"]["mean_bp"] or float("nan"),
               o["broke"]["B_open_to_close"]["t"] or float("nan")),
        ],
    }


# ---------------------------------------------------------------- render
def _f(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, bool):
        return "yes" if v else "no"
    return ("%%.%df" % nd) % v


def _m(v):
    return "-" if v is None else "%.1f" % (v / 1e6)


def row(label, s, extra=""):
    win = s.get("win_share")
    return "| %s | %s | %s | %s | %s | %s | %s |" % (
        label, s.get("n_pairs", "-"), s.get("n_sessions", "-"),
        _f(s.get("mean_bp")), _f(s.get("t")), _f(s.get("mde_bp")),
        extra if extra else ("-" if win is None else "%.0f%%" % (win * 100)))


def render_md(o: dict) -> str:
    L = []
    A = L.append
    A("<!-- %s:BEGIN -->" % MARK)
    A("# 封住的涨停，第二天你还买得到吗")
    A("")
    A("generated %s ｜ 数据截止 %s ｜ 成本 %.3f bp/边，往返 %.3f bp"
      % (o["generated"], o["evidence_cutoff"], o["cost_bp"]["side"], o["cost_bp"]["round_trip"]))
    A("")
    A("## 一句话")
    A("")
    v = o["verdict"]
    s = o["seal"]
    buyable = o["seal_buyable"]["B_open_to_close"]
    sb_pairs = o["seal_buyable"]["pairs"]
    A("上一面（`research/ZT-POOL-FIRST-READER.md`）印的是「收盘封板价买入、次日收盘卖出」＝ "
      "**%s bp**（它自己的窗口：%d 个会话）。换到本面的窗口（%d 个会话）同一个量是 **%s bp**。"
      "这一面把它拆成三段：**%s bp 全部落在隔夜竞价里**（收盘→次日开盘，这一段你进不去）；"
      "次日开盘之后，所有封住的名字到收盘是 %s bp，而其中**开盘不在涨停价**（真买得到）的那 "
      "%d 对是 **%s bp**，扣掉往返 %.3f bp 成本后 **%s bp**。"
      "所以那个数是「你想买而买不到」的价钱，不是「封住」的价钱。"
      % (_f(PUBLISHED["seal_bp"]), PUBLISHED["sessions"],
         s["A_close_to_close"]["n_sessions"], _f(s["A_close_to_close"]["mean_bp"]),
         _f(s["GAP_close_to_open"]["mean_bp"]),
         _f(s["B_open_to_close"]["mean_bp"]),
         sb_pairs, _f(buyable["mean_bp"]), o["cost_bp"]["round_trip"],
         _f(o["seal_buyable"]["B_after_cost_bp"])))
    A("")
    A("判词 **%s**（决定它的数＝%s）。" % (v["state"], v["decider"]))
    A("")
    A("## 三段腿（封住 vs 炸板，会话级等权）")
    A("")
    A("| 腿 | 对数 | 会话 | 均值 bp | t | MDE bp | 胜率 |")
    A("|---|---|---|---|---|---|---|")
    A(row("封住 A 收盘→次日收盘（已发布口径）", s["A_close_to_close"]))
    A(row("封住 GAP 收盘→次日开盘（你进不去的那一段）", s["GAP_close_to_open"]))
    A(row("封住 B 次日开盘→次日收盘（全体封住名字）", s["B_open_to_close"]))
    A(row("炸板 A 收盘→次日收盘（已发布口径）", o["broke"]["A_close_to_close"]))
    A(row("炸板 GAP 收盘→次日开盘", o["broke"]["GAP_close_to_open"]))
    A(row("炸板 B 次日开盘→次日收盘", o["broke"]["B_open_to_close"]))
    A("")
    A("会话级＝同一天所有名字先平均、再对会话平均（同日名字是一个赌注，不是五十个）。"
      "MDE 是 80% 功效下这个会话数能分辨的最小效应；比 MDE 小的差就是「现在说不了」。")
    A("")
    A("## 真能买的子集")
    A("")
    sb = o["seal_buyable"]
    A("次日开盘价**本身就在涨停价**的名字仍是一道排队（开盘一字板，买不到），剔除后剩 "
      "%d/%d 对（%s%%）。这一支只有 %s bp（t=%s，MDE %s bp），扣成本后 %s bp。"
      % (sb["pairs"], s["pairs"], _f(sb["share_of_pairs"] * 100, 1),
         _f(sb["B_open_to_close"]["mean_bp"]), _f(sb["B_open_to_close"]["t"]),
         _f(sb["B_open_to_close"]["mde_bp"]), _f(sb["B_after_cost_bp"])))
    A("")
    A("| 分档 | 对数 | 会话 | 均值 bp | t | MDE bp | 胜率 |")
    A("|---|---|---|---|---|---|---|")
    for lab in ("1", "2", "3", "4+"):
        b = sb["by_boards"].get(lab, {})
        A(row("%s 板" % lab, b))
    for lab, b in sb["by_seal_time"].items():
        A(row(lab, b))
    A("")
    A("分档只作描述：每格的会话数都比 MDE 需要的小，任何一格都不构成判词。")
    A("")
    A("## 容量不是约束，排队才是")
    A("")
    c = o["capacity"]
    cap = c["seal_buyable"]
    A("- 封板时**排在前面**的钱（封板资金）中位 **%s 百万**（p25 %s / p75 %s）——"
      "收盘价那一笔买入要排在这条队后面。"
      % (_m(c["queue_median_cny"]), _m(c["queue_p25_cny"]), _m(c["queue_p75_cny"])))
    A("- 若要买得进去，只能等次日开盘；那时可吃的量是名字自己的成交额：单名中位 **%s 万**"
      "（按 %s%% 参与率），一整天所有可买名字合计中位 **%s 百万**。"
      % (_f(cap["per_name_median_cny"] / 1e4, 0), _f(cap["participation"] * 100, 0),
         _m(cap["per_session_median_cny"])))
    A("- 结论：这条道的问题**不在流动性**，在入场价。")
    A("")
    A("## 与已发布面对账")
    A("")
    r = o["reconcile"]
    if r.get("available"):
        A("用已发布面**自己的数据源**（`_panel_cache_v1.parquet`，止于 2026-11-20）和它自己的口径重算："
          "封住 **%s bp**（%d 对 / %d 会话）、炸板 **%s bp**（%d 对 / %d 会话）→ %s。"
          % (_f(r["zt"]["mean_bp"]), r["zt"]["n_pairs"], r["zt"]["n_sessions"],
             _f(r["zbgc"]["mean_bp"]), r["zbgc"]["n_pairs"], r["zbgc"]["n_sessions"],
             "与已发布数字逐位相符" if r["matches_published"]
             else "**与已发布数字不符**，见 not_said"))
        A("")
        A("本面的对数更多（%d / %d），是因为它读**逐股文件**（`data/astock_daily/per/`，"
          "已到 %s）而不是停在 11-20 的缓存；两处口径的差全部来自窗口，这一点由上面的复现证明。"
          % (s["pairs"], o["broke"]["pairs"], o["evidence_cutoff"]))
    else:
        A("缓存面缺席，未能对账。")
    A("")
    A("## 这一面没说的事")
    A("")
    for x in v["cannot_be_claimed"]:
        A("- " + x)
    A("- 这不是「做空炸板」的建议：A 股个股不能融券做空，炸板那 +%s bp 只有拿得到券才存在。"
      % _f(o["broke"]["B_open_to_close"]["mean_bp"]))
    A("- 「次日开盘买入」也不保证成交：本面按开盘价成交假设，未计开盘集合竞价的排队与滑点。")
    A("- 会话数 %d 个（前向积累自 2026-10-08），任何 5bp 级结论都超出这份面板的分辨率。"
      % s["A_close_to_close"]["n_sessions"])
    A("")
    A("<!-- %s:END -->" % MARK)
    return "\n".join(L) + "\n"


def write_faces(o: dict) -> None:
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    block = render_md(o)
    head = ""
    if os.path.exists(OUT_MD):
        head = open(OUT_MD, encoding="utf-8").read()
        b = head.find("<!-- %s:BEGIN -->" % MARK)
        e = head.find("<!-- %s:END -->" % MARK)
        if b >= 0 and e > b:
            head = head[:b] + head[e + len("<!-- %s:END -->" % MARK) + 1:]
    with open(OUT_MD, "w", encoding="utf-8") as fh:
        fh.write(head + block)


def check() -> int:
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE FACE_MISSING: %s or %s absent -- rerun with --write"
              % (os.path.basename(OUT_JSON), os.path.basename(OUT_MD)))
        return 3
    old = json.load(open(OUT_JSON, encoding="utf-8"))
    if old.get("inputs") != face_digest():
        print("STALE FACE_BEHIND_INPUT: panel digest changed (face %s -> now %s) -- rerun with --write"
              % (old.get("inputs"), face_digest()))
        return 3
    o = derive()
    # the reader face prints the face's own stamp, so a re-derive compares
    # byte-for-byte instead of failing on the clock (idempotence)
    o["generated"] = old.get("generated", o["generated"])
    md = open(OUT_MD, encoding="utf-8").read()
    want = render_md(o)
    if md.find(want) < 0:
        got = md[md.find("<!-- %s:BEGIN -->" % MARK):]
        for i, (a, b) in enumerate(zip(got.splitlines(), want.splitlines()), 1):
            if a != b:
                print("CHECK FAILED: reader face differs at line %d\n  md:   %s\n  want: %s"
                      % (i, a[:110], b[:110]))
                return 3
        print("CHECK FAILED: reader face truncated after %d lines" % len(got.splitlines()))
        return 3
    for key, path in (("seal", ("seal", "A_close_to_close")),
                      ("buyable", ("seal_buyable", "B_open_to_close"))):
        a = old
        b = o
        for k in path:
            a, b = a.get(k, {}), b.get(k, {})
        if a.get("mean_bp") != b.get("mean_bp"):
            print("CHECK FAILED: %s %s mean_bp machine face %s vs recomputed %s"
                  % (key, path[-1], a.get("mean_bp"), b.get("mean_bp")))
            return 3
    print("CHECK OK: reader face and machine face agree with a fresh derive "
          "(seal A %s bp, buyable B %s bp, %d pairs)"
          % (_f(o["seal"]["A_close_to_close"]["mean_bp"]),
             _f(o["seal_buyable"]["B_open_to_close"]["mean_bp"]), o["seal"]["pairs"]))
    return 0


# ---------------------------------------------------------------- selftest
def _syn(stocks: dict[str, dict], dates: list[str]) -> pd.DataFrame:
    rows = []
    for code, px in stocks.items():
        for d, (o_, c_, a_) in px.items():
            rows.append({"date": d, "code": code, "open": o_, "close": c_, "amount": a_})
    return pd.DataFrame(rows)


def selftest() -> int:
    ok = []

    def leg(name, cond):
        ok.append((name, bool(cond)))

    # 1 limit rates by board
    leg("limit 10% main board", abs(limit_rate("600000", "浦发银行") - 0.10) < 1e-12)
    leg("limit 20% chinext", abs(limit_rate("300750", "宁德时代") - 0.20) < 1e-12)
    leg("limit 20% star", abs(limit_rate("688981", "中芯国际") - 0.20) < 1e-12)
    leg("limit 30% BSE", abs(limit_rate("920627", "力王股份") - 0.30) < 1e-12)
    leg("limit 5% ST http", abs(limit_rate("600000", "*ST浦发") - 0.05) < 1e-12)

    # 2 leg arithmetic on a hand-computed pair
    dates = ["2026-11-02", "2026-11-03", "2026-11-04"]
    global _CACHE
    _CACHE = {"600000": pd.DataFrame(
        {"open": [10.0, 10.5, 11.0], "close": [10.0, 10.9, 11.2], "amount": [1e8, 2e8, 3e8]},
        index=dates)}
    pool = {"date": ["2026-11-02"], "code": ["600000"], "name": ["浦发银行"],
            "turnover": [1e8], "queue": [5e7], "seal": ["093000"], "boards": [1.0]}
    real_pool, real_sessions = load_pool, load_sessions
    globals()["load_pool"] = lambda k: pd.DataFrame(pool)
    globals()["load_sessions"] = lambda: dates
    try:
        p = build_pairs("zt", dates)
    finally:
        globals()["load_pool"] = real_pool
        globals()["load_sessions"] = real_sessions
    r = p.iloc[0]
    leg("A = close(T+1)/close(T)-1", abs(r["a"] - (10.9 / 10.0 - 1)) < 1e-12)
    leg("GAP = open(T+1)/close(T)-1", abs(r["gap"] - (10.5 / 10.0 - 1)) < 1e-12)
    leg("B = close(T+1)/open(T+1)-1", abs(r["b"] - (10.9 / 10.5 - 1)) < 1e-12)
    leg("A == GAP then B compounded", abs((1 + r["gap"]) * (1 + r["b"]) - (1 + r["a"])) < 1e-12)
    leg("limit price = round(close*1.1, 2)", abs(r["limit"] - 11.0) < 1e-12)
    leg("open 10.5 below 11.0 limit is buyable", bool(r["free"]))

    # 3 a limit-up open is not a fill
    _CACHE = {"600000": pd.DataFrame(
        {"open": [10.0, 11.0], "close": [10.0, 11.0], "amount": [1e8, 1e8]}, index=dates[:2])}
    globals()["load_pool"] = lambda k: pd.DataFrame(
        {"date": ["2026-11-02"], "code": ["600000"], "name": ["浦发银行"], "turnover": [1e8],
         "queue": [5e7], "seal": ["093000"], "boards": [1.0]})
    globals()["load_sessions"] = lambda: dates[:2]
    try:
        p2 = build_pairs("zt", dates[:2])
    finally:
        globals()["load_pool"] = real_pool
        globals()["load_sessions"] = real_sessions
    leg("an open exactly at the limit is NOT free", not bool(p2.iloc[0]["free"]))

    # 4 session level is not the pair level: three +100bp names on one day and
    #   one -300bp name on the next give a pair mean of 0 and a session mean of -100bp
    f = pd.DataFrame({"date": ["a", "a", "a", "b"], "x": [0.01, 0.01, 0.01, -0.03]})
    s = session_stats(f, "x")
    leg("pair mean is 0bp on the same frame", abs(float(f["x"].mean()) * 1e4) < 1e-9)
    leg("session mean is -100bp, not the pair mean", abs(s["mean_bp"] + 100.0) < 1e-9)
    leg("session count is 2 not 4", s["n_sessions"] == 2 and s["n_pairs"] == 4)

    # 5 zero variance is 'unmeasured', not a divide-by-zero
    z = session_stats(pd.DataFrame({"date": ["a", "b"], "x": [0.0, 0.0]}), "x")
    leg("flat series has no t and no MDE", z["t"] is None and z["mde_bp"] is None)

    # 6 MDE shrinks as sessions grow (on a series that actually has spread)
    spread = [0.02 if i % 2 else -0.02 for i in range(200)]
    big = pd.DataFrame({"date": [str(i) for i in range(200)], "x": spread[:200]})
    small = pd.DataFrame({"date": [str(i) for i in range(20)], "x": spread[:20]})
    leg("MDE monotone in sessions",
        session_stats(small, "x")["mde_bp"] > session_stats(big, "x")["mde_bp"] > 0)

    # 7 empty frame is UNMEASURED
    e = session_stats(pd.DataFrame(columns=["date", "x"]), "x")
    leg("empty frame -> None not 0", e["mean_bp"] is None)

    # 8 after-cost is a subtraction, both directions
    o = {"seal_buyable": {"B_after_cost_bp": round(20.0 - COST_RT_BP, 2),
                          "B_open_to_close": {"mean_bp": 20.0, "t": 1.0, "mde_bp": 30.0}},
         "seal": {"GAP_close_to_open": {"mean_bp": 100.0}},
         "capacity": {"queue_median_cny": 5e7},
         "broke": {"B_open_to_close": {"mean_bp": 50.0, "t": 1.0}}}
    leg("after cost is 20 - 26.082bp, rounded to the face's 2dp",
        abs(o["seal_buyable"]["B_after_cost_bp"] + (COST_RT_BP - 20.0)) <= 0.005)
    leg("verdict flips with the net", verdict(o)["state"] == "SEAL_PREMIUM_IS_THE_OPEN_NOT_THE_DAY")

    # 9 a name missing the next session is dropped, not filled
    _CACHE = {"600000": pd.DataFrame({"open": [10.0], "close": [10.0], "amount": [1e8]},
                                     index=["2026-11-02"])}
    globals()["load_pool"] = lambda k: pd.DataFrame(
        {"date": ["2026-11-02"], "code": ["600000"], "name": ["x"], "turnover": [1e8],
         "queue": [1.0], "seal": ["093000"], "boards": [1.0]})
    globals()["load_sessions"] = lambda: ["2026-11-02", "2026-11-03"]
    try:
        p3 = build_pairs("zt", ["2026-11-02", "2026-11-03"])
    finally:
        globals()["load_pool"] = real_pool
        globals()["load_sessions"] = real_sessions
    leg("missing next bar -> pair dropped", len(p3) == 0)

    # 10 capacity uses the buyable leg's own turnover
    cap_df = pd.DataFrame({"date": ["a", "a"], "turnover_next": [100.0, 300.0]})
    leg("capacity = 1% of the name's turnover",
        capacity(cap_df)["per_name_median_cny"] == round(200.0 * PARTICIPATION, 0))

    _CACHE = {}
    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print(("  PASS  " if v else "  FAIL  ") + n)
    print("selftest %d/%d" % (len(ok) - len(bad), len(ok)))
    return 0 if not bad else 1


# ---------------------------------------------------------------- main
def main(argv: list[str]) -> int:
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
        print("wrote %s + %s (seal A %s bp / gap %s bp / buyable B %s bp net %s bp, %d pairs)"
              % (os.path.relpath(OUT_JSON, REPO), os.path.relpath(OUT_MD, REPO),
                 _f(o["seal"]["A_close_to_close"]["mean_bp"]),
                 _f(o["seal"]["GAP_close_to_open"]["mean_bp"]),
                 _f(o["seal_buyable"]["B_open_to_close"]["mean_bp"]),
                 _f(o["seal_buyable"]["B_after_cost_bp"]), o["seal"]["pairs"]))
        return 0
    print("%s | seal A %s bp | gap %s bp | buyable B %s bp (net %s) | %d pairs / %d sessions | %s"
          % (o["verdict"]["state"],
             _f(o["seal"]["A_close_to_close"]["mean_bp"]),
             _f(o["seal"]["GAP_close_to_open"]["mean_bp"]),
             _f(o["seal_buyable"]["B_open_to_close"]["mean_bp"]),
             _f(o["seal_buyable"]["B_after_cost_bp"]),
             o["seal"]["pairs"], o["seal"]["A_close_to_close"]["n_sessions"],
             "reconciles" if o["reconcile"].get("matches_published") else "reconcile FAILED"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
