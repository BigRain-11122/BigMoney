"""Does spreading the frozen basis-timing rule across the four index futures
pay more per unit of risk than holding the best single leg?

Why this exists
---------------
r2393 (`scripts/paper_basis_timing_net.py`) priced the *holder* leg of the
frozen basis-timing rule one product at a time: IC earns +3.05%/yr with a
0.268 Sharpe and a -27.66% drawdown, IM +1.01% with 0.146 and -31.89%. Both
are thin per-unit-of-risk readings. The natural next question is not "is there
carry" (that is `results/idx_fut_basis.json`, verdict OPEN) and not "what does
the holder earn" (that is the r2393 face) but:

    if the four contracts are timed with the same rule and held as one equal
    basket, does the basket earn more per unit of risk than the best single
    leg -- or does the index beta just average out into a weaker book?

Three things this face refuses to do
------------------------------------
1. Compare across windows. IM listed 2022-07-22; IF/IC/IH go back to 2017. Every
   arm here is priced on the *common* window (the IM window), so the 9-year IC
   reading is never put next to a 4-year basket reading.
2. Judge the basket against a single leg alone. An equal basket of CSI300 +
   CSI500 + SSE50 + CSI1000 is *by construction* a broad-index book, so it must
   also be measured against the same equal-weighted index buy-and-hold. If the
   basket only beats a single leg but loses to plain beta, the spread gained is
   beta, not carry.
3. Change the frozen rule. Same 250-day percentile, same clamp((80-pct)/60,0,1),
   same 1.5bp per side, same causal ordering (`prev_w` prices today's return) --
   all imported from `paper_basis_timing`, and the per-leg replay is imported
   from `paper_basis_timing_net.replay`, not re-implemented.

What it writes
  results/basis_timing_basket/BASKET.json   per-arm readings + leg correlations
  research/BASIS-TIMING-BASKET.md           reader page (rendered block checked)

`check` re-derives every printed arm from the legs and compares both the face
and the rendered block verbatim; a byte of drift is rc3. Arms that cannot reach
20 bars print null rather than a number.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import paper_basis_timing as pbt  # noqa: E402
import paper_basis_timing_net as nb  # noqa: E402

OUT_DIR = os.path.join(bc.RESULTS, "basis_timing_basket")
FACE = os.path.join(OUT_DIR, "BASKET.json")
PAGE = os.path.join(bc.RESEARCH, "BASIS-TIMING-BASKET.md")
BEGIN = "<!-- BASKET-BLOCK:BEGIN -->"
END = "<!-- BASKET-BLOCK:END -->"

CODES = ("IF", "IC", "IH", "IM")
TWO = ("IC", "IM")
SHARPE_MARGIN = 0.15      # this face's own bar, NOT inherited from any codex
MIN_BARS = 20


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def load_legs(codes):
    """Per-leg holder rows, keyed by date. Same replay as the r2393 face."""
    legs = {}
    for code in codes:
        dates, fut, idx = pbt.series(code)
        if len(dates) < 100:
            continue
        rows = nb.replay(dates, fut, idx, pbt.weight_for)
        legs[code] = {r["date"]: r for r in rows}
    return legs


def common_dates(legs, codes):
    sets = [set(legs[c]) for c in codes if c in legs]
    if not sets:
        return []
    return sorted(set.intersection(*sets))


def stats(dates, rets, weights=None):
    """Annualised / Sharpe / drawdown on a daily return series."""
    rets = np.asarray(rets, float)
    if len(rets) < MIN_BARS:
        return {"days": len(rets), "first": dates[0] if dates else None,
                "last": dates[-1] if dates else None,
                "cum_pct": None, "ann_pct": None, "sharpe": None,
                "max_drawdown_pct": None, "avg_weight": None,
                "days_in_market": None, "years_pct": {}}
    curve = np.concatenate([[1.0], np.cumprod(1.0 + rets)])
    peak = np.maximum.accumulate(curve)
    dd = float(np.min(curve / peak - 1.0))
    nav = float(curve[-1])
    sd = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
    sharpe = float(np.mean(rets) / sd * np.sqrt(bc.TRADING_DAYS)) if sd > 0 else None
    years = {}
    for d, r in zip(dates, rets):
        years[d[:4]] = years.get(d[:4], 0.0) + float(r)
    w = None if weights is None else np.asarray(weights, float)
    return {
        "days": len(rets),
        "first": dates[0],
        "last": dates[-1],
        "cum_pct": round((nav - 1.0) * 100, 3),
        "ann_pct": round((nav ** (bc.TRADING_DAYS / len(rets)) - 1.0) * 100, 2),
        "sharpe": None if sharpe is None else round(sharpe, 3),
        "max_drawdown_pct": round(dd * 100, 2),
        "avg_weight": None if w is None else round(float(w.mean()), 4),
        "days_in_market": None if w is None else int((w > 0).sum()),
        "years_pct": {y: round(v * 100, 2) for y, v in sorted(years.items())},
    }


def basket(legs, codes, dates, field, shares=None):
    """Equal-weighted basket of one field across `codes`, priced on `dates`."""
    shares = shares or {c: 1.0 / len(codes) for c in codes}
    rets, ws = [], []
    for d in dates:
        r = 0.0
        w = 0.0
        for c in codes:
            row = legs[c].get(d)
            if row is None:
                continue
            r += shares[c] * (row["net"] if field == "net" else row[field])
            if field == "net":
                w += shares[c] * (row["prev_weight_raw"] or 0.0)
        rets.append(r)
        ws.append(w)
    return rets, ws


def leg_corr(legs, codes, dates):
    """Correlation of the four single-leg *holder* streams on the common window."""
    out = {}
    streams = {}
    for c in codes:
        streams[c] = np.array([legs[c][d]["net"] for d in dates], float)
    for a in codes:
        for b in codes:
            if a >= b:
                continue
            x, y = streams[a], streams[b]
            if len(x) < 3 or x.std() == 0 or y.std() == 0:
                out[f"{a}_{b}"] = None
                continue
            out[f"{a}_{b}"] = round(float(np.corrcoef(x, y)[0, 1]), 3)
    return out


def verdict(arms):
    """Frozen judgement: diversification must not be worse on any of three axes,
    and the basket must still beat plain equal-weight beta (carry, not index).

    Every arm compared here sits on the basket window; the own-window single-leg
    readings exist for reference only and are never used as the yardstick.
    """
    d = arms.get("basket4_timing")
    singles = [arms.get(f"{c}_timing_common") for c in CODES]
    singles = [s for s in singles if s and s.get("sharpe") is not None]
    beta = arms.get("basket4_index")
    if not d or d.get("sharpe") is None or not singles:
        return {"word": "NO_DATA", "why": "not enough bars on the common window"}
    best = max(singles, key=lambda s: s["sharpe"])
    best_code = None
    for c in CODES:
        if arms.get(f"{c}_timing_common") is best:
            best_code = c
    checks = {
        "H1_sharpe": d["sharpe"] > best["sharpe"] + SHARPE_MARGIN,
        "H2_drawdown": abs(d["max_drawdown_pct"]) <= abs(best["max_drawdown_pct"]),
        "H3_annual": d["ann_pct"] >= best["ann_pct"],
    }
    h4 = None
    if beta and beta.get("ann_pct") is not None:
        h4 = d["ann_pct"] > beta["ann_pct"]
    passed = sum(1 for v in checks.values() if v)
    base = {"best_single": best_code, "checks": checks,
            "h4_beats_equal_weight_index": h4,
            "sharpe_margin": SHARPE_MARGIN}
    if passed == 3 and h4:
        return dict(base, word="BASKET_PAYS_AND_BEATS_BETA",
                    why=(f"basket Sharpe {d['sharpe']} vs best single {best['sharpe']} "
                         f"({best_code}), drawdown {d['max_drawdown_pct']}% vs "
                         f"{best['max_drawdown_pct']}%, and it still earns "
                         f"{d['ann_pct']}%/yr against {beta['ann_pct']}%/yr for the same "
                         "equal-weighted index book -- the spread is carry, not beta"))
    if passed == 3:
        return dict(base, word="BASKET_PAYS_ONLY_AGAINST_A_SINGLE_LEG",
                    why=(f"basket clears all three axes against the best single leg "
                         f"({best_code}) but earns {d['ann_pct']}%/yr vs "
                         f"{beta['ann_pct'] if beta else None}%/yr for plain beta -- "
                         "what it gained is index averaging, not basis"))
    if passed == 2:
        return dict(base, word="BASKET_PAYS_2_OF_3",
                    why=f"two of three axes improve and one does not: {checks}")
    if passed == 1:
        return dict(base, word="BASKET_THIN",
                    why=f"only one axis improves: {checks}")
    return dict(base, word="BASKET_DOES_NOT_PAY",
                why=(f"no axis improves against the best single leg ({best_code}): {checks}"))


def build():
    legs = load_legs(CODES)
    codes = [c for c in CODES if c in legs]
    missing = [c for c in CODES if c not in legs]
    dates4 = common_dates(legs, codes)
    dates2 = common_dates(legs, [c for c in TWO if c in legs])
    arms = {}
    for c in codes:
        ds = sorted(legs[c])
        rets = [legs[c][d]["net"] for d in ds]
        ws = [legs[c][d]["prev_weight_raw"] or 0.0 for d in ds]
        # drop the warm-up row (prev_w None) so every arm is priced causally
        keep = [k for k, d in enumerate(ds) if legs[c][d]["prev_weight_raw"] is not None]
        arms[f"{c}_timing"] = stats([ds[k] for k in keep], [rets[k] for k in keep],
                                   [ws[k] for k in keep])
        arms[f"{c}_timing"]["window"] = "own listed window"
        # the same leg, restricted to the basket window -- this is the only
        # version allowed to be compared with the basket (see module docstring)
        ds4 = [d for d in dates4
               if d in legs[c] and legs[c][d]["prev_weight_raw"] is not None]
        arms[f"{c}_timing_common"] = stats(ds4, [legs[c][d]["net"] for d in ds4],
                                          [legs[c][d]["prev_weight_raw"] for d in ds4])
        arms[f"{c}_timing_common"]["window"] = "common window"
    for name, cs in (("basket2_timing", [c for c in TWO if c in legs]),
                     ("basket4_timing", codes)):
        ds = common_dates(legs, cs)
        rets, ws = basket(legs, cs, ds, "net")
        keep = [k for k, d in enumerate(ds)
                if all(legs[c][d]["prev_weight_raw"] is not None for c in cs)]
        arms[name] = stats([ds[k] for k in keep], [rets[k] for k in keep],
                           [ws[k] for k in keep])
        arms[name]["window"] = "common window"
        arms[name]["members"] = cs
    # beta control: same equal shares, index buy-and-hold, no timing
    rets, _ = basket(legs, codes, dates4, "idx_ret")
    arms["basket4_index"] = stats(dates4, rets)
    arms["basket4_index"]["window"] = "common window"
    # always-on control: same equal shares, weight pinned at 1, no turnover
    rets, _ = basket(legs, codes, dates4, "fut_ret")
    arms["basket4_always_on"] = stats(dates4, rets)
    arms["basket4_always_on"]["window"] = "common window"

    # every comparison must sit on the same bars
    for key, val in arms.items():
        if val.get("window") == "common window" and val.get("first") != dates4[0]:
            val["window_note"] = (f"priced from {val.get('first')}, common basket window "
                                  f"starts {dates4[0] if dates4 else None}")
    face = {
        "generated": pbt.now().isoformat(),
        "evidence_cutoff": dates4[-1] if dates4 else None,
        "common_window": {"first": dates4[0] if dates4 else None,
                          "last": dates4[-1] if dates4 else None,
                          "days": len(dates4),
                          "restricted_by": "IM listing 2022-07-22 (shortest leg)"},
        "two_leg_window": {"first": dates2[0] if dates2 else None,
                           "last": dates2[-1] if dates2 else None,
                           "days": len(dates2)},
        "rule": {"window": pbt.WINDOW, "min_obs": pbt.MIN_OBS,
                 "cost_bp_side": pbt.COST_BP_SIDE,
                 "weight": "clamp((80 - pct250)/60, 0, 1) on own basis",
                 "source": "scripts/paper_basis_timing.py (imported, not re-implemented)"},
        "missing_legs": missing,
        "leg_corr_net": leg_corr(legs, codes, dates4),
        "arms": arms,
        "verdict": verdict(arms),
    }
    return face


def _fmt(v, suffix=""):
    return "null" if v is None else f"{v}{suffix}"


def _block(face):
    a = face["arms"]
    cw = face["common_window"]
    v = face["verdict"]
    lines = [BEGIN,
             f"_共同窗口 {cw['first']} → {cw['last']}（{cw['days']} 根 bar，受 {cw['restricted_by']} 限制）_",
             "",
             "| 臂 | 年化 % | 夏普 | 最大回撤 % | 累计 % | 平均权重 | 持仓天 | 窗口 |",
             "|---|---|---|---|---|---|---|---|"]
    order = ["basket4_timing", "basket2_timing", "IF_timing_common", "IC_timing_common",
             "IH_timing_common", "IM_timing_common", "basket4_always_on", "basket4_index"]
    labels = {"basket4_timing": "四腿等权·择时（主）",
              "basket2_timing": "IC+IM 等权·择时",
              "IF_timing_common": "IF 单腿·择时（共同窗口）",
              "IC_timing_common": "IC 单腿·择时（共同窗口）",
              "IH_timing_common": "IH 单腿·择时（共同窗口）",
              "IM_timing_common": "IM 单腿·择时（共同窗口）",
              "basket4_always_on": "四腿等权·常驻（不择时）",
              "basket4_index": "四腿等权·指数买入持有"}
    for k in order:
        st = a.get(k)
        if not st:
            continue
        lines.append("| " + " | ".join([
            labels.get(k, k),
            _fmt(st.get("ann_pct")),
            _fmt(st.get("sharpe")),
            _fmt(st.get("max_drawdown_pct")),
            _fmt(st.get("cum_pct")),
            _fmt(st.get("avg_weight")),
            _fmt(st.get("days_in_market")),
            st.get("window", ""),
        ]) + " |")
    lines += ["",
              f"**判词：`{v['word']}`** — {v['why']}",
              "",
              "判据（本面自定，未从任何既有法典继承：夏普门槛 "
              f"+{SHARPE_MARGIN} 是本面选的，读者可不同意）：",
              f"- H1 夏普：主臂夏普 > 最佳单腿夏普 + {SHARPE_MARGIN} → "
              f"`{v.get('checks', {}).get('H1_sharpe')}`",
              f"- H2 回撤：主臂 |回撤| ≤ 最佳单腿 |回撤| → "
              f"`{v.get('checks', {}).get('H2_drawdown')}`",
              f"- H3 年化：主臂年化 ≥ 最佳单腿年化 → "
              f"`{v.get('checks', {}).get('H3_annual')}`",
              f"- H4（另印）：主臂年化 > 等权指数买入持有 → "
              f"`{v.get('h4_beats_equal_weight_index')}`",
              ""]
    corr = face.get("leg_corr_net") or {}
    if corr:
        lines.append("腿间日收益相关（持有者腿，共同窗口）：")
        lines.append("")
        lines.append("| 对 | 相关 |")
        lines.append("|---|---|")
        for k in sorted(corr):
            lines.append(f"| {k.replace('_', '/')} | {_fmt(corr[k])} |")
        lines.append("")
    # year-by-year on the main arm
    yb = (a.get("basket4_timing") or {}).get("years_pct") or {}
    if yb:
        lines.append("主臂逐年（%）：" + " · ".join(f"{y} {v:+.2f}" for y, v in yb.items()))
        lines.append("")
    own = [k for k in a if k.endswith("_timing") and k not in ("basket4_timing",
                                                               "basket2_timing")]
    if own:
        lines.append("参考（**不可与上表并列比较**，各腿自身上市窗口）：" + " · ".join(
            f"{k[:-7]} {_fmt(a[k].get('ann_pct'))}%/yr·夏普 {_fmt(a[k].get('sharpe'))}"
            for k in sorted(own)))
        lines.append("")
    lines.append(END)
    return "\n".join(lines)


def render(face):
    intro = """# 四股指期货基差择时：分散到底加不加钱

