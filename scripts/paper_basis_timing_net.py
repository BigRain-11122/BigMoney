"""What would a holder of the paper line actually have earned?

Why this exists
---------------
research/PAPER-BASIS-TIMING.md records, for the one cell that cleared every
criterion (basis timing-to-size), the *spread* leg only: `carry = prev_w *
(futures return - index return)`. That is the basis convergence, not the
portfolio. A holder of that rule owns the futures contract, so his daily
return is `prev_w * futures return - cost`, which also carries the index beta
he is exposed to. The two numbers are not the same, and the page that only
prints the first one can look profitable while the position loses money.

This face replays the frozen rule (same 250-day percentile, same
clamp((80-pct)/60, 0, 1), same 1.5bp/side) and prints both:
  * net_pct   -- what a holder earns (futures close-to-close, minus turnover)
  * carry_pct -- the published spread leg (identity: net - carry == prev_w*idx_ret)

What it writes
  results/paper_basis_timing/NET.json   per-product readings
  research/PAPER-BASIS-TIMING-NET.md    reader page (rendered block is checked)

It never invents a bar and never rewrites the published ledger. `check`
re-derives everything and compares both the face and the rendered block
verbatim; a byte of drift is rc3.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import paper_basis_timing as pbt  # noqa: E402

OUT_DIR = pbt.OUT_DIR
FACE = os.path.join(OUT_DIR, "NET.json")
PAGE = os.path.join(bc.RESEARCH, "PAPER-BASIS-TIMING-NET.md")
COST = pbt.COST_BP_SIDE / 10000.0
BEGIN = "<!-- NET-BLOCK:BEGIN -->"
END = "<!-- NET-BLOCK:END -->"
DILUTE_PP = 1.0


def _roll_mask(basis):
    db = np.abs(np.diff(basis))
    scale = max(float(np.median(db)), 0.001) if len(db) else 0.001
    return np.array([x > 8.0 * scale and x > 0.005 for x in db])


def replay(dates, f, i, weight_fn):
    """Same arithmetic as paper_basis_timing.run(), with the holder's leg added."""
    basis = f / i - 1.0
    r_f = np.diff(f) / f[:-1]
    r_i = np.diff(i) / i[:-1]
    spread = r_f - r_i
    roll = _roll_mask(basis)
    rows = []
    prev_w = None
    for k in range(len(spread)):
        w = float(weight_fn(basis[:k + 2]))
        turnover = 0.0 if prev_w is None else abs(w - prev_w) * COST
        if prev_w is None:
            net = 0.0
            carry = 0.0
        else:
            net = prev_w * float(r_f[k]) - turnover
            carry = (0.0 if roll[k] else prev_w * float(spread[k])) - turnover
        rows.append({
            "date": dates[k + 1],
            "weight": round(w, 4),
            "prev_weight": None if prev_w is None else round(prev_w, 4),
            "prev_weight_raw": prev_w,
            "fut_ret": float(r_f[k]),
            "idx_ret": float(r_i[k]),
            "rolled": bool(roll[k]),
            "net": net,
            "carry": carry,
        })
        prev_w = w
    return rows


def stats(rows):
    if not rows:
        return None
    net = np.array([r["net"] for r in rows], float)
    carry = np.array([r["carry"] for r in rows], float)
    nav_net = float(np.cumprod(1.0 + net)[-1])
    nav_carry = float(np.cumprod(1.0 + carry)[-1])
    peak = np.maximum.accumulate(np.concatenate([[1.0], np.cumprod(1.0 + net)[:]]))
    curve = np.concatenate([[1.0], np.cumprod(1.0 + net)])
    dd = float(np.min(curve / peak - 1.0))
    sd = float(np.std(net, ddof=1)) if len(net) > 1 else 0.0
    sharpe = float(np.mean(net) / sd * np.sqrt(bc.TRADING_DAYS)) if sd > 0 else None
    n = len(net)
    w = np.array([r["weight"] for r in rows], float)
    years = {}
    for r in rows:
        y = r["date"][:4]
        years[y] = years.get(y, 0.0) + r["net"]
    return {
        "days": n,
        "first": rows[0]["date"],
        "last": rows[-1]["date"],
        "nav_net": nav_net,
        "cum_net_pct": round((nav_net - 1.0) * 100, 3),
        "cum_carry_pct": round((nav_carry - 1.0) * 100, 3),
        "ann_net_pct": round((nav_net ** (bc.TRADING_DAYS / n) - 1.0) * 100, 2) if n >= 20 else None,
        "ann_carry_pct": round((nav_carry ** (bc.TRADING_DAYS / n) - 1.0) * 100, 2) if n >= 20 else None,
        "sharpe_net": None if sharpe is None else round(sharpe, 3),
        "max_drawdown_pct": round(dd * 100, 2),
        "days_in_market": int((w > 0).sum()),
        "avg_weight": round(float(w.mean()), 4),
        "years_net_pct": {y: round(v * 100, 2) for y, v in sorted(years.items())},
        "rolled_days": int(sum(1 for r in rows if r["rolled"])),
    }


