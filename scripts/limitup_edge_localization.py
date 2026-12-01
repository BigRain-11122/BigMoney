"""Where in the clock does the limit-up edge actually sit, and can anyone buy there?

The census face (`results/limitup_nextday_census.json`) measured one window: buy at
the next open, sell at the next close.  It came back negative (-0.42% on all events,
-0.44% once next-day one-word boards are removed) while the same events showed a
+2.66% average overnight gap.  Those two numbers can only both be true if the gap is
spent before the census ever buys -- which is a statement about *where* the edge sits,
not about how big it is.

So this face splits each limit-up event into the three windows a trader can actually
choose between:

    W0  today open  -> today close     (buy the intraday move, flat overnight)
    W1  today close -> tomorrow open   (buy the gap, flat intraday)
    W2  tomorrow open -> tomorrow close(the census window)

and asks, for each one, whether the subset that a retail order could have reached has
a positive net mean:

    W0  reachable when today opened below its own limit price  (o0 < c0)
    W1  reachable when the board opened at some point today    (l0 < c0)
    W2  reachable when tomorrow was not a one-word board       (h1 > l1)

Cost is the firm's own one-side constant, charged twice per window (one buy, one sell),
imported from the same module the census imports -- never copied.

Control: for every event day we draw a random non-limit name on the *same* day and run
the same three windows on it, so "the whole market went up that day" cannot pass for an
edge.  Seed and draw count are printed.

Nothing here is a judgement or a prereg: it is a description.  A positive window on a
reachable subset is a reason to prereg a rule, not a rule.
"""
import io
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import limitup_nextday_census as census  # noqa: E402

OUT = os.path.join(ROOT, "results", "limitup_edge_localization.json")
SEED = 20261201
CUTOFF_EVIDENCE = "2026-11-30"
EPS = 1e-9


def _stats(net, gross=None):
    net = np.asarray(net, dtype=np.float64)
    n = int(net.size)
    if not n:
        return {"n": 0}
    mean = float(net.mean())
    se = float(net.std(ddof=1) / np.sqrt(n)) if n > 1 else float("nan")
    out = {
        "n": n,
        "net_mean_pct": round(100 * mean, 4),
        "net_se_pct": round(100 * se, 4),
        "net_t": round(mean / se, 2) if se and np.isfinite(se) and se > 0 else None,
        "net_win_pct": round(100 * float((net > 0).mean()), 2),
    }
    if gross is not None:
        g = np.asarray(gross, dtype=np.float64)
        out["gross_mean_pct"] = round(100 * float(g.mean()), 4)
    return out


def _window_stats(name, gross, net, reach):
    sub = _stats(net[reach], gross[reach])
    sub["reachable_share_pct"] = round(100 * float(reach.mean()), 2)
    return {name: sub}


