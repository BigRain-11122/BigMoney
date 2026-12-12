#!/usr/bin/env python3
"""etf_book_money_face_witness.py — 同名钱字段的跨面对账（谁断言「隔壁那面印的是同一个数」？）

法源：r1850「自检只重算自己」+ r1238（席位序/多面同读）+ r2713（同一个键名在两本书上是两样东西）。

问题：上限（`strict_ceiling_cny`）、一手地板（`one_lot_floor_cny`）、签约资本
（`signed_capital_cny`）这些「钱」的字段，被好几张面各自印一遍；每张面自己的
`check` 只从**自己那份 JSON** 重推自己的判词，没有任何一处断言过「隔壁那面印的是
同一个数」。于是两张面在同一个 bar 上给出两个上限，读者两个都看得见，而机器不说
话——这正是本脚本要补的那一格。

做法：
  * 扫 `results/etf_book_*.json`，取出白名单里的钱字段；
  * 按 **(evidence_cutoff, book, caliber)** 分组——r2713：同名键在两本书/两个口径上
    是两个对象，跨书的数并列不等于相等，禁比；
  * 同组内同名字段必须相等。组内只有一张面印了这个字段 = 没人能作证，
    记 `sole`（不是「一致」）。
  * 只比可比的：`nav`/`pnl` 各书各账、`typical_largest_cny` 各面取不同会话——都在
    禁比清单里，避免把「两样东西」印成「一个矛盾」。

容差（r2697 判例）：上限以整元发布，而 strict_ceiling 可能是 13,881,649.99…；
  绝对额一律先舍到发布精度（整数元）再比，半个元是同一个钱包 = CEILING_EPS。
  比率（k_allow 一类）比 1e-6；日期/绑定席位号（tag 类）逐字比。

冻结判词（跑之前写死，看结果不改线）：
  SAME_BAR_MONEY_FIELDS_AGREE        所有组内可比的同名钱字段全一致
  SAME_BAR_MONEY_FIELD_DIVERGES      任一组越线（列字段名+两张面的值+差）
  SIGNED_MONEY_FIELD_UNWITNESSED     **最新 bar** 上有一个「签字钱字段」只有一张面在印
                                     （r2807/r2810 遗留：绿面把单声印成「一致」，
                                      CEO 签字所依的数字没有第二个声音）
  ONLY_ONE_FACE_PER_BAR              每一组都只有一张面印了该字段 → 没有人能作证

只追最新 bar（r2594 族：历史 bar 上的单声已经是归档事实，每天重报一遍不产生新信息）；
旧 bar 上的单面 count 仍照常出现在 rows/sentence 里，但不把面变红。

退出码：run/check 0=正常、2=机制故障、3=面不自洽（判词与读数对不上，禁采用）。
"""
from __future__ import annotations

import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EPS_CNY = 0.5        # 半个元 = 同一个钱包（r2697）
EPS_RATIO = 1e-6

# 白名单：键 -> 口径（abs=绝对元 / ratio=比率 / tag=逐字）
MONEY_KEYS = {
    "strict_ceiling_cny": "abs",
    "invested_notional_cap_cny": "abs",
    "one_lot_floor_cny": "abs",
    "signed_capital_cny": "abs",
    "strict_ceiling_binding": "tag",
    "strict_ceiling_day": "tag",
    "k_allow": "ratio",
}

# 签字钱字段：CEO 签名时眼睛落在这几个数上——钱包上限、一手地板、可投额度、签约资本。
# 它们只被一张面印着 = 没有第二个声音替它作证，读者的签字没有护栏（r2807/r2810）。
# 不进 WALLET_KEYS：上限/地板是这本书自己的属性，跨钱包必须相等（L15）。
SIGNED_MONEY_KEYS = (
    "strict_ceiling_cny",
    "one_lot_floor_cny",
    "invested_notional_cap_cny",
    "signed_capital_cny",
)

# 钱包依赖键：这些字段随「问句里签名多少钱」变（r2713：同一个键在两个钱包上是两个数），
# 只能在同一钱包内比；其余钱字段是这本书自己的属性，跨钱包照样必须相等。
WALLET_KEYS = {"invested_notional_cap_cny", "signed_capital_cny", "k_allow"}

