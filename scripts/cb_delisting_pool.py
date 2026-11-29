"""cb_delisting_pool.py -- the double-low pool buys bonds that are already leaving.

WHY THIS FACE EXISTS
  r2278-r2281 counted prints: slots whose price nobody paid.  This one asks a
  different question about the same book: *which instruments* is the pool allowed
  to buy?  The published filter is price-only (80..200, deep-ITM dropped) and it
  never looks at whether the bond is still on the exchange it was issued on.

  `data/cb_bond_list.json` carries the answer the pool never reads: seven entries
  are marked as leaving -- the name carries 退 (退市 / 转退) or the underlying
  stock code sits on the NEEQ 老三板 (400xxx / 420xxx).  Six of them have panel
  rows, and 1,525 of those rows sit inside the buyable band.

  A bond in 退市整理期 is not the same instrument the strategy was designed for:
  it is on its way out, its prints are the last prints, and when it goes the panel
  simply stops.  The engine's delisting rule ("消失按最后可得收盘价清仓，不允许
  逃脱") then books whatever the last print was.

WHAT IS MEASURED
  A (as published) vs B (same book, marked instruments removed from the panel)
  -- same band, same 20 names, same 20-session grid, same 10bp/side, phase 0.
  Plus a leave-one-out per marked name, so the reader gets each bond's own price
  tag rather than one blended number.  Plus, for every slot the book actually
  aimed at a marked name, what the position did from that signal bar to that
  bond's last print.

WHAT IS *NOT* MEASURED (printed, not left to the reader)
  * the panel has no volume / amount / trade count: "in the band" is a print,
    never a fill.  退市整理期 boards are thin; a 20-name book may not have been
    able to buy at all.  Every number below is a print-space number.
  * 老三板 (400xxx) prices are not exchange prices; they are kept in the face as
    a named family, not silently merged into the delta.
  * this is one exclusion rule, one band, one cost, phase 0.  The ask has that
    shape.  It does not sweep the grid.
"""
from __future__ import absolute_import

import argparse
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

PANEL_PATH = os.path.join(ROOT, "data", "cb_panel.csv.gz")
BOND_LIST = os.path.join(ROOT, "data", "cb_bond_list.json")
DUAL_LOW_JSON = os.path.join(ROOT, "results", "cb_dual_low.json")
RESULT_JSON = os.path.join(ROOT, "results", "cb_delisting_pool.json")
DOC_MD = os.path.join(ROOT, "research", "CB-DELISTING-POOL.md")

# the published cell this face must reproduce byte-for-byte (results/cb_dual_low.json
# phases[0], n_hold=20 / rebal=20 / phase=0 / 10bp) -- a hard leg, not a tolerance
PUBLISHED_CAGR = 0.07420217603337487
PUBLISHED_SHARPE = 0.7639846764940392

N_HOLD = 20
REBAL = 20
COST_BP = 10.0
MIN_PRICE = 80.0
MAX_PRICE = 200.0
ITM_PRICE = 130.0
ITM_PREMIUM = 1.0

EXACT_TOL = 1e-12
# frozen before the first run: what "moves the money" means on this face
DELTA_MEANINGFUL_PP = 0.10

VERDICT_LEAVING = "THE_POOL_BUYS_BONDS_THAT_ARE_LEAVING"
VERDICT_COSTS = "DROPPING_THEM_WOULD_COST_MONEY"
VERDICT_SMALL = "DELISTING_NAMES_ARE_A_SMALL_TAX_NOT_THE_EDGE"


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace(os.sep, "/")
    except ValueError:
        return os.path.basename(p)


# ---------------------------------------------------------------- marks

def delisted_marks(bond_path=BOND_LIST):
    """The exclusion list the pool never reads.

    Two independent tells, both from the issuer record rather than a guess about
    prices: the name says 退 (退市/转退), or the underlying stock is on the NEEQ
    board (400xxx / 420xxx).
    """
    with open(bond_path, encoding="utf-8") as f:
        bl = json.load(f)
    rows = bl.get("bonds") if isinstance(bl, dict) else bl
    out = {}
    for b in rows or []:
        code = str(b.get("code") or "").strip()
        if not code:
            continue
        name = str(b.get("name") or "")
        stock = str(b.get("stock_code") or "")
        why = []
        if "退" in name:
            why.append("name-carries-退")
        if stock.startswith("400") or stock.startswith("420"):
            why.append("underlying-on-neeq-%s" % stock[:3])
        if why:
            out[code] = {"code": code, "name": name, "stock_code": stock,
                         "why": why, "list_date": str(b.get("list_date") or "")}
    return out


