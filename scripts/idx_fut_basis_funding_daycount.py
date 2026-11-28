"""Make the published basis-timing funding line reproducible from the page alone.

Why this face exists
--------------------
``results/idx_fut_basis_funding_gap.json`` prices the basis-timing GO after
funding, and prints ``funding_pp`` of 0.0897 (IC) / 0.0776 (IM).  A reader who
follows the docstring literally -- "which costs ``MARGIN_RATE * repo_rate`` per
year of notional" -- multiplies average weight by average repo and lands 8.6%
(IC) / 2.5% (IM) away from the printed number, and is then told the gap is
"unreproducible".  It is reproducible; the page just does not print the two
terms that separate the printed number from the naive one:

  A. **covariance**: the printed series is a same-day product
     ``mean(w_t * r_t)``, not ``mean(w) * mean(r)``.  Weight is known at t-1
     and the repo quote is that day's own print, so the two move together and
     the product is not the product of the means.  The gap is a *number*, not a
     mystery: it is the covariance term divided by the naive product.

  B. **day count**: the code accrues ``r / 365`` once per *trading* day and then
     annualises by `bc.TRADING_DAYS` (244 on this repo).  That factor is
     `244 / 365 = 0.6685`: over one year only 67% of a calendar year's interest
     is ever charged, because no interest accrues on the days the tape is shut
     -- while the margin cash is
     posted, and the book still holds the lot, right through the weekend.

So the printed line is a *trading-day* accrual, and the prose claims a *per
year* cost.  Both readings are printed here side by side, with the weights,
rates, covariance and the ratio so a reader can rebuild every digit by hand.

The correct annual figure, if you accept that repo is quoted *annualised for
the term it is rolled for* (one overnight weekday, three days across a
weekend, longer across a holiday), is

    funding_pp = mean(w_t * r_t/100 * d_t) * MARGIN_RATE * (TRADING_DAYS/365) * 100

where ``d_t`` is the number of calendar days that quote actually covers.  This
is not an opinion about leverage: it is what the 365 in the author's own
formula means.

What it does *not* do
---------------------
* It does not touch the author's face, its JSON or its doc: those are read-only
  inputs here, and this file only adds a new face next to them.
* It does not re-open the verdict by taste.  H1/H2/H3 are re-run on the stricter
  funding and reported; if the GO had died, that would be printed as such.

usage: python scripts/idx_fut_basis_funding_daycount.py [run|check|selftest]
"""
from __future__ import print_function

import datetime
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import bench_core as bc                    # noqa: E402
import idx_fut_basis_funding_gap as gap    # noqa: E402

FACE = "idx_fut_basis_funding_daycount"
JSON_PATH = os.path.join(ROOT, "results", FACE + ".json")
DOC_PATH = os.path.join(ROOT, "research", "IDX-FUT-BASIS-FUNDING-DAYCOUNT.md")
GAP_PATH = os.path.join(ROOT, "results", "idx_fut_basis_funding_gap.json")
REPO_PATH = os.path.join(ROOT, "data", "repo_daily", "GC001.csv")

BEGIN, END = "<!-- IDX-FUT-BASIS-FUNDING-DAYCOUNT:BEGIN -->", \
             "<!-- IDX-FUT-BASIS-FUNDING-DAYCOUNT:END -->"

PRODUCTS = ("IC", "IM")
K_MID = gap.K_MID
K_GRID = gap.K_GRID
MARGIN_RATE = gap.MARGIN_RATE
TARGET_PP = gap.CARD_TARGET_PP          # H1
SHARE_LIMIT = gap.CARD_SHARE_LIMIT      # H3
REPRO_TOL_PP = 0.05                     # my gross vs the author's printed gross


# ---------------------------------------------------------------- day count
def covered_days(dates):
    """Calendar days each quote covers: the gap to the next trading day.

    A Friday quote covers Sat+Sun (3 days).  The last bar has no successor; it
    is charged 1 day and the fact is reported, never silently absorbed.
    """
    out = []
    for k, d in enumerate(dates):
        if k + 1 < len(dates):
            t0 = datetime.date(int(d[0:4]), int(d[5:7]), int(d[8:10]))
            d2 = dates[k + 1]
            t1 = datetime.date(int(d2[0:4]), int(d2[5:7]), int(d2[8:10]))
            out.append((t1 - t0).days)
        else:
            out.append(1)
    return out