> 冻结规则来自 `scripts/paper_basis_timing.py`（250 日分位、`clamp((80-pct)/60,0,1)`、
> 1.5bp/边），单腿持有者腿来自 `scripts/paper_basis_timing_net.py`（r2393）。
> 本面只回答一个新问题：**同一规则摊到四个合约上等权持有，比最好那条单腿更值不值？**

## 一、先回答「值不值」的三句话

1. 四腿的指数不同（沪深300 / 中证500 / 上证50 / 中证1000），所以四腿等权**本身就是宽基分散**——
   它天然会比单腿夏普好看，这句好看里有多少是 carry、多少是 beta，必须用同权重指数买入持有对账。
2. IM 2022-07-22 才上市，所以四腿共同窗口只有约 4.3 年；IF/IC/IH 的九年读数**不能**与它并排比较。
   本面所有交叉比较一律在共同窗口上做，单腿读数另注「自身上市窗口」。
3. r2393 已证（**全窗**）：IC 持有者 +3.05%/yr、夏普 0.268、回撤 -27.66%；IM +1.01%/yr、0.146、-31.89%。
   本面把同一规则**切到共同窗口**后发现一件 r2393 那一页看不到的事：IC 那条 +3.05% 全窗读数
   在 2022-07-22 之后是 **-1.04%/yr**——九年的正号几乎全部来自 2022 年之前。同一批 bar 上
   IF/IH/IM 分别 +0.58/+0.71/+1.01%/yr，四条腿的差别不是「哪条更好」，而是「哪段历史」。
   因此本面所有交叉比较一律在共同窗口上做，单腿的全窗读数只作参考、不给判词。

