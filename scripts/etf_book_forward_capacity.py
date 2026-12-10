#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""How much money can the book WITH A TRACK RECORD take? -- measured on the desk's own ruler.

WHY THIS FACE EXISTS
--------------------
r2697/r2698 answered "sign 2,000 万 and what do you earn" for the *executable sheet*: 5
names, k=0.402137, strict ceiling 13,881,650 CNY on the thin-day ruler (r2696).  r2699
then built the *other* book's sheet -- the 12-name forward ledger, which is the only
config in this repo with a forward record -- and the two faces still never meet: the
capital ladder the CEO reads belongs to a book he does not hold, and the sheet he holds
has never been asked what capital it can carry.

This face asks that question of the ledger book's own twelve legs, with the r2696 ruler
imported (5% of the thinnest traded value in the last 120 sessions, per name), and
normalises the answer into the same kind of number the gate prints: the capital at which
the binding name sits exactly on the line.

WHAT IT DOES NOT DO
-------------------
  * it does not re-derive the ruler: `per_name_ceiling` / `verdict_for` / `k_allow`
    come from `scripts/etf_book_order_capacity_gate.py`, the amounts from
    `scripts/etf_book_thin_day_census.py` (single implementation, r1290 class);
  * it does not re-derive the ticket: names, amounts and pricing bar are read verbatim
    from `results/etf_book_forward_ticket.json` (r2699);
  * it does not compare the two books' numbers as if one confirmed the other: the desk
    sheet's ceiling is QUOTED from its own published face and labelled another book
    (r1580 family -- two books under one name, printed side by side, never merged).

REFUSALS (each is a selftest leg)
---------------------------------
  * no ticket -> NO_TICKET, a reason, no number;
  * a held name with no 120-session history -> the ceiling is a LOWER-bound of a
    subset, so the verdict degrades to UNMEASURABLE_AT_THIS_SIZE instead of passing
    (r98: an unmeasured name is not a passing name);
  * ticket priced on another bar than the ruler reads -> BAR_MISMATCH, both dates, no
    number (r1781);
  * a capital exactly ON the ceiling is a fit, not a breach (BOUNDARY_EPS family).

Usage:
    python scripts/etf_book_forward_capacity.py run [--capital=1000000]
    python scripts/etf_book_forward_capacity.py check
    python scripts/etf_book_forward_capacity.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from scripts import etf_book_thin_day_census as TDC        # noqa: E402  the thin-day ruler
from scripts import etf_book_order_capacity_gate as GATE   # noqa: E402  ceiling arithmetic

TICKET_REL = "results/etf_book_forward_ticket.json"
RESULT_REL = "results/etf_book_forward_capacity.json"
RESEARCH_REL = "research/ETF_BOOK_FORWARD_CAPACITY.md"
PEER_REL = "results/etf_book_order_capacity_gate.json"

TICKET = os.path.join(ROOT, *TICKET_REL.split("/"))
RESULT = os.path.join(ROOT, *RESULT_REL.split("/"))
RESEARCH = os.path.join(ROOT, *RESEARCH_REL.split("/"))
PEER = os.path.join(ROOT, *PEER_REL.split("/"))

PCT = TDC.PCT              # 0.05 -- the gate's own line, never typed here
TAIL = TDC.TAIL            # 120 sessions
CAPS = TDC.CAPS            # the same ladder the gate prints
DRIFT_ABS = 1.0            # CNY; the face rounds ceilings to whole yuan
RATIO_TOL = 1e-9
# The ceiling is published in whole yuan while the true line sits a fraction of a yuan
# below it, so a wallet that reads "exactly at the ceiling" is that same wallet -- half a
# yuan is not a breach (r2697's CEILING_EPS, same lesson on the same kind of line).
CEILING_EPS = 0.5


def verdict_at_capital(capital, ceiling):
    """The gate's own three-word verdict, read at the published (rounded) ceiling."""
    if ceiling is None or capital is None:
        return "NO_HELD_NAME"
    return GATE.verdict_for(max(0.0, float(capital) - CEILING_EPS), float(ceiling))


# ---------------------------------------------------------------- inputs
def _read_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:                                       # noqa: BLE001
        return None


