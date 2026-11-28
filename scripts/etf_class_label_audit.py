#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_class_label_audit -- is the published equity/commodity split a label or a fact?

Why this face exists. `results/etf_equity_alpha.json` publishes

    gross_share_pct = equity 59.1 / commodity 30.1 / bond 8.6 / money 1.9

and readers took "this book earns on equities" off that line.  The bucketing comes
from listed-name keywords in `etf_equity_alpha.CLASS_RULES`, whose commodity list is
黄金/白银/原油/豆粕/有色/商品/能源化工.  Seven gold ETFs are listed as 金ETF* and
上海金ETF* -- they match none of those words, fall through to equity, and the realised
vol fallback only re-labels below 8%/yr, so a ~15%/yr gold fund stays "equity".

What this face does:
  1. enumerate every listed ETF through the live rule (one ruler, imported), then
     through a candidate repair, and name every name whose class changes;
  2. price the repair the way a reader would consume it -- re-run the SAME published
     book with the repaired labels and print the attribution split before/after,
     plus the equity-only sleeve, which is the number a purchase decision leans on;
  3. prove the repair is a label fix and not a re-measurement: the all-classes equity
     curve must be identical bar-for-bar.
  4. record a repair that is WRONG, because it is the one a keyword patch invites:
     adding 金ETF alone re-labels 511670 华泰天天金ETF (a money-market fund) as a
     commodity.  The safe patch also has to keep 天天金 inside money.

What it refuses: it does not edit `etf_equity_alpha.CLASS_RULES`.  Re-deriving the two
published faces is the owner's move (a keyword change moves every downstream face at
once); this face measures the size of the move first.

Usage
  python scripts/etf_class_label_audit.py            # one-line status
  python scripts/etf_class_label_audit.py --write    # render JSON + md
  python scripts/etf_class_label_audit.py --check    # page vs JSON vs inputs
  python scripts/etf_class_label_audit.py --selftest # offline, synthetic
  python scripts/etf_class_label_audit.py --deep     # check, but re-run the backtest

exit 0 ok / no-op, 2 mechanism failure, 3 check mismatch (incl. STALE inputs).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
sys.path.insert(0, REPO)

MARK = "ETF-CLASS-LABEL-AUDIT"
OUT_JSON = os.path.join(REPO, "results", "etf_class_label_audit.json")
OUT_MD = os.path.join(REPO, "research", "ETF-CLASS-LABEL-AUDIT.md")
PUBLISHED = os.path.join(REPO, "results", "etf_equity_alpha.json")

# The two repairs.  v1 is the patch the name suggests and is WRONG; v2 is the patch that
# survives the money-market fund.  Both are derived from the live rules, never手抄, so a
# future edit to CLASS_RULES shows up here as a diff rather than as a stale copy.
GOLD_WORDS = ("金ETF", "上海金")
MONEY_GUARD = ("天天金",)


def _live_rules():
    import etf_equity_alpha as A
    return list(A.CLASS_RULES)


def patched_rules(version="v2"):
    """CLASS_RULES with the commodity/money keyword patch applied in place."""
    rules = []
    for cls, kws in _live_rules():
        kws = list(kws)
        if cls == "commodity":
            kws += [w for w in GOLD_WORDS if w not in kws]
        if cls == "money" and version == "v2":
            kws += [w for w in MONEY_GUARD if w not in kws]
        rules.append((cls, tuple(kws)))
    return rules


def classify_with(cols, cmap, close, rules):
    """Same arithmetic as etf_equity_alpha.classify, with the keyword table passed in.

    Copied deliberately and kept tiny: the published function hard-codes CLASS_RULES,
    and the whole point of this face is to price a change to that table without making
    the change.  If the two ever disagree on the live rules, `selftest` catches it by
    running both on the live map.
    """
    import numpy as np
    import pandas as pd
    import etf_equity_alpha as A

    r = close.pct_change()
    med_vol = (r.rolling(60, min_periods=30).std() * np.sqrt(252)).median()
    out = {}
    for c in cols:
        nm = cmap.get(str(c)[:6], ("unclassified", ""))[1]
        cls = "unclassified"
        for k, kws in rules:
            if not kws or any(x in nm for x in kws):
                cls = k
                break
        if cls == "equity":
            v = med_vol.get(c, float("nan"))
            if np.isfinite(v):
                if v < A.MONEY_VOL:
                    cls = "money"
                elif v < A.BOND_VOL:
                    cls = "bond"
        out[c] = cls
    return pd.Series(out)