## 二、读数（渲染块，改数字只能重跑）

"""
    tail = """
## 三、怎么读

- **对照 1（常驻）**：`四腿等权·常驻` 是「不做择时、权重恒 1」的同一个篮子。若主臂不优于它，
  说明择时本身没贡献，分散的好看只来自常驻持有。
- **对照 2（指数）**：`四腿等权·指数买入持有` 是同一份额的纯 beta。主臂与它的差才是 carry
  真正加到账上的部分；本面把它单列为 H4，不与 H1-H3 混为一谈。
- **腿间相关**：若四腿相关接近 1，分散不会有效；只有 carry 节奏不同步，篮子才可能降波动。

## 四、还没做（不属于本面）

1. 换月成本与保证金占用未计入（与 r2393 同一诚实缺口）。
2. 权重分配未优化：本面固定 1/4 等权，未测「按 carry 中位加权」或「按波动目标加权」。
3. 未做资金口径（一手合约所需本金 372/399 万）——那是 `scripts/idx_fut_carry_capital.py` 的面，
   本面刻意只回答名义口径下的风险调整收益。
"""
    return intro + _block(face) + tail


def check():
    face = build()
    problems = []
    on_disk = read_json(FACE, None)
    if not on_disk:
        problems.append("STALE face missing: results/basis_timing_basket/BASKET.json")
    else:
        if on_disk.get("evidence_cutoff") != face["evidence_cutoff"]:
            problems.append(f"STALE face cutoff {on_disk.get('evidence_cutoff')} vs "
                            f"re-derived {face['evidence_cutoff']}")
        for arm, st in face["arms"].items():
            pub = (on_disk.get("arms") or {}).get(arm)
            if not pub:
                problems.append(f"STALE face missing arm {arm}")
                continue
            for key in ("days", "cum_pct", "ann_pct", "sharpe", "max_drawdown_pct",
                        "avg_weight", "days_in_market", "first", "last"):
                if pub.get(key) != st.get(key):
                    problems.append(f"face drift {arm}.{key}: on disk {pub.get(key)!r} "
                                    f"vs re-derived {st.get(key)!r}")
        if (on_disk.get("verdict") or {}).get("word") != face["verdict"]["word"]:
            problems.append(f"verdict drift: on disk "
                            f"{(on_disk.get('verdict') or {}).get('word')} vs "
                            f"{face['verdict']['word']}")
        if (on_disk.get("leg_corr_net") != face["leg_corr_net"]):
            problems.append("leg_corr_net drift")
    try:
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
    except FileNotFoundError:
        page = ""
        problems.append("STALE page missing: research/BASIS-TIMING-BASKET.md")
    if page:
        a, b = page.find(BEGIN), page.find(END)
        if a < 0 or b < a:
            problems.append("page is missing the rendered block markers")
        elif page[a:b + len(END)] != _block(face):
            problems.append("page block is not byte-identical to the re-rendered block")
    if problems:
        print(json.dumps({"ok": False, "problems": problems}, ensure_ascii=False, indent=1))
        return 1
    print(json.dumps({"ok": True, "evidence_cutoff": face["evidence_cutoff"],
                      "verdict": face["verdict"]["word"]}, ensure_ascii=False))
    return 0


def selftest():
    ok = 0
    total = 0

    def expect(name, cond, detail=""):
        nonlocal ok, total
        total += 1
        if cond:
            ok += 1
        else:
            print(f"  FAIL {name} {detail}")

    # 1. basket of one leg at share 1 is that leg
    legs = {"A": {"d1": {"net": 0.01, "idx_ret": 0.005, "fut_ret": 0.02,
                         "prev_weight_raw": 1.0}}}
    rets, ws = basket(legs, ["A"], ["d1"], "net", shares={"A": 1.0})
    expect("share 1 reproduces the single leg", abs(rets[0] - 0.01) < 1e-15, rets)

    # 2. equal shares average the legs and the weights
    legs = {"A": {"d": {"net": 0.02, "idx_ret": 0.01, "fut_ret": 0.03,
                        "prev_weight_raw": 1.0}},
            "B": {"d": {"net": -0.01, "idx_ret": -0.02, "fut_ret": 0.0,
                        "prev_weight_raw": 0.5}}}
    rets, ws = basket(legs, ["A", "B"], ["d"], "net")
    expect("equal shares average the legs", abs(rets[0] - 0.005) < 1e-15, rets)
    expect("equal shares average the weights", abs(ws[0] - 0.75) < 1e-15, ws)

    # 3. index arm reads idx_ret, not net
    rets, _ = basket(legs, ["A", "B"], ["d"], "idx_ret")
    expect("index arm reads the index leg", abs(rets[0] - (-0.005)) < 1e-15, rets)

    # 4. always-on arm reads fut_ret with no turnover
    rets, _ = basket(legs, ["A", "B"], ["d"], "fut_ret")
    expect("always-on arm reads futures", abs(rets[0] - 0.015) < 1e-15, rets)

    # 5. short series prints null rather than a number
    st = stats(["2024-01-01"] * 5, [0.01] * 5)
    expect("short series has no annualised number", st["ann_pct"] is None, st["ann_pct"])

    # 6. drawdown reads the basket curve
    st = stats([f"2024-01-{k:02d}" for k in range(1, 41)],
               [0.0] * 38 + [-0.5, -0.5])
    expect("drawdown is measured on the basket curve",
           st["max_drawdown_pct"] < -70.0, st["max_drawdown_pct"])

    # 7. verdict reachable in both directions
    strong = {"basket4_timing": {"sharpe": 1.2, "max_drawdown_pct": -8.0, "ann_pct": 9.0},
              "IC_timing_common": {"sharpe": 0.5, "max_drawdown_pct": -20.0, "ann_pct": 4.0},
              "IM_timing_common": {"sharpe": 0.2, "max_drawdown_pct": -30.0, "ann_pct": 1.0},
              "IF_timing_common": {"sharpe": 0.1, "max_drawdown_pct": -25.0, "ann_pct": 0.5},
              "IH_timing_common": {"sharpe": 0.05, "max_drawdown_pct": -22.0, "ann_pct": 0.2},
              "basket4_index": {"ann_pct": 3.0}}
    v1 = verdict(strong)
    expect("strong basket reads PAYS_AND_BEATS_BETA",
           v1["word"] == "BASKET_PAYS_AND_BEATS_BETA", v1["word"])
    weak = {k: dict(v) if isinstance(v, dict) else v for k, v in strong.items()}
    weak["basket4_timing"] = {"sharpe": 0.1, "max_drawdown_pct": -35.0, "ann_pct": 0.1}
    v2 = verdict(weak)
    expect("weak basket reads DOES_NOT_PAY",
           v2["word"] == "BASKET_DOES_NOT_PAY", v2["word"])
    thin = {k: dict(v) if isinstance(v, dict) else v for k, v in strong.items()}
    thin["basket4_timing"] = {"sharpe": 0.2, "max_drawdown_pct": -5.0, "ann_pct": 0.1}
    v3 = verdict(thin)
    expect("basket that only improves drawdown reads THIN",
           v3["word"] == "BASKET_THIN", v3["word"])
    # H4 alone must not launder a basket that fails H1-H3
    only_beta = {k: dict(v) if isinstance(v, dict) else v for k, v in weak.items()}
    only_beta["basket4_index"] = {"ann_pct": -5.0}
    v4 = verdict(only_beta)
    expect("beating a negative index does not rescue a losing basket",
           v4["word"] == "BASKET_DOES_NOT_PAY", v4["word"])

    # 8. empty legs -> NO_DATA, not a clean bill
    v5 = verdict({})
    expect("no arms reads NO_DATA", v5["word"] == "NO_DATA", v5["word"])

    # 9. a missing leg shrinks the common window instead of silently averaging
    dates = common_dates({"A": {"d1": 1, "d2": 1}, "B": {"d2": 1, "d3": 1}}, ["A", "B"])
    expect("common window is the intersection", dates == ["d2"], dates)

    print(json.dumps({"selftest": "basis_timing_basket", "ok": ok, "total": total}))
    return 0 if ok == total else 1


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    face = build()
    write_json(FACE, face)
    write_text(PAGE, render(face))
    print(json.dumps({"ok": True, "evidence_cutoff": face["evidence_cutoff"],
                      "verdict": face["verdict"]["word"],
                      "arms": {k: {"ann": v.get("ann_pct"), "sharpe": v.get("sharpe"),
                                   "dd": v.get("max_drawdown_pct")}
                               for k, v in face["arms"].items()}},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
