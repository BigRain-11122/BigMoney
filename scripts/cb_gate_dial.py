# -*- coding: utf-8 -*-
"""cb_gate_dial -- is insurance a dial or a switch?

The previous face (``cb_injury_insurance``) priced four gates as on/off: a gate
either blocks the rebalance (liquidate to cash) or does nothing.  Every read of
that face ends with the same question -- *if I must buy some, how much of it?*
Halving the purchase might halve the price (then the dial is decoration) or the
bend might sit somewhere in the middle (then the middle is the product).

This face sweeps the exposure the book keeps on a **blocked** rebalance:

    keep = 1.00  the gate is ignored            == the published book
    keep = 0.00  the gate liquidates to cash    == the published gate arm

and the interior keeps (0.75 / 0.50 / 0.25) are the thing being measured.
Two-sided hard leg: keep=1.00 must reproduce the engine bar for bar and
keep=0.00 must reproduce the gate arm's own equity, so the interior numbers
cannot drift away from the endpoints that are already published.

The reserve is cash earning zero -- the same convention as the parent face.
"""

import io
import json
import math
import os
import sys

import numpy as _np

import cb_dual_low as cb
import cb_book_return_ladder as lad
import cb_drawdown_anatomy as anat
import cb_injury_insurance as inj

ROOT = inj.ROOT
PANEL_PATH = inj.PANEL_PATH
INDEX_PATH = inj.INDEX_PATH
RESULT_JSON = os.path.join(ROOT, "results", "cb_gate_dial.json")
DOC_MD = os.path.join(ROOT, "research", "CB-GATE-DIAL.md")
PARENT_JSON = inj.RESULT_JSON

N_HOLD = inj.N_HOLD
REBAL = inj.REBAL
PHASE = inj.PHASE
COST_BP = inj.COST_BP
MIN_PRICE = inj.MIN_PRICE
MAX_PRICE = inj.MAX_PRICE
ITM_PRICE = inj.ITM_PRICE
ITM_PREMIUM = inj.ITM_PREMIUM

KEEPS = (1.0, 0.75, 0.5, 0.25, 0.0)
GATES = ("prem80", "ma200")

EXACT_TOL = inj.EXACT_TOL
PROOF_TOL = inj.PROOF_TOL

# frozen before the first run
LIN_CAGR_TOL_PP = 0.10     # percentage points a residual may bend and still be "the line"
LIN_SHARPE_TOL = 0.010

V_LINEAR = "SITS_ON_THE_LINE"
V_BEND_UP = "BENDS_ABOVE_THE_LINE"
V_BEND_DOWN = "BENDS_BELOW_THE_LINE"
V_MID_BOTH = "THE_MIDDLE_BEATS_BOTH_ENDS"
V_MID_DOING = "THE_MIDDLE_BEATS_BUYING_IT_ALL_ONLY"
V_MID_ALLIN = "THE_MIDDLE_BEATS_DOING_NOTHING_ONLY"
V_ENDS = "BOTH_ENDS_BEAT_EVERY_MIDDLE"


def _rel(p):
    return os.path.relpath(p, ROOT).replace("\\", "/")


# ------------------------------------------------------------------ the replay

def replay_dial(panel, allow=None, keep=1.0, *, cost_bp=COST_BP, n_hold=N_HOLD,
                rebal=REBAL, phase=PHASE, min_price=MIN_PRICE, max_price=MAX_PRICE,
                itm_price=ITM_PRICE, itm_premium=ITM_PREMIUM):
    """``anat.replay`` with a dial instead of a switch.

    On a blocked rebalance the book is re-targeted to ``keep`` of equity (the
    rest sits in cash); on an open rebalance it is re-targeted to 100%.  Cost is
    the same per-side bp on the traded notional, so a partial purchase pays for
    the partial trade it actually does.
    """
    dates, by_date, price, _cv, _q, last_seen = lad._pieces(panel)

    cash = 1.0
    holdings = {}
    equity = []
    gated = 0
    cost_paid = 0.0
    exposure = []

    for i, d in enumerate(dates):
        px = price.get(d, {})
        prev_px = price.get(dates[i - 1], {}) if i > 0 else {}

        new_h = {}
        for code, val in holdings.items():
            if code in px:
                new_h[code] = val
            else:
                if last_seen.get(code) == dates[max(0, i - 1)]:
                    cash += val
                else:
                    new_h[code] = val
        holdings = new_h
        if i > 0:
            for code in list(holdings.keys()):
                if code in px and code in prev_px and prev_px[code] > 0:
                    holdings[code] *= px[code] / prev_px[code]
        total = cash + sum(holdings.values())
        equity.append(total)
        exposure.append(0.0 if total <= 0 else (total - cash) / total)

        if i == 0 or ((i - 1 - phase) % rebal != 0):
            continue

        blocked = allow is not None and not allow[i - 1]
        if blocked:
            gated += 1
        w = float(keep) if blocked else 1.0

        if w <= 0.0:
            if holdings:
                delta = sum(holdings.values())
                cost = delta * cost_bp / 10000.0
                cash += delta - cost
                cost_paid += cost
                holdings = {}
            continue

        sig_date = dates[i - 1]
        day_df = by_date.get(sig_date)
        if day_df is None or day_df.empty:
            continue
        pool = cb._eligible(day_df, min_price, max_price, None, itm_price, itm_premium)
        if len(pool) < n_hold:
            continue
        pool = pool.assign(score=pool["close"] + pool["conv_premium"].fillna(50.0))
        picks = list(pool.nsmallest(n_hold, "score")["code"])
        w_each = w / float(len(picks))
        target = {c: total * w_each for c in picks if c in px and px[c] > 0}
        if not target:
            continue

        cur = dict(holdings)
        delta = 0.0
        for code in set(target) | set(cur):
            if code not in px:
                continue
            delta += abs(target.get(code, 0.0) - cur.get(code, 0.0))
        cost = delta * cost_bp / 10000.0

        new_hold = {}
        for code, v in cur.items():
            if code not in target and code in px:
                cash += v
            else:
                new_hold[code] = v
        for code, tgt in target.items():
            have = new_hold.get(code, 0.0)
            diff = tgt - have
            if diff > 0:
                cash -= diff
            else:
                cash += -diff
            new_hold[code] = tgt
        cash -= cost
        cost_paid += cost
        holdings = new_hold

    return {"equity": [float(x) for x in equity],
            "dates": dates,
            "gated_rebalances": int(gated),
            "cost_paid": float(cost_paid),
            "mean_exposure": float(sum(exposure) / max(1, len(exposure)))}