def always_on_holder(f):
    """What a constant full weight (no timing, no turnover) would have earned.

    The right comparison for the timing line: both books own the contract, so
    the index beta is common and only the difference is the timing's own work.
    """
    n = len(f) - 1
    if n < 20:
        return None
    nav = float(f[-1] / f[0])
    return {"days": n,
            "nav": nav,
            "cum_net_pct": round((nav - 1.0) * 100, 3),
            "ann_net_pct": round((nav ** (bc.TRADING_DAYS / n) - 1.0) * 100, 2)}


def verdict(st):
    if st is None or st["ann_net_pct"] is None or st["ann_carry_pct"] is None:
        return {"word": "NO_DATA", "why": "not enough bars to annualise"}
    gap = st["ann_net_pct"] - st["ann_carry_pct"]
    base = st.get("always_on_ann_net_pct")
    if base is not None:
        delta = st["ann_net_pct"] - base
        if delta < 0:
            return {"word": "TIMING_LOSES_TO_ALWAYS_ON_HOLDER",
                    "why": (f"holder {st['ann_net_pct']}%/yr vs constant full weight "
                            f"{base}%/yr ({delta:+.2f}pp) -- inside the contract the timing "
                            "line is behind simply holding it")}
        if delta < 1.0:
            return {"word": "TIMING_BARELY_BEATS_ALWAYS_ON",
                    "why": (f"holder {st['ann_net_pct']}%/yr vs constant full weight "
                            f"{base}%/yr ({delta:+.2f}pp) -- inside the H1 margin of 1pp")}
        return {"word": "TIMING_BEATS_ALWAYS_ON",
                "why": (f"holder {st['ann_net_pct']}%/yr vs constant full weight "
                        f"{base}%/yr ({delta:+.2f}pp, clears the 1pp H1 margin)")}
    if st["ann_net_pct"] < 0:
        return {"word": "NET_NEGATIVE",
                "why": (f"a holder earns {st['ann_net_pct']}%/yr while the published "
                        f"spread leg reads {st['ann_carry_pct']}%/yr")}
    if gap < -DILUTE_PP:
        return {"word": "PRICE_BETA_DILUTES",
                "why": (f"the holder earns {gap:+.2f}pp/yr less than the spread leg "
                        f"({st['ann_net_pct']} vs {st['ann_carry_pct']}) -- the index beta "
                        "eats part of the carry")}
    if gap > DILUTE_PP:
        return {"word": "PRICE_BETA_ADDS",
                "why": (f"the holder earns {gap:+.2f}pp/yr more than the spread leg "
                        f"({st['ann_net_pct']} vs {st['ann_carry_pct']})")}
    return {"word": "NET_TRACKS_CARRY",
            "why": (f"holder and spread leg land within {DILUTE_PP:.1f}pp/yr of each other "
                    f"({st['ann_net_pct']} vs {st['ann_carry_pct']})")}


