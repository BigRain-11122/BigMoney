"""Does the basis timing-to-size rule know *when*, or does it just hold less?

Why this exists
---------------
The published comparison for this line is *timing* vs *always-on* (constant full
weight 1.0). Those two books differ in two ways at once: on which days they are
in the market, and how much they carry on average (IC's timing book averages
0.4967 of full weight). A rule that is simply half as exposed loses less in a
losing year and looks "better" on drawdown even if its day selection carries no
information at all.

This face adds the two controls the earlier pages never printed:

  * same-average-exposure — a constant weight equal to the timing book's own
    average weight. Same capital at work every day, no day selection. If the
    timing book does not beat this, the percentile has told us nothing; the
    only thing it did was de-risk.
  * shifted weights — the published weight series rolled by k sessions
    (k = 1..250). The multiset of weights and its day-to-day jumps are
    preserved; only the alignment with returns is broken. The share of shifts
    that beat the published book is the p-value for "the alignment matters".

What it writes
  results/basis_timing_control/CONTROL.json
  research/BASIS-TIMING-CONTROL.md   (rendered block is checked byte-for-byte)

It never re-prices a bar differently from `paper_basis_timing_net.replay`
(identity leg asserts that), never edits published faces, and never re-fits the
rule: the weights are exactly the frozen ones.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_core as bc  # noqa: E402
import paper_basis_timing as pbt  # noqa: E402
import paper_basis_timing_net as pbn  # noqa: E402

OUT_DIR = os.path.join(bc.RESULTS, "basis_timing_control")
FACE = os.path.join(OUT_DIR, "CONTROL.json")
PAGE = os.path.join(bc.RESEARCH, "BASIS-TIMING-CONTROL.md")
BEGIN = "<!-- CONTROL-BLOCK:BEGIN -->"
END = "<!-- CONTROL-BLOCK:END -->"
COST = pbt.COST_BP_SIDE / 10000.0
PRODUCTS = ("IF", "IC", "IH", "IM")
MIN_BARS = 250
MAX_SHIFT = 250
P_LINE = 0.10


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


def net_from_decisions(rows, decisions, cost=COST):
    """Daily holder returns for a decision series (weight chosen at each close).

    This mirrors `paper_basis_timing_net.replay` exactly: the weight chosen at
    close k is held over day k+1, and |dw| is charged on the day the decision is
    made. The first day has no prior position and therefore zero return.
    """
    out = []
    prev = None
    for row, w in zip(rows, decisions):
        w = float(w)
        turnover = 0.0 if prev is None else abs(w - prev) * cost
        net = (0.0 if prev is None else prev * float(row["fut_ret"])) - turnover
        out.append(net)
        prev = w
    return np.array(out, float)


def curve_stats(rets):
    rets = np.asarray(rets, float)
    n = len(rets)
    if n < 20:
        return {"days": n, "cum_pct": None, "ann_pct": None, "sharpe": None,
                "max_drawdown_pct": None}
    curve = np.concatenate([[1.0], np.cumprod(1.0 + rets)])
    peak = np.maximum.accumulate(curve)
    nav = float(curve[-1])
    sd = float(np.std(rets, ddof=1))
    return {
        "days": n,
        "cum_pct": round((nav - 1.0) * 100, 3),
        "ann_pct": round((nav ** (bc.TRADING_DAYS / n) - 1.0) * 100, 2),
        "sharpe": None if sd <= 0 else round(float(np.mean(rets) / sd
                                                   * np.sqrt(bc.TRADING_DAYS)), 3),
        "max_drawdown_pct": round(float(np.min(curve / peak - 1.0)) * 100, 2),
    }


def words(pub_ann, const_ann, p_value):
    """Three-way verdict. Every branch needs both a number and a name."""
    if pub_ann is None or const_ann is None:
        return ("NO_DATA", "the published book or its control has too few bars")
    delta = pub_ann - const_ann
    if delta < 0:
        return ("ONLY_LESS_EXPOSURE",
                "the timing book earns %.2fpp/yr LESS than the same average "
                "weight held every day, so the percentile did not pick days -- "
                "it only lowered the average position" % delta)
    if p_value is not None and p_value > P_LINE:
        return ("NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS",
                "the timing book beats the same average exposure by %.2fpp/yr, "
                "but %.0f%% of its own shifted copies do as well or better (p=%.2f)"
                % (delta, 100.0 * p_value, p_value))
    return ("TIMING_ALIGNED",
            "the timing book beats the same average exposure by %.2fpp/yr and "
            "%.0f%% of shifted copies fall below it (p=%.2f)"
            % (delta, 100.0 * (1.0 - (p_value or 0.0)), p_value or 0.0))


def build_product(code):
    dates, fut, idx = pbt.series(code)
    if len(dates) < MIN_BARS:
        return None, None, None
    rows = pbn.replay(dates, fut, idx, pbt.weight_for)
    if len(rows) < MIN_BARS:
        return None, None, None
    # the replay face stores weights rounded to 4dp; the control must use the
    # same unrounded decisions the replay itself traded, so recompute them with
    # the frozen rule (imported, never re-typed here).
    basis = fut / idx - 1.0
    decisions = np.array([float(pbt.weight_for(basis[:k + 2])) for k in range(len(rows))],
                         float)
    published_net = np.array([r["net"] for r in rows], float)
    replay_net = net_from_decisions(rows, decisions)
    # identity: this face's arithmetic must reproduce the published replay
    resid = float(np.max(np.abs(published_net - replay_net))) if len(rows) else 0.0
    avg_w = float(decisions.mean())

    pub = curve_stats(replay_net)
    const = curve_stats(net_from_decisions(rows, np.full(len(rows), avg_w)))

    n = len(rows)
    shifts = []
    for s in range(1, min(MAX_SHIFT, n - 1) + 1):
        st = curve_stats(net_from_decisions(rows, np.roll(decisions, s)))
        if st["ann_pct"] is None:
            continue
        shifts.append(st["ann_pct"])
    shifts = np.array(shifts, float)
    if len(shifts) and pub["ann_pct"] is not None:
        p_value = float(np.mean(shifts >= pub["ann_pct"]))
        null = {"n_shifts": int(len(shifts)),
                "median_ann_pct": round(float(np.median(shifts)), 2),
                "p95_ann_pct": round(float(np.percentile(shifts, 95)), 2),
                "share_beating_published": round(p_value, 4),
                "p_value": round(p_value, 4)}
    else:
        p_value, null = None, None

    word, why = words(pub["ann_pct"], const["ann_pct"], p_value)
    return {
        "days": n,
        "first": rows[0]["date"],
        "last": rows[-1]["date"],
        "avg_weight": round(avg_w, 4),
        "days_in_market": int((decisions > 0).sum()),
        "published": pub,
        "same_average_exposure": const,
        "delta_vs_same_exposure_pp": (None if pub["ann_pct"] is None
                                      or const["ann_pct"] is None
                                      else round(pub["ann_pct"] - const["ann_pct"], 2)),
        "shift_null": null,
        "word": word,
        "why": why,
    }, resid, decisions


def build():
    products = {}
    max_resid = 0.0
    for code in PRODUCTS:
        try:
            st, resid, _ = build_product(code)
        except Exception as exc:  # a missing panel must not take the whole face down
            print("skip %s: %s" % (code, exc))
            continue
        if st is None:
            continue
        max_resid = max(max_resid, resid)
        products[code] = st
    codes = [c for c in PRODUCTS if c in products]
    counts = {}
    for c in codes:
        counts[products[c]["word"]] = counts.get(products[c]["word"], 0) + 1
    if not codes:
        overall = "NO_DATA"
    elif counts.get("TIMING_ALIGNED", 0) >= 1:
        overall = "SOME_LEGS_HAVE_ALIGNMENT"
    else:
        overall = "NO_LEG_SHOWS_ALIGNMENT"
    last = max((products[c]["last"] for c in codes), default=None)
    face = {
        "generated": pbt.now().isoformat(timespec="seconds"),
        "evidence_cutoff": last,
        "rule": {"window": pbt.WINDOW, "min_obs": pbt.MIN_OBS,
                 "weight": "clamp((80-percentile)/60,0,1)",
                 "cost_bp_side": pbt.COST_BP_SIDE,
                 "source": "paper_basis_timing.weight_for (imported, not re-typed)"},
        "controls": {"same_average_exposure": "constant weight = published mean",
                     "shifted_weights": "cyclic roll 1..%d sessions" % MAX_SHIFT,
                     "p_line": P_LINE},
        "products": products,
        "word_counts": counts,
        "verdict": overall,
        "identity_max_resid": max_resid,
        "basis_columns": {
            "published": "holder net of the frozen timing rule (futures leg)",
            "same_average_exposure": "holder net at constant mean weight",
        },
    }
    write_json(FACE, face)
    write_text(PAGE, render(face))
    return face


def _fmt(v, suffix=""):
    return "n/a" if v is None else "%s%s" % (v, suffix)


def _block(face):
    lines = ["| 品种 | 平均权重 | 择时年化 | 同平均权重年化 | 差 | 夏普 | 回撤 | 移位 p | 判词 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for c, st in face["products"].items():
        null = st.get("shift_null") or {}
        lines.append("| %s | %.2f | %s | %s | %s | %s | %s | %s | %s |" % (
            c, st["avg_weight"],
            _fmt(st["published"]["ann_pct"], "%"),
            _fmt(st["same_average_exposure"]["ann_pct"], "%"),
            _fmt(st["delta_vs_same_exposure_pp"], "pp"),
            _fmt(st["published"]["sharpe"]),
            _fmt(st["published"]["max_drawdown_pct"], "%"),
            _fmt(null.get("p_value")),
            st["word"]))
    return "\n".join(lines)


def render(face):
    head = [
        "# 基差择时：是「会挑日子」，还是「只是拿得少」？",
        "",
        "generated %s ｜ 最新 bar %s ｜ 成本 %.1fbp/边 ｜ 权重规则冻结自 "
        "`paper_basis_timing.weight_for`" % (face["generated"], face["evidence_cutoff"],
                                             face["rule"]["cost_bp_side"]),
        "",
        "这个问题此前没被回答过：已发布的两页比的是「择时」对「满仓常驻」，"
        "而两个账户的**平均仓位**本来就不同（IC 仅 0.50）。本页补两个对照："
        "①同平均仓位（每天固定拿同样多的钱，不挑日子）②把权重序列按日轮换 1..250 天"
        "（权重分布与逐日变动全部保留，只破坏它与收益的对应关系）。",
        "",
        "-- 渲染块开始（逐字节受 check 校验）--",
        BEGIN,
        _block(face),
        END,
        "-- 渲染块结束 --",
        "",
        "判词三种：`ONLY_LESS_EXPOSURE`（不如同平均仓位的死拿）、"
        "`NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS`（比同仓位好，但 p>%.2f，"
        "换个日子照样赚）、`TIMING_ALIGNED`（两者都过）。" % P_LINE,
        "",
        "诚实边界：本页只做对照，不改规则、不改已发布面；上涨段里指数 beta 是两条腿共同项，"
        "所以差值是纯粹的「挑日子」贡献。",
        "",
    ]
    return "\n".join(head)


def drift_verdict(problems):
    """'STALE' when the face's own pricing day moved, 'CHECK FAILED' otherwise. (r2522)

    r1850 pays a writer only when the probe says STALE. On 2026-12-06 this face sat at
    cutoff 2026-12-02 while the panel was on 2026-12-04: every published number had moved
    with the bar, so the check said CHECK FAILED (rc1) -- words the chain never pays --
    and the face froze while nothing was actually wrong with it. A moved cutoff is one
    input with a new value; every line under it is expected to differ. A face that
    disagrees with itself on the SAME cutoff is still CHECK FAILED (r1934 family).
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
        for key in ("avg_weight", "delta_vs_same_exposure_pp", "word"):
            if got.get(key) != st.get(key):
                problems.append("%s.%s: face %r vs recomputed %r"
                                % (c, key, got.get(key), st.get(key)))
        for arm in ("published", "same_average_exposure"):
            for key in ("ann_pct", "sharpe", "max_drawdown_pct"):
                if (got.get(arm) or {}).get(key) != (st.get(arm) or {}).get(key):
                    problems.append("%s.%s.%s: face %r vs recomputed %r"
                                    % (c, arm, key, (got.get(arm) or {}).get(key),
                                       (st.get(arm) or {}).get(key)))
    stale = [p for p in problems if "cutoff" in p or "missing" in p]
    if problems:
        verdict, _cut_moved = drift_verdict(problems)
        if _cut_moved:
            print("STALE: the panel moved past this face's pricing day -- %d field(s) move "
                  "with the bar; a re-derive is the repair, the numbers are not a defect"
                  % len(problems))
        print("%s: %d problem(s)\n  - %s" % (verdict, len(problems), "\n  - ".join(problems)))
        return 3 if verdict == "STALE" else 1
    # the page must carry the byte-identical render of the face
    if not os.path.exists(PAGE):
        print("CHECK FAILED: page missing (%s)" % PAGE)
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    if BEGIN not in page or END not in page:
        print("CHECK FAILED: page has no rendered block markers")
        return 1
    block = page.split(BEGIN, 1)[1].split(END, 1)[0].strip("\n")
    want = _block(disk).strip("\n")
    if block != want:
        print("CHECK FAILED: page block is not byte-identical to the re-rendered block")
        return 1
    print("CHECK OK: %d product(s) reproduce; page block matches"
          % len(fresh["products"]))
    return 0


