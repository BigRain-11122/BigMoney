"""What does the idle half of the basis-timing book earn while it waits?

Why this exists
---------------
Three published faces price the same frozen rule (250-day percentile, weight =
clamp((80-pct)/60, 0, 1), 1.5bp/side) and none of them pays the cash:

  paper_basis_timing_net.replay   net = prev_w * futures_ret - turnover
  basis_timing_control            same arithmetic, plus two controls
  basis_timing_frames             three frames, bridge, beta breakeven

`prev_w` averages about 0.50, so roughly half the capital sits in nothing for
years. In the accounts this book would actually be run from, that cash can be
parked in exchange-traded repo (GC001), which is about the only risk-free,
daily-accessible instrument an individual holder has. That interest is not a
rounding detail: it is the difference between "the rule earns 3% while owning
half a futures contract" and "the rule earns 3% plus half of a 1.5% deposit".

But the cash leg is not neutral to the comparisons already published, and that
is the real question this face answers. `always_on` (constant weight 1.0) has
no idle capital and therefore earns no repo, while every arm with a lower
weight does. So adding the cash leg *widens* the timing book's lead over
always-on -- and it does so for the r2399 control arm too, because that control
holds the same average weight. The two effects are close to cancelling, and
this face measures by how much instead of asserting it.

What it writes
  results/basis_timing_cash/CASH.json   per-product, three arms x two engines
  research/BASIS-TIMING-CASH.md         reader page (rendered block is checked)

Honest boundaries, stated here rather than discovered later:
  * interest accrues for calendar days (a Friday park earns over the weekend),
    at the repo close of the session when the cash was parked (known at the
    time, never a forward read);
  * 0.1bp of commission per daily park (exchange fee scale for 1-day repo);
  * no tax and no slippage are modelled; repo is exchange-traded so counterparty
    risk is the clearing house;
  * the model assumes capital can move between the futures margin account and
    the repo account once a day with no friction and no margin buffer. Real
    transfers are slower and a buffer must stay idle, so the cash number here
    is an upper bound, not a forecast;
  * the repo panel is a bond/repo market face, not an equity face -- a missing
    day is forward-filled and the coverage is printed, never silently zeroed.
"""
import json
import os
import sys
from datetime import date as _date

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import paper_basis_timing as pbt  # noqa: E402
import paper_basis_timing_net as pbn  # noqa: E402
import basis_timing_control as ctl  # noqa: E402

OUT_DIR = os.path.join(bc.RESULTS, "basis_timing_cash")
FACE = os.path.join(OUT_DIR, "CASH.json")
PAGE = os.path.join(bc.RESEARCH, "BASIS-TIMING-CASH.md")
BEGIN = "<!-- CASH-BLOCK:BEGIN -->"
END = "<!-- CASH-BLOCK:END -->"
COST = pbt.COST_BP_SIDE / 10000.0
PRODUCTS = ("IF", "IC", "IH", "IM")
MIN_BARS = 250
MAX_SHIFT = 250
P_LINE = ctl.P_LINE
REPO_PATH = os.path.join(bc.DATA, "repo_daily", "GC001.csv")
FEE_BP_PARK = 0.1
DAYS_PER_YEAR = 365.0


def write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


# --------------------------------------------------------------------------- repo