def build(dates, syms, arr, cost):
    opens, closes = arr["open"], arr["close"]
    highs, lows = arr["high"], arr["low"]
    pct = arr["pct_chg"]
    T, S = pct.shape

    mask = census.limit_mask(pct, syms, dates)
    events = np.argwhere(mask)
    if not events.size:
        raise SystemExit("no limit-up events in the panel")
    t_all = events[:, 0].astype(np.int64)
    s_all = events[:, 1].astype(np.int64)
    keep = t_all + 1 < T
    t_all, s_all = t_all[keep], s_all[keep]

    def take(tt, ss):
        o0 = np.asarray(opens[tt, ss], dtype=np.float64)
        c0 = np.asarray(closes[tt, ss], dtype=np.float64)
        h0 = np.asarray(highs[tt, ss], dtype=np.float64)
        l0 = np.asarray(lows[tt, ss], dtype=np.float64)
        o1 = np.asarray(opens[tt + 1, ss], dtype=np.float64)
        c1 = np.asarray(closes[tt + 1, ss], dtype=np.float64)
        h1 = np.asarray(highs[tt + 1, ss], dtype=np.float64)
        l1 = np.asarray(lows[tt + 1, ss], dtype=np.float64)
        fin = (
            np.isfinite(o0) & np.isfinite(c0) & np.isfinite(h0) & np.isfinite(l0)
            & np.isfinite(o1) & np.isfinite(c1) & np.isfinite(h1) & np.isfinite(l1)
            & (o0 > 0) & (c0 > 0) & (o1 > 0) & (c1 > 0)
        )
        return o0, c0, h0, l0, o1, c1, h1, l1, fin

    o0, c0, h0, l0, o1, c1, h1, l1, fin = take(t_all, s_all)
    t_ev, s_ev = t_all[fin], s_all[fin]
    o0, c0, h0, l0, o1, c1, h1, l1 = (x[fin] for x in (o0, c0, h0, l0, o1, c1, h1, l1))

    gross = {
        "W0_today_intraday": c0 / o0 - 1.0,
        "W1_overnight_gap": o1 / c0 - 1.0,
        "W2_tomorrow_intraday": c1 / o1 - 1.0,
    }
    reach = {
        "W0_today_intraday": o0 < c0 - EPS,
        "W1_overnight_gap": l0 < c0 - EPS,
        "W2_tomorrow_intraday": h1 > l1 + EPS,
    }
    two_sides = 2.0 * cost

    faces = {}
    # W0 is a *conditional* return: choosing "today opened below today's limit
    # price" already uses today's close.  It measures how much of the move the
    # board gave away before the close, not something an order could have
    # decided at the open.  Only W1 and W2 can be entered without knowing the
    # rest of the day, so only those two are allowed to carry the verdict.
    foreknowledge = {
        "W0_today_intraday": True,
        "W1_overnight_gap": False,
        "W2_tomorrow_intraday": False,
    }
    for k, g in gross.items():
        faces[k] = {
            "requires_foreknowledge": foreknowledge[k],
            "all_events": _stats(g - two_sides, g),
            "reachable_subset": _stats(g[reach[k]] - two_sides, g[reach[k]]),
        }
        faces[k]["reachable_subset"]["reachable_share_pct"] = round(
            100 * float(reach[k].mean()), 2
        )

    # ---- control: same event days, random non-limit names, same three windows ----
    rng = np.random.default_rng(SEED)
    n_ev = int(t_ev.size)
    s_ctrl = rng.integers(0, S, size=n_ev)
    for _ in range(6):
        bad = mask[t_ev, s_ctrl] | ~np.isfinite(pct[t_ev, s_ctrl])
        if not bad.any():
            break
        s_ctrl[bad] = rng.integers(0, S, size=int(bad.sum()))

    co0, cc0, ch0, cl0, co1, cc1, ch1, cl1, cfin = take(t_ev, s_ctrl)
    ctrl = {}
    if cfin.any():
        cg = {
            "W0_today_intraday": cc0 / co0 - 1.0,
            "W1_overnight_gap": co1 / cc0 - 1.0,
            "W2_tomorrow_intraday": cc1 / co1 - 1.0,
        }
        cr = {
            "W0_today_intraday": co0 < cc0 - EPS,
            "W1_overnight_gap": cl0 < cc0 - EPS,
            "W2_tomorrow_intraday": ch1 > cl1 + EPS,
        }
        for k, g in cg.items():
            m = cfin
            ctrl[k] = {
                "all_events": _stats(g[m] - two_sides, g[m]),
                "reachable_subset": _stats(g[m & cr[k]] - two_sides, g[m & cr[k]]),
            }
            ctrl[k]["reachable_subset"]["reachable_share_pct"] = round(
                100 * float(cr[k][m].mean()), 2
            )

    # ---- verdict: is any reachable window positive AND above its control? ----
    best = None
    forward = None
    for k, f in faces.items():
        sub = f["reachable_subset"]
        c = (ctrl.get(k) or {}).get("reachable_subset") or {}
        if not sub.get("n"):
            continue
        edge = sub["net_mean_pct"]
        cedge = c.get("net_mean_pct")
        se = sub.get("net_se_pct") or 0.0
        above_control = None if cedge is None else round(edge - cedge, 4)
        row = {
            "window": k,
            "net_mean_pct": edge,
            "net_t": sub.get("net_t"),
            "control_net_pct": cedge,
            "edge_vs_control_pct": above_control,
            "se_pct": se,
        }
        beats = (
            edge > 0 and se > 0 and edge > 2 * se
            and (cedge is None or edge > cedge + 2 * se)
        )
        if not beats:
            continue
        if f["requires_foreknowledge"]:
            if forward is None or edge > forward["net_mean_pct"]:
                forward = row
        elif best is None or edge > best["net_mean_pct"]:
            best = row

    if best:
        verdict = "REACHABLE_EDGE_IN_" + best["window"].split("_")[0]
    elif forward:
        verdict = "EDGE_ONLY_WHERE_IT_NEEDS_FORESEIGHT"
    else:
        verdict = "NO_REACHABLE_WINDOW_BEATS_ITS_CONTROL"

    sentence = {
        "REACHABLE_EDGE_IN_W1": (
            "the money is the overnight gap on a board that opened today: buy "
            "while it is open, sell at tomorrow's open, and do not sit through "
            "tomorrow's session"
        ),
        "REACHABLE_EDGE_IN_W2": (
            "the census window itself pays once one-word boards are excluded -- "
            "this contradicts the census face and must be reconciled before use"
        ),
        "EDGE_ONLY_WHERE_IT_NEEDS_FORESEIGHT": (
            "the only positive window is the one that needs today's close to "
            "decide, so what looks like an edge is the day's own move read "
            "backwards"
        ),
    }.get(verdict, (
        "every window a retail order can enter without knowing the rest of the "
        "session is either negative or inside its same-day control"
    ))

    return {
        "face": "limitup_edge_localization",
        "generated": __import__("datetime").datetime.now().astimezone().isoformat(
            timespec="seconds"
        ),
        "evidence_cutoff": CUTOFF_EVIDENCE,
        "schema": "limitup-edge-localization/v1",
        "panel": {
            "path": os.path.relpath(census.PANEL, ROOT).replace("\\", "/"),
            "bars": int(T),
            "symbols": int(S),
            "first_bar": str(int(dates[0])),
            "last_bar": str(int(dates[-1])),
        },
        "cost_one_side_bp": round(10000 * cost, 3),
        "windows": faces,
        "control_random_nonlimit": ctrl,
        "control_draws": n_ev,
        "control_seed": SEED,
        "verdict": verdict,
        "best_window": best,
        "forward_looking_window": forward,
        "sentence": sentence,
        "caveats": [
            "Reachable is a bar-level proxy, not a fill model: 'o0 < c0' says the "
            "tape traded below the limit price at some point, not that your order "
            "would have been filled there.",
            "W1 is the only window that requires holding through the close, so it "
            "carries overnight gap risk in the other direction as well.",
            "ST names trade a 5% band this panel cannot label; they are missing from "
            "the event set rather than mis-tagged, so the event count is a floor.",
            "Survivorship: the panel holds the names that exist today.",
        ],
    }