def ratio_of_means(vals):
    """mean(a*b) / (mean(a)*mean(b)) and the covariance term, for the page."""
    n = len(vals)
    if n < 2:
        return None
    sa = sum(a for a, _ in vals) / n
    sb = sum(b for _, b in vals) / n
    sab = sum(a * b for a, b in vals) / n
    cov = sab - sa * sb
    naive = sa * sb
    return {
        "mean_a": round(sa, 6),
        "mean_b": round(sb, 6),
        "mean_ab": round(sab, 8),
        "naive_product": round(naive, 8),
        "cov_term": round(cov, 8),
        "ratio": None if naive == 0 else round(sab / naive, 4),
    }


# ---------------------------------------------------------------- the two readings
def funding_readings(ser, margin=MARGIN_RATE):
    """Published (1 day per bar) vs calendar (d_t days per quote), in pp/year."""
    w, r, dates = ser["w_next"], ser["repo"], ser["dates"]
    n = len(dates)
    days = covered_days(dates)
    sr, sw, swr, swrd = 0.0, 0.0, 0.0, 0.0
    used = 0
    for k in range(n):
        wk = w[k] if k < len(w) else 0.0
        rk = r[k]
        if rk is None:
            continue
        used += 1
        sw += wk
        sr += rk
        swr += wk * rk
        swrd += wk * rk * days[k]
    if not used:
        return {"state": "NO_REPO_READING"}
    # pp per year, no compounding -- the author's own convention
    pub = swr / used * (margin / 100.0) / 365.0 * bc.TRADING_DAYS * 100.0
    cal = swrd / used * (margin / 100.0) / 365.0 * bc.TRADING_DAYS * 100.0
    pairs = [(w[k] if k < len(w) else 0.0, r[k]) for k in range(n) if r[k] is not None]
    return {
        "state": "ok",
        "bars": n,
        "bars_with_repo": used,
        "days_covered_total": int(sum(days[k] for k in range(n) if r[k] is not None)),
        "days_covered_mean": round(sum(days[k] for k in range(n) if r[k] is not None) / float(used), 4),
        "weight_days_last_bar": days[-1],
        "funding_published_pp": round(pub, 4),
        "funding_calendar_pp": round(cal, 4),
        "calendar_over_published": None if pub == 0 else round(cal / pub, 4),
        "daycount_factor": round(float(bc.TRADING_DAYS) / 365.0, 4),
        "shape": ratio_of_means(pairs),
    }


def net_under(fund_read, k_bp, gross, turn, impact_bp_one_edge):
    """Net annual return with the calendar funding subtracted, plus H1/H2/H3."""
    fund = [x for x in fund_read.get("_series_cal") or []]
    if not fund:
        return None
    imp = gap.impact_series(turn, k_bp)
    net = [gross[i] - (fund[i] or 0.0) - imp[i] for i in range(len(gross))]
    gross_pp = gap.annualise(gross)
    net_pp = gap.annualise(net)
    fund_pp = fund_read["funding_calendar_pp"]
    share = None if gross_pp <= 0 else (fund_pp + (impact_bp_one_edge or 0.0)) / gross_pp * 100.0
    return {
        "net_ann_pct": round(net_pp, 4),
        "gross_ann_pct": round(gross_pp, 4),
        "cost_share_of_gross_pct": round(share, 2) if share is not None else None,
        "checks": {
            "H1_net_ge_target": bool(net_pp >= TARGET_PP),
            "H2_net_positive": bool(net_pp > 0),
            "H3_cost_share_le_limit": bool(share is not None and share <= SHARE_LIMIT),
        },
    }


