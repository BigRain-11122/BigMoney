"""Panel jump nature census: 每一根单日 >35% 的跳变，到底是公司行为还是脏数据。

为什么有这件
------------
``scripts/panel_price_flip_census.py`` 已经把「跳了又跳回」数清楚了（r2048 的
正法），但它只认两种形态：flip pair（回跳）与 split_rebase（1:10 指纹）。
r2489 抽检时发现真正的分类问题是另一种：**单向、永久留新刻度**的跳变有 190 根，
其中 84 根是整数比拆分、102 根是非整数比份额折算、只有 4 根是「离开刻度又回来」
的采集缺陷。这个分类从没有人机械做过——所以读者读到 ``flips_repaired: 169``
会以为面板很脏，或反过来以为全干净。

本件只回答一个问题：**这根跳变，让「持有它」的回测少算了多少、该不该修**。

决定性证据：同一行的成交均价
----------------------------
``amount / volume`` 是当日真实成交均价，与 ``close`` 是两个独立字段。
* 收盘价跳到新刻度、且**成交均价也停在同一个新刻度** → 市场真的按新价成交，
  这是份额拆分/折算（公司行为），价格序列本身是对的，错的只是「那一根被算成
  收益」。
* 收盘价跳了、**成交均价没动** → 只有收盘价被换过口径，是数据变换缺陷。
* 两者都动、但两侧价位在 60 根内回到旧刻度 → 刻度缺陷（离开又回来）。

判定树（写死，不按结果调；第一个命中的就是判词）
------------------------------------------------
1. ``SUSPENSION_RESUME``：与前一根 bar 的日期间隔 ≥15 自然日。复牌首日是真实
   市场跳空（停牌期间的价格发现），不是数据问题。
2. ``TICK_DEFECT``：跳后 60 根内价格回到跳前刻度（±12%）而当时又明显偏离新
   刻度（>35%）。「离开又回来」——价格面被翻过来，必须修。这一条排在均价证据
   之前：真实的拆分/折算价格会永远留在新刻度上，回来本身就是缺陷的硬证据。
3. ``SPLIT_INTEGER`` / ``RESTATE_PERMANENT``：成交均价与收盘价同步跳（相对差
   ≤12%）。整数比（1/k 或 k，k∈{2,3,4,5,6,8,10,15,20,25,50}，容差 0.6%）叫
   拆分，否则叫份额折算。
4. ``CLOSE_ONLY_DEFECT``：成交均价没跳（比在 1±8%），只有收盘价跳了。
5. ``TRANSIENT_UNRESOLVED``：都不命中，如实标未解释（禁止默认当脏或当干净）。

口径
----
* 门槛 35%：A 股/ETF 涨跌幅上限 ±10%~±20%，35% 留了余量。
* 双份文件按 6 位代码归并（r2491：``data/daily`` 有 48 对裸名/前缀名孪生，
  裸名只从 2020 起）。同票只判一次，取 bar 最多的那份；另一份只用来交叉核对
  「同一跳变是否两份都在」（都在=源问题，只在一份=单文件问题）。
* 只读：不改任何面板、不改任何判词、不写 results 之外的任何面。

用法
----
    python scripts/panel_jump_nature_census.py run
    python scripts/panel_jump_nature_census.py check
    python scripts/panel_jump_nature_census.py selftest
"""

from __future__ import annotations

import csv
import datetime as _dt
import io
import json
import os
import statistics
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY = os.path.join(ROOT, "data", "daily")
OUT_JSON = os.path.join(ROOT, "results", "panel_jump_nature_census.json")

JUMP_THRESHOLD = 0.35
INT_RATIOS = (2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 50)
INT_TOL = 0.006
AVG_SYNC_TOL = 0.12
AVG_FLAT_TOL = 0.08
RECOVER_TOL = 0.12
RECOVER_LOOKAHEAD = 60
RECOVER_DIVERGE = 0.35
GAP_DAYS = 15
WINDOW = 20

COMPANY_ACTION = ("SPLIT_INTEGER", "RESTATE_PERMANENT", "SUSPENSION_RESUME")
DEFECT = ("TICK_DEFECT", "CLOSE_ONLY_DEFECT")
ROUNDTRIP = ("LEVEL_ROUNDTRIP",)
UNKNOWN = ("TRANSIENT_UNRESOLVED",)