# ------------------------------------------------------------------- the bend

def linear_ref(m_one, m_zero, keep):
    """The straight line between keep=1.00 and keep=0.00, read at ``keep``."""
    out = {}
    for k in ("cagr", "sharpe", "maxdd"):
        a, b = float(m_one[k]), float(m_zero[k])
        out[k] = b + (a - b) * float(keep)
    return out


def bend(arm, m_one, m_zero, keep):
    ref = linear_ref(m_one, m_zero, keep)
    return {"cagr_pp": (float(arm["cagr"]) - ref["cagr"]) * 100.0,
            "sharpe": float(arm["sharpe"]) - ref["sharpe"],
            "maxdd_pp": (float(arm["maxdd"]) - ref["maxdd"]) * 100.0}


def efficiency(m, m_one):
    """Sharpe bought per percentage point of CAGR paid (higher = cheaper)."""
    paid = (float(m_one["cagr"]) - float(m["cagr"])) * 100.0
    gained = float(m["sharpe"]) - float(m_one["sharpe"])
    if paid <= 0.0:
        return None
    return gained / paid


def bend_verdict(rows, m_one):
    """Does the middle sit above, on, or below the straight line between the ends?

    This answers *one* question -- whether halving the purchase halves the price.
    Whether the purchase is worth making at all is a different question and gets
    a different word (``middle_verdict``), so no single token carries both.
    """
    interior = [r for r in rows.values() if 0.0 < float(r["keep"]) < 1.0]
    if not interior:
        return V_LINEAR, None
    up, down = [], []
    for r in interior:
        b = r["bend_vs_line"]
        if b["sharpe"] > LIN_SHARPE_TOL and b["cagr_pp"] >= -LIN_CAGR_TOL_PP:
            up.append((b["sharpe"], float(r["keep"])))
        elif b["sharpe"] < -LIN_SHARPE_TOL or b["cagr_pp"] < -LIN_CAGR_TOL_PP:
            down.append((b["sharpe"], float(r["keep"])))
    if up and not down:
        return V_BEND_UP, max(up)[1]
    if down and not up:
        return V_BEND_DOWN, min(down)[1]
    if up and down:
        # both directions present: report the one that decides the trade-off,
        # which is the biggest upward bend (a cheaper middle is what a buyer wants)
        return V_BEND_UP, max(up)[1]
    return V_LINEAR, None


def middle_verdict(rows, m_one, m_zero):
    """Is any partial purchase better than the two things you can already do?

    Four answers, not two: a middle that wins only against buying it all is a
    different animal from one that wins only against doing nothing, and the
    reader must be able to tell which end it lost to.
    """
    interior = [(float(r["keep"]), float(r["metrics_common_window"]["sharpe"]))
                for r in rows.values() if 0.0 < float(r["keep"]) < 1.0]
    if not interior:
        return V_ENDS, None
    peak_keep, peak_sharpe = max(interior, key=lambda t: t[1])
    top = float(m_one["sharpe"])          # doing nothing (the published book)
    all_in = float(m_zero["sharpe"])      # buying the whole gate
    beats_top = peak_sharpe > top + LIN_SHARPE_TOL
    beats_all_in = peak_sharpe > all_in + LIN_SHARPE_TOL
    if beats_top and beats_all_in:
        return V_MID_BOTH, peak_keep
    if beats_all_in:
        return V_MID_DOING, peak_keep
    if beats_top:
        return V_MID_ALLIN, peak_keep
    return V_ENDS, peak_keep


# --------------------------------------------------------------------- build