# caliber 身份只认定义估算器的那几个键：整份 dict 里既有 rules 说明文字、也有只被某一张面用到的
# 参数（如 lot_shares），逐字比会把「同一个上限」拆成两组，见证直接瞎掉（本窗实弹，L16 钉死）。
CALIBER_ID_KEYS = ("tail_sessions", "pct", "entry_lag")

# 禁比清单（写明理由，禁删）：这些字段名字像钱，但跨面/跨书不是同一个对象
NOT_COMPARABLE = {
    "nav": "各书各账，净值不同不是矛盾",
    "pnl": "各书各账",
    "capital_cny": "签约资本由问句给出，各面问的是不同钱包",
    "typical_largest_cny": "各面取不同会话，不是同一个量",
    "worst_largest_cny": "同上",
    "shortfall_to_typical_cny": "派生量，随各自会话变",
}

FACE_GLOB = os.path.join(ROOT, "results", "etf_book_*.json")
OUT = os.path.join(ROOT, "results", "etf_book_money_face_witness.json")


def _book_key(d):
    """书的身份：优先显式名，否则按持仓只数（n_hold）——两张面描述同一本书时书名/持仓只数相同，
    而 book dict 里的其余元数据（k_now/钱包）各面各写，不能拿来当身份（否则见证直接瞎掉）。"""
    book = d.get("book")
    if isinstance(book, dict):
        for k in ("name", "label", "id", "book"):
            if isinstance(book.get(k), str):
                return book[k]
        if "n_hold" in book:
            return "n_hold=%s" % book["n_hold"]
        return "book-keys:" + ",".join(sorted(book))
    if isinstance(book, str) and book:
        return book
    return "-"


def _caliber_key(d):
    cal = d.get("caliber")
    if isinstance(cal, dict):
        parts = ["%s=%s" % (k, cal[k]) for k in CALIBER_ID_KEYS if k in cal]
        return "|".join(parts) if parts else "-"
    return str(cal or "-")


def _wallet(d):
    for holder in (d.get("book"), d):
        if isinstance(holder, dict):
            for k in ("signed_nav_cny", "capital_cny"):
                if holder.get(k) is not None:
                    return "wallet%d" % round(float(holder[k]))
    return "-"


def _ident(d):
    """分组键：(bar, book, caliber)。钱包只给钱包依赖键加后缀，见 collect()。"""
    return (str(d.get("evidence_cutoff") or "-"), _book_key(d), _caliber_key(d))


def _fmt(v, kind):
    if kind == "abs":
        return round(float(v))          # 发布精度：整数元
    if kind == "ratio":
        return round(float(v), 12)
    return str(v)


def _gap(a, b, kind):
    if kind == "abs":
        return abs(round(float(a)) - round(float(b)))      # 先舍再比（r2697）
    if kind == "ratio":
        return abs(float(a) - float(b))
    return 0.0 if str(a) == str(b) else float("inf")


def collect(faces):
    """faces: [(path, dict)] -> (groups, not_comparable_seen)。

    groups[(bar,book,caliber,wallet)][key] = [(face_basename, value), ...]
    wallet 位只对钱包依赖键填真钱包，其余键恒为 '-'（同一本书的自身属性跨钱包必须相等）。
    """
    groups, seen_nc = {}, {}
    for path, d in faces:
        base = os.path.basename(path)
        ident = _ident(d)
        for key in MONEY_KEYS:
            if key in d and d[key] is not None:
                wallet = _wallet(d) if key in WALLET_KEYS else "-"
                groups.setdefault(ident + (wallet,), {}).setdefault(key, []).append((base, d[key]))
        for key in NOT_COMPARABLE:
            if key in d and d[key] is not None:
                seen_nc.setdefault(key, []).append(base)
    return groups, seen_nc


def newest_bar(rows):
    return max((r.get("bar", "-") for r in rows), default="-")


def signed_unwitnessed(rows):
    """最新 bar 上「签字钱字段」中只有一张面在印的那些行（= 没有第二个声音）。"""
    newest = newest_bar(rows)
    return [r for r in rows
            if r.get("bar") == newest
            and r.get("field") in SIGNED_MONEY_KEYS
            and r.get("status") == "SOLE"]


def verdict_of(rows, divergences, witnessed):
    """判词只从 rows 推出来（r1850：check 才能不重算就重推同一句话）。"""
    if divergences:
        return "SAME_BAR_MONEY_FIELD_DIVERGES"
    if signed_unwitnessed(rows):
        return "SIGNED_MONEY_FIELD_UNWITNESSED"
    if witnessed == 0:
        return "ONLY_ONE_FACE_PER_BAR"
    return "SAME_BAR_MONEY_FIELDS_AGREE"