def build():
    products = {}
    control = {"identity_max_abs": 0.0, "ledger_weight_mismatch": 0, "ledger_carry_mismatch": 0}
    ledger = pbt.read_json(pbt.LEDGER, {"marks": []})
    marks = {}
    for m in ledger.get("marks", []):
        marks.setdefault(m["product"], {})[m["date"]] = m
    for code in pbt.PRODUCTS:
        dates, f, i = pbt.series(code)
        if len(dates) < 300:
            continue
        rows = replay(dates, f, i, pbt.weight_for)
        # identity: net - carry == prev_w * idx_ret on non-roll rows. On a roll
        # day the published rule zeroes the carry leg (basis jump is masked),
        # so the identity there measures the mask, not an error.
        for r in rows:
            if r["prev_weight"] is None or r["rolled"]:
                continue
            diff = (r["net"] - r["carry"]) - r["prev_weight_raw"] * r["idx_ret"]
            control["identity_max_abs"] = max(control["identity_max_abs"], abs(diff))
        # replay must reproduce the published ledger, or we are pricing a
        # different rule than the one that was published
        pub = marks.get(code, {})
        for r in rows:
            m = pub.get(r["date"])
            if not m:
                continue
            if abs(round(m["weight"], 4) - r["weight"]) > 1e-4:
                control["ledger_weight_mismatch"] += 1
            if abs(round(m["carry_pct"], 6) - round(r["carry"] * 100, 6)) > 1e-4:
                control["ledger_carry_mismatch"] += 1
        st = stats(rows)
        ao = always_on_holder(f)
        st["always_on"] = ao
        st["always_on_ann_net_pct"] = None if not ao else ao["ann_net_pct"]
        st["delta_vs_always_on_pp"] = (None if not ao or st["ann_net_pct"] is None
                                       else round(st["ann_net_pct"] - ao["ann_net_pct"], 2))
        st["verdict"] = verdict(st)
        products[code] = st
    last_bar = max((p["last"] for p in products.values()), default=None)
    return {
        "face": "paper_basis_timing_net",
        "question": ("does the published carry leg equal what a holder of the same rule "
                     "would have earned, or does the index beta eat it?"),
        "rule": {"window": pbt.WINDOW, "min_obs": pbt.MIN_OBS,
                 "weight": "clamp((80-percentile)/60,0,1)",
                 "cost_bp_side": pbt.COST_BP_SIDE,
                 "net_leg": "prev_w * futures close-to-close - turnover",
                 "carry_leg": "published paper_basis_timing marks (spread only)"},
        "evidence_cutoff": last_bar,
        "source": {"ledger": "results/paper_basis_timing/LEDGER.json",
                   "state": "results/paper_basis_timing/STATE.json",
                   "page": "research/PAPER-BASIS-TIMING.md"},
        "control": control,
        "products": products,
        "generated": pbt.now().isoformat(timespec="seconds"),
    }