# 同一只票的两根跳变互为倒数（1:k 后接 k:1），且相隔 ≥30 自然日：
# 那不是拆分，是价格水平被整体换过一次口径又换回来。收益口径能修（把两根
# 记 0%），但中间那段的**绝对价格**是错的（r2492 实弹 sh511030：2019-2021
# 约 100 元、2022-2025 约 10 元、2026 起又回到 106 元，中间四年的价格水平
# 差了 10 倍）。任何按「每份多少钱」算仓位的消费面都会错 10 倍。
ROUNDTRIP_TOL = 0.05
ROUNDTRIP_MIN_DAYS = 30


# ---------------------------------------------------------------- reading


def canonical_code(fname: str) -> Optional[str]:
    stem = fname[:-4] if fname.lower().endswith(".csv") else fname
    if len(stem) == 6 and stem.isdigit():
        return stem
    if len(stem) == 8 and stem[:2].lower() in ("sh", "sz") and stem[2:].isdigit():
        return stem[2:]
    return None


def read_series(path: str) -> List[Tuple[str, float, float, float]]:
    rows: List[Tuple[str, float, float, float]] = []
    with io.open(path, "r", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        for row in rd:
            try:
                d = (row.get("date") or "").strip()
                c = float(row.get("close") or "")
                v = float(row.get("volume") or 0.0)
                a = float(row.get("amount") or 0.0)
            except (TypeError, ValueError):
                continue
            if d and c > 0:
                rows.append((d, c, v, a))
    rows.sort(key=lambda x: x[0])
    return rows


def _days_between(a: str, b: str) -> int:
    try:
        da = _dt.date.fromisoformat(a)
        db = _dt.date.fromisoformat(b)
    except ValueError:
        return 0
    return abs((db - da).days)


def _avg_price(row: Tuple[str, float, float, float]) -> Optional[float]:
    v, a = row[2], row[3]
    if v > 0 and a > 0:
        return a / v
    return None


# ---------------------------------------------------------------- judging


def _median(xs: Sequence[float]) -> Optional[float]:
    return statistics.median(xs) if xs else None


def _int_ratio_match(ratio: float) -> Optional[str]:
    for k in INT_RATIOS:
        if abs(ratio - 1.0 / k) / (1.0 / k) <= INT_TOL:
            return "1:%d" % k
        if abs(ratio - float(k)) / float(k) <= INT_TOL:
            return "%d:1" % k
    return None


def classify(series: Sequence[Tuple[str, float, float, float]], i: int) -> Optional[Dict[str, object]]:
    """Classify the jump at bar index i (>=1). None if it is not a jump."""
    prev_c = series[i - 1][1]
    cur_c = series[i][1]
    if prev_c <= 0:
        return None
    ratio = cur_c / prev_c
    ret = ratio - 1.0
    if abs(ret) <= JUMP_THRESHOLD:
        return None

    n = len(series)
    closes = [x[1] for x in series]
    vols = [x[2] for x in series]
    pre = closes[max(0, i - WINDOW):i]
    post = closes[i:min(n, i + WINDOW)]
    pre_med = _median(pre)
    post_med = _median(post)
    level_ratio = (post_med / pre_med) if (pre_med and post_med) else None
    base_vol = _median(vols[max(0, i - WINDOW):i])
    vol_ratio = (vols[i] / base_vol) if (base_vol and vols[i] > 0) else None
    gap = _days_between(series[i - 1][0], series[i][0])

    # 同一行的成交均价——与 close 独立的第二份价格证据
    ap = _avg_price(series[i - 1])
    ac = _avg_price(series[i])
    avg_ratio = (ac / ap) if (ap and ac) else None

    # 跳后是否「跳回」旧刻度——注意必须是**一根跳回来**，不是慢慢涨回来。
    # r2492 实弹：sz159516 在 2026-03-30 折算（1.66→0.85，均价同步）后，
    # 用 85 根 bar 慢慢涨回 1.65，那是市场行为，不是刻度缺陷；而 sh511030
    # 在 2025-03-19 用一根 +900% 翻回旧刻度，那才是价格面被翻过来。
    returned = False
    returned_via_jump = False
    if pre_med and post_med:
        lim = min(n, i + 1 + RECOVER_LOOKAHEAD)
        for j in range(i + 1, lim):
            c = closes[j]
            if abs(c / pre_med - 1.0) <= RECOVER_TOL and abs(c / post_med - 1.0) > RECOVER_DIVERGE:
                returned = True
                rj = closes[j] / closes[j - 1] - 1.0 if closes[j - 1] > 0 else 0.0
                returned_via_jump = abs(rj) > JUMP_THRESHOLD
                break

    avg_sync = avg_ratio is not None and abs(avg_ratio / ratio - 1.0) <= AVG_SYNC_TOL
    avg_flat = avg_ratio is not None and abs(avg_ratio - 1.0) <= AVG_FLAT_TOL

    klass = "TRANSIENT_UNRESOLVED"
    evidence: Dict[str, object] = {}
    int_ratio = _int_ratio_match(ratio)
    if gap >= GAP_DAYS:
        klass = "SUSPENSION_RESUME"
        evidence["market_days_gap"] = gap
    elif returned_via_jump:
        klass = "TICK_DEFECT"
        evidence["returned_to_old_level"] = True
        evidence["returned_via_jump"] = True
    elif avg_sync:
        if int_ratio:
            klass = "SPLIT_INTEGER"
            evidence["ratio_kind"] = int_ratio
        else:
            klass = "RESTATE_PERMANENT"
        evidence["avg_sync"] = True
    elif avg_flat:
        klass = "CLOSE_ONLY_DEFECT"
        evidence["close_moved_avg_flat"] = True
    elif level_ratio is not None and abs(level_ratio - ratio) / ratio <= 0.06:
        klass = "RESTATE_PERMANENT"
        evidence["level_ratio"] = round(level_ratio, 6)

    return {
        "date": series[i][0],
        "ret": round(ret, 6),
        "ratio": round(ratio, 6),
        "close": round(cur_c, 6),
        "prev_close": round(prev_c, 6),
        "pre_med20": round(pre_med, 6) if pre_med else None,
        "post_med20": round(post_med, 6) if post_med else None,
        "level_ratio": round(level_ratio, 6) if level_ratio is not None else None,
        "vol_ratio": round(vol_ratio, 3) if vol_ratio is not None else None,
        "avg_ratio": round(avg_ratio, 6) if avg_ratio is not None else None,
        "gap_days": gap,
        "bar_index": i,
        "klass": klass,
        "evidence": evidence,
    }


def mark_roundtrips(jumps: List[Dict[str, object]]) -> int:
    """同一票两根跳变互为倒数、相隔 ≥30 日 → 两根都改判 LEVEL_ROUNDTRIP。"""
    by_code: Dict[str, List[Dict[str, object]]] = {}
    for r in jumps:
        by_code.setdefault(str(r["code"]), []).append(r)
    n = 0
    for code in sorted(by_code):
        rs = sorted(by_code[code], key=lambda x: str(x["date"]))
        for a in range(len(rs)):
            for b in range(a + 1, len(rs)):
                r1, r2 = rs[a], rs[b]
                if r1["klass"] in DEFECT or r2["klass"] in DEFECT:
                    continue
                if _days_between(str(r1["date"]), str(r2["date"])) < ROUNDTRIP_MIN_DAYS:
                    continue
                prod = float(r1["ratio"]) * float(r2["ratio"])
                if abs(prod - 1.0) <= ROUNDTRIP_TOL:
                    for x, other in ((r1, r2), (r2, r1)):
                        ev = dict(x.get("evidence") or {})  # type: ignore[arg-type]
                        ev["roundtrip_with"] = other["date"]
                        ev["roundtrip_ratio"] = round(float(other["ratio"]), 6)
                        x["klass"] = "LEVEL_ROUNDTRIP"
                        x["evidence"] = ev
                    n += 1
    return n


def scan_panel(daily_dir: str = DAILY) -> Dict[str, object]:
    files = sorted(f for f in os.listdir(daily_dir) if f.lower().endswith(".csv"))
    groups: Dict[str, List[str]] = {}
    skipped: List[str] = []
    for f in files:
        code = canonical_code(f)
        if code is None:
            skipped.append(f)
            continue
        groups.setdefault(code, []).append(f)

    jumps: List[Dict[str, object]] = []
    chosen: Dict[str, str] = {}
    twins: Dict[str, List[str]] = {}
    for code in sorted(groups):
        names = groups[code]
        loaded: Dict[str, List[Tuple[str, float, float, float]]] = {}
        for name in names:
            ser = read_series(os.path.join(daily_dir, name))
            if len(ser) >= 2:
                loaded[name] = ser
        if not loaded:
            continue
        primary = max(loaded, key=lambda k: (len(loaded[k]), k))
        chosen[code] = primary
        if len(loaded) > 1:
            twins[code] = sorted(k for k in loaded if k != primary)
        ser = loaded[primary]
        for i in range(1, len(ser)):
            row = classify(ser, i)
            if row is None:
                continue
            row["code"] = code
            row["file"] = primary
            row["also_in_twin"] = None
            for tname in twins.get(code, []):
                other = loaded[tname]
                hit = any(
                    od == row["date"] and abs((oc / row["prev_close"]) / row["ratio"] - 1.0) < 0.02
                    for od, oc, _ov, _oa in other
                )
                if hit:
                    row["also_in_twin"] = True
                    break
            jumps.append(row)

    roundtrips = mark_roundtrips(jumps)

    counts: Dict[str, int] = {k: 0 for k in COMPANY_ACTION + DEFECT + ROUNDTRIP + UNKNOWN}
    for row in jumps:
        counts[row["klass"]] = counts.get(row["klass"], 0) + 1

    # 对这本书的影响：top5 等权 → 单票 20% 权重时整本账面最坏误差
    impacts = []
    for row in jumps:
        if row["klass"] in DEFECT or row["klass"] in UNKNOWN or row["klass"] in ROUNDTRIP:
            impacts.append(
                {
                    "code": row["code"],
                    "date": row["date"],
                    "klass": row["klass"],
                    "ret": row["ret"],
                    "book_error_pct_at_20pct_weight": round(abs(row["ret"]) * 0.2 * 100.0, 3),
                }
            )
    impacts.sort(key=lambda x: -abs(x["ret"]))

    try:
        panel_dir = os.path.relpath(daily_dir, ROOT)
    except ValueError:
        panel_dir = daily_dir
    return {
        "panel_dir": panel_dir,
        "files": len(files),
        "skipped_non_code_files": skipped[:20],
        "codes": len(chosen),
        "codes_with_twin_files": len(twins),
        "codes_with_jumps": len({r["code"] for r in jumps}),
        "jumps_total": len(jumps),
        "counts": counts,
        "level_roundtrips": roundtrips,
        "both_files_agree": sum(1 for r in jumps if r.get("also_in_twin") is True),
        "single_file_only": sum(1 for r in jumps if r.get("also_in_twin") is False),
        "jumps": jumps,
        "dirty_impacts": impacts[:40],
    }


def verdict_of(scan: Dict[str, object]) -> Dict[str, object]:
    counts = scan["counts"]  # type: ignore[index]
    total = scan["jumps_total"] or 1
    defect = sum(counts.get(k, 0) for k in DEFECT)
    roundtrip = sum(counts.get(k, 0) for k in ROUNDTRIP)
    unexplained = sum(counts.get(k, 0) for k in UNKNOWN)
    if defect > 0:
        code = "PANEL_HAS_UNREPAIRED_DEFECTS"
        why = "%d 根跳变被证明是数据缺陷（收盘价换过口径/离开又回来），必须修" % defect
    elif roundtrip > 0:
        code = "PANEL_HAS_LEVEL_ROUNDTRIP"
        why = (
            "%d 根跳变成对互为倒数：收益口径可修，但这些票中间段的绝对价格水平是错的"
            % roundtrip
        )
    elif unexplained / total >= 0.05:
        code = "PANEL_JUMPS_PARTLY_UNEXPLAINED"
        why = "%d 根跳变（%.1f%%）机器判不出性质，不能当干净" % (unexplained, 100.0 * unexplained / total)
    else:
        code = "PANEL_JUMPS_EXPLAINED"
        why = "全部 %d 根跳变都能归为公司行为，未解释占比 <5%%" % total
    return {
        "code": code,
        "why": why,
        "defect_count": defect,
        "unexplained": unexplained,
        "defect_share": round(defect / total, 4),
    }


def build() -> Dict[str, object]:
    scan = scan_panel()
    return {
        "face": "panel_jump_nature_census_v1",
        "jump_threshold": JUMP_THRESHOLD,
        "decision_order": [
            "SUSPENSION_RESUME",
            "TICK_DEFECT",
            "SPLIT_INTEGER|RESTATE_PERMANENT (avg-sync)",
            "CLOSE_ONLY_DEFECT",
            "TRANSIENT_UNRESOLVED",
        ],
        "scan": scan,
        "verdict": verdict_of(scan),
    }


# ---------------------------------------------------------------- faces


def check() -> int:
    if not os.path.exists(OUT_JSON):
        print("face missing: %s" % OUT_JSON)
        return 3
    face = json.load(io.open(OUT_JSON, encoding="utf-8"))
    scan = scan_panel()
    old = face.get("scan", {})
    problems = []
    for key in ("files", "codes", "jumps_total", "counts"):
        if old.get(key) != scan.get(key):
            problems.append("%s: face=%r now=%r" % (key, old.get(key), scan.get(key)))
    v = verdict_of(scan)
    if face.get("verdict", {}).get("code") != v["code"]:
        problems.append("verdict: face=%r now=%r" % (face.get("verdict", {}).get("code"), v["code"]))
    if problems:
        print("STALE / MISMATCH (re-run `run` to refresh the face):")
        for p in problems:
            print("  " + p)
        return 3
    print(
        "OK  files=%d codes=%d jumps=%d counts=%s verdict=%s"
        % (
            scan["files"],
            scan["codes"],
            scan["jumps_total"],
            json.dumps(scan["counts"], ensure_ascii=False),
            v["code"],
        )
    )
    return 0


# ---------------------------------------------------------------- selftest


def _mk(tmp: str, name: str, rows: Iterable[Tuple[str, float, float, float]]) -> str:
    """rows: (date, close, volume, amount)."""
    path = os.path.join(tmp, name)
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("date,open,high,low,close,volume,amount\n")
        for d, c, v, a in rows:
            fh.write("%s,%.4f,%.4f,%.4f,%.4f,%d,%.2f\n" % (d, c, c, c, c, int(v), a))
    return path


def _row(day: int, close: float, vol: float = 1000.0, amount: float = -1.0) -> Tuple[str, float, float, float]:
    d = _dt.date(2024, 1, 1) + _dt.timedelta(days=day)
    a = close * vol if amount < 0 else amount
    return (d.isoformat(), close, vol, a)


def selftest() -> int:
    import shutil
    import tempfile

    fails: List[str] = []

    def eq(name, got, want):
        if got != want:
            fails.append("%s: got %r want %r" % (name, got, want))

    # 1) 整数比识别
    eq("int 1:2", _int_ratio_match(0.5), "1:2")
    eq("int 1:10", _int_ratio_match(0.1), "1:10")
    eq("int 3:1", _int_ratio_match(3.0), "3:1")
    eq("int none", _int_ratio_match(0.617), None)

    tmp = tempfile.mkdtemp(prefix="jumpnat_")
    try:
        # 2) 真实 1:2 拆分：价格与成交均价同步减半 → SPLIT_INTEGER
        rows = [_row(k, 2.0, 1000.0) for k in range(30)]
        rows += [_row(k, 1.0, 3000.0) for k in range(30, 60)]
        p = _mk(tmp, "sh510000.csv", rows)
        row = classify(read_series(p), 30)
        eq("split klass", row["klass"], "SPLIT_INTEGER")
        eq("split ratio_kind", row["evidence"]["ratio_kind"], "1:2")

        # 3) 非整数、均价同步 → RESTATE_PERMANENT
        rows2 = [_row(k, 2.7, 1000.0) for k in range(30)]
        rows2 += [_row(k, 1.0, 2500.0) for k in range(30, 60)]
        p2 = _mk(tmp, "sh510001.csv", rows2)
        eq("restate klass", classify(read_series(p2), 30)["klass"], "RESTATE_PERMANENT")

        # 4) 只有收盘价被改、成交均价不动 → CLOSE_ONLY_DEFECT
        rows3 = [_row(k, 1.0, 1000.0) for k in range(30)]
        # close 0.5 但 amount 仍按 1.0*vol 记 → avg=1.0 不动
        rows3 += [(_row(k, 0.5, 1000.0, amount=1000.0)) for k in range(30, 60)]
        p3 = _mk(tmp, "sh510002.csv", rows3)
        eq("close-only klass", classify(read_series(p3), 30)["klass"], "CLOSE_ONLY_DEFECT")

        # 5) 离开又回来（均价也乱）→ TICK_DEFECT
        rows4 = [_row(k, 1.0, 1000.0) for k in range(30)]
        rows4 += [_row(k, 0.62, 1000.0) for k in range(30, 70)]
        rows4 += [_row(k, 1.0, 1000.0) for k in range(70, 110)]
        p4 = _mk(tmp, "sh510003.csv", rows4)
        eq("tick klass", classify(read_series(p4), 30)["klass"], "TICK_DEFECT")

        # 5b) 负控：折算后**渐进**涨回旧刻度是市场行为，不得判 TICK_DEFECT
        rows4b = [_row(k, 1.0, 1000.0) for k in range(30)]
        rows4b += [_row(k, 0.62, 1000.0) for k in range(30, 70)]
        for s, k in enumerate(range(70, 80)):
            rows4b.append(_row(k, 0.62 + (1.0 - 0.62) * (s + 1) / 10.0, 1000.0))
        p4b = _mk(tmp, "sh510005.csv", rows4b)
        eq("gradual walkback is not a defect", classify(read_series(p4b), 30)["klass"], "RESTATE_PERMANENT")

        # 6) 长停牌复牌 → SUSPENSION_RESUME（不是折算）
        rows5 = [_row(k, 1.0, 1000.0) for k in range(20)]
        rows5 += [_row(k + 40, 2.5, 1000.0) for k in range(20)]
        p5 = _mk(tmp, "sh510004.csv", rows5)
        eq("resume klass", classify(read_series(p5), 20)["klass"], "SUSPENSION_RESUME")

        # 7) 判词反控：有缺陷时不得判 EXPLAINED
        v = verdict_of({"counts": {"TICK_DEFECT": 1, "SPLIT_INTEGER": 9}, "jumps_total": 10})
        eq("verdict with defect", v["code"], "PANEL_HAS_UNREPAIRED_DEFECTS")
        v2 = verdict_of({"counts": {"SPLIT_INTEGER": 10}, "jumps_total": 10})
        eq("verdict clean", v2["code"], "PANEL_JUMPS_EXPLAINED")

        # 9) 水平回环：1:10 后接 10:1（相隔多年）→ 两根都改判 LEVEL_ROUNDTRIP
        r1 = {"code": "X", "date": "2021-01-11", "ratio": 0.1, "klass": "SPLIT_INTEGER", "evidence": {}}
        r2 = {"code": "X", "date": "2025-03-19", "ratio": 10.0, "klass": "SPLIT_INTEGER", "evidence": {}}
        eq("roundtrip pairs", mark_roundtrips([r1, r2]), 1)
        eq("roundtrip klass", r1["klass"], "LEVEL_ROUNDTRIP")
        r3 = {"code": "Y", "date": "2021-01-11", "ratio": 0.1, "klass": "SPLIT_INTEGER", "evidence": {}}
        r4 = {"code": "Y", "date": "2021-01-20", "ratio": 10.0, "klass": "SPLIT_INTEGER", "evidence": {}}
        eq("roundtrip too close is not a roundtrip", mark_roundtrips([r3, r4]), 0)

        # 8) canonical 去重：裸名 + 前缀名同票，取长史那份
        shutil.copy(p, os.path.join(tmp, "510000.csv"))
        scan = scan_panel(tmp)
        eq("codes deduped", scan["codes"], 6)
        eq("twin detected", scan["codes_with_twin_files"], 1)
        eq("primary is prefixed", scan["jumps"] and scan["jumps"][0]["file"], "sh510000.csv")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if fails:
        print("SELFTEST FAILED (%d)" % len(fails))
        for f in fails:
            print("  " + f)
        return 1
    print("SELFTEST PASS (19 assertions)")
    return 0


# ---------------------------------------------------------------- main


def run() -> int:
    face = build()
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    tmp = OUT_JSON + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(face, ensure_ascii=False, indent=1, sort_keys=False))
        fh.write("\n")
    os.replace(tmp, OUT_JSON)
    scan = face["scan"]
    print(
        "files=%d codes=%d jumps=%d both_files=%d single_file=%d counts=%s verdict=%s"
        % (
            scan["files"],
            scan["codes"],
            scan["jumps_total"],
            scan["both_files_agree"],
            scan["single_file_only"],
            json.dumps(scan["counts"], ensure_ascii=False),
            face["verdict"]["code"],
        )
    )
    return 0


def main(argv: Sequence[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return run()
    if cmd == "check":
        return check()
    if cmd == "selftest":
        return selftest()
    print("usage: panel_jump_nature_census.py [run|check|selftest]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