# ---------------------------------------------------------------- arms

def _kw():
    return dict(n_hold=N_HOLD, rebal=REBAL, phase=0, cost_bp=COST_BP,
                min_price=MIN_PRICE, max_price=MAX_PRICE, max_premium=None,
                itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM)


def _arm(panel, exclude=()):
    import cb_dual_low as cb
    sub = panel
    if exclude:
        sub = panel[~panel["code"].isin(set(exclude))]
    m, eq, dates = cb._backtest(sub, **_kw())
    return m, eq, dates


def _delta(a, b):
    """B - A, in pp where the reader reads pp."""
    return {
        "cagr_pp": (b["cagr"] - a["cagr"]) * 100.0,
        "sharpe": b["sharpe"] - a["sharpe"],
        "maxdd_pp": (b["maxdd"] - a["maxdd"]) * 100.0,
        "vol_pp": (b["vol"] - a["vol"]) * 100.0,
    }


def verdict_of(delta):
    """Frozen words.  Reads only the delta it is handed."""
    d = float(delta.get("cagr_pp") or 0.0)
    if d >= DELTA_MEANINGFUL_PP:
        return VERDICT_LEAVING
    if d <= -DELTA_MEANINGFUL_PP:
        return VERDICT_COSTS
    return VERDICT_SMALL


# ---------------------------------------------------------------- the slots

def pool_slots(panel):
    """Every (signal bar, code) the published rule aims at.

    Mirrors `cb_dual_low._backtest`'s grid exactly: the book trades on bar i when
    (i-1) % REBAL == 0, using the i-1 cross-section, and only when the eligible
    pool holds at least N_HOLD names.  It does not look at execution prices --
    that is reported separately as `bought`.
    """
    import cb_dual_low as cb
    dates = list(panel["date"].drop_duplicates().sort_values())
    by_date = {d: g for d, g in panel.groupby("date")}
    price_at = {d: set(g["code"]) for d, g in by_date.items()}
    slots = []
    for i in range(1, len(dates)):
        if (i - 1) % REBAL != 0:
            continue
        sig = dates[i - 1]
        day = by_date.get(sig)
        if day is None or day.empty:
            continue
        pool = cb._eligible(day, MIN_PRICE, MAX_PRICE, None, ITM_PRICE, ITM_PREMIUM)
        if len(pool) < N_HOLD:
            continue
        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        picks = list(pool.nsmallest(N_HOLD, "score")["code"])
        exec_bar = dates[i]
        for code in picks:
            slots.append({"signal_bar": str(sig.date()), "exec_bar": str(exec_bar.date()),
                          "code": code, "bought": code in price_at.get(exec_bar, set())})
    return slots


# ---------------------------------------------------------------- build

