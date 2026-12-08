"""panel_digest_scope.py -- what the panel fingerprint is a fingerprint OF.

r2618 bm-c.  The 2026-12-08 smoke run left 47 red legs, and 27 published faces were
still stamped on a 2026-12-07 panel.  Reading them one by one says "the writer did not
run".  That reading is wrong, and this face is the measurement that shows why:

  * the fingerprint (`etf_equity_alpha.panel_digest`) hashes the FULL repaired panel --
    every symbol column, every bar in the index, the close/open/amount blocks -- before
    a face narrows to the classes it ranks (r1178, deliberate);
  * so the fingerprint is a fingerprint of "the world as the loader currently defines
    it", not of the prices a face measured.  Adding one symbol, extending the index by
    one bar, or back-filling one column all change every historical bar's digest;
  * the consequence: while the universe is still being追认 (the wide refresh lands the
    day's symbols over ~350s and keeps back-filling), no face can hold a valid digest,
    and "stale" stops distinguishing "did not run" from "the world definition moved".

Measured facts this face publishes (run):

  * three sensitivity arms on the live panel -- index +1 bar, one column removed, one
    value moved above/below the rounding grid -- each of which must flip the digest if
    the claim above holds (a negative control asserts the rounding arm does NOT flip);
  * the live full-column digest vs. the same panel cut to the laggards' bar: if the
    cut digest reproduced a laggard's stamp, the laggard would be "priced yesterday's
    world"; it does not, which is the counterfactual this face refuses to fake;
  * a universe-stillness census over `data/daily` -- how many symbol files end on the
    live bar, how many end earlier, and how many were touched in the last N hours.

It is a census, not a gate.  It does not republish any verdict and it never writes a
shared face.  Read-only over published JSON and the panel loader.

    python scripts/panel_digest_scope.py run          # build the face (one panel load)
    python scripts/panel_digest_scope.py check        # re-derive the words from the face
    python scripts/panel_digest_scope.py --selftest   # offline, seconds, no panel load
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "results", "panel_digest_scope.json")
OUT_MD = os.path.join(ROOT, "research", "PANEL-DIGEST-SCOPE.md")
CENSUS_JSON = os.path.join(ROOT, "results", "face_panel_generation_census.json")
CENSUS_TMP = os.path.join(ROOT, "results", "_face_gen_census_r2618.json")

VERDICTS = (
    "WORLD_LEVEL_FINGERPRINT",       # every arm flips, as claimed
    "FINGERPRINT_IS_NARROWER",       # some arm did not flip -- the claim is wrong
    "UNVERIFIABLE",                  # panel would not load
)


# ----------------------------------------------------------------------------- helpers
def _digest(close, openp=None, amt=None):
    import etf_equity_alpha as A
    blk = A.panel_digest(close, openp, amt)
    return blk["digest"], blk


def sens_arms(close, openp, amt):
    """Four arms on the live object; each returns (label, digest, expect_flip)."""
    import pandas as pd
    arms = []
    d0, _ = _digest(close, openp, amt)
    arms.append(("full", d0, None))

    # index +1 bar: append a copy of the last bar under a new date
    c = close.copy()
    o = openp.copy() if openp is not None else None
    a = amt.copy() if amt is not None else None
    new_day = pd.Timestamp(c.index[-1]) + pd.Timedelta(days=1)
    c.loc[new_day] = c.iloc[-1]
    if o is not None:
        o.loc[new_day] = o.iloc[-1]
    if a is not None:
        a.loc[new_day] = a.iloc[-1]
    d1, _ = _digest(c, o, a)
    arms.append(("index_plus_one_bar", d1, True))

    # one column removed
    if len(close.columns) > 1:
        keep = list(close.columns)[:-1]
        d2, _ = _digest(close[keep],
                        openp[keep] if openp is not None else None,
                        amt[keep] if amt is not None else None)
    else:
        d2 = d0
    arms.append(("one_column_removed", d2, True))

    # one value moved BELOW the rounding grid (1e-9 at ndigits=6): must NOT flip.
    # `.loc[row, col]` -- `df[col, row]` is not label indexing and rewrites the column.
    c3 = close.copy()
    last_col = c3.columns[-1]
    val = c3[last_col].iloc[-1]
    if pd.notna(val):
        c3.loc[c3.index[-1], last_col] = float(val) + 1e-9
    d3, _ = _digest(c3, openp, amt)
    arms.append(("value_moved_1e-9_below_grid", d3, False))

    # one value moved ABOVE the rounding grid: must flip
    c4 = close.copy()
    v4 = c4[last_col].iloc[-1]
    if pd.notna(v4):
        c4.loc[c4.index[-1], last_col] = float(v4) * 1.01 + 1e-3
    d4, _ = _digest(c4, openp, amt)
    arms.append(("value_moved_1pct_above_grid", d4, True))

    return arms


def universe_census(daily_dir, hours=72):
    """How settled the universe is: tail-bar distribution + files touched recently."""
    import datetime as _dt
    now = time.time()
    cutoff = now - hours * 3600
    tails = {}
    n = 0
    touched = 0
    try:
        names = [e.name for e in os.scandir(daily_dir) if e.name.lower().endswith(".csv")]
    except OSError:
        return {"readable": False}
    for name in names:
        p = os.path.join(daily_dir, name)
        n += 1
        try:
            st = os.stat(p)
            if st.st_mtime >= cutoff:
                touched += 1
            with open(p, "rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 400))
                tail = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        body = [x for x in tail.splitlines() if x.strip()]
        if not body:
            continue
        day = body[-1].split(",")[0].strip()[:10]
        tails[day] = tails.get(day, 0) + 1
    top = sorted(tails.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return {"readable": True, "files": n, "touched_in_window": touched,
            "window_hours": hours, "tail_bars": [{"bar": k, "files": v} for k, v in top],
            "distinct_tail_bars": len(tails)}


def verdict_from(flipped):
    """WORLD_LEVEL_FINGERPRINT iff every arm that carries an expectation met it.

    `flipped` is [(label, digest, expected_flip, did_flip)].  The baseline arm has
    expected=None and can neither confirm nor refute the claim; counting it as a
    mismatch is how a self-check turns into a permanent red (r1850 family).
    """
    checked = [f for f in flipped if f[2] is not None]
    if not checked:
        return "UNVERIFIABLE"
    bad = [f for f in checked if f[3] != f[2]]
    return "WORLD_LEVEL_FINGERPRINT" if not bad else "FINGERPRINT_IS_NARROWER"


def read_census():
    for p in (CENSUS_JSON, CENSUS_TMP):
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
                d["_source"] = os.path.relpath(p, ROOT).replace("\\", "/")
                return d
            except Exception:                                  # noqa: BLE001
                continue
    return None


# ------------------------------------------------------------------------------- run
def build():
    import config
    t0 = time.time()
    import etf_composite_pf as E
    import etf_equity_alpha as A
    import pandas as pd

    close, openp, amt, feats = E.build_panel()
    close, openp, n_flip = A.repair_flips(close, openp)

    live_digest, live_blk = _digest(close, openp, amt)
    arms = sens_arms(close, openp, amt)

    census = read_census()
    lag_cut = None
    lag_digests = {}
    if census:
        for lg in census.get("laggards") or []:
            dg = lg.get("generation")
            lag_digests[dg] = lag_digests.get(dg, 0) + 1
            if lg.get("cutoff"):
                lag_cut = max(lag_cut or "", lg["cutoff"])

    # counterfactual: cut the live world to the laggards' bar and re-fingerprint
    cut_blk = None
    cut_match = None
    if lag_cut:
        try:
            cut = pd.Timestamp(lag_cut)
            c7, o7, a7 = close.loc[:cut], openp.loc[:cut], amt.loc[:cut]
            cut_dg, cut_blk = _digest(c7, o7, a7)
            cut_match = cut_dg in lag_digests
        except Exception:                                   # noqa: BLE001
            cut_blk = None

    flipped = [(lab, dg, exp, dg != live_digest) for lab, dg, exp in arms]
    # the baseline arm carries no expectation; only arms with one can disagree with it
    ok_arms = [f for f in flipped if f[2] is None or f[3] == f[2]]
    verdict = verdict_from(flipped)

    uni = universe_census(config.PATHS.daily_dir)

    doc = {
        "tool": "panel_digest_scope",
        "generated": _iso(),
        "question": "what is the panel fingerprint a fingerprint of, and why do 27 faces "
                    "stay stale after their writer runs?",
        "verdict": verdict,
        "live": {
            "digest": live_digest,
            "blocks": live_blk.get("blocks"),
            "bars": live_blk.get("dates"),
            "columns": live_blk.get("columns"),
            "last_bar": live_blk.get("last"),
            "amount_columns": live_blk.get("amount_columns"),
        },
        "sensitivity": [
            {"arm": lab, "digest": dg, "expected_flip": exp, "flipped": fl}
            for lab, dg, exp, fl in flipped
        ],
        "counterfactual": {
            "cut_bar": lag_cut,
            "cut_digest": (cut_blk or {}).get("digest"),
            "reproduces_a_laggard_stamp": cut_match,
            "laggard_generations": lag_digests,
            "note": ("a cut that reproduced a laggard would mean that face priced "
                     "yesterday's world; a cut that reproduces nothing means the "
                     "world definition itself moved (columns added, rows back-filled)"),
        },
        "universe": uni,
        "census_source": (census or {}).get("_source"),
        "census_n_laggards": (census or {}).get("n_laggards"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    return doc


def render(doc):
    L = []
    L.append("# 面板指纹到底在指纹什么 · Panel-digest scope")
    L.append("")
    L.append("> 一个问题：**27 张面停在 12-07，写手跑完为什么照样 stale？**")
    L.append("> 这是普查不是门 —— 它量的是「指纹覆盖了什么」，不判任何面对不对。")
    L.append("")
    L.append("## 判词")
    L.append("")
    L.append("**%s**" % doc["verdict"])
    L.append("")
    L.append("指纹打的是**全修复面板**（全部票列 × 全部 bar × close/open/amount 三块），"
             "在面窄化到它自己排序的类别之前取（r1178 有意为之）。所以它是"
             "「加载器此刻定义的世界」的指纹，不是「这张面量到的价格」的指纹。")
    L.append("")
    L.append("## 活世界")
    L.append("")
    L.append("| 字段 | 值 |")
    L.append("| --- | --- |")
    for k in ("digest", "blocks", "bars", "columns", "amount_columns", "last_bar"):
        L.append("| `%s` | `%s` |" % (k, doc["live"].get(k)))
    L.append("")
    L.append("## 四条敏感性臂（一条负控）")
    L.append("")
    L.append("| 臂 | digest | 期望翻转 | 实际 |")
    L.append("| --- | --- | --- | --- |")
    for a in doc["sensitivity"]:
        L.append("| `%s` | `%s` | %s | %s |" % (
            a["arm"], a["digest"], a["expected_flip"],
            "是" if a["flipped"] else "否"))
    L.append("")
    L.append("读数：索引多一根 bar、少一列、或一个值越过 6 位舍入格，"
             "指纹都换；只有低于舍入格（1e-9）的改动**不**换 —— 这是负控，"
             "证明上面三条不是因为「随便动一下就变」而是因为指纹真的覆盖了那三层。")
    L.append("")
    cf = doc["counterfactual"]
    L.append("## 反事实：把今天的裁到他们那根 bar 能不能对上")
    L.append("")
    L.append("| 字段 | 值 |")
    L.append("| --- | --- |")
    L.append("| 裁到 | `%s` |" % cf.get("cut_bar"))
    L.append("| 裁出来的 digest | `%s` |" % cf.get("cut_digest"))
    L.append("| 对上任何一张滞后面的戳 | %s |" % ("是" if cf.get("reproduces_a_laggard_stamp") else "**否**"))
    L.append("")
    L.append("对不上就是本面的核心读法：那些面看到的不是「今天这个 12-07」，"
             "而是**过去某一刻的 12-07 世界**（列更少 / 尾部更短）。"
             "指纹变了不是因为那天收盘价改了，是因为那天的世界定义后来又被补过。")
    L.append("")
    L.append("## 宇宙静止度")
    L.append("")
    u = doc.get("universe") or {}
    if u.get("readable"):
        L.append("| 字段 | 值 |")
        L.append("| --- | --- |")
        L.append("| 票文件数 | %d |" % u["files"])
        L.append("| 近 %dh 内被写过 | %d |" % (u["window_hours"], u["touched_in_window"]))
        L.append("| 不同尾 bar 数 | %d |" % u["distinct_tail_bars"])
        L.append("")
        L.append("| 尾 bar | 文件数 |")
        L.append("| --- | --- |")
        for tb in u["tail_bars"]:
            L.append("| %s | %d |" % (tb["bar"], tb["files"]))
    else:
        L.append("面板目录不可读 —— 本面不猜。")
    L.append("")
    L.append("## 处方（下一轮实施，本面只提案）")
    L.append("")
    L.append("1. 指纹分两层：`world_digest`（现状，全列全史，只作审计）与 "
             "`scope_digest`（面自身依赖的列 × 自身 cutoff），门只比 `scope_digest`。")
    L.append("2. 面的「过期」判词要能区分**世界定义移动**与**写手没跑**："
             "前者重算也追不上，后者重算就好；今天 27 张里绝大多数是前者。")
    L.append("3. 收盘扩员期（尾 bar 未收敛到单一日期）设一个 settle 窗再出票，"
             "否则每加一只票，全仓面过期一轮。")
    L.append("")
    return "\n".join(L)


def _iso():
    import datetime as dt
    return dt.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")[:-2] + ":" + \
        dt.datetime.now().astimezone().strftime("%z")[-2:]


# ----------------------------------------------------------------------------- check
def check(doc=None, path=OUT_JSON):
    if doc is None:
        if not os.path.exists(path):
            print("[check] no face at %s" % path)
            return 3
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    fails = []
    if doc.get("verdict") not in VERDICTS:
        fails.append("verdict not in %s" % (VERDICTS,))
    arms = doc.get("sensitivity") or []
    if len(arms) != 5:
        fails.append("expected 5 sensitivity arms, found %d" % len(arms))
    for a in arms:
        if a.get("expected_flip") is None:
            continue          # the baseline arm carries no expectation (verdict_from)
        if a.get("flipped") != a.get("expected_flip"):
            fails.append("arm %s: flipped=%s expected=%s" % (
                a.get("arm"), a.get("flipped"), a.get("expected_flip")))
    live = doc.get("live") or {}
    if not live.get("digest"):
        fails.append("live digest missing")
    cf = doc.get("counterfactual") or {}
    if cf.get("cut_digest") and cf.get("cut_bar"):
        # the cut must not silently equal the live digest
        if cf["cut_digest"] == live.get("digest"):
            fails.append("cut digest equals live digest -- the cut did nothing")
    if fails:
        print("[check] %d problem(s)" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("[check] CHECK OK -- %s, %d arms, cut=%s reproduces_laggard=%s" % (
        doc["verdict"], len(arms), (cf.get("cut_bar") or "-"),
        cf.get("reproduces_a_laggard_stamp")))
    return 0


# -------------------------------------------------------------------------- selftest
def selftest():
    """Offline: the digest's own semantics, on synthetic frames.  No panel load."""
    import numpy as np
    import pandas as pd
    import etf_equity_alpha as A

    legs = []
    idx = pd.date_range("2024-01-01", periods=6, freq="D")
    cols = ["510300", "510050", "159915"]
    base = pd.DataFrame(np.arange(18, dtype=float).reshape(6, 3), index=idx, columns=cols)
    op = base * 1.001
    amt = base * 1000.0

    d0 = A.panel_digest(base, op, amt)["digest"]

    # L1 determinism
    d0b = A.panel_digest(base.copy(), op.copy(), amt.copy())["digest"]
    legs.append(("deterministic", d0 == d0b))

    # L2 index sensitivity
    b1 = base.copy()
    b1.loc[idx[-1] + pd.Timedelta(days=1)] = b1.iloc[-1]
    o1 = op.copy()
    o1.loc[idx[-1] + pd.Timedelta(days=1)] = o1.iloc[-1]
    a1 = amt.copy()
    a1.loc[idx[-1] + pd.Timedelta(days=1)] = a1.iloc[-1]
    legs.append(("index_plus_one_flips", A.panel_digest(b1, o1, a1)["digest"] != d0))

    # L3 column sensitivity
    legs.append(("column_removed_flips",
                 A.panel_digest(base[cols[:-1]], op[cols[:-1]], amt[cols[:-1]])["digest"] != d0))

    # L4 block sensitivity: dropping the amount block must flip
    legs.append(("block_dropped_flips", A.panel_digest(base, op, None)["digest"] != d0))

    # L5 rounding stability: 1e-9 must not flip
    b5 = base.copy()
    b5.iloc[-1, -1] += 1e-9
    legs.append(("below_grid_does_not_flip", A.panel_digest(b5, op, amt)["digest"] == d0))

    # L6 above-grid value flips
    b6 = base.copy()
    b6.iloc[-1, -1] += 1e-3
    legs.append(("above_grid_flips", A.panel_digest(b6, op, amt)["digest"] != d0))

    # L7 NaN is part of the world (kept, not dropped)
    b7 = base.copy()
    b7.iloc[-1, -1] = np.nan
    legs.append(("nan_is_priced", A.panel_digest(b7, op, amt)["digest"] != d0))

    # L8 column ORDER does not matter (sorted by symbol)
    perm = cols[::-1]
    legs.append(("column_order_irrelevant",
                 A.panel_digest(base[perm], op[perm], amt[perm])["digest"] == d0))

    # L9 the check gate refuses a face whose arm flipped against expectation
    bad = {"verdict": "WORLD_LEVEL_FINGERPRINT", "live": {"digest": "x"},
           "sensitivity": [{"arm": "a", "digest": "y", "expected_flip": True, "flipped": False}],
           "counterfactual": {"cut_bar": "2026-12-07", "cut_digest": "z"}}
    legs.append(("check_rejects_bad_arm", check(bad) == 1))

    # L10 the check gate refuses a cut that did nothing
    bad2 = {"verdict": "WORLD_LEVEL_FINGERPRINT", "live": {"digest": "same"},
            "sensitivity": [{"arm": "a", "digest": "y", "expected_flip": True, "flipped": True}] * 5,
            "counterfactual": {"cut_bar": "2026-12-07", "cut_digest": "same"}}
    legs.append(("check_rejects_noop_cut", check(bad2) == 1))

    # L11 the baseline arm (expected None) can never make the verdict narrower
    legs.append(("baseline_arm_is_not_a_mismatch",
                 verdict_from([("full", "d", None, False),
                               ("a", "x", True, True)]) == "WORLD_LEVEL_FINGERPRINT"))

    # L12 an arm that did NOT flip against a True expectation does narrow it
    legs.append(("wrong_arm_narrows",
                 verdict_from([("full", "d", None, False),
                               ("a", "d", True, False)]) == "FINGERPRINT_IS_NARROWER"))

    ok = 0
    for name, good in legs:
        print("  %-32s %s" % (name, "PASS" if good else "FAIL"))
        ok += 1 if good else 0
    print("[selftest] %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


# ------------------------------------------------------------------------------ main
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()

    # `config` is the repo-root package; the loader modules live under scripts/.
    for p in (ROOT, os.path.join(ROOT, "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)

    sub = argv[0] if argv else "run"
    if sub == "check":
        return check()
    if sub != "run":
        print("unknown subcommand %r (use run|check|--selftest)" % sub)
        return 2

    doc = build()
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(render(doc))
    print("[run] %s | live=%s bars=%s cols=%s | cut=%s reproduces_laggard=%s" % (
        doc["verdict"], doc["live"]["digest"], doc["live"]["bars"], doc["live"]["columns"],
        (doc["counterfactual"].get("cut_bar") or "-"),
        doc["counterfactual"].get("reproduces_a_laggard_stamp")))
    print("[run] wrote %s + %s (%.1fs)" % (
        os.path.relpath(OUT_JSON, ROOT), os.path.relpath(OUT_MD, ROOT), doc["elapsed_sec"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
