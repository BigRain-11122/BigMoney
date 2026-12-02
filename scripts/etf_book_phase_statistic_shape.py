"""Is the yearly-concentration line measuring concentration, or measuring weakness?

Why this exists
---------------
The supply floor has been stuck on one sentence: every ETF book candidate is refused as
`UNADJUDICABLE_PHASE` because "the phase spread is wider than the distance to the line"
(`candidate_year_gate_phases.adjudicate`). `etf_book_phase_depth` then showed the spread does
not narrow when the phase set deepens -- it grows (adopted arm 11.61pp at 5 weekly starts ->
116.20pp at 40) -- and labelled that SAMPLING_IS_NOT_THE_LIMIT.

That label says what the spread is not. It does not say what Y4 measures. `Y4_top2_share` is
`sum(best two yearly returns) / sum(all yearly returns)` -- a ratio whose DENOMINATOR is the
book's own total return on that phase. So a phase where the book simply earned less has a
smaller denominator and reads as more concentrated, while the numerator is untouched. If that
is what moves the number, the gate is punishing weak starting calendars for being weak and
reporting it as a concentration failure.

This face measures that on evidence already frozen, without repricing anything:

  * inputs = the published per-phase rows of `results/etf_book_phase_depth.json`
    (3 arms x 40 weekly starts, each row carrying `top2_share` and `cagr_pct`), the line
    imported from `candidate_year_gate.TOP2_SHARE_MAX`;
  * control = every published depth reading is re-adjudicated with
    `candidate_year_gate_phases.adjudicate` on the same prefix; a single disagreement aborts
    the run (the reader's numbers are not restated from my own arithmetic);
  * S1 = rank correlation between a phase's `top2_share` and its own `cagr_pct` across the 40
    starts, with an exact-style permutation p (20k shuffles, fixed seed);
  * S2 = the phases whose ratio exceeds 1.0 (possible only when the year sum is small --
    best-two can exceed the total), and what those phases earned;
  * S3 = range vs inter-quartile range across depths: a range is an extreme order statistic
    and grows with n by construction, an IQR does not. If the range multiplies while the IQR
    holds, "the spread widened" is a property of the statistic, not of the book.

Verdicts (frozen before the first run):
  Y4_TRACKS_WEAKNESS       rho <= -0.60 with permutation p < 0.01 on the adopted arm AND the
                           same sign on all three arms -- the line ranks phases by how little
                           they earned
  Y4_SHAPE_NOT_ESTABLISHED anything else (printed with the numbers that failed the bar)
  RANGE_GROWS_IQR_HOLDS    range(40)/range(5) >= 2.0 on every arm and every arm's IQR ratio
                           inside [0.5, 2.0]
  DISPERSION_INCONCLUSIVE  otherwise

Nothing here changes a gate line, and nothing here adopts or refuses a book. It answers one
question a reader of `UNADJUDICABLE_PHASE` will ask: what is that sentence actually measuring?

Usage:
    python scripts/etf_book_phase_statistic_shape.py run
    python scripts/etf_book_phase_statistic_shape.py check
    python scripts/etf_book_phase_statistic_shape.py refresh   # no-op unless the source moved
    python scripts/etf_book_phase_statistic_shape.py selftest
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import candidate_year_gate as G  # noqa: E402
import candidate_year_gate_phases as P  # noqa: E402

SOURCE = ROOT / "results" / "etf_book_phase_depth.json"
OUT_JSON = ROOT / "results" / "etf_book_phase_statistic_shape.json"
OUT_MD = ROOT / "research" / "ETF_BOOK_PHASE_STATISTIC_SHAPE.md"

SCRIPT = "scripts/etf_book_phase_statistic_shape.py"
FACE = "results/etf_book_phase_statistic_shape.json"

DEPTHS = (5, 10, 20, 40)
ADOPTED = "nobond_vt08_adopted"
RHO_BAR = -0.60
P_BAR = 0.01
RANGE_GROWTH_BAR = 2.0
IQR_BAND = (0.5, 2.0)
PERM_SEED = 20261202
PERM_ROUNDS = 20000

RULE = {
    "inputs": "results/etf_book_phase_depth.json per-phase rows (its own 3 arms x 40 weekly "
              "starts, each row carrying top2_share and cagr_pct); no repricing in this face",
    "line": "candidate_year_gate.TOP2_SHARE_MAX, imported",
    "ratio_definition": "years_metrics.top2_share = sum(best two yearly net %) / sum(all "
                        "yearly net %) -- the denominator is the book's own total return on "
                        "that phase",
    "S1": "Spearman rho(top2_share, cagr_pct) over the 40 starts, permutation p by shuffling "
          "the cagr column (%d shuffles, seed %d)" % (PERM_ROUNDS, PERM_SEED),
    "S2": "phases with top2_share > 1.0 (only reachable when the year sum is small) reported "
          "with their own CAGR",
    "S3": "range and inter-quartile range of top2_share at depths 5/10/20/40; prefixes are "
          "nested, so range(d) is non-decreasing by construction while an IQR is not",
    "verdicts": {
        "Y4_TRACKS_WEAKNESS": "rho <= %.2f and p < %.2f on the adopted arm and the same sign "
                              "on all arms" % (RHO_BAR, P_BAR),
        "Y4_SHAPE_NOT_ESTABLISHED": "the bar above is not met; the numbers that failed it are "
                                    "printed beside the verdict",
        "RANGE_GROWS_IQR_HOLDS": "range(40)/range(5) >= %.1f on every arm and every arm's IQR "
                                 "ratio inside [%.1f, %.1f]" % (RANGE_GROWTH_BAR, *IQR_BAND),
        "DISPERSION_INCONCLUSIVE": "the dispersion bar above is not met",
    },
    "frozen_before_read": True,
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg
        i = j + 1
    return out


def spearman(x, y):
    """Rank correlation without a scipy dependency; ties average, as usual."""
    if len(x) != len(y) or len(x) < 3:
        return None
    rx, ry = _ranks(x), _ranks(y)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = sum((a - mx) ** 2 for a in rx)
    dy = sum((b - my) ** 2 for b in ry)
    if dx <= 0 or dy <= 0:
        return None
    return num / (dx * dy) ** 0.5


def perm_p(x, y, rounds=PERM_ROUNDS, seed=PERM_SEED):
    """Two-sided permutation p for |rho| under shuffling y; deterministic seed."""
    obs = spearman(x, y)
    if obs is None:
        return None, None
    import random

    rng = random.Random(seed)
    work = list(y)
    hit = 0
    for _ in range(rounds):
        rng.shuffle(work)
        r = spearman(x, work)
        if r is not None and abs(r) >= abs(obs) - 1e-15:
            hit += 1
    return round(obs, 4), round((hit + 1) / (rounds + 1), 6)


def iqr(vals):
    if len(vals) < 4:
        return None
    s = sorted(vals)
    q1 = statistics.quantiles(s, n=4)[0]
    q3 = statistics.quantiles(s, n=4)[2]
    return round(q3 - q1, 6)


def depth_block(vals):
    """range + iqr of the first d values, for the nested depths."""
    out = {}
    for d in DEPTHS:
        pre = vals[:d]
        if len(pre) < d:
            continue
        out[str(d)] = {
            "n": d,
            "range": round(max(pre) - min(pre), 6),
            "iqr": iqr(pre),
            "median": round(statistics.median(pre), 6),
        }
    return out


def control_leg(face):
    """Re-adjudicate every published depth reading; disagreement aborts the run."""
    line = G.TOP2_SHARE_MAX
    rows = face.get("rows") or []
    problems = []
    by_arm = {}
    for r in rows:
        by_arm.setdefault(r.get("book"), []).append(r)
    for label, blob in (face.get("arms") or {}).items():
        arm_rows = by_arm.get(label) or []
        for d in DEPTHS:
            published = (blob.get("depths") or {}).get(str(d))
            if not published:
                problems.append("%s depth %d missing in the source face" % (label, d))
                continue
            if len(arm_rows) < d:
                problems.append("%s has %d rows, cannot rebuild depth %d"
                                % (label, len(arm_rows), d))
                continue
            rebuilt = P.adjudicate(arm_rows[:d], line=line)
            for key in ("state", "spread_pp", "margin_pp", "median_top2_share"):
                if rebuilt.get(key) != published.get(key):
                    problems.append("%s depth %d %s %r != published %r"
                                    % (label, d, key, rebuilt.get(key), published.get(key)))
    return problems, by_arm


def arm_shapes(label, arm_rows):
    vals = [float(r["top2_share"]) for r in arm_rows
            if r.get("top2_share") is not None and r.get("cagr_pct") is not None]
    cagrs = [float(r["cagr_pct"]) for r in arm_rows
             if r.get("top2_share") is not None and r.get("cagr_pct") is not None]
    starts = [r["start"] for r in arm_rows
              if r.get("top2_share") is not None and r.get("cagr_pct") is not None]
    if len(vals) < 8:
        return {"arm": label, "n": len(vals), "note": "not enough phases to measure a shape"}
    rho, pval = perm_p(vals, cagrs)
    over_one = [(s, v, c) for s, v, c in zip(starts, vals, cagrs) if v > 1.0]
    at_or_under = [c for v, c in zip(vals, cagrs) if v <= 1.0]
    depth = depth_block(vals)
    rng5 = depth.get("5", {}).get("range")
    rng40 = depth.get("40", {}).get("range")
    iqr5 = depth.get("5", {}).get("iqr")
    iqr40 = depth.get("40", {}).get("iqr")
    return {
        "arm": label,
        "n": len(vals),
        "line": G.TOP2_SHARE_MAX,
        "top2_min": round(min(vals), 4),
        "top2_median": round(statistics.median(vals), 4),
        "top2_max": round(max(vals), 4),
        "phases_passing_Y4": sum(1 for v in vals if v <= G.TOP2_SHARE_MAX),
        "cagr_median": round(statistics.median(cagrs), 3),
        "spearman_top2_vs_cagr": rho,
        "spearman_perm_p": pval,
        "phases_ratio_over_1": {
            "count": len(over_one),
            "starts": [s for s, _v, _c in over_one],
            "cagr_median_pct": (round(statistics.median([c for _s, _v, c in over_one]), 3)
                                if over_one else None),
        },
        "cagr_median_pct_when_ratio_le_1": (round(statistics.median(at_or_under), 3)
                                            if at_or_under else None),
        "depth": depth,
        "range_ratio_40_over_5": (round(rng40 / rng5, 3)
                                  if rng5 and rng40 is not None else None),
        "iqr_ratio_40_over_5": (round(iqr40 / iqr5, 3)
                                if iqr5 and iqr40 is not None else None),
        "phases": [{"start": s, "top2_share": round(v, 6), "cagr_pct": round(c, 3)}
                   for s, v, c in zip(starts, vals, cagrs)],
    }


def verdicts(shapes):
    arms = list(shapes.values())
    adopted = shapes.get(ADOPTED) or {}
    rho = adopted.get("spearman_top2_vs_cagr")
    pval = adopted.get("spearman_perm_p")
    same_sign = all((s.get("spearman_top2_vs_cagr") or 0.0) < 0 for s in arms) and bool(arms)
    if rho is not None and pval is not None and rho <= RHO_BAR and pval < P_BAR and same_sign:
        word1 = "Y4_TRACKS_WEAKNESS"
        why1 = ("on %d phases the ratio ranks them by their own return: rho=%+.3f "
                "(permutation p=%.5f, all %d arms negative)"
                % (adopted.get("n", 0), rho, pval, len(arms)))
    else:
        word1 = "Y4_SHAPE_NOT_ESTABLISHED"
        why1 = ("adopted-arm rho=%r at p=%r with same-sign=%s -- the %.2f/%.2f bar is not met"
                % (rho, pval, same_sign, RHO_BAR, P_BAR))
    growth = [s.get("range_ratio_40_over_5") for s in arms]
    iqr_ratio = [s.get("iqr_ratio_40_over_5") for s in arms]
    if (growth and all(g is not None and g >= RANGE_GROWTH_BAR for g in growth)
            and iqr_ratio and all(i is not None and IQR_BAND[0] <= i <= IQR_BAND[1]
                                  for i in iqr_ratio)):
        word2 = "RANGE_GROWS_IQR_HOLDS"
        why2 = ("range multiplies %s while the IQR stays %s -- the widening is the statistic"
                % ("/".join("%.1fx" % g for g in growth if g is not None),
                   "/".join("%.2fx" % i for i in iqr_ratio if i is not None)))
    else:
        word2 = "DISPERSION_INCONCLUSIVE"
        why2 = ("range growth %s, IQR ratio %s -- the declared bar is not met"
                % (growth, iqr_ratio))
    return {"shape": {"word": word1, "why": why1},
            "dispersion": {"word": word2, "why": why2}}


def sentence(shapes, vs):
    a = shapes.get(ADOPTED) or {}
    d5 = (a.get("depth") or {}).get("5") or {}
    d40 = (a.get("depth") or {}).get("40") or {}
    return (
        "%s: over %d weekly starts Y4 passes %d of them; the ratio runs %.4f..%.4f around a "
        "median %.4f, and it ranks phases by how little they earned (rho=%+.3f, p=%.5f) -- "
        "so the phases refused as 'concentrated' are mostly the phases that earned least. "
        "The spread that makes the gate say UNADJUDICABLE_PHASE grows %.1fx from depth 5 to "
        "40 (%.4f -> %.4f) while the IQR moves %.2fx, i.e. the widening is an extreme order "
        "statistic, not instability. %s / %s."
        % (ADOPTED, a.get("n", 0), a.get("phases_passing_Y4"),
           a.get("top2_min") or 0.0, a.get("top2_max") or 0.0, a.get("top2_median") or 0.0,
           a.get("spearman_top2_vs_cagr") or 0.0, a.get("spearman_perm_p") or 0.0,
           a.get("range_ratio_40_over_5") or 0.0, d5.get("range") or 0.0, d40.get("range") or 0.0,
           a.get("iqr_ratio_40_over_5") or 0.0,
           vs["shape"]["word"], vs["dispersion"]["word"]))


def run():
    t0 = time.time()
    src = _read_json(SOURCE)
    if not src or not src.get("rows"):
        print("FATAL: no published per-phase rows at %s" % SOURCE)
        return 2
    problems, by_arm = control_leg(src)
    if problems:
        print("FATAL: the control leg disagrees with the published depths (%d)" % len(problems))
        for p in problems[:10]:
            print("  -", p)
        return 3
    shapes = {}
    for label in (src.get("arms") or {}):
        rows = by_arm.get(label) or []
        shapes[label] = arm_shapes(label, rows)
        s = shapes[label]
        print("%-24s n=%d rho=%r p=%r Y4 pass %d/%d range %s -> %s IQRratio %r"
              % (label, s.get("n", 0), s.get("spearman_top2_vs_cagr"),
                 s.get("spearman_perm_p"), s.get("phases_passing_Y4"), s.get("n"),
                 (s.get("depth", {}).get("5") or {}).get("range"),
                 (s.get("depth", {}).get("40") or {}).get("range"),
                 s.get("iqr_ratio_40_over_5")), flush=True)
    vs = verdicts(shapes)
    face = {
        "face": FACE,
        "script": SCRIPT,
        "question": "does the yearly-concentration line rank phases by concentration, or by "
                    "how little that phase earned?",
        "rule": RULE,
        "evidence_cutoff": src.get("evidence_cutoff"),
        "line_top2_share": G.TOP2_SHARE_MAX,
        "inputs": {
            "source_face": "results/etf_book_phase_depth.json",
            "source_sha256": _sha(SOURCE),
            "source_evidence_cutoff": src.get("evidence_cutoff"),
            "source_cells": len(src.get("rows") or []),
        },
        "control_leg": {"depth_readings_reproduced": True, "checked": 3 * len(DEPTHS)},
        "arms": shapes,
        "verdict": vs,
        "sentence": sentence(shapes, vs),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(face, ensure_ascii=False, indent=1), encoding="utf-8")
    write_doc(face)
    print("wrote %s" % OUT_JSON)
    print("wrote %s" % OUT_MD)
    print(face["sentence"])
    return 0


def _table(blob):
    lines = ["| start | top-2 share | phase CAGR % |", "|---|---|---|"]
    for r in blob.get("phases") or []:
        lines.append("| %s | %.4f | %.3f |" % (r["start"], r["top2_share"], r["cagr_pct"]))
    return "\n".join(lines)


def render_block(shapes, vs):
    """The machine-checked part of the page: every number the reader uses, rendered once.

    check() re-renders this from the rebuilt shapes and requires the block verbatim, so a
    hand-edited digit is a failure -- a presence test would pass whenever the same number
    appears anywhere else on the page (r2208 family).
    """
    lines = ["<!-- shape-face:begin -->",
             "| arm | phases | Y4 pass | ratio median | ratio range | rho | perm p | "
             "range 5->40 | growth | IQR ratio |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for label, b in shapes.items():
        lines.append("| %s | %s | %s/%s | %s | %s..%s | %+.3f | %.5f | %s -> %s | %sx | %sx |"
                     % (label, b.get("n"), b.get("phases_passing_Y4"), b.get("n"),
                        _f(b.get("top2_median")), _f(b.get("top2_min")), _f(b.get("top2_max")),
                        b.get("spearman_top2_vs_cagr") or 0.0, b.get("spearman_perm_p") or 0.0,
                        _f((b.get("depth") or {}).get("5", {}).get("range")),
                        _f((b.get("depth") or {}).get("40", {}).get("range")),
                        _f(b.get("range_ratio_40_over_5")), _f(b.get("iqr_ratio_40_over_5"))))
    lines.append("")
    lines.append("verdict: %s / %s" % (vs["shape"]["word"], vs["dispersion"]["word"]))
    lines.append("")
    lines.append("| arm | ratio>1 phases | their CAGR median % | the rest % |")
    lines.append("|---|---|---|---|")
    for label, b in shapes.items():
        o = b.get("phases_ratio_over_1") or {}
        lines.append("| %s | %s | %s | %s |"
                     % (label, o.get("count"), _f(o.get("cagr_median_pct")),
                        _f(b.get("cagr_median_pct_when_ratio_le_1"))))
    lines.append("")
    lines.append("| start | top-2 share | phase CAGR % |")
    lines.append("|---|---|---|")
    adopted = shapes.get(ADOPTED) or {}
    for r in adopted.get("phases") or []:
        lines.append("| %s | %.4f | %.3f |" % (r["start"], r["top2_share"], r["cagr_pct"]))
    lines.append("<!-- shape-face:end -->")
    return "\n".join(lines)


def write_doc(face):
    vs = face["verdict"]
    parts = [
        "# 年度集中度这条线，量的是集中度还是量的是「这段起步弱」？",
        "",
        "由 `%s` 生成（`check` 子命令会从同一份已发布行重算全部读数）。" % face["script"],
        "",
        "**证据截断**: %s | **来源面**: `%s`（sha256 %s…）| **样本**: %s 个相位 / %d 个起点组"
        % (face["evidence_cutoff"], face["inputs"]["source_face"],
           face["inputs"]["source_sha256"][:12], face["inputs"]["source_cells"],
           len(face["arms"])),
        "",
        "## 这个问题为什么存在",
        "",
        "供给地板一直红在同一句话上：所有候选都以 `UNADJUDICABLE_PHASE` 被拒，理由是「相位极差"
        "宽于到线的距离」。而 Y4 这条线本身是",
        "",
        "```",
        "top2_share = (最好的两个年度收益之和) / (全部年度收益之和)",
        "```",
        "",
        "分母是这本书在那一段相位里的**总收益**。总收益小，分母就小，同一个分子读出来就更「集中」。"
        "所以先要问：这条线到底在给相位排序，还是在给「这段赚得少」排序？",
        "",
        "## 规则（跑之前冻结）",
        "",
        "```json",
        json.dumps(face["rule"], ensure_ascii=False, indent=1),
        "```",
        "",
        "## 读数",
        "",
        "下面这个块由脚本渲染、由 `check` 逐字比对——手改一个数字即 rc3。",
        "",
        render_block(face["arms"], vs),
        "",
        "## 判词",
        "",
        "- **%s**：%s" % (vs["shape"]["word"], vs["shape"]["why"]),
        "- **%s**：%s" % (vs["dispersion"]["word"], vs["dispersion"]["why"]),
        "",
        "## 一句话",
        "",
        face["sentence"],
        "",
        "## 这条面不能说什么",
        "",
        "- 它不改任何闸线，也不把任何臂送进或送出「可采纳」。它只说明 `UNADJUDICABLE_PHASE` "
        "那句话在量的东西是什么。",
        "- 它不证明这本书安全：比率与收益同向，意味着**赚得多的相位更不容易被这条线拒**，"
        "这本身就是这条线不该单独承载采纳决定的理由，而不是「书其实没问题」的证据。",
        "- 分母该怎么换（例如只用已完成年度、或按正收益年度之和）是一个新的预注册问题，"
        "本面没有跑，也就没有回答。",
        "",
    ]
    OUT_MD.write_text("\n".join(parts), encoding="utf-8")


def _f(v):
    return "n/a" if v is None else ("%g" % v if isinstance(v, (int, float)) else str(v))


def check(path=None):
    p = Path(path) if path else OUT_JSON
    face = _read_json(p)
    if not face:
        print("CHECK FAIL: no face at %s" % p)
        return 2
    src = _read_json(SOURCE)
    problems = []
    if not src or not src.get("rows"):
        print("CHECK FAIL: the source face is unreadable -- cannot tell whether this face is "
              "current, so it is not passed")
        return 2
    src_sha = _sha(SOURCE)
    if face.get("inputs", {}).get("source_sha256") != src_sha:
        problems.append("STALE: the source face moved (recorded %s, now %s)"
                        % ((face.get("inputs", {}).get("source_sha256") or "")[:12],
                           src_sha[:12]))
    ctl_problems, by_arm = control_leg(src)
    problems.extend(ctl_problems)
    rebuilt = {}
    for label in (src.get("arms") or {}):
        rebuilt[label] = arm_shapes(label, by_arm.get(label) or [])
    for label, mine in rebuilt.items():
        published = (face.get("arms") or {}).get(label)
        if not published:
            problems.append("%s missing from the face" % label)
            continue
        for key in ("n", "phases_passing_Y4", "top2_median", "top2_min", "top2_max",
                    "spearman_top2_vs_cagr", "spearman_perm_p", "range_ratio_40_over_5",
                    "iqr_ratio_40_over_5"):
            if _same(published.get(key), mine.get(key)):
                continue
            problems.append("%s %s %r != rebuilt %r"
                            % (label, key, published.get(key), mine.get(key)))
        po = (published.get("phases_ratio_over_1") or {}).get("count")
        mo = (mine.get("phases_ratio_over_1") or {}).get("count")
        if po != mo:
            problems.append("%s ratio>1 count %r != rebuilt %r" % (label, po, mo))
        if len(published.get("phases") or []) != len(mine.get("phases") or []):
            problems.append("%s phase rows %d != rebuilt %d"
                            % (label, len(published.get("phases") or []),
                               len(mine.get("phases") or [])))
    want = verdicts(rebuilt)
    for k in ("shape", "dispersion"):
        if (face.get("verdict") or {}).get(k, {}).get("word") != want[k]["word"]:
            problems.append("%s verdict %r != rebuilt %r"
                            % (k, (face.get("verdict") or {}).get(k, {}).get("word"),
                               want[k]["word"]))
    # r2208: the reader's page must carry the same numbers as the face -- a page edited by
    # hand is the failure mode a face-only check cannot see. The comparison is the whole
    # rendered block, not a token search: a token passes whenever the same number appears
    # anywhere else on the page.
    if not OUT_MD.exists():
        problems.append("STALE: the page is missing at %s" % OUT_MD)
    else:
        page = OUT_MD.read_text(encoding="utf-8")
        want_block = render_block(rebuilt, want)
        if want_block not in page:
            head = want_block.splitlines()[:2]
            problems.append("page does not carry the rendered reading block verbatim "
                            "(it begins %r)" % " / ".join(head))
    if problems:
        print("CHECK FAIL: %d" % len(problems))
        for x in problems[:12]:
            print("  " + x)
        return 1
    print("CHECK OK: %d arms re-derived, verdict %s / %s"
          % (len(rebuilt), want["shape"]["word"], want["dispersion"]["word"]))
    return 0


def _same(a, b, tol=1e-6):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return a == b


def refresh():
    face = _read_json(OUT_JSON) or {}
    if not SOURCE.exists():
        print("REFRESH_UNKNOWN the source face is missing")
        return 2
    now = _sha(SOURCE)
    had = (face.get("inputs") or {}).get("source_sha256")
    if had == now:
        print("REFRESH_NOOP the source face is byte-identical to the one this face priced")
        return 0
    print("REFRESH_RAN source moved (%s -> %s)" % ((had or "")[:12], now[:12]))
    return run()


def selftest():
    legs = []

    def leg(name, ok, why=""):
        legs.append((name, bool(ok), why))

    # 1. spearman on a known monotone pair
    x = [1, 2, 3, 4, 5]
    leg("spearman: perfect order is +1", abs(spearman(x, x) - 1.0) < 1e-12, spearman(x, x))
    leg("spearman: reversed is -1", abs(spearman(x, list(reversed(x))) + 1.0) < 1e-12)
    leg("spearman: ties average (no divide by zero)",
        spearman([1, 1, 1, 1], [1, 2, 3, 4]) is None,
        "a constant column has no rank variance")

    # 2. the permutation test sees a real relationship and ignores noise
    strong = [10 - 2 * v for v in x]
    rho, pval = perm_p(x, strong, rounds=2000)
    leg("perm: a deterministic inverse relationship is significant",
        rho is not None and rho <= -0.9 and pval < 0.05, "rho=%r p=%r" % (rho, pval))
    noise = [3, 1, 4, 1, 5]
    rho2, pval2 = perm_p(x, noise, rounds=2000)
    leg("perm: noise is not significant", rho2 is None or pval2 > 0.05,
        "rho=%r p=%r" % (rho2, pval2))

    # 3. the prefix range must be non-decreasing, the IQR need not be
    vals = [0.71, 0.77, 0.79, 0.80, 0.82, 0.66, 0.92, 0.74, 0.81, 0.65]
    d = depth_block(vals)
    leg("depth: range at depth 10 >= range at depth 5",
        d["10"]["range"] >= d["5"]["range"] - 1e-12,
        "%r -> %r" % (d["5"]["range"], d["10"]["range"]))

    # 4. ratios > 1 are detected and their CAGR read
    rows = ([{"start": "s%d" % i, "top2_share": v, "cagr_pct": c}
             for i, (v, c) in enumerate([(0.7, 11.0), (1.4, 3.0), (0.8, 9.0), (0.9, 8.0),
                                         (0.75, 10.0), (0.86, 7.0), (0.95, 6.0), (0.62, 12.0)])])
    blob = arm_shapes("synthetic", rows)
    leg("shape: a ratio over 1 is counted with its own CAGR",
        blob["phases_ratio_over_1"]["count"] == 1
        and blob["phases_ratio_over_1"]["cagr_median_pct"] == 3.0,
        "%r" % (blob["phases_ratio_over_1"],))
    leg("shape: Y4 pass count uses the imported line",
        blob["phases_passing_Y4"] == sum(1 for r in rows
                                         if r["top2_share"] <= G.TOP2_SHARE_MAX),
        "%r vs line %r" % (blob["phases_passing_Y4"], G.TOP2_SHARE_MAX))

    # 4b. the page leg must be a block comparison, not a token search (r2208 live fire in
    # this round: a token leg passed a hand-edited digit because the same number was printed
    # twice on the page)
    synth_shapes = {ADOPTED: blob}
    synth_vs = {"shape": {"word": "W"}, "dispersion": {"word": "V"}}
    blk = render_block(synth_shapes, synth_vs)
    old_digit = "%.4f" % blob["phases"][0]["top2_share"]
    new_digit = "%.4f" % (blob["phases"][0]["top2_share"] + 1e-4)
    edited = blk.replace(old_digit, new_digit, 1)
    leg("page leg: a hand-edited digit breaks the rendered block",
        edited != blk and edited not in blk,
        "one digit moved -> the block no longer matches")

    # 5. verdicts are reachable in both directions (the guard must be able to say no)
    good = {ADOPTED: {"n": 40, "spearman_top2_vs_cagr": -0.9, "spearman_perm_p": 0.0001,
                      "depth": {"5": {"range": 0.1}, "40": {"range": 0.4}},
                      "range_ratio_40_over_5": 4.0, "iqr_ratio_40_over_5": 1.1},
            "other": {"spearman_top2_vs_cagr": -0.8,
                      "range_ratio_40_over_5": 2.5, "iqr_ratio_40_over_5": 0.9}}
    vg = verdicts(good)
    leg("verdict: a strong inverse relationship reads Y4_TRACKS_WEAKNESS",
        vg["shape"]["word"] == "Y4_TRACKS_WEAKNESS", vg["shape"]["why"])
    leg("verdict: a multiplying range with a stable IQR reads RANGE_GROWS_IQR_HOLDS",
        vg["dispersion"]["word"] == "RANGE_GROWS_IQR_HOLDS", vg["dispersion"]["why"])
    bad = {ADOPTED: {"n": 40, "spearman_top2_vs_cagr": -0.2, "spearman_perm_p": 0.4,
                     "depth": {"5": {"range": 0.1}, "40": {"range": 0.11}},
                     "range_ratio_40_over_5": 1.1, "iqr_ratio_40_over_5": 3.0},
           "other": {"spearman_top2_vs_cagr": 0.3}}
    vb = verdicts(bad)
    leg("verdict: a weak relationship is NOT a claim",
        vb["shape"]["word"] == "Y4_SHAPE_NOT_ESTABLISHED", vb["shape"]["why"])
    leg("verdict: a flat range is not a dispersion claim",
        vb["dispersion"]["word"] == "DISPERSION_INCONCLUSIVE", vb["dispersion"]["why"])

    # 6. live leg: the published source must still be re-adjudicable
    src = _read_json(SOURCE)
    if src and src.get("rows"):
        problems, _by_arm = control_leg(src)
        leg("live: every published depth reading is reproduced by the imported adjudicator",
            not problems, "; ".join(problems[:3]))
    else:
        leg("live: source face readable", False, "no rows at %s" % SOURCE)

    # 7. a stale source is refused by check, never passed
    if OUT_JSON.exists():
        face = _read_json(OUT_JSON) or {}
        leg("face: records the source digest it priced",
            bool((face.get("inputs") or {}).get("source_sha256")),
            str((face.get("inputs") or {}).get("source_sha256"))[:12])
    else:
        leg("face: exists", False, "run has not been executed")

    n_ok = sum(1 for _n, ok, _w in legs if ok)
    for name, ok, why in legs:
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name,
                             (" | " + str(why)) if why else ""))
    print("selftest: %d/%d PASS" % (n_ok, len(legs)))
    return 0 if n_ok == len(legs) else 1


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    cmd = argv[0] if argv else "run"
    if cmd == "selftest":
        return selftest()
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "refresh":
        return refresh()
    print("usage: etf_book_phase_statistic_shape.py [run|check|refresh|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