def build(panel_path=PANEL_PATH, bond_path=BOND_LIST, dual_low_path=DUAL_LOW_JSON):
    import cb_dual_low as cb
    import cb_print_usable_book as ub

    panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        panel["date"].min().date(), panel["date"].max().date()), flush=True)

    marks = delisted_marks(bond_path)
    in_panel = {c: m for c, m in marks.items() if c in set(panel["code"])}

    # rows / in-band rows per marked instrument
    counts = {}
    for code in in_panel:
        g = panel[panel["code"] == code]
        band = g[(g["close"] >= MIN_PRICE) & (g["close"] <= MAX_PRICE)]
        counts[code] = {
            "panel_rows": int(len(g)),
            "in_band_rows": int(len(band)),
            "first_bar": str(g["date"].min().date()) if len(g) else None,
            "last_bar": str(g["date"].max().date()) if len(g) else None,
            "in_band_span": ([str(band["date"].min().date()), str(band["date"].max().date())]
                             if len(band) else None),
        }

    a_m, a_eq, dates = _arm(panel)
    b_m, b_eq, _ = _arm(panel, exclude=in_panel.keys())
    ctrl_ok = abs(a_m["cagr"] - PUBLISHED_CAGR) <= EXACT_TOL and abs(a_m["sharpe"] - PUBLISHED_SHARPE) <= 1e-12
    print("[run] A cagr=%.9f sharpe=%.9f  control_matches_published=%s"
          % (a_m["cagr"], a_m["sharpe"], ctrl_ok), flush=True)
    print("[run] B cagr=%.9f sharpe=%.9f" % (b_m["cagr"], b_m["sharpe"]), flush=True)

    delta = _delta(a_m, b_m)

    # leave-one-out: each marked instrument's own price tag
    loo = {}
    for code in sorted(in_panel):
        m, eq, _ = _arm(panel, exclude=[code])
        moved = (len(eq) != len(a_eq) or
                 max(abs(x - y) for x, y in zip(eq, a_eq)) > EXACT_TOL)
        loo[code] = {
            "cagr_pp": (m["cagr"] - a_m["cagr"]) * 100.0,
            "sharpe": m["sharpe"] - a_m["sharpe"],
            "maxdd_pp": (m["maxdd"] - a_m["maxdd"]) * 100.0,
            "moves_equity": bool(moved),
        }
        print("[run] LOO %s %+0.4fpp moves=%s" % (code, loo[code]["cagr_pp"], moved), flush=True)

    # the slots the book aimed at these instruments, and what they did
    slots = pool_slots(panel)
    marked_slots = [s for s in slots if s["code"] in in_panel]
    px = {d: dict(zip(g["code"], g["close"])) for d, g in panel.groupby("date")}
    last_bar = panel.groupby("code")["date"].max().to_dict()
    for s in marked_slots:
        import pandas as pd  # noqa: F401  (dates are timestamps in `px`)
        start = [k for k in px if str(k.date()) == s["signal_bar"]][0]
        end = last_bar[s["code"]]
        p0 = px[start].get(s["code"])
        p1 = px[end].get(s["code"])
        s["hold_to_last_print_pct"] = (None if not p0 or not p1
                                       else (p1 / p0 - 1.0) * 100.0)
        s["last_bar"] = str(end.date())
        s["name"] = in_panel[s["code"]]["name"]

    out = {
        "face": "cb_delisting_pool",
        "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": str(panel["date"].max().date()),
        "data": {
            "rows": int(len(panel)), "codes": int(panel["code"].nunique()),
            "first_bar": str(panel["date"].min().date()),
            "last_bar": str(panel["date"].max().date()),
            "panel": ub._panel_digest(panel_path),
            "bond_list": _rel(bond_path),
        },
        "rule": {
            "book": "双低 = close + conv_premium(%), n_hold=20, rebal=20, phase=0, cost=10bp/side",
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "published_filter_reads": "price only -- it never reads whether the bond is leaving",
            "exclusion_rule": "name contains 退, or underlying on 400/420 (NEEQ 老三板)",
        },
        "marks": in_panel,
        "counts": counts,
        "slot_census": {
            "book_slots_total": len(slots),
            "book_slots_marked": len(marked_slots),
            "book_slots_marked_bought": sum(1 for s in marked_slots if s["bought"]),
            "by_code": {c: sum(1 for s in marked_slots if s["code"] == c)
                        for c in sorted({s["code"] for s in marked_slots})},
            "events": marked_slots,
        },
        "books": {"as_published": a_m, "without_marked": b_m},
        "delta_all_marked": delta,
        "leave_one_out": loo,
        "controls": {
            "published_cell": {"want_cagr": PUBLISHED_CAGR, "got_cagr": a_m["cagr"],
                               "want_sharpe": PUBLISHED_SHARPE, "got_sharpe": a_m["sharpe"],
                               "ok": bool(ctrl_ok)},
        },
        "verdict": verdict_of(delta),
        "verdict_frozen_at": "before the first run (DELTA_MEANINGFUL_PP=0.10)",
    }
    return out