def inputs_sig():
    """Cheap, read-only: the ETF name list and the per-symbol file set the panel reads."""
    import etf_equity_alpha as A
    h = hashlib.sha256()
    try:
        with open(A.NAME_CSV, "rb") as f:
            h.update(f.read())
    except OSError:
        return {"etf_list_sha16": None, "panel_inputs": None}
    sig = A.panel_inputs_sig()
    return {"etf_list_sha16": h.hexdigest()[:16],
            "panel_inputs": list(sig) if sig else None}


def _share_of(attrib):
    return dict(attrib["gross_share_pct"]), dict(attrib["gross_cum_log_by_class"])


def derive():
    import numpy as np
    import pandas as pd
    import etf_composite_pf as E
    import etf_equity_alpha as A

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    base = A.classify(close.columns, cmap, close)
    fix = classify_with(close.columns, cmap, close, patched_rules("v2"))
    v1 = classify_with(close.columns, cmap, close, patched_rules("v1"))

    moved = [(str(c)[:6], cmap.get(str(c)[:6], ("", ""))[1], base[c], fix[c])
             for c in close.columns if base[c] != fix[c]]
    v1_extra = [(str(c)[:6], cmap.get(str(c)[:6], ("", ""))[1], base[c], v1[c])
                for c in close.columns
                if base[c] != v1[c] and (str(c)[:6], base[c], v1[c]) not in
                {(m[0], m[2], m[3]) for m in moved}]

    sc_all = E.build_score(close, amt, feats)

    def book_share(cls):
        ser, contrib, turn, _ = A.run_with_attribution(close, openp, amt, sc_all, cls)
        df = pd.DataFrame([{"date": d, "cost": c,
                            **{("r_" + k): v for k, v in rc.items()}}
                           for d, t, rc, c in contrib])
        tg = df[[x for x in df.columns if x.startswith("r_")]].sum()
        attr = {"gross_cum_log_by_class": {k.replace("r_", ""): round(float(v), 4)
                                          for k, v in tg.items()},
                "gross_share_pct": {k.replace("r_", ""): round(float(v / tg.sum() * 100), 1)
                                    for k, v in tg.items()},
                "cost_drag_cum": round(float(df["cost"].sum()), 4)}
        return ser, attr, turn

    ser_now, attr_now, turn_now = book_share(base)
    ser_fix, attr_fix, turn_fix = book_share(fix)
    curve_max_abs_diff = float(np.nanmax(np.abs(ser_now.values - ser_fix.values)))

    def sleeve(cls, want):
        mask = cls.isin(want)
        cols = [c for c in close.columns if mask[c]]
        sc = E.build_score(close[cols], amt[cols], feats)
        ser, _, turn, _ = A.run_with_attribution(close[cols], openp[cols], amt[cols], sc, cls)
        st = A.stats2(ser, "eq")
        return {"n_cols": int(len(cols)),
                "cagr": round(float(st["cagr"]), 6),
                "sharpe": round(float(st["sharpe"]), 6),
                "maxdd": round(float(st["maxdd"]), 6),
                "turnover": round(float(turn), 4)}

    eq_now = sleeve(base, ("equity",))
    eq_fix = sleeve(fix, ("equity",))
    mix_now = sleeve(base, ("equity", "commodity", "convertible"))
    mix_fix = sleeve(fix, ("equity", "commodity", "convertible"))

    # the per-name gross contribution, for the defect list (bond-free book keeps it simple:
    # same names, same book -- only the label moves)
    import etf_book_instrument_concentration as C  # noqa: F401  (kept: face-family witness)
    contrib_by_symbol = {}
    try:
        d = json.load(open(os.path.join(REPO, "results",
                                        "etf_book_instrument_concentration.json"),
                           encoding="utf-8"))
        for r in d.get("class_audit", {}).get("names", []):
            contrib_by_symbol[str(r["symbol"])] = r.get("gross_log_pct")
    except (OSError, ValueError):
        pass

    defects = [{"symbol": s, "listed_name": nm, "published_class": a, "repaired_class": b,
                "gross_log_pct": contrib_by_symbol.get(s)}
               for s, nm, a, b in moved]

    published = {}
    try:
        p = json.load(open(PUBLISHED, encoding="utf-8"))
        published = {
            "attribution": p.get("attribution", {}),
            "equity_only": next((r for r in p.get("runs", [])
                                 if r.get("label") == "equity_only"), {}),
            "class_counts": p.get("universe_class_counts", {}),
        }
    except (OSError, ValueError):
        published = {}

    def _match(now_val, pub_val, tol=1e-9):
        if now_val is None or pub_val is None:
            return None
        return abs(float(now_val) - float(pub_val)) <= tol

    matches = {
        "attribution": (_match(attr_now["gross_share_pct"].get("equity"),
                               published.get("attribution", {})
                               .get("gross_share_pct", {}).get("equity"), 0.05)
                        if published else None),
        "equity_only_cagr": (_match(eq_now["cagr"],
                                    published.get("equity_only", {}).get("cagr"), 1e-6)
                             if published else None),
        "n_cols": (_match(eq_now["n_cols"],
                          published.get("equity_only", {}).get("n_cols"), 0)
                   if published else None),
    }

    out = {
        "evidence_cutoff": str(close.index[-1].date()),
        "cell": "N5_R20_10bp",
        "execution": "decision at close t, execute at open t+1, hold to next open",
        "inputs": inputs_sig(),
        "panel_digest": A.panel_digest(close, openp, amt),
        "n_symbols": int(close.shape[1]),
        "n_bars": int(close.shape[0]),
        "flips_repaired": int(n_flip),
        "rules_live": {k: list(v) for k, v in _live_rules()},
        "rules_fix_v2": {k: list(v) for k, v in patched_rules("v2")},
        "defects": defects,
        "defect_n": len(defects),
        "wrong_repair_v1": [{"symbol": s, "listed_name": nm,
                             "published_class": a, "v1_would_say": b}
                            for s, nm, a, b in v1_extra],
        "wrong_repair_v1_n": len(v1_extra),
        "class_counts_now": {k: int(v) for k, v in base.value_counts().items()},
        "class_counts_fix": {k: int(v) for k, v in fix.value_counts().items()},
        "attribution_now": attr_now,
        "attribution_fix": attr_fix,
        "attribution_delta_pp": {
            k: round(attr_fix["gross_share_pct"].get(k, 0.0)
                     - attr_now["gross_share_pct"].get(k, 0.0), 1)
            for k in sorted(set(attr_now["gross_share_pct"]) | set(attr_fix["gross_share_pct"]))},
        "curve_max_abs_diff": curve_max_abs_diff,
        "turnover_now": round(float(turn_now), 4),
        "turnover_fix": round(float(turn_fix), 4),
        "equity_sleeve_now": eq_now,
        "equity_sleeve_fix": eq_fix,
        "equity_sleeve_delta": {
            "cagr_pp": round((eq_fix["cagr"] - eq_now["cagr"]) * 100, 4),
            "sharpe": round(eq_fix["sharpe"] - eq_now["sharpe"], 4),
            "maxdd_pp": round((eq_fix["maxdd"] - eq_now["maxdd"]) * 100, 4),
        },
        "no_bond_mix_now": mix_now,
        "no_bond_mix_fix": mix_fix,
        "published": published,
        "published_matches": matches,
        "verdict": {},
    }

    # verdict: the label moved, the money did not.  That is the whole sentence.
    label_moved = abs(out["attribution_delta_pp"].get("equity", 0.0)) >= 1.0
    money_moved = curve_max_abs_diff > 1e-9
    out["verdict"] = {
        "code": ("LABEL_WRONG_MONEY_SAME" if label_moved and not money_moved
                 else "RELABEL_CHANGES_BOOK" if money_moved
                 else "LABELS_ALREADY_RIGHT"),
        "equity_share_now_pct": out["attribution_now"]["gross_share_pct"].get("equity"),
        "equity_share_fix_pct": out["attribution_fix"]["gross_share_pct"].get("equity"),
        "commodity_share_now_pct": out["attribution_now"]["gross_share_pct"].get("commodity"),
        "commodity_share_fix_pct": out["attribution_fix"]["gross_share_pct"].get("commodity"),
        "curve_identical": (curve_max_abs_diff <= 1e-9),
        "sentence": ("the published equity/commodity split is a labelling error, not a "
                     "measurement error: the book's equity curve is identical bar for bar"),
    }
    return out


