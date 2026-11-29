#!/usr/bin/env python3
"""ceo_page_two_vintages -- one reader page, two printings of the same six-seat cash balance.

Why (r2277 bm-c). The CEO one-pager prints, inside the same section and four lines apart:

    - 六员合计：权益 ¥5,900,505（...）；其中持仓 ¥2,554,699 / 现金 ¥3,345,806
      - 这笔现金按已发布的车值多少：现金 ¥3,707,316 在模型里按 0 计息（占权益 62.468%）

Both lines call the same object "六员 ... 现金" and give two different amounts, 361,509.77 CNY
apart. Neither line is a typo:

  * the upper line is the current export (`results/paper_export/latest.json`, restated
    2026-11-28 22:20:14) -- after the 2026-11-27 bar was reprinted, six rows had their
    half slots topped up to full slots (`paper_slot_restatement_audit`: 318,699.95 CNY of
    cost), so cash fell and positions rose;
  * the lower line quotes `results/paper_cash_value.json`, whose recorded input fingerprint
    (`inputs.export.sha256`) is the export as it stood when it was built at 11:33:45 --
    before that rewrite. A face that records its input cannot be newer than it (r1311).

So the reader is asked to value 3.71M of idle cash that the book no longer holds, and the
ratio printed beside it (62.468%) is not the ratio of the two numbers printed above it
(56.70%). The money is small but it points the wrong way: it tells the CEO there is more
idle cash to put to work than there is.

What this face does, in this order:
  1. reads the two amounts off the published page (JSON twin for the numbers, the markdown
     section slice for what a human actually sees -- section-scoped, never whole-page, r2208);
  2. proves which printing each amount belongs to: recorded input sha vs the export's sha
     today, and the per-seat cash/positions/equity change;
  3. cross-checks the composition change against the face that already adjudicated it
     (`paper_slot_restatement_audit` per-trader positions_value_change for the same pair of
     stamps) -- same numbers or this face says so;
  4. prices the consequence: the idle-cash yield line recomputed on the cash the book holds
     today, and how much per year the stale line overstates.

verdict tokens
  ONE_PAGE_TWO_VINTAGES                the page gives two amounts for the same named cash
  PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE  the page is clean, the source face is not
  ONE_PAGE_ONE_VINTAGE                 both lines read the same printing
  PARTIAL_MISMATCH                     amounts differ while the input fingerprint matches
                                       (that is arithmetic, not a vintage -- not excused)
  UNREADABLE                           a face it needs is missing (never printed as zero)

exit 0  = measured (verdict above)
exit 3  = STALE: a published face no longer matches its inputs, or a needed face is missing
exit 4  = CHECK FAILED: same inputs, different numbers -- or the page is not what the face says

usage
  python scripts/ceo_page_two_vintages.py            # measure + write face + page
  python scripts/ceo_page_two_vintages.py --check    # rc0/3/4 as above
  python scripts/ceo_page_two_vintages.py --selftest # offline legs, no network, no live data
  python scripts/ceo_page_two_vintages.py --json     # measure only, print the face
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PAGE_MD = "docs/live_usage/LIVE-latest.md"
PAGE_JSON = "docs/live_usage/LIVE-latest.json"
CASH_FACE = "results/paper_cash_value.json"
EXPORT = "results/paper_export/latest.json"
SLOT_FACE = "results/paper_slot_restatement_audit.json"
OUT = "results/ceo_page_two_vintages.json"
PAGE_OUT = "research/CEO-PAGE-TWO-VINTAGES.md"

# Money is stated to the cent; a cent is the widest a difference may be and still be the
# same number (same convention as paper_equity_recheck / paper_recon_date_alignment).
MONEY_TOL = 0.02

SCHEMA = "ceo-page-two-vintages/v1"


def _p(root: str, rel: str) -> str:
    return os.path.join(root, rel)


def load_json(path: str):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _dump(obj, path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fmt_cny(x) -> str:
    return f"{x:,.0f}"


def page_section(text: str, marker: str = "## ③") -> str:
    """The slice of the page a reader reads as one block.

    Whole-page substring matching has produced two false verdicts on this desk already
    (r2208: the same 5.9 bp live on two different faces).  Every text leg below reads
    inside this slice only; a renamed heading yields an empty slice, and an empty slice
    fails the positive assertions instead of silently passing them.
    """
    i = text.find(marker)
    if i < 0:
        return ""
    j = text.find("\n## ", i + len(marker))
    return text[i:] if j < 0 else text[i:i + j]


def _round(x, n=2):
    return None if x is None else round(float(x), n)


def measure(root: str) -> dict:
    paths = {k: _p(root, v) for k, v in (
        ("page_md", PAGE_MD), ("page_json", PAGE_JSON), ("cash_face", CASH_FACE),
        ("export", EXPORT), ("slot_face", SLOT_FACE))}
    missing = [rel for rel, k in ((PAGE_JSON, "page_json"), (CASH_FACE, "cash_face"),
                                  (EXPORT, "export")) if not os.path.exists(paths[k])]
    face = {
        "schema": SCHEMA,
        "inputs": {},
        "missing": missing,
        "evidence_cutoff": None,
        "pair": {},
        "sha_probe": {},
        "deltas": {},
        "ratio": {},
        "idle_cash": {},
        "moved": [],
        "crosscheck": {},
        "page_text": {},
        "verdict": "UNREADABLE",
        "readings": "",
        "honest": [],
    }
    if missing:
        face["readings"] = ("读不到：%s —— 缺面不印 0，也不判词。" % ", ".join(missing))
        return face

    page = load_json(paths["page_json"])
    cash_face = load_json(paths["cash_face"])
    export = load_json(paths["export"])

    for name, rel in (("cash_face", CASH_FACE), ("export", EXPORT), ("page_json", PAGE_JSON)):
        face["inputs"][name] = {"path": rel, "sha256": sha256_file(paths[name])}
    face["evidence_cutoff"] = export.get("evidence_cutoff")

    rollup = page.get("rollup") or {}
    block = page.get("paper_cash") or {}
    face["pair"] = {
        "upper_line": {
            "name": "六员合计 · 现金",
            "source": rollup.get("source") or EXPORT,
            "vintage": export.get("generated_from_state_updated"),
            "cash_cny": _round(rollup.get("cash_cny")),
            "equity_cny": _round(rollup.get("equity_cny")),
            "positions_cny": _round(rollup.get("positions_cny")),
        },
        "lower_line": {
            "name": "这笔现金按已发布的车值多少 · 现金",
            "source": block.get("path") or CASH_FACE,
            "vintage": (cash_face.get("asof")),
            "export_date": cash_face.get("export_date"),
            "cash_cny": _round(block.get("cash_cny")),
            "equity_cny": _round(block.get("equity_cny")),
            "share_pct": block.get("share_pct"),
            "cny_per_year": block.get("cny_per_year"),
        },
    }

    # Which printing each amount belongs to: the lower face stores the fingerprint of the
    # export it read.  Matching bytes is the only evidence that it read the same export.
    recorded = ((cash_face.get("inputs") or {}).get("export") or {}).get("sha256")
    current = face["inputs"]["export"]["sha256"]
    face["sha_probe"] = {
        "recorded_export_sha256": recorded,
        "current_export_sha256": current,
        "match": bool(recorded) and recorded == current,
    }

    u, l = face["pair"]["upper_line"], face["pair"]["lower_line"]
    if u["cash_cny"] is None or l["cash_cny"] is None:
        face["readings"] = "两面现金读数缺件——缺面不判词。"
        return face

    face["deltas"] = {
        "cash_cny": _round(u["cash_cny"] - l["cash_cny"]),
        "positions_cny": _round(u["positions_cny"] - (l["equity_cny"] - l["cash_cny"])),
        "equity_cny": _round(u["equity_cny"] - l["equity_cny"]),
    }
    same_money = abs(face["deltas"]["cash_cny"]) <= MONEY_TOL

    share_of_printed = _round(100.0 * u["cash_cny"] / u["equity_cny"], 2) if u["equity_cny"] else None
    face["ratio"] = {
        "printed_share_pct": l["share_pct"],
        "share_of_printed_equity_pct": share_of_printed,
        "gap_pp": (_round(share_of_printed - l["share_pct"], 2)
                   if (share_of_printed is not None and l["share_pct"] is not None) else None),
    }

    rate = ((block.get("vehicle") or {}).get("rate_pct_per_year"))
    face["idle_cash"] = {
        "rate_pct_per_year": rate,
        "printed_cny_per_year": _round(block.get("cny_per_year")),
        "corrected_cny_per_year": (_round(u["cash_cny"] * rate / 100.0)
                                   if rate is not None else None),
        "overstated_cny_per_year": (
            _round(block.get("cny_per_year") - u["cash_cny"] * rate / 100.0)
            if (rate is not None and block.get("cny_per_year") is not None) else None),
    }

    # Per-seat composition change, joined on the trader id (both faces carry it).
    old = {a.get("trader"): a for a in (cash_face.get("accounts") or [])}
    new = {t.get("trader"): (t.get("capital_cny") or {}) for t in (export.get("traders") or [])}
    moved = []
    for tid in sorted(set(old) | set(new)):
        o, n = old.get(tid) or {}, new.get(tid) or {}
        oc, nc = o.get("cash_cny"), n.get("cash")
        if oc is None or nc is None:
            moved.append({"trader": tid, "readable": False})
            continue
        moved.append({
            "trader": tid,
            "readable": True,
            "cash_old_cny": _round(oc), "cash_new_cny": _round(nc),
            "cash_delta_cny": _round(nc - oc),
            "positions_old_cny": _round((o.get("equity_cny") or 0) - oc),
            "positions_new_cny": _round(n.get("positions_value")),
            "equity_delta_cny": _round((n.get("equity") or 0) - (o.get("equity_cny") or 0)),
        })
    face["moved"] = moved
    readable = [m for m in moved if m.get("readable")]
    face["moved_closure"] = {
        "n_traders": len(moved), "n_readable": len(readable),
        "cash_delta_sum_cny": _round(sum(m["cash_delta_cny"] for m in readable)),
        "positions_delta_sum_cny": _round(sum((m["positions_new_cny"] or 0)
                                              - (m["positions_old_cny"] or 0) for m in readable)),
        "equity_delta_sum_cny": _round(sum(m["equity_delta_cny"] for m in readable)),
    }

    # Third-party corroboration: the face that already adjudicated the 2026-11-27 reprint
    # names the same two stamps and prints the same positions change per trader.
    xc = {"face": SLOT_FACE, "present": os.path.exists(paths["slot_face"])}
    if xc["present"]:
        slot = load_json(paths["slot_face"])
        pos = eq = 0.0
        n = 0
        for t in (slot.get("traders") or []):
            for pair in (t.get("pairs") or []):
                if str(pair.get("cutoff")) != str(face["evidence_cutoff"]):
                    continue
                pos += float(pair.get("positions_value_change") or 0.0)
                eq += float(pair.get("equity_change") or 0.0)
                n += 1
        xc.update({"pair_cutoff": face["evidence_cutoff"], "n_pairs": n,
                   "positions_delta_sum_cny": _round(pos), "equity_delta_sum_cny": _round(eq),
                   "slot_verdict": slot.get("verdict")})
        xc["agrees"] = bool(
            n and abs(pos - face["moved_closure"]["positions_delta_sum_cny"]) <= MONEY_TOL
            and abs(eq - face["moved_closure"]["equity_delta_sum_cny"]) <= MONEY_TOL)
    else:
        xc["agrees"] = None
    face["crosscheck"] = xc

    # What a human actually sees: section-scoped text legs.
    section = ""
    if os.path.exists(paths["page_md"]):
        with io.open(paths["page_md"], encoding="utf-8") as fh:
            section = page_section(fh.read())
    face["page_text"] = {
        "section_found": bool(section),
        "prints_upper_amount": ("¥" + _fmt_cny(u["cash_cny"])) in section,
        "prints_lower_amount": ("¥" + _fmt_cny(l["cash_cny"])) in section,
        "prints_lower_ratio": (str(l["share_pct"]) in section) if l["share_pct"] is not None else False,
    }
    prints_both = (face["page_text"]["prints_upper_amount"]
                   and face["page_text"]["prints_lower_amount"]
                   and not same_money)

    if same_money:
        face["verdict"] = "ONE_PAGE_ONE_VINTAGE"
        face["readings"] = (
            "两行读的是同一次打印（现金 %s 元）——没有两代问题。"
            % _fmt_cny(u["cash_cny"]))
    elif face["sha_probe"]["match"]:
        # The stale-copy excuse is only available while the input fingerprint differs.
        # Same fingerprint and different money is arithmetic, whatever the page prints.
        face["verdict"] = "PARTIAL_MISMATCH"
        face["readings"] = (
            "两边输入指纹相同却给出不同现金（差 %s 元）——这是算术分歧，不是两代，"
            "不能按陈旧放过。" % _fmt_cny(abs(face["deltas"]["cash_cny"])))
    elif prints_both:
        face["verdict"] = "ONE_PAGE_TWO_VINTAGES"
        face["readings"] = (
            "同一节同一种「六员现金」印了两个数：上行 %s（%s），下行 %s（%s），差 %s 元。"
            "下行的输入指纹已不是今天的导出（%s vs %s），它量的是 %s 那次打印。"
            % (_fmt_cny(u["cash_cny"]), u["vintage"] or "未标",
               _fmt_cny(l["cash_cny"]), l["vintage"] or "未标",
               _fmt_cny(abs(face["deltas"]["cash_cny"])),
               "同一" if face["sha_probe"]["match"] else "不同",
               "同一指纹" if face["sha_probe"]["match"] else "已换面",
               l["vintage"] or "未标"))
    elif not face["sha_probe"]["match"]:
        face["verdict"] = "PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE"
        face["readings"] = (
            "页面只印了今天这一次打印（%s 元）——读者安全；但 %s 自己仍记着旧输入（差 %s 元），"
            "下次谁引用它谁就再中一次。"
            % (_fmt_cny(u["cash_cny"]), CASH_FACE,
               _fmt_cny(abs(face["deltas"]["cash_cny"]))))
    else:
        face["verdict"] = "PARTIAL_MISMATCH"
        face["readings"] = (
            "两边输入指纹相同却给出不同现金（差 %s 元）——这是算术分歧，不是两代，"
            "不能按陈旧放过。" % _fmt_cny(abs(face["deltas"]["cash_cny"])))

    face["honest"] = [
        "本面只判「页面上这两行是不是同一次打印」，不判哪一次打印是对的——"
        "那次升级（半仓补满）的 adjudication 归 results/paper_slot_restatement_audit.json。",
        "券商实际可做逆回购的最小申报金额属交易规则，本面未核验；折算按同一条已发布的车。",
        "「占权益」的百分比在页面里是下行面自己算的；本面另算一遍是为了指出它与上行两个数"
        "对不上，不是要用本面的算法替换那一行的口径。",
        "改页面的动作（把下行换成当日面或给两行各自点名年代）属共享面，本面只测量。",
    ]
    return face


def render(face: dict) -> str:
    if face["verdict"] == "UNREADABLE":
        return ("# CEO 一页纸：同一种现金印了两遍？\n\n"
                "读不到：%s\n\n缺面不印 0，也不判词。\n" % ", ".join(face.get("missing") or []))
    u, l = face["pair"]["upper_line"], face["pair"]["lower_line"]
    d, r, ic = face["deltas"], face["ratio"], face["idle_cash"]
    out = []
    out.append("# CEO 一页纸：同一种「六员现金」印了两个数\n")
    out.append("generated %s | evidence_cutoff %s | 判词 **%s**"
               % (face.get("generated") or "-", face.get("evidence_cutoff"), face["verdict"]))
    out.append("")
    out.append(face["readings"])
    out.append("")
    out.append("## 两个数各自是谁（r2226：同一句里两个词各自点名对象）")
    out.append("")
    out.append("| 页面上的行 | 现金 | 权益 | 出处面 | 那面自己的时刻 |")
    out.append("|---|---|---|---|---|")
    out.append("| 六员合计（上一行） | ¥%s | ¥%s | `%s` | %s |"
               % (_fmt_cny(u["cash_cny"]), _fmt_cny(u["equity_cny"]),
                  u["source"], u["vintage"] or "未标"))
    out.append("| 这笔现金值多少（下一行） | ¥%s | ¥%s | `%s` | %s |"
               % (_fmt_cny(l["cash_cny"]), _fmt_cny(l["equity_cny"]),
                  l["source"], l["vintage"] or "未标"))
    out.append("")
    out.append("## 差额")
    out.append("")
    out.append("- 现金 **%s 元**、持仓 **%s 元**、权益 **%s 元**（上行 − 下行；"
               "现金与持仓的变动相加等于权益变动）"
               % (_fmt_cny(d["cash_cny"]), _fmt_cny(d["positions_cny"]),
                  _fmt_cny(d["equity_cny"])))
    out.append("- 输入指纹：下行面记的导出指纹 %s 今天导出的指纹 %s"
               % ("等于" if face["sha_probe"]["match"] else "不是",
                  face["sha_probe"]["current_export_sha256"][:12]))
    if r.get("gap_pp") is not None:
        out.append("- 下行印的「占权益 %s%%」不是它上面那两个数的比：现金 ¥%s / 权益 ¥%s = **%s%%**"
                   "（差 %s pp）"
                   % (r["printed_share_pct"], _fmt_cny(u["cash_cny"]),
                      _fmt_cny(u["equity_cny"]), r["share_of_printed_equity_pct"],
                      r["gap_pp"]))
    if ic.get("corrected_cny_per_year") is not None:
        out.append("- 同一个利率（%s%%/年）压在今天的现金上：**¥%s/年**；"
                   "页面印的是 **¥%s/年**——多算 **¥%s/年**"
                   % (ic["rate_pct_per_year"], _fmt_cny(ic["corrected_cny_per_year"]),
                      _fmt_cny(ic["printed_cny_per_year"] or 0),
                      _fmt_cny(ic["overstated_cny_per_year"] or 0)))
    out.append("")
    out.append("## 谁动了（两次打印之间）")
    out.append("")
    out.append("| 账户 | 现金 旧→新 | Δ现金 | 持仓 旧→新 | Δ权益 |")
    out.append("|---|---|---|---|---|")
    for m in face["moved"]:
        if not m.get("readable"):
            out.append("| %s | 读不到 | — | — | — |" % m["trader"])
            continue
        out.append("| %s | ¥%s → ¥%s | %s | ¥%s → ¥%s | %s |"
                   % (m["trader"], _fmt_cny(m["cash_old_cny"]), _fmt_cny(m["cash_new_cny"]),
                      _fmt_cny(m["cash_delta_cny"]),
                      _fmt_cny(m["positions_old_cny"]), _fmt_cny(m["positions_new_cny"]),
                      _fmt_cny(m["equity_delta_cny"])))
    out.append("")
    mc = face["moved_closure"]
    out.append("合计（%d/%d 户可读）：Δ现金 %s、Δ持仓 %s、Δ权益 %s。"
               % (mc["n_readable"], mc["n_traders"], _fmt_cny(mc["cash_delta_sum_cny"]),
                  _fmt_cny(mc["positions_delta_sum_cny"]),
                  _fmt_cny(mc["equity_delta_sum_cny"])))
    xc = face["crosscheck"]
    if xc.get("present"):
        out.append("")
        out.append("## 与重述面的对照（第三方同一次打印）")
        out.append("")
        out.append("- `%s` 对同一个 cutoff 的 %d 对打印给出 Δ持仓 %s、Δ权益 %s → %s"
                   % (xc["face"], xc["n_pairs"], _fmt_cny(xc["positions_delta_sum_cny"]),
                      _fmt_cny(xc["equity_delta_sum_cny"]),
                      "逐分相合" if xc.get("agrees") else "**对不上**（本面不替它圆场）"))
    out.append("")
    out.append("## 读者该怎么办")
    out.append("")
    out.append("- 想知道「今天这本账有多少现金」，读**上一行**（当日导出）。")
    out.append("- 「这笔现金按车值多少」这一行在它被重算之前，回答的是**旧那次打印**的钱，"
               "不要拿它做今天的决定。")
    out.append("- 页面自身能怎么修（属共享面，本面只建议）：下行要么改读当日面，"
               "要么把两行的年代各自印出来。")
    out.append("")
    out.append("## 边界（本面不主张的）")
    out.append("")
    for h in face["honest"]:
        out.append("- " + h)
    out.append("")
    return "\n".join(out) + "\n"


def write_face(root: str) -> dict:
    import datetime
    face = measure(root)
    face["generated"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _dump(face, _p(root, OUT))
    page = render(face)
    os.makedirs(os.path.dirname(_p(root, PAGE_OUT)), exist_ok=True)
    with io.open(_p(root, PAGE_OUT), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    return face


def check(root: str) -> int:
    path = _p(root, OUT)
    if not os.path.exists(path):
        print("STALE face missing: %s -- run the script to publish it" % OUT)
        return 3
    published = load_json(path)
    fresh = measure(root)
    if fresh["verdict"] == "UNREADABLE":
        print("STALE: inputs unreadable (%s)" % ", ".join(fresh["missing"]))
        return 3
    moved = [k for k in ("cash_face", "export")
             if (published.get("inputs", {}).get(k, {}) or {}).get("sha256")
             != (fresh.get("inputs", {}).get(k, {}) or {}).get("sha256")]
    if moved:
        print("STALE: input face(s) changed since this face was written: %s" % ", ".join(moved))
        return 3
    bad = []
    for key in ("verdict", "deltas", "ratio", "idle_cash", "sha_probe", "moved_closure"):
        if published.get(key) != fresh.get(key):
            bad.append(key)
    if bad:
        print("CHECK FAILED: same inputs, different %s" % ", ".join(bad))
        return 4
    want = render(published if published.get("generated") else fresh)
    page_path = _p(root, PAGE_OUT)
    if not os.path.exists(page_path):
        print("CHECK FAILED: page missing: %s" % PAGE_OUT)
        return 4
    with io.open(page_path, encoding="utf-8") as fh:
        got = fh.read()
    if got != want:
        print("CHECK FAILED: %s is not what the face renders (re-run to republish)" % PAGE_OUT)
        return 4
    print("OK %s -- %s" % (published["verdict"], published["readings"]))
    return 0


# ---------------------------------------------------------------- offline fixtures

def _fixture(root: str, *, cash_old=3707315.83, cash_new=3345806.06,
             export_sha="a" * 64) -> None:
    def w(rel, obj):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)

    eq_old = cash_old + 2227428.16
    eq_new = cash_new + 2554699.11
    w(EXPORT, {
        "schema": "t35_paper_export_v1", "export_date": "2026-11-27",
        "evidence_cutoff": "2026-11-27", "generated_from_state_updated": "2026-11-28 22:20:14",
        "traders": [
            {"trader": "A", "capital_cny": {"equity": eq_new, "positions_value": 2554699.11,
                                            "cash": cash_new}},
            {"trader": "B", "capital_cny": {"equity": 1000000.0, "positions_value": 0.0,
                                            "cash": 1000000.0}},
        ],
    })
    w(CASH_FACE, {
        "face": "paper_cash_value", "asof": "2026-11-28T11:33:45+08:00",
        "export_date": "2026-11-27", "evidence_cutoff": "2026-11-27",
        "inputs": {"export": {"path": EXPORT, "sha256": export_sha}},
        "accounts": [
            {"trader": "A", "cash_cny": cash_old, "equity_cny": eq_old},
            {"trader": "B", "cash_cny": 1000000.0, "equity_cny": 1000000.0},
        ],
        "totals": {"cash_cny": cash_old, "equity_cny": eq_old, "share_pct": 62.468},
    })
    w(SLOT_FACE, {
        "face": "paper_slot_restatement_audit", "verdict": "HALF_SLOTS_WERE_FILLED_IN",
        "evidence_cutoff": "2026-11-27",
        "traders": [
            {"trader": "A", "pairs": [{"cutoff": "2026-11-27",
                                       "positions_value_change": 2554699.11 - 2227428.16,
                                       "equity_change": eq_new - eq_old}]},
            {"trader": "B", "pairs": [{"cutoff": "2026-11-27",
                                       "positions_value_change": 0.0, "equity_change": 0.0}]},
        ],
    })
    w(PAGE_JSON, {
        "schema": "ceo-live-usage/v2", "generated": "2026-11-28T22:26:08",
        "rollup": {"n_traders": 2, "equity_cny": eq_new, "cash_cny": cash_new,
                   "positions_cny": 2554699.11, "source": EXPORT},
        "paper_cash": {"present": True, "path": CASH_FACE, "cash_cny": cash_old,
                       "equity_cny": eq_old, "share_pct": 62.468, "cny_per_year": 65582.42,
                       "vehicle": {"rate_pct_per_year": 1.769, "contract": "GC001 daily roll"}},
    })
    md = ("# 页\n\n## ③ 六员分配与当前持仓\n\n"
          "- **六员合计：权益 ¥%s**；其中持仓 ¥%s / 现金 ¥%s；较 2026-11-27 收盘 +¥0\n"
          "  - **这笔现金按已发布的车值多少**：现金 ¥%s 在模型里按 0 计息（占权益 62.468%%）"
          "；按桌面已发布的 GC001 daily roll 车 1.769%%/年折算约 **¥%s/年**。\n\n"
          "## ④ 决策链版本横幅\n\n- v1 基线版：PENDING\n"
          % (_fmt_cny(eq_new), _fmt_cny(2554699.11), _fmt_cny(cash_new),
             _fmt_cny(cash_old), _fmt_cny(65582.42)))
    p = os.path.join(root, PAGE_MD)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(md)


def selftest() -> int:
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))

    # L1: the real shape -- two printings on one page, with the three deltas closed.
    tmp = tempfile.mkdtemp(prefix="cptv1_")
    try:
        _fixture(tmp)
        f = measure(tmp)
        ok("L1 two printings -> ONE_PAGE_TWO_VINTAGES with the cash gap on the face",
           f["verdict"] == "ONE_PAGE_TWO_VINTAGES"
           and abs(f["deltas"]["cash_cny"] + 361509.77) <= MONEY_TOL
           and f["sha_probe"]["match"] is False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L2: same bytes, same cash -> one vintage (and the face must not excuse a stale sha).
    tmp = tempfile.mkdtemp(prefix="cptv2_")
    try:
        _fixture(tmp, cash_old=3345806.06, export_sha="?")
        f = measure(tmp)
        sha = f["inputs"]["export"]["sha256"]
        _fixture(tmp, cash_old=3345806.06, export_sha=sha)
        f = measure(tmp)
        ok("L2 equal cash + matching fingerprint -> ONE_PAGE_ONE_VINTAGE",
           f["verdict"] == "ONE_PAGE_ONE_VINTAGE" and f["sha_probe"]["match"] is True
           and abs(f["deltas"]["cash_cny"]) <= MONEY_TOL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L3: different money while the fingerprint matches is arithmetic, never a vintage.
    tmp = tempfile.mkdtemp(prefix="cptv3_")
    try:
        _fixture(tmp)
        sha = sha256_file(os.path.join(tmp, EXPORT))
        _fixture(tmp, export_sha=sha)
        f = measure(tmp)
        ok("L3 differing cash with a matching fingerprint -> PARTIAL_MISMATCH (not excused)",
           f["verdict"] == "PARTIAL_MISMATCH" and f["sha_probe"]["match"] is True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L4: a missing source face is UNREADABLE + check rc3, and never prints zero.
    tmp = tempfile.mkdtemp(prefix="cptv4_")
    try:
        _fixture(tmp)
        os.remove(os.path.join(tmp, CASH_FACE))
        f = measure(tmp)
        rc = check(tmp)
        ok("L4 missing cash face -> UNREADABLE and check rc3 (no zero, no verdict)",
           f["verdict"] == "UNREADABLE" and CASH_FACE in f["missing"] and rc == 3
           and "¥0" not in render(f))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L5: check rc0 on a fresh face, rc4 when a published money field is edited.
    tmp = tempfile.mkdtemp(prefix="cptv5_")
    try:
        _fixture(tmp)
        write_face(tmp)
        before = check(tmp)
        pub = load_json(os.path.join(tmp, OUT))
        pub["deltas"]["cash_cny"] = 0.0
        _dump(pub, os.path.join(tmp, OUT))
        after = check(tmp)
        ok("L5 check rc0 fresh / rc4 on a hand-edited delta", before == 0 and after == 4)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L6: the page must render from the face (r2276: a render-only bug otherwise ships).
    tmp = tempfile.mkdtemp(prefix="cptv6_")
    try:
        _fixture(tmp)
        f = measure(tmp)
        f["generated"] = "2026-11-29T00:00:00+08:00"
        text = render(f)
        ok("L6 the page renders from the face and carries its verdict + both owners",
           "ONE_PAGE_TWO_VINTAGES" in text and CASH_FACE in text and "谁动了" in text)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L7: page that prints only today's line -> reader-safe verdict, not "two vintages".
    tmp = tempfile.mkdtemp(prefix="cptv7_")
    try:
        _fixture(tmp)
        p = os.path.join(tmp, PAGE_MD)
        with io.open(p, encoding="utf-8") as fh:
            text = fh.read()
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(re.sub(r"\n  - \*\*这笔现金按已发布的车值多少\*\*.*\n", "\n", text))
        f = measure(tmp)
        ok("L7 a page printing one line -> PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE",
           f["verdict"] == "PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L8: the per-seat table must close on the headline deltas.
    tmp = tempfile.mkdtemp(prefix="cptv8_")
    try:
        _fixture(tmp)
        f = measure(tmp)
        mc = f["moved_closure"]
        ok("L8 per-seat deltas close on the headline (cash and equity)",
           abs(mc["cash_delta_sum_cny"] - f["deltas"]["cash_cny"]) <= MONEY_TOL
           and abs(mc["equity_delta_sum_cny"] - f["deltas"]["equity_cny"]) <= MONEY_TOL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L9: the corrected idle-cash number is the rate on today's cash, and the overstated
    #     amount is the difference from what the page printed.
    tmp = tempfile.mkdtemp(prefix="cptv9_")
    try:
        _fixture(tmp)
        f = measure(tmp)
        ic = f["idle_cash"]
        want = round(f["pair"]["upper_line"]["cash_cny"] * 1.769 / 100.0, 2)
        ok("L9 corrected idle-cash = rate x today's cash; overstated = printed - corrected",
           abs(ic["corrected_cny_per_year"] - want) <= MONEY_TOL
           and abs(ic["overstated_cny_per_year"] - (65582.42 - want)) <= MONEY_TOL)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L10: when the adjudicating face disagrees, the face says so instead of agreeing by default.
    tmp = tempfile.mkdtemp(prefix="cptv10_")
    try:
        _fixture(tmp)
        slot = load_json(os.path.join(tmp, SLOT_FACE))
        slot["traders"][0]["pairs"][0]["positions_value_change"] = 0.0
        _dump(slot, os.path.join(tmp, SLOT_FACE))
        f = measure(tmp)
        ok("L10 a disagreeing slot face is named (crosscheck agrees=False, not silently OK)",
           f["crosscheck"].get("agrees") is False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L11: the text legs read the section, not the whole page -- the same amount printed in
    #      another section must not satisfy them (r2208 shape).
    tmp = tempfile.mkdtemp(prefix="cptv11_")
    try:
        _fixture(tmp)
        p = os.path.join(tmp, PAGE_MD)
        with io.open(p, encoding="utf-8") as fh:
            text = fh.read()
        head, tail = text.split("## ④", 1)
        tail = "## ④" + tail + ("\n- 这笔现金按已发布的车值多少：现金 ¥%s 占权益 62.468%%\n"
                                % _fmt_cny(3707315.83))
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(head.replace("¥" + _fmt_cny(3707315.83), "¥0") + tail)
        f = measure(tmp)
        ok("L11 the slice does not borrow a match from another section",
           f["verdict"] == "PAGE_PRINTS_ONE_SOURCE_FACE_STILL_STALE"
           and f["page_text"]["prints_lower_amount"] is False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # L12: a page whose JSON is unreadable is UNREADABLE, and check refuses to pass it.
    tmp = tempfile.mkdtemp(prefix="cptv12_")
    try:
        _fixture(tmp)
        os.remove(os.path.join(tmp, PAGE_JSON))
        f = measure(tmp)
        rc = check(tmp)
        ok("L12 missing page JSON -> UNREADABLE and check rc3",
           f["verdict"] == "UNREADABLE" and rc == 3)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, c in checks if c)
    for name, c in checks:
        print("[%s] %s" % ("PASS" if c else "FAIL", name))
    print("-- %d/%d PASS" % (passed, len(checks)))
    return 0 if passed == len(checks) else 1


def main(argv) -> int:
    if not argv or argv[0] == "run":
        face = write_face(ROOT)
        print(render(face), end="")
        return 0
    cmd = argv[0]
    if cmd == "--selftest":
        return selftest()
    if cmd == "--check":
        return check(ROOT)
    if cmd in ("--json", "json"):
        print(json.dumps(measure(ROOT), ensure_ascii=False, indent=1))
        return 0
    print("usage: ceo_page_two_vintages.py [run|--check|--selftest|--json]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