def write_md(out, path=DOC_MD):
    b = out["books"]
    d = out["delta_all_marked"]
    a, bb = b["as_published"], b["without_marked"]
    sc = out["slot_census"]
    lines = []
    lines.append("# 转债双低池里的「正在离场的券」\n")
    lines.append("证据截止 `%s`　生成 `%s`\n" % (out["evidence_cutoff"], out["generated_at"]))
    lines.append("## 一句话\n")
    if out["verdict"] == VERDICT_LEAVING:
        lines.append("池子只读价格、不读「这张券还在不在」，于是它买了 **%d 次**正在离场的券；"
                     "把这些券从面板里拿掉，同一本书 **%+0.2fpp/年**、夏普 %+0.3f、回撤 %+0.2fpp。\n"
                     % (sc["book_slots_marked"], d["cagr_pp"], d["sharpe"], d["maxdd_pp"]))
    elif out["verdict"] == VERDICT_COSTS:
        lines.append("把「正在离场」的券剔掉反而更差 **%+0.2fpp/年**——这些券在本书里不是税。\n"
                     % d["cagr_pp"])
    else:
        lines.append("剔掉正在离场的券只值 **%+0.2fpp/年**（门槛 %.2fpp），这条卫生线不是这本书的钱。\n"
                     % (d["cagr_pp"], DELTA_MEANINGFUL_PP))
    lines.append("\n## 两本书\n")
    lines.append("| 书 | 年化 | 夏普 | 最大回撤 | 波动 |")
    lines.append("|---|---|---|---|---|")
    for k, lab in (("as_published", "A 照发布（只读价格）"), ("without_marked", "B 剔掉离场券")):
        m = b[k]
        lines.append("| %s | %.2f%% | %.3f | %.2f%% | %.2f%% |"
                     % (lab, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100, m["vol"] * 100))
    lines.append("\n控制腿：A 复现已发布格 `phase 0` 年化 %.9f（要求 %.9f，差 %.1e）。\n"
                 % (a["cagr"], PUBLISHED_CAGR, abs(a["cagr"] - PUBLISHED_CAGR)))
    lines.append("## 每张券自己的价签（留一法）\n")
    lines.append("| 代码 | 名称 | 面板行 | 带内行 | 被点次数 | 剔掉后年化变化 | 动了净值 |")
    lines.append("|---|---|---|---|---|---|---|")
    for code, m in sorted(out["marks"].items()):
        c = out["counts"][code]
        l = out["leave_one_out"][code]
        lines.append("| %s | %s | %d | %d | %d | %+0.3fpp | %s |"
                     % (code, m["name"], c["panel_rows"], c["in_band_rows"],
                        sc["by_code"].get(code, 0), l["cagr_pp"],
                        "是" if l["moves_equity"] else "否"))
    lines.append("\n## 被点中的那些位子\n")
    lines.append("末列是「从这一格的信号价一直拿到那张券最后一次印刷」的结果，是一条诊断，"
                 "**不是这本书真正赚到的钱**（书在下一个调仓日就会换手出去）。\n")
    ev = out["slot_census"]["events"]
    if ev:
        lines.append("| 信号日 | 执行日 | 代码 | 名称 | 真买到 | 到该券最后印刷 | 最后印刷日 |")
        lines.append("|---|---|---|---|---|---|---|")
        for s in ev:
            hp = s.get("hold_to_last_print_pct")
            lines.append("| %s | %s | %s | %s | %s | %s | %s |"
                         % (s["signal_bar"], s["exec_bar"], s["code"], s["name"],
                            "是" if s["bought"] else "否",
                            "—" if hp is None else "%+.2f%%" % hp, s["last_bar"]))
    else:
        lines.append("19 年 382 个调仓格里，这本书一次也没有点中过离场券。\n")
    lines.append("\n## 没测到的（写出来，不留给读者猜）\n")
    lines.append("* 面板无成交量/成交额 → 「带内」是印刷不是成交；退市整理期板块极薄，20 名之书未必买得进。")
    lines.append("* 老三板（400xxx）价格不是交易所价格，单列为 `underlying-on-neeq-*` 家族，未悄悄并进 delta。")
    lines.append("* 一条剔除规则、一个价格带、一档成本、相位 0；没扫网格，结论只对这本书成立。")
    lines.append("* 名字含「退」是发行人名录的二手标记；名录漏标的离场券不会被这条规则抓到。")
    txt = "\n".join(lines) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    return path


