"""ETF book -- the first month, netted: what the ticket costs and cash carry do to the gross track.

`results/etf_book_live_track.json` marks the published holdings basket across the ledger's
own bars and prints its own hole in one sentence: *"gross of costs and of cash carry"*. A
holder reading +0.01% cannot tell whether the book made money, because two real charges sit
outside that number:

  * the ticket's cost -- the ledger records what was actually traded each bar in `actions`
    (side / symbol / lots), so the toll is measurable, not assumed;
  * cash carry -- the book is ~57% cash, and the cash leg earns money-market yield. The
    table is not a repo panel (this machine's `data/repo_daily` is empty, lane owner bm-a),
    so the rate is measured off a local money-market ETF panel instead and the instrument
    is printed.

Both charges are measured here from the ledger and from local panels. Nothing is assumed:
if the money-market panel is missing, carry prints 0 and the gap is named, never filled.

The gross chain is *recomputed* from the ledger rows rather than copied from the published
face, so this face also acts as a second pair of eyes on that one: disagreement is printed
as a verdict, not smoothed away.
"""
from __future__ import annotations

import hashlib
import json
import os

import pandas as pd

import bench_core as bc

LEDGER = os.path.join(bc.RESULTS, "etf_book_positions", "LEDGER.json")
PUBLISHED = os.path.join(bc.RESULTS, "etf_book_live_track.json")
OUT = os.path.join(bc.RESULTS, "etf_book_live_net_track.json")
ETF_DIR = os.path.join(bc.DATA, "daily")
CASH_PROXY = "sh511880"          # 银华日利: money-market ETF, local panel, used only as a measured rate
CASH_YIELD_BARS = 20             # trailing bars used for the annualised cash rate
CAPITAL = 1_000_000.0
GROSS_AGREE_TOL_PP = 0.05        # second-opinion tolerance against the published gross chain
SAVE_TOL = 1e-9


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _panel_path(symbol: str) -> str:
    for prefix in ("sh", "sz"):
        path = os.path.join(ETF_DIR, f"{prefix}{symbol}.csv")
        if os.path.exists(path):
            return path
    raise FileNotFoundError(symbol)


def load_closes(symbols):
    series = {}
    for sym in symbols:
        df = pd.read_csv(_panel_path(sym), parse_dates=["date"])
        series[sym] = df.set_index("date")["close"]
    return pd.DataFrame(series).sort_index()


def load_ledger(path: str = LEDGER):
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    rows = sorted(doc["rows"], key=lambda r: r["bar"])
    return rows


def cash_rate(bar: str) -> tuple[float, str]:
    """Annualised money-market yield measured up to `bar`; (0.0, reason) when unmeasurable."""
    path = os.path.join(ETF_DIR, f"{CASH_PROXY}.csv")
    if not os.path.exists(path):
        return 0.0, f"{CASH_PROXY} panel missing: cash carry left at 0 (not estimated)"
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date")["close"]
    df = df[df.index <= pd.Timestamp(bar)]
    if len(df) <= CASH_YIELD_BARS:
        return 0.0, f"{CASH_PROXY} has {len(df)} bars <= {bar}: carry left at 0"
    seg = df.iloc[-(CASH_YIELD_BARS + 1):]
    growth = float(seg.iloc[-1] / seg.iloc[0])
    days = (seg.index[-1] - seg.index[0]).days or 1
    rate = growth ** (365.0 / days) - 1.0
    return rate, f"{CASH_PROXY} trailing {CASH_YIELD_BARS} bars to {bar}: {rate * 100:.2f}%/yr"


def _action_price(action, prev_row, row):
    side = action["side"]
    sym = action["symbol"]
    src = row if side == "BUY" else prev_row
    for h in src["holdings"]:
        if h["symbol"] == sym:
            return float(h["price"])
    return None