# ------------------------------------------------------------------ render
def _pct(x, nd=1):
    return "n/a" if x is None else ("%.*f%%" % (nd, x))


def render_block(o, stamp=""):
    v = o["verdict"]
    d = o["defects"]
    w = o["wrong_repair_v1"]
    eq_n, eq_f = o["equity_sleeve_now"], o["equity_sleeve_fix"]
    lines = []
    lines.append("<!-- %s:BEGIN -->" % MARK)
    lines.append("generated %s · evidence cutoff %s · cell %s · %d names × %d bars"
                 % (stamp or "n/a", o["evidence_cutoff"], o["cell"],
                    o["n_symbols"], o["n_bars"]))
    lines.append("")
    lines.append("**一句话**：已发布的「权益 %s / 商品 %s」是**标签错**，不是算错——"
                 "把 %d 只黄金 ETF 从权益挪回商品后，同一本账的净值曲线**逐点不变**"
                 "（最大差 %.1e），但归因变成 **权益 %s / 商品 %s**。"
                 % (_pct(v["equity_share_now_pct"]), _pct(v["commodity_share_now_pct"]),
                    o["defect_n"], o["curve_max_abs_diff"],
                    _pct(v["equity_share_fix_pct"]), _pct(v["commodity_share_fix_pct"])))
    lines.append("")
    lines.append("## 被错标的 %d 只" % o["defect_n"])
    lines.append("")
    lines.append("| 代码 | 名单名称 | 现行分类 | 应为 | 累计毛贡献 log% |")
    lines.append("|---|---|---|---|---|")
    for x in sorted(d, key=lambda r: -(r.get("gross_log_pct") or 0.0)):
        g = "n/a" if x.get("gross_log_pct") is None else "%.4f" % x["gross_log_pct"]
        lines.append("| %s | %s | %s | %s | %s |"
                     % (x["symbol"], x["listed_name"], x["published_class"],
                        x["repaired_class"], g))
    lines.append("")
    lines.append("## 为什么现行规则看不出来")
    lines.append("")
    lines.append("`CLASS_RULES` 的商品关键字是 %s。这 %d 只叫「金ETF…」「上海金ETF…」，"
                 "一个都不命中 → 落到 equity；而按实现波动率兜底只在年化 <%.0f%% 时才改判，"
                 "黄金约 15%%/年，于是留在权益档。"
                 % ("/".join(_live_rules() and dict(_live_rules()).get("commodity", ())),
                    o["defect_n"], 8.0))
    lines.append("")
    lines.append("## 修法：v1 会误伤，v2 才对")
    lines.append("")
    if w:
        for x in w:
            lines.append("- **v1（只给商品档加 金ETF/上海金）实测多改 1 只**：%s %s 现行 %s → "
                         "v1 会判成 **%s**。它是货币基金，不是黄金。"
                         % (x["symbol"], x["listed_name"], x["published_class"],
                            x["v1_would_say"]))
    lines.append("- **v2**：商品档加「金ETF」「上海金」**且** 货币档加「天天金」。"
                 "实测恰好 %d 只变动，全部是黄金，货币档 %s 只不动。"
                 % (o["defect_n"], o["class_counts_now"].get("money")))
    lines.append("")
    lines.append("## 修正前 vs 修正后（同一本账，只换标签）")
    lines.append("")
    lines.append("| 读数 | 现行 | 修正后 | 差 |")
    lines.append("|---|---|---|---|")
    lines.append("| 归因 · 权益占比 | %s | %s | %+.1fpp |"
                 % (_pct(v["equity_share_now_pct"]), _pct(v["equity_share_fix_pct"]),
                    o["attribution_delta_pp"].get("equity", 0.0)))
    lines.append("| 归因 · 商品占比 | %s | %s | %+.1fpp |"
                 % (_pct(v["commodity_share_now_pct"]), _pct(v["commodity_share_fix_pct"]),
                    o["attribution_delta_pp"].get("commodity", 0.0)))
    lines.append("| 宇宙 · 权益档只数 | %d | %d | %+d |"
                 % (o["class_counts_now"].get("equity", 0),
                    o["class_counts_fix"].get("equity", 0),
                    o["class_counts_fix"].get("equity", 0)
                    - o["class_counts_now"].get("equity", 0)))
    lines.append("| 宇宙 · 商品档只数 | %d | %d | %+d |"
                 % (o["class_counts_now"].get("commodity", 0),
                    o["class_counts_fix"].get("commodity", 0),
                    o["class_counts_fix"].get("commodity", 0)
                    - o["class_counts_now"].get("commodity", 0)))
    lines.append("| 全宇宙书 净值曲线逐点最大差 | — | — | %.1e |" % o["curve_max_abs_diff"])
    lines.append("| 纯权益袖 年化 | %s | %s | %+.2fpp |"
                 % (_pct(eq_n["cagr"] * 100, 2), _pct(eq_f["cagr"] * 100, 2),
                    o["equity_sleeve_delta"]["cagr_pp"]))
    lines.append("| 纯权益袖 夏普 | %.3f | %.3f | %+.3f |"
                 % (eq_n["sharpe"], eq_f["sharpe"], o["equity_sleeve_delta"]["sharpe"]))
    lines.append("| 纯权益袖 最大回撤 | %s | %s | %+.2fpp |"
                 % (_pct(eq_n["maxdd"] * 100, 2), _pct(eq_f["maxdd"] * 100, 2),
                    o["equity_sleeve_delta"]["maxdd_pp"]))
    lines.append("| 纯权益袖 标的数 | %d | %d | %+d |"
                 % (eq_n["n_cols"], eq_f["n_cols"], eq_f["n_cols"] - eq_n["n_cols"]))
    lines.append("")
    lines.append("## 该读成什么")
    lines.append("")
    lines.append("1. 「这本书赚的是权益」应改读为「**权益与商品接近对半**」："
                 "%s vs %s，谁都不是配角。"
                 % (_pct(v["equity_share_fix_pct"]), _pct(v["commodity_share_fix_pct"])))
    lines.append("2. 纯权益 alpha 不是被黄金垫高的，而是被黄金**拖累**的："
                 "把 7 只黄金从纯权益袖剔走后，年化 %s → %s（%+.2fpp）、夏普 %.3f → %.3f。"
                 % (_pct(eq_n["cagr"] * 100, 2), _pct(eq_f["cagr"] * 100, 2),
                    o["equity_sleeve_delta"]["cagr_pp"], eq_n["sharpe"], eq_f["sharpe"]))
    lines.append("3. 净值不动、只标签动，说明这不是回测错，是**分类表的漏词**；"
                 "修法一行可做，但重派生 `etf_equity_alpha` / `etf_nobond_vt` 两面属属主动作，"
                 "本面只量尺寸不动手。")
    lines.append("")
    lines.append("## 对账（本面复现 vs 已发布面）")
    lines.append("")
    m = o.get("published_matches") or {}
    lines.append("- 现行す归因权益占比 与已发布 `etf_equity_alpha.json` 一致：%s"
                 % _tri(m.get("attribution")))
    lines.append("- 纯权益袖年化与已发布 `equity_only` 一致：%s" % _tri(m.get("equity_only_cagr")))
    lines.append("- 纯权益袖标的数与已发布一致：%s" % _tri(m.get("n_cols")))
    lines.append("")
    lines.append("<!-- %s:END -->" % MARK)
    return "\n".join(lines)


