"""What did the late monthly rebalance cost? (r2323 bm-c, dept: 研究+工程)

The CEO page prints `欠 1 次调仓` -- a count, with no money in it.  r2323 found the
cause the track face had been writing down for a month (the picks face reads
data/cache/p1c_local, a bm-b lane panel that was not on this machine) and rebuilt
that panel locally, which produced the missing 2026-11-02 list.  That leaves the
question the count never answered:

    the sleeve ran the OLD list through the month the rule would have rotated.
    What did those four weeks cost?

Both lists can be priced over the very same window, so the answer is a difference
of two measurements and nothing else:

  * window = [the NEW list's signal bar, panel cutoff] -- exactly the stretch the
    rotation should have held;
  * each list equal-weighted at its published weights, no cost applied (this is a
    readout of two published lists, not a backtest);
  * gap_pp = new - old.  Positive means the delay cost the sleeve money, negative
    means the old list happened to win and the delay was free.

Two clocks are printed side by side because they are not the same number and
collapsing them is how a readout becomes a lie:

  * signal bar -- the bar the frozen rule ranks on (2026-11-02).  The ranking only
    sees data up to this bar, so the STAR ordering is point-in-time;
  * reader entry -- the first bar strictly after the list's own `as_of`, i.e. the
    first bar on which a reader could have acted on it.  For a list published
    today that bar does not exist yet, so the forward clock has not started.

Therefore the [signal, cutoff] window is a COUNTERFACTUAL: it prices what the rule
would have handed over had the list been generated on time.  It is not forward
performance and the face says so in its own words (`counts_for_reader: false`).

Usage
    python scripts/divlowvol_rebalance_gap.py run        # derive + write both faces
    python scripts/divlowvol_rebalance_gap.py check      # re-derive, compare (rc3)
    python scripts/divlowvol_rebalance_gap.py selftest   # hermetic fixtures

Exit codes: 0 ok, 2 mechanism fault (panel/picks missing or not a pair), 3 drift.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import divlowvol_live_track as TRACK  # noqa: E402  single source of the walk

PICKS_DIR = os.path.join(ROOT, "results", "divlowvol_live")
PER = os.path.join(ROOT, "data", "astock_daily", "per")
OUT_JSON = os.path.join(ROOT, "results", "divlowvol_rebalance_gap.json")
OUT_MD = os.path.join(ROOT, "research", "DIVLOWVOL-REBALANCE-GAP.md")

FLAT_BAND_PP = 0.05      # below this the two lists are the same money on this window
ZERO = 1e-12


def _sha16(obj) -> str:
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


def picks_pair(picks_dir=PICKS_DIR):
    """The two most recent published lists that straddle a rotation, oldest first.

    Sorted by the file's own `as_of`, never by mtime: a regenerated older list
    must not be mistaken for a newer one (r1311 family).

    r2476: a publication can itself be superseded. The December rotation was
    published twice (as_of 12-01, then 12-02 off the SAME signal bar 12-01 after the
    panel was rebuilt), and the newer file names the replaced one in
    `superseded_publications`. Taking the two newest FILES then hands this face two
    publications of one rotation: its straddle gate refuses (`signal bar 12-01 is
    not after the previous list's as_of 12-01`) and the leg sits rc2 for a month
    with the delay unpriced -- which is the very hole r2323 opened it to measure.
    A superseded publication is not a list anyone held, so it is not a generation.
    """
    raw = []
    for path in glob.glob(os.path.join(picks_dir, "PICKS-*.json")):
        try:
            with io.open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if doc.get("as_of") and (doc.get("holdings") or doc.get("picks")):
            raw.append((doc["as_of"], path, doc))
    # A supersede record names the as_of it replaces; it only optionally carries that
    # file's sha16, so an unnamed hash means "whatever that day published", not "match
    # the empty string" (the first cut of this fix keyed on the pair and matched nothing).
    replaced_asof = set()
    replaced_pair = set()
    for _asof, _path, doc in raw:
        for sup in doc.get("superseded_publications") or []:
            if not (isinstance(sup, dict) and sup.get("as_of")):
                continue
            if sup.get("sha16"):
                replaced_pair.add((str(sup["as_of"]), str(sup["sha16"])))
            else:
                replaced_asof.add(str(sup["as_of"]))
    files = [t for t in raw
             if (str(t[0]), str(t[2].get("sha16") or "")) not in replaced_pair
             and str(t[0]) not in replaced_asof]
    files.sort(key=lambda t: t[0])
    if len(files) < 2:
        raise RuntimeError("need two published lists in %s, found %d"
                           % (picks_dir, len(files)))
    return files[-2], files[-1]


def measure_list(panel, dates, picks, entry, cutoff):
    """(equal-weight return, measured count, unbuyable codes) over one window."""
    holdings = picks.get("holdings") or picks.get("picks") or []
    total, used, missing = 0.0, 0, []
    for h in holdings:
        code = str(h.get("code"))
        weight = float(h.get("weight") or 0.0)
        _e, _x, ret = TRACK.measure_name(panel.get(code, {}), entry, cutoff, dates)
        if ret is None:
            missing.append(code)      # cash 0%: carried, counted, never dropped
            continue
        total += weight * ret
        used += 1
    return total, used, missing


def benchmark(panel, entry, cutoff):
    """Equal weight of every symbol priced on BOTH ends of the window."""
    rets = []
    for _code, bars in panel.items():
        p0 = bars.get(entry)
        p1 = bars.get(cutoff)
        if p0 and p1 and p0 > 0:
            rets.append(p1 / p0 - 1.0)
    return (sum(rets) / len(rets) if rets else None), len(rets)


def _mean_block(panel, dates, codes, entry, cutoff):
    """Descriptive only: what the swapped names did on the same window."""
    rows, missing = [], []
    for code in codes:
        _e, _x, ret = TRACK.measure_name(panel.get(code, {}), entry, cutoff, dates)
        if ret is None:
            missing.append(code)
            continue
        rows.append({"code": code, "ret_pct": round(ret * 100.0, 4)})
    mean = (sum(r["ret_pct"] for r in rows) / len(rows)) if rows else None
    return {"n": len(rows), "mean_ret_pct": (round(mean, 4) if mean is not None else None),
            "rows": sorted(rows, key=lambda r: r["code"]), "unpriced": sorted(missing)}


def verdict_token(gap_pp, sessions=None):
    """Name the state before naming the money.

    A rotation priced on its own signal bar has one bar and no holding interval:
    both lists "earn" 0.00% by construction, and calling that DELAY_FLAT_PP tells
    the reader the delay was free when nothing has been held yet (r2386: the
    2026-12-01 rotation printed exactly that sentence).
    """
    if sessions is not None and sessions < 2:
        return "WINDOW_NOT_OPEN"
    if gap_pp is None:
        return "UNMEASURABLE"
    if abs(gap_pp) <= FLAT_BAND_PP:
        return "DELAY_FLAT_PP"
    return "DELAY_COST_PP" if gap_pp > 0 else "DELAY_GAIN_PP"


def _inputs_signature(per_dir, picks_dir):
    """Content-derived staleness key -- no mtimes, no byte hashes of the panel.

    A mtime or byte fingerprint of a 5,221-file board breaks on every checkout and
    on every rebase (r1311), so the key has to be something the data itself says:
    the newest bar any symbol prints, plus how many symbols there are.  A landed
    bar moves the first, a new listing moves the second, and neither moves when
    the same bytes are re-checked out on another machine.
    """
    files = glob.glob(os.path.join(per_dir, "*.csv"))
    last_bar = ""
    for path in files:
        try:
            with open(path, "rb") as fh:
                try:
                    fh.seek(-400, os.SEEK_END)
                except OSError:
                    fh.seek(0)
                tail = fh.read().decode("utf-8", "replace").strip().splitlines()
        except OSError:
            continue
        if tail:
            day = tail[-1].split(",")[0]
            if day > last_bar:
                last_bar = day
    picks = {}
    for path in glob.glob(os.path.join(picks_dir, "PICKS-*.json")):
        try:
            with io.open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if doc.get("as_of"):
            picks[doc["as_of"]] = doc.get("sha16") or _sha16(doc)
    return {"per": {"n": len(files), "last_bar": last_bar or None},
            "picks": {"n": len(picks), "as_of": sorted(picks),
                      "sha16": {k: picks[k] for k in sorted(picks)}}}


def build(picks_dir=PICKS_DIR, per_dir=PER):
    panel = TRACK.load_panel(per_dir)
    if not panel:
        raise RuntimeError("PANEL_MISSING: %s has no readable symbol csv" % per_dir)
    dates = TRACK.window_dates(panel)
    cutoff = dates[-1]

    (_prev_asof, _prev_path, prev), (_cur_asof, cur_path, cur) = picks_pair(picks_dir)
    signal = cur.get("entry_date")
    if not signal:
        raise RuntimeError("the newer list carries no entry_date (signal bar)")
    if signal > cutoff:
        raise RuntimeError("signal bar %s is after the panel cutoff %s" % (signal, cutoff))
    if signal <= prev["as_of"]:
        raise RuntimeError(
            "the newer list's signal bar %s is not after the previous list's as_of %s "
            "-- these two lists do not straddle a rotation" % (signal, prev["as_of"]))

    new_ret, new_n, new_missing = measure_list(panel, dates, cur, signal, cutoff)
    old_ret, old_n, old_missing = measure_list(panel, dates, prev, signal, cutoff)
    bench_ret, bench_n = benchmark(panel, signal, cutoff)
    gap_pp = round((new_ret - old_ret) * 100.0, 4)

    turnover = cur.get("turnover") or {}
    added = sorted(str(c) for c in (turnover.get("added") or []))
    removed = sorted(str(c) for c in (turnover.get("removed") or []))
    reader_entry = TRACK.entry_bar_after(cur["as_of"], dates)
    sessions = len([d for d in dates if signal <= d <= cutoff])

    face = {
        "face": "DIVLOWVOL-REBALANCE-GAP",
        "status": "RESEARCH_READOUT_ZERO_JUDGED_CLAIMS",
        "evidence_cutoff": cutoff,
        "question": "月度换仓拖了，代价是多少（新旧两张名单在同一个窗口上比）",
        "window": {
            "start": signal,
            "end": cutoff,
            "sessions": sessions,
            "open": sessions >= 2,
            "why_this_window": "规则在这个 bar 发射新一代名单，延后期间旧名单继续持有",
            "counts_for_reader": False,
            "why_not_forward": (
                "新一代名单是今天才生成的；[signal, cutoff] 这段它并不存在于读者手里，"
                "所以这段是「准时换仓会怎样」的反事实，不是前向实绩"),
        },
        "previous_list": {"as_of": prev["as_of"], "signal_bar": prev.get("entry_date"),
                          "n_holdings": len(prev.get("holdings") or prev.get("picks") or []),
                          "ret_pct": round(old_ret * 100.0, 4), "n_measured": old_n,
                          "unbuyable": sorted(old_missing)},
        "new_list": {"as_of": cur["as_of"], "signal_bar": signal,
                     "n_holdings": len(cur.get("holdings") or cur.get("picks") or []),
                     "ret_pct": round(new_ret * 100.0, 4), "n_measured": new_n,
                     "unbuyable": sorted(new_missing),
                     "published_entry_for_reader": reader_entry,
                     "source": (os.path.relpath(cur_path, ROOT)
                                if os.path.abspath(cur_path).startswith(
                                    os.path.abspath(ROOT) + os.sep)
                                else cur_path),
                     "sha16": cur.get("sha16")},
        "gap_pp": gap_pp,
        "verdict": verdict_token(gap_pp, sessions),
        "benchmark": {"what": "equal weight of every symbol with a bar on both ends",
                      "n": bench_n,
                      "ret_pct": (round(bench_ret * 100.0, 4) if bench_ret is not None else None)},
        "new_excess_pp": (round((new_ret - bench_ret) * 100.0, 4)
                          if bench_ret is not None else None),
        "old_excess_pp": (round((old_ret - bench_ret) * 100.0, 4)
                          if bench_ret is not None else None),
        "swapped": {
            "n_changed": turnover.get("n_changed"),
            "one_way_turnover": turnover.get("one_way_turnover"),
            "added": _mean_block(panel, dates, added, signal, cutoff),
            "removed": _mean_block(panel, dates, removed, signal, cutoff),
        },
        "caliber": {
            "panel": "data/astock_daily/per (sina qfq -- dividends embedded in the return)",
            "window": "signal bar of the newer list .. panel cutoff, same bars for both lists",
            "weights": "as published, equal weight, unbuyable names carried as cash 0%",
            "cost": "none applied (readout of two published lists, not a backtest)",
            "timing": "the rule ranks on the signal bar only; no data after it enters the order",
        },
        "why": (
            "CEO 页只印「欠 1 次调仓」这个计数，不印钱。两张名单可以在同一个窗口上各算一次，"
            "差值就是这段延误的价码；正=延误让这本书少赚，负=旧名单恰好赢了、延误是免费的"),
        "inputs": _inputs_signature(per_dir, picks_dir),
    }
    face["sha16"] = _sha16({k: v for k, v in face.items() if k != "sha16"})
    return face, dates


def render_md(face):
    w = face["window"]
    new, old, bench = face["new_list"], face["previous_list"], face["benchmark"]
    gap = face["gap_pp"]
    swapped = face["swapped"]
    if face["verdict"] == "WINDOW_NOT_OPEN":
        # One bar, no holding interval: both lists "earn" 0.00% by construction.
        # Printing that as a comparison would answer a question nobody asked.
        return "\n".join([
            "# 换仓拖了，代价是多少 · %s" % face["evidence_cutoff"],
            "",
            "> 机械读数（零判据零记账）· **窗口还没开**：窗口 **%s → %s**（%d 个交易日）"
            % (w["start"], w["end"], w["sessions"]),
            "",
            "## 一句话",
            "",
            "- 新一代名单的发射 bar（**%s**）就是面板最后一根 bar：两张名单只落在同一根 bar 上，"
            "各自「赚 0.00%%」是定义出来的，不是走平。**这不是「延误免费」，是还没到能算的时候**——"
            "下一根 bar 落地后这一页自动开始读数。" % w["start"],
            "",
            "## 两张名单（等下一根 bar 才可比）",
            "",
            "| | 旧名单（%s 发布） | 新名单（%s 发布） |" % (old["as_of"], new["as_of"]),
            "|---|---|---|",
            "| 规则发射 bar | %s | **%s** |" % (old["signal_bar"], new["signal_bar"]),
            "| 持仓数 | %d | %d |" % (old["n_holdings"], new["n_holdings"]),
            "| 这段收益 | — | **—** |",
            "",
            "## 口径（读数字前先读这段）",
            "",
            "- `window`：新名单发射 bar .. 面板截止 bar；窗口少于 2 根就判 WINDOW_NOT_OPEN。",
            "- 两张名单的换手与持仓已落盘（见 `results/divlowvol_live/PICKS-%s.json`），"
            "但持有期收益要等下一根 bar。" % new["as_of"],
            "",
            "出处：`results/divlowvol_rebalance_gap.json`（本页由 `scripts/divlowvol_rebalance_gap.py run` 生成）。",
            "",
        ])
    lines = [
        "# 换仓拖了，代价是多少 · %s" % face["evidence_cutoff"],
        "",
        "> 两张已发布名单在同一窗口上的机械对比（零判据零记账）· "
        "窗口 **%s → %s**（%d 个交易日）" % (w["start"], w["end"], w["sessions"]),
        "",
        "## 一句话",
        "",
    ]
    if face["verdict"] == "DELAY_COST_PP":
        lines.append("- 这段延误让这本书**少赚 %.2fpp**：同一窗口里新名单 **%+.2f%%**、"
                     "旧名单 **%+.2f%%**。" % (abs(gap), new["ret_pct"], old["ret_pct"]))
    elif face["verdict"] == "DELAY_GAIN_PP":
        lines.append("- 这段延误**没有代价**：同一窗口里旧名单 **%+.2f%%** 反而跑赢新名单 "
                     "**%+.2f%%**（差 %.2fpp）。"
                     % (old["ret_pct"], new["ret_pct"], abs(gap)))
    elif face["verdict"] == "DELAY_FLAT_PP":
        lines.append("- 两张名单在这段赚得一样（差 %.2fpp，落在 %.2fpp 的尺子噪声内）。"
                     % (abs(gap), FLAT_BAND_PP))
    else:
        lines.append("- 量不出来（面板或名单缺件）。")
    lines += [
        "",
        "## 两张名单，同一个窗口",
        "",
        "| | 旧名单（%s 发布） | 新名单（%s 发布） |" % (old["as_of"], new["as_of"]),
        "|---|---|---|",
        "| 规则发射 bar | %s | **%s** |" % (old["signal_bar"], new["signal_bar"]),
        "| 持仓数 | %d | %d |" % (old["n_holdings"], new["n_holdings"]),
        "| 这段收益 | %+.2f%% | **%+.2f%%** |" % (old["ret_pct"], new["ret_pct"]),
        "| 同一窗口超额（vs 全市场等权 %+.2f%%，%d 只） | %+.2fpp | **%+.2fpp** |"
        % (bench["ret_pct"], bench["n"], face["old_excess_pp"], face["new_excess_pp"]),
        "",
        "## 换了什么（换入 %d / 换出 %d，单边换手 %s）"
        % (swapped["added"]["n"], swapped["removed"]["n"],
           ("%.1f%%" % (swapped["one_way_turnover"] * 100.0))
           if swapped["one_way_turnover"] is not None else "—"),
        "",
        "- 换入 %d 只，这段平均 **%s**：%s"
        % (swapped["added"]["n"],
           ("%+.2f%%" % swapped["added"]["mean_ret_pct"])
           if swapped["added"]["mean_ret_pct"] is not None else "无价",
           "、".join("%s %+.2f%%" % (r["code"], r["ret_pct"]) for r in swapped["added"]["rows"]) or "—"),
        "- 换出 %d 只，这段平均 **%s**：%s"
        % (swapped["removed"]["n"],
           ("%+.2f%%" % swapped["removed"]["mean_ret_pct"])
           if swapped["removed"]["mean_ret_pct"] is not None else "无价",
           "、".join("%s %+.2f%%" % (r["code"], r["ret_pct"]) for r in swapped["removed"]["rows"]) or "—"),
        "",
        "## 两个时钟（不要合成一个）",
        "",
        "- **规则发射 bar = %s**：冻结规则只看到这一天（含）之前的数据，排序本身没有前视。"
        % new["signal_bar"],
        "- **读者能进场的 bar = %s**：名单是今天才落盘的，所以按「名单公布后的第一根 bar」"
        "口径，前向时钟还没开始%s。"
        % (new["published_entry_for_reader"] or "（面板尾部，尚未出现）",
           "" if new["published_entry_for_reader"] else "，今天这张表里的钱一分都不属于读者"),
        "- 结论：上表算的是**「准时换仓会怎样」的反事实**（`counts_for_reader: false`），"
        "不是前向实绩；前向实绩从读者进场 bar 起另行起算。",
        "",
        "## 口径（读数字前先读这段）",
        "",
    ]
    for key, val in face["caliber"].items():
        lines.append("- `%s`：%s" % (key, val))
    lines += [
        "",
        "- 零收益宣称：本件是研究读数，不构成投资建议；自动实盘开闸仍须月界窗 + CEO 唯一门。",
        "",
        "出处：`results/divlowvol_rebalance_gap.json`（本页由 `scripts/divlowvol_rebalance_gap.py run` 生成；"
        "`check` 子命令会重推这段算术并逐位对账）。",
        "",
    ]
    return "\n".join(lines)


def write_outputs(face, out_json=None, out_md=None):
    out_json = out_json or OUT_JSON
    out_md = out_md or OUT_MD
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    os.makedirs(os.path.dirname(out_md), exist_ok=True)
    with io.open(out_md, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_md(face) + "\n")
    return out_json, out_md


def _payload(face):
    drop = {"sha16"}
    return json.dumps({k: v for k, v in face.items() if k not in drop},
                      ensure_ascii=False, sort_keys=True)


def _tamper_report(published):
    """Self-consistency of the published face, no panel needed.

    Three things must hold in the published bytes alone: the sha of the content,
    the arithmetic of the gap, and the token that names it.  A hand-edited digit
    breaks all three, so this is the negative control -- and it is free.
    """
    problems = []
    body = {k: v for k, v in published.items() if k != "sha16"}
    if published.get("sha16") != _sha16(body):
        problems.append("sha16 does not match the content")
    try:
        new_ret = published["new_list"]["ret_pct"]
        old_ret = published["previous_list"]["ret_pct"]
        gap = published["gap_pp"]
    except (KeyError, TypeError):
        problems.append("payload lacks new/old/gap")
        return problems
    if abs((new_ret - old_ret) - gap) > 5e-4:
        problems.append("gap %r != new-old %r" % (gap, new_ret - old_ret))
    window = published.get("window") or {}
    if published.get("verdict") != verdict_token(gap, window.get("sessions")):
        problems.append("verdict %r does not name the gap %r on a %r-session window"
                        % (published.get("verdict"), gap, window.get("sessions")))
    if window.get("end") != published.get("evidence_cutoff"):
        problems.append("window end %r != evidence_cutoff %r"
                        % (window.get("end"), published.get("evidence_cutoff")))
    return problems


def cmd_check(derived=None, published_path=None, per_dir=None, picks_dir=None):
    """STALE when an input moved (repair = run); CHECK FAILED when the bytes lie.

    The two are different sentences on purpose (r1934): the chain pays a rebuild
    only for STALE, and a tampered number must not look like a stale board.
    """
    published_path = published_path or OUT_JSON
    per_dir = per_dir or PER
    picks_dir = picks_dir or PICKS_DIR
    try:
        with io.open(published_path, encoding="utf-8") as fh:
            published = json.load(fh)
    except (OSError, ValueError):
        print("STALE face missing or unreadable: %s -- run 'run' to publish it"
              % published_path)
        return 3
    if derived is not None:
        if published.get("evidence_cutoff") != derived["evidence_cutoff"]:
            print("STALE panel moved: published cutoff %r, derived %r"
                  % (published.get("evidence_cutoff"), derived["evidence_cutoff"]))
            return 3
        if published.get("sha16") != derived.get("sha16"):
            print("STALE the published face is not the one this code derives")
            return 3
        print("CHECK_OK (deep) gap %+.2fpp %s" % (published["gap_pp"], published["verdict"]))
        return 0
    live = _inputs_signature(per_dir, picks_dir)
    was = published.get("inputs") or {}
    for side in ("per", "picks"):
        if (was.get(side) or {}) != live[side]:
            print("STALE %s moved since this face was derived: was %r, now %r -- "
                  "run 'run' to refresh" % (side, was.get(side), live[side]))
            return 3
    problems = _tamper_report(published)
    if problems:
        print("CHECK FAILED " + "; ".join(problems))
        return 3
    print("CHECK_OK gap %+.2fpp %s window %s..%s"
          % (published["gap_pp"], published["verdict"],
             published["window"]["start"], published["window"]["end"]))
    return 0


def _write_fixture(tmp):
    """Two lists straddling one rotation, priced from a series we control."""
    per = os.path.join(tmp, "per")
    os.makedirs(per)
    dates = ["2026-09-30", "2026-10-01", "2026-10-19", "2026-10-20",
             "2026-11-02", "2026-11-03", "2026-11-27"]
    # OLD list: A +10%, B -20% over 11-02..11-27.  NEW list: A +10%, C +50%.
    series = {"A": (100.0, 110.0), "B": (100.0, 80.0), "C": (100.0, 150.0),
              "D": (100.0, 105.0)}
    for code, (p0, p1) in series.items():
        rows = []
        for i, d in enumerate(dates):
            if code == "C" and d < "2026-10-20":
                continue          # listed after the old list was published
            px = p0 + (p1 - p0) * (i / (len(dates) - 1))
            rows.append("%s,%.4f,%.4f,%.4f,%.4f,1,1,1,0.1" % (d, px, px, px, px))
        with io.open(os.path.join(per, code + ".csv"), "w", encoding="utf-8",
                     newline="\n") as fh:
            fh.write("date,open,high,low,close,volume,amount,outstanding_share,turnover\n")
            fh.write("\n".join(rows) + "\n")

    def dump(name, doc):
        path = os.path.join(tmp, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(doc, ensure_ascii=False))
        return path

    picks_dir = os.path.join(tmp, "picks")
    os.makedirs(picks_dir)
    dump(os.path.join("picks", "PICKS-2026-10-19.json"), {
        "as_of": "2026-10-19", "entry_date": "2026-10-01",
        "holdings": [{"code": "A", "weight": 0.5}, {"code": "B", "weight": 0.5}]})
    dump(os.path.join("picks", "PICKS-2026-11-27.json"), {
        "as_of": "2026-11-27", "entry_date": "2026-11-02", "sha16": "fixture",
        "holdings": [{"code": "A", "weight": 0.5}, {"code": "C", "weight": 0.5}],
        "turnover": {"added": ["C"], "removed": ["B"], "n_changed": 2,
                     "one_way_turnover": 0.5}})
    return per, picks_dir, series, dates


def _selftest():
    import shutil
    import tempfile

    tmp = tempfile.mkdtemp(prefix="dlrg_")
    legs, failed = [], 0

    def leg(name, cond, detail=""):
        nonlocal failed
        leg.t += 1
        if cond:
            legs.append("%d/%d PASS %s" % (leg.t, leg.t, name))
        else:
            failed += 1
            legs.append("%d FAIL %s %s" % (leg.t, name, detail))
    leg.t = 0

    global OUT_JSON
    keep_out = OUT_JSON
    try:
        per, picks_dir, series, dates = _write_fixture(tmp)
        face, _dates = build(picks_dir, per)

        def px(code, i):
            p0, p1 = series[code]
            return p0 + (p1 - p0) * (i / (len(dates) - 1))

        i_start = dates.index("2026-11-02")
        i_end = len(dates) - 1
        exp_a = px("A", i_end) / px("A", i_start) - 1.0
        exp_b = px("B", i_end) / px("B", i_start) - 1.0
        exp_c = px("C", i_end) / px("C", i_start) - 1.0
        exp_old = 0.5 * exp_a + 0.5 * exp_b
        exp_new = 0.5 * exp_a + 0.5 * exp_c
        exp_gap = (exp_new - exp_old) * 100.0

        leg("window starts at the NEW list's signal bar, not at its as_of",
            face["window"]["start"] == "2026-11-02" and face["window"]["end"] == "2026-11-27",
            face["window"])
        leg("old list return is the fixture arithmetic",
            abs(face["previous_list"]["ret_pct"] - exp_old * 100.0) < 5e-4,
            (face["previous_list"]["ret_pct"], exp_old * 100.0))
        leg("new list return is the fixture arithmetic",
            abs(face["new_list"]["ret_pct"] - exp_new * 100.0) < 5e-4,
            (face["new_list"]["ret_pct"], exp_new * 100.0))
        leg("gap is new minus old on the same bars",
            abs(face["gap_pp"] - exp_gap) < 5e-4, (face["gap_pp"], exp_gap))
        leg("verdict token follows the sign of the gap",
            face["verdict"] == ("DELAY_COST_PP" if exp_gap > FLAT_BAND_PP else "DELAY_GAIN_PP"),
            face["verdict"])
        leg("a list that will not trade this window is named, not dropped",
            face["swapped"]["added"]["n"] == 1 and face["swapped"]["removed"]["n"] == 1,
            face["swapped"])
        leg("benchmark counts only symbols priced on both ends",
            face["benchmark"]["n"] == len(series), face["benchmark"])
        leg("the reader's entry bar is strictly after the new list's as_of",
            face["new_list"]["published_entry_for_reader"] is None,  # panel ends at as_of
            face["new_list"]["published_entry_for_reader"])
        leg("the face refuses to call that window forward performance",
            face["window"]["counts_for_reader"] is False
            and "反事实" in face["window"]["why_not_forward"], face["window"])
        leg("the page prints both clocks and the counterfactual warning",
            "两个时钟" in render_md(face) and "反事实" in render_md(face))

        out_json = os.path.join(tmp, "gap.json")
        out_md = os.path.join(tmp, "gap.md")
        write_outputs(face, out_json, out_md)
        leg("--check passes on the face just written",
            cmd_check(None, out_json, per, picks_dir) == 0)
        leg("--check (deep) also passes right after a derive",
            cmd_check(face, out_json, per, picks_dir) == 0)

        with io.open(out_json, encoding="utf-8") as fh:
            tampered = json.load(fh)
        tampered["gap_pp"] = round(tampered["gap_pp"] + 0.01, 4)
        with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(tampered, ensure_ascii=False, indent=1, sort_keys=True))
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_check(None, out_json, per, picks_dir)
        leg("an edited number is CHECK FAILED, and does not claim staleness",
            rc == 3 and "CHECK FAILED" in buf.getvalue() and "STALE" not in buf.getvalue(),
            buf.getvalue())

        with io.open(out_json, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(face, ensure_ascii=False, indent=1, sort_keys=True))
        # a landed bar on the panel is STALE (repairable), never a defect
        with io.open(os.path.join(per, "A.csv"), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("2026-11-30,110.0000,110.0000,110.0000,110.0000,1,1,1,0.1\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_check(None, out_json, per, picks_dir)
        leg("a moved panel speaks STALE (repairable) rather than a defect",
            rc == 3 and "STALE" in buf.getvalue() and "CHECK FAILED" not in buf.getvalue(),
            buf.getvalue())
        # and the deep check agrees that the published numbers are now behind the panel
        stale_deep = dict(face)
        stale_deep["evidence_cutoff"] = "2026-11-30"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cmd_check(stale_deep, out_json, per, picks_dir)
        leg("the deep check calls a moved cutoff STALE too",
            rc == 3 and "STALE" in buf.getvalue(), buf.getvalue())

        # a list pair that does not straddle a rotation must be refused, not guessed
        bad_dir = os.path.join(tmp, "bad")
        os.makedirs(bad_dir)
        for name, doc in (("PICKS-2026-10-19.json",
                           {"as_of": "2026-10-19", "entry_date": "2026-10-01",
                            "holdings": [{"code": "A", "weight": 1.0}]}),
                          ("PICKS-2026-10-20.json",
                           {"as_of": "2026-10-20", "entry_date": "2026-10-01",
                            "holdings": [{"code": "B", "weight": 1.0}]})):
            with io.open(os.path.join(bad_dir, name), "w", encoding="utf-8",
                         newline="\n") as fh:
                fh.write(json.dumps(doc))
        try:
            build(bad_dir, per)
            ok = False
        except RuntimeError as exc:
            ok = "not after the previous list" in str(exc)
        leg("two lists on the same rotation are refused (no invented rotation)",
            ok)

        # r2476: a publication can be superseded. The December rotation was published
        # twice off ONE signal bar (as_of 12-01, then 12-02 after the panel was rebuilt)
        # and the newer file names the replaced one. Taking the two newest FILES then
        # hands the gate two publications of one generation, it refuses, and the delay
        # goes unpriced for as long as the duplicate sits there (bm-c 2026-12-04: rc2
        # with the December list already on disk). A superseded publication is not a
        # list anyone held, so it must not count as the previous generation.
        sup_dir = os.path.join(tmp, "superseded")
        os.makedirs(sup_dir)
        for name, doc in (
                ("PICKS-2026-10-19.json",
                 {"as_of": "2026-10-19", "entry_date": "2026-10-01",
                  "holdings": [{"code": "A", "weight": 0.5},
                               {"code": "B", "weight": 0.5}]}),
                ("PICKS-2026-11-27.json",
                 {"as_of": "2026-11-27", "entry_date": "2026-11-30",
                  "holdings": [{"code": "A", "weight": 0.5},
                               {"code": "B", "weight": 0.5}]}),
                ("PICKS-2026-12-01.json",
                 {"as_of": "2026-12-01", "entry_date": "2026-11-30",
                  "holdings": [{"code": "A", "weight": 1.0}]}),
                ("PICKS-2026-12-02.json",
                 {"as_of": "2026-12-02", "entry_date": "2026-11-30",
                  "holdings": [{"code": "C", "weight": 1.0}],
                  "superseded_publications": [{"as_of": "2026-12-01"}]})):
            with io.open(os.path.join(sup_dir, name), "w", encoding="utf-8",
                         newline="\n") as fh:
                fh.write(json.dumps(doc))
        _pa, _pb = picks_pair(sup_dir)
        leg("a superseded publication is not the previous generation",
            _pa[0] == "2026-11-27" and _pb[0] == "2026-12-02", (_pa[0], _pb[0]))
        leg("and the pair it hands over really straddles a rotation",
            _pb[2]["entry_date"] > _pa[2]["as_of"],
            (_pa[2]["as_of"], _pb[2]["entry_date"]))

        # r2386: a rotation priced on its own signal bar has no window yet, and
        # "both lists earned 0.00%" must not be printed as "the delay was free".
        open_dir = os.path.join(tmp, "open0")
        os.makedirs(open_dir)
        for name, doc in (("PICKS-2026-10-19.json",
                           {"as_of": "2026-10-19", "entry_date": "2026-10-01",
                            "holdings": [{"code": "A", "weight": 0.5},
                                         {"code": "B", "weight": 0.5}]}),
                          ("PICKS-2026-11-30.json",
                           {"as_of": "2026-11-30", "entry_date": "2026-11-30",
                            "holdings": [{"code": "A", "weight": 1.0}]})):
            with io.open(os.path.join(open_dir, name), "w", encoding="utf-8",
                         newline="\n") as fh:
                fh.write(json.dumps(doc))
        of, _od = build(open_dir, per)
        page = render_md(of)
        leg("a one-bar window is named WINDOW_NOT_OPEN, not DELAY_FLAT_PP",
            of["verdict"] == "WINDOW_NOT_OPEN" and of["window"]["open"] is False,
            (of["verdict"], of["window"]))
        leg("the not-open page prints no comparison row and says so in words",
            ("窗口还没开" in page) and ("这段收益 | — |" in page)
            and ("+0.00" not in page) and ("延误的价码" not in page), page[:120])
    finally:
        OUT_JSON = keep_out
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n".join(legs))
    print("selftest %d/%d %s" % (leg.t - failed, leg.t, "PASS" if not failed else "FAIL"))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--picks-dir", default=PICKS_DIR)
    ap.add_argument("--per", default=PER)
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return _selftest()
    if a.cmd == "check":
        # cheap probe only: a settled face costs a stat walk, not a 2-minute rebuild
        return cmd_check(None, None, a.per, a.picks_dir)
    try:
        face, _dates = build(a.picks_dir, a.per)
    except (OSError, RuntimeError, ValueError) as exc:
        print("MECHANISM_FAULT %s" % exc)
        return 2
    out_json, out_md = write_outputs(face)
    print(json.dumps({"face": face["face"], "verdict": face["verdict"],
                      "window": face["window"]["start"] + ".." + face["window"]["end"],
                      "old_ret_pct": face["previous_list"]["ret_pct"],
                      "new_ret_pct": face["new_list"]["ret_pct"],
                      "gap_pp": face["gap_pp"],
                      "json": os.path.relpath(out_json, ROOT),
                      "md": os.path.relpath(out_md, ROOT)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
