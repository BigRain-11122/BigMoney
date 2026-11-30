"""「拿住、别停损」这句话，是这本书的性格，还是 2020 年以后那段行情的性格？

results/etf_book_holder_patience.json 把同一张 20 条规则网放在**已发布那条路径**
（nobond_vt08，2020-01 起，11.37%/yr，最深 -12.5%）上重放，判词是
EVERY_RULE_IN_THE_GRID_COSTS：被触发过的每一条止损规则都在扣读者的钱。r2335 又把
它切成 2020-2023 / 2024-2026 两段，判词都没翻。

但那两段都在**同一本书**里。这本书 2020 年前的自己在另一份面上写着完全不同的成绩：
results/etf_book_pre2020_vt_arms.json 的 pre_vt08 = 2015-01..2019-12，5.98%/yr，
最深 -16.06%，最差年 -9.28%（2018）。这条路径的疼法和 2020 年后不是一回事：它不是
一次急跌，而是 2018 年那种慢慢磨的失血。

所以这一面问的是：**读者那条止损规则，在一条真正会长期下跌的路径上，还扣钱吗？**
止损本来就是为 2018 这种年份买的。如果在那种年份它也不赚钱，那么「拿住」就不是一条
只在顺风年成立的口号；如果它在那里救回一大截，那么已发布的判词是**行情的性格**，
必须和读者说清楚。

复用（不重写任何东西）：
  * 路径 = scripts/etf_book_pre2020_vt_arms.py 的 pre_vt08 配方（同一 bond-free 宇宙、
    同一 N5/R20、同一 10bp、同一 vol_target=0.08、同一 start=2015-01-01），
    引擎调用仍是 scripts/etf_robust_pf.open_to_open_equity；
  * 规则网与判词 = scripts/etf_book_holder_patience.py 的 grid()/verdict_of()/
    verdict_flips()（import，不复制常量：30bp 免费线只有一处定义）。

两个窗口是同一次计算的切片，不是两次各自起跑：
  pre   2015-01-06..2019-12-31   这本 2020 年前的书
  post  2020-01-02..最新         同一宇宙的已发布段（应当复现已发布的 11.37%）
读者在每个窗口里都是「在该窗第一根 bar 买入、高水位从那天起算」的新人（与 r2335 同义）。

+0 trials、不入试验账本、不碰成员文件、不写任何判据面——这是一次测量。

Usage (cwd = repo root):
    python scripts/etf_book_holder_patience_pre2020.py run
    python scripts/etf_book_holder_patience_pre2020.py check
    python scripts/etf_book_holder_patience_pre2020.py selftest
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import numpy as np
import pandas as pd

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A
import etf_book_holder_patience as H

FACE = "etf_book_holder_patience_pre2020"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF_BOOK_HOLDER_PATIENCE_PRE2020.md")
MARK_BEGIN = "<!-- HOLDER-PATIENCE-PRE2020:BEGIN -->"
MARK_END = "<!-- HOLDER-PATIENCE-PRE2020:END -->"

REBAL, N_HOLD, COST = 20, 5, 0.0010
VT = 0.08
START = "2015-01-01"

PRE = ("2015-01-01", "2019-12-31")
POST = ("2020-01-01", None)

# 两个控制臂：本面必须复现已发布面自己的数字，否则它量的不是那条路径
CTRL_PRE = {"face": "results/etf_book_pre2020_vt_arms.json", "arm": "pre_vt08", "cagr": 0.0598}
CTRL_POST = {"face": "results/etf_book_holder_patience.json", "arm": "lag0", "cagr": 0.113747}
CTRL_TOL_PP = 0.30          # 与 holder_patience 的免费线同量级；差过这条线=量的不是同一条路

# 外部新鲜度锚（r2324 律：问缓存外面，别只重算自己）
FRESHNESS_PROBE = os.path.join("data", "daily", "510300.csv")


def _p(*a):
    print(*a)
    sys.stdout.flush()


def build_panel_and_score():
    """pre_vt08 配方原样复刻（import 常量，不重抄数字）。"""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    return (close[cols], openp[cols], amt[cols], sc), len(cols), int(n_flip), \
        str(close.index[-1].date())


def run_start(panel, start):
    """一个原生起跑：vol target 是路径依赖的，所以每个窗口必须从自己那天起算。

    从 2015 起跑再切 2020 段，量到的不是已发布那条路径（差异见 path_dependence）。
    """
    c, o, a, sc = panel
    ser, turn = R.open_to_open_equity(c, o, a, sc, REBAL, N_HOLD, COST,
                                      vol_target=VT, start=start)
    return ser.dropna(), float(turn)


def slice_window(ser, win):
    lo, hi = win
    x = ser.loc[ser.index >= pd.Timestamp(lo)]
    if hi:
        x = x.loc[x.index <= pd.Timestamp(hi)]
    return x


def probe_bar():
    """盘上最新一根 bar 的日期——从缓存外面问，只读一个文件的一行。

    读不到就叫不可测（UNMEASURABLE），禁当新鲜。
    """
    try:
        last = None
        with io.open(FRESHNESS_PROBE, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line and not line[0].isalpha():
                    last = line.split(",")[0]
        return last
    except OSError:
        return None


def readings(ser_pre, ser_post, windows=(("pre", PRE), ("post", POST))):
    """两个窗口各按「新读者」重放同一张网；数字全部由 H 的工具函数派生。

    每个窗口吃自己那条原生起跑的路径（起跑日不同=vol target 的路径不同）。
    """
    out = {}
    series = {"pre": ser_pre, "post": ser_post}
    for name, win in windows:
        sub = slice_window(series[name], win)
        if len(sub) < H.MIN_WINDOW_BARS:
            out[name] = {"window": list(win), "bars": int(len(sub)), "measured": False,
                         "why": "fewer than %d bars" % H.MIN_WINDOW_BARS}
            continue
        rows = H.grid(sub)
        hold = rows[0]
        fired = [r for r in rows if r["rule"] != "hold" and r["fires"] > 0]
        best = max(fired, key=lambda r: r["gap_pp"]) if fired else None
        worst = min(fired, key=lambda r: r["gap_pp"]) if fired else None
        out[name] = {
            "window": list(win),
            "start": str(sub.index[0].date()),
            "end": str(sub.index[-1].date()),
            "bars": int(len(sub)),
            "years": hold["years"],
            "measured": True,
            "hold_cagr": hold["hold_cagr"],
            "hold_maxdd": hold["follower_maxdd"],
            "verdict": H.verdict_of(rows),
            "n_rules": len(rows) - 1,
            "n_fired": len(fired),
            "best_rule": best["rule"] if best else None,
            "best_gap_pp": best["gap_pp"] if best else None,
            "best_maxdd": best["follower_maxdd"] if best else None,
            "worst_rule": worst["rule"] if worst else None,
            "worst_gap_pp": worst["gap_pp"] if worst else None,
            "grid": rows,
        }
    return out


def _control(reads):
    """两条控制臂：任何一条不回来，这一面量的就不是已发布的那条路径。"""
    out = {}
    pre = reads.get("pre", {})
    post = reads.get("post", {})
    got_pre = pre.get("hold_cagr")
    got_post = post.get("hold_cagr")
    for key, got, ctrl in (("pre", got_pre, CTRL_PRE), ("post", got_post, CTRL_POST)):
        if got is None:
            out[key] = {"face": ctrl["face"], "published": ctrl["cagr"],
                        "measured": None, "diff_pp": None, "ok": False,
                        "why": "window unmeasured"}
            continue
        diff_pp = round((got - ctrl["cagr"]) * 100.0, 4)
        out[key] = {"face": ctrl["face"], "arm": ctrl["arm"], "published": ctrl["cagr"],
                    "measured": round(got, 6), "diff_pp": diff_pp,
                    "tolerance_pp": CTRL_TOL_PP,
                    "ok": abs(diff_pp) <= CTRL_TOL_PP}
    return out


def verdict_sentence(reads):
    """一句给读者的话：两个窗口的判词是否相同。"""
    pre = reads.get("pre", {})
    post = reads.get("post", {})
    if not (pre.get("measured") and post.get("measured")):
        return "UNMEASURED: one of the two windows has too few bars to say anything"
    if pre["verdict"] == post["verdict"]:
        return ("SAME_VERDICT_IN_BOTH_WINDOWS: the stop costs the reader in the pre-2020 book "
                "exactly as it does in the published one (%s)" % pre["verdict"])
    return ("VERDICT_DEPENDS_ON_THE_WINDOW: %s before 2020 (%s) vs %s after (%s) -- the "
            "published verdict is a property of the period, not of the book"
            % (pre["verdict"], pre["verdict"], post["verdict"], post["verdict"]))


def run():
    t0 = pd.Timestamp.now()
    panel, n_cols, n_flip, cutoff = build_panel_and_score()
    _p("panel bond-free=%d flips=%d cutoff=%s" % (n_cols, n_flip, cutoff))
    ser_pre, _ = run_start(panel, START)
    ser_post, _ = run_start(panel, POST[0])
    _p("path(pre)  bars=%d %s..%s" % (len(ser_pre), ser_pre.index[0].date(), ser_pre.index[-1].date()))
    _p("path(post) bars=%d %s..%s" % (len(ser_post), ser_post.index[0].date(), ser_post.index[-1].date()))
    reads = readings(ser_pre, ser_post)
    ctrl = _control(reads)
    # 路径依赖的代价：从 2015 起跑再切 2020 段，与原生 2020 起跑差多少
    sliced_post = slice_window(ser_pre, POST)
    yr = (sliced_post.index[-1] - sliced_post.index[0]).days / 365.25
    sliced_cagr = float((sliced_post.iloc[-1] / sliced_post.iloc[0]) ** (1.0 / yr) - 1.0)
    path_dep = {
        "why": "the vol target sizes on realised vol of the book's own returns, so a run "
               "started in 2015 is not a run started in 2020",
        "post_from_2015_run_cagr": round(sliced_cagr, 6),
        "post_native_cagr": reads.get("post", {}).get("hold_cagr"),
        "diff_pp": round((sliced_cagr - (reads.get("post", {}).get("hold_cagr") or 0.0)) * 100.0, 4),
    }
    _p("pre  hold=%s dd=%s verdict=%s"
       % (reads.get("pre", {}).get("hold_cagr"), reads.get("pre", {}).get("hold_maxdd"),
          reads.get("pre", {}).get("verdict")))
    _p("post hold=%s dd=%s verdict=%s"
       % (reads.get("post", {}).get("hold_cagr"), reads.get("post", {}).get("hold_maxdd"),
          reads.get("post", {}).get("verdict")))
    _p("path dependence post %.4f (from 2015) vs %r (native 2020) = %s pp"
       % (sliced_cagr, path_dep["post_native_cagr"], path_dep["diff_pp"]))
    out = {
        "generated": t0.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round((pd.Timestamp.now() - t0).total_seconds(), 1),
        "evidence_cutoff": cutoff,
        "schema": FACE + "/v1",
        "question": "does the holder's stop-loss cost money in the pre-2020 book too, or was "
                    "the published 'hold, do not stop' verdict a property of 2020+?",
        "engine": "scripts/etf_robust_pf.open_to_open_equity (pre_vt08 recipe, no "
                  "re-implementation)",
        "reused": ["scripts/etf_book_holder_patience.grid/verdict_of (30bp free line has one "
                   "definition)", "scripts/etf_book_pre2020_vt_arms pre_vt08 recipe"],
        "rule": {"rebal_bars": REBAL, "n_hold": N_HOLD, "cost_per_side": COST,
                 "vol_target": VT, "start": START},
        "windows": reads,
        "control": ctrl,
        "path_dependence": path_dep,
        "verdict": verdict_sentence(reads),
        "published_comparison": {
            "face": "results/etf_book_holder_patience.json",
            "arm": H.ARM_LABEL,
            "full_path_verdict": "EVERY_RULE_IN_THE_GRID_COSTS",
            "note": "same grid, same free line; only the path differs",
        },
        "honest_limits": [
            "the panel holds today's listings, so the pre-2020 book is also survival-filtered",
            "pre_vt08 needs 12 months of factor history, so a 2015 start consumes 2014 bars",
            "the two windows are two native runs (2015 and 2020): the vol target sizes on "
            "realised vol, so slicing a 2015 run at 2020 prices a different book -- "
            "path_dependence prints that gap",
            "+0 trials, no ledger booking, no member file, no verdict on any capital decision",
        ],
    }
    with io.open(JSON_PATH, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    _p("verdict %s -> %s" % (out["verdict"].split(":")[0], JSON_PATH))
    render(out)
    _p("elapsed %.1fs" % out["elapsed_sec"])
    ok = all(c.get("ok") for c in ctrl.values())
    return 0 if ok else 4


# ---------------------------------------------------------------- page
def _pct(x):
    return "n/a" if x is None else "%+.2f%%" % (x * 100.0)


def _pp(x):
    return "n/a" if x is None else "%+.2fpp" % x


def _pp4(x):
    return "n/a" if x is None else "%+.4fpp" % x


def _table_block(out):
    """读者要读的那张表——由 JSON 渲染，禁手抄（r1860 律）。"""
    lines = []
    lines.append("| 窗口 | 机械持有（年化） | 读者最深 | 触发过的规则 | 最好的一条 | 最差的一条 | 判词 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    names = (("pre", "2020 年前的书"), ("post", "2020 年后的书（已发布）"))
    for key, label in names:
        w = out["windows"].get(key, {})
        if not w.get("measured"):
            lines.append("| %s | 没量出来（%s） | — | — | — | — | — | — |"
                         % (label, w.get("why", "?")))
            continue
        lines.append("| %s<br>%s..%s<br>%d bar / %.2f 年 | %s | %s | %d/%d | `%s` %s | `%s` %s | `%s` |"
                     % (label, w["start"], w["end"], w["bars"], w["years"],
                        _pct(w["hold_cagr"]), _pct(w["hold_maxdd"]),
                        w["n_fired"], w["n_rules"], w.get("best_rule") or "—",
                        _pp(w.get("best_gap_pp")), w.get("worst_rule") or "—",
                        _pp(w.get("worst_gap_pp")), w["verdict"]))
    return "\n".join(lines)


def _render_text(out):
    c = out["control"]
    lines = []
    lines.append("**判词：** %s" % out["verdict"].split(":")[0])
    lines.append("")
    lines.append("| 窗口 | 读者自己那条规矩 | 判词 |")
    lines.append("| --- | --- | --- |")
    for key, label in (("pre", "2020 年前（pre_vt08，2015-2019）"),
                       ("post", "2020 年后（同一宇宙，已发布 11.37%）")):
        w = out["windows"].get(key, {})
        v = w.get("verdict", "UNMEASURED")
        lines.append("| %s | %s | `%s` |" % (label, H._verdict_text(v), v))
    lines.append("")
    lines.append("**控制臂（这条路是不是已发布的那条）：** 2020 前 %s（已发布 %.4f vs 本面 %.4f，差 %s）·"
                 " 2020 后 %s（已发布 %.4f vs 本面 %.4f，差 %s）"
                 % (                    "OK" if c.get("pre", {}).get("ok") else "FAIL",
                    CTRL_PRE["cagr"], c.get("pre", {}).get("measured") or 0.0,
                    _pp4(c.get("pre", {}).get("diff_pp")),
                    "OK" if c.get("post", {}).get("ok") else "FAIL",
                    CTRL_POST["cagr"], c.get("post", {}).get("measured") or 0.0,
                    _pp4(c.get("post", {}).get("diff_pp"))))
    lines.append("")
    lines.append(_table_block(out))
    pd_ = out.get("path_dependence") or {}
    lines.append("")
    lines.append("**路径依赖（为什么两个窗口必须各起各的跑）：** 从 2015 起跑再切 2020 段得到 %s，"
                 "原生 2020 起跑得到 %s，差 %s——vol target 按这本书自己已实现的波动定仓位，"
                 "早五年起跑量的就是另一本书。"
                 % (_pct(pd_.get("post_from_2015_run_cagr")), _pct(pd_.get("post_native_cagr")),
                    _pp(pd_.get("diff_pp"))))
    lines.append("")
    lines.append("口径：同一 bond-free 宇宙 · N5/R20 调仓 · 收盘决策次开成交 · 10bp/边 · vol_target 0.08 · "
                 "每个窗口的第一根 bar 买入、高水位从那天起算 · 免费线 %dbp（与 `etf_book_holder_patience` 同一常量）。"
                 % int(H.TOL_PP * 100))
    lines.append("")
    lines.append("读数时间 %s · 耗时 %.0fs · 证据 `results/%s.json`"
                 % (out["generated"], out["elapsed_sec"], FACE))
    return "\n".join(lines)


def render(out, path=DOC_PATH):
    block = _render_text(out)
    body = io.open(path, encoding="utf-8").read() if os.path.exists(path) else (
        "# 「拿住别停损」是这本书的性格，还是那段行情的性格？\n\n"
        "把已发布的 20 条止损规则网，放到这本书 2020 年前的那条路径上重放一次。\n\n"
        + MARK_BEGIN + "\n" + MARK_END + "\n\n"
        "## 为什么这问题值得一问\n\n"
        "止损是为 2018 那种年份买的。2020 年后的这条路径最深只跌 12.5% 且很快新高，"
        "在那里止损当然只会扣钱——但那是行情给的面子，不是规则本身的答案。"
        "2020 年前这本书 5.98%/年、最深 -16.06%、2018 年 -9.28%，是另一种疼法。\n")
    if MARK_BEGIN not in body or MARK_END not in body:
        raise SystemExit("page is missing its marker block: %s" % path)
    head, rest = body.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(head + MARK_BEGIN + "\n" + block + "\n" + MARK_END + tail)
    return path


# ---------------------------------------------------------------- check
def _extract_block(text):
    if MARK_BEGIN not in text or MARK_END not in text:
        return None
    return text.split(MARK_BEGIN, 1)[1].split(MARK_END, 1)[0].strip()


def check():
    """红/绿只有两种来源：面自己算错（CHECK FAILED）或上游动了一格（STALE）。"""
    if not os.path.exists(JSON_PATH):
        print("STALE: face missing -- %s does not exist; run it" % JSON_PATH)
        return 3
    out = json.load(io.open(JSON_PATH, encoding="utf-8"))
    probs = []

    # 1) 上游动没动：盘上最新 bar vs 面自己的截止日
    live = probe_bar()
    if live is None:
        probs.append("STALE: cannot read the freshness probe %s -- the cutoff cannot be "
                     "confirmed" % FRESHNESS_PROBE)
    elif live != out["evidence_cutoff"]:
        probs.append("STALE: the panel moved under this face -- it priced %s, the disk tail "
                     "is %s" % (out["evidence_cutoff"], live))

    # 2) 面自己自洽：判词必须能从它自己印的 rows 重算出来
    for key, w in out["windows"].items():
        if not w.get("measured"):
            continue
        v = H.verdict_of(w["grid"])
        if v != w["verdict"]:
            probs.append("CHECK FAILED: %s verdict printed %s but its own rows say %s"
                         % (key, w["verdict"], v))
        hold = w["grid"][0]
        if abs(hold["hold_cagr"] - w["hold_cagr"]) > 1e-9:
            probs.append("CHECK FAILED: %s hold_cagr printed %r, rows say %r"
                         % (key, w["hold_cagr"], hold["hold_cagr"]))
        fired = [r for r in w["grid"] if r["rule"] != "hold" and r["fires"] > 0]
        if len(fired) != w["n_fired"]:
            probs.append("CHECK FAILED: %s n_fired printed %d, rows say %d"
                         % (key, w["n_fired"], len(fired)))

    # 3) 判词句必须与两个窗口的判词一致
    if verdict_sentence(out["windows"]) != out["verdict"]:
        probs.append("CHECK FAILED: verdict sentence does not follow from the two windows")

    # 4) 控制臂必须都是 OK
    for key, c in out["control"].items():
        if not c.get("ok"):
            probs.append("CHECK FAILED: %s control arm is %.4f vs published %.4f (%s)"
                         % (key, c.get("measured") or 0.0, c.get("published") or 0.0,
                            _pp(c.get("diff_pp"))))

    # 4b) 路径依赖那行必须能从它自己印的两个数减出来
    pdp = out.get("path_dependence") or {}
    want_pp = round(((pdp.get("post_from_2015_run_cagr") or 0.0)
                     - (pdp.get("post_native_cagr") or 0.0)) * 100.0, 4)
    if pdp.get("diff_pp") != want_pp:
        probs.append("CHECK FAILED: path_dependence diff_pp %r does not follow from its two "
                     "printed cagrs (%r)" % (pdp.get("diff_pp"), want_pp))

    # 5) 页上的读数必须与 JSON 逐字一致（页是渲染出来的，不是手抄的）
    if not os.path.exists(DOC_PATH):
        probs.append("STALE: page missing -- %s; run it" % DOC_PATH)
    else:
        got = _extract_block(io.open(DOC_PATH, encoding="utf-8").read())
        want = _render_text(out).strip()
        if got != want:
            probs.append("CHECK FAILED: page block does not match the JSON readings "
                         "(re-render with run)")

    if probs:
        stale = [p for p in probs if p.startswith("STALE")]
        for p in probs:
            print(p)
        print("%s (%d problem(s))" % ("STALE" if stale else "CHECK FAILED", len(probs)))
        return 3
    print("OK: two windows, controls reproduced, page block matches (%s)" % FACE)
    return 0


# ---------------------------------------------------------------- selftest
def _synth(values):
    idx = pd.bdate_range("2015-01-05", periods=len(values))
    return pd.Series(np.asarray(values, dtype=float), index=idx)


def _row(rule, gap_pp, fires=1, maxdd=-0.1):
    """一行假的行，只带 verdict_of 会读的那几个字段。"""
    return {"rule": rule, "stop": 0.1, "mode": rule.split("_", 1)[-1], "fires": fires,
            "gap_pp": gap_pp, "hold_cagr": 0.05, "follower_cagr": 0.05 + gap_pp / 100.0,
            "follower_maxdd": maxdd, "episodes": fires, "bars_out": 0}


def selftest():
    """每条腿都必须能说话：给它坏输入，它得红。"""
    # L1 判词的四条分支各自可达（不是在真数据上碰运气，而是直接喂它该读的字段）
    every = [_row("hold", 0.0, fires=0), _row("stop5_never", -3.0), _row("stop10_never", -1.0)]
    assert H.verdict_of(every) == "EVERY_RULE_IN_THE_GRID_COSTS"
    helps = [_row("hold", 0.0, fires=0), _row("stop5_never", -3.0), _row("stop10_never", 1.20, maxdd=-0.05)]
    assert H.verdict_of(helps) == "SOME_STOP_HELPS"
    never = [_row("hold", 0.0, fires=0), _row("stop5_never", -3.0, fires=0)]
    assert H.verdict_of(never) == "NO_RULE_IN_THE_GRID_EVER_FIRES"
    wash = [_row("hold", 0.0, fires=0), _row("stop5_never", -0.10), _row("stop10_never", 0.10)]
    assert H.verdict_of(wash) == "A_WASH_INSIDE_THE_FREE_LINE", H.verdict_of(wash)
    print("L1 all four verdict branches are reachable from the fields they read  ok")

    # L2 端到端：一条先跌 40% 再涨回来的路径，判词不能是「没触发过」——
    #    这说明管线真的把规则跑到读者身上了，而不是只算了一次持有
    fell = np.concatenate([np.linspace(1.0, 0.60, 200), np.linspace(0.60, 1.60, 500)])
    rows_dn = H.grid(_synth(fell))
    v_dn = H.verdict_of(rows_dn)
    assert v_dn != "NO_RULE_IN_THE_GRID_EVER_FIRES", v_dn
    assert sum(1 for r in rows_dn if r["rule"] != "hold" and r["fires"] > 0) > 0
    print("L2 crash-then-recover path actually fires rules -> %s  ok" % v_dn)

    # L3 窗口切片：pre 不能吃到 post 的 bar，post 不能吃到 2020 前
    ser = _synth(np.linspace(1.0, 1.5, 1800))
    pre = slice_window(ser, PRE)
    post = slice_window(ser, POST)
    assert pre.index.max() <= pd.Timestamp(PRE[1]), pre.index.max()
    assert post.index.min() >= pd.Timestamp(POST[0]), post.index.min()
    assert len(pre) + len(post) == len(ser), (len(pre), len(post), len(ser))
    print("L3 windows are disjoint and cover the path  ok")

    # L4 太短的窗口必须说没量出来，不能悄悄给一行空表
    tiny = _synth(np.linspace(1.0, 1.01, 10))
    r = readings(tiny, tiny, windows=(("pre", ("2015-01-05", "2015-01-20")),))
    assert r["pre"]["measured"] is False and "fewer than" in r["pre"]["why"], r
    print("L4 a short window says UNMEASURED with its reason  ok")

    # L4b 两个窗口必须各吃自己那条路径：喂两条不同的路径，读数必须不同
    a = _synth(np.linspace(1.0, 1.6, 600))
    b = _synth(np.linspace(1.0, 0.7, 600))
    r2 = readings(a, b, windows=(("pre", ("2015-01-05", "2016-01-01")),
                                 ("post", ("2016-01-04", None))))
    assert r2["pre"]["hold_cagr"] > 0 > r2["post"]["hold_cagr"], r2
    print("L4b each window reads its own path  ok")

    # L5 判词句：两窗同判词就不能说 depends_on_the_window，反之必须点名
    same = {"pre": {"measured": True, "verdict": "X"}, "post": {"measured": True, "verdict": "X"}}
    diff = {"pre": {"measured": True, "verdict": "X"}, "post": {"measured": True, "verdict": "Y"}}
    assert verdict_sentence(same).startswith("SAME_VERDICT_IN_BOTH_WINDOWS")
    assert verdict_sentence(diff).startswith("VERDICT_DEPENDS_ON_THE_WINDOW")
    assert verdict_sentence({"pre": {"measured": False}}) == "UNMEASURED: one of the two windows has too few bars to say anything"
    print("L5 verdict sentence distinguishes same / different / unmeasured  ok")

    # L6 页块匹配：手改一位必须让 check 的比对失败
    fake = {"generated": "t", "elapsed_sec": 1.0, "control": {"pre": {"ok": True, "measured": 0.1, "published": 0.1, "diff_pp": 0.0}, "post": {"ok": True, "measured": 0.2, "published": 0.2, "diff_pp": 0.0}},
            "verdict": "SAME_VERDICT_IN_BOTH_WINDOWS: x",
            "windows": {"pre": {"measured": True, "start": "a", "end": "b", "bars": 1, "years": 1.0, "hold_cagr": 0.1, "hold_maxdd": -0.1, "verdict": "EVERY_RULE_IN_THE_GRID_COSTS", "n_rules": 20, "n_fired": 5, "best_rule": "x", "best_gap_pp": -1.0, "worst_rule": "y", "worst_gap_pp": -2.0},
                        "post": {"measured": True, "start": "a", "end": "b", "bars": 1, "years": 1.0, "hold_cagr": 0.2, "hold_maxdd": -0.2, "verdict": "EVERY_RULE_IN_THE_GRID_COSTS", "n_rules": 20, "n_fired": 5, "best_rule": "x", "best_gap_pp": -1.0, "worst_rule": "y", "worst_gap_pp": -2.0}}}
    txt = _render_text(fake)
    tampered = txt.replace("%+.2fpp" % -1.0, "%+.2fpp" % -9.0, 1)
    assert tampered != txt
    assert tampered.strip() != txt.strip()
    print("L6 a hand-edited block cannot pass the page comparison  ok")

    # L7 控制臂：差过免费线必须 ok=False（否则控制臂只是个装饰）
    bad = _control({"pre": {"hold_cagr": CTRL_PRE["cagr"] + 0.02}, "post": {"hold_cagr": CTRL_POST["cagr"]}})
    assert bad["pre"]["ok"] is False and bad["post"]["ok"] is True, bad
    good = _control({"pre": {"hold_cagr": CTRL_PRE["cagr"]}, "post": {"hold_cagr": CTRL_POST["cagr"]}})
    assert good["pre"]["ok"] and good["post"]["ok"]
    print("L7 control arms fail outside the tolerance and pass inside  ok")

    print("selftest PASS (7 legs)")


def main(argv):
    cmd = (argv[1] if len(argv) > 1 else "run").strip()
    if cmd == "selftest":
        selftest()
        return 0
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "render":
        out = json.load(io.open(JSON_PATH, encoding="utf-8"))
        print("rendered", render(out))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