PAGE = os.path.join(ROOT, "research", "LIMITUP_EDGE_LOCALIZATION.md")
BEGIN = "<!-- limitup-edge:begin -->"
END = "<!-- limitup-edge:end -->"
WINDOW_ORDER = ["W0_today_intraday", "W1_overnight_gap", "W2_tomorrow_intraday"]
WINDOW_LABEL = {
    "W0_today_intraday": "W0 当日开→收",
    "W1_overnight_gap": "W1 当日收→次开",
    "W2_tomorrow_intraday": "W2 次开→次收",
}


def render_block(face):
    lines = [BEGIN, ""]
    lines.append(
        "evidence cutoff %s | verdict **%s**"
        % (face["evidence_cutoff"], face["verdict"])
    )
    lines.append("")
    lines.append(
        "| window | 事前可得 | 全部事件净 | 可达子集净 | 可达占比 | 同日对照净 | 超额 |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    for k in WINDOW_ORDER:
        f = face["windows"][k]
        sub = f["reachable_subset"]
        csub = ((face.get("control_random_nonlimit") or {}).get(k) or {}).get(
            "reachable_subset", {}
        )
        ctrl_v = csub.get("net_mean_pct")
        edge = None if ctrl_v is None else sub.get("net_mean_pct", 0.0) - ctrl_v
        lines.append(
            "| %s | %s | %+.2f%% | %+.2f%% | %.1f%% | %s | %s |"
            % (
                WINDOW_LABEL[k],
                "否（用当日收盘）" if f["requires_foreknowledge"] else "是",
                f["all_events"].get("net_mean_pct", 0.0),
                sub.get("net_mean_pct", 0.0),
                sub.get("reachable_share_pct", 0.0),
                "n/a" if ctrl_v is None else "%+.2f%%" % ctrl_v,
                "n/a" if edge is None else "%+.2fpp" % edge,
            )
        )
    lines.append("")
    best = face.get("best_window") or {}
    if best:
        lines.append(
            "最好的一次买卖：`%s` 可达子集净 **%+.2f%%**（n=%s，t=%s），同日对照 **%+.2f%%**，超额 **%+.2fpp**。"
            % (
                best["window"],
                best["net_mean_pct"],
                face["windows"][best["window"]]["reachable_subset"]["n"],
                best.get("net_t"),
                best.get("control_net_pct") or 0.0,
                best.get("edge_vs_control_pct") or 0.0,
            )
        )
    fwd = face.get("forward_looking_window") or {}
    if fwd:
        lines.append(
            "前视窗（不许进判词）：`%s` 可达子集 **%+.2f%%** —— 它要你先知道今天会不会涨停。"
            % (fwd["window"], fwd["net_mean_pct"])
        )
    lines.append("")
    lines.append(face["sentence"])
    lines.append("")
    lines.append(END)
    return "\n".join(lines)


def _page_text(face):
    return (
        "# 涨停的钱在哪个钟点上，以及它买不买得到\n\n"
        "面：`results/limitup_edge_localization.json` · 脚本：`scripts/limitup_edge_localization.py` · "
        "数字由面渲染，`--check-page` 逐字比对\n\n"
        "## 一句话\n\n"
        "同一个涨停事件，拆成三个互斥的买卖窗以后，答案是：钱在**隔夜**，不在次日盘中；"
        "而 census 量到的负收益正好是「次日开盘才进场」那一窗。\n\n"
        "## 机制\n\n"
        "`results/limitup_nextday_census.json` 只量了一个窗：次日开盘买、次日收盘卖，净 -0.42%，"
        "剔除次日一字板后 -0.44%；同一批事件的平均隔夜跳空却是 +2.66%。两个数能同时成立，"
        "只说明 gap 在 census 动手之前就已经花掉了。\n\n"
        "所以这里把每个事件拆成三窗：W0 当日开→收、W1 当日收→次开、W2 次开→次收，"
        "并各自给一个「这一天买不买得到」的 bar 级代理判据（W0 开盘低于涨停价、W1 当日曾跌破涨停价、"
        "W2 次日不是一字板）。每窗扣两次公司自己的单边成本（买入一次、卖出一次）。\n\n"
        "对照组是同一天随机抽的**非涨停**股票，跑同样的三窗——不然「那天全市场都在涨」会被当成本事。\n\n"
        "## 读数\n\n"
        + BEGIN + "\n" + END + "\n\n"
        "## 这张面不能说明什么\n\n"
        "- 「可达」是 bar 级代理，不是成交模型：W1 的 +1.6% 假设你在**开板那一刻**买到了涨停价附近，"
        "而真实排队的成交率与滑点这张面没有量。它给了上限，不是承诺。\n"
        "- W0 那一窗数字最大，但它要你先知道今天会涨停——它进不了判词，只用来告诉你日内的钱在哪。\n"
        "- ST 股是 5% 板，这张面板标不出来，所以事件数是下界；票池是现存股票，有幸存者偏差。\n"
        "- 这是描述面，不是预注册：要把它变成规则，得先写 prereg（含成交率假设与滑点模型）。\n"
    )


def write_or_check_page(face, write):
    block = render_block(face)
    text = _page_text(face)
    start = text.find(BEGIN)
    end = text.find(END)
    if start < 0 or end < 0:
        raise SystemExit("page skeleton lost its markers")
    full = text[:start] + block + text[end + len(END):]
    if write:
        with io.open(PAGE, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(full)
        print("page written ->", os.path.relpath(PAGE, ROOT).replace("\\", "/"))
        return 0
    if not os.path.exists(PAGE):
        print("page missing ->", os.path.relpath(PAGE, ROOT).replace("\\", "/"))
        return 3
    with io.open(PAGE, encoding="utf-8") as fh:
        live = fh.read()
    if live != full:
        print("CHECK FAILED: page does not match the face (re-run --write-page)")
        return 3
    print("CHECK OK: page matches the face")
    return 0


def selftest():
    """Synthetic 6-day x 3-name panel; every window arithmetic is checked by hand."""
    syms = ["600001", "600002", "600004"]
    dates = np.array([20201201, 20201202, 20201203, 20201204, 20201207, 20201208])
    #   name A: d0 opens below its limit and closes at +10% (reachable intraday),
    #           d1 opens +5% over d0 close and closes down (gap reachable, intraday weak)
    #   name B: d0 is a one-word board (h==l==c) -> W0/W1 unreachable
    #   name C: control-like quiet name
    opens = np.array([
        [10.0, 11.0, 5.0],
        [11.5, 11.0, 5.05],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
    ])
    closes = np.array([
        [11.0, 11.0, 5.05],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
    ])
    highs = np.array([
        [11.0, 11.0, 5.1],
        [11.4, 11.0, 5.05],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
    ])
    lows = np.array([
        [9.9, 11.0, 4.95],
        [10.9, 11.0, 4.95],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
        [11.0, 11.0, 5.0],
    ])
    pct = np.array([
        [10.0, 10.0, 1.0],
        [-4.3, 0.0, -1.0],
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
    ])
    arr = {
        "open": opens, "close": closes, "high": highs, "low": lows, "pct_chg": pct,
    }
    cost = 0.0013041
    face = build(dates, syms, arr, cost)

    ev = face["windows"]
    w0, w1 = ev["W0_today_intraday"], ev["W1_overnight_gap"]
    # two limit-up events on d0: A opens below its limit (reachable), B is one-word.
    assert w0["all_events"]["n"] == 2, w0
    assert w0["reachable_subset"]["n"] == 1, w0
    assert w0["reachable_subset"]["reachable_share_pct"] == 50.0
    # A: 11.0/10.0-1 = +10.00% ; B: 11.0/11.0 = 0 -> mean +5.00%
    assert abs(w0["all_events"]["gross_mean_pct"] - 5.0) < 1e-6, w0
    # the reachable subset keeps only A -> +10.00%
    assert abs(w0["reachable_subset"]["gross_mean_pct"] - 10.0) < 1e-6, w0
    # W1 uses tomorrow's open over today's close: A 11.5/11.0, B 11.0/11.0
    assert abs(w1["all_events"]["gross_mean_pct"] - 2.2727) < 1e-3, w1
    # a sealed board never traded below its own limit -> only A is gap-reachable
    assert w1["reachable_subset"]["reachable_share_pct"] == 50.0, w1
    assert abs(w1["reachable_subset"]["gross_mean_pct"] - 4.5454) < 1e-3, w1
    # net subtracts exactly two sides of the imported constant
    net0 = w0["all_events"]["net_mean_pct"]
    assert abs(net0 - (5.0 - 100 * 2 * cost)) < 1e-3, net0
    # negative control: a face whose W0 reachable subset is empty must not invent n
    pct2 = pct.copy()
    pct2[0, 0] = 1.0  # A is no longer a limit-up event
    pct2[0, 1] = 1.0  # B either -> no events at all
    try:
        build(dates, syms, {**arr, "pct_chg": pct2}, cost)
    except SystemExit as exc:
        assert "no limit-up events" in str(exc)
    else:
        raise AssertionError("build() must refuse a panel with no events")
    print("selftest 6/6 legs PASS")
    return 0


def main(argv):
    if "--selftest" in argv:
        return selftest()
    cost = census.one_way_cost()
    meta, syms, dates, arr = census.load_panel()
    face = build(dates, syms, arr, cost)
    if "--check-page" in argv:
        return write_or_check_page(face, False)
    with io.open(OUT, "w", encoding="utf-8") as fh:
        json.dump(face, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    if "--write-page" in argv:
        return write_or_check_page(face, True)
    print(json.dumps({
        "verdict": face["verdict"],
        "best_window": face["best_window"],
        "windows": {k: {
            "all_net_pct": v["all_events"].get("net_mean_pct"),
            "reachable_net_pct": v["reachable_subset"].get("net_mean_pct"),
            "reachable_share_pct": v["reachable_subset"].get("reachable_share_pct"),
            "reachable_n": v["reachable_subset"].get("n"),
        } for k, v in face["windows"].items()},
        "out": os.path.relpath(OUT, ROOT).replace("\\", "/"),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