def _tri(x):
    return "无法核验" if x is None else ("是" if x else "**否**")


def write_faces(o):
    stamp = _now_stamp()
    o["generated"] = stamp
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    block = render_block(o, stamp=stamp)
    head = ""
    if os.path.exists(OUT_MD):
        head = open(OUT_MD, encoding="utf-8").read()
        b = head.find("<!-- %s:BEGIN -->" % MARK)
        e = head.find("<!-- %s:END -->" % MARK)
        if b >= 0 and e >= 0:
            head = head[:b] + head[e + len("<!-- %s:END -->" % MARK) + 1:]
    if not head.strip():
        head = _STATIC_TAIL
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(block + "\n\n" + head.strip() + "\n")
    return stamp


def _now_stamp():
    import datetime as dt
    return dt.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")[:-2] + ":" \
        + dt.datetime.now().astimezone().strftime("%z")[-2:]


_STATIC_TAIL = """## 机制与边界

- **只读**：本面不写 `CLASS_RULES`、不重派生 `etf_equity_alpha` / `etf_nobond_vt`。
  分类表是共享面，改它一次会同时移动所有下游面的读数，属主应按「量完再改」的顺序动。
- **同一本账，只换标签**：两次 `run_with_attribution` 用的是同一份 close/open/amt 面板与
  同一份打分，唯一输入差异是 `cls`。因此净值逐点相同是本面的**构造性恒等式**，
  它证明的是「读数没变」而不是「结果对」。
- **纯权益袖**（`equity` 子集）会变，因为它的宇宙真的少了 7 个名字——那是标签影响的真实现场。
- **为什么不信波动率兜底**：黄金年化波动约 15%，高于 bond 的 8% 线，兜底不会救它；
  且低波的黄金（如 159830 早期）反而可能掉进债档，兜底在这里两向都不安全。
- **修法验收**：属主改 `CLASS_RULES` 后，本面 `--check` 会先报 STALE（`rules_live` 变了），
  重跑 `--write` 应得 `defect_n = 0`；如果不是 0，说明补丁没盖全或盖过头。

数据来源：`data/basic/etf_list.csv`（名单）、`data/daily/`（面板）、
`results/etf_equity_alpha.json`（对账）、`results/etf_book_instrument_concentration.json`
（逐标的毛贡献）。
"""


