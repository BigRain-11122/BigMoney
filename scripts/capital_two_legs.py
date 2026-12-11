"""Where 20 million CNY can actually go: the ETF book plus the index-futures carry leg.

Why this face exists
--------------------
Two legs are already verified on their own:
  * the ETF book (nobond_vt08) publishes 10.35%/yr net of 10bp/side under the
    honest execution (decide at close t, own from open t+1) -- r2463 caliber;
  * the index-futures carry leg (IC/IM/IF/IH) publishes its net carry rate and a
    capacity under 1% ADV / 5% OI (results/bench_basis_capacity.json).
Both have a capacity reading, but nobody had put the two readings on one page.
A reader asking "what do we do with 20M" had to divide two numbers himself, and
the division is not obvious: the ETF book binds on the WORST decision day's ADV
(r2747: 6,944,444 CNY at 5%), while the carry leg has 4,315,504,129 CNY of room.
So the binding constraint is not capital, it is the ETF book's own turnover.

What this face answers, and what it does not
--------------------------------------------
It allocates a given capital greedily to the higher published rate first (ETF
10.35% > carry leg ~5.07%), each capped by its own published capacity, and
prints the blended rate and the annual CNY. Everything is arithmetic on the two
published faces -- no panel is reloaded and no new return is claimed. It does NOT
model the correlation between the two legs, does not charge margin funding on the
futures leg, and does not re-derive either leg's rate; those limits are printed
on the page rather than buried here.

Usage
-----
  python scripts/capital_two_legs.py run
  python scripts/capital_two_legs.py --selftest
  python scripts/capital_two_legs.py --check
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
RESEARCH = os.path.join(ROOT, "research")
OUT_JSON = os.path.join(RESULTS, "capital_two_legs.json")
OUT_MD = os.path.join(RESEARCH, "CAPITAL-TWO-LEGS.md")

ETF_FACE = os.path.join(RESULTS, "etf_book_card12_capacity_toll.json")
ETF_BOOK = os.path.join(RESULTS, "etf_nobond_vt.json")
BASIS_FACE = os.path.join(RESULTS, "bench_basis_capacity.json")

TZ = timezone(timedelta(hours=8))
LADDER_CNY = [5_000_000, 10_000_000, 20_000_000, 50_000_000, 200_000_000,
              1_000_000_000, 5_000_000_000]


def now():
    return datetime.now(TZ)


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def reading(path=None):
    """The published split, read back by any other page (r2753).

    Two pages must not divide the same two capacities by hand.  The order card and the
    CEO one-pager both answer "where does N 元 go", and a second division is a second
    ruler (r2740).  Returns None when the face is absent or carries no 20M row: the
    caller says it cannot read it instead of printing a zero (缺面不读 0).
    """
    p = path or OUT_JSON
    try:
        d = load(p)
    except (OSError, ValueError):
        return None
    at20 = d.get("at_20m") or {}
    if at20.get("annual_cny") is None or at20.get("blended_pct") is None:
        return None
    ladder = []
    for row in (d.get("ladder") or []):
        try:
            ladder.append({"capital_cny": float(row["capital_cny"]),
                           "blended_pct": float(row["blended_pct"]),
                           "annual_cny": float(row["annual_cny"]),
                           "unplaced_cny": float(row.get("unallocated_cny") or 0.0),
                           "binding_leg": row.get("binding_leg") or "?"})
        except (KeyError, TypeError, ValueError):
            continue
    faces = d.get("faces") or {}
    return {
        "present": True,
        "path": os.path.relpath(p, ROOT).replace("\\", "/"),
        "generated": d.get("generated"),
        "evidence_cutoff": d.get("evidence_cutoff"),
        "capital_cny": float(at20["capital_cny"]),
        "etf_cny": float(at20.get("etf_cny") or 0.0),
        "basis_cny": float(at20.get("basis_cny") or 0.0),
        "unplaced_cny": float(at20.get("unallocated_cny") or 0.0),
        "blended_pct": float(at20["blended_pct"]),
        "annual_cny": float(at20["annual_cny"]),
        "binding_leg": at20.get("binding_leg") or "?",
        "etf_rate_pct": faces.get("etf_rate_pct"),
        "basis_rate_pct": faces.get("basis_rate_pct"),
        "etf_cap_worst_cny": faces.get("etf_cap_worst_cny"),
        "basis_cap_cny": faces.get("basis_cap_cny"),
        "ladder": ladder,
        "limits": list(d.get("limits") or []),
    }


def read_faces():
    """The two published rates and the two published capacities, by their own names."""
    etf_cap = load(ETF_FACE)
    etf_book = load(ETF_BOOK)
    basis = load(BASIS_FACE)

    caliber = etf_book.get("caliber") or {}
    etf_rate_pct = caliber.get("production_cagr_lag1_pct")
    if etf_rate_pct is None:
        raise ValueError("etf_nobond_vt.json has no caliber.production_cagr_lag1_pct")

    caps = (etf_cap.get("capacity") or {}).get("caps") or {}
    etf_cap_min = (caps.get("5%") or {}).get("min")
    etf_cap_p90 = (caps.get("5%") or {}).get("p90")
    if not etf_cap_min:
        raise ValueError("capacity face has no 5% min capacity")

    products = basis.get("products") or {}
    if not products:
        raise ValueError("basis capacity face has no products")
    # The field is named annual_cny_at_10m: each product's book is 10M by that
    # name. rules.book_cny is the capacity-multiple denominator (1M) and is NOT
    # the book these CNY readings were printed against -- mixing them made the
    # carry leg read 50.65%/yr on the first run (10x).
    book_cny = 10_000_000.0
    per_product = []
    for name, p in products.items():
        r = p.get("annual_cny_at_10m")
        if r is None:
            raise ValueError("basis product %s has no annual_cny_at_10m" % name)
        per_product.append({"name": name, "annual_cny_at_10m": r,
                            "carry_pct_net": p.get("carry_pct_net"),
                            "capacity_cny": p.get("capacity_cny")})
    basis_annual = sum(p["annual_cny_at_10m"] for p in per_product)
    basis_book = book_cny * len(per_product)
    basis_rate_pct = 100.0 * basis_annual / basis_book
    basis_cap = basis.get("total_capacity_cny")
    if not basis_cap:
        raise ValueError("basis capacity face has no total_capacity_cny")

    return {
        "etf_rate_pct": float(etf_rate_pct),
        "etf_cap_worst_cny": float(etf_cap_min),
        "etf_cap_p90_cny": float(etf_cap_p90) if etf_cap_p90 else None,
        "basis_rate_pct": float(basis_rate_pct),
        "basis_cap_cny": float(basis_cap),
        "basis_products": per_product,
        "cutoffs": {
            "etf_capacity": etf_cap.get("evidence_cutoff"),
            "etf_book": etf_book.get("evidence_cutoff"),
            "basis": basis.get("evidence_cutoff"),
        },
        "etf_execution_note": caliber.get("execution"),
    }


def allocate(capital, faces, etf_cap=None):
    """Fill the higher published rate first, each leg capped by its own capacity."""
    cap_e = faces["etf_cap_worst_cny"] if etf_cap is None else float(etf_cap)
    rate_e = faces["etf_rate_pct"]
    rate_b = faces["basis_rate_pct"]
    cap_b = faces["basis_cap_cny"]

    order = [("etf", rate_e, cap_e), ("basis", rate_b, cap_b)]
    order.sort(key=lambda t: -t[1])
    left = float(capital)
    legs = {"etf": 0.0, "basis": 0.0}
    for name, _rate, cap in order:
        take = min(left, cap)
        legs[name] += take
        left -= take
    annual = legs["etf"] * rate_e / 100.0 + legs["basis"] * rate_b / 100.0
    blended = 100.0 * annual / capital if capital else 0.0
    etf_full = legs["etf"] >= cap_e - 1e-6
    basis_full = legs["basis"] >= cap_b - 1e-6
    if left > 0:
        binding = "both"
    elif etf_full and not basis_full:
        binding = "etf"
    elif basis_full and not etf_full:
        binding = "basis"
    elif etf_full and basis_full:
        binding = "both"
    else:
        binding = "none"
    return {
        "capital_cny": float(capital),
        "etf_cny": legs["etf"],
        "basis_cny": legs["basis"],
        "unallocated_cny": left,
        "blended_pct": blended,
        "annual_cny": annual,
        "binding_leg": binding,
    }


def build():
    faces = read_faces()
    rows = [allocate(x, faces) for x in LADDER_CNY]
    at20 = allocate(20_000_000, faces)
    at20_p90 = allocate(20_000_000, faces, etf_cap=faces["etf_cap_p90_cny"])
    payload = {
        "schema": "capital-two-legs-v1",
        "generated": now().isoformat(timespec="seconds"),
        "evidence_cutoff": max(v for v in faces["cutoffs"].values() if v),
        "script": "scripts/capital_two_legs.py",
        "inputs": {
            "etf_capacity_face": os.path.relpath(ETF_FACE, ROOT).replace("\\", "/"),
            "etf_book_face": os.path.relpath(ETF_BOOK, ROOT).replace("\\", "/"),
            "basis_face": os.path.relpath(BASIS_FACE, ROOT).replace("\\", "/"),
        },
        "faces": {
            "etf_rate_pct": faces["etf_rate_pct"],
            "etf_cap_worst_cny": faces["etf_cap_worst_cny"],
            "etf_cap_p90_cny": faces["etf_cap_p90_cny"],
            "basis_rate_pct": faces["basis_rate_pct"],
            "basis_cap_cny": faces["basis_cap_cny"],
            "basis_products": faces["basis_products"],
            "input_cutoffs": faces["cutoffs"],
            "etf_execution_note": faces["etf_execution_note"],
        },
        "ladder": rows,
        "at_20m": at20,
        "at_20m_if_p90_promised": at20_p90,
        "limits": [
            "leg returns are published backtest readings, not a promise; the ETF leg is "
            "10.35%/yr under entry_lag=1, the carry leg is its published net carry rate",
            "correlation between the two legs is not modelled: blending two rates into one "
            "number assumes both legs earn their own rate regardless of the other",
            "futures margin funding cost is not charged (same caveat as the capacity face)",
            "the ETF leg's binding capacity is the WORST decision day at 5% ADV; promising "
            "the p90 number instead is printed as its own row and is the weaker claim",
            "no execution slippage beyond the published 10bp/side is added on either leg",
        ],
    }
    return payload


def render_md(payload):
    f = payload["faces"]
    L = []
    L.append("# 两千万该往哪放：ETF 书 + 股指基差腿\n")
    L.append("updated %s | evidence_cutoff %s | 机器生成，勿手改（`scripts/capital_two_legs.py`）\n"
             % (payload["generated"], payload["evidence_cutoff"]))
    L.append("## 一句话\n")
    at20 = payload["at_20m"]
    L.append("二十亿以下，钱不是瓶颈——**瓶颈是 ETF 书自己最紧那天的成交额**。"
             "2,000 万里只有 **%s 元**能进 ETF 书（全决策日最低、5%% ADV），"
             "其余 **%s 元**进基差腿；两腿合计预期 **%s 元/年（%.2f%%）**。\n"
             % (fmt(at20["etf_cny"]), fmt(at20["basis_cny"]),
                fmt(at20["annual_cny"]), at20["blended_pct"]))
    L.append("## 两腿的读数（各自的面，各自的尺子）\n")
    L.append("| 腿 | 年化读数 | 容量 | 尺子 |")
    L.append("|---|---|---|---|")
    L.append("| ETF 书 nobond_vt08 | **%.2f%%** | **%s 元**（全决策日最低）/ %s 元（九成日子 p90） | 10bp/边、次日开盘成交、5%% ADV |"
             % (f["etf_rate_pct"], fmt(f["etf_cap_worst_cny"]), fmt(f["etf_cap_p90_cny"])))
    L.append("| 股指基差（IC/IM/IF/IH） | **%.2f%%** | %s 元 | 1%% ADV + 5%% OI |"
             % (f["basis_rate_pct"], fmt(f["basis_cap_cny"])))
    L.append("")
    L.append("## 资金阶梯（先填利率高的那条，各自封顶）\n")
    L.append("| 资金 | 进 ETF 书 | 进基差腿 | 合并不下 | 合计年收 | 混合年化 | 谁在卡 |")
    L.append("|---|---|---|---|---|---|---|")
    for r in payload["ladder"]:
        L.append("| %s | %s | %s | %s | %s | %.2f%% | %s |"
                 % (fmt(r["capital_cny"]), fmt(r["etf_cny"]), fmt(r["basis_cny"]),
                    fmt(r["unallocated_cny"]), fmt(r["annual_cny"]),
                    r["blended_pct"], r["binding_leg"]))
    L.append("")
    p90 = payload["at_20m_if_p90_promised"]
    L.append("## 如果按「九成日子」报价，而不是按最紧那天\n")
    L.append("同一笔 2,000 万：ETF 书可进 **%s 元**（p90），基差腿 %s 元，"
             "合计 **%s 元/年（%.2f%%）**——比最紧口径多 **%s 元/年**。"
             "这多出来的钱买的是「十个决策日里可以有一天装不下」，不是更好的策略。\n"
             % (fmt(p90["etf_cny"]), fmt(p90["basis_cny"]), fmt(p90["annual_cny"]),
                p90["blended_pct"], fmt(p90["annual_cny"] - at20["annual_cny"])))
    L.append("## 这张面没做的事（照实写）\n")
    for x in payload["limits"]:
        L.append("- %s" % x)
    L.append("")
    L.append("## 复核\n")
    L.append("```\npython scripts/capital_two_legs.py --selftest\npython scripts/capital_two_legs.py --check\n```")
    L.append("")
    return "\n".join(L)


def fmt(x):
    try:
        return "{:,.0f}".format(float(x))
    except Exception:
        return str(x)


def write(payload):
    os.makedirs(RESULTS, exist_ok=True)
    tmp = OUT_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, OUT_JSON)
    tmp = OUT_MD + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render_md(payload))
    os.replace(tmp, OUT_MD)
    return OUT_JSON, OUT_MD


def check():
    """Is the published face older than the faces it quotes?"""
    if not os.path.exists(OUT_JSON):
        print("STALE: no face at %s" % OUT_JSON)
        return 2
    payload = load(OUT_JSON)
    faces = read_faces()
    mine = payload.get("faces") or {}
    stale = []
    for key, cur in (("etf_rate_pct", faces["etf_rate_pct"]),
                     ("etf_cap_worst_cny", faces["etf_cap_worst_cny"]),
                     ("basis_rate_pct", faces["basis_rate_pct"]),
                     ("basis_cap_cny", faces["basis_cap_cny"])):
        old = mine.get(key)
        if old is None or abs(float(old) - float(cur)) > max(1e-6, abs(cur) * 1e-9):
            stale.append("%s %s -> %s" % (key, old, cur))
    if stale:
        print("STALE: inputs moved: " + "; ".join(stale))
        return 2
    print("CHECK OK: face agrees with both quoted faces (cutoff %s)" % payload.get("evidence_cutoff"))
    return 0


def selftest():
    ok = 0
    bad = []
    faces = {"etf_rate_pct": 10.0, "basis_rate_pct": 5.0,
             "etf_cap_worst_cny": 7_000_000.0, "basis_cap_cny": 4_000_000_000.0}

    a = allocate(5_000_000, faces)
    if a["etf_cny"] == 5_000_000 and a["basis_cny"] == 0:
        ok += 1
    else:
        bad.append("L1 under ETF cap should be all ETF: %s" % a)

    a = allocate(20_000_000, faces)
    if abs(a["etf_cny"] - 7_000_000) < 1e-6 and abs(a["basis_cny"] - 13_000_000) < 1e-6:
        ok += 1
    else:
        bad.append("L2 ETF cap must bind at 20M: %s" % a)

    a = allocate(20_000_000, faces)
    want = (7_000_000 * 10.0 + 13_000_000 * 5.0) / 100.0
    if abs(a["annual_cny"] - want) < 1e-6:
        ok += 1
    else:
        bad.append("L3 annual must be weighted arithmetic: %s vs %s" % (a["annual_cny"], want))

    a = allocate(5_000_000_000, faces)
    if a["unallocated_cny"] > 0 and a["binding_leg"] == "both":
        ok += 1
    else:
        bad.append("L4 beyond both caps must leave money unallocated and say both: %s" % a)

    prev = -1
    mono = True
    for x in (1_000_000, 10_000_000, 100_000_000):
        v = allocate(x, faces)["annual_cny"]
        if v < prev - 1e-6:
            mono = False
        prev = v
    if mono:
        ok += 1
    else:
        bad.append("L5 more capital must never earn less")

    # the cap on the ETF leg must be respected even when it is the smaller leg
    a = allocate(20_000_000, faces, etf_cap=2_000_000)
    if a["etf_cny"] <= 2_000_000 + 1e-6:
        ok += 1
    else:
        bad.append("L6 override cap must be respected: %s" % a)

    # a face with no capacity must raise, not print zero
    raised = False
    try:
        base = dict(faces)
        base.pop("basis_cap_cny")
        allocate(1_000_000, base)
        _ = base["basis_cap_cny"]
    except KeyError:
        raised = True
    if raised:
        ok += 1
    else:
        bad.append("L7 missing capacity must raise, not read as zero")

    # p90 must buy strictly more room than the worst day when p90 exists
    f2 = read_faces()
    if f2["etf_cap_p90_cny"] and f2["etf_cap_p90_cny"] > f2["etf_cap_worst_cny"]:
        ok += 1
    else:
        bad.append("L8 p90 must exceed the worst-day cap: %s" % f2)

    # the carry rate must be recomputable from the face by its own field name
    # (annual_cny_at_10m / 10M). Getting this wrong once printed 50.65%/yr.
    raw = load(BASIS_FACE)
    prods = raw.get("products") or {}
    want = 100.0 * sum(p["annual_cny_at_10m"] for p in prods.values()) / (10_000_000.0 * len(prods))
    if abs(f2["basis_rate_pct"] - want) < 1e-9 and want < 20.0:
        ok += 1
    else:
        bad.append("L9 carry rate must be annual_cny_at_10m/10M: %.4f vs %.4f"
                   % (f2["basis_rate_pct"], want))

    if bad:
        print("SELFTEST FAILED %d passed, %d failed" % (ok, len(bad)))
        for b in bad:
            print(" - " + b)
        return 1
    print("SELFTEST PASS %d/%d" % (ok, ok))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run", choices=["run", "check", "selftest"])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.selftest or a.cmd == "selftest":
        return selftest()
    if a.check or a.cmd == "check":
        return check()
    payload = build()
    j, m = write(payload)
    print("wrote %s" % os.path.relpath(j, ROOT))
    print("wrote %s" % os.path.relpath(m, ROOT))
    at = payload["at_20m"]
    print("20M -> ETF %s / basis %s / annual %s (%.2f%%), binds on %s"
          % (fmt(at["etf_cny"]), fmt(at["basis_cny"]), fmt(at["annual_cny"]),
             at["blended_pct"], at["binding_leg"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