def witness(groups):
    """逐组逐字段对账 -> (verdict, rows, divergences, witnessed, sole)。"""
    rows, divergences, sole, witnessed = [], [], 0, 0
    for ident in sorted(groups):
        bar, book, caliber, wallet = ident
        for key in sorted(groups[ident]):
            kind = MONEY_KEYS[key]
            vals = groups[ident][key]
            row = {"bar": bar, "book": book, "caliber": caliber, "wallet": wallet, "field": key}
            if len(vals) == 1:
                sole += 1
                row.update({"faces": [vals[0][0]], "values": [_fmt(vals[0][1], kind)],
                            "max_gap": 0.0, "status": "SOLE"})
                rows.append(row)
                continue
            witnessed += 1
            worst = 0.0
            for i in range(len(vals)):
                for j in range(i + 1, len(vals)):
                    worst = max(worst, _gap(vals[i][1], vals[j][1], kind))
            line = EPS_CNY if kind == "abs" else (EPS_RATIO if kind == "ratio" else 0.0)
            ok = worst <= line
            row.update({"faces": [v[0] for v in vals], "values": [_fmt(v[1], kind) for v in vals],
                        "max_gap": worst, "status": "AGREE" if ok else "DIVERGE"})
            rows.append(row)
            if not ok:
                divergences.append({"bar": bar, "book": book, "field": key,
                                    "faces": [v[0] for v in vals],
                                    "values": [_fmt(v[1], kind) for v in vals], "max_gap": worst})
    verdict = verdict_of(rows, divergences, witnessed)
    return verdict, rows, divergences, witnessed, sole


def build(paths=None):
    paths = paths if paths is not None else sorted(glob.glob(FACE_GLOB))
    faces, bad = [], []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                faces.append((p, json.load(fh)))
        except Exception as exc:                       # noqa: BLE001 —— 坏件如实列出，不静默丢
            bad.append({"path": os.path.basename(p), "error": str(exc)[:120]})
    groups, seen_nc = collect(faces)
    verdict, rows, divs, witnessed, sole = witness(groups)
    cutoffs = sorted({r["bar"] for r in rows})
    unw = signed_unwitnessed(rows)
    return {
        "face": "etf_book_money_face_witness",
        "script": "scripts/etf_book_money_face_witness.py",
        "evidence_cutoff": cutoffs[-1] if cutoffs else None,
        "question": "同一个 bar、同一本书、同一个口径上，几张面各自印的那几个钱字段，是同一个数吗？",
        "criterion": ("绝对额先舍到整元再比（半个元=同一个钱包，CEILING_EPS=0.5）；"
                      "比率比 1e-6；日期/席位号逐字。同名键跨书/跨口径禁比（r2713）。"),
        "n_faces_scanned": len(faces),
        "n_faces_bad": len(bad),
        "bad_faces": bad,
        "n_groups": len(groups),
        "n_fields_witnessed": witnessed,
        "n_fields_sole": sole,
        "n_signed_unwitnessed": len(unw),
        "unwitnessed_signed": [{"bar": r["bar"], "field": r["field"],
                                 "book": r["book"], "caliber": r["caliber"],
                                 "wallet": r["wallet"], "value": r["values"][0],
                                 "sole_printer": r["faces"][0]} for r in unw],
        "sole_printers": sorted({r["faces"][0] for r in unw}),
        "not_comparable_seen": {k: sorted(set(v)) for k, v in sorted(seen_nc.items())},
        "not_comparable_reason": NOT_COMPARABLE,
        "rows": rows,
        "divergences": divs,
        "verdict": verdict,
        "sentence": _sentence(verdict, rows, divs, witnessed, sole),
    }