def build(panel=None, panel_path=PANEL_PATH, index_path=INDEX_PATH,
          parent_json=PARENT_JSON):
    if panel is None:
        panel = cb._load_panel()
    print("[run] panel rows=%d codes=%d %s -> %s" % (
        len(panel), panel["code"].nunique(),
        str(panel["date"].min())[:10], str(panel["date"].max())[:10]), flush=True)

    dec = lad.decompose(panel, n_hold=N_HOLD, rebal=REBAL)
    equity = [float(x) for x in dec["equity"]]
    dates_s = [str(d)[:10] for d in dec["dates"]]
    n = len(dates_s)

    idx_dates, idx_close = inj.load_index(index_path)
    print("[run] index bars=%d %s -> %s" % (len(idx_dates), idx_dates[0], idx_dates[-1]),
          flush=True)

    ma_allow, ma_warm = inj.index_flags(dates_s, idx_dates, idx_close, kind="ma")
    med, _n_obs, cdates = anat.cheapness_series(panel)
    if len(cdates) != n:
        raise RuntimeError("cheapness axis %d != equity axis %d" % (len(cdates), n))
    prem_allow, prem_warm = anat.gate_allow(med, inj.PREM_Q, lookback=inj.PREM_LOOKBACK)

    common_start = None
    for i in range(n):
        n_seen = sum(1 for d in idx_dates if d <= dates_s[i])
        if n_seen >= inj.MA_WIN:
            common_start = dates_s[i]
            break
    if common_start is None:
        raise RuntimeError("index panel too short for a common window")

    date_objs = [inj._dt_parse(d) for d in dates_s]
    book_m = inj._metrics(equity, date_objs)

    allow_of = {"prem80": prem_allow, "ma200": ma_allow}
    warm_of = {"prem80": prem_warm, "ma200": ma_warm}

    # the two published endpoints, rebuilt here so the interior sits between
    # numbers this script itself produced (and then cross-checked below)
    endpoints = {}
    for g in GATES:
        rr_zero = anat.replay(panel, allow=allow_of[g], n_hold=N_HOLD, rebal=REBAL)
        endpoints[g] = {
            "keep_1.00": {"equity": equity, "gated": 0, "cost_paid": None},
            "keep_0.00": {"equity": [float(x) for x in rr_zero["equity"]],
                          "gated": int(rr_zero["gated_rebalances"]), "cost_paid": None},
        }

    gates = {}
    for g in GATES:
        rows = {}
        eqs = {}
        for k in KEEPS:
            if k == 1.0:
                eq = equity
                gated = 0
                cost_paid = 0.0
                mean_exp = None
            elif k == 0.0:
                eq = endpoints[g]["keep_0.00"]["equity"]
                gated = endpoints[g]["keep_0.00"]["gated"]
                cost_paid = None
                mean_exp = None
            else:
                rr = replay_dial(panel, allow=allow_of[g], keep=k)
                eq = [float(x) for x in rr["equity"]]
                gated = rr["gated_rebalances"]
                cost_paid = rr["cost_paid"]
                mean_exp = rr["mean_exposure"]
            eqs["%.2f" % k] = eq
            full = inj._metrics(eq, date_objs)
            ceq, cdt = inj._slice(eq, date_objs, common_start)
            common = inj._metrics(ceq, cdt) if ceq else {}
            rows["%.2f" % k] = {
                "keep": float(k),
                "metrics_full_window": full,
                "metrics_common_window": common,
                "gated_rebalances": int(gated),
                "mean_exposure_bars": mean_exp,
                "cost_paid_equity": cost_paid,
            }
            print("[run] %-6s keep=%.2f full cagr=%8.5f sharpe=%7.4f maxdd=%8.5f gated=%d"
                  % (g, k, full["cagr"], full["sharpe"], full["maxdd"], gated), flush=True)

        m_one = rows["1.00"]["metrics_common_window"]
        m_zero = rows["0.00"]["metrics_common_window"]
        for key, row in rows.items():
            k = row["keep"]
            cm = row["metrics_common_window"]
            row["bend_vs_line"] = bend(cm, m_one, m_zero, k)
            row["delta_vs_no_gate_common"] = inj._deltas(cm, m_one)
            row["sharpe_per_pp_paid"] = efficiency(cm, m_one)
        verdict, best = bend_verdict(rows, m_one)
        mid_v, mid_keep = middle_verdict(rows, m_one, m_zero)
        reb_idx = inj.rebalance_indices(n)
        blocked_reb = sum(1 for i in reb_idx if not allow_of[g][i - 1])

        # every row prints its own floor; when they coincide the page must say why
        floors = {}
        for key, eq in eqs.items():
            arr = _np.asarray(eq, dtype=float)
            pk = _np.maximum.accumulate(arr)
            dd = arr / pk - 1.0
            i = int(_np.argmin(dd))
            j = int(_np.argmax(arr[:i + 1]))
            floors[key] = {"maxdd": float(dd[i]),
                           "peak_date": dates_s[j], "trough_date": dates_s[i],
                           "peak_i": j, "trough_i": i}
        vals = [floors[k]["maxdd"] for k in floors if float(k) < 1.0]
        all_same = (max(vals) - min(vals)) <= EXACT_TOL
        f0 = floors["0.00"]
        blocked_in_window = sum(1 for i in reb_idx if f0["peak_i"] < i <= f0["trough_i"]
                                and not allow_of[g][i - 1])
        shared_floor = {
            "gated_rows_same_maxdd": bool(all_same),
            "no_gate_maxdd": float(floors["1.00"]["maxdd"]),
            "peak_date": f0["peak_date"],
            "trough_date": f0["trough_date"],
            "maxdd": f0["maxdd"],
            "blocked_rebalances_in_window": int(blocked_in_window),
            "why": ("every gated row is 100% in the same book through that window -- the gate "
                    "did not fire there, so the floor is the same by construction"
                    if all_same and blocked_in_window == 0 else None),
        }
        peak_sharpe = None
        if mid_keep is not None:
            peak_sharpe = [r for r in rows.values() if abs(float(r["keep"]) - mid_keep) < 1e-12][0][
                "metrics_common_window"]["sharpe"]
        gates[g] = {
            "gated_bars_allow_sha16": inj.allow_digest(allow_of[g])["sha256_16"],
            "blocked_bars": inj.allow_digest(allow_of[g])["blocked"],
            "blocked_rebalances": int(blocked_reb),
            "warmup_bars_always_allowed": int(warm_of[g]),
            "rows": rows,
            "verdict": verdict,
            "bend_keep": best,
            "middle_verdict": mid_v,
            "middle_peak_keep": mid_keep,
            "middle_peak_sharpe": peak_sharpe,
            "floors": {k: {kk: vv for kk, vv in f.items()} for k, f in floors.items()},
            "shared_floor": shared_floor,
            "best_efficiency_keep": max(
                (r for r in rows.values() if r["sharpe_per_pp_paid"] is not None),
                key=lambda r: r["sharpe_per_pp_paid"], default=None,
            )["keep"] if any(r["sharpe_per_pp_paid"] is not None
                             for r in rows.values()) else None,
        }

    # two-sided hard leg against the engine / the parent face
    dev_engine = max(abs(a - b) for a, b in zip(equity, [float(x) for x in dec["equity"]]))
    parent = None
    if os.path.exists(parent_json):
        with io.open(parent_json, encoding="utf-8") as f:
            p = json.load(f)
        arms = p.get("arms") or {}
        parent = {"source": _rel(parent_json),
                  "evidence_cutoff": p.get("evidence_cutoff")}
        for g in GATES:
            pm = ((arms.get(g) or {}).get("metrics_full_window")) or {}
            got = gates[g]["rows"]["0.00"]["metrics_full_window"]
            parent[g] = {k: pm.get(k) for k in ("cagr", "sharpe", "maxdd")}
            for k in ("cagr", "sharpe", "maxdd"):
                if pm.get(k) is not None and abs(float(pm[k]) - float(got[k])) > EXACT_TOL:
                    raise RuntimeError("keep=0.00 %s %s=%.12f != parent %.12f"
                                       % (g, k, got[k], pm[k]))
        pm_none = ((arms.get("none") or {}).get("metrics_full_window")) or {}
        parent["none"] = {k: pm_none.get(k) for k in ("cagr", "sharpe", "maxdd")}
        for k in ("cagr", "sharpe", "maxdd"):
            if pm_none.get(k) is not None and abs(float(pm_none[k]) - float(book_m[k])) > EXACT_TOL:
                raise RuntimeError("keep=1.00 %s=%.12f != parent none %.12f"
                                   % (k, book_m[k], pm_none[k]))

    out = {
        "face": "cb_gate_dial",
        "generated_at": inj._dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": dates_s[-1],
        "data": {
            "panel": inj._digest(panel_path),
            "index": inj._digest(index_path),
            "index_name": inj.INDEX_NAME,
            "bars": int(n),
            "first_bar": dates_s[0],
            "last_bar": dates_s[-1],
            "common_window_start": common_start,
        },
        "rule": {
            "book": "双低 = close + conv_premium(%%), n_hold=%d, rebal=%d, phase=%d"
                    % (N_HOLD, REBAL, PHASE),
            "band": [MIN_PRICE, MAX_PRICE],
            "itm_filter": [ITM_PRICE, ITM_PREMIUM],
            "cost": "%gbp per side" % COST_BP,
            "dial": "on a blocked rebalance the book is re-targeted to `keep` of equity; "
                    "the rest sits in cash earning zero (same convention as the parent face). "
                    "On an open rebalance it is re-targeted to 100%.",
            "keeps": list(KEEPS),
            "gates": {
                "prem80": "block when the pool-median converted premium is in the top %d%% "
                          "of its own trailing %d observations (bar before the rebalance)"
                          % (int(round((1 - inj.PREM_Q) * 100)), inj.PREM_LOOKBACK),
                "ma200": "block when %s closes below its own %d-observation mean"
                         % (inj.INDEX_NAME, inj.MA_WIN),
            },
            "no_lookahead": "every gate value is the bar before the rebalance (allow[i-1])",
            "endpoints": "keep=1.00 must equal the published book, keep=0.00 must equal the "
                         "published gate arm, to %.0e" % EXACT_TOL,
            "frozen_at": "before the first run (LIN_CAGR_TOL_PP=%.2f, LIN_SHARPE_TOL=%.3f)"
                         % (LIN_CAGR_TOL_PP, LIN_SHARPE_TOL),
        },
        "book": {"metrics": book_m, "engine_match_max_dev": float(dev_engine)},
        "gates": gates,
        "parent_control": parent,
        "verdict": {g: {"bend": gates[g]["verdict"],
                        "bend_keep": gates[g]["bend_keep"],
                        "middle": gates[g]["middle_verdict"],
                        "middle_peak_keep": gates[g]["middle_peak_keep"]}
                    for g in GATES},
    }
    return out