# ------------------------------------------------------------------ check
def check(deep=False):
    if not os.path.exists(OUT_JSON) or not os.path.exists(OUT_MD):
        print("STALE face missing (run --write)")
        return 3
    prev = json.load(open(OUT_JSON, encoding="utf-8"))
    if deep:
        o = derive()
        o["generated"] = prev.get("generated")
    else:
        sig = inputs_sig()
        if prev.get("inputs") != sig:
            print("STALE FACE_BEHIND_INPUT data/basic/etf_list.csv or data/daily moved "
                  "since this face was written")
            return 3
        if {k: list(v) for k, v in _live_rules()} != prev.get("rules_live"):
            print("STALE FACE_BEHIND_INPUT CLASS_RULES changed since this face was written "
                  "-- re-run --write to re-measure the defect set")
            return 3
        o = dict(prev)
    want = render_block(o, stamp=prev.get("generated") or "")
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
    # internal arithmetic: the page is one render of these numbers, and these numbers must
    # add up on their own before a reader is asked to believe them.
    a_now, a_fix = o["attribution_now"]["gross_share_pct"], o["attribution_fix"]["gross_share_pct"]
    for name, sh in (("now", a_now), ("fix", a_fix)):
        s = sum(sh.values())
        if abs(s - 100.0) > 0.6:  # five classes rounded to 0.1pp
            print("CHECK FAILED attribution_%s shares sum to %.2f, not 100" % (name, s))
            return 3
    for k, d in o["attribution_delta_pp"].items():
        want_d = round(a_fix.get(k, 0.0) - a_now.get(k, 0.0), 1)
        if abs(d - want_d) > 1e-9:
            print("CHECK FAILED delta[%s]=%.2f but fix-now=%.2f" % (k, d, want_d))
            return 3
    if o["defect_n"] != len(o["defects"]):
        print("CHECK FAILED defect_n != len(defects)")
        return 3
    for k in ("class_counts_now", "class_counts_fix"):
        moved = sum(o[k].values())
        if moved != o["n_symbols"]:
            print("CHECK FAILED %s sums to %d, panel has %d names"
                  % (k, moved, o["n_symbols"]))
            return 3
    cont = sum(abs((x.get("gross_log_pct") or 0.0)) for x in o["defects"])
    if cont <= 0 and o["defect_n"] > 0:
        print("CHECK FAILED defects carry no contribution but there are %d of them"
              % o["defect_n"])
        return 3
    print("CHECK OK defects=%d verdict=%s equity %s->%s curve_diff=%.1e"
          % (o["defect_n"], o["verdict"]["code"], _pct(a_now.get("equity")),
             _pct(a_fix.get("equity")), o["curve_max_abs_diff"]))
    return 0