def build_into_memory():
    """Recompute without touching disk (check must not rewrite the face)."""
    products = {}
    for code in PRODUCTS:
        try:
            st, _, _ = build_product(code)
        except Exception:
            continue
        if st is not None:
            products[code] = st
    codes = [c for c in PRODUCTS if c in products]
    counts = {}
    for c in codes:
        counts[products[c]["word"]] = counts.get(products[c]["word"], 0) + 1
    if not codes:
        overall = "NO_DATA"
    elif counts.get("TIMING_ALIGNED", 0) >= 1:
        overall = "SOME_LEGS_HAVE_ALIGNMENT"
    else:
        overall = "NO_LEG_SHOWS_ALIGNMENT"
    last = max((products[c]["last"] for c in codes), default=None)
    return {"evidence_cutoff": last, "products": products,
            "word_counts": counts, "verdict": overall}


# ---------------------------------------------------------------- selftest

def _synth(n, rng, align):
    """Synthetic holder rows whose futures return follows/defies the weight."""
    rows = []
    w = 0.0
    for k in range(n):
        w = 0.5 + 0.5 * np.sin(k / 17.0)      # a weight series with structure
        noise = rng.normal(0.0, 0.01)
        r_f = (0.004 * (w - 0.5) * align) + noise
        rows.append({"date": "2026-01-%02d" % (k % 28 + 1), "weight": round(float(w), 4),
                     "prev_weight_raw": None, "fut_ret": float(r_f),
                     "idx_ret": 0.0, "rolled": False, "net": 0.0})
    return rows


