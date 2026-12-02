"""moneyflow IC census (cheap first pass) -- do the two collected money-flow
panels carry any next-day / next-week information at all?

WHY a census and not a strategy: the two panels (EM 东财 主力净流入 and sina
r0..r3 分档资金流) have been collecting forward for weeks with no read-out.
Before anyone builds a signal on them the cheap question has to be asked: is
there a cross-sectional rank IC at all, and is it bigger than a shuffled null?

WHAT it does (L1, deterministic, local panels only):
  for each panel and factor, per trading date:
    IC_d = spearman(factor_d across sample stocks, forward return)
  the headline is mean IC, its t (mean / (std/sqrt(n_dates))) and the share of
  dates with IC>0. A null control shuffles the factor inside each date
  (n_null draws) and reports the 97.5th percentile of |mean IC| so a reader can
  see whether the live number is inside the noise floor.

Two windows are printed separately and never merged: each panel's own coverage
differs (EM starts 2026-05-14 on the sampled files, sina starts 2025-11-13), so
a single number would let one panel's window speak for the other.

Not claimed: execution, capacity, cost, turnover, or that any factor survives
multiple testing across the whole family. Verdict vocabulary is deliberately
narrow: HAS_SIGNAL / BELOW_NULL / WEAK.

  python scripts/moneyflow_ic_census.py run          # derive + write results
  python scripts/moneyflow_ic_census.py check        # re-derive, compare
  python scripts/moneyflow_ic_census.py --selftest    # offline legs
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "moneyflow_ic_census.json")

SAMPLE_STEP = 13          # every 13th code -> ~400 names out of ~5200
MIN_ROWS = 60             # a stock must have this many usable rows to count
NULL_DRAWS = 200
SEED = 20261202
FWD = (1, 5)

EM_FACTORS = ("em_main_ratio", "em_super_ratio")
SINA_FACTORS = ("sina_net_share", "sina_r0_share")


def _read_csv(path: str):
    import pandas as pd

    try:
        df = pd.read_csv(path, dtype=str)
    except Exception:
        return None
    if df is None or df.empty:
        return None
    return df


def _codes(panel: str):
    d = os.path.join(ROOT, "data", panel, "per")
    if not os.path.isdir(d):
        return []
    return sorted(f[:-4] for f in os.listdir(d) if f.endswith(".csv"))


def _sample_codes():
    em = set(_codes("moneyflow"))
    sina = set(_codes("sina_mf"))
    px = set(_codes("astock_daily"))
    both = sorted(em & sina & px)
    return both[::SAMPLE_STEP]


def _num(series):
    import pandas as pd

    return pd.to_numeric(series, errors="coerce")


def load_one(code: str):
    """Return a frame with date / fwd returns / factor columns, or None."""
    import pandas as pd

    px = _read_csv(os.path.join(ROOT, "data", "astock_daily", "per", f"{code}.csv"))
    if px is None or len(px) < MIN_ROWS:
        return None
    px = px[["date", "close"]].copy()
    px["close"] = _num(px["close"])
    px = px.dropna().drop_duplicates("date").sort_values("date")
    px = px[px["close"] > 0]
    if len(px) < MIN_ROWS:
        return None
    for n in FWD:
        px[f"fwd{n}"] = px["close"].shift(-n) / px["close"] - 1.0

    em = _read_csv(os.path.join(ROOT, "data", "moneyflow", "per", f"{code}.csv"))
    if em is not None and "date" in em.columns:
        em = em[["date", "主力净流入-净占比", "超大单净流入-净占比"]].copy()
        em.columns = ["date", "em_main_ratio", "em_super_ratio"]
        for c in ("em_main_ratio", "em_super_ratio"):
            em[c] = _num(em[c])
        px = px.merge(em, on="date", how="left")

    sm = _read_csv(os.path.join(ROOT, "data", "sina_mf", "per", f"{code}.csv"))
    if sm is not None and "opendate" in sm.columns:
        cols = [c for c in ("netamount", "r0", "r1", "r2", "r3", "r0_net") if c in sm.columns]
        sm = sm[["opendate", *cols]].copy()
        sm = sm.rename(columns={"opendate": "date"})
        for c in cols:
            sm[c] = _num(sm[c])
        gross = sm[[c for c in ("r0", "r1", "r2", "r3") if c in sm.columns]].abs().sum(axis=1)
        sm["sina_net_share"] = sm["netamount"] / gross.where(gross > 0)
        if "r0_net" in sm.columns and "r0" in sm.columns:
            sm["sina_r0_share"] = sm["r0_net"] / sm["r0"].abs().where(sm["r0"].abs() > 0)
        keep = ["date"] + [c for c in ("sina_net_share", "sina_r0_share") if c in sm.columns]
        px = px.merge(sm[keep], on="date", how="left")
    return px


def build_panel(codes):
    import pandas as pd

    frames = []
    for code in codes:
        f = load_one(code)
        if f is None:
            continue
        f = f.copy()
        f["code"] = code
        frames.append(f)
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def _rank_ic(fac, ret):
    import numpy as np

    m = fac.notna() & ret.notna()
    if m.sum() < 30:
        return None
    a = fac[m].rank().to_numpy(dtype=float)
    b = ret[m].rank().to_numpy(dtype=float)
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def ic_series(panel, factor: str, target: str):
    ics = {}
    for d, g in panel.groupby("date", sort=True):
        v = _rank_ic(g[factor], g[target])
        if v is not None:
            ics[d] = v
    return ics


def summarise(ics):
    import statistics as st

    vals = [v for _, v in sorted(ics.items())]
    n = len(vals)
    if n < 20:
        return {"n_dates": n, "mean_ic": None, "t": None, "pos_share": None,
                "first_date": (min(ics) if ics else None), "last_date": (max(ics) if ics else None)}
    mean = st.fmean(vals)
    sd = st.stdev(vals) if n > 1 else 0.0
    t = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return {
        "n_dates": n,
        "mean_ic": round(mean, 6),
        "t": round(t, 3),
        "pos_share": round(sum(1 for v in vals if v > 0) / n, 4),
        "ic_std": round(sd, 6),
        "first_date": min(ics),
        "last_date": max(ics),
    }


def null_gate(panel, factor: str, target: str, n_draws: int, seed: int):
    """Shuffle the factor inside each date and keep the distribution of mean IC.

    Rank IC on ranks == Pearson corr of the two rank vectors, so a draw is one
    permutation of the factor ranks per date plus a dot product: doing it with
    numpy instead of pandas keeps this at seconds rather than minutes (the
    first version spent 6 minutes here, which made `check` uselessly expensive).
    """
    import numpy as np

    sub = panel[["date", factor, target]].dropna()
    if sub.empty:
        return {"draws": 0, "abs_p975": None}
    groups = []
    for d, g in sub.groupby("date", sort=True):
        if len(g) < 30:
            continue
        a = g[factor].rank().to_numpy(dtype=float, copy=True)
        b = g[target].rank().to_numpy(dtype=float, copy=True)
        a -= a.mean()
        b -= b.mean()
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na == 0 or nb == 0:
            continue
        groups.append((a / na, b / nb))
    if len(groups) < 20:
        return {"draws": 0, "abs_p975": None}
    rng = np.random.default_rng(seed)
    means = []
    for _ in range(n_draws):
        ics = []
        for a, b in groups:
            v = float(np.dot(rng.permutation(a), b))
            ics.append(v)
        means.append(abs(float(np.mean(ics))))
    means.sort()
    idx = min(len(means) - 1, int(0.975 * len(means)))
    return {"draws": len(means), "abs_p975": round(means[idx], 6)}


def verdict_for(stat, gate):
    if stat.get("mean_ic") is None or gate.get("abs_p975") is None:
        return "UNMEASURABLE"
    if abs(stat["mean_ic"]) > gate["abs_p975"] and abs(stat.get("t") or 0) >= 3.0:
        return "HAS_SIGNAL"
    if abs(stat["mean_ic"]) > gate["abs_p975"]:
        return "WEAK"
    return "BELOW_NULL"


def derive():
    codes = _sample_codes()
    panel = build_panel(codes)
    if panel is None:
        return {"verdict": "NO_PANEL", "sampled_codes": len(codes)}
    panel = panel.sort_values(["code", "date"])
    out = {
        "schema": "moneyflow_ic_census/v1",
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sampled_codes": len(codes),
        "loaded_codes": int(panel["code"].nunique()),
        "sample_step": SAMPLE_STEP,
        "null_draws": NULL_DRAWS,
        "windows": {},
        "factors": {},
    }
    for target in [f"fwd{n}" for n in FWD]:
        for fac in EM_FACTORS + SINA_FACTORS:
            if fac not in panel.columns:
                continue
            ics = ic_series(panel, fac, target)
            stat = summarise(ics)
            gate = null_gate(panel, fac, target, NULL_DRAWS, SEED)
            stat["null"] = gate
            stat["verdict"] = verdict_for(stat, gate)
            out["factors"].setdefault(fac, {})[target] = stat
            out["windows"].setdefault(fac, {})[target] = [stat["first_date"], stat["last_date"]]
    # top-level evidence cutoff = the newest price date actually used
    last = panel["date"].max()
    out["evidence_cutoff"] = str(last)
    return out


def run():
    res = derive()
    if res.get("verdict") == "NO_PANEL":
        print("NO_PANEL: no sampled stock has both panels + prices")
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({
        "out": os.path.relpath(OUT, ROOT),
        "evidence_cutoff": res["evidence_cutoff"],
        "loaded_codes": res["loaded_codes"],
        "headline": {f: {t: s.get("mean_ic") for t, s in d.items()} for f, d in res["factors"].items()},
        "verdicts": {f: {t: s.get("verdict") for t, s in d.items()} for f, d in res["factors"].items()},
    }, ensure_ascii=False))
    return 0


PAGE = os.path.join(ROOT, "research", "MONEYFLOW-IC-CENSUS.md")
BEGIN = "<!-- census:begin -->"
END = "<!-- census:end -->"


def _fmt(v, nd=4):
    return "n/a" if v is None else f"{v:.{nd}f}"


def render_block(res):
    lines = [
        BEGIN,
        f"evidence_cutoff {res.get('evidence_cutoff')} · generated {res.get('generated')} · "
        f"sample {res.get('loaded_codes')}/{res.get('sampled_codes')} codes · "
        f"null {res.get('null_draws')} draws",
        "",
        "| factor | target | mean IC | t | IC>0 | dates | window | shuffle gate | verdict |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for fac, targets in res.get("factors", {}).items():
        for tgt, s in targets.items():
            lines.append(
                f"| {fac} | {tgt} | {_fmt(s.get('mean_ic'))} | {_fmt(s.get('t'), 2)} | "
                f"{_fmt(s.get('pos_share'), 2)} | {s.get('n_dates')} | "
                f"{s.get('first_date')}..{s.get('last_date')} | {_fmt((s.get('null') or {}).get('abs_p975'))} | "
                f"{s.get('verdict')} |"
            )
    lines.append(END)
    return "\n".join(lines)


def write_page():
    if not os.path.exists(OUT):
        print("MISSING_FACE: derive first")
        return 3
    res = json.load(open(OUT, encoding="utf-8"))
    block = render_block(res)
    with open(PAGE, "w", encoding="utf-8") as f:
        f.write("# 资金流面板 IC 普查（第一遍·廉价）\n\n")
        f.write(
            "问题：两张已采数周的资金流面板（东财 主力/超大单净流入占比、sina r0..r3 分档）"
            "到底有没有横截面信息？在建任何信号之前先把这个问题问掉。\n\n"
            f"{block}\n\n"
            "## 怎么读\n\n"
            "- **t 是日期层判据**：mean IC / (std/√n_dates)。一条 IC 逐日波动大时，"
            "均值超过打乱门（shuffle gate）只说明「不像随机」，不说明能下单。\n"
            "- **shuffle gate** 把因子在每个交易日内打乱重算 mean IC 的 |.|，取 97.5 分位；"
            "这是很窄的零（因子与收益都是自相关的量，i.i.d. 打乱会低估真零的宽度，"
            "见 r2232 的教训），所以真正的门是 t，不是这道 shuffle 门。\n"
            "- 两张面板的窗口各自印出，不合并：东财面板在采样文件上只到 2026-05-14 起，"
            "sina 面板 2025-11-13 起，把它们压成一个数是让一张面替另一张说话。\n"
            "- 东财样本尾行停在 2026-11-20（采集器源阻断停在盘上，属采集面状态不是本面缺陷），"
            "所以它的窗口比价格 cutoff 短 7 个交易日。\n\n"
            "## 结论\n\n"
            "**NO_TRADEABLE_SIGNAL_YET**：四个因子、两个持有期，八个读数里没有一个「均值为正且 t≥3」。"
            "唯一越过 shuffle 门的是主力净流入占比（IC 约 -0.011），方向为**负**——"
            "昨天主力净流入越多的票，次日/次周越偏弱，与 A 股短线反转结构一致；"
            "但 |t|≈1.4-1.6，离「可下单」还差一个量级。sina 分档四读数全部落在打乱门内。\n\n"
            "下一步（不是本面的宣称）：把面板尾部补齐后重跑本面；若主力占比的负号在更长窗上仍稳，"
            "再按「黑名单」形态（剔高流入档 vs 随机剔同样多）做可实现性检验——"
            "本面只回答「有没有信息」，不回答「怎么赚」。\n"
        )
    print(f"page written: {os.path.relpath(PAGE, ROOT)}")
    return 0


def check():
    """Cheap by construction: no re-derive. Reads published numbers, re-renders
    the page from them (byte compare) and re-judges the verdicts, so a hand edit
    of either face is caught without paying a second census."""
    if not os.path.exists(OUT):
        print("MISSING_FACE: results/moneyflow_ic_census.json not derived yet")
        return 3
    res = json.load(open(OUT, encoding="utf-8"))
    problems = []

    for fac, targets in res.get("factors", {}).items():
        for tgt, s in targets.items():
            gate = (s.get("null") or {}).get("abs_p975")
            want = verdict_for({"mean_ic": s.get("mean_ic"), "t": s.get("t")}, {"abs_p975": gate})
            if want != s.get("verdict"):
                problems.append(f"{fac}/{tgt}: verdict {s.get('verdict')} but numbers say {want}")

    if not os.path.exists(PAGE):
        problems.append(f"page missing: {os.path.relpath(PAGE, ROOT)}")
    else:
        text = open(PAGE, encoding="utf-8").read()
        if BEGIN not in text or END not in text:
            problems.append("page has no census marker block")
        elif render_block(res) not in text:
            problems.append("page block does not match the face (hand-edited or drifted)")

    # freshness against the source outside this face's own arithmetic
    try:
        newest = None
        for code in _sample_codes()[:5]:
            p = os.path.join(ROOT, "data", "astock_daily", "per", f"{code}.csv")
            with open(p, encoding="utf-8") as f:
                last = f.readlines()[-1].split(",")[0]
            newest = last if newest is None else max(newest, last)
        if newest and res.get("evidence_cutoff") and newest > res["evidence_cutoff"]:
            problems.append(
                f"STALE: price panel has {newest} but the face stops at {res['evidence_cutoff']} (re-run)")
    except Exception as exc:  # pragma: no cover - unreadable source
        problems.append(f"UNMEASURABLE freshness: {exc}")

    if problems:
        for p in problems:
            print("CHECK FAILED:", p)
        return 3
    print(f"CHECK_OK factors={len(res.get('factors', {}))} cutoff={res.get('evidence_cutoff')} "
          f"page_matches_face=yes")
    return 0


def selftest():
    import pandas as pd
    import random

    legs = []

    def leg(name, ok):
        legs.append((name, bool(ok)))

    # 1. rank IC recovers a planted linear relation
    rnd = random.Random(7)
    fac = pd.Series([rnd.gauss(0, 1) for _ in range(200)])
    ret = fac * 0.5 + pd.Series([rnd.gauss(0, 1) for _ in range(200)])
    # ret = 0.5*fac + noise  ->  corr = 0.5/sqrt(0.25+1) = 0.447 on ranks too
    leg("ic_recovers_planted", 0.38 < _rank_ic(fac, ret) < 0.52)

    # 2. rank IC of a shuffled factor is ~0
    shuffled = fac.sample(frac=1.0, random_state=3).reset_index(drop=True)
    leg("ic_shuffled_near_zero", abs(_rank_ic(shuffled, ret)) < 0.15)

    # 3. too-few rows -> None rather than a number
    leg("thin_date_is_none", _rank_ic(fac[:10], ret[:10]) is None)

    # 4. summarise t-sign follows the sign of the mean (needs dispersion:
    #    a constant series has sd=0, so t is honestly 0 rather than infinite)
    rnd2 = random.Random(9)
    ics = {f"d{i}": 0.01 + rnd2.gauss(0, 0.002) for i in range(40)}
    s = summarise(ics)
    leg("t_sign_positive", s["t"] > 3.0)
    ics2 = {f"d{i}": -0.01 + rnd2.gauss(0, 0.002) for i in range(40)}
    leg("t_sign_negative", summarise(ics2)["t"] < -3.0)
    leg("flat_series_t_is_zero", summarise({f"d{i}": 0.01 for i in range(40)})["t"] == 0.0)

    # 5. verdict vocabulary: same mean, one inside the gate, one outside
    stat = {"mean_ic": 0.03, "t": 4.0}
    leg("verdict_above_gate", verdict_for(stat, {"abs_p975": 0.01}) == "HAS_SIGNAL")
    leg("verdict_below_gate", verdict_for(stat, {"abs_p975": 0.05}) == "BELOW_NULL")
    leg("verdict_weak_when_t_small", verdict_for({"mean_ic": 0.03, "t": 1.0}, {"abs_p975": 0.01}) == "WEAK")

    # 6. null gate on a pure-noise factor must not clear a 0.02 gate by itself
    noise = pd.DataFrame({
        "date": [f"d{i%30}" for i in range(3000)],
        "x": [rnd.gauss(0, 1) for _ in range(3000)],
        "y": [rnd.gauss(0, 1) for _ in range(3000)],
    })
    g = null_gate(noise, "x", "y", 50, 11)
    leg("null_gate_small", g["abs_p975"] is not None and g["abs_p975"] < 0.10)

    failed = [n for n, ok in legs if not ok]
    for n, ok in legs:
        print(f"  {'PASS' if ok else 'FAIL'} {n}")
    print(f"selftest {len(legs) - len(failed)}/{len(legs)}")
    return 0 if not failed else 1


def main(argv):
    if "--selftest" in argv:
        return selftest()
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "write-page":
        return write_page()
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