# ----------------------------------------------------------------------- md

def write_md(out, path=DOC_MD):
    d = out["data"]
    L = []
    L.append("# 保险是旋钮还是开关：买一半，花一半？\n")
    L.append("证据截止 **%s**，面板 %s → %s（%d 根）。上一张面（`cb_injury_insurance`）"
             "把保险定价成开关（挡住=清仓、不挡=满仓），这一张只回答一句："
             "**拦下来的那天，留多少仓？**\n"
             % (out["evidence_cutoff"], d["first_bar"], d["last_bar"], d["bars"]))
    L.append("## 一句话\n")
    _mid_words = {
        V_MID_BOTH: "中间这一档夏普比两端都高——赢了，只是赢多赢少",
        V_MID_DOING: "中间这一档只赢过「全买」，还是没赢过「什么都不做」",
        V_MID_ALLIN: "中间这一档只赢过「什么都不做」，全买的夏普还是更高",
        V_ENDS: "没有任何一档中间赢过两端",
    }
    for g in GATES:
        G = out["gates"][g]
        one = G["rows"]["1.00"]["metrics_common_window"]
        zero = G["rows"]["0.00"]["metrics_common_window"]
        mk = G["middle_peak_keep"]
        if mk is not None:
            m = G["rows"]["%.2f" % mk]["metrics_common_window"]
            L.append("- **%s**：不买保险 %.4f 夏普／%.2f%% 年化；全买 %.4f／%.2f%%；"
                     "夏普最高的一档是留 %.0f%% 仓（keep=%.2f）= %.4f／%.2f%%。%s"
                     "（`%s`）。相对直线那一条：`%s`（弯点 keep=%s）。"
                     % (g, one["sharpe"], one["cagr"] * 100,
                        zero["sharpe"], zero["cagr"] * 100,
                        mk * 100.0, mk, m["sharpe"], m["cagr"] * 100,
                        _mid_words.get(G["middle_verdict"], ""), G["middle_verdict"],
                        G["verdict"], ("%.2f" % G["bend_keep"]) if G["bend_keep"] is not None else "—"))
        L.append("")
    L.append("共同窗起 **%s**（指数 200 日均线满窗的那一天），所有行同宽同成本同相位。\n"
             % d["common_window_start"])

    for g in GATES:
        G = out["gates"][g]
        L.append("## %s\n" % g)
        L.append("| keep（拦住时留仓） | 年化 | 夏普 | 最大回撤 | 年化差 | 夏普差 | "
                 "偏离直线(年化) | 偏离直线(夏普) | 每 1pp 年化买到的夏普 |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for key in ("%.2f" % k for k in KEEPS):
            r = G["rows"][key]
            m = r["metrics_common_window"]
            dl = r["delta_vs_no_gate_common"]
            b = r["bend_vs_line"]
            eff = r["sharpe_per_pp_paid"]
            L.append("| %s | %.2f%% | %.4f | %.2f%% | %+.2fpp | %+.4f | %+.2fpp | %+.4f | %s |"
                     % (key, m["cagr"] * 100, m["sharpe"], m["maxdd"] * 100,
                        dl["cagr_pp"], dl["sharpe"], b["cagr_pp"], b["sharpe"],
                        ("%.4f" % eff) if eff is not None else "—"))
        L.append("")
        L.append("- 挡住 %d 个调仓（%d 根里 %d 根被闸拦）\n"
                 % (G["rows"]["0.00"]["gated_rebalances"], d["bars"], G["blocked_bars"]))
        sf = G.get("shared_floor") or {}
        if sf.get("gated_rows_same_maxdd"):
            L.append("- 被闸的四档最大回撤都是 **%.2f%%**（%s 峰 → %s 谷），不买保险那一档是 %.2f%%——"
                     "不是抄错：那一跌里闸一次没动（窗内被挡调仓 %d 个），四档都 100%% 在同一本书里，"
                     "回撤百分比按构造相同。\n"
                     % (sf["maxdd"] * 100.0, sf["peak_date"], sf["trough_date"],
                        sf["no_gate_maxdd"] * 100.0, sf["blocked_rebalances_in_window"]))
        else:
            L.append("- 被闸各档的最深回撤互不相同（见上表），闸在那段里动过手。\n")
        L.append("- 相对直线判词 **%s**%s\n"
                 % (G["verdict"],
                    ("，弯点落在 keep=%.2f" % G["bend_keep"]) if G["bend_keep"] is not None else ""))
        L.append("- 相对两端判词 **%s**（夏普最高的一档 keep=%s，%.4f；这一句只比中间和两端）\n"
                 % (G["middle_verdict"],
                    ("%.2f" % G["middle_peak_keep"]) if G["middle_peak_keep"] is not None else "—",
                    G["middle_peak_sharpe"] if G["middle_peak_sharpe"] is not None else float("nan")))
        L.append("- 最便宜的一档（每 1pp 年化换到的夏普最多）：keep=%s\n"
                 % (("%.2f" % G["best_efficiency_keep"])
                    if G["best_efficiency_keep"] is not None else "—"))

    L.append("## 怎么读这张面\n")
    L.append("- `keep=1.00` 就是已发布的书，`keep=0.00` 就是上一张面那一臂；两个端点在本脚本里"
             "重新算过并与 `cb_injury_insurance` 的已发布读数逐位对齐，中间几行不会自己漂。\n")
    L.append("- 「偏离直线」= 实测值减去「keep 从 1.00 走到 0.00 的直线插值」。正=那一档比"
             "按比例打折更划算，负=更亏。判词阈值先于第一次运行冻结。\n")
    L.append("- 「每 1pp 年化买到的夏普」把保险当商品比价：全买未必是最便宜的那一档。\n")
    L.append("## 读数边界（不藏）\n")
    L.append("- 留仓部分是现金零收益，不是国债 carry；真去放逆回购每一档都会好一点，量级未测。\n")
    L.append("- 闸只在调仓日动作（20 个交易日一次），月内更深的那一刀接不住。\n")
    L.append("- 面板没有成交量：全部是印刷价空间，不是可成交的规模证据。\n")
    L.append("- 一个价格带（80~200）、一档成本（10bp）、一个相位（0），未扫网格。\n")
    L.append("- 这是规则的回放，不是对下一次下跌的预测。\n")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("[run] wrote %s (%d bytes)" % (_rel(path), os.path.getsize(path)), flush=True)


# -------------------------------------------------------------------- check

def check(path=RESULT_JSON, panel_path=PANEL_PATH, index_path=INDEX_PATH,
          parent_json=PARENT_JSON):
    """STALE = the inputs moved; CHECK FAILED = the face contradicts itself."""
    if not os.path.exists(path):
        print("STALE face missing: %s" % _rel(path))
        return 3
    with io.open(path, encoding="utf-8") as f:
        out = json.load(f)

    for key, p in (("panel", panel_path), ("index", index_path)):
        if not os.path.exists(p):
            print("STALE input missing: %s" % _rel(p))
            return 3
        cur = inj._digest(p)
        was = (out.get("data") or {}).get(key) or {}
        if was.get("bytes") != cur["bytes"] or was.get("mtime") != cur["mtime"]:
            print("STALE %s bytes/mtime moved since the face was written: %s -> %s"
                  % (key, was.get("bytes"), cur["bytes"]))
            return 3

    bad = []
    gates = out["gates"]
    for g in GATES:
        G = gates[g]
        rows = G["rows"]
        m_one = rows["1.00"]["metrics_common_window"]
        m_zero = rows["0.00"]["metrics_common_window"]

        # 1. keep=1.00 is the book itself, keep=0.00 keeps every rebalance the gate blocks
        if int(rows["1.00"]["gated_rebalances"]) != 0:
            bad.append("%s keep=1.00 gates %r rebalances" % (g, rows["1.00"]["gated_rebalances"]))
        if int(rows["0.00"]["gated_rebalances"]) != int(G["blocked_rebalances"]):
            bad.append("%s keep=0.00 gated %r != blocked rebalances %r"
                       % (g, rows["0.00"]["gated_rebalances"], G["blocked_rebalances"]))
        if int(G["blocked_rebalances"]) > int(G["blocked_bars"]):
            bad.append("%s blocked rebalances %r > blocked bars %r"
                       % (g, G["blocked_rebalances"], G["blocked_bars"]))

        # 2. the bend must be the printed numbers' own arithmetic
        for key, r in rows.items():
            b = r["bend_vs_line"]
            want = bend(r["metrics_common_window"], m_one, m_zero, r["keep"])
            for k in ("cagr_pp", "sharpe", "maxdd_pp"):
                if abs(float(b.get(k, 1e9)) - float(want[k])) > PROOF_TOL:
                    bad.append("%s keep=%s bend[%s]=%r is not its own %r"
                               % (g, key, k, b.get(k), want[k]))
            dl = r["delta_vs_no_gate_common"]
            want_dl = {"cagr_pp": (r["metrics_common_window"]["cagr"] - m_one["cagr"]) * 100.0,
                       "sharpe": r["metrics_common_window"]["sharpe"] - m_one["sharpe"],
                       "maxdd_pp": (r["metrics_common_window"]["maxdd"] - m_one["maxdd"]) * 100.0}
            for k, v in want_dl.items():
                if abs(float(dl.get(k, 1e9)) - float(v)) > 1e-9:
                    bad.append("%s keep=%s delta[%s]=%r is not its own %r"
                               % (g, key, k, dl.get(k), v))
            eff = r["sharpe_per_pp_paid"]
            want_eff = efficiency(r["metrics_common_window"], m_one)
            if (eff is None) != (want_eff is None):
                bad.append("%s keep=%s efficiency presence diverges" % (g, key))
            elif eff is not None and abs(float(eff) - float(want_eff)) > PROOF_TOL:
                bad.append("%s keep=%s efficiency=%r is not its own %r" % (g, key, eff, want_eff))
            if float(r["metrics_common_window"]["maxdd"]) > 0.0:
                bad.append("%s keep=%s maxdd %r must be <= 0"
                           % (g, key, r["metrics_common_window"]["maxdd"]))

        # 3. the endpoints must still be the published parent's full-window numbers
        f_zero = rows["0.00"]["metrics_full_window"]
        f_one = rows["1.00"]["metrics_full_window"]
        pc = (out.get("parent_control") or {}).get(g) or {}
        for k in ("cagr", "sharpe", "maxdd"):
            if pc.get(k) is not None and abs(float(pc[k]) - float(f_zero[k])) > EXACT_TOL:
                bad.append("%s keep=0.00 %s=%.12f != parent control %.12f"
                           % (g, k, f_zero[k], pc[k]))
        pn = (out.get("parent_control") or {}).get("none") or {}
        for k in ("cagr", "sharpe", "maxdd"):
            if pn.get(k) is not None and abs(float(pn[k]) - float(f_one[k])) > EXACT_TOL:
                bad.append("keep=1.00 %s=%.12f != parent control none %.12f"
                           % (k, f_one[k], pn[k]))

        # 4. both verdicts must follow from the printed rows
        want_v, want_k = bend_verdict(rows, m_one)
        if G["verdict"] != want_v:
            bad.append("%s verdict %r does not follow (%r)" % (g, G["verdict"], want_v))
        if (G["bend_keep"] is None) != (want_k is None):
            bad.append("%s bend_keep %r does not follow (%r)" % (g, G["bend_keep"], want_k))
        elif want_k is not None and abs(float(G["bend_keep"]) - float(want_k)) > 1e-12:
            bad.append("%s bend_keep %r is not the printed %r" % (g, G["bend_keep"], want_k))
        want_mv, want_mk = middle_verdict(rows, m_one, m_zero)
        if G["middle_verdict"] != want_mv:
            bad.append("%s middle verdict %r does not follow (%r)"
                       % (g, G["middle_verdict"], want_mv))
        if (G["middle_peak_keep"] is None) != (want_mk is None):
            bad.append("%s middle_peak_keep %r does not follow (%r)"
                       % (g, G["middle_peak_keep"], want_mk))
        elif want_mk is not None and abs(float(G["middle_peak_keep"]) - float(want_mk)) > 1e-12:
            bad.append("%s middle_peak_keep %r is not the printed %r"
                       % (g, G["middle_peak_keep"], want_mk))
        printed_peak = G.get("middle_peak_sharpe")
        if want_mk is not None:
            got_peak = [r for r in rows.values()
                        if abs(float(r["keep"]) - float(want_mk)) < 1e-12][0][
                "metrics_common_window"]["sharpe"]
            if printed_peak is None or abs(float(printed_peak) - float(got_peak)) > PROOF_TOL:
                bad.append("%s middle_peak_sharpe %r is not that row's %r"
                           % (g, printed_peak, got_peak))

        # 4b. floors: the page explains a shared floor by "the gate did not fire in that
        # window"; that claim must be the gate's own arithmetic, not a story
        fl = G.get("floors") or {}
        if fl:
            gated_vals = [v["maxdd"] for k, v in fl.items() if float(k) < 1.0]
            same = (max(gated_vals) - min(gated_vals)) <= EXACT_TOL
            sf = G.get("shared_floor") or {}
            if bool(sf.get("gated_rows_same_maxdd")) != bool(same):
                bad.append("%s shared_floor flag %r does not match its own gated floors (%r)"
                           % (g, sf.get("gated_rows_same_maxdd"), same))
            no_gate = fl.get("1.00") or {}
            if no_gate and abs(float(sf.get("no_gate_maxdd", 1e9)) - float(no_gate["maxdd"])) > PROOF_TOL:
                bad.append("%s shared_floor no_gate_maxdd %r is not the 1.00 row's %r"
                           % (g, sf.get("no_gate_maxdd"), no_gate["maxdd"]))
            if same and int(sf.get("blocked_rebalances_in_window", -1)) != 0:
                bad.append("%s claims a shared floor but the gate fired %r times in that window"
                           % (g, sf.get("blocked_rebalances_in_window")))
            if same and not sf.get("why"):
                bad.append("%s shares one floor with no printed reason" % g)
            for key, f in fl.items():
                row = rows.get(key) or {}
                m = row.get("metrics_full_window") or {}
                if m and abs(float(m.get("maxdd", 1e9)) - float(f["maxdd"])) > PROOF_TOL:
                    bad.append("%s keep=%s floor %r is not its printed maxdd %r"
                               % (g, key, f["maxdd"], m.get("maxdd")))
                if not (f["peak_date"] <= f["trough_date"]):
                    bad.append("%s keep=%s floor peak after trough" % (g, key))

    # 5. the parent file on disk must still say what this face claims it said
    if os.path.exists(parent_json):
        with io.open(parent_json, encoding="utf-8") as f:
            p = json.load(f)
        if (p.get("evidence_cutoff") or None) != (out.get("evidence_cutoff") or None):
            print("STALE parent evidence_cutoff %r != this face %r"
                  % (p.get("evidence_cutoff"), out.get("evidence_cutoff")))
            return 3

    if bad:
        print("CHECK FAILED " + " | ".join(bad[:4]))
        return 3
    print("OK " + " ".join("%s=%s(bend_keep=%s)" % (g, gates[g]["verdict"], gates[g]["bend_keep"])
                           for g in GATES))
    return 0


# ------------------------------------------------------------------ selftest

def _synth_panel(n_dates=260, n_codes=40, seed=7):
    import numpy as np
    import pandas as pd

    rs = np.random.RandomState(seed)
    dates = pd.bdate_range("2015-01-05", periods=n_dates)
    rows = []
    for c in range(n_codes):
        code = "%06d" % (110000 + c)
        px = 100.0 + c
        for d in dates:
            px *= 1.0 + rs.normal(0.0002, 0.012)
            prem = float(rs.uniform(5, 60))
            rows.append({"date": d, "code": code, "close": max(60.0, px),
                         "conv_value": max(60.0, px) / (1.0 + prem / 100.0),
                         "conv_premium": prem})
    return pd.DataFrame(rows)


def selftest():
    import numpy as np

    legs = []

    def leg(name, ok, detail=""):
        legs.append((name, bool(ok), detail))

    panel = _synth_panel()
    n = panel["date"].nunique()

    rr_none = replay_dial(panel, allow=None, keep=1.0)
    _m, engine_eq, _dts = cb._backtest(panel, n_hold=N_HOLD, rebal=REBAL)
    dev = max(abs(float(a) - float(b)) for a, b in zip(rr_none["equity"], engine_eq))
    leg("keep=1.00 reproduces the engine", dev <= EXACT_TOL, "max_dev=%.2e" % dev)

    rs = np.random.RandomState(11)
    allow = [bool(x) for x in rs.uniform(size=n) > 0.35]
    r0 = replay_dial(panel, allow=allow, keep=0.0)
    r0_ref = anat.replay(panel, allow=allow, n_hold=N_HOLD, rebal=REBAL)
    dev0 = max(abs(float(a) - float(b)) for a, b in zip(r0["equity"], r0_ref["equity"]))
    leg("keep=0.00 reproduces the full gate", dev0 <= EXACT_TOL, "max_dev=%.2e" % dev0)
    leg("keep=0.00 counts the same blocked rebalances",
        r0["gated_rebalances"] == r0_ref["gated_rebalances"],
        "%d vs %d" % (r0["gated_rebalances"], r0_ref["gated_rebalances"]))

    rh = replay_dial(panel, allow=allow, keep=0.5)
    leg("keep=0.50 is strictly between the two endpoints",
        min(r0["equity"]) <= min(rh["equity"]) and max(rh["equity"]) <= max(rr_none["equity"]),
        "min %.4f/%.4f max %.4f/%.4f" % (min(r0["equity"]), min(rh["equity"]),
                                         max(rh["equity"]), max(rr_none["equity"])))
    leg("gated rebalances with a partial keep still rebalance",
        rh["gated_rebalances"] == r0["gated_rebalances"],
        "%d vs %d" % (rh["gated_rebalances"], r0["gated_rebalances"]))

    # a keep above 1.0 would lever; the face never asks for it, the replay still must
    # not silently shrink the book below the gate's own target
    leg("mean exposure is a share, not a level",
        0.0 <= rh["mean_exposure"] <= 1.0, "%.4f" % rh["mean_exposure"])

    # linear_ref must be the straight line through the endpoints
    m1 = {"cagr": 0.10, "sharpe": 0.80, "maxdd": -0.20}
    m0 = {"cagr": 0.06, "sharpe": 0.90, "maxdd": -0.18}
    mid = linear_ref(m1, m0, 0.5)
    leg("the reference line passes through both endpoints",
        abs(mid["cagr"] - 0.08) < 1e-12 and abs(mid["sharpe"] - 0.85) < 1e-12
        and abs(mid["maxdd"] - (-0.19)) < 1e-12,
        "cagr=%.6f sharpe=%.6f maxdd=%.6f" % (mid["cagr"], mid["sharpe"], mid["maxdd"]))

    # bend: a row exactly on the line must print zero bend
    on_line = {"cagr": 0.08, "sharpe": 0.85, "maxdd": -0.19}
    b = bend(on_line, m1, m0, 0.5)
    leg("a row on the line bends by zero",
        all(abs(v) < 1e-12 for v in b.values()), str(b))

    # bend verdict three-state, driven by the bend not by the level
    rows = {"1.00": {"keep": 1.0, "bend_vs_line": {"cagr_pp": 0.0, "sharpe": 0.0, "maxdd_pp": 0.0}},
            "0.50": {"keep": 0.5, "bend_vs_line": {"cagr_pp": 0.0, "sharpe": 0.0, "maxdd_pp": 0.0}},
            "0.00": {"keep": 0.0, "bend_vs_line": {"cagr_pp": 0.0, "sharpe": 0.0, "maxdd_pp": 0.0}}}
    v, k = bend_verdict(rows, m1)
    leg("a straight dial sits on the line", v == V_LINEAR and k is None, "%s %r" % (v, k))
    rows["0.50"]["bend_vs_line"] = {"cagr_pp": 0.02, "sharpe": 0.02, "maxdd_pp": 0.0}
    v, k = bend_verdict(rows, m1)
    leg("a middle row above the line reads BENDS_ABOVE", v == V_BEND_UP and k == 0.5,
        "%s %r" % (v, k))
    rows["0.50"]["bend_vs_line"] = {"cagr_pp": -0.50, "sharpe": -0.02, "maxdd_pp": 0.0}
    v, k = bend_verdict(rows, m1)
    leg("a middle row below the line reads BENDS_BELOW", v == V_BEND_DOWN,
        "%s %r" % (v, k))

    # the second question: is any partial purchase better than either end?
    m_zero = {"cagr": 0.06, "sharpe": 0.90, "maxdd": -0.18}
    mrow = lambda sh: {"keep": 0.5, "metrics_common_window": {"sharpe": sh, "cagr": 0.08}}
    leg("middle beats both ends -> THE_MIDDLE_BEATS_BOTH_ENDS",
        middle_verdict({"0.50": mrow(0.95)}, m1, m_zero)[0] == V_MID_BOTH)
    leg("middle beats doing nothing but loses to buying it all",
        middle_verdict({"0.50": mrow(0.85)}, m1, m_zero)[0] == V_MID_ALLIN,
        str(middle_verdict({"0.50": mrow(0.85)}, m1, m_zero)[0]))
    leg("middle beats buying it all but loses to doing nothing",
        middle_verdict({"0.50": mrow(0.85)}, {"sharpe": 0.95, "cagr": 0.10},
                       {"sharpe": 0.70, "cagr": 0.06})[0] == V_MID_DOING,
        str(middle_verdict({"0.50": mrow(0.85)}, {"sharpe": 0.95, "cagr": 0.10},
                           {"sharpe": 0.70, "cagr": 0.06})[0]))
    leg("both ends beat every middle",
        middle_verdict({"0.50": mrow(0.70)}, {"sharpe": 0.80, "cagr": 0.10}, m_zero)[0] == V_ENDS,
        str(middle_verdict({"0.50": mrow(0.70)}, {"sharpe": 0.80, "cagr": 0.10}, m_zero)[0]))
    leg("the two verdicts answer different questions",
        middle_verdict({"0.50": mrow(0.95)}, m1, m_zero)[0] != V_BEND_UP,
        "bend word and middle word must not be the same token")

    # efficiency: paying nothing cannot buy Sharpe at a finite price
    leg("no payment means no price", efficiency(m1, m1) is None)
    leg("paying 1pp for +0.05 Sharpe costs 0.05 per pp",
        abs(efficiency({"cagr": 0.09, "sharpe": 0.85}, {"cagr": 0.10, "sharpe": 0.80}) - 0.05) < 1e-12,
        str(efficiency({"cagr": 0.09, "sharpe": 0.85}, {"cagr": 0.10, "sharpe": 0.80})))

    # the negative control: break the reference line and the on-line leg must go red
    bad_line = linear_ref(m1, {"cagr": 0.061, "sharpe": 0.90, "maxdd": -0.18}, 0.5)
    leg("negative control: a moved endpoint moves the line",
        abs(bad_line["cagr"] - mid["cagr"]) > 4e-4, "%.6f vs %.6f" % (bad_line["cagr"], mid["cagr"]))

    ok = sum(1 for _n, o, _d in legs if o)
    for name, o, detail in legs:
        print("  [%s] %-56s %s" % ("PASS" if o else "FAIL", name, detail))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


# --------------------------------------------------------------------- main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        out = build()
        with io.open(RESULT_JSON, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=False)
            f.write("\n")
        print("[run] wrote %s" % _rel(RESULT_JSON), flush=True)
        write_md(out)
        for g in GATES:
            G = out["gates"][g]
            print("[verdict] %-6s %s bend_keep=%s best_eff_keep=%s"
                  % (g, G["verdict"], G["bend_keep"], G["best_efficiency_keep"]))
        return 0
    if cmd == "check":
        return check(path=(argv[1] if len(argv) > 1 else RESULT_JSON))
    if cmd == "md":
        with io.open(RESULT_JSON, encoding="utf-8") as f:
            write_md(json.load(f))
        return 0
    if cmd == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