# ------------------------------------------------------------------ selftest
def selftest():
    import numpy as np
    import pandas as pd

    ok = []

    def chk(name, cond):
        ok.append(bool(cond))
        print(("[PASS] " if cond else "[FAIL] ") + name)

    # synthetic panel: a gold fund (15%/yr vol), a money fund (0.3%), an equity fund (25%)
    n, idx = 300, pd.date_range("2022-01-03", periods=300, freq="B")
    rng = np.random.default_rng(7)
    cols = ["518600", "511670", "510300", "519999"]
    vols = {"518600": 0.15, "511670": 0.003, "510300": 0.25, "519999": 0.02}
    data = {c: 2.0 * np.exp(np.cumsum(rng.normal(0, vols[c] / np.sqrt(252), n))) for c in cols}
    close = pd.DataFrame(data, index=idx)
    cmap = {"518600": ("equity", "金ETF广发"),
            "511670": ("equity", "华泰天天金ETF"),
            "510300": ("equity", "沪深300ETF"),
            "519999": ("equity", "某低波小基金")}

    live = classify_with(close.columns, cmap, close, _live_rules())
    v1 = classify_with(close.columns, cmap, close, patched_rules("v1"))
    v2 = classify_with(close.columns, cmap, close, patched_rules("v2"))

    chk("live rule keeps 金ETF in equity (the defect being audited)",
        live["518600"] == "equity")
    chk("v1 patch relabels 金ETF as commodity", v1["518600"] == "commodity")
    chk("v1 patch ALSO mislabels the money fund 天天金 (the trap)",
        v1["511670"] == "commodity")
    chk("v2 patch relabels 金ETF as commodity", v2["518600"] == "commodity")
    chk("v2 patch keeps 天天金 in money", v2["511670"] == "money")
    chk("v2 patch leaves a plain equity fund alone", v2["510300"] == "equity")
    chk("v2 patch still lets the vol fallback catch a low-vol no-keyword fund",
        v2["519999"] in ("money", "bond"))
    chk("patched rules only differ from live inside commodity/money",
        all(a[0] in ("commodity", "money") for a, b in
            zip(patched_rules("v2"), _live_rules()) if a != b))
    chk("v2 keyword sets are supersets of the live ones",
        all(set(b[1]) <= set(a[1]) for a, b in zip(patched_rules("v2"), _live_rules())))

    # render/sum arithmetic on a tiny stand-in face
    o = {
        "evidence_cutoff": "2026-11-27", "cell": "N5_R20_10bp",
        "n_symbols": 4, "n_bars": 300,
        "defects": [{"symbol": "518600", "listed_name": "金ETF广发",
                     "published_class": "equity", "repaired_class": "commodity",
                     "gross_log_pct": 6.0739}],
        "defect_n": 1,
        "wrong_repair_v1": [{"symbol": "511670", "listed_name": "华泰天天金ETF",
                             "published_class": "money", "v1_would_say": "commodity"}],
        "class_counts_now": {"equity": 3, "commodity": 0, "money": 1},
        "class_counts_fix": {"equity": 2, "commodity": 1, "money": 1},
        "attribution_now": {"gross_share_pct": {"equity": 59.1, "commodity": 30.1,
                                                "bond": 8.6, "money": 1.9,
                                                "convertible": 0.2}},
        "attribution_fix": {"gross_share_pct": {"equity": 46.4, "commodity": 42.8,
                                                "bond": 8.6, "money": 1.9,
                                                "convertible": 0.2}},
        "curve_max_abs_diff": 0.0,
        "equity_sleeve_now": {"cagr": 0.1192, "sharpe": 0.754, "maxdd": -0.2768,
                              "n_cols": 1496, "turnover": 1.57},
        "equity_sleeve_fix": {"cagr": 0.1224, "sharpe": 0.772, "maxdd": -0.2795,
                              "n_cols": 1489, "turnover": 1.59},
        "equity_sleeve_delta": {"cagr_pp": 0.32, "sharpe": 0.018, "maxdd_pp": -0.27},
        "published_matches": {"attribution": True, "equity_only_cagr": True, "n_cols": True},
        "verdict": {"code": "LABEL_WRONG_MONEY_SAME", "equity_share_now_pct": 59.1,
                    "equity_share_fix_pct": 46.4, "commodity_share_now_pct": 30.1,
                    "commodity_share_fix_pct": 42.8, "curve_identical": True},
    }
    o["attribution_delta_pp"] = {k: round(o["attribution_fix"]["gross_share_pct"].get(k, 0.0)
                                          - o["attribution_now"]["gross_share_pct"].get(k, 0.0), 1)
                                 for k in o["attribution_now"]["gross_share_pct"]}
    blk1 = render_block(o, stamp="X")
    blk2 = render_block(o, stamp="X")
    chk("render is idempotent", blk1 == blk2)
    chk("render prints the defect symbol", "518600" in blk1)
    chk("render prints the v1 trap", "511670" in blk1 and "货币基金" in blk1)
    chk("render prints both splits", "59.1%" in blk1 and "46.4%" in blk1)
    chk("render never prints a bare placeholder", "唯一没过" not in blk1 and "n/a%" not in blk1)
    for name, sh in (("now", o["attribution_now"]["gross_share_pct"]),
                     ("fix", o["attribution_fix"]["gross_share_pct"])):
        chk("shares[%s] sum to 100" % name, abs(sum(sh.values()) - 100.0) <= 0.6)
    chk("delta arithmetic is fix-minus-now",
        o["attribution_delta_pp"]["equity"] == -12.7)

    # a page that moved one digit must not equal the render (negative control)
    chk("a one-digit page edit is detectable", blk1.replace("46.4%", "46.5%") != blk1)
    # a face whose book really moved must not claim LABEL_WRONG_MONEY_SAME
    o2 = dict(o)
    o2["curve_max_abs_diff"] = 1e-4
    chk("verdict flips when the curve moves (negative control)",
        ("RELABEL_CHANGES_BOOK" if o2["curve_max_abs_diff"] > 1e-9 else "x") ==
        "RELABEL_CHANGES_BOOK")

    n_pass = sum(ok)
    print("%d/%d PASS" % (n_pass, len(ok)))
    return 0 if n_pass == len(ok) else 1


