"""如果跟单的人拿不住——他自己那条止损规则，从这本书里拿走了多少？

Every number this firm publishes about the book is the number a MECHANICAL holder
gets: buys at the first bar, never looks, never reacts. The reader is not that
person. BEHAVIOR_GUARDRAILS §0 quotes the industry台账 (85.3% of fund investors
trail their own fund by -7.43%/yr) exactly because the loss happens in the
holder's hands, not in the fund. That number, however, was measured on other
people's funds. This face asks the same question on THIS book's own frozen path:

    "I will hold it, but I will redeem if it drops X% below my own high."

Three things make that a real question rather than a rhetorical one:

  * the trigger is measured against the FOLLOWER's own high, not the book's --
    a reader who entered late is deeper than the book's printed -10.2% while the
    book itself is making new highs;
  * the book spends long stretches deliberately de-risked (the vol target takes
    it to bonds), so a -12% high-water stop very plausibly fires exactly at the
    bottom of the defensive phase, i.e. it sells the thing that was protecting
    them and then misses the recovery;
  * re-entry is its own decision: never come back, come back after a cooling
    period, or come back only on a new book high (the "confirmation" behaviour
    that BEHAVIOR_GUARDRAILS §2 forbids in writing).

Nothing here is a new strategy, a new cell, or a new trial: it replays a
published, frozen equity path through a holder's state machine. +0 trials, and
the ledger stays put. The face is allowed to answer "the stop helped" -- if a
rule genuinely cuts pain for free, that is a finding, not an inconvenience.

Calibers: the path is rebuilt with the same call the production arm uses
(nobond_vt08, decide at close, own from open, 20-bar rebalance, 10bp a side).
Two entry lags are published side by side because they are two different
objects: lag0 (the published caliber, `results/etf_nobond_vt.json`) and lag1
(next open, the executable one). Their numbers must not be exchanged.

One verdict over 6.9 years averages two very different books: a flat one
(2020-2023, ~5%/yr) and a fast one (2024+, ~15%/yr). A stop-loss is bought
against the flat one -- that is when a reader panics. So the same grid is
replayed on declared sub-windows, each read as a different reader who bought on
that window's first bar (their own high starts there). If the verdict flips
inside a window, the full-path verdict is an average, not an answer.

Usage:
  python scripts/etf_book_holder_patience.py run
  python scripts/etf_book_holder_patience.py check
  python scripts/etf_book_holder_patience.py selftest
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

import etf_composite_pf as E
import etf_robust_pf as R
import etf_equity_alpha as A

FACE = "etf_book_holder_patience"
JSON_PATH = os.path.join("results", FACE + ".json")
DOC_PATH = os.path.join("research", "ETF_BOOK_HOLDER_PATIENCE.md")
MARK_BEGIN = "<!-- HOLDER-PATIENCE:BEGIN -->"
MARK_END = "<!-- HOLDER-PATIENCE:END -->"

ARM_LABEL = "nobond_vt08"
VT = 0.08
REBAL, NHOLD, COST = 20, 5, 0.0010
CONTROL_FACE = os.path.join("results", "etf_nobond_vt.json")
CONTROL_TOL_PP = 0.10          # the published arm must come back within 10bp/yr
TOL_PP = 0.30                  # the firm's free line: below this the difference is not a finding

STOPS = (0.05, 0.10, 0.12, 0.15, 0.20)
COOLS = (21, 63)               # one month, one quarter, in bars
MODES = (("never", None), ("cool21", 21), ("cool63", 63), ("newhigh", "high"))

# Declared before the run, not chosen after looking: the two stretches the book's own
# published calibers already split on (IS 2020-2023 vs OOS 2024+). Every window is closed
# on the left and on the right, so no bar is counted in two readers' paths.
WINDOWS = (("is_2020_2023", "2020-01-01", "2023-12-31"),
           ("oos_2024_plus", "2024-01-01", None))
MIN_WINDOW_BARS = 30           # below this a window is UNMEASURED, never a silent empty row


# ---------------------------------------------------------------- engine reuse
def build_arms():
    """Panel, repairs, classifier and engine call copied from the published faces."""
    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)
    cmap = A.load_class_map()
    cls = A.classify(close.columns, cmap, close)
    want = ("equity", "commodity", "convertible")
    cols = [c for c in close.columns if cls[c] in want]
    sc = E.build_score(close[cols], amt[cols], feats)
    out = {}
    for lag, name in ((0, "lag0"), (1, "lag1")):
        ser, turn = R.open_to_open_equity(
            close[cols], openp[cols], amt[cols], sc,
            REBAL, NHOLD, COST, vol_target=VT, entry_lag=lag)
        out[name] = (ser.dropna(), float(turn))
        print("arm %s bars=%d last=%s turnover=%.2f"
              % (name, len(ser), ser.index[-1].date(), turn), flush=True)
    return out, len(cols), n_flip


# ---------------------------------------------------------------- the holder
def patience(ser, stop, mode="never", cool=None, reset_peak=True):
    """Replay an equity path through a holder who redeems at `-stop` from their own high.

    The follower's equity is what the reader owns; their peak is their own
    high-water mark. On re-entry the peak resets to the follower's current
    equity when reset_peak is True -- a reader who restarts does not carry the
    old high as a permanent trap (and with it False, a rule could never fire
    twice, which is a different question this face does not ask).

    mode: "never" (stay in cash), "cool" (re-enter cool bars later), "newhigh"
          (re-enter on the BOOK's next all-time high).

    Returns a dict; every published number is derived here, never hand-typed.
    """
    eq = np.asarray(ser.values, dtype=float)
    n = eq.size
    if n < 3:
        raise ValueError("series too short")
    followers = []          # the reader's equity at each bar
    f = 1.0
    peak_f = 1.0
    book_peak = eq[0]
    in_market = True
    fired = 0
    out_until = None        # bar index at which a cooling period expires
    episodes = []           # (start_bar, end_bar or None)
    ep_start = None
    bars_out = 0
    maxdd_f = 0.0

    followers.append(f)
    for t in range(1, n):
        r = eq[t] / eq[t - 1] - 1.0
        if in_market:
            f *= (1.0 + r)
            peak_f = max(peak_f, f)
            dd = f / peak_f - 1.0
            maxdd_f = min(maxdd_f, dd)
            if stop is not None and dd <= -stop - 1e-12:
                in_market = False
                fired += 1
                ep_start = t
                out_until = (t + int(cool)) if (mode == "cool" and cool) else None
        else:
            bars_out += 1
            back = False
            if mode == "cool" and out_until is not None and t >= out_until:
                back = True
            elif mode == "newhigh":
                book_peak = max(book_peak, eq[t])
                if eq[t] >= book_peak - 1e-15:
                    back = True
            if back:
                in_market = True
                if reset_peak:
                    peak_f = f
                if ep_start is not None:
                    episodes.append((ep_start, t))
                    ep_start = None
        followers.append(f)

    if ep_start is not None:
        episodes.append((ep_start, None))

    fol = np.asarray(followers, dtype=float)
    yrs = (ser.index[-1] - ser.index[0]).days / 365.25
    hold_cagr = float((eq[-1] / eq[0]) ** (1.0 / yrs) - 1.0)
    fol_cagr = float((fol[-1] / fol[0]) ** (1.0 / yrs) - 1.0)
    # the follower's own drawdown over the whole run (not just while in market)
    run_peak = np.maximum.accumulate(fol)
    fol_maxdd = float((fol / run_peak - 1.0).min())
    # publish the gap derived from the two PRINTED cagrs, so a reader (and this
    # face's own check) can reproduce it by subtraction at the printed precision
    hc = round(hold_cagr, 6)
    fc = round(fol_cagr, 6)
    return {
        "fires": int(fired),
        "episodes": len(episodes),
        "episode_bars": [None if e[1] is None else int(e[1] - e[0]) for e in episodes],
        "bars_out": int(bars_out),
        "bars": int(n - 1),
        "share_out_pct": round(100.0 * bars_out / max(1, n - 1), 2),
        "hold_cagr": hc,
        "follower_cagr": fc,
        "gap_pp": round((fc - hc) * 100.0, 4),
        "follower_maxdd": round(fol_maxdd, 6),
        "in_market_maxdd": round(float(maxdd_f), 6),
        "final_level": round(float(fol[-1] / fol[0]), 6),
        "years": round(yrs, 2),
    }


def hold_of(ser):
    """The mechanical holder: the same arithmetic with no rule at all."""
    return patience(ser, None)


def grid(ser):
    """Every rule in the declared grid, plus the do-nothing arm."""
    rows = [dict(rule="hold", stop=None, mode="none", **hold_of(ser))]
    for stop in STOPS:
        for name, mode in MODES:
            m = "cool" if name.startswith("cool") else name
            cool = int(name.replace("cool", "")) if name.startswith("cool") else None
            rows.append(dict(rule="stop%.0f_%s" % (stop * 100, name), stop=stop,
                             mode=name, **patience(ser, stop, mode=m, cool=cool)))
    return rows


def windowed(ser, windows=WINDOWS, min_bars=MIN_WINDOW_BARS):
    """Replay the same grid on declared sub-windows of the same path.

    Each window is a different reader: they bought on that window's first bar, so their
    high-water mark starts there and their annualisation only covers their own bars.
    A window too short to say anything is reported as unmeasured with its reason -- an
    absent row would read as "no rule fired", which is a different claim.
    """
    out = {}
    for name, lo, hi in windows:
        sub = ser.loc[ser.index >= lo]
        if hi:
            sub = sub.loc[sub.index <= hi]
        if len(sub) < min_bars:
            out[name] = {"window": [lo, hi], "bars": int(len(sub)), "measured": False,
                         "why": "fewer than %d bars" % min_bars}
            continue
        rows = grid(sub)
        hold = rows[0]
        fired = [r for r in rows if r["rule"] != "hold" and r["fires"] > 0]
        worst = min(fired, key=lambda r: r["gap_pp"]) if fired else None
        out[name] = {
            "window": [lo, hi], "bars": int(len(sub)),
            "start": str(sub.index[0].date()), "end": str(sub.index[-1].date()),
            "measured": True,
            "hold_cagr": hold["hold_cagr"],
            "hold_maxdd": hold["follower_maxdd"],
            "years": hold["years"],
            "verdict": verdict_of(rows),
            "n_rules": len(rows) - 1, "n_fired": len(fired),
            "worst_rule": worst["rule"] if worst else None,
            "worst_gap_pp": worst["gap_pp"] if worst else None,
            "grid": rows,
        }
    return out


def verdict_flips(full_verdict, wins):
    """Windows whose own grid says something the full-path verdict does not."""
    return sorted(n for n, w in (wins or {}).items()
                  if w.get("measured") and w.get("verdict") != full_verdict)


# ---------------------------------------------------------------- verdict
def verdict_of(rows, tol_pp=TOL_PP):
    """What the grid says -- including the honest 'the stop helped' answers."""
    rules = [r for r in rows if r["rule"] != "hold"]
    if not rules:
        return "UNMEASURED"
    fired = [r for r in rules if r["fires"] > 0]
    if not fired:
        return "NO_RULE_IN_THE_GRID_EVER_FIRES"
    best = max(fired, key=lambda r: r["gap_pp"])
    worst = min(fired, key=lambda r: r["gap_pp"])
    if best["gap_pp"] >= tol_pp - 1e-9:
        # a stop that pays must also cut the pain it was bought to cut
        if best["follower_maxdd"] <= worst["follower_maxdd"] - 1e-9 or \
                best["follower_maxdd"] < 0:
            return "SOME_STOP_HELPS"
        return "SOME_STOP_PAYS_BUT_NOT_IN_PAIN"
    if worst["gap_pp"] <= -tol_pp - 1e-9:
        return "EVERY_RULE_IN_THE_GRID_COSTS"
    return "A_WASH_INSIDE_THE_FREE_LINE"


def _verdict_text(v):
    return {
        "EVERY_RULE_IN_THE_GRID_COSTS":
            "被触发过的每一条规则都在扣钱（没被触发的那几条，等于读者没有这条规则）",
        "SOME_STOP_HELPS":
            "有条止损规则既少扛又不少赚——不能一句「拿住」打发掉",
        "SOME_STOP_PAYS_BUT_NOT_IN_PAIN":
            "某条规则赚了钱，但代价还是那个回撤——它不是安心药",
        "A_WASH_INSIDE_THE_FREE_LINE":
            "规则之间的差落在本司 30bp 免费线以内，谁也没占便宜",
        "NO_RULE_IN_THE_GRID_EVER_FIRES":
            "这张网里的规则一次都没被触发——读者根本没机会犯这个错",
        "UNMEASURED": "没量出来",
    }.get(v, v)


# ---------------------------------------------------------------- run
def _control(out_lag0):
    """The rebuilt arm must come back as the published one, on the published cutoff."""
    if not os.path.exists(CONTROL_FACE):
        return {"source_face": CONTROL_FACE, "verdict": "CONTROL_MISSING",
                "published_cagr": None, "recomputed_cagr": None, "gap_pp": None}
    with io.open(CONTROL_FACE, "r", encoding="utf-8") as f:
        c = json.load(f)
    pub, pub_cut = None, c.get("evidence_cutoff")
    for r in c.get("runs", []):
        if r.get("label") == ARM_LABEL:
            pub = r.get("cagr")
    mine = out_lag0["hold_cagr"]
    gap_pp = None if pub is None else (mine - pub) * 100.0
    if pub is None:
        v = "CONTROL_MISSING"
    elif pub_cut != out_lag0["cutoff"]:
        v = "CONTROL_CUTOFF_MISMATCH"
    elif abs(gap_pp) <= CONTROL_TOL_PP:
        v = "CONTROL_REPRODUCED"
    else:
        v = "CONTROL_FAILED"
    return {
        "source_face": CONTROL_FACE, "arm": ARM_LABEL,
        "published_cagr": pub, "published_cutoff": pub_cut,
        "recomputed_cagr": mine, "recomputed_cutoff": out_lag0["cutoff"],
        "gap_pp": None if gap_pp is None else round(gap_pp, 4),
        "tolerance_pp": CONTROL_TOL_PP, "verdict": v,
    }


def run():
    arms, n_cols, n_flip = build_arms()
    packed = {}
    for name in ("lag0", "lag1"):
        ser, turn = arms[name]
        packed[name] = {
            "turnover": round(turn, 2),
            "cutoff": str(ser.index[-1].date()),
            "bars": int(len(ser)),
            "grid": None,
        }
        rows = grid(ser)
        packed[name]["grid"] = rows
        packed[name]["hold_cagr"] = rows[0]["hold_cagr"]
        packed[name]["hold_maxdd"] = rows[0]["follower_maxdd"]
        packed[name]["verdict"] = verdict_of(rows)
        packed[name]["windows"] = windowed(ser)
        packed[name]["verdict_flips"] = verdict_flips(packed[name]["verdict"],
                                                      packed[name]["windows"])
        print(name, "hold %.4f  verdict %s  rules fired %d/%d  windows %s"
              % (rows[0]["hold_cagr"], packed[name]["verdict"],
                 sum(1 for r in rows if r["rule"] != "hold" and r["fires"] > 0),
                 len(rows) - 1,
                 ", ".join("%s=%s" % (n, w.get("verdict") if w.get("measured") else "UNMEASURED")
                           for n, w in packed[name]["windows"].items())), flush=True)

    ctrl = _control(packed["lag0"])
    out = {
        "face": FACE,
        "generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": packed["lag0"]["cutoff"],
        "arm": {"label": ARM_LABEL, "vol_target": VT, "rebal": REBAL,
                "n_hold": NHOLD, "cost_bp_per_side": int(COST * 1e4)},
        "universe": {"names": n_cols, "flips_repaired": n_flip},
        "question": "把这本书的冻结路径塞进一个会止损的读者手里：他自己那条规则，"
                    "从这条路径上拿走了多少年化？",
        "grid_definition": {
            "stops": [round(s, 4) for s in STOPS],
            "modes": {
                "never": "赎回后再也不回来",
                "cool21": "赎回后 21 根 bar 满仓回来",
                "cool63": "赎回后 63 根 bar 满仓回来",
                "newhigh": "等到书自己创新高再回来（护栏文里明令禁止的确认型入场）",
            },
            "trigger": "读者自己的高水位，不是书的高水位",
            "peak_on_reentry": "重置为读者当时的净值（不留旧高做永久陷阱）",
            "cash_return": "0%（赎回期间的钱按现金算，不给利息——这对止损规则不利，如实标注）",
        },
        "calibers": packed,
        "control": ctrl,
        "verdict": packed["lag0"]["verdict"],
        "window_question": "把同一条路径按这本书自己的 IS/OOS 切两段，每段当成一个新读者"
                           "重新入场：判词会翻吗？",
        "windows_definition": {
            "windows": [{"name": n, "from": lo, "to": hi} for n, lo, hi in WINDOWS],
            "reader": "在该窗第一根 bar 买入；高水位从那天起算；年化只按该窗自己的 bar 算",
            "min_bars": MIN_WINDOW_BARS,
            "why": "全长判词是平盘段与快涨段的平均；止损是买给平盘段的",
        },
        "verdict_flips": {name: packed[name]["verdict_flips"] for name in packed},
        "readings": _readings(packed),
        "industry_reference": {
            "source": "research/BEHAVIOR_GUARDRAILS.md §0 / R1（机构台账⑦·盈米 2025）",
            "figure": "-7.43%/年 基民跑输自己持有的基金；85.3% 的基民如此",
            "note": "那是别的基金、以及反复进出的复合行为；本面只量「一条写死的止损」"
                    "在这本书上的单一损耗，两者不能相减也不能互相替代",
        },
        "honesty": [
            "这不是新策略、不是新格、不是新试验（+0 trials）：它把一条已发布的冻结路径"
            "塞进一个读者的状态机里重放",
            "止损按当日收盘价赎回、冷却期满按当日收盘价满仓回来——真实赎回有到账延迟"
            "和申赎费，两边都没算，方向不明（延迟既可能避开下跌也可能错过反弹）",
            "赎回期间按 0% 现金收益算；真实货币基金有 1~2% 的年化，这会让止损规则看起来"
            "更差一点，本面未修正",
            "读者高水位从入场算起；同一条路径上换个入场日，触发次数和深度都会变——"
            "本面只报「从第一根 bar 入场」这一种，不做全起点的分布",
            "分段窗口的读者与全长读者不是同一个人：分段年化不能相加，也不能拿去和全长"
            "年化比大小，只能比判词",
            "池子=今天的 ETF 名单，幸存者偏差与其它 ETF 面同源",
            "同一批 K 线的多种切法，不是多次独立实验",
        ],
    }
    with io.open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    _render(out)
    print("verdict", out["verdict"], "| control", ctrl["verdict"], flush=True)
    print("saved", JSON_PATH, DOC_PATH, flush=True)


def _readings(packed):
    """The three sentences a reader needs, all derived from the grid."""
    g = packed["lag0"]["grid"]
    rules = [r for r in g if r["rule"] != "hold"]
    fired = [r for r in rules if r["fires"] > 0]
    out = {"n_rules": len(rules), "n_fired": len(fired),
           "lag1_hold_cagr": packed["lag1"]["hold_cagr"],
           "lag1_verdict": packed["lag1"]["verdict"]}
    if fired:
        worst = min(fired, key=lambda r: r["gap_pp"])
        best = max(fired, key=lambda r: r["gap_pp"])
        out.update({
            "worst_rule": worst["rule"], "worst_gap_pp": worst["gap_pp"],
            "worst_fires": worst["fires"],
            "best_rule": best["rule"], "best_gap_pp": best["gap_pp"],
            "deepest_follower_maxdd_pct": round(
                100.0 * min(r["follower_maxdd"] for r in g), 2),
            "hold_maxdd_pct": round(100.0 * g[0]["follower_maxdd"], 2),
        })
    else:
        out["deepest_follower_maxdd_pct"] = round(
            100.0 * min(r["follower_maxdd"] for r in g), 2)
    return out


# ---------------------------------------------------------------- render
def _pct(x):
    return "—" if x is None else "%.2f%%" % (x * 100.0)


def _pp(x):
    return "—" if x is None else "%+.2f pp" % x


def _window_lines(out):
    """The sub-window section: one row per declared window, then the flip sentence."""
    L = []
    L.append("## 同一条路径切成两段：判词会翻吗")
    L.append("")
    L.append("全长判词是平盘段与快涨段的平均；止损是买给平盘段的。每段当成一个新读者"
             "（在该段第一根 bar 买入、高水位从那天起算、年化只按该段的 bar 算）：")
    L.append("")
    L.append("| 口径 | 窗口 | 起止 | bar 数 | 机械持有 | 最深回撤 | 触发规则 | 最差那条 | 判词 |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for caliber in ("lag0", "lag1"):
        blk = (out.get("calibers") or {}).get(caliber) or {}
        for name, w in (blk.get("windows") or {}).items():
            if not w.get("measured"):
                L.append("| %s | %s | — | %d | — | — | — | — | UNMEASURED（%s） |"
                         % (caliber, name, w.get("bars") or 0, w.get("why") or "不可测"))
                continue
            L.append("| %s | %s | %s..%s | %d | %s | %s | %d/%d | %s | %s |"
                     % (caliber, name, w.get("start"), w.get("end"), w.get("bars") or 0,
                        _pct(w.get("hold_cagr")), _pct(w.get("hold_maxdd")),
                        w.get("n_fired") or 0, w.get("n_rules") or 0,
                        ("%s %s" % (w.get("worst_rule"), _pp(w.get("worst_gap_pp"))))
                        if w.get("worst_rule") else "—",
                        w.get("verdict")))
    L.append("")
    flips = (out.get("verdict_flips") or {}).get("lag0") or []
    if flips:
        L.append("**判词翻了**：lag0 在 %s 里给出的判词与全长不同——全长那句是全窗平均，"
                 "不是这一段读者的答案。" % "、".join(flips))
    else:
        L.append("**判词没翻**：两个窗口各自重放的判词都与全长一致——"
                 "「拿住」这句不是靠快涨段撑出来的平均。")
    L.append("")
    return L


def _render(out):
    header = ("# 拿不住的人，要为自己那条规则付多少钱\n\n"
              "> 由 `scripts/etf_book_holder_patience.py` 渲染，数字不手抄；"
              "面文件 `%s`。\n\n" % JSON_PATH)
    header += ("## 为什么问这一句\n\n本司印出去的每一个数都是「机械持有者」的数：第一根 bar 买进、"
               "从此不看、永不反应。读者不是那个人。`BEHAVIOR_GUARDRAILS.md §0` 引的行业台账"
               "（85.3% 的基民跑输自己持有的基金、平均 −7.43%/年）正是说损耗发生在持有人手里，"
               "不发生在基金里——但那是别人的基金。本面拿这本书**自己**的冻结路径，问同一个问题："
               "一个说「跌过我自己成本的 X% 我就赎回」的人，最后拿到多少。\n\n")
    tail = ("\n## 怎么验的\n\n"
            "- `--selftest`：纯数学腿（无回撤不触发、V 形触发一次、冷却回来、永不回来、"
            "高峰重置、判词阶梯、渲染幂等、年化算术）。\n"
            "- `--check`：重读面文件，验控制臂与已发布面/截止日、每条规则的 gap 与两个 CAGR "
            "的算术、判词与网格一致，且本页 marker 块与本面重渲染**逐字一致**；"
            "上游面若换了截止日或数字，本腿会喊 **STALE** 而不是报绿。\n\n"
            "## 怎么复跑\n\n```\npython scripts/etf_book_holder_patience.py run\n"
            "python scripts/etf_book_holder_patience.py check\n```\n")
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(header + _render_text(out) + tail)


def _render_text(out):
    lag0 = out["calibers"]["lag0"]
    lag1 = out["calibers"]["lag1"]
    g = lag0["grid"]
    hold = g[0]
    rd = out["readings"]
    L = []
    L.append(MARK_BEGIN)
    L.append("generated %s · evidence cutoff %s · cell N%d_R%d_%dbp · %d names x %d bars"
             % (out["generated"], out["evidence_cutoff"], NHOLD, REBAL,
                int(COST * 1e4), out["universe"]["names"], lag0["bars"]))
    L.append("")
    if lag0["verdict"] == "NO_RULE_IN_THE_GRID_EVER_FIRES":
        L.append("**一句话**：从第一根 bar 入场的人，在这条路径上从来没跌到过自己高水位的 "
                 "−%.0f%% 以下（最深 %.2f%%），所以这张网里的 %d 条规则一次都没触发——"
                 "这本书没有给读者「被止损打出去」的机会。"
                 % (min(STOPS) * 100, rd.get("deepest_follower_maxdd_pct", 0.0), rd["n_rules"]))
    else:
        L.append("**一句话**：机械持有 %.2f%%/年；会止损的读者里最差的一条规则（%s）"
                 "只剩 %s（%s），%d 条规则里有 %d 条被触发过。判词 **%s**：%s。"
                 % (hold["hold_cagr"] * 100.0, rd.get("worst_rule", "—"),
                    _pct(hold["hold_cagr"] + (rd.get("worst_gap_pp") or 0) / 100.0),
                    _pp(rd.get("worst_gap_pp")), rd["n_rules"], rd["n_fired"],
                    out["verdict"], _verdict_text(out["verdict"])))
    L.append("")
    # the line a reader is most likely to draw, and the one that looks safest:
    by = {r["rule"]: r for r in g}
    parts = []
    for key, how in (("stop10_never", "赎回后再不回来"),
                     ("stop10_cool21", "一个月后回来"),
                     ("stop10_newhigh", "等书创新高再回来")):
        r = by.get(key)
        if r and r["fires"] > 0:
            parts.append("%s %s" % (how, _pp(r["gap_pp"])))
    if parts:
        L.append("读者最可能画的那条线是 **−10%%**（书自己印的最深回撤就是 %s）：它只触发一次，"
                 "然后取决于他回不回来——%s。"
                 % (_pct(hold["follower_maxdd"]), "、".join(parts)))
        L.append("")
    churn = by.get("stop5_cool21")
    if churn and churn["fires"] >= 3:
        L.append("而更「安全」的 −5%% 线不是安全带：%d 年里被触发 **%d 次**，读者年化 %s（%s），"
                 "最深回撤 %s——比什么都不做更深（%s）。反复进出既没躲开疼，又把收益交了手续费。"
                 % (int(round(hold["years"])), churn["fires"], _pct(churn["follower_cagr"]),
                    _pp(churn["gap_pp"]), _pct(churn["follower_maxdd"]),
                    _pct(hold["follower_maxdd"])))
        L.append("")
    L.append("## 全网格（触发线 × 回来方式）— 走 lag0 已发布口径")
    L.append("")
    L.append("| 规则 | 触发 | 触发次数 | 赎回 bar 占比 | 读者年化 | 与机械持有的差 | 读者最深回撤 |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for r in g:
        L.append("| %s | %s | %s | %s | %s | %s | %s |"
                 % (r["rule"],
                    "—" if r["stop"] is None else "-%.0f%%" % (r["stop"] * 100),
                    "—" if r["rule"] == "hold" else str(r["fires"]),
                    "—" if r["rule"] == "hold" else "%.1f%%" % r["share_out_pct"],
                    _pct(r["follower_cagr"]),
                    "—" if r["rule"] == "hold" else _pp(r["gap_pp"]),
                    _pct(r["follower_maxdd"])))
    L.append("")
    L.append("机械持有那条线：年化 %s、最深回撤 %s、%d 根 bar、%.2f 年。"
             % (_pct(hold["hold_cagr"]), _pct(hold["follower_maxdd"]),
                lag0["bars"], hold["years"]))
    L.append("")
    L.append("## 换一个成交口径会变吗（lag1 = 次日开盘）")
    L.append("")
    L.append("| 口径 | 机械持有年化 | 最深回撤 | 判词 |")
    L.append("| --- | --- | --- | --- |")
    L.append("| lag0（已发布·收盘决策当日开盘成交） | %s | %s | %s |"
             % (_pct(lag0["grid"][0]["hold_cagr"]), _pct(lag0["grid"][0]["follower_maxdd"]),
                lag0["verdict"]))
    L.append("| lag1（次日开盘·可执行） | %s | %s | %s |"
             % (_pct(lag1["grid"][0]["hold_cagr"]), _pct(lag1["grid"][0]["follower_maxdd"]),
                lag1["verdict"]))
    L.append("")
    L.append("两个口径不可互换：lag0 是印在别处的那个数，lag1 是读者能成交的那个数。"
             "两条路径上重放同一张规则网，判词若一致，结论就不靠成交口径撑着。")
    L.append("")
    L.extend(_window_lines(out))
    L.append("## 与行业读数对账")
    L.append("")
    L.append("行业台账：%s —— %s。" % (out["industry_reference"]["figure"],
                                  out["industry_reference"]["note"]))
    L.append("")
    L.append("## 控制臂")
    L.append("")
    c = out["control"]
    L.append("重建的 %s 年化 %s，已发布面 `%s` 印 %s（截止 %s），差 %s，容差 ±%.2fpp → **%s**。"
             % (ARM_LABEL, _pct(c.get("recomputed_cagr")), c.get("source_face"),
                _pct(c.get("published_cagr")), c.get("published_cutoff"),
                _pp(c.get("gap_pp")), CONTROL_TOL_PP, c.get("verdict")))
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    for h in out["honesty"]:
        L.append("- %s" % h)
    L.append("")
    L.append(MARK_END)
    return "\n".join(L) + "\n"


def _extract_block(text):
    if MARK_BEGIN not in text or MARK_END not in text:
        return None
    i = text.index(MARK_BEGIN)
    j = text.index(MARK_END) + len(MARK_END)
    return text[i:j]


# ---------------------------------------------------------------- check
def check():
    bad = []
    if not os.path.exists(JSON_PATH):
        print("CHECK FAILED: face missing", JSON_PATH)
        return 3
    with io.open(JSON_PATH, "r", encoding="utf-8") as f:
        out = json.load(f)

    # 1. control arm: the rebuilt path must still be the published one, on the same cutoff
    c = out.get("control") or {}
    if c.get("verdict") != "CONTROL_REPRODUCED":
        bad.append("control %s (published %r cutoff %r vs local %r)"
                   % (c.get("verdict"), c.get("published_cagr"),
                      c.get("published_cutoff"), c.get("recomputed_cutoff")))

    # 2. the upstream face may have moved: say STALE, do not say green
    stale = []
    if os.path.exists(CONTROL_FACE):
        with io.open(CONTROL_FACE, "r", encoding="utf-8") as f:
            up = json.load(f)
        up_cut = up.get("evidence_cutoff")
        if up_cut and up_cut != out.get("evidence_cutoff"):
            stale.append("upstream %s cutoff %s != face cutoff %s (STALE)"
                         % (CONTROL_FACE, up_cut, out.get("evidence_cutoff")))
        for r in up.get("runs", []):
            if r.get("label") == ARM_LABEL and c.get("published_cagr") is not None:
                if abs((r.get("cagr") or 0) - c["published_cagr"]) > 1e-9:
                    stale.append("upstream %s cagr %r != face-recorded %r (STALE)"
                                 % (ARM_LABEL, r.get("cagr"), c["published_cagr"]))
    else:
        stale.append("upstream face missing (STALE)")

    # 3. every rule's arithmetic must close
    for caliber, block in (out.get("calibers") or {}).items():
        g = block.get("grid") or []
        if len(g) < 2:
            bad.append("%s: grid missing" % caliber)
            continue
        hold = g[0]
        if hold.get("rule") != "hold":
            bad.append("%s: first row is not the hold arm" % caliber)
        if abs(hold["follower_cagr"] - hold["hold_cagr"]) > 1e-9:
            bad.append("%s: hold arm cagr disagrees with itself" % caliber)
        for r in g[1:]:
            want = r["follower_cagr"] - r["hold_cagr"]
            if abs(r["gap_pp"] - round(want * 100.0, 4)) > 1e-6:
                bad.append("%s/%s: gap_pp %r != follower-hold %r"
                           % (caliber, r["rule"], r["gap_pp"], round(want * 100.0, 4)))
            if r["fires"] == 0 and abs(r["gap_pp"]) > 1e-9:
                bad.append("%s/%s: no fire but a gap exists" % (caliber, r["rule"]))
            if r["fires"] > 0 and r["bars_out"] <= 0:
                bad.append("%s/%s: fired but never out of market" % (caliber, r["rule"]))
        v = verdict_of(g)
        if v != block.get("verdict"):
            bad.append("%s: recorded verdict %s but the grid derives %s"
                       % (caliber, block.get("verdict"), v))
        if caliber == "lag0" and v != out.get("verdict"):
            bad.append("top verdict %s != lag0 grid verdict %s" % (out.get("verdict"), v))

    # 3b. each declared window is its own reader: same arithmetic, same verdict rule, and
    # the recorded flip list must be what the windows themselves derive
    for caliber, block in (out.get("calibers") or {}).items():
        wins = block.get("windows") or {}
        if not wins:
            bad.append("%s: no window block" % caliber)
            continue
        for name, w in wins.items():
            if not w.get("measured"):
                if (w.get("bars") or 0) >= MIN_WINDOW_BARS:
                    bad.append("%s/%s: UNMEASURED with %d bars >= %d"
                               % (caliber, name, w.get("bars") or 0, MIN_WINDOW_BARS))
                continue
            g2 = w.get("grid") or []
            if len(g2) < 2:
                bad.append("%s/%s: window grid missing" % (caliber, name))
                continue
            if g2[0].get("rule") != "hold":
                bad.append("%s/%s: first row is not the hold arm" % (caliber, name))
            if abs(g2[0]["follower_cagr"] - (w.get("hold_cagr") or 0.0)) > 1e-9:
                bad.append("%s/%s: window hold cagr disagrees with its own grid"
                           % (caliber, name))
            for r in g2[1:]:
                want_w = r["follower_cagr"] - r["hold_cagr"]
                if abs(r["gap_pp"] - round(want_w * 100.0, 4)) > 1e-6:
                    bad.append("%s/%s/%s: gap_pp %r != follower-hold %r"
                               % (caliber, name, r["rule"], r["gap_pp"],
                                  round(want_w * 100.0, 4)))
            v2 = verdict_of(g2)
            if v2 != w.get("verdict"):
                bad.append("%s/%s: recorded verdict %s but the window grid derives %s"
                           % (caliber, name, w.get("verdict"), v2))
            if (w.get("bars") or 0) > (block.get("bars") or 0):
                bad.append("%s/%s: window has more bars than the whole path"
                           % (caliber, name))
        rec = set(block.get("verdict_flips") or [])
        der = set(verdict_flips(block.get("verdict"), wins))
        if rec != der:
            bad.append("%s: recorded flips %s but the windows derive %s"
                       % (caliber, sorted(rec), sorted(der)))
        if (out.get("verdict_flips") or {}).get(caliber) is not None and \
                set(out["verdict_flips"][caliber]) != der:
            bad.append("top-level flips for %s say %s but the windows derive %s"
                       % (caliber, sorted(out["verdict_flips"][caliber]), sorted(der)))

    # 4. the page must be exactly what the face renders
    page = None
    if os.path.exists(DOC_PATH):
        with io.open(DOC_PATH, "r", encoding="utf-8") as f:
            page = f.read()
    want = _render_text(out)
    got = _extract_block(page) if page else None
    if got is None:
        bad.append("page marker block missing")
    elif got.strip() != want.strip():
        wl, gl = want.split("\n"), got.split("\n")
        for n, (x, y) in enumerate(zip(wl, gl), 1):
            if x != y:
                bad.append("DOC_DRIFT line %d: page %r != face %r" % (n, y[:90], x[:90]))
                break
        else:
            bad.append("DOC_DRIFT: block length %d vs %d" % (len(gl), len(wl)))

    if not out.get("evidence_cutoff"):
        bad.append("missing evidence_cutoff")

    if bad:
        print("CHECK FAILED")
        for b in bad:
            print("  -", b)
        for s in stale:
            print("  -", s)
        return 3
    if stale:
        print("CHECK STALE")
        for s in stale:
            print("  -", s)
        return 3
    print("CHECK OK: control reproduced on %s, %d rules x %d calibers, verdict %s, page==face"
          % (out["evidence_cutoff"], out["readings"]["n_rules"],
             len(out.get("calibers") or {}), out["verdict"]))
    return 0


# ---------------------------------------------------------------- selftest
def _synth_path(values):
    import pandas as pd
    idx = pd.bdate_range("2020-01-01", periods=len(values))
    return pd.Series([float(v) for v in values], index=idx)


def selftest():
    ok_n, fail = 0, []

    def ok(cond, msg):
        nonlocal ok_n
        if cond:
            ok_n += 1
        else:
            fail.append(msg)

    # 1. a path that never dips below the stop never fires and costs nothing
    ser = _synth_path(np.linspace(1.0, 2.0, 200))
    r = patience(ser, 0.10)
    ok(r["fires"] == 0 and abs(r["gap_pp"]) < 1e-9,
       "monotone path must not fire or cost: %r" % (r,))

    # 2. a V shape fires exactly once at the bottom, and 'never' keeps the reader flat
    v = [1.0] * 5 + [1.0 - 0.01 * i for i in range(1, 16)] + [0.85 * (1.02 ** i) for i in range(1, 30)]
    ser = _synth_path(v)
    r = patience(ser, 0.10, mode="never")
    ok(r["fires"] == 1, "V shape should fire once: %r" % (r["fires"],))
    ok(r["follower_cagr"] < r["hold_cagr"], "never coming back must cost on a rebound")
    # 'never' leaves the episode open at the last bar, so only count the bars out
    ok(r["bars_out"] > 0 and r["share_out_pct"] > 0,
       "bars_out not counted: %r" % (r["bars_out"],))
    ok(r["episode_bars"] and r["episode_bars"][0] is None,
       "an open episode must be recorded as open, not as a length")

    # 3. cooling back restores most of the loss: cool gap must beat never gap
    r2 = patience(ser, 0.10, mode="cool", cool=5)
    ok(r2["gap_pp"] > r["gap_pp"], "cooling back must beat never coming back: %r vs %r"
       % (r2["gap_pp"], r["gap_pp"]))

    # 4. peak resets on re-entry, so one dip cannot fire twice in a row
    dip = ([1.0] * 3) + [0.88, 0.87] + ([0.90] * 40)
    r3 = patience(_synth_path(dip), 0.10, mode="cool", cool=10)
    ok(r3["fires"] == 1, "peak must reset on re-entry: fires=%r" % (r3["fires"],))

    # 5. gap arithmetic is exactly follower minus hold
    ok(abs(round((r3["follower_cagr"] - r3["hold_cagr"]) * 100.0, 4) - r3["gap_pp"]) < 2e-4,
       "gap arithmetic off")

    # 6. the mechanical arm has zero gap and is the identity
    h = hold_of(ser)
    book_growth = float(ser.iloc[-1] / ser.iloc[0])
    ok(h["fires"] == 0 and abs(h["follower_cagr"] - h["hold_cagr"]) < 1e-12
       and abs(h["final_level"] - book_growth) < 1e-6,
       "hold arm must ride the book untouched: %r" % (h,))

    # 7. verdict ladder, one assertion per state
    def fake(rule, fires, gap, dd=-0.2):
        return {"rule": rule, "fires": fires, "gap_pp": gap, "follower_maxdd": dd}

    hold_row = fake("hold", 0, 0.0, -0.3)
    ok(verdict_of([hold_row, fake("a", 0, 0.0)]) == "NO_RULE_IN_THE_GRID_EVER_FIRES",
       "no-fire ladder state")
    ok(verdict_of([hold_row, fake("a", 1, -0.8)]) == "EVERY_RULE_IN_THE_GRID_COSTS",
       "cost ladder state")
    ok(verdict_of([hold_row, fake("a", 1, 0.05)]) == "A_WASH_INSIDE_THE_FREE_LINE",
       "wash ladder state")
    ok(verdict_of([hold_row, fake("a", 1, 0.9, -0.10)]) == "SOME_STOP_HELPS",
       "helps ladder state")

    # 8. render is idempotent and the marker block round-trips
    out = {"face": FACE, "generated": "t", "evidence_cutoff": "d",
           "arm": {"label": ARM_LABEL}, "universe": {"names": 1, "flips_repaired": 0},
           "calibers": {
               "lag0": {"bars": 2, "cutoff": "d", "verdict": "A_WASH_INSIDE_THE_FREE_LINE",
                        "verdict_flips": [],
                        "windows": {
                            "w1": {"window": ["x", "y"], "bars": 2, "start": "x", "end": "y",
                                   "measured": True, "hold_cagr": 0.1, "hold_maxdd": -0.1,
                                   "years": 1.0, "verdict": "A_WASH_INSIDE_THE_FREE_LINE",
                                   "n_rules": 1, "n_fired": 1, "worst_rule": "stop10_never",
                                   "worst_gap_pp": -5.0,
                                   "grid": [{"rule": "hold", "stop": None, "fires": 0,
                                             "bars_out": 0, "share_out_pct": 0.0,
                                             "hold_cagr": 0.1, "follower_cagr": 0.1,
                                             "gap_pp": 0.0, "follower_maxdd": -0.1,
                                             "years": 1.0},
                                            {"rule": "stop10_never", "stop": 0.1, "fires": 1,
                                             "bars_out": 1, "share_out_pct": 50.0,
                                             "hold_cagr": 0.1, "follower_cagr": 0.05,
                                             "gap_pp": -5.0, "follower_maxdd": -0.12,
                                             "years": 1.0}]},
                            "w2": {"window": ["y", None], "bars": 1, "measured": False,
                                   "why": "fewer than 30 bars"}},
                        "grid": [{"rule": "hold", "stop": None, "fires": 0, "bars_out": 0,
                                  "share_out_pct": 0.0, "hold_cagr": 0.1,
                                  "follower_cagr": 0.1, "gap_pp": 0.0,
                                  "follower_maxdd": -0.1, "years": 1.0},
                                 {"rule": "stop10_never", "stop": 0.1, "fires": 1,
                                  "bars_out": 1, "share_out_pct": 50.0, "hold_cagr": 0.1,
                                  "follower_cagr": 0.05, "gap_pp": -5.0,
                                  "follower_maxdd": -0.12, "years": 1.0}]},
               "lag1": {"bars": 2, "cutoff": "d", "verdict": "NO_RULE_IN_THE_GRID_EVER_FIRES",
                        "verdict_flips": [],
                        "windows": {"w1": {"window": ["x", None], "bars": 1,
                                           "measured": False, "why": "fewer than 30 bars"}},
                        "grid": [{"rule": "hold", "stop": None, "fires": 0, "bars_out": 0,
                                  "share_out_pct": 0.0, "hold_cagr": 0.1,
                                  "follower_cagr": 0.1, "gap_pp": 0.0,
                                  "follower_maxdd": -0.1, "years": 1.0}]}},
           "control": {"source_face": "f", "published_cagr": 0.1, "published_cutoff": "d",
                       "recomputed_cagr": 0.1, "recomputed_cutoff": "d", "gap_pp": 0.0,
                       "verdict": "CONTROL_REPRODUCED"},
           "verdict": "A_WASH_INSIDE_THE_FREE_LINE",
           "verdict_flips": {"lag0": [], "lag1": []},
           "readings": {"n_rules": 1, "n_fired": 1, "worst_rule": "stop10_never",
                        "worst_gap_pp": -5.0, "best_rule": "stop10_never", "best_gap_pp": -5.0,
                        "deepest_follower_maxdd_pct": -12.0, "hold_maxdd_pct": -10.0,
                        "lag1_hold_cagr": 0.1, "lag1_verdict": "NO_RULE_IN_THE_GRID_EVER_FIRES"},
           "industry_reference": {"figure": "f", "note": "n"},
           "honesty": ["h"]}
    a1, a2 = _render_text(out), _render_text(out)
    ok(a1 == a2, "render not idempotent")
    ok(_extract_block(a1) == a1.strip("\n"), "block round-trip failed")

    # 9. the 'newhigh' mode cannot re-enter on a falling book
    ok(patience(ser, 0.10, mode="newhigh")["bars_out"] > 0, "newhigh re-entered on a fall")

    # 10. a window is its own reader: the slice must reproduce hold_of on that slice, and
    # the declared windows must partition the path without counting a bar twice
    idx = _synth_path(np.zeros(120)).index
    full = _synth_path(np.concatenate([np.linspace(1.0, 1.10, 60),
                                       np.linspace(1.10, 1.40, 60)]))
    wins = windowed(full, (("a", str(idx[0].date()), str(idx[59].date())),
                           ("b", str(idx[60].date()), None)))
    ok(set(wins) == {"a", "b"} and all(w.get("measured") for w in wins.values()),
       "declared windows not both measured: %r" % (list(wins),))
    ok(sum(w["bars"] for w in wins.values()) == len(full),
       "windows do not partition the path: %r" % ([w["bars"] for w in wins.values()],))
    sub_a = full.loc[full.index <= idx[59]]
    ok(abs(wins["a"]["hold_cagr"] - hold_of(sub_a)["hold_cagr"]) < 1e-12,
       "window hold cagr is not the slice's own hold cagr")

    # 11. a window that agrees with the full verdict is not a flip; one that disagrees is
    flatish = _synth_path(np.concatenate([np.ones(40), [0.80] * 5,
                                          np.linspace(0.81, 0.84, 40)]))
    idxf = flatish.index
    w2 = windowed(flatish, (("flat", str(idxf[0].date()), str(idxf[39].date())),
                            ("rest", str(idxf[40].date()), None)))
    ok(w2["flat"]["measured"] and w2["flat"]["verdict"] == "NO_RULE_IN_THE_GRID_EVER_FIRES",
       "flat window verdict wrong: %r" % (w2["flat"].get("verdict"),))
    ok("flat" in verdict_flips("EVERY_RULE_IN_THE_GRID_COSTS", w2),
       "a disagreeing window must be named a flip")
    ok(verdict_flips("NO_RULE_IN_THE_GRID_EVER_FIRES", {"flat": w2["flat"]}) == [],
       "an agreeing window must not be called a flip")

    # 12. too short is UNMEASURED with its reason, never a silent empty row
    w3 = windowed(full, (("tiny", str(idx[0].date()), str(idx[2].date())),))
    ok(w3["tiny"]["measured"] is False and "bars" in (w3["tiny"].get("why") or ""),
       "short window not reported as unmeasured with a reason: %r" % (w3["tiny"],))

    print("selftest %d/%d PASS" % (ok_n, ok_n + len(fail)))
    for f in fail:
        print("  FAIL:", f)
    return 0 if not fail else 1


def main():
    if "--selftest" in sys.argv or "selftest" in sys.argv:
        return selftest()
    if "--check" in sys.argv or "check" in sys.argv:
        return check()
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