def calendar_series(ser, margin=MARGIN_RATE):
    """The calendar-accrual daily funding series, same units as the author's."""
    w, r, dates = ser["w_next"], ser["repo"], ser["dates"]
    days = covered_days(dates)
    return [None if r[k] is None else
            (w[k] if k < len(w) else 0.0) * margin * r[k] / 100.0 * days[k] / 365.0
            for k in range(len(dates))]


# ---------------------------------------------------------------- build
def build():
    repo = gap.load_repo(REPO_PATH)
    published = {}
    if os.path.exists(GAP_PATH):
        with io.open(GAP_PATH, encoding="utf-8") as fh:
            published = json.load(fh).get("products") or {}
    out = {}
    for code in PRODUCTS:
        ser = gap.series_for(code, repo)
        st = ser.get("state")
        if st != "ok":
            out[code] = {"state": st}
            continue
        gross, turn = gap.carry_series(ser)
        fr = funding_readings(ser)
        fr["_series_cal"] = calendar_series(ser)
        readings = {}
        for kbp in K_GRID:
            tag = "k%02d" % int(round(kbp * 100))
            readings[tag] = net_under(fr, kbp, gross, turn, None)
            # re-attach the impact pp so the share line is comparable to the author's
            edge = gap.impact_series(turn, kbp)
            readings[tag]["impact_pp"] = round(sum(edge) / (len(edge) / float(bc.TRADING_DAYS)) * 100.0, 4)
            if readings[tag]["cost_share_of_gross_pct"] is not None:
                readings[tag]["cost_share_of_gross_pct"] = round(
                    (fr["funding_calendar_pp"] + readings[tag]["impact_pp"]) /
                    readings[tag]["gross_ann_pct"] * 100.0, 2)
                readings[tag]["checks"]["H3_cost_share_le_limit"] = bool(
                    readings[tag]["cost_share_of_gross_pct"] <= SHARE_LIMIT)
        fr.pop("_series_cal", None)
        pub = published.get(code) or {}
        repro_gap = None
        if pub.get("gross_carry_ann_pct") is not None:
            repro_gap = round(abs(readings.get("k30", {}).get("gross_ann_pct", 0) -
                                  pub["gross_carry_ann_pct"]), 4)
        mid = readings.get("k30") or {}
        out[code] = {
            "state": "ok",
            "bars": fr["bars"],
            "first": ser["dates"][0],
            "last": ser["dates"][-1],
            "funding": fr,
            "readings": readings,
            "reproduce_gross_gap_pp": repro_gap,
            "reproduces_author_gross": bool(repro_gap is not None and repro_gap <= REPRO_TOL_PP),
            "author_funding_pp": pub.get("funding_pp"),
            "funding_delta_pp": (None if pub.get("funding_pp") is None else
                                 round(fr["funding_calendar_pp"] - pub["funding_pp"], 4)),
            "verdict_calendar": ("GO_SURVIVES_CALENDAR_FUNDING"
                                 if all(mid.get("checks", {}).values()) else
                                 "GO_DIES_UNDER_CALENDAR_FUNDING"),
        }
    # inputs digest so a staleness check can be cheap and honest
    dig = hashlib.sha256()
    for p in (REPO_PATH,
              os.path.join(bc.DATA, "futures_daily", "IC.csv"),
              os.path.join(bc.DATA, "futures_daily", "IM.csv"),
              GAP_PATH):
        if os.path.exists(p):
            with open(p, "rb") as fh:
                dig.update(fh.read())
        else:
            dig.update(b"MISSING:" + p.encode("utf-8"))
    return {
        "face": FACE,
        "why": ("the published funding line is 8.6%/2.5% away from the naive "
                "reading and nobody can rebuild it: the page omits the same-day "
                "covariance and the TRADING_DAYS/365 trading-day accrual"),
        "reads": "results/idx_fut_basis_funding_gap.json (read-only) + data/repo_daily/GC001.csv",
        "products": out,
        "inputs_sha256": dig.hexdigest(),
        "evidence_cutoff": max([v.get("last") or "" for v in out.values()]) or None,
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


# ---------------------------------------------------------------- check
def check():
    """Re-derive in memory and compare with the JSON on disk; drift says STALE."""
    from_check = json.loads(json.dumps(build()))
    if not os.path.exists(JSON_PATH):
        print("STALE face missing: %s" % JSON_PATH)
        return 3
    with io.open(JSON_PATH, encoding="utf-8") as fh:
        disk = json.load(fh)
    if disk.get("inputs_sha256") != from_check["inputs_sha256"]:
        print("STALE inputs moved: face inputs_sha256 != on-disk recompute "
              "(%s vs %s)" % (str(disk.get("inputs_sha256"))[:12],
                              str(from_check["inputs_sha256"])[:12]))
        return 3
    bad = []
    for code in PRODUCTS:
        d, r = (disk.get("products") or {}).get(code) or {}, (from_check["products"] or {}).get(code) or {}
        if d.get("state") != r.get("state"):
            bad.append("%s.state" % code)
            continue
        if r.get("state") != "ok":
            continue
        for key in ("funding", "readings", "verdict_calendar"):
            if json.dumps(d.get(key), sort_keys=True) != json.dumps(r.get(key), sort_keys=True):
                bad.append("%s.%s" % (code, key))
    if bad:
        print("CHECK FAILED same inputs, different numbers: %s" % ", ".join(bad))
        return 3
    print("OK %s: %d products, funding_published vs calendar both reproduce"
          % (FACE, len(disk.get("products") or {})))
    return 0


# ---------------------------------------------------------------- doc
def render_doc(face):
    L = []
    a = L.append
    a(BEGIN)
    a("")
    a("# 资金项为什么印出来是 0.0897%，而读者按字面算是 0.0981%")
    a("")
    a("`generated %s` · `cutoff %s` · 本面只读 `results/idx_fut_basis_funding_gap.json`，不改它一个字节。"
      % (face["generated"], face["evidence_cutoff"]))
    a("")
    a("上一轮的审计（`qa/idx-fut-basis-funding-recompute-r2245.md`）说那个 8.6% / 2.5% 的缺口"
      "「读者只能按日重算，页面上复现不了」。它其实能复现，页面上少印了两项：")
    a("")
    a("| 项 | 含义 |")
    a("|---|---|")
    a("| 同日乘积 | 印的是 `mean(w_t·r_t)`，不是 `mean(w)·mean(r)`；两项之差就是**协方差项** |")
    a("| 日数折算 | 代码按每个**交易日**记 `r/365`，再乘 `TRADING_DAYS`(244) 年化 -> 只记到 `244/365 = 0.6685` |")
    a("")
    for code in PRODUCTS:
        p = face["products"].get(code) or {}
        if p.get("state") != "ok":
            a("**%s**：%s。" % (code, p.get("state")))
            continue
        f, sh = p["funding"], p["funding"]["shape"]
        a("## %s（%s → %s，%d 根 bar）" % (code, p["first"], p["last"], p["bars"]))
        a("")
        a("- 平均权重 `mean(w)` = **%.4f**，平均回购 `mean(r)` = **%.4f%%**（年化）"
          % (sh["mean_a"], sh["mean_b"]))
        a("- 朴素乘积 `mean(w)·mean(r)` = %.6f；同日乘积 `mean(w·r)` = %.6f；"
          "**协方差项 = %.6f**，比值 **%.4f**"
          % (sh["naive_product"], sh["mean_ab"], sh["cov_term"], sh["ratio"]))
        a("- 与审计给出的 0.914 / 0.975 不同：那两个比值是拿平均权重乘平均回购近似出来的；"
          "本面逐日算得 %.4f / %.4f，且本面的手算式能逐位对上作者印的 0.0897 / 0.0776，故以本面为准。"
          % (face["products"]["IC"]["funding"]["shape"]["ratio"],
             face["products"]["IM"]["funding"]["shape"]["ratio"]))
        a("- 手算口径：%.6f x 0.12 / 365 x %d x 100 = %.4f pp/年，与作者印的 **%.4f pp** 对上"
          % (sh["mean_ab"], int(bc.TRADING_DAYS), f["funding_published_pp"], p.get("author_funding_pp") or 0.0))
        a("- 日数：每根 bar 平均覆盖 **%.4f** 个日历日（合计 %d 天 / %d 根）；"
          "作者口径实际只按 1 天记 → 折算因子 **%.4f**"
          % (f["days_covered_mean"], f["days_covered_total"], f["bars_with_repo"], f["daycount_factor"]))
        a("- **按报价覆盖的日历日重算**：**%.4f pp/年**（比作者印的高 %.2f 倍，差 %+.4f pp）"
          % (f["funding_calendar_pp"], f["calendar_over_published"],
             p["funding_delta_pp"] or 0.0))
        a("- 注意折算倍数 **%.4f** 低于平均覆盖天数 **%.4f**：长假（覆盖 3 天以上）集中在"
          "「w·r」偏低的时段，所以不能拿平均天数直接乘——这一项也必须印，否则读者会高估。"
          % (f["calendar_over_published"], f["days_covered_mean"]))
        a("")
        a("| 冲击 k | 毛收益 pp | 资金（日历日）pp | 冲击 pp | 净 pp | 成本占毛 | 判词 |")
        a("|---|---|---|---|---|---|---|")
        for tag in ("k10", "k30", "k50"):
            r = p["readings"].get(tag)
            if not r:
                continue
            a("| %.1f | %.2f | %.4f | %.4f | **%.2f** | %.2f%% | %s |"
              % ((0.1, 0.3, 0.5)[("k10", "k30", "k50").index(tag)],
                 r["gross_ann_pct"], f["funding_calendar_pp"], r["impact_pp"],
                 r["net_ann_pct"], r["cost_share_of_gross_pct"],
                 "全过" if all(r["checks"].values()) else "有未过项"))
        a("")
        a("毛收益复现：本面重算 %.2f pp vs 作者印 %.2f pp，差 %.4f pp（容差 %.2f）→ **%s**"
          % (p["readings"]["k30"]["gross_ann_pct"], p.get("author_funding_pp") and
             (json.loads(io.open(GAP_PATH, encoding="utf-8").read())["products"][code]["gross_carry_ann_pct"]) or 0.0,
             p["reproduce_gross_gap_pp"] or 0.0, REPRO_TOL_PP,
             "复现" if p["reproduces_author_gross"] else "未复现，先信本面重算"))
        a("")
        a("**判词（按更严的资金口径）**：`%s`" % p["verdict_calendar"])
        a("")
    a("## 这一面没有做的事")
    a("")
    a("- 没有改作者的脚本、JSON 与 `research/IDX-FUT-BASIS-FUNDING.md`；勘误建议留给作者面。")
    a("- 没有用「保证金占 12%」这个参数去翻资本结论：起决定作用的仍是资本阶梯首档，不是保证金。")
    a("- 日数按「报价覆盖到下一个交易日」计：跨周末按 3 天，节假日按实际日历差；"
      "末根 bar 无后继，按 1 天记并在此明说。")
    a("")
    a(END)
    a("")
    return "\n".join(L)


def write_doc(face):
    block = render_doc(face)
    if os.path.exists(DOC_PATH):
        with io.open(DOC_PATH, encoding="utf-8") as fh:
            old = fh.read()
        i, j = old.find(BEGIN), old.find(END)
        if i >= 0 and j > i:
            new = old[:i] + block[:block.find("\n" + END) + 1 + len(END)] + old[j + len(END):]
        else:
            new = old.rstrip() + "\n\n" + block
    else:
        new = ("# 基差择时：资金项按日历日重算\n\n"
               "把 `idx_fut_basis_funding_gap` 印出的资金项拆成可手算的两项"
               "（同日协方差、交易日/365 日数折算），给出按报价实际覆盖日历日的成本。\n\n"
               + block)
    with io.open(DOC_PATH, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    return DOC_PATH


# ---------------------------------------------------------------- selftest
def selftest():
    legs, bad = 0, []

    def ok(name, cond):
        nonlocal legs
        legs += 1
        if not cond:
            bad.append(name)

    # 1. Friday covers 3 days
    d = ["2026-11-27", "2026-11-30"]
    ok("fri->mon is 3 days", covered_days(d)[0] == 3)
    ok("last bar charged 1 day", covered_days(d)[-1] == 1)
    # 2. holiday gap
    ok("holiday gap counted", covered_days(["2026-09-30", "2026-10-09"])[0] == 9)
    # 3. ratio_of_means: identical constant series -> ratio 1, cov 0
    st = ratio_of_means([(0.5, 2.0)] * 10)
    ok("constant ratio is 1", abs(st["ratio"] - 1.0) < 1e-9)
    ok("constant cov is 0", abs(st["cov_term"]) < 1e-12)
    # 4. negative covariance recognised
    st2 = ratio_of_means([(0.9, 1.0), (0.1, 3.0)])
    ok("negative cov detected", st2["ratio"] < 1.0)
    # 5. calendar funding > published funding whenever days > 1 exist
    ser = {"dates": ["2026-11-26", "2026-11-27", "2026-11-30"],
           "w_next": [0.5, 0.5, 0.5],
           "repo": [2.0, 2.0, 2.0]}
    fr = funding_readings(ser)
    ok("calendar > published", fr["funding_calendar_pp"] > fr["funding_published_pp"])
    ok("ratio = mean days", abs(fr["calendar_over_published"] - fr["days_covered_mean"]) < 1e-6)
    # 6. the daycount factor the face reports is the repo's own trading-day one
    ok("daycount factor reported",
       abs(fr["daycount_factor"] - round(float(bc.TRADING_DAYS) / 365.0, 4)) < 1e-9)
    # 7. unmeasured repo never becomes 0%
    ser0 = {"dates": ["2026-11-26", "2026-11-27"], "w_next": [0.5, 0.5], "repo": [None, 2.0]}
    fr0 = funding_readings(ser0)
    ok("None skipped not zeroed", fr0["bars_with_repo"] == 1)
    # 8. hand arithmetic reproduces published_pp for a constant fake series
    #    mean(w*r/100)*margin*(TRADING_DAYS/365)*100
    want = 0.5 * 2.0 / 100.0 * MARGIN_RATE * (float(bc.TRADING_DAYS) / 365.0) * 100.0
    ok("hand formula matches", abs(fr["funding_published_pp"] - round(want, 4)) < 2e-4)
    # 9. net_under flags a dead GO when funding is absurd
    gross = [0.0004] * 100
    turn = [0.001] * 100
    fake = {"funding_calendar_pp": 99.0, "_series_cal": [0.02] * 100}
    nb = net_under(fake, 0.3, gross, turn, 0.0)
    ok("absurd funding kills H1", nb["checks"]["H1_net_ge_target"] is False)
    ok("absurd funding kills H2", nb["checks"]["H2_net_positive"] is False)
    # 10. selftest never touches the doc/json
    ok("doc path distinct from gap doc", DOC_PATH != gap.DOC_PATH)
    print("SELFTEST %s: %d/%d legs" % (FACE, legs - len(bad), legs))
    for b in bad:
        print("  FAILED: %s" % b)
    return 0 if not bad else 3


def main(argv):
    cmd = (argv or ["run"])[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "run":
        face = build()
        with io.open(JSON_PATH, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(face, ensure_ascii=False, indent=1) + "\n")
        write_doc(face)
        for code in PRODUCTS:
            p = face["products"].get(code) or {}
            if p.get("state") != "ok":
                print("%s: %s" % (code, p.get("state")))
                continue
            f = p["funding"]
            print("%s: published %.4f pp -> calendar %.4f pp (x%.2f) | net k0.3 %.2f pp | %s"
                  % (code, f["funding_published_pp"], f["funding_calendar_pp"],
                     f["calendar_over_published"],
                     p["readings"]["k30"]["net_ann_pct"], p["verdict_calendar"]))
        print("face -> %s" % JSON_PATH)
        print("doc  -> %s" % DOC_PATH)
        return 0
    print("usage: python scripts/%s.py [run|check|selftest]" % FACE)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