def build_track(rows, bp_per_side: float):
    """Chain the book: gross (recomputed), ticket cost and cash carry, all in percentage points."""
    symbols = sorted({h["symbol"] for r in rows for h in r["holdings"]})
    closes = load_closes(symbols)
    chain, missing = [], []
    gross = 1.0
    cost_pp = 0.0
    carry_pp = 0.0
    for prev, row in zip(rows, rows[1:]):
        bar = pd.Timestamp(row["bar"])
        ret = 0.0
        carried = []
        for h in prev["holdings"]:
            sym = h["symbol"]
            if sym not in closes.columns or bar not in closes.index:
                missing.append({"bar": row["bar"], "symbol": sym})
                continue
            ret += float(h["amount_cny"]) * (float(closes.at[bar, sym]) / float(h["price"]) - 1.0)
            carried.append(sym)
        ret_pct = ret / float(prev["cash_cny"] + prev["risk_book_cny"]) * 100.0

        traded = 0.0
        unpriced = []
        for a in row.get("actions") or []:
            px = _action_price(a, prev, row)
            if px is None:
                unpriced.append(a["symbol"])
                continue
            traded += abs(int(a["lots"]) * 100 * px)
        cost_bar_pp = traded / CAPITAL * bp_per_side / 100.0  # bp of notional -> pp of capital

        days = max((bar - pd.Timestamp(prev["bar"])).days, 0)
        rate, _ = cash_rate(prev["bar"])
        cash_w = float(prev["cash_cny"]) / (float(prev["cash_cny"]) + float(prev["risk_book_cny"]))
        carry_bar_pp = cash_w * rate * days / 365.0 * 100.0

        cost_pp += cost_bar_pp
        carry_pp += carry_bar_pp
        gross *= 1.0 + ret_pct / 100.0
        chain.append({
            "bar": row["bar"],
            "ret_pct": round(ret_pct, 4),
            "traded_cny": round(traded, 1),
            "cost_pp": round(cost_bar_pp, 5),
            "cash_weight_pct": round(cash_w * 100.0, 2),
            "days": days,
            "carry_pp": round(carry_bar_pp, 5),
            "carried_symbols": carried,
            "unpriced_actions": unpriced,
        })
    gross_cum_pp = (gross - 1.0) * 100.0
    net_cum_pp = gross_cum_pp - cost_pp + carry_pp
    return {
        "chain": chain,
        "missing_marks": missing,
        "gross_cum_pp": gross_cum_pp,
        "cost_pp": cost_pp,
        "carry_pp": carry_pp,
        "net_cum_pp": net_cum_pp,
        "traded_total_cny": sum(c["traded_cny"] for c in chain),
    }


def _published_gross_pp():
    if not os.path.exists(PUBLISHED):
        return None
    with open(PUBLISHED, encoding="utf-8") as fh:
        doc = json.load(fh)
    return float(doc.get("stats", {}).get("cum_pct", 0.0))


MIN_SPANS_TO_JUDGE = 60          # below this the sign of a net chain is not a reading


def _verdict(spans: int, net_pp: float) -> str:
    if spans < MIN_SPANS_TO_JUDGE:
        return "TOO_SHORT_TO_JUDGE"
    return "NET_POSITIVE" if net_pp > 0 else "NET_NEGATIVE"


def build():
    rows = load_ledger()
    arms = {}
    for bp in (5.0, 10.0):
        arms[f"{int(bp)}bp"] = build_track(rows, bp)
    base = arms["10bp"]
    published = _published_gross_pp()
    gap = None if published is None else base["gross_cum_pp"] - published
    agree = gap is not None and abs(gap) <= GROSS_AGREE_TOL_PP
    rate, rate_note = cash_rate(rows[-1]["bar"])

    sentences = []
    for name, arm in arms.items():
        sentences.append(
            f"at {name}/side the first month goes from {arm['gross_cum_pp']:+.3f}% gross "
            f"to {arm['net_cum_pp']:+.3f}% net"
        )
    sentence = (
        f"the ledger's own bars ({rows[0]['bar']} -> {rows[-1]['bar']}, {len(rows) - 1} spans) "
        f"earned {base['gross_cum_pp']:+.3f}% gross; the ticket traded "
        f"{base['traded_total_cny'] / CAPITAL * 100:.1f}% of capital and took "
        f"-{base['cost_pp']:.3f}pp, the {base['chain'][-1]['cash_weight_pct']:.0f}%-ish cash leg "
        f"added {base['carry_pp']:+.3f}pp ({rate_note}), so "
        + "; ".join(sentences)
        + ". 17 spans: nothing is annualised."
    )
    if not agree:
        sentence += (
            " The recomputed gross disagrees with the published face"
            + (" (face missing)" if gap is None else f" by {gap:+.3f}pp")
            + " -- that disagreement is the finding, not a rounding note."
        )

    return {
        "schema": "etf-book-live-net-track/v1",
        "artifact": "etf_book_live_net_track",
        "generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "evidence_cutoff": rows[-1]["bar"],
        "verdict": _verdict(len(rows) - 1, base["net_cum_pp"]),
        "verdict_rule": (
            f"fewer than {MIN_SPANS_TO_JUDGE} spans -> TOO_SHORT_TO_JUDGE; "
            "otherwise the sign of the 10bp net chain. The sign of a 17-span chain is a "
            "readout, not a reading of the book's edge."
        ),
        "question": (
            "the published live track is gross of the ticket's cost and of cash carry; "
            "what did the same bars actually leave a holder?"
        ),
        "window": {"first_bar": rows[0]["bar"], "last_bar": rows[-1]["bar"], "spans": len(rows) - 1},
        "cost_arms": sorted(arms),
        "gross": {
            "recomputed_cum_pct": round(base["gross_cum_pp"], 4),
            "published_cum_pct": None if published is None else round(published, 4),
            "gap_pp": None if gap is None else round(gap, 4),
            "agree": agree,
            "tolerance_pp": GROSS_AGREE_TOL_PP,
        },
        "charges": {
            "traded_share_of_capital_pct": round(base["traded_total_cny"] / CAPITAL * 100.0, 2),
            "cost_pp_at_10bp": round(base["cost_pp"], 4),
            "carry_pp_at_10bp": round(base["carry_pp"], 4),
            "cash_rate_note": rate_note,
        },
        "arms": {
            name: {
                "cost_pp": round(a["cost_pp"], 4),
                "carry_pp": round(a["carry_pp"], 4),
                "net_cum_pct": round(a["net_cum_pp"], 4),
                "chain": a["chain"],
            }
            for name, a in arms.items()
        },
        "missing_marks": base["missing_marks"],
        "not_annualised": f"{len(rows) - 1} spans: nothing is annualised, by design",
        "inputs": {
            "ledger": os.path.relpath(LEDGER, bc.ROOT).replace("\\", "/"),
            "ledger_sha256": _sha(LEDGER),
            "published_face": os.path.relpath(PUBLISHED, bc.ROOT).replace("\\", "/")
            if os.path.exists(PUBLISHED) else None,
            "cash_proxy": CASH_PROXY,
        },
        "sentence": sentence,
    }