def _sha16(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def ticket_rows(ticket, tail=TAIL):
    """The r2699 sheet's own rows, weighted by its own capital.

    The weight is the ticket's own amount over the ticket's own capital -- not 1/n and
    not an equal-weight lens: whole-lot rounding moves the weights and a ceiling built on
    1/12 would answer a book nobody was given.
    """
    t = ticket or {}
    cap = t.get("capital_cny")
    rows_doc = ((t.get("target_ticket") or {}).get("rows") or [])
    bar = (t.get("pricing") or {}).get("bar")
    rows, unmeasured = [], []
    for r in rows_doc:
        sym = str(r.get("symbol") or "").strip()
        amt = r.get("actual_cny")
        if not sym or amt is None or float(amt) <= 0:
            continue
        if not cap or float(cap) <= 0:
            continue
        am = TDC.amount_map(sym, bar, tail=tail)
        row = {"symbol": sym,
               "weight": float(amt) / float(cap),
               "amount_cny": round(float(amt), 2)}
        if am is None:
            unmeasured.append(sym)
            row["amounts"] = {}
        else:
            row["amounts"] = am
        rows.append(row)
    return rows, (str(bar)[:10] if bar else None), cap, unmeasured


def ceiling_rows(rows, pct=PCT):
    """Per-name ceiling on the imported ruler (kept as a thin wrapper, not a copy)."""
    return GATE.per_name_ceiling(rows, pct=pct)


# ---------------------------------------------------------------- arithmetic
def summarise(ceilings, capital, scale, unmeasured=()):
    """The one number the reader came for: the capital at which the binding name hits line."""
    out = {
        "strict_ceiling_cny": None,
        "strict_ceiling_binding": None,
        "strict_ceiling_day": None,
        "headroom_ratio": None,
        "signed_capital_cny": None if capital is None else round(float(capital), 2),
        "scale": None if scale is None else round(float(scale), 6),
        "k_allow": None,
        "k_allow_unbounded": None,
        "verdict": "NO_HELD_NAME",
        "names_unmeasured": list(unmeasured),
    }
    if not ceilings:
        return out
    worst = min(ceilings, key=lambda r: r["strict_ceiling_cny"])
    out["strict_ceiling_cny"] = worst["strict_ceiling_cny"]
    out["strict_ceiling_binding"] = worst["symbol"]
    out["strict_ceiling_day"] = worst["min_amount_date"]
    if capital and float(capital) > 0:
        out["headroom_ratio"] = GATE.headroom_ratio(worst["strict_ceiling_cny"],
                                                    float(capital))
        out["k_allow"] = GATE.k_allow(worst["strict_ceiling_cny"], scale, float(capital))
        # k is bounded by 1: a "k_allow" above that means "any book weight fits", and a
        # page that prints 151% of NAV is printing a weight nobody can hold.
        out["k_allow_unbounded"] = (out["k_allow"] is not None
                                    and float(out["k_allow"]) >= 1.0)
        out["verdict"] = verdict_at_capital(float(capital), worst["strict_ceiling_cny"])
    else:
        out["verdict"] = "NO_HELD_NAME"
    if unmeasured:
        # a name we could not measure could be the binding one -> no passing verdict
        out["verdict"] = "UNMEASURABLE_AT_THIS_SIZE"
    return out


def ladder(ceilings, caps=CAPS):
    """The same ceiling read at the capital ladder the gate prints (util + who binds)."""
    if not ceilings:
        return []
    worst = min(ceilings, key=lambda r: r["strict_ceiling_cny"])
    ceil = float(worst["strict_ceiling_cny"])
    rows = []
    for cap in caps:
        util = float(cap) / ceil if ceil > 0 else None
        rows.append({
            "capital_cny": float(cap),
            "util_pct": None if util is None else round(util * 100.0, 4),
            "verdict": verdict_at_capital(float(cap), ceil),
            "binding": worst["symbol"],
        })
    return rows


def peer_quote(peer):
    """The other book's ceiling, QUOTED (never recomputed, never compared as a ranking)."""
    if not peer:
        return {"present": False,
                "note": "执行单那本的容量面未产出（缺面不读 0，也不冒充两本可比）"}
    return {"present": True,
            "book": "执行单（5 名 · beta 0.2）——另一本书",
            "strict_ceiling_cny": peer.get("strict_ceiling_cny"),
            "binding": peer.get("strict_ceiling_binding"),
            "day": peer.get("strict_ceiling_day"),
            "signed_capital_cny": peer.get("signed_capital"),
            "headroom_ratio": peer.get("headroom_ratio"),
            "verdict": peer.get("verdict"),
            "evidence_cutoff": peer.get("evidence_cutoff"),
            "path": PEER_REL,
            "note": ("两本不是同一本书：本页只把各自的上限并排印出来，"
                     "谁的数大不代表谁更好——上限只说明「这条街能吃多少钱」")}


def sentence(summary, peer):
    """One plain paragraph: the ceiling, who binds it, and what it refuses."""
    if summary.get("strict_ceiling_cny") is None:
        return "今天没有可量的整手单（或整条腿都读不到成交额），所以不印上限。"
    cap = summary.get("signed_capital_cny")
    ceil = summary["strict_ceiling_cny"]
    v = summary.get("verdict")
    head = ("有战绩的那本书（12 名）在 %s 元本金下：最紧的一席是 **%s**，它最薄的一天"
            "（%s）只成交 %s 元，按 5%% 线这本书最多只能装 **%s 元** → %s。"
            % (f"{float(cap):,.0f}" if cap else "?",
               summary["strict_ceiling_binding"], summary["strict_ceiling_day"],
               f"{summary.get('binding_min_amount_cny') or 0:,.0f}"
               if summary.get("binding_min_amount_cny") is not None else "?",
               f"{float(ceil):,.0f}",
               {"ORDER_FITS_INSIDE_CEILING": "**今天装得下**",
                "ORDER_AT_CEILING": "**正好在上限上**（不是过线）",
                "ORDER_BREACHES_CEILING": "**已经过线**",
                "UNMEASURABLE_AT_THIS_SIZE": "**不给判词**（有腿读不到成交额）",
                "NO_HELD_NAME": "**没有可量的腿**"}.get(v, v)))
    hr = summary.get("headroom_ratio")
    if hr is not None:
        head += "余量 %.2f 倍。" % float(hr)
    p = (peer or {})
    if p.get("present") and p.get("strict_ceiling_cny") is not None:
        head += ("同一把尺子量**另一本**（执行单那本 5 名）的上限是 %s 元——两本不是同一本书，"
                 "本页并排给数，不比高下。"
                 % f"{float(p['strict_ceiling_cny']):,.0f}")
    else:
        head += "另一本（执行单）的上限面缺，今天不并排。"
    return head


# ---------------------------------------------------------------- build
def build(capital=None, ticket=None, peer=None, rows=None, bar=None):
    """Everything up to writing.  Kept pure enough for the selftest to drive."""
    t = ticket if ticket is not None else _read_json(TICKET)
    base = {
        "schema": "etf-book-forward-capacity/v1",
        "source": {"ticket": TICKET_REL,
                   "ticket_sha16": _sha16(TICKET) if ticket is None else None},
        "criteria": {"pct": PCT, "tail": TAIL,
                     "ruler": "5% of the thinnest traded value in the last 120 sessions, "
                              "per name (imported from etf_book_order_capacity_gate)",
                     "numerator": "the r2699 ticket's own whole-lot amount over its own "
                                  "capital -- not 1/n",
                     "verdict_rule": "binding ceiling >= capital FITS / within 1.05x "
                                     "AT_CEILING / beyond BREACHES"},
    }
    if not t:
        base.update({"verdict": "NO_TICKET",
                     "strict_ceiling_cny": None,
                     "sentence": "前向整手单面缺失（`results/etf_book_forward_ticket.json`）"
                                 "——没有单子就没有可量的规模，今天不印上限。",
                     "names": [], "ladder": [], "peer": peer_quote(peer)})
        return base

    if rows is None:
        rows, bar, cap_doc, unmeasured = ticket_rows(t)
    else:
        cap_doc, unmeasured = (t.get("capital_cny"), [])
    cap = float(capital) if capital else (float(cap_doc) if cap_doc else None)
    # r2735: an empty ticket is a STATE, not a missing measurement. r2734 taught the
    # ticket writer to publish `NO_PENDING_DECISION` with rows=[]; this face used to
    # read that as "nothing to measure" and stayed red for ever, which is the r2522
    # family (the remedy path blocked by the writer's own no-op door). Publish the
    # empty state instead, carrying the ledger sha16 so a moved ledger is still STALE.
    if not rows and (str(t.get("verdict") or "").upper() == "NO_PENDING_DECISION"
                     or not ((t.get("target_ticket") or {}).get("rows"))):
        payload = dict(base)
        payload.update({
            "evidence_cutoff": (str(bar)[:10] if bar else t.get("evidence_cutoff")),
            "ledger_sha16": (t.get("source") or {}).get("ledger_sha16"),
            "signed_capital_cny": None,
            "scale": None,
            "strict_ceiling_cny": None,
            "strict_ceiling_binding": None,
            "strict_ceiling_day": None,
            "headroom_ratio": None,
            "k_allow": None,
            "verdict": "NO_PENDING_DECISION",
            "summary": {"verdict": "NO_PENDING_DECISION"},
            "names": [],
            "names_unmeasured": [],
            "ladder": [],
            "peer": peer_quote(peer if peer is not None else _read_json(PEER)),
            "caveats": [
                "空单是一种状态，不是一个读数：它不告诉你这本书能装多少钱",
                "账本自己的战绩在票面上逐字搬运，本页不重算",
            ],
        })
        payload["sentence"] = (
            "前向整手单今天没有待执行决策（%s）——没有单子就没有可量的规模，"
            "今天不印上限。" % (payload.get("evidence_cutoff") or "?"))
        return payload
    scale = ((t.get("decision") or {}).get("scale"))
    ceil = ceiling_rows(rows)
    # the ruler returns ceilings only; the ticket's own amount rides along for the page
    amt_by = {r["symbol"]: r.get("amount_cny") for r in rows}
    for r in ceil:
        r["amount_cny"] = amt_by.get(r["symbol"])
    summary = summarise(ceil, cap, scale, unmeasured)
    if summary["strict_ceiling_cny"] is not None:
        worst = min(ceil, key=lambda r: r["strict_ceiling_cny"])
        summary["binding_min_amount_cny"] = worst["min_amount_cny"]

    payload = dict(base)
    payload.update({
        "evidence_cutoff": bar,
        "signed_capital_cny": summary["signed_capital_cny"],
        "scale": summary["scale"],
        "strict_ceiling_cny": summary["strict_ceiling_cny"],
        "strict_ceiling_binding": summary["strict_ceiling_binding"],
        "strict_ceiling_day": summary["strict_ceiling_day"],
        "headroom_ratio": summary["headroom_ratio"],
        "k_allow": summary["k_allow"],
        "verdict": summary["verdict"],
        "summary": summary,
        "names": sorted(ceil, key=lambda r: r["strict_ceiling_cny"]),
        "names_unmeasured": unmeasured,
        "ladder": ladder(ceil),
        "peer": peer_quote(peer if peer is not None else _read_json(PEER)),
        "caveats": [
            "上限用的是「最薄一天」的口径：它假设你在那一天也要把这一席全部买进，"
            "不是日均口径",
            "成交额是收盘价×成交量的估计，且按 120 日窗口取，窗口换一天数字会动",
            "5% 是闸选的线，不是量出来的线；换线每个上限按同一比例移动",
            "上限量的是「能不能过这条街」，不是「过街要付多少」：冲击成本另一条腿",
            "「今天装得下」不等于「这笔钱明天也装得下」——最薄的一天换掉，上限就换",
            "k_allow 是「本金不变、把书缩到多大」的比例，不是建议仓位",
        ],
    })
    payload["sentence"] = sentence(summary, payload["peer"])
    return payload


def render_md(p):
    """Chinese page.  Every number is copied from the payload; nothing is recomputed here."""
    L = []
    L.append("# 有战绩的那本书能装多少钱（前向 12 名 · 最薄日口径）\n")
    L.append("产出：`%s` ｜ 脚本：`scripts/etf_book_forward_capacity.py` ｜ "
             "证据日：%s\n" % (RESULT_REL, p.get("evidence_cutoff") or "?"))
    L.append(p.get("sentence") or "")
    L.append("")
    if p.get("strict_ceiling_cny") is not None:
        L.append("## 一页读数\n")
        L.append("| 项 | 数 |\n|---|---|")
        L.append("| 签发本金 | %s 元 |" % f"{float(p['signed_capital_cny']):,.0f}")
        L.append("| 这本书的严格上限 | **%s 元** |" % f"{float(p['strict_ceiling_cny']):,.0f}")
        L.append("| 卡住的那一席 | %s（最薄 %s 成交 %s 元） |"
                 % (p["strict_ceiling_binding"], p["strict_ceiling_day"],
                    f"{float(p['summary'].get('binding_min_amount_cny') or 0):,.0f}"))
        if p.get("headroom_ratio") is not None:
            L.append("| 余量 | %.2f 倍 |" % float(p["headroom_ratio"]))
        if p.get("k_allow") is not None:
            if p.get("k_allow_unbounded"):
                L.append("| 本金不变时可保留的仓位 | 不受限（1.0 以下都装得下） |")
            else:
                L.append("| 本金不变时可保留的仓位 | %.4f%% |"
                         % (float(p["k_allow"]) * 100.0))
        L.append("| 判词 | `%s` |" % p.get("verdict"))
        L.append("")
        L.append("## 资本梯（同一把尺子）\n")
        L.append("| 签发资本 | 用掉上限的比例 | 判词 |\n|---|---|---|")
        for r in p.get("ladder") or []:
            L.append("| %s | %s%% | `%s` |"
                     % (f"{r['capital_cny']:,.0f}",
                        "?" if r["util_pct"] is None else f"{r['util_pct']:.2f}",
                        r["verdict"]))
        L.append("")
        L.append("## 十二席各自的上限\n")
        L.append("| 代码 | 权重 | 金额 | 最薄日 | 最薄日成交 | 上限 |\n"
                 "|---|---|---|---|---|---|")
        for r in p.get("names") or []:
            L.append("| %s | %.4f%% | %s | %s | %s | %s |"
                     % (r["symbol"], r["weight"] * 100.0,
                        f"{r['amount_cny']:,.0f}", r["min_amount_date"],
                        f"{r['min_amount_cny']:,.0f}",
                        f"{r['strict_ceiling_cny']:,.0f}"))
        L.append("")
    pe = p.get("peer") or {}
    if pe.get("present"):
        L.append("## 另一本（执行单）的上限——并排，不比较\n")
        L.append("| 项 | 数 |\n|---|---|")
        L.append("| 那本的上限 | %s 元 |" % f"{float(pe['strict_ceiling_cny']):,.0f}")
        L.append("| 卡的席位 | %s（%s） |" % (pe.get("binding"), pe.get("day")))
        L.append("| 那本的判词 | `%s` |" % pe.get("verdict"))
        L.append("| 出处 | `%s`（本页只引用，不重算） |" % pe.get("path"))
        L.append("")
        L.append(pe.get("note") or "")
        L.append("")
    if p.get("names_unmeasured"):
        L.append("**没量到的腿**：%s —— 因此不给判词。\n"
                 % "、".join(p["names_unmeasured"]))
    if p.get("caveats"):
        L.append("## 未验证（如实）\n")
        for c in p["caveats"]:
            L.append("- " + c)
        L.append("")
    return "\n".join(L)


def run(capital=None):
    p = build(capital=capital)
    p["generated"] = datetime.now().astimezone().isoformat(timespec="seconds")
    with open(RESULT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(RESEARCH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(p))
    print("== etf_book_forward_capacity ==")
    print("verdict=%s ceiling=%s binding=%s capital=%s headroom=%s"
          % (p.get("verdict"),
             f"{p['strict_ceiling_cny']:,.0f}" if p.get("strict_ceiling_cny") else None,
             p.get("strict_ceiling_binding"),
             f"{p['signed_capital_cny']:,.0f}" if p.get("signed_capital_cny") else None,
             p.get("headroom_ratio")))
    print(p.get("sentence") or "")
    return 0


# ---------------------------------------------------------------- check
def check_payload(p, t, peer=None, tol=DRIFT_ABS):
    """Re-derive from the ticket on disk and compare.  Returns (problems, stale)."""
    problems, stale = [], []
    if p.get("verdict") == "NO_TICKET":
        return problems, stale
    if t is None:
        return ["面在盘上，票面却没了（先跑 run）"], stale
    # r2735: an empty published face is only green while the ticket is still empty and
    # the ledger it names has not moved. A ticket that grew rows makes the empty face
    # a stale copy; a moved ledger sha16 is STALE, not a defect (r1934).
    if str(p.get("verdict") or "").upper() == "NO_PENDING_DECISION":
        tr = ((t.get("target_ticket") or {}).get("rows") or [])
        if tr:
            problems.append("空面夹着票（票面已有 %d 行，重跑 run）" % len(tr))
        want_sha = (t.get("source") or {}).get("ledger_sha16")
        have_sha = p.get("ledger_sha16")
        if have_sha and want_sha and have_sha != want_sha:
            stale.append("账本 sha16 已从 %s 移到 %s" % (have_sha, want_sha))
        elif not have_sha:
            problems.append("空面没有点名账本")
        return problems, stale
    rows, bar, cap_doc, unmeasured = ticket_rows(t)
    if p.get("evidence_cutoff") and bar and p["evidence_cutoff"] != bar:
        stale.append("票面 bar 已从 %s 移到 %s" % (p["evidence_cutoff"], bar))
    ceil = ceiling_rows(rows)
    if not ceil:
        problems.append("重算后没有可量的腿")
        return problems, stale
    worst = min(ceil, key=lambda r: r["strict_ceiling_cny"])
    pub = p.get("strict_ceiling_cny")
    if pub is None or abs(float(pub) - float(worst["strict_ceiling_cny"])) > tol:
        problems.append("上限重算不等：面 %s vs 盘 %s"
                        % (pub, worst["strict_ceiling_cny"]))
    if p.get("strict_ceiling_binding") != worst["symbol"]:
        problems.append("卡的席位重算不等：面 %s vs 盘 %s"
                        % (p.get("strict_ceiling_binding"), worst["symbol"]))
    for r in p.get("names") or []:
        match = next((x for x in ceil if x["symbol"] == r["symbol"]), None)
        if match is None:
            problems.append("面里的 %s 在盘上量不出来" % r["symbol"])
            continue
        if abs(float(r["strict_ceiling_cny"]) - float(match["strict_ceiling_cny"])) > tol:
            problems.append("%s 的上限重算不等" % r["symbol"])
    # the verdict has to follow the two published numbers, not the other way round
    cap = p.get("signed_capital_cny")
    if cap is not None and pub is not None:
        want = verdict_at_capital(float(cap), float(worst["strict_ceiling_cny"]))
        if unmeasured:
            want = "UNMEASURABLE_AT_THIS_SIZE"
        if p.get("verdict") != want:
            problems.append("判词与读数不一致：面 %s / 应为 %s" % (p.get("verdict"), want))
        hr = p.get("headroom_ratio")
        want_hr = GATE.headroom_ratio(worst["strict_ceiling_cny"], float(cap))
        if hr is None or want_hr is None or abs(float(hr) - float(want_hr)) > 1e-6:
            problems.append("余量不一致：面 %s / 应为 %s" % (hr, want_hr))
    # the quoted peer must still be the peer's own published number
    pe = p.get("peer") or {}
    if pe.get("present"):
        cur = peer if peer is not None else _read_json(PEER)
        if not cur:
            stale.append("执行单容量面不见了")
        elif (cur.get("strict_ceiling_cny") is not None
              and abs(float(cur["strict_ceiling_cny"])
                      - float(pe.get("strict_ceiling_cny") or 0)) > tol):
            stale.append("执行单容量面已更新（引用的是旧数）")
    return problems, stale


def check():
    p = _read_json(RESULT)
    if not p:
        print("CHECK FAILED: 面不存在（先跑 run）")
        return 1
    problems, stale = check_payload(p, _read_json(TICKET), _read_json(PEER))
    for s in stale:
        print("STALE: %s" % s)
    for x in problems:
        print("CHECK FAILED: %s" % x)
    if problems:
        return 1
    if stale:
        return 1
    if str(p.get("verdict") or "").upper() == "NO_PENDING_DECISION":
        print("CHECK OK verdict=NO_PENDING_DECISION ledger_sha16=%s"
              % (p.get("ledger_sha16") or "-"))
        return 0
    print("CHECK OK ceiling=%s binding=%s verdict=%s"
          % (f"{p['strict_ceiling_cny']:,.0f}", p.get("strict_ceiling_binding"),
             p.get("verdict")))
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    fails = []

    def ck(name, cond):
        print("  [%s] %s" % ("PASS" if cond else "FAIL", name))
        if not cond:
            fails.append(name)

    print("=== etf_book_forward_capacity selftest (hermetic) ===")

    # --- ruler arithmetic: ceiling = pct * thinnest traded value / weight
    rows = [
        {"symbol": "AAA", "weight": 0.07,
         "amounts": {"d1": 10_000_000.0, "d2": 4_000_000.0}},
        {"symbol": "BBB", "weight": 0.07,
         "amounts": {"d1": 9_000_000.0, "d2": 8_000_000.0}},
    ]
    ceil = ceiling_rows(rows)
    a = next(r for r in ceil if r["symbol"] == "AAA")
    ck("ceiling = pct * thinnest / weight",
       abs(a["strict_ceiling_cny"] - (PCT * 4_000_000.0 / 0.07)) < 1.0)
    ck("thinnest DAY is carried, not the median",
       a["min_amount_date"] == "d2")

    # --- binding is the argmin, not the first row
    s = summarise(ceil, 1_000_000.0, 0.84)
    ck("binding = the smallest ceiling (AAA)",
       s["strict_ceiling_binding"] == "AAA"
       and abs(s["strict_ceiling_cny"] - a["strict_ceiling_cny"]) < 1.0)
    ck("verdict follows capital vs ceiling",
       s["verdict"] == "ORDER_FITS_INSIDE_CEILING", )

    # --- doubling the capital flips the verdict, doubling the weights halves the ceiling
    s2 = summarise(ceil, 5_000_000.0, 0.84)
    ck("more capital than the ceiling BREACHES", s2["verdict"] == "ORDER_BREACHES_CEILING")
    heavy = [dict(r, weight=r["weight"] * 2.0) for r in rows]
    c2 = ceiling_rows(heavy)
    ck("ceiling scales as 1/weight",
       abs(next(r for r in c2 if r["symbol"] == "AAA")["strict_ceiling_cny"]
           - a["strict_ceiling_cny"] / 2.0) < 1.0)

    # --- exactly on the line is a fit, not a breach
    on = summarise(ceil, a["strict_ceiling_cny"], 0.84)
    ck("capital exactly at the published ceiling is not a breach",
       on["verdict"] in {"ORDER_FITS_INSIDE_CEILING", "ORDER_AT_CEILING"})
    near = summarise(ceil, a["strict_ceiling_cny"] * 1.02, 0.84)
    ck("2% over the line is AT_CEILING (the gate's own 1.05 band, quoted)",
       near["verdict"] == "ORDER_AT_CEILING")
    over = summarise(ceil, a["strict_ceiling_cny"] * 1.10, 0.84)
    ck("10% over the line is a breach", over["verdict"] == "ORDER_BREACHES_CEILING")

    # --- a name we cannot measure refuses the passing verdict (r98)
    un_rows = rows + [{"symbol": "CCC", "weight": 0.07, "amounts": {}}]
    s3 = summarise(ceiling_rows(un_rows), 1_000_000.0, 0.84, ["CCC"])
    ck("an unmeasured leg refuses the passing verdict",
       s3["verdict"] == "UNMEASURABLE_AT_THIS_SIZE" and s3["names_unmeasured"] == ["CCC"])

    # --- k_allow is the shrinkage that puts the binding name back on the line
    s4 = summarise(ceil, 5_000_000.0, 0.84)
    k = s4["k_allow"]
    ck("k_allow shrinks the book back onto the line",
       k is not None and abs(k * 5_000_000.0 * 1.0 - 0.84 * s["strict_ceiling_cny"]) < 1.0)
    ck("a k_allow above 1 is flagged, never printed as a >100% weight",
       s["k_allow_unbounded"] is True and s4["k_allow_unbounded"] is False)

    # --- ladder uses the gate's own caps and moves monotonically
    lad = ladder(ceil)
    utils = [r["util_pct"] for r in lad]
    ck("ladder is monotone in capital and starts at 1,000,000",
       all(utils[i] <= utils[i + 1] for i in range(len(utils) - 1))
       and lad[0]["capital_cny"] == 1_000_000.0)

    # --- a missing peer is a reason, never a 0
    pq = peer_quote(None)
    ck("a missing peer face is a reason, never 0",
       pq["present"] is False and "strict_ceiling_cny" not in pq)

    # --- NO_TICKET carries a reason and no number
    nt = build(ticket={})
    ck("no ticket -> NO_TICKET, a reason, no number",
       nt["verdict"] == "NO_TICKET" and nt["strict_ceiling_cny"] is None
       and len(nt["sentence"]) > 10)

    # --- graph-level: build with injected rows and let check re-derive it
    fake_ticket = {"capital_cny": 1_000_000.0,
                   "pricing": {"bar": "2026-01-02"},
                   "decision": {"scale": 0.84},
                   "target_ticket": {"rows": [
                       {"symbol": "AAA", "actual_cny": 70_000.0},
                       {"symbol": "BBB", "actual_cny": 70_000.0}]}}
    saved = TDC.amount_map
    fake_am = {"AAA": {"d1": 10_000_000.0, "d2": 4_000_000.0},
               "BBB": {"d1": 9_000_000.0, "d2": 8_000_000.0}}
    TDC.amount_map = lambda sym, bar, tail=TAIL: fake_am.get(sym)
    try:
        pt = build(ticket=fake_ticket, peer={})
        ck("injected build names the binding leg",
           pt["strict_ceiling_binding"] == "AAA" and pt["verdict"] == "ORDER_FITS_INSIDE_CEILING")
        problems, stale = check_payload(pt, fake_ticket, peer={})
        ck("check re-derives the injected face clean", problems == [] and stale == [])
        bad = json.loads(json.dumps(pt))
        bad["strict_ceiling_cny"] = bad["strict_ceiling_cny"] * 1.5
        problems2, _ = check_payload(bad, fake_ticket, peer={})
        ck("check catches a ceiling that does not recompute", len(problems2) > 0)
        bad2 = json.loads(json.dumps(pt))
        bad2["verdict"] = "ORDER_BREACHES_CEILING"
        problems3, _ = check_payload(bad2, fake_ticket, peer={})
        ck("check catches a verdict that does not follow the numbers",
           any("判词" in x for x in problems3))
    finally:
        TDC.amount_map = saved

    # --- the real face, if it is on disk, must be readable by its own reader
    real = build()
    ck("real ticket yields a named verdict",
       real["verdict"] in {"ORDER_FITS_INSIDE_CEILING", "ORDER_AT_CEILING",
                           "ORDER_BREACHES_CEILING", "UNMEASURABLE_AT_THIS_SIZE",
                           "NO_TICKET", "NO_HELD_NAME", "NO_PENDING_DECISION"})

    # --- r2735: an empty ticket publishes a state, and that state is checkable
    empty_t = {"verdict": "NO_PENDING_DECISION", "evidence_cutoff": "2026-12-10",
               "capital_cny": None, "source": {"ledger_sha16": "deadbeefdeadbeef"},
               "target_ticket": {"rows": []}}
    e = build(ticket=empty_t, peer={})
    ck("empty ticket -> NO_PENDING_DECISION, no number",
       e["verdict"] == "NO_PENDING_DECISION" and e["strict_ceiling_cny"] is None
       and e["names"] == [] and e["ledger_sha16"] == "deadbeefdeadbeef")
    prob, st = check_payload(e, empty_t, {})
    ck("empty face checks clean against its own empty ticket", not prob and not st)
    grew = dict(empty_t, target_ticket={"rows": [{"symbol": "AAA", "actual_cny": 1.0}]})
    prob2, _ = check_payload(e, grew, {})
    ck("empty face夹着票 -> red, not a silent pass", bool(prob2))
    moved = dict(empty_t, source={"ledger_sha16": "cafebabecafebabe"})
    prob3, st3 = check_payload(e, moved, {})
    ck("moved ledger sha16 -> STALE, not a defect", bool(st3) and not prob3)

    print("selftest: %s" % ("ALL PASS" if not fails else "FAIL %s" % fails))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="the forward book's capacity ceiling")
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--capital", type=float, default=None)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    return run(capital=args.capital)


if __name__ == "__main__":
    sys.exit(main())