def _sentence(verdict, rows, divs, witnessed, sole):
    if verdict == "SAME_BAR_MONEY_FIELD_DIVERGES":
        d = divs[0]
        return ("钱字段对不上：%s 在 %s 上，%s 印 %s —— 读者看见两个数，机器必须说话。"
                % (d["field"], d["bar"], " / ".join(d["faces"]), " vs ".join(repr(v) for v in d["values"])))
    if verdict == "SIGNED_MONEY_FIELD_UNWITNESSED":
        newest = newest_bar(rows)
        unw = signed_unwitnessed(rows)
        parts = ["%s=%s（只有 %s 在印）" % (r["field"], r["values"][0], r["faces"][0]) for r in unw]
        return ("%s 这根最新 bar 上，%d 个签字钱字段没有第二个声音：%s —— "
                "读者要签的就是这几个数，而除它自己以外没人复读过。"
                % (newest, len(unw), "；".join(parts)))
    if verdict == "ONLY_ONE_FACE_PER_BAR":
        return ("没有一个钱字段被两张面在同一 bar/同一本书上同时印过（可比字段 0、单面 %d）——"
                "不是「一致」，是没人能作证。" % sole)
    return ("同 bar 同书同口径上 %d 个钱字段全部逐字/发布精度一致（另有 %d 个只有一张面印，"
            "记单面不作证）。" % (witnessed, sole))


def cmd_run():
    payload = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("verdict=%s witnessed=%d sole=%d signed_unwitnessed=%d faces=%d -> %s"
          % (payload["verdict"], payload["n_fields_witnessed"], payload["n_fields_sole"],
             payload["n_signed_unwitnessed"], payload["n_faces_scanned"],
             os.path.relpath(OUT, ROOT)))
    print(payload["sentence"])
    for r in payload["rows"]:
        print("  [%s] %s %s %s wallet=%s | %s = %s (gap %g)"
              % (r["status"], r["bar"], r["book"][:24], r["field"], r["wallet"],
                 ",".join(f[:34] for f in r["faces"]), r["values"], r["max_gap"]))
    return 0


def decide(face):
    """纯函数：只从已发布面重推判词（不重算、不读别处）。"""
    rows = face.get("rows") or []
    divs = [r for r in rows if r.get("status") == "DIVERGE"]
    if divs:
        return "SAME_BAR_MONEY_FIELD_DIVERGES"
    if signed_unwitnessed(rows):
        return "SIGNED_MONEY_FIELD_UNWITNESSED"
    if not any(r.get("status") == "AGREE" for r in rows):
        return "ONLY_ONE_FACE_PER_BAR"
    return "SAME_BAR_MONEY_FIELDS_AGREE"


def cmd_check():
    if not os.path.exists(OUT):
        print("FATAL no face at %s" % OUT)
        return 2
    # r2522/r2822: a witness that only re-derives itself goes green on an old bar forever.
    # If any input face was written after this one, say STALE (rc2) so run_leg pays the
    # rebuild -- the text must contain "stale" or the chain will not repair it.
    out_m = os.path.getmtime(OUT)
    newer = [p for p in glob.glob(FACE_GLOB)
             if os.path.abspath(p) != os.path.abspath(OUT) and os.path.getmtime(p) > out_m + 1.0]
    if newer:
        newest_in = max(newer, key=os.path.getmtime)
        print("STALE: %d input face(s) written after this one (newest=%s)"
              % (len(newer), os.path.basename(newest_in)))
        return 2
    with open(OUT, encoding="utf-8") as fh:
        face = json.load(fh)
    want = decide(face)
    got = face.get("verdict")
    n_div = len(face.get("divergences") or [])
    rows = face.get("rows") or []
    bad_rows = [r for r in rows if r.get("status") not in ("AGREE", "SOLE", "DIVERGE")]
    if got != want or (want == "SAME_BAR_MONEY_FIELD_DIVERGES") != (n_div > 0) or bad_rows:
        print("CHECK FAILED: published verdict=%r re-derived=%r divergences=%d bad_rows=%d"
              % (got, want, n_div, len(bad_rows)))
        return 3
    if got in ("SAME_BAR_MONEY_FIELD_DIVERGES", "SIGNED_MONEY_FIELD_UNWITNESSED"):
        # r2766 族：面上一句话说「钱对不上 / 没人体检」，退出码却给 0 —— 链永远不会修它。
        # 这里刻意不带 "stale" 字样：这不是「比输入旧」，是「判词是红」，重建不改变它
        # （run_leg 的 _repairable 只认 stale/face missing，所以它记账而不会无限重跑）。
        unw = len(face.get("unwitnessed_signed") or [])
        print("CHECK RED: %s (rows=%d divergences=%d signed_unwitnessed=%d sole_printers=%s)"
              % (got, len(rows), n_div, unw, ",".join(face.get("sole_printers") or []) or "-"))
        return 4
    print("CHECK OK verdict=%s rows=%d divergences=%d witnessed=%d sole=%d"
          % (got, len(rows), n_div, face.get("n_fields_witnessed"), face.get("n_fields_sole")))
    return 0