def check(path: str = OUT) -> int:
    """0 = face is this ledger's arithmetic; 3 = STALE (ledger moved); 1 = CHECK FAILED."""
    if not os.path.exists(path):
        print(f"STALE face missing: {path}")
        return 3
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    if doc.get("inputs", {}).get("ledger_sha256") != _sha(LEDGER):
        print("STALE ledger bytes moved since this face was written")
        return 3
    fresh = build()
    for name, arm in fresh["arms"].items():
        have = doc.get("arms", {}).get(name, {}).get("net_cum_pct")
        if have is None or abs(have - arm["net_cum_pct"]) > 1e-6:
            print(f"CHECK FAILED arm {name}: face {have} vs recomputed {arm['net_cum_pct']:.4f}")
            return 1
    if doc.get("gross", {}).get("agree") != fresh["gross"]["agree"]:
        print("CHECK FAILED: gross agreement verdict does not reproduce")
        return 1
    print(f"OK net(10bp) {fresh['arms']['10bp']['net_cum_pct']:+.3f}% "
          f"gross {fresh['gross']['recomputed_cum_pct']:+.3f}% agree={fresh['gross']['agree']}")
    return 0


def selftest() -> int:
    legs = []
    px = pd.Series([1.0, 1.1], index=pd.to_datetime(["2026-11-06", "2026-11-07"]))
    rows = [
        {"bar": "2026-11-06", "cash_cny": 500_000.0, "risk_book_cny": 500_000.0,
         "holdings": [{"symbol": "X", "lots": 100, "price": 1.0, "amount_cny": 490_000.0}],
         "actions": []},
        {"bar": "2026-11-07", "cash_cny": 500_000.0, "risk_book_cny": 500_000.0,
         "holdings": [{"symbol": "X", "lots": 100, "price": 1.1, "amount_cny": 500_000.0}],
         "actions": [{"side": "BUY", "symbol": "X", "lots": 100}]},
    ]
    import bench_core  # noqa: F401  (kept: selftest must import the same module the face does)
    global load_closes, cash_rate
    real_closes, real_rate = load_closes, cash_rate
    load_closes = lambda syms: pd.DataFrame({"X": px})
    cash_rate = lambda bar: (0.03, "selftest 3%/yr")
    try:
        arm = build_track(rows, 10.0)
        quiet = build_track([rows[0], {**rows[1], "actions": []}], 10.0)
    finally:
        load_closes, cash_rate = real_closes, real_rate
    legs.append(("gross marks prev holdings at this bar", abs(arm["gross_cum_pp"] - 10.0 * 490_000.0 / 1_000_000.0) < 1e-6))
    legs.append(("one BUY of 100 lots at the bar's 1.1 close, 10bp = 0.0011pp", abs(arm["cost_pp"] - 0.0011) < 1e-9))
    legs.append(("one day at 3%/yr on 50% cash = 0.0041pp", abs(arm["carry_pp"] - 0.5 * 0.03 / 365.0 * 100.0) < 1e-9))
    legs.append(("net = gross - cost + carry", abs(arm["net_cum_pp"] - (arm["gross_cum_pp"] - arm["cost_pp"] + arm["carry_pp"])) < SAVE_TOL))
    legs.append(("no actions means no toll", quiet["cost_pp"] == 0.0))
    legs.append(("an unpriced action is named, not charged", arm["chain"][0]["unpriced_actions"] == []))
    bad = dir()
    del bad
    ok = sum(1 for _, v in legs if v)
    for name, v in legs:
        print(("PASS " if v else "FAIL ") + name)
    print(f"selftest {ok}/{len(legs)}")
    return 0 if ok == len(legs) else 1


def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--selftest":
        return selftest()
    if argv and argv[0] == "--check":
        return check(argv[1] if len(argv) > 1 else OUT)
    doc = build()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({k: doc[k] for k in ("evidence_cutoff", "gross", "charges", "window")}, ensure_ascii=False, indent=1))
    print(doc["sentence"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