# ---------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, bond_path=BOND_LIST):
    """Two kinds of red, two words (r1850/r1934 contract)."""
    import cb_print_usable_book as ub

    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with open(path, encoding="utf-8") as f:
        out = json.load(f)

    cur = ub._panel_digest(panel_path)
    was = (out.get("data") or {}).get("panel") or {}
    if was.get("bytes_bytes") != cur["bytes_bytes"] or was.get("mtime") != cur["mtime"]:
        print("STALE panel bytes/mtime moved since the face was written: %s -> %s"
              % (was.get("bytes_bytes"), cur["bytes_bytes"]))
        return 3

    bad = []
    b = out.get("books") or {}
    try:
        want = (b["without_marked"]["cagr"] - b["as_published"]["cagr"]) * 100.0
        if abs(want - out["delta_all_marked"]["cagr_pp"]) > 1e-6:
            bad.append("delta_all_marked.cagr_pp %r != books difference %.9f"
                       % (out["delta_all_marked"]["cagr_pp"], want))
        if verdict_of(out["delta_all_marked"]) != out.get("verdict"):
            bad.append("verdict %r does not follow from the delta (%s)"
                       % (out.get("verdict"), verdict_of(out["delta_all_marked"])))
    except KeyError as e:
        bad.append("missing key %s" % e)

    c = (out.get("controls") or {}).get("published_cell") or {}
    if not c.get("ok"):
        bad.append("as-published arm does not reproduce the published cell: %r" % (c,))

    # the marks must still be the marks the bond list yields -- an exclusion list
    # that drifted is a different experiment
    try:
        now_marks = delisted_marks(bond_path)
        had = out.get("marks") or {}
        for code, m in had.items():
            if code not in now_marks:
                bad.append("marked instrument %s is no longer marked by %s"
                           % (code, _rel(bond_path)))
                continue
            if sorted(m.get("why") or []) != sorted(now_marks[code]["why"]):
                bad.append("marked instrument %s changed why %r -> %r"
                           % (code, m.get("why"), now_marks[code]["why"]))
    except (IOError, ValueError) as e:
        bad.append("bond list unreadable: %s" % e)

    if bad:
        for m in bad:
            print("CHECK FAILED %s" % m)
        return 3
    print("check ok  verdict=%s  delta=%+0.3fpp  marked_slots=%d"
          % (out.get("verdict"), out["delta_all_marked"]["cagr_pp"],
             (out.get("slot_census") or {}).get("book_slots_marked", 0)))
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    import pandas as pd  # noqa: F401
    import numpy as np

    ok = 0
    fail = 0

    def want(cond, msg):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
            print("SELFTEST FAIL %s" % msg)

    # L1 the two tells are read from the issuer record, independently
    tmp = tempfile.mkdtemp(prefix="cbd_")
    try:
        bl = {"bonds": [
            {"code": "123099", "name": "普利转退", "stock_code": "300630"},
            {"code": "404002", "name": "搜特退债", "stock_code": "400198"},
            {"code": "128086", "name": "国轩转债", "stock_code": "002074"},
            {"code": "123015", "name": "蓝盾转退", "stock_code": "300297"},
        ]}
        bp = os.path.join(tmp, "bl.json")
        with open(bp, "w", encoding="utf-8") as f:
            json.dump(bl, f, ensure_ascii=False)
        m = delisted_marks(bp)
        want(set(m) == {"123099", "404002", "123015"}, "L1 marks %r" % (sorted(m),))
        want(m["404002"]["why"] == ["name-carries-退", "underlying-on-neeq-400"],
             "L1 both tells on 404002: %r" % (m["404002"]["why"],))
        want(m["123099"]["why"] == ["name-carries-退"], "L1 name only on 123099")

        # L2 a synthetic panel: a leaving bond sits in the band and is the cheapest
        #    name, so the book must buy it; removing it must move the equity
        def _panel(n=121, leave_drop=100):
            rows = []
            base = pd.Timestamp("2020-01-01")
            for i in range(n):
                d = base + pd.Timedelta(days=i)
                for k in range(21):
                    code = "128%03d" % k
                    rows.append({"date": d, "code": code,
                                 "close": 100.0 + k, "conv_premium": 10.0 + k})
                # the leaving name: cheapest in the band, then it just stops
                if i < leave_drop:
                    rows.append({"date": d, "code": "123099",
                                 "close": 80.0, "conv_premium": 0.0})
            return pd.DataFrame(rows)

        p = _panel()
        m_a, eq_a, _ = _arm(p)
        m_b, eq_b, _ = _arm(p, exclude=["123099"])
        want(max(abs(x - y) for x, y in zip(eq_a, eq_b)) > 1e-9,
             "L2 removing the leaving name does not move the book")
        slots = pool_slots(p)
        want(sum(1 for s in slots if s["code"] == "123099") > 0,
             "L2 the book never aims at the leaving name")
        # L2b with nothing marked, the exclusion arm must be the *same* book
        m_c, eq_c, _ = _arm(p, exclude=[])
        want(max(abs(x - y) for x, y in zip(eq_a, eq_c)) == 0.0,
             "L2b empty exclusion changed the book")

        # L3 verdict words are a function of the delta alone, three branches
        want(verdict_of({"cagr_pp": 0.5}) == VERDICT_LEAVING, "L3 leaving branch")
        want(verdict_of({"cagr_pp": -0.5}) == VERDICT_COSTS, "L3 costs branch")
        want(verdict_of({"cagr_pp": 0.05}) == VERDICT_SMALL, "L3 small branch")
        want(verdict_of({"cagr_pp": DELTA_MEANINGFUL_PP}) == VERDICT_LEAVING,
             "L3 threshold is inclusive")

        # L4 delta arithmetic is B - A in pp
        a = {"cagr": 0.10, "sharpe": 1.0, "maxdd": -0.2, "vol": 0.1}
        bb = {"cagr": 0.101, "sharpe": 1.05, "maxdd": -0.19, "vol": 0.11}
        d = _delta(a, bb)
        want(abs(d["cagr_pp"] - 0.1) < 1e-9, "L4 cagr_pp %r" % (d["cagr_pp"],))
        want(abs(d["maxdd_pp"] - 1.0) < 1e-9, "L4 maxdd_pp %r" % (d["maxdd_pp"],))

        # L5 check(): a tampered delta must go red with CHECK FAILED (no STALE word),
        #    and a moved panel digest must go red with STALE (no CHECK FAILED word)
        face = build(panel_path=PANEL_PATH, bond_path=bp) if os.path.exists(PANEL_PATH) else None
        if face is not None:
            fp = os.path.join(tmp, "face.json")
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(face, f, ensure_ascii=False)
            shutil.copyfile(fp, fp + ".bak")
            face["delta_all_marked"]["cagr_pp"] += 0.01
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(face, f, ensure_ascii=False)
            import io as _io
            import contextlib
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = check(fp, panel_path=PANEL_PATH, bond_path=bp)
            txt = buf.getvalue()
            want(rc == 3 and "CHECK FAILED" in txt and "STALE" not in txt,
                 "L5 tampered delta -> rc3 CHECK FAILED (got rc=%r %r)" % (rc, txt.strip()[:120]))
            with open(fp + ".bak", encoding="utf-8") as f:
                face = json.load(f)
            face["data"]["panel"]["bytes_bytes"] += 1
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(face, f, ensure_ascii=False)
            buf = _io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = check(fp, panel_path=PANEL_PATH, bond_path=bp)
            txt = buf.getvalue()
            want(rc == 3 and "STALE" in txt and "CHECK FAILED" not in txt,
                 "L5 moved panel -> rc3 STALE (got rc=%r %r)" % (rc, txt.strip()[:120]))
        else:
            want(False, "L5 no panel to check against")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("cb_delisting_pool selftest %d/%d" % (ok, ok + fail), flush=True)
    return 0 if fail == 0 else 1


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "write"])
    ap.add_argument("--json", default=RESULT_JSON)
    ap.add_argument("--md", default=DOC_MD)
    a = ap.parse_args(argv)

    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check(a.json)
    out = build()
    with open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    write_md(out, a.md)
    print("[run] verdict=%s delta=%+0.3fpp -> %s" % (
        out["verdict"], out["delta_all_marked"]["cagr_pp"], _rel(a.json)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