def _block(face):
    lines = [BEGIN, "",
             "| 品种 | 天数 | 持仓天 | 平均权重 | 持有者累计 | 年化(择时持有) | 年化(常驻持有) | 择时差 | 年化(价差腿) | 夏普(净) | 最大回撤 | 判词 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for code in ("IC", "IM"):
        st = face["products"].get(code)
        if not st:
            continue
        lines.append(
            f"| {code} | {st['days']} | {st['days_in_market']} | {st['avg_weight']:.2f} | "
            f"{st['cum_net_pct']}% | {bc.fmt_pct(st['ann_net_pct'])} | "
            f"{bc.fmt_pct(st['always_on_ann_net_pct'])} | "
            f"{st['delta_vs_always_on_pp']}pp | {bc.fmt_pct(st['ann_carry_pct'])} | "
            f"{st['sharpe_net']} | {st['max_drawdown_pct']}% | {st['verdict']['word']} |")
    lines += ["", END]
    return "\n".join(lines)


def render(face):
    words = [f"{k}: {v['verdict']['word']} — {v['verdict']['why']}"
             for k, v in face["products"].items()]
    head = [
        "# 基差定仓位 · 持有者到底赚到多少",
        "",
        f"generated {face['generated']} | 最新 bar {face['evidence_cutoff']}",
        "",
        "同一份冻结规则（250 日分位 → 权重 = clamp((80-分位)/60, 0, 1)，"
        f"成本 {pbt.COST_BP_SIDE}bp/边）有三种读法：",
        "",
        "* **价差腿**（页面 PAPER-BASIS-TIMING 印的那个 carry）= 权重 × (期货收益 - 指数收益)；",
        "* **择时持有者腿**（这一页）= 权重 × 期货收益 - 换手成本 —— 他一路承担指数涨跌；",
        "* **常驻持有者腿**（对照）= 权重恒 1 × 期货收益 —— 不做任何择时，一直拿着。",
        "",
        "「择时差」= 择时持有 - 常驻持有。两本书都持有同一个合约、吃同一个 beta，"
        "差额才是择时自己挣的那部分；比较它，才不会把 beta 的涨跌记成策略的功过。",
        "",
        "两者逐日恒等关系：`净 - 价差 = 前一日权重 × 当日指数收益`（换手日（roll）除外——"
        "发布规则会在基差跳变那天把价差腿置零，这一天持有者仍承担期货涨跌）。"
        f"本面在非 roll 行实测该恒等式最大残差 {face['control']['identity_max_abs']:.2e}。",
        "",
    ]
    body = _block(face)
    tail = [
        "",
        "判词由数据符号派生，比较基准是**常驻持有者**（同合约、同窗口、权重恒 1）："
        "择时差 < 0 = TIMING_LOSES_TO_ALWAYS_ON_HOLDER；0~1pp = TIMING_BARELY_BEATS_ALWAYS_ON"
        "（落在 bench 面 H1 的 1pp 门槛内）；≥1pp = TIMING_BEATS_ALWAYS_ON。"
        "价差腿只作口径说明列——它是这条线在论文里被读成 GO 的那个数，不是持有者到手的钱。",
        "",
        f"重放控制：与已发布台账逐条对齐，权重不符 {face['control']['ledger_weight_mismatch']} 条、"
        f"carry 不符 {face['control']['ledger_carry_mismatch']} 条（非零即 rc3）。",
    ]
    return "\n".join(head) + "\n" + body + "\n" + "\n".join(tail) + "\n"


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def check(face=None):
    problems = []
    face = face or build()
    c = face["control"]
    if c["ledger_weight_mismatch"]:
        problems.append(f"replay weights differ from the published ledger on "
                        f"{c['ledger_weight_mismatch']} rows")
    if c["ledger_carry_mismatch"]:
        problems.append(f"replay carry differs from the published ledger on "
                        f"{c['ledger_carry_mismatch']} rows")
    if c["identity_max_abs"] > 1e-9:
        problems.append(f"identity (net - carry == prev_w*idx_ret) residual "
                        f"{c['identity_max_abs']:.2e} exceeds 1e-9")
    on_disk = pbt.read_json(FACE, None)
    if not on_disk:
        problems.append("STALE face missing: results/paper_basis_timing/NET.json")
    else:
        for code, st in face["products"].items():
            pub = (on_disk.get("products") or {}).get(code)
            if not pub:
                problems.append(f"STALE face missing product {code}")
                continue
            for key in ("days", "cum_net_pct", "cum_carry_pct", "ann_net_pct",
                        "ann_carry_pct", "max_drawdown_pct", "days_in_market",
                        "always_on_ann_net_pct", "delta_vs_always_on_pp"):
                if pub.get(key) != st.get(key):
                    problems.append(f"face drift {code}.{key}: on disk "
                                    f"{pub.get(key)!r} vs re-derived {st.get(key)!r}")
        if (on_disk.get("evidence_cutoff") != face["evidence_cutoff"]):
            problems.append(f"STALE face cutoff {on_disk.get('evidence_cutoff')} vs "
                            f"re-derived {face['evidence_cutoff']}")
    try:
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
    except FileNotFoundError:
        page = ""
        problems.append("STALE page missing: research/PAPER-BASIS-TIMING-NET.md")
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
                      "products": {k: v["verdict"]["word"] for k, v in face["products"].items()}},
                     ensure_ascii=False))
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

    n = 40
    dates = [f"2024-01-{d:02d}" for d in range(1, n + 1)]
    idx = np.array([100.0 * (1.005 ** k) for k in range(n)])
    fut_hi = np.array([100.0 * (1.01 ** k) for k in range(n)])   # futures 1.0%/day
    one = lambda b: 1.0

    # 1. holder with constant full weight earns the futures series
    rows = replay(dates, fut_hi, idx, one)
    st = stats(rows)
    # first row has no prior weight, so the holder earns n-2 compounding steps
    expect("full weight pays the futures leg",
           abs(st["nav_net"] - (1.01 ** (n - 2))) < 1e-9,
           st["nav_net"])
    # 2. identity net - carry == prev_w * idx_ret on non-roll rows
    worst = max([abs((r["net"] - r["carry"]) - (r["prev_weight_raw"] or 0.0) * r["idx_ret"])
                 for r in rows if r["prev_weight_raw"] is not None and not r["rolled"]] or [0.0])
    expect("identity holds", worst < 1e-12, worst)
    # 3. weight zero earns nothing (the trap this face exists to catch)
    zero = replay(dates, fut_hi, idx, lambda b: 0.0)
    expect("zero weight earns exactly nothing",
           all(abs(r["net"]) < 1e-15 and abs(r["carry"]) < 1e-15 for r in zero))
    # 4. turnover is charged at 1.5bp per unit of |dw|
    flips = replay(dates, np.array([100.0] * n), np.array([100.0] * n),
                   lambda b: 0.5 if len(b) % 2 else 0.0)
    costs = [abs(r["net"]) for r in flips if r["prev_weight"] is not None and
             (r["weight"] == 0.0) != (r["prev_weight"] == 0.0)]
    expect("a 0 -> 0.5 flip costs 0.5*1.5bp",
           costs and abs(costs[0] - 0.5 * 1.5e-4) < 1e-12, costs[:1])
    # 5. a roll day zeroes the carry leg but not the holder leg
    fut_roll = np.array([100.0] * n)
    iv_roll = np.array([100.0] * n)
    fut_roll[n - 1] = 130.0   # one violent jump -> roll mask
    rows = replay(dates, fut_roll, iv_roll, one)
    last = rows[-1]
    expect("roll day keeps the holder leg", last["rolled"] and abs(last["net"]) > 0.01,
           (last["rolled"], last["net"]))
    # 6. verdict is reachable in both directions, on both comparison bases
    v1 = verdict({"ann_net_pct": 5.0, "ann_carry_pct": 9.0})
    v2 = verdict({"ann_net_pct": 12.0, "ann_carry_pct": 9.0})
    v3 = verdict({"ann_net_pct": -3.0, "ann_carry_pct": 9.0})
    expect("verdict reachable both ways",
           v1["word"] == "PRICE_BETA_DILUTES" and v2["word"] == "PRICE_BETA_ADDS"
           and v3["word"] == "NET_NEGATIVE", (v1["word"], v2["word"], v3["word"]))
    # 6b. against the always-on holder the words are the timing ones
    t1 = verdict({"ann_net_pct": 3.0, "ann_carry_pct": 10.0, "always_on_ann_net_pct": 5.0})
    t2 = verdict({"ann_net_pct": 5.5, "ann_carry_pct": 10.0, "always_on_ann_net_pct": 5.0})
    t3 = verdict({"ann_net_pct": 8.0, "ann_carry_pct": 10.0, "always_on_ann_net_pct": 5.0})
    expect("timing words reachable against always-on",
           t1["word"] == "TIMING_LOSES_TO_ALWAYS_ON_HOLDER"
           and t2["word"] == "TIMING_BARELY_BEATS_ALWAYS_ON"
           and t3["word"] == "TIMING_BEATS_ALWAYS_ON", (t1["word"], t2["word"], t3["word"]))
    # 6c. constant full weight is the always-on book itself
    ao = always_on_holder(fut_hi)
    expect("always-on earner pays the futures series",
           abs(ao["nav"] - (1.01 ** (n - 1))) < 1e-9, ao["nav"])
    # 7. drawdown is measured on the holder's curve, not on carry
    crash = np.array([100.0] * (n - 1) + [50.0])
    st_c = stats(replay(dates, crash, idx, one))
    expect("drawdown reads the holder leg", st_c["max_drawdown_pct"] < -45.0,
           st_c["max_drawdown_pct"])
    # 8. missing data yields None rather than a number
    expect("short series has no annualised number",
           stats(replay(dates[:5], idx[:5], idx[:5], one))["ann_net_pct"] is None)
    print(json.dumps({"selftest": "paper_basis_timing_net", "ok": ok, "total": total}))
    return 0 if ok == total else 1


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    face = build()
    pbt.write_json(FACE, face)
    write_text(PAGE, render(face))
    print(json.dumps({"ok": True, "evidence_cutoff": face["evidence_cutoff"],
                      "products": {k: {"net": v["cum_net_pct"], "ann_net": v["ann_net_pct"],
                                       "ann_carry": v["ann_carry_pct"],
                                       "word": v["verdict"]["word"]}
                                   for k, v in face["products"].items()}},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