# ---------------------------------------------------------------- selftest
def _face(**kw):
    base = {"evidence_cutoff": "2026-12-11", "book": "nobond_vt08", "caliber": "entry_lag1"}
    base.update(kw)
    return base


def cmd_selftest():
    legs = []

    def leg(name, cond):
        legs.append((name, bool(cond)))

    # L1 发布精度：13,881,650.00 与 13,881,649.99 是同一个钱包（r2697）
    g, _ = collect([("a.json", _face(strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(strict_ceiling_cny=13881649.99))])
    v, rows, divs, w, s = witness(g)
    leg("L1 半个元不算分歧", v == "SAME_BAR_MONEY_FIELDS_AGREE" and not divs)

    # L2 越过半个元就是两个数
    g, _ = collect([("a.json", _face(strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(strict_ceiling_cny=13881651.0))])
    v, rows, divs, w, s = witness(g)
    leg("L2 差一元=分歧", v == "SAME_BAR_MONEY_FIELD_DIVERGES" and len(divs) == 1)

    # L3 同名键在不同书上禁比（r2713）：两本书各印上限，不许报分歧
    g, _ = collect([("a.json", _face(book="nobond_vt08", strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(book="all_classes_published", strict_ceiling_cny=20000000.0))])
    v, rows, divs, w, s = witness(g)
    # r2825：两本书各自 sole 的 ceiling 现在落在「签字字段单声」这条红上；分组正确性仍由 s==2 与 divs==[] 承载
    leg("L3 跨书不比", v == "SIGNED_MONEY_FIELD_UNWITNESSED" and not divs and s == 2)

    # L4 不同 bar 不比
    g, _ = collect([("a.json", _face(evidence_cutoff="2026-12-09", strict_ceiling_cny=1.0)),
                    ("b.json", _face(evidence_cutoff="2026-12-11", strict_ceiling_cny=2.0))])
    v, rows, divs, w, s = witness(g)
    leg("L4 跨 bar 不比", v == "SIGNED_MONEY_FIELD_UNWITNESSED" and not divs and s == 2)

    # L5 口径不同不比
    g, _ = collect([("a.json", _face(caliber="lag0", k_allow=0.2791)),
                    ("b.json", _face(caliber="lag1", k_allow=0.9))])
    v, rows, divs, w, s = witness(g)
    leg("L5 跨口径不比", v == "ONLY_ONE_FACE_PER_BAR" and not divs)

    # L6 None 不是 0：空字段不参与比对
    g, _ = collect([("a.json", _face(strict_ceiling_cny=None)),
                    ("b.json", _face(strict_ceiling_cny=13881650.0))])
    v, rows, divs, w, s = witness(g)
    leg("L6 None 不进对账", w == 0 and s == 1 and v == "SIGNED_MONEY_FIELD_UNWITNESSED")

    # L7 比率口径：1e-6 内一致，越线分歧
    g, _ = collect([("a.json", _face(k_allow=0.2791)), ("b.json", _face(k_allow=0.2791000009))])
    ok1 = witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE"
    g, _ = collect([("a.json", _face(k_allow=0.2791)), ("b.json", _face(k_allow=0.2792))])
    ok2 = witness(g)[0] == "SAME_BAR_MONEY_FIELD_DIVERGES"
    leg("L7 比率容差双侧", ok1 and ok2)

    # L8 tag 类逐字比：绑定席位号/日期差一位就红
    g, _ = collect([("a.json", _face(strict_ceiling_day="2026-08-17")),
                    ("b.json", _face(strict_ceiling_day="2026-08-17"))])
    ok1 = witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE"
    g, _ = collect([("a.json", _face(strict_ceiling_day="2026-08-17")),
                    ("b.json", _face(strict_ceiling_day="2026-08-18"))])
    ok2 = witness(g)[0] == "SAME_BAR_MONEY_FIELD_DIVERGES"
    leg("L8 tag 逐字双侧", ok1 and ok2)

    # L9 禁比清单：nav/pnl 出现也不算分歧、且被记进 not_comparable_seen
    g, seen = collect([("a.json", _face(nav=0.9954)), ("b.json", _face(nav=1.1000)), ])
    leg("L9 禁比清单不进对账", not g and "nav" in seen)

    # L10 三面一致 + 一面越线：分歧只点名越线的那张
    g, _ = collect([("a.json", _face(k_allow=0.5)), ("b.json", _face(k_allow=0.5)),
                    ("c.json", _face(k_allow=0.7))])
    v, rows, divs, w, s = witness(g)
    leg("L10 三面点名", v == "SAME_BAR_MONEY_FIELD_DIVERGES" and divs[0]["faces"] == ["a.json", "b.json", "c.json"])

    # L11 decide() 是纯函数：从已发布行重推，缺 rows 时退到 ONLY_ONE
    leg("L11 decide 纯函数", decide({"rows": [{"status": "AGREE"}]}) == "SAME_BAR_MONEY_FIELDS_AGREE"
        and decide({"rows": [{"status": "SOLE"}]}) == "ONLY_ONE_FACE_PER_BAR"
        and decide({"rows": []}) == "ONLY_ONE_FACE_PER_BAR")

    # L12 坏件如实计数（不静默丢面）
    import tempfile
    tmp = tempfile.mkdtemp()
    good = os.path.join(tmp, "good.json")
    bad = os.path.join(tmp, "bad.json")
    with open(good, "w", encoding="utf-8") as fh:
        json.dump(_face(k_allow=0.5), fh)
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    payload = build([good, bad])
    leg("L12 坏件计数", payload["n_faces_bad"] == 1 and payload["n_faces_scanned"] == 1)

    # L13 书名/持仓只数相同、book 元数据各写各的（k_now 不同）→ 必须同组（本窗实弹：整份 dict
    #     当身份把「同一本书的两张面」拆成两组，见证直接瞎掉）
    g, _ = collect([("a.json", _face(book={"n_hold": 5, "k_now": 0.402137, "signed_nav_cny": 1000000.0},
                                     strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(book={"n_hold": 5, "signed_nav_cny": 1000000.0},
                                     strict_ceiling_cny=13881650.0))])
    leg("L13 book 元数据不当身份", witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE")

    # L14 钱包依赖键跨钱包禁比（r2713）：1,000,000 与 20,000,000 的 invested cap 不是矛盾
    g, _ = collect([("a.json", _face(book={"n_hold": 5, "signed_nav_cny": 1000000.0},
                                     invested_notional_cap_cny=5582325.0)),
                    ("b.json", _face(book={"n_hold": 5, "signed_nav_cny": 20000000.0},
                                     invested_notional_cap_cny=13881650.0))])
    v, rows, divs, w, s = witness(g)
    leg("L14 钱包依赖键分组", v == "SIGNED_MONEY_FIELD_UNWITNESSED" and not divs and s == 2)

    # L15 书属性键跨钱包仍必须相等：同一本书的上限不因问句签名多少而变
    g, _ = collect([("a.json", _face(book={"n_hold": 5, "signed_nav_cny": 1000000.0},
                                     strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(book={"n_hold": 5, "signed_nav_cny": 20000000.0},
                                     strict_ceiling_cny=13881650.0))])
    leg("L15 书属性跨钱包相比", witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE")

    # L16 同一把估算器、只有一张面多写了自己的参数（lot_shares）+ rules 文字不同 → 仍是同一组
    g, _ = collect([("a.json", _face(caliber={"tail_sessions": 120, "pct": 0.05,
                                             "rules": ["one-shot build"]},
                                     strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(caliber={"tail_sessions": 120, "pct": 0.05, "lot_shares": 100,
                                             "rules": ["k is the invested fraction"]},
                                     strict_ceiling_cny=13881650.0))])
    leg("L16 caliber 参数不当身份", witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE")

    # L17 最新 bar 上签字字段被两张面同时印 -> 不红（红只针对「没人复读」）
    g, _ = collect([("a.json", _face(strict_ceiling_cny=13881650.0)),
                    ("b.json", _face(strict_ceiling_cny=13881650.0))])
    leg("L17 双面见证不红", witness(g)[0] == "SAME_BAR_MONEY_FIELDS_AGREE")

    # L18 只追最新 bar：旧 bar 上的单声不把面变红（历史归档事实，每天重报不产生新信息）
    g, _ = collect([("old.json", _face(evidence_cutoff="2026-12-09", strict_ceiling_cny=1.0)),
                    ("a.json", _face(evidence_cutoff="2026-12-11", one_lot_floor_cny=4103.0)),
                    ("b.json", _face(evidence_cutoff="2026-12-11", one_lot_floor_cny=4103.0))])
    v, rows, divs, w, s = witness(g)
    leg("L18 旧 bar 单声不红", v == "SAME_BAR_MONEY_FIELDS_AGREE" and s == 1)

    # L19 非签字钱字段单面不算红（k_allow 是仓位比率，不是 CEO 签的字）
    g, _ = collect([("a.json", _face(k_allow=0.2791))])
    leg("L19 非签字字段单面不红", witness(g)[0] == "ONLY_ONE_FACE_PER_BAR")

    # L20 面里必须点名「谁是目前唯一的声音」，且 decide() 能从未发布面重推同一句话
    g, _ = collect([("a.json", _face(book={"n_hold": 5, "signed_nav_cny": 1000000.0},
                                     invested_notional_cap_cny=5582325.0))])
    v, rows, divs, w, s = witness(g)
    unw = signed_unwitnessed(rows)
    published = {"rows": rows, "divergences": divs}
    leg("L20 点名唯一声音", v == "SIGNED_MONEY_FIELD_UNWITNESSED" and len(unw) == 1
        and unw[0]["faces"] == ["a.json"] and decide(published) == v)

    # L21 check 的红必须带非零退出（r2766 族：印了红却 return 0 = 链永远治不好它）
    import tempfile
    tmp = tempfile.mkdtemp()
    red = os.path.join(tmp, "red.json")
    payload = {"rows": rows, "divergences": divs, "verdict": v}
    with open(red, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    global OUT
    saved, OUT = OUT, red
    import contextlib
    import io as _io
    try:
        with contextlib.redirect_stdout(_io.StringIO()):
            rc_red = cmd_check()
    finally:
        OUT = saved
    r2 = os.path.join(tmp, "div.json")
    with open(r2, "w", encoding="utf-8") as fh:
        json.dump({"rows": [{"bar": "2026-12-11", "book": "x", "caliber": "-", "wallet": "-",
                             "field": "strict_ceiling_cny", "faces": ["a", "b"],
                             "values": [1, 2], "max_gap": 1.0, "status": "DIVERGE"}],
                   "divergences": [{"field": "strict_ceiling_cny"}],
                   "verdict": "SAME_BAR_MONEY_FIELD_DIVERGES"}, fh)
    saved, OUT = OUT, r2
    try:
        with contextlib.redirect_stdout(_io.StringIO()):
            rc_div = cmd_check()
    finally:
        OUT = saved
    leg("L21 红必非零退出", rc_red == 4 and rc_div == 4)

    # L22 输入面比脸新 -> STALE rc2（且文本必须含 stale，否则 run_leg 不付重建）
    tmp2 = tempfile.mkdtemp()
    glob_saved = glob.glob
    out_saved = OUT
    mine = os.path.join(tmp2, "mine.json")
    with open(mine, "w", encoding="utf-8") as fh:
        json.dump({"rows": [], "divergences": [], "verdict": "ONLY_ONE_FACE_PER_BAR"}, fh)
    older = os.path.join(tmp2, "older_input.json")
    with open(older, "w", encoding="utf-8") as fh:
        json.dump({"x": 1}, fh)
    os.utime(mine, (1_700_000_000, 1_700_000_000))
    os.utime(older, (1_700_000_100, 1_700_000_100))
    glob.glob = lambda pat, **kw: [mine, older]
    OUT = mine
    import contextlib
    import io as _io2
    buf = _io2.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc_stale = cmd_check()
    finally:
        OUT = out_saved
        glob.glob = glob_saved
    leg("L22 输入新于脸=STALE", rc_stale == 2 and "stale" in buf.getvalue().lower())

    ok = sum(1 for _, c in legs if c)
    for name, c in legs:
        print("%s %s" % ("PASS" if c else "FAIL", name))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "run"
    if cmd == "run":
        return cmd_run()
    if cmd == "check":
        return cmd_check()
    if cmd == "selftest":
        return cmd_selftest()
    print("unknown command: %r (use run|check|selftest)" % cmd, file=sys.stderr)   # r2782: 未知词 rc2，先于任何写盘
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
