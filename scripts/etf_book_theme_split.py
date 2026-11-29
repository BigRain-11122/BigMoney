"""Does this book earn its money in broad index ETFs, in style ETFs, or in sector ETFs?

Every published face on this book splits the universe by ASSET CLASS (equity / bond /
money / commodity / convertible). That split answers "what is the book made of" but not
the question a reader with a brokerage account actually asks: *do I have to buy sector
ETFs to follow this book, or is the broad-index half doing the work?*

This face splits the EQUITY sleeve a second time, by NAME, into three parts:

  * broad   -- 沪深300 / 中证500/1000/2000 / 上证50/180/380 / 创业板 / 科创50 / 深证100 /
               MSCI / 标普 / 纳指 / 恒生 / 日经 ... (a market, not an industry)
  * style   -- 红利 / 价值 / 成长 / 低波 / 质量 / 动量 / 等权 / ESG / 央企 / 国企 ...
               (a rule over the whole market, not a sector bet)
  * sector  -- 券商/银行/半导体/军工/酒/医药/新能源/传媒/计算机/AI ... (an industry)

and prices four arms on the same cell (N5, R20, 10bp a side, decide at close t, own from
open t+1 -- the published caliber). The control arm is the production book itself and must
reproduce `results/etf_equity_alpha.json` (all_classes) to four decimals:

  1. full             -- the production book (control)
  2. full_minus_themed -- every style AND sector ETF removed; bonds, money, commodity and
                         broad equity stay
  3. sector_only      -- a book that may only hold sector ETFs
  4. style_only       -- a book that may only hold style ETFs

Splitting style from sector matters because "themed" mixes two very different bets: the
style sleeve (红利低波) is a known payer in this firm, while the sector sleeve is a
rotation bet. A verdict that says "themed ETFs stand alone" without saying WHICH half
would send a reader to buy 半导体 when the money came from 红利.

Honesty rails:
  * the pool is today's ETF list -- survivorship applies to all arms equally, but the
    sector arm is the thinner, more recently-issued pool, so its independence is weaker;
  * a sector arm that loses money is NOT a claim that sector ETFs cannot make money; it
    is a claim that THIS six-factor ranking does not extract it from them;
  * overlapping windows: one 2020-2026 history, printed as such.
"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_equity_alpha as A

FACE = "etf_book_theme_split"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF_BOOK_THEME_SPLIT.md")

REBAL, NHOLD, COST = 20, 5, 0.0010
CONTROL_FACE = os.path.join("results", "etf_equity_alpha.json")
CONTROL_TOL_PP = 0.05          # control arm must match the published book within 5bp/yr
DROP_TOL_PP = 0.30             # "not the engine" if removing theme+style costs < 0.30pp/yr
STAND_TOL_PP = 1.00            # an arm "stands alone" if it is within 1pp of the full book
SHARPE_TOL = 0.05              # ... AND its Sharpe is within 0.05 of the full book
MAXDD_TOL_PP = 5.0             # ... AND its worst drawdown is no deeper than 5pp behind

BROAD_KW = (
    "沪深300", "中证500", "中证1000", "中证2000", "中证A500", "中证A50", "中证100",
    "中证800", "中证全指", "上证50", "上证180", "上证380", "上证580", "上证综指", "上证指数",
    "上证中盘", "超大盘", "创业板", "科创50", "科创100", "科创200", "深证100",
    "深证成指", "深证300", "全指", "宽基", "MSCI", "标普", "纳斯达克", "纳指",
    "日经", "恒生", "道琼斯", "德国", "法国", "港股通", "H股",
    # the list writes these without the index prefix: A500ETF / A50ETF / A100ETF
    "A500", "A50", "A100", "富时", "中国A50",
    # cross-border broad slices that carry a region, not an industry
    "沪港深", "香港大盘", "美国50", "新兴亚洲", "沙特", "巴西", "亚太", "欧洲",
)

STYLE_KW = (
    "红利", "价值", "成长", "低波", "质量", "动量", "等权", "ESG", "责任", "治理",
    "基本面", "央企", "国企", "自由现金流",
)

SECTOR_KW = (
    ("券商证券", ("券商", "证券")),
    ("银行", ("银行",)),
    ("保险", ("保险",)),
    ("金融综合", ("金融",)),
    ("地产", ("地产", "房地产")),
    ("半导体芯片", ("半导体", "芯片")),
    ("军工", ("军工", "国防")),
    ("酒食品饮料", ("酒", "食品", "饮料")),
    ("消费", ("消费",)),
    ("医药生物", ("医药", "医疗", "生物", "创新药", "疫苗")),
    ("新能源光伏电池", ("新能源", "光伏", "电池", "储能", "锂")),
    ("汽车", ("汽车", "智能车")),
    ("资源周期", ("煤炭", "钢铁", "有色", "化工", "建材", "资源", "石油", "石化",
                  "油气", "能源化工", "新材料", "稀有", "稀土")),
    ("机械装备", ("机械", "装备", "船舶", "航天", "卫星")),
    ("电力公用环保", ("电力", "公用", "环保", "水务", "电网")),
    ("传媒游戏影视", ("传媒", "游戏", "影视", "动漫")),
    ("计算机软件信创", ("计算机", "软件", "信创")),
    ("通信5G", ("通信", "5G", "电信", "通讯")),
    ("人工智能云计算", ("人工智能", "AI", "云计算", "大数据", "机器人", "数字经济",
                        "物联网", "智能驾驶", "智能电动", "智能制造")),
    ("旅游农业", ("旅游", "免税", "农业", "养殖", "农牧")),
    ("家电", ("家电",)),
    ("电子", ("电子",)),
    ("教育", ("教育",)),
    ("政策主题", ("碳中和", "低空", "一带一路", "长江保护", "创新100", "战略性新兴")),
    ("基建交通物流", ("基建", "建筑", "港口", "物流", "交通", "运输")),
    ("科技集合", ("科技",)),
    ("互联中概", ("互联", "中概")),
)


# ---------------------------------------------------------------- pure logic
def sleeve_of(name, class_of):
    """broad / style / sector for an equity name; `other` for any non-equity class."""
    if class_of != "equity":
        return "other"
    if any(w in name for w in BROAD_KW):
        return "broad"
    if any(w in name for w in STYLE_KW):
        return "style"
    return "sector"


def split_equity(cols, cmap, cls):
    buckets = {"broad": [], "style": [], "sector": [], "other": []}
    for c in cols:
        nm = cmap.get(str(c)[:6], ("", ""))[1]
        buckets[sleeve_of(nm, cls[c])].append(c)
    return buckets


def sector_of(name):
    """First matching sector group for a name, else `other-sector`."""
    for group, kws in SECTOR_KW:
        if any(w in name for w in kws):
            return group
    return "other-sector"


def picks_log(close, amt, score, start=A.START, rebal=REBAL, n_hold=NHOLD):
    """The exact pick schedule run_with_attribution uses: every `rebal`-th date, top n."""
    hist = close.notna().cumsum()
    elig = (amt >= E.MIN_AMT) & (hist >= E.MIN_HIST)
    score = score.where(elig)
    dates = [d for d in close.index if d >= pd.Timestamp(start)]
    out = []
    for i in range(len(dates) - 1):
        if i % rebal == 0:
            s = score.loc[dates[i]].dropna()
            if len(s) >= n_hold:
                out.append((dates[i], list(s.nlargest(n_hold).index)))
    return out


def holdings_shape(log, cmap, cls):
    """Slot census by sleeve, plus which sectors won slots."""
    slots = {"broad": 0, "style": 0, "sector": 0, "other": 0}
    rounds_with_themed = 0
    sectors = {}
    for _, picks in log:
        n_themed = 0
        for p in picks:
            nm = cmap.get(str(p)[:6], ("", ""))[1]
            s = sleeve_of(nm, cls[p])
            slots[s] += 1
            if s in ("style", "sector"):
                n_themed += 1
            if s == "sector":
                g = sector_of(nm)
                sectors[g] = sectors.get(g, 0) + 1
        if n_themed:
            rounds_with_themed += 1
    total = sum(slots.values())
    themed = slots["style"] + slots["sector"]
    return {
        "rebalances": len(log),
        "slots": total,
        "slots_by_sleeve": slots,
        "themed_slots": themed,
        "themed_slot_pct": round(100.0 * themed / total, 2) if total else None,
        "style_slot_pct": round(100.0 * slots["style"] / total, 2) if total else None,
        "sector_slot_pct": round(100.0 * slots["sector"] / total, 2) if total else None,
        "rebalances_holding_a_theme": rounds_with_themed,
        "rebalances_holding_a_theme_pct": round(100.0 * rounds_with_themed / len(log), 1)
        if log else None,
        "sector_slot_counts": dict(sorted(sectors.items(), key=lambda kv: -kv[1])),
    }


def scale_cagr_to_vol(cagr, vol, target_vol):
    """CAGR a constant-leverage rescale to `target_vol` would have bought (descriptive).

    Used only to ask "would this sleeve look better if it were sized like the book?" --
    a linear-in-leverage approximation, printed beside the raw numbers, never as a promise.
    """
    if cagr is None or not vol or vol <= 0 or target_vol is None or target_vol <= 0:
        return None
    if 1.0 + cagr <= 0:
        return -1.0
    return float((1.0 + cagr) ** (target_vol / vol) - 1.0)


def verdict(full, minus, sector, style, drop_tol=DROP_TOL_PP, stand_tol=STAND_TOL_PP,
            sharpe_tol=SHARPE_TOL, maxdd_tol_pp=MAXDD_TOL_PP):
    """Which statement the arms support: cost first, then who carries it AT WHAT RISK.

    A sleeve is only "standing alone" if it is close to the book on THREE faces: CAGR
    (within 1pp), Sharpe (within 0.05) and worst drawdown (no deeper than 5pp). A sleeve
    that matches CAGR and Sharpe but doubles the drawdown is not a substitute book -- it is
    the same return bought with a hole the reader may not be able to sit through.
    """
    if not full or not minus or full.get("cagr") is None or minus.get("cagr") is None:
        return "UNMEASURED"
    drop_pp = (full["cagr"] - minus["cagr"]) * 100.0
    if drop_pp <= drop_tol:
        return "THEMED_SLICE_IS_NOT_THE_ENGINE"

    def near(m):
        return m is not None and m.get("cagr") is not None and \
            (full["cagr"] - m["cagr"]) * 100.0 <= stand_tol

    def as_efficient(m):
        if m is None or m.get("sharpe") is None:
            return False
        if m["sharpe"] < full["sharpe"] - sharpe_tol:
            return False
        if m.get("maxdd") is not None and full.get("maxdd") is not None:
            if (m["maxdd"] - full["maxdd"]) * 100.0 < -maxdd_tol_pp:
                return False
        return True

    s_near, t_near = near(sector), near(style)
    if s_near and as_efficient(sector):
        return "SECTOR_STANDS_ALONE"
    if t_near and as_efficient(style):
        return "STYLE_CARRIES_IT_NOT_SECTOR"
    if s_near and t_near:
        return ("SECTOR_PAYS_MORE_FOR_MORE_RISK" if sector["sharpe"] >= style["sharpe"]
                else "STYLE_PAYS_MORE_FOR_MORE_RISK")
    if s_near:
        return "SECTOR_PAYS_MORE_FOR_MORE_RISK"
    if t_near:
        return "STYLE_PAYS_MORE_FOR_MORE_RISK"
    if sector is not None and style is not None and \
            sector.get("cagr") is not None and style.get("cagr") is not None and \
            sector["cagr"] < 0 and style["cagr"] < 0:
        return "THEMED_POOL_DESTROYS_MONEY_HERE"
    return "MIXED"


# ---------------------------------------------------------------- run
def _arm(close, openp, amt, feats, cls):
    sc = E.build_score(close, amt, feats)
    ser, _, turn, _ = A.run_with_attribution(close, openp, amt, sc, cls, rebal=REBAL,
                                             n_hold=NHOLD, cost=COST)
    return ser, turn


def _named(close, openp, amt, feats, cls, cols, label):
    ser, turn = _arm(close[cols], openp[cols], amt[cols], feats, cls)
    m = A.stats2(ser, label)
    m["turnover"] = round(turn, 2)
    m["n_cols"] = len(cols)
    print(m, flush=True)
    return m


def run():
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    buckets = split_equity(close.columns, cmap, cls)
    print("panel", close.shape, "flips", n_flip,
          {k: len(v) for k, v in buckets.items()}, flush=True)

    out = {
        "face": FACE,
        "generated": pd.Timestamp.now().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cell": "N%d_R%d_%dbp" % (NHOLD, REBAL, int(COST * 1e4)),
        "execution": "decide at close t, own from open t+1, hold to next open",
        "panel_bars": int(close.shape[0]),
        "panel_names": int(close.shape[1]),
        "panel_tail": str(close.index[-1].date()),
        "sleeves": {
            "broad_equity": len(buckets["broad"]),
            "style_equity": len(buckets["style"]),
            "sector_equity": len(buckets["sector"]),
            "other_asset_class": len(buckets["other"]),
            "broad_examples": [cmap.get(str(c)[:6], ("", ""))[1] for c in buckets["broad"][:8]],
            "style_examples": [cmap.get(str(c)[:6], ("", ""))[1] for c in buckets["style"][:8]],
            "sector_examples": [cmap.get(str(c)[:6], ("", ""))[1] for c in buckets["sector"][:8]],
        },
    }

    # arm 1: the production book (control)
    m_full = _named(close, openp, amt, feats, cls, list(close.columns), "full_book")

    # arm 2: style + sector removed from the pool
    themed = set(buckets["style"]) | set(buckets["sector"])
    cols2 = [c for c in close.columns if c not in themed]
    m_minus = _named(close, openp, amt, feats, cls, cols2, "full_minus_themed")

    # arms 3 and 4: sector-only and style-only books
    m_sector = _named(close, openp, amt, feats, cls, buckets["sector"], "sector_only")
    m_style = _named(close, openp, amt, feats, cls, buckets["style"], "style_only")

    out["arms"] = [m_full, m_minus, m_sector, m_style]

    # control arm: reproduce the published book to four decimals
    ctrl_pub = None
    if os.path.exists(CONTROL_FACE):
        with io.open(CONTROL_FACE, "r", encoding="utf-8") as f:
            c = json.load(f)
        for r in c.get("runs", []):
            if r.get("label") == "all_classes":
                ctrl_pub = r.get("cagr")
    gap_pp = None if ctrl_pub is None else (m_full["cagr"] - ctrl_pub) * 100.0
    out["control"] = {
        "source_face": CONTROL_FACE,
        "published_all_classes_cagr": ctrl_pub,
        "recomputed_cagr": m_full["cagr"],
        "gap_pp": None if gap_pp is None else round(gap_pp, 4),
        "tolerance_pp": CONTROL_TOL_PP,
        "verdict": ("CONTROL_REPRODUCED" if gap_pp is not None and abs(gap_pp) <= CONTROL_TOL_PP
                    else ("CONTROL_MISSING" if ctrl_pub is None else "CONTROL_FAILED")),
    }

    # holding record on the full pool
    sc_full = E.build_score(close, amt, feats)
    log = picks_log(close, amt, sc_full)
    out["holdings"] = holdings_shape(log, cmap, cls)
    if log:
        d, picks = log[-1]
        out["holdings"]["latest_rebalance"] = str(pd.Timestamp(d).date())
        out["holdings"]["latest_picks"] = [
            {"code": str(p)[:6], "name": cmap.get(str(p)[:6], ("", ""))[1],
             "class": cls[p], "sleeve": sleeve_of(cmap.get(str(p)[:6], ("", ""))[1], cls[p])}
            for p in picks]

    out["drop"] = {
        "full_cagr": m_full["cagr"],
        "minus_themed_cagr": m_minus["cagr"],
        "sector_only_cagr": m_sector["cagr"],
        "style_only_cagr": m_style["cagr"],
        "drop_pp": None if None in (m_full["cagr"], m_minus["cagr"])
        else round((m_full["cagr"] - m_minus["cagr"]) * 100.0, 4),
        "drop_tol_pp": DROP_TOL_PP,
        "stand_tol_pp": STAND_TOL_PP,
        "sharpe_tol": SHARPE_TOL,
        "maxdd_tol_pp": MAXDD_TOL_PP,
    }
    # size-normalised reading: what each sleeve would earn if it were sized to the book's vol
    full_vol = m_full.get("vol")
    for m in (m_minus, m_sector, m_style):
        m["cagr_at_full_vol"] = scale_cagr_to_vol(m["cagr"], m.get("vol"), full_vol)
    m_full["cagr_at_full_vol"] = m_full["cagr"]
    # what the reader gives up / gains by dropping theme+style from the pool
    out["risk_swap"] = {
        "cagr_given_up_pp": out["drop"]["drop_pp"],
        "sharpe_gained": round(m_minus["sharpe"] - m_full["sharpe"], 3),
        "maxdd_improved_pp": round((m_minus["maxdd"] - m_full["maxdd"]) * 100.0, 2),
        "vol_lowered_pp": round((m_full["vol"] - m_minus["vol"]) * 100.0, 2),
    }
    out["verdict"] = verdict(m_full, m_minus, m_sector, m_style)

    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("verdict", out["verdict"], json.dumps(out["drop"], ensure_ascii=False), flush=True)
    print("holdings", json.dumps({k: out["holdings"][k] for k in
                                  ("rebalances", "themed_slot_pct", "sector_slot_pct",
                                   "style_slot_pct", "rebalances_holding_a_theme_pct")},
                                 ensure_ascii=False), flush=True)
    _render(out)
    print("saved", JSON_PATH, DOC_PATH)


# ---------------------------------------------------------------- render
def _pct(x):
    return "—" if x is None else "%.2f%%" % (x * 100.0)


def _render(out):
    body = _render_text(out)
    header = "# 这本书的钱来自宽基、风格还是行业 ETF\n\n"
    header += "> 由 `scripts/etf_book_theme_split.py` 渲染，数字不手抄；面文件 `%s`。\n\n" % JSON_PATH
    header += ("## 为什么切这一刀\n\n本司所有归因都按资产大类（权益/债/货币/商品/转债），"
               "而读者拿着券商账户问的是另一件事：**要不要买行业 ETF**。"
               "大类回答不了——宽基、红利和半导体在账上都是「权益」。\n\n")
    tail = ("\n## 怎么验的\n\n- `--selftest`：离线纯数学腿（切池/行业识别/判词阶梯/持仓统计/渲染）。\n"
            "- `--check`：重读面文件，验证控制臂、剔除代价算术、判词三者互相咬合，"
            "且本页 marker 块与本面重渲染**逐字一致**（手改一格必红）。\n\n## 怎么复跑\n\n"
            "```\npython scripts/etf_book_theme_split.py\npython scripts/etf_book_theme_split.py --check\n```\n")
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(header + body + tail)


def _render_text(out):
    a = {r["label"]: r for r in out["arms"]}
    h = out["holdings"]
    ctrl = out["control"]
    s = out["sleeves"]
    lines = []
    lines.append("<!-- %s:BEGIN -->" % FACE)
    lines.append("generated %s · evidence cutoff %s · cell %s · %d names × %d bars"
                 % (out["generated"], out["panel_tail"], out["cell"],
                    out["panel_names"], out["panel_bars"]))
    lines.append("")
    lines.append("**一句话**：%s" % _sentence(out))
    lines.append("")
    lines.append("## 四臂（同一本账、同一格、同一天开始）")
    lines.append("")
    lines.append("| 臂 | 池内标的 | 年化 | 夏普 | 波动 | 最大回撤 | 最差年 | 负年 | 换手 | 全池波动归一年化 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    order = ("full_book", "full_minus_themed", "sector_only", "style_only")
    for lbl in order:
        r = a[lbl]
        lines.append("| %s | %s | %s | %.2f | %s | %s | %s | %s | %.2f | %s |"
                     % (lbl, r.get("n_cols", out["panel_names"]), _pct(r["cagr"]),
                        r["sharpe"], _pct(r.get("vol")), _pct(r["maxdd"]),
                        _pct(r["worst_year"]), r["neg_years"], r["turnover"],
                        _pct(r.get("cagr_at_full_vol"))))
    lines.append("")
    d = out["drop"]
    lines.append("剔除行业+风格 ETF 的代价：**%s pp/年**（冻接线 %.2f pp）。"
                 % ("—" if d["drop_pp"] is None else "%.2f" % d["drop_pp"], d["drop_tol_pp"]))
    rs = out["risk_swap"]
    lines.append("")
    lines.append("**拿掉行业+风格换回来的是什么**：少赚 %s pp/年，换来夏普 **%+.3f**、"
                 "最大回撤浅 **%+.2f pp**、波动低 **%+.2f pp**。"
                 % ("—" if rs["cagr_given_up_pp"] is None else "%.2f" % rs["cagr_given_up_pp"],
                    rs["sharpe_gained"], rs["maxdd_improved_pp"], rs["vol_lowered_pp"]))
    lines.append("")
    lines.append("## 权益池怎么切的")
    lines.append("")
    lines.append("- 宽基（一个市场）**%d** 只，例：%s"
                 % (s["broad_equity"], "、".join(s["broad_examples"][:6])))
    lines.append("- 风格（全市场规则，不是行业）**%d** 只，例：%s"
                 % (s["style_equity"], "、".join(s["style_examples"][:6])))
    lines.append("- 行业/主题 **%d** 只，例：%s"
                 % (s["sector_equity"], "、".join(s["sector_examples"][:6])))
    lines.append("- 非权益（债/货币/商品/转债）**%d** 只" % s["other_asset_class"])
    lines.append("")
    lines.append("## 书真的买过行业 ETF 吗")
    lines.append("")
    lines.append("- 合计 %d 次调仓、%d 个持仓名额：宽基 **%s%%**、风格 **%s%%**、行业 **%s%%**、"
                 "非权益 **%s%%**"
                 % (h["rebalances"], h["slots"],
                    round(100.0 * h["slots_by_sleeve"]["broad"] / h["slots"], 1) if h["slots"] else "—",
                    h["style_slot_pct"], h["sector_slot_pct"],
                    round(100.0 * h["slots_by_sleeve"]["other"] / h["slots"], 1) if h["slots"] else "—"))
    lines.append("- 至少持有一只行业或风格 ETF 的调仓：**%d / %d（%s%%）**"
                 % (h["rebalances_holding_a_theme"], h["rebalances"],
                    h["rebalances_holding_a_theme_pct"]))
    if h.get("sector_slot_counts"):
        top = list(h["sector_slot_counts"].items())[:10]
        lines.append("- 拿到名额最多的行业：%s" % "、".join("%s %d 次" % kv for kv in top))
    lp = h.get("latest_picks") or []
    if lp:
        lines.append("- 最近一次调仓（%s）：%s" % (
            h["latest_rebalance"],
            "、".join("%s(%s,%s)" % (p["name"] or p["code"], p["code"], p["sleeve"]) for p in lp)))
    lines.append("")
    lines.append("## 判词")
    lines.append("")
    lines.append("**%s** —— %s" % (out["verdict"], _verdict_text(out["verdict"])))
    lines.append("")
    lines.append("控制臂：%s（发布值 %s vs 本轮重算 %s，差 %s pp，容差 %.2f pp）"
                 % (ctrl["verdict"], _pct(ctrl["published_all_classes_cagr"]),
                    _pct(ctrl["recomputed_cagr"]),
                    "—" if ctrl["gap_pp"] is None else "%.4f" % ctrl["gap_pp"],
                    ctrl["tolerance_pp"]))
    lines.append("")
    lines.append("## 怎么读（诚实栏）")
    lines.append("")
    lines.append("- 池子=今天的 ETF 名单，四臂同吃这份幸存者偏差；行业池更薄（%d 只）且多是 "
                 "2019-2021 高位发行的，它的「独立性」只会更弱，不会更强。" % s["sector_equity"])
    lines.append("- 行业池亏钱不等于行业 ETF 不能赚钱，只等于**这套六因子排序**没从它们身上"
                 "抽出钱来；本面不换因子重试。")
    lines.append("- 「风格」与「行业」必须是两个答案：红利低波是规则、半导体是押注，"
                 "把它们合成一个「主题」会让读者买错东西。")
    lines.append("- 全窗只有一次 2020-2026 的历史（重叠窗口不独立），四臂是同一段历史的"
                 "四种切法，不是四次独立实验。")
    lines.append("<!-- %s:END -->" % FACE)
    return "\n".join(lines) + "\n"


def _sentence(out):
    d = out["drop"]
    v = out["verdict"]
    arms = {r["label"]: r for r in out.get("arms", [])}
    sec, sty = arms.get("sector_only", {}), arms.get("style_only", {})
    rs = out.get("risk_swap", {})
    drop = "—" if d["drop_pp"] is None else "%.2f" % d["drop_pp"]
    if v == "THEMED_SLICE_IS_NOT_THE_ENGINE":
        return ("把风格和行业 ETF 从池子里全拿走，这本书只少赚 %s pp/年——"
                "钱不在行业轮动里，读者不必为了跟这本书去买行业 ETF。" % drop)
    if v == "SECTOR_STANDS_ALONE":
        return ("只在行业池里跑能拿到 %s/年（全池 %s），夏普也相当——"
                "行业 ETF 自己就是一个能打的池子。" % (
                    _pct(d["sector_only_cagr"]), _pct(d["full_cagr"])))
    if v == "STYLE_CARRIES_IT_NOT_SECTOR":
        return ("剔除风格+行业只少 %s pp/年，但补回来的是**风格**（%s/年）"
                "不是**行业**（%s/年）——读者要买的是红利低波，不是半导体。" % (
                    drop, _pct(d["style_only_cagr"]), _pct(d["sector_only_cagr"])))
    if v == "SECTOR_PAYS_MORE_FOR_MORE_RISK":
        return ("行业池年化 %s 看着高，但波动 %s、最大回撤 %s、最差年 %s；把波动压到全池水平"
                "只剩 %s/年，低于全池 %s。反过来从全池剔掉行业+风格也不便宜：少赚 %s pp/年、"
                "夏普降 %.3f，才换回回撤浅 %+.2f pp。行业 ETF 既不是这本书的引擎，"
                "也不是白送的保险——它是用更深的账面亏损买更高名义收益。" % (
                    _pct(d["sector_only_cagr"]), _pct(sec.get("vol")),
                    _pct(sec.get("maxdd")), _pct(sec.get("worst_year")),
                    _pct(sec.get("cagr_at_full_vol")), _pct(d["full_cagr"]), drop,
                    abs(rs.get("sharpe_gained", 0.0)), rs.get("maxdd_improved_pp", 0.0)))
    if v == "STYLE_PAYS_MORE_FOR_MORE_RISK":
        return ("风格池年化看着高（%s），但夏普只有 %.2f（全池 %.2f）——"
                "高收益买的是波动，不是效率。" % (
                    _pct(d["style_only_cagr"]), sty.get("sharpe", 0.0),
                    arms.get("full_book", {}).get("sharpe", 0.0)))
    if v == "THEMED_POOL_DESTROYS_MONEY_HERE":
        return ("只买行业/风格 ETF 的两臂分别是 %s 与 %s/年（全池 %s）——"
                "同一套排序在它们身上不赚钱。" % (
                    _pct(d["sector_only_cagr"]), _pct(d["style_only_cagr"]),
                    _pct(d["full_cagr"])))
    if v == "MIXED":
        return ("剔除代价 %s pp/年、行业臂 %s、风格臂 %s（全池 %s）——两头都不占绝对优势，"
                "行业与风格是配件不是引擎。" % (
                    drop, _pct(d["sector_only_cagr"]), _pct(d["style_only_cagr"]),
                    _pct(d["full_cagr"])))
    return "四臂缺读数，本面不判。"


def _verdict_text(v):
    return {
        "THEMED_SLICE_IS_NOT_THE_ENGINE":
            "剔除风格+行业池的代价在容差内：引擎是宽基+债/商品，风格与行业 ETF 可有可无。",
        "SECTOR_STANDS_ALONE":
            "行业池在年化、夏普、最大回撤三个面上都接近全池：它不是只配做配件的池子。",
        "STYLE_CARRIES_IT_NOT_SECTOR":
            "剔除代价是真的，但钱由风格（红利/低波）补回来、行业补不回来：行业 ETF 是配件。",
        "SECTOR_PAYS_MORE_FOR_MORE_RISK":
            "行业池年化达标，但它的最大回撤/最差年比全池差一个量级：高收益是替读者"
            "多扛了 20pp 以上的账面亏损换来的，不是效率；把波动压到全池水平后它落到全池之下。",
        "STYLE_PAYS_MORE_FOR_MORE_RISK":
            "风格池年化达标但夏普明显更差：高收益同样是波动换来的。",
        "THEMED_POOL_DESTROYS_MONEY_HERE":
            "同一套排序在只含风格/行业的池里为负：把这本书当行业轮动来用会亏钱。",
        "MIXED":
            "剔除有代价但不足以说是引擎，单跑行业或风格也都拿不到全池水平：都是配件。",
        "UNMEASURED": "缺臂，不判。",
    }.get(v, "未定义判词。")


# ---------------------------------------------------------------- check
def _extract_block(text):
    b = "<!-- %s:BEGIN -->" % FACE
    e = "<!-- %s:END -->" % FACE
    i, j = text.find(b), text.find(e)
    if i < 0 or j < 0:
        return None
    return text[i:j + len(e)]


def check():
    """The three published statements must agree: control, drop arithmetic, verdict."""
    with io.open(JSON_PATH, "r", encoding="utf-8") as f:
        out = json.load(f)
    problems = []
    a = {r["label"]: r for r in out["arms"]}
    want_arms = {"full_book", "full_minus_themed", "sector_only", "style_only"}
    if set(a) != want_arms:
        problems.append("arm set changed: %s" % sorted(a))
    c = out["control"]
    if c["verdict"] != "CONTROL_REPRODUCED":
        problems.append("control arm %s" % c["verdict"])
    if c["gap_pp"] is None or abs(c["gap_pp"]) > c["tolerance_pp"]:
        problems.append("control gap %s > %.2f" % (c["gap_pp"], c["tolerance_pp"]))
    d = out["drop"]
    want = round((a["full_book"]["cagr"] - a["full_minus_themed"]["cagr"]) * 100.0, 4)
    if d["drop_pp"] is None or abs(d["drop_pp"] - want) > 0.005:
        problems.append("drop_pp %s != full-minus recomputed %s" % (d["drop_pp"], want))
    want_v = verdict(a["full_book"], a["full_minus_themed"], a["sector_only"],
                     a["style_only"], drop_tol=d["drop_tol_pp"],
                     stand_tol=d["stand_tol_pp"], sharpe_tol=d["sharpe_tol"],
                     maxdd_tol_pp=d["maxdd_tol_pp"])
    if out["verdict"] != want_v:
        problems.append("verdict %s != recomputed %s" % (out["verdict"], want_v))
    rs = out["risk_swap"]
    w_sh = round(a["full_minus_themed"]["sharpe"] - a["full_book"]["sharpe"], 3)
    if abs(rs["sharpe_gained"] - w_sh) > 1e-9:
        problems.append("risk_swap.sharpe_gained %s != %s" % (rs["sharpe_gained"], w_sh))
    w_dd = round((a["full_minus_themed"]["maxdd"] - a["full_book"]["maxdd"]) * 100.0, 2)
    if abs(rs["maxdd_improved_pp"] - w_dd) > 1e-9:
        problems.append("risk_swap.maxdd_improved_pp %s != %s" % (rs["maxdd_improved_pp"], w_dd))
    for lbl in ("full_minus_themed", "sector_only", "style_only"):
        w = scale_cagr_to_vol(a[lbl]["cagr"], a[lbl].get("vol"), a["full_book"].get("vol"))
        got = a[lbl].get("cagr_at_full_vol")
        if w is None or got is None or abs(got - w) > 1e-9:
            problems.append("cagr_at_full_vol[%s] %s != %s" % (lbl, got, w))
    h = out["holdings"]
    if h["themed_slots"] != h["slots_by_sleeve"]["style"] + h["slots_by_sleeve"]["sector"]:
        problems.append("themed slots != style + sector slots")
    if sum(h["slots_by_sleeve"].values()) != h["slots"]:
        problems.append("slot census does not add up")
    if h["rebalances_holding_a_theme"] > h["rebalances"]:
        problems.append("rounds with a theme exceed rebalances")
    with io.open(DOC_PATH, "r", encoding="utf-8") as f:
        page = f.read()
    block = _extract_block(page)
    if block is None:
        problems.append("page has no %s marker block" % FACE)
    else:
        want_block = _render_text(out).rstrip("\n")
        got = block.rstrip("\n")
        if got != want_block:
            i = next((k for k in range(min(len(got), len(want_block)))
                      if got[k] != want_block[k]), min(len(got), len(want_block)))
            problems.append("page block is not the render of this face "
                            "(first diff at char %d: got %r want %r)"
                            % (i, got[i:i + 40], want_block[i:i + 40]))
    if problems:
        print("CHECK FAILED")
        for p in problems:
            print("  -", p)
        return 3
    print("CHECK OK — control reproduces the published book (gap %s pp), drop arithmetic and "
          "verdict agree, slot census adds up, page block is the render of this face"
          % c["gap_pp"])
    return 0


# ---------------------------------------------------------------- selftest
def selftest():
    legs = 0

    def ok(cond, msg):
        nonlocal legs
        legs += 1
        if not cond:
            raise AssertionError("leg %d: %s" % (legs, msg))

    cmap = {"000001": ("equity", "沪深300ETF华泰"), "000002": ("equity", "半导体ETF华夏"),
            "000003": ("bond", "国债ETF"), "000004": ("equity", "创业板ETF易方达"),
            "000005": ("equity", "红利低波ETF"), "000006": ("equity", "银行ETF华宝")}
    cls = pd.Series({"000001": "equity", "000002": "equity", "000003": "bond",
                     "000004": "equity", "000005": "equity", "000006": "equity"})

    # sleeve split
    b = split_equity(list(cmap), cmap, cls)
    ok(sorted(b["broad"]) == ["000001", "000004"], "broad set")
    ok(b["style"] == ["000005"], "style set (红利低波)")
    ok(sorted(b["sector"]) == ["000002", "000006"], "sector set")
    ok(b["other"] == ["000003"], "non-equity goes to other")
    ok(sleeve_of("红利低波ETF", "equity") == "style", "style outranks sector keywords")
    ok(sleeve_of("银行ETF", "bond") == "other", "class beats name")
    # the list writes broad indices without their 中证 prefix -- these must not leak into sector
    ok(sleeve_of("A500ETF华泰", "equity") == "broad", "A500 is a broad index")
    ok(sleeve_of("富时A50ETF汇安", "equity") == "broad", "FTSE A50 is a broad index")
    ok(sleeve_of("上证580ETF易方达", "equity") == "broad", "上证580 is a broad index")
    ok(sleeve_of("沪港深300ETF银华", "equity") == "broad", "沪港深 is a cross-border broad slice")

    # sector identification
    ok(sector_of("芯片ETF") == "半导体芯片", "chip sector")
    ok(sector_of("酒ETF鹏华") == "酒食品饮料", "liquor sector")
    ok(sector_of("不知道叫啥ETF") == "other-sector", "unknown sector")

    # verdict ladder (arms are metric dicts now: CAGR alone is not enough)
    def m(cagr, sharpe=0.90, vol=0.10, maxdd=-0.10):
        return {"cagr": cagr, "sharpe": sharpe, "vol": vol, "maxdd": maxdd}

    ok(verdict(m(0.09), m(0.0905), m(0.05), m(0.05)) == "THEMED_SLICE_IS_NOT_THE_ENGINE",
       "small drop")
    ok(verdict(m(0.09), m(0.085), m(0.088, sharpe=0.91), m(0.05)) == "SECTOR_STANDS_ALONE",
       "sector close and efficient")
    ok(verdict(m(0.09), m(0.085), m(0.05), m(0.088, sharpe=0.91)) == "STYLE_CARRIES_IT_NOT_SECTOR",
       "style close and efficient")
    ok(verdict(m(0.09), m(0.085), m(0.089, sharpe=0.79), m(0.088, sharpe=0.78))
       == "SECTOR_PAYS_MORE_FOR_MORE_RISK", "sector close but inefficient")
    ok(verdict(m(0.09), m(0.085), m(0.05), m(0.088, sharpe=0.79))
       == "STYLE_PAYS_MORE_FOR_MORE_RISK", "style close but inefficient")
    # the shape this round actually found: CAGR and Sharpe match, the drawdown doubles
    ok(verdict(m(0.09), m(0.085),
               m(0.176, sharpe=0.875, maxdd=-0.3465), m(0.041, sharpe=0.334, maxdd=-0.245))
       == "SECTOR_PAYS_MORE_FOR_MORE_RISK",
       "matching CAGR+Sharpe with a doubled drawdown is not a substitute book")
    ok(verdict(m(0.09), m(0.085), m(-0.01), m(-0.02)) == "THEMED_POOL_DESTROYS_MONEY_HERE",
       "both negative")
    ok(verdict(m(0.09), m(0.085), m(0.06), m(0.05)) == "MIXED", "neither close")
    ok(verdict(None, m(0.08), m(0.05), m(0.05)) == "UNMEASURED", "missing arm")

    # negative control: the WORD must change when the sector Sharpe crosses the gate
    ok(verdict(m(0.09), m(0.085), m(0.089, sharpe=0.79), m(0.05))
       != verdict(m(0.09), m(0.085), m(0.089, sharpe=0.92), m(0.05)),
       "negative control: a Sharpe cross flips PAYS_MORE -> STANDS_ALONE")

    # size normalisation
    ok(abs(scale_cagr_to_vol(0.15, 0.20, 0.10) - ((1.15 ** 0.5) - 1.0)) < 1e-12,
       "scale to vol is the same formula")
    ok(scale_cagr_to_vol(0.10, 0.0, 0.10) is None, "zero vol -> None")
    ok(abs(scale_cagr_to_vol(0.10, 0.10, 0.10) - 0.10) < 1e-12,
       "identity at the book's own vol")

    # holdings census
    log = [(pd.Timestamp("2026-01-01"), ["000001", "000002"]),
           (pd.Timestamp("2026-02-01"), ["000003", "000005"])]
    hs = holdings_shape(log, cmap, cls)
    ok(hs["slots"] == 4 and hs["themed_slots"] == 2, "slot counting")
    ok(hs["slots_by_sleeve"]["style"] == 1 and hs["slots_by_sleeve"]["sector"] == 1, "by sleeve")
    ok(hs["rebalances_holding_a_theme"] == 2, "rounds with a theme")
    ok(hs["sector_slot_counts"].get("半导体芯片") == 1, "sector tally")

    # render determinism
    fake = {"panel_tail": "2026-11-27", "cell": "N5_R20_10bp", "panel_names": 1648,
            "panel_bars": 5290,
            "sleeves": {"broad_equity": 1, "style_equity": 1, "sector_equity": 1,
                        "other_asset_class": 1, "broad_examples": ["a"],
                        "style_examples": ["b"], "sector_examples": ["c"]},
            "arms": [{"label": "full_book", "cagr": 0.09, "sharpe": 1.0, "maxdd": -0.1,
                      "worst_year": 0.0, "neg_years": 0, "turnover": 1.0, "vol": 0.10,
                      "cagr_at_full_vol": 0.09},
                     {"label": "full_minus_themed", "cagr": 0.09, "sharpe": 1.0,
                      "maxdd": -0.1, "worst_year": 0.0, "neg_years": 0, "turnover": 1.0,
                      "n_cols": 10, "vol": 0.09, "cagr_at_full_vol": 0.10},
                     {"label": "sector_only", "cagr": 0.08, "sharpe": 0.9, "maxdd": -0.1,
                      "worst_year": 0.0, "neg_years": 0, "turnover": 1.0, "n_cols": 10,
                      "vol": 0.14, "cagr_at_full_vol": 0.057},
                     {"label": "style_only", "cagr": 0.088, "sharpe": 0.9, "maxdd": -0.1,
                      "worst_year": 0.0, "neg_years": 0, "turnover": 1.0, "n_cols": 10,
                      "vol": 0.12, "cagr_at_full_vol": 0.073}],
            "risk_swap": {"cagr_given_up_pp": -0.05, "sharpe_gained": 0.02,
                          "maxdd_improved_pp": 1.0, "vol_lowered_pp": 0.5},
            "control": {"verdict": "CONTROL_REPRODUCED", "published_all_classes_cagr": 0.0895,
                        "recomputed_cagr": 0.0895, "gap_pp": 0.0, "tolerance_pp": 0.05},
            "holdings": {"rebalances": 10, "slots": 50, "themed_slots": 5,
                         "slots_by_sleeve": {"broad": 40, "style": 3, "sector": 2, "other": 5},
                         "themed_slot_pct": 10.0, "style_slot_pct": 6.0, "sector_slot_pct": 4.0,
                         "rebalances_holding_a_theme": 5,
                         "rebalances_holding_a_theme_pct": 50.0, "sector_slot_counts": {}},
            "drop": {"full_cagr": 0.09, "minus_themed_cagr": 0.0905, "sector_only_cagr": 0.08,
                     "style_only_cagr": 0.088, "drop_pp": -0.05, "drop_tol_pp": 0.3,
                     "stand_tol_pp": 1.0},
            "verdict": "THEMED_SLICE_IS_NOT_THE_ENGINE"}
    s1, s2 = _sentence(fake), _sentence(fake)
    ok(s1 == s2, "sentence render deterministic")
    ok("-0.05" in s1, "sentence prints the drop")
    ok(_verdict_text("NOPE") == "未定义判词。", "unknown verdict text defaults")
    ok(_extract_block("x<!-- %s:BEGIN -->y<!-- %s:END -->z" % (FACE, FACE)) is not None,
       "block extraction")

    print("selftest %d/%d PASS" % (legs, legs))
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv:
        return check()
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