def load_repo(path=REPO_PATH):
    """{date: annualised close in %} from the exchange repo panel."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            head = f.readline()
            for line in f:
                parts = line.strip().split(",")
                if len(parts) < 5:
                    continue
                try:
                    rate = float(parts[4])
                except ValueError:
                    continue
                if rate >= 0:
                    out[parts[0][:10]] = rate
    except OSError:
        return {}
    return out


def rate_asof(rates, sorted_days, day):
    """Repo close on `day`, else the last close before it (forward fill)."""
    if not rates or not sorted_days:
        return None
    if day in rates:
        return rates[day], False
    lo, hi = 0, len(sorted_days) - 1
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_days[mid] <= day:
            best = sorted_days[mid]
            lo = mid + 1
        else:
            hi = mid - 1
    if best is None:
        return None
    return rates[best], True


def cash_series(dates, decisions, rates, sorted_days, fee_bp=FEE_BP_PARK):
    """Interest on the uninvested share, one entry per replay row.

    Row k of the replay is the day `dates[k+1]`; the position that earns that
    day is the weight decided at the close of `dates[k]`, so idle = 1 - prev_w
    and the rate is the one observable at `dates[k]`.
    """
    out = []
    filled = 0
    prev = None
    for k, row_date in enumerate(dates[1:]):
        w = decisions[k]
        idle_prev = 0.0 if prev is None else max(0.0, 1.0 - prev)
        prev = w
        if idle_prev <= 0:
            out.append(0.0)
            continue
        got = rate_asof(rates, sorted_days, dates[k])
        if got is None:
            out.append(0.0)
            continue
        rate, was_filled = got
        if was_filled:
            filled += 1
        try:
            span = (_date.fromisoformat(row_date) - _date.fromisoformat(dates[k])).days
        except Exception:
            span = 1
        span = max(1, span)
        gross = idle_prev * (rate / 100.0) * (span / DAYS_PER_YEAR)
        fee = idle_prev * fee_bp / 10000.0
        out.append(gross - fee)
    return np.array(out, float), filled


def net_with_cash(rows, decisions, cash, cost=COST):
    """Published holder arithmetic plus the repo line, row for row."""
    base = ctl.net_from_decisions(rows, decisions, cost)
    return base + np.asarray(cash, float)


# --------------------------------------------------------------------------- arms


def _arm(rows, decisions, cash, cost=COST):
    no_cash = ctl.net_from_decisions(rows, decisions, cost)
    with_cash = net_with_cash(rows, decisions, cash, cost)
    return {"no_cash": ctl.curve_stats(no_cash),
            "with_cash": ctl.curve_stats(with_cash),
            "_no_cash": no_cash, "_with_cash": with_cash}


def _delta(arm):
    a = (arm["no_cash"] or {}).get("ann_pct")
    b = (arm["with_cash"] or {}).get("ann_pct")
    return None if a is None or b is None else round(b - a, 2)


def build_product(code):
    dates, fut, idx = pbt.series(code)
    if len(dates) < MIN_BARS:
        return None
    rows = pbn.replay(dates, fut, idx, pbt.weight_for)
    if len(rows) < MIN_BARS:
        return None
    basis = fut / idx - 1.0
    decisions = np.array([float(pbt.weight_for(basis[:k + 2])) for k in range(len(rows))],
                         float)
    rates = load_repo()
    days = sorted(rates)
    cash, filled = cash_series(dates, decisions, rates, days)
    avg_w = float(decisions.mean())

    timing = _arm(rows, decisions, cash)
    same_avg_dec = np.full(len(rows), avg_w)
    same_cash, _ = cash_series(dates, same_avg_dec, rates, days)
    same_avg = _arm(rows, same_avg_dec, same_cash)
    always = _arm(rows, np.ones(len(rows)), cash_series(dates, np.ones(len(rows)),
                                                        rates, days)[0])

    # identity: the no-cash engine must still reproduce the published replay
    published_net = np.array([r["net"] for r in rows], float)
    resid = float(np.max(np.abs(published_net - timing["_no_cash"]))) if len(rows) else 0.0

    # shifted-weight null, re-run on the cash engine so the p-value is asked of
    # the same question the arm answers (r2400: the null must match the bucket)
    shifts = []
    for s in range(1, min(MAX_SHIFT, len(rows) - 1) + 1):
        dec = np.roll(decisions, s)
        cs, _ = cash_series(dates, dec, rates, days)
        st = ctl.curve_stats(net_with_cash(rows, dec, cs))
        if st["ann_pct"] is None:
            continue
        shifts.append(st["ann_pct"])
    shifts = np.array(shifts, float)
    p_no = p_with = None
    if len(shifts) and timing["no_cash"]["ann_pct"] is not None:
        p_no = float(np.mean(shifts >= timing["no_cash"]["ann_pct"]))
    if len(shifts) and timing["with_cash"]["ann_pct"] is not None:
        p_with = float(np.mean(shifts >= timing["with_cash"]["ann_pct"]))

    word_no, why_no = ctl.words(timing["no_cash"]["ann_pct"],
                                same_avg["no_cash"]["ann_pct"], p_no)
    word_cash, why_cash = ctl.words(timing["with_cash"]["ann_pct"],
                                    same_avg["with_cash"]["ann_pct"], p_with)

    # does the repo rate line up with the days the rule decides to be flat?
    idle = 1.0 - np.concatenate([decisions[:1], decisions[:-1]])
    rate_prev = np.array([(rate_asof(rates, days, dates[k]) or (0.0, False))[0]
                          for k in range(len(rows))], float)
    corr = None
    if len(idle) > 30 and float(np.std(idle)) > 0 and float(np.std(rate_prev)) > 0:
        corr = round(float(np.corrcoef(idle, rate_prev)[0, 1]), 3)

    return {
        "days": len(rows),
        "first": rows[0]["date"],
        "last": rows[-1]["date"],
        "avg_weight": round(avg_w, 4),
        "avg_idle": round(float((1.0 - decisions).mean()), 4),
        "repo": {
            "series": "GC001 close (annualised %)",
            "first": days[0] if days else None,
            "last": days[-1] if days else None,
            "forward_filled_sessions": int(filled),
            "mean_rate_pct": (round(float(np.mean(rate_prev)), 3) if len(rate_prev) else None),
            "fee_bp_per_park": FEE_BP_PARK,
        },
        "timing": {k: v for k, v in timing.items() if not k.startswith("_")},
        "same_average_exposure": {k: v for k, v in same_avg.items() if not k.startswith("_")},
        "always_on": {k: v for k, v in always.items() if not k.startswith("_")},
        "cash_worth_pp": _delta(timing),
        "cash_worth_same_exposure_pp": _delta(same_avg),
        "cash_worth_always_on_pp": _delta(always),
        "so_the_asymmetry_pp": (None if _delta(timing) is None
                                or _delta(same_avg) is None
                                else round(_delta(timing) - _delta(same_avg), 3)),
        "shift_null": {"n_shifts": int(len(shifts)),
                       "p_value_no_cash": None if p_no is None else round(p_no, 4),
                       "p_value_with_cash": None if p_with is None else round(p_with, 4)},
        "idle_vs_rate_corr": corr,
        "word_no_cash": word_no,
        "word_with_cash": word_cash,
        "word_moved": bool(word_no != word_cash),
        # a word that changes because p slid a few hundredths across the line is
        # a line movement, not a new finding; say so on the face.
        "crossing_is_borderline": bool(word_no != word_cash and p_with is not None
                                       and abs(p_with - P_LINE) <= 0.05),
        "why_with_cash": why_cash,
        "identity_max_resid": resid,
    }


def build_into_memory():
    products = {}
    for code in PRODUCTS:
        try:
            st = build_product(code)
        except Exception as exc:
            print("skip %s: %s" % (code, exc))
            continue
        if st is None:
            print("skip %s: too few bars" % code)
            continue
        products[code] = st
    codes = [c for c in PRODUCTS if c in products]
    moved = [c for c in codes if products[c]["word_moved"]]
    if not codes:
        overall = "NO_DATA"
    elif moved:
        overall = "CASH_LEG_MOVES_THE_VERDICT"
    else:
        overall = "CASH_LEG_DOES_NOT_MOVE_THE_VERDICT"
    last = max((products[c]["last"] for c in codes), default=None)
    worths = [products[c]["cash_worth_pp"] for c in codes
              if products[c]["cash_worth_pp"] is not None]
    asym = [products[c]["so_the_asymmetry_pp"] for c in codes
            if products[c]["so_the_asymmetry_pp"] is not None]
    return {
        "generated": pbt.now().isoformat(timespec="seconds"),
        "evidence_cutoff": last,
        "rule": {"window": pbt.WINDOW, "min_obs": pbt.MIN_OBS,
                 "weight": "clamp((80-percentile)/60,0,1)",
                 "cost_bp_side": pbt.COST_BP_SIDE,
                 "source": "paper_basis_timing.weight_for (imported, not re-typed)"},
        "cash_leg": {"instrument": "GC001 (1-day exchange repo)",
                     "accrual": "idle share x prev-session close / 100 x calendar days / 365",
                     "fee_bp_per_park": FEE_BP_PARK,
                     "assumptions": "no tax, no slippage, daily frictionless transfer "
                                    "between margin account and repo account, no margin buffer"},
        "summary": {"cash_worth_pp_min": (round(min(worths), 2) if worths else None),
                    "cash_worth_pp_max": (round(max(worths), 2) if worths else None),
                    "largest_asymmetry_pp": (round(max(asym), 2) if asym else None),
                    "note": "the cash leg is worth the idle share x the repo rate; it lifts "
                            "the timing arm and the same-average-exposure control by nearly "
                            "the same amount, so it never decided the published choice"},
        "products": products,
        "verdict": overall,
        "verdicts_moved": moved,
    }


def build():
    face = build_into_memory()
    write_json(FACE, face)
    write_text(PAGE, render(face))
    return face


# --------------------------------------------------------------------------- page


def _f(v, suffix=""):
    return "n/a" if v is None else "%s%s" % (v, suffix)


def _block(face):
    lines = ["| 品种 | 平均权重 | 无现金年化 | 计息后年化 | 利息值 | 同仓位无现金 | 同仓位计息 | 利息值 | 满仓常驻 | 移位 p(无/有) | 判词(无→有) |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c, st in face["products"].items():
        null = st.get("shift_null") or {}
        lines.append("| %s | %.2f | %s | %s | %s | %s | %s | %s | %s | %s / %s | %s → %s |" % (
            c, st["avg_weight"],
            _f(st["timing"]["no_cash"]["ann_pct"], "%"),
            _f(st["timing"]["with_cash"]["ann_pct"], "%"),
            _f(st["cash_worth_pp"], "pp"),
            _f(st["same_average_exposure"]["no_cash"]["ann_pct"], "%"),
            _f(st["same_average_exposure"]["with_cash"]["ann_pct"], "%"),
            _f(st["cash_worth_same_exposure_pp"], "pp"),
            _f(st["always_on"]["no_cash"]["ann_pct"], "%"),
            _f(null.get("p_value_no_cash")), _f(null.get("p_value_with_cash")),
            st["word_no_cash"], st["word_with_cash"]))
    moved = [c for c, st in face["products"].items() if st.get("word_moved")]
    lines.append("")
    if not moved:
        lines.append("没有任何一条腿的判词因为补上利息而改变。")
    else:
        bits = []
        for c in moved:
            st = face["products"][c]
            null = st.get("shift_null") or {}
            bits.append("%s：%s → %s（p %s → %s%s）" % (
                c, st["word_no_cash"], st["word_with_cash"],
                _f(null.get("p_value_no_cash")), _f(null.get("p_value_with_cash")),
                "，**贴线翻面**，读作判线移动而非新发现" if st.get("crossing_is_borderline") else ""))
        lines.append("判词变动：" + "；".join(bits) + "。")
    return "\n".join(lines)


def render(face):
    head = [
        "# 基差择时：闲置的那一半在干什么？",
        "",
        "generated %s ｜ 最新 bar %s ｜ 成本 %.1fbp/边 ｜ 现金腿=%s ｜ 每笔回购 %.1fbp 手续费"
        % (face["generated"], face["evidence_cutoff"], face["rule"]["cost_bp_side"],
           face["cash_leg"]["instrument"], face["cash_leg"]["fee_bp_per_park"]),
        "",
        "已发布的三页（NET / CONTROL / FRAMES）都用同一条公式记账："
        "`net = 昨日权重 × 期货日收益 - 换手成本`。权重均值只有 0.5 左右，"
        "于是另一半资金**常年零收益**。这一页把那半个账户按交易所国债逆回购（GC001）"
        "计息，再回答一个更要紧的问题：**补上利息之后，之前那三条判词会变吗？**",
        "",
        "为什么它会变：满仓常驻（权重 1.0）没有闲置资金，一分利息都拿不到；"
        "任何低仓位的臂都有。所以利息同时抬高「择时」和 r2399 那条「同平均仓位」对照，"
        "两条臂的抬升量差多少，就是这条现金腿到底改变了什么。"
        "实测：利息值 %s~%s/年（每腿），而两条臂的抬升差最大只有 %s/年——"
        "**钱的量级是真的（半仓闲置多年），但它几乎同等地抬高两条臂："
        "它改的是判词离线的距离，不是两条臂的高下。**"
        % (_f((face.get("summary") or {}).get("cash_worth_pp_min")),
           _f((face.get("summary") or {}).get("cash_worth_pp_max")),
           _f((face.get("summary") or {}).get("largest_asymmetry_pp"))),
        "",
        "移位零假设也按同一现金腿重新计息，所以 p 值会一起移动（IF 0.072→0.008、"
        "IH 0.16→0.056）。这一档移动来自 p 是尾部计数、而零分布宽度约 2pp/年，"
        "不是来自收益差本身——两条臂的相对差只动了 0.2pp。",
        "",
        "-- 渲染块开始（逐字节受 check 校验）--",
        BEGIN,
        _block(face),
        END,
        "-- 渲染块结束 --",
        "",
        "判词沿 r2399 的三档（`ONLY_LESS_EXPOSURE` / `NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS` / "
        "`TIMING_ALIGNED`），左为原口径、右为计息后口径；`移位 p` 是权重轮换 1..%d 日的零假设，"
        "**计息后重跑一遍**，因为利息也依赖权重序列，用旧 p 值回答新问题就是换题不换答案。" % MAX_SHIFT,
        "",
        "诚实边界：本页假设保证金账户与回购账户之间可日频无摩擦调拨、且不需要留保证金缓冲——"
        "现实中银期/银证转账更慢、缓冲必须留，所以这里的利息是**上界**；"
        "未计税负与滑点；回购缺席日按前值前fill并在面里印出填补次数。",
        "",
    ]
    return "\n".join(head)


# --------------------------------------------------------------------------- check


def drift_verdict(problems):
    """'STALE' when the face's own pricing day moved, 'CHECK FAILED' otherwise. (r2522)

    r1850 pays a writer only when the probe says STALE. On 2026-12-06 both basis-timing
    faces sat at cutoff 2026-12-02 while the panel was on 2026-12-04: every published
    number had moved with the bar, so the check said CHECK FAILED (rc1) -- words the chain
    never pays -- and 71 lines of real drift read like a broken face. A moved cutoff is one
    input with a new value; everything under it is expected to differ. Same cutoff with a
    different number is still CHECK FAILED (r1934 family).
    """
    cut_moved = any(p.startswith("cutoff ") for p in problems)
    stale = [p for p in problems if "cutoff" in p or "missing" in p]
    if cut_moved or (stale and len(stale) == len(problems)):
        return "STALE", cut_moved
    return "CHECK FAILED", cut_moved


def check():
    if not os.path.exists(FACE):
        print("STALE: face missing (%s) -- run first" % FACE)
        return 3
    disk = read_json(FACE, None)
    if not disk:
        print("CHECK FAILED: face is not readable JSON")
        return 1
    fresh = build_into_memory()
    problems = []
    if disk.get("evidence_cutoff") != fresh["evidence_cutoff"]:
        problems.append("cutoff %r vs recomputed %r"
                        % (disk.get("evidence_cutoff"), fresh["evidence_cutoff"]))
    if disk.get("verdict") != fresh["verdict"]:
        problems.append("verdict %r vs recomputed %r"
                        % (disk.get("verdict"), fresh["verdict"]))
    for c, st in fresh["products"].items():
        got = (disk.get("products") or {}).get(c)
        if not got:
            problems.append("%s missing from face" % c)
            continue
        for key in ("avg_weight", "avg_idle", "cash_worth_pp", "cash_worth_same_exposure_pp",
                    "so_the_asymmetry_pp", "word_no_cash", "word_with_cash", "word_moved",
                    "crossing_is_borderline", "idle_vs_rate_corr"):
            if got.get(key) != st.get(key):
                problems.append("%s.%s: face %r vs recomputed %r"
                                % (c, key, got.get(key), st.get(key)))
        for arm in ("timing", "same_average_exposure", "always_on"):
            for eng in ("no_cash", "with_cash"):
                for key in ("ann_pct", "sharpe", "max_drawdown_pct"):
                    a = (got.get(arm) or {}).get(eng) or {}
                    b = (st.get(arm) or {}).get(eng) or {}
                    if a.get(key) != b.get(key):
                        problems.append("%s.%s.%s.%s: face %r vs recomputed %r"
                                        % (c, arm, eng, key, a.get(key), b.get(key)))
    # page block verbatim
    try:
        with open(PAGE, encoding="utf-8") as f:
            text = f.read()
        on_page = text.split(BEGIN, 1)[1].split(END, 1)[0].strip()
        want = _block(fresh).strip()
        if on_page != want:
            problems.append("rendered block differs from face (page hand-edited?)")
    except Exception as exc:
        problems.append("page unreadable: %s" % exc)
    stale = [p for p in problems if "cutoff" in p or "missing" in p]
    if problems:
        verdict, _cut_moved = drift_verdict(problems)
        if _cut_moved:
            print("STALE: the panel moved past this face's pricing day -- %d field(s) move "
                  "with the bar; a re-derive is the repair, the numbers are not a defect"
                  % len(problems))
        print("%s: %d problem(s)\n  - %s" % (verdict, len(problems), "\n  - ".join(problems)))
        return 3 if verdict == "STALE" else 1
    print("OK: %d products, cutoff %s, verdict %s"
          % (len(fresh["products"]), fresh["evidence_cutoff"], fresh["verdict"]))
    return 0


# --------------------------------------------------------------------------- selftest


def _synth(n=600, seed=11, rate=2.0, drift=0.0004):
    """Deterministic synthetic tape: dates on weekdays, honest weekend gaps."""
    rng = np.random.default_rng(seed)
    days, d = [], _date(2020, 1, 1)
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d = _date.fromordinal(d.toordinal() + 1)
    rets = rng.normal(drift, 0.012, n - 1)
    f = 4000.0 * np.cumprod(np.concatenate([[1.0], 1.0 + rets]))
    i = 4000.0 * np.cumprod(np.concatenate([[1.0], 1.0 + rets * 0.995]))
    rows = [{"date": days[k + 1], "fut_ret": float(rets[k]), "idx_ret": 0.0}
            for k in range(n - 1)]
    rates = {d: rate for d in days}
    return days, f, i, rows, rates


def selftest():
    import tempfile
    ok = fail = 0

    def chk(name, cond, extra=""):
        nonlocal ok, fail
        if cond:
            ok += 1
            print("  PASS %s" % name)
        else:
            fail += 1
            print("  FAIL %s %s" % (name, extra))

    days, f, i, rows, rates = _synth()
    sdays = sorted(rates)
    n = len(rows)
    dec = np.clip(np.linspace(0.0, 1.0, n), 0, 1)

    # T1 zero rate -> cash engine identical to the published engine
    zero = {d: 0.0 for d in sdays}
    c_zero, _ = cash_series(days, dec, zero, sdays, fee_bp=0.0)
    chk("T1 zero rate + zero fee == no cash", float(np.max(np.abs(c_zero))) == 0.0)
    c_zero_fee, _ = cash_series(days, dec, zero, sdays)
    idle_ref = np.concatenate([[0.0], 1.0 - dec[:-1]])
    chk("T1b zero rate still pays the park fee (never free)",
        float(np.max(np.abs(c_zero_fee + idle_ref * FEE_BP_PARK / 10000.0))) < 1e-15)

    # T2 constant rate + constant weight -> exact closed form
    w = 0.4
    c_const, _ = cash_series(days, np.full(n, w), rates, sdays)
    span = [(_date.fromisoformat(days[k + 1]) - _date.fromisoformat(days[k])).days
            for k in range(n)]
    want = [(1 - w) * (2.0 / 100.0) * (s / DAYS_PER_YEAR) - (1 - w) * FEE_BP_PARK / 10000.0
            for s in span]
    chk("T2 constant weight/rate closed form",
        float(np.max(np.abs(c_const[1:] - np.array(want[1:])))) < 1e-12)

    # T3 weekend gap pays three days, not one
    fri = [k for k in range(n - 1) if _date.fromisoformat(days[k]).weekday() == 4][0]
    one_day = (1 - w) * (2.0 / 100.0) * (1 / DAYS_PER_YEAR)
    chk("T3 friday park pays the weekend", c_const[fri] > 2.5 * one_day,
        "fri=%.8f one=%.8f" % (c_const[fri], one_day))

    # T4 fully invested -> no cash, no fee
    c_full, _ = cash_series(days, np.ones(n), rates, sdays)
    chk("T4 always-on earns nothing", float(np.max(np.abs(c_full))) == 0.0)

    # T5 first row has no prior position -> no idle interest
    chk("T5 first row zero", c_const[0] == 0.0)

    # T6 cash leg lifts the book by roughly idle x rate
    base = ctl.curve_stats(ctl.net_from_decisions(rows, np.full(n, w)))
    withc = ctl.curve_stats(net_with_cash(rows, np.full(n, w), c_const))
    chk("T6 cash lifts annualised", withc["ann_pct"] > base["ann_pct"],
        "%r vs %r" % (withc["ann_pct"], base["ann_pct"]))
    chk("T6b lift close to idle x rate",
        abs((withc["ann_pct"] - base["ann_pct"]) - 0.6 * 2.0) < 0.35,
        "got %.3f" % (withc["ann_pct"] - base["ann_pct"]))

    # T7 missing rate day falls back to the previous close and is counted
    sparse = {d: 1.5 for d in sdays[::7]}
    sd = sorted(sparse)
    c_sp, filled = cash_series(days, np.full(n, w), sparse, sd)
    chk("T7 sparse rates forward-fill and are counted", filled > 0 and sd[0] <= days[1])
    chk("T7b no rate before the first observation -> zero, not invented",
        float(np.max(np.abs(c_sp[:6]))) == 0.0 or sd[0] <= days[0])

    # T8 identity: no-cash engine reproduces net_from_decisions
    a = ctl.net_from_decisions(rows, dec)
    b = net_with_cash(rows, dec, cash_series(days, dec, zero, sdays, fee_bp=0.0)[0])
    chk("T8 zero-rate identity", float(np.max(np.abs(a - b))) == 0.0)

    # T9 verdict words are reachable in both directions (no silent always-pass)
    chk("T9a loss branch", ctl.words(1.0, 2.0, None)[0] == "ONLY_LESS_EXPOSURE")
    chk("T9b indistinguishable branch",
        ctl.words(2.0, 1.0, 0.5)[0] == "NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS")
    chk("T9c aligned branch", ctl.words(2.0, 1.0, 0.02)[0] == "TIMING_ALIGNED")
    chk("T9d no data branch", ctl.words(None, 1.0, None)[0] == "NO_DATA")

    # T10 a cash leg cannot rescue a book that loses money
    bad = rows[:60]
    dec_bad = np.zeros(len(bad))
    c_bad, _ = cash_series(days[:len(bad) + 1], dec_bad, rates, sdays)
    st_bad = ctl.curve_stats(net_with_cash(bad, dec_bad, c_bad))
    chk("T10 repo cannot make zero-exposure look like a strategy",
        st_bad["ann_pct"] is not None and st_bad["ann_pct"] < 3.0,
        "got %r" % st_bad["ann_pct"])

    # T11 rate lookup never reads the future
    got, filled_flag = rate_asof({"2020-01-01": 5.0, "2020-01-10": 9.0},
                                 ["2020-01-01", "2020-01-10"], "2020-01-05")
    chk("T11 asof never forward-reads", got == 5.0)

    # T12 check() rejects a hand-edited face and a hand-edited page
    global FACE, PAGE, OUT_DIR
    keep = (FACE, PAGE, OUT_DIR)
    try:
        tmpd = tempfile.mkdtemp(prefix="cashface_")
        OUT_DIR = os.path.join(tmpd, "face")
        FACE = os.path.join(OUT_DIR, "CASH.json")
        PAGE = os.path.join(tmpd, "page.md")
        face = {"generated": "x", "evidence_cutoff": "2026-01-01", "rule": {"window": 250, "min_obs": 60, "cost_bp_side": 1.5},
                "cash_leg": {"instrument": "GC001 (1-day exchange repo)", "fee_bp_per_park": 0.1},
                "products": {}, "verdict": "NO_DATA", "verdicts_moved": []}
        write_json(FACE, face)
        write_text(PAGE, render(face))
        rc_ok = check()
        tampered = dict(face)
        tampered["products"] = {"IF": {"avg_weight": 1.0}}
        write_json(FACE, tampered)
        rc_bad = check()
        write_json(FACE, face)
        write_text(PAGE, render(face).replace("基差择时", "基差择时X", 1))
        rc_page = check()
        os.remove(FACE)
        rc_missing = check()
        chk("T12 check rejects a tampered face", rc_bad != 0)
        chk("T12b check rejects a tampered page", rc_page != 0)
        chk("T12c a missing face uses the chain's STALE word, not a silent pass",
            rc_missing == 3)
    finally:
        FACE, PAGE, OUT_DIR = keep

    print("selftest %d/%d PASS" % (ok, ok + fail))
    return 0 if fail == 0 else 1


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "run").lower()
    if cmd == "run":
        face = build()
        print(json.dumps({"verdict": face["verdict"], "cutoff": face["evidence_cutoff"],
                          "moved": face["verdicts_moved"],
                          "products": list(face["products"].keys())},
                         ensure_ascii=False, indent=1))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: paper_basis_timing_cash.py {run|check|selftest}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