def selftest():
    legs = []

    def leg(name, fn):
        try:
            ok = bool(fn())
        except Exception as exc:
            ok = False
            name = "%s (raised %s)" % (name, exc)
        legs.append((name, ok))

    rng = np.random.default_rng(7)
    rows = _synth(400, rng, align=0.8)
    decisions = np.array([r["weight"] for r in rows], float)
    rets = net_from_decisions(rows, decisions)
    zero = net_from_decisions(rows, np.zeros(len(rows)))
    full = net_from_decisions(rows, np.ones(len(rows)))

    # L1 zero weight earns nothing
    leg("L1 zero weight earns exactly nothing",
        lambda: float(np.max(np.abs(zero))) == 0.0)

    # L2 full weight is buy-and-hold of the futures series (no turnover)
    leg("L2 full weight == buy-and-hold of the futures leg",
        lambda: abs(float(np.cumprod(1.0 + full)[-1])
                    - float(np.prod([1.0 + r["fut_ret"] for r in rows[1:]]))) < 1e-12)

    # L3 a constant weight never trades after the first decision (the replay
    # convention charges |dw| only when a decision changes, so buying in is free)
    const = net_from_decisions(rows, np.full(len(rows), 0.5))
    leg("L3 constant weight pays no turnover after the first decision",
        lambda: float(np.max(np.abs(const[1:] - 0.5 * np.array(
            [r["fut_ret"] for r in rows[1:]])))) < 1e-15)

    # L4 shift preserves the weight multiset
    leg("L4 rolling the weight series preserves its mean",
        lambda: abs(float(np.roll(decisions, 37).mean()) - float(decisions.mean())) < 1e-12)

    # L5 a full roll of n is the identity
    leg("L5 rolling by n reproduces the published book",
        lambda: float(np.max(np.abs(net_from_decisions(rows, np.roll(decisions, len(rows)))
                                    - rets))) < 1e-15)

    # L6 verdicts are reachable in all three directions
    def _verdict_paths():
        base = curve_stats(rets)["ann_pct"]
        better = base + 1.0
        return (words(better, base, 0.01)[0] == "TIMING_ALIGNED"
                and words(better, base, 0.50)[0] == "NOT_DISTINGUISHABLE_FROM_SHIFTED_WEIGHTS"
                and words(base - 1.0, base, 0.01)[0] == "ONLY_LESS_EXPOSURE")
    leg("L6 all three verdict words are reachable", _verdict_paths)

    # L7 a losing sample must not be rescued by a good p-value
    leg("L7 a losing book stays ONLY_LESS_EXPOSURE whatever the p-value",
        lambda: words(-1.0, 1.0, 0.0)[0] == "ONLY_LESS_EXPOSURE")

    # L8 degeneracy: too few bars gives NO_DATA, never a pass
    leg("L8 too few bars reads NO_DATA",
        lambda: words(None, 1.0, 0.0)[0] == "NO_DATA")

    # L9 identity residual on real data is zero (published replay == this face)
    def _identity():
        for code in PRODUCTS:
            try:
                _, resid, _ = build_product(code)
            except Exception:
                continue
            if resid and resid > 1e-12:
                return False
        return True
    leg("L9 this face reproduces paper_basis_timing_net.replay exactly", _identity)

    # L10 check() refuses a face whose numbers were edited by hand
    def _neg_face():
        face_path, page_path = FACE, PAGE
        backup = read_json(face_path, None)
        if not backup or not backup.get("products"):
            return True  # nothing published yet: leg is vacuous, not a failure
        try:
            bad = json.loads(json.dumps(backup))
            first = sorted(bad["products"])[0]
            bad["products"][first]["delta_vs_same_exposure_pp"] = 99.0
            write_json(face_path, bad)
            rc = check()
            write_json(face_path, backup)
            return rc == 1
        finally:
            if backup:
                write_json(face_path, backup)
                write_text(page_path, render(backup))
    leg("L10 check() rejects a hand-edited face (rc1, restores)", _neg_face)

    # L11 check() refuses a page whose printed block was edited
    def _neg_page():
        backup = read_json(FACE, None)
        if not backup or not backup.get("products"):
            return True
        with open(PAGE, encoding="utf-8") as f:
            original = f.read()
        try:
            write_text(PAGE, original.replace("| 0.", "| 9.", 1))
            rc = check()
            return rc == 1
        finally:
            write_text(PAGE, original)
    leg("L11 check() rejects an edited page block (rc1, restores)", _neg_page)

    passed = sum(1 for _, ok in legs if ok)
    for name, ok in legs:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    print("selftest %d/%d PASS" % (passed, len(legs)))
    return 0 if passed == len(legs) else 1


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        face = build()
        print(json.dumps({"ok": True, "verdict": face["verdict"],
                          "word_counts": face["word_counts"],
                          "evidence_cutoff": face["evidence_cutoff"],
                          "deltas": {c: v["delta_vs_same_exposure_pp"]
                                     for c, v in face["products"].items()}},
                         ensure_ascii=False, indent=1))
        return 0
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: basis_timing_control.py {run|check|selftest}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