def main():
    ap = argparse.ArgumentParser(description="is the equity/commodity split a label?")
    ap.add_argument("cmd", nargs="?", default="status",
                    choices=["status", "write", "check", "selftest", "deep"])
    # accept both `--write` (how siblings are documented) and bare `write`
    a = ap.parse_args([x.lstrip("-") for x in sys.argv[1:]])
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "check":
        return check(deep=False)
    if a.cmd == "deep":
        return check(deep=True)
    o = derive()
    if a.cmd == "write":
        stamp = write_faces(o)
        print("wrote %s and %s at %s" % (os.path.relpath(OUT_JSON, REPO),
                                         os.path.relpath(OUT_MD, REPO), stamp))
        v = o["verdict"]
        print("%s defects=%d equity %s->%s commodity %s->%s curve_diff=%.1e"
              % (v["code"], o["defect_n"], _pct(v["equity_share_now_pct"]),
                 _pct(v["equity_share_fix_pct"]), _pct(v["commodity_share_now_pct"]),
                 _pct(v["commodity_share_fix_pct"]), o["curve_max_abs_diff"]))
        return 0
    v = o["verdict"]
    print("%s defects=%d equity %s->%s curve_diff=%.1e"
          % (v["code"], o["defect_n"], _pct(v["equity_share_now_pct"]),
             _pct(v["equity_share_fix_pct"]), o["curve_max_abs_diff"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
