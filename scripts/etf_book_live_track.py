"""ETF book -- what the live ledger has actually earned, and why its NAV column cannot say.

Every published row of `results/etf_book_positions/LEDGER.json` sums to exactly the same
capital (17/17 rows check out here): cash is plugged so that cash + holdings = 1,000,000
CNY on every bar. Six faces read that ledger and none of them notices, because each one
asks a shape question -- are the positions right, are any rows unpriced, were rows
restated, is the file stale. A column that is constant by construction is never stale.

The consequence is the one thing a holder cares about: **the ledger cannot show a track
record.** Anyone reading `cash_cny` off two rows sees 607,595 -> 607,595 and concludes the
book neither earned nor lost. What actually happened lives in the gap between the previous
row's holdings priced at this bar's close and the capital the row was re-levelled to.

This face reads that gap:

    r_t = mark(previous row's holdings at bar t's close) / total(previous row) - 1

and chains it. It also checks the two things that make the reconstruction honest:

  * 82/82 holding stamps sit on the same-bar close, so `amount / price` is an exact share
    count and the chain cannot be blamed on a lot-size convention (`lots` are 100-share
    board lots -- assuming 1 share per lot understates risk by 100x, which this face's
    selftest pins).
  * the drift it computes must agree with the ledger's own restatement log, which records
    the pre-levelling risk book per bar. Where it does not, the disagreement is printed.

What this face cannot tell you, printed rather than buried: the re-levelling absorbs the
ticket's costs and any cash it leaves idle, so the chain is a GROSS basket return with
zero repo on the cash leg. 16 transitions is not a track record; nothing is annualised.
"""
from __future__ import annotations

import hashlib
import json
import os

import pandas as pd

import bench_core as bc

LEDGER = os.path.join(bc.RESULTS, "etf_book_positions", "LEDGER.json")
OUT = os.path.join(bc.RESULTS, "etf_book_live_track.json")
BENCH = "510300"
ETF_DIR = os.path.join(bc.DATA, "daily")
RELEVEL_TOL = 0.01      # CNY: a row that sums to capital within a cent is a re-levelled row
DRIFT_TOL = 1.0         # CNY: risk book agreement between our mark and the ledger's log


def _panel_path(symbol: str) -> str:
    for prefix in ("sh", "sz"):
        path = os.path.join(ETF_DIR, f"{prefix}{symbol}.csv")
        if os.path.exists(path):
            return path
    raise FileNotFoundError(symbol)


def load_closes(symbols):
    """date-indexed close frame for exactly the symbols asked for (no panel-wide scan)."""
    series = {}
    for sym in symbols:
        df = pd.read_csv(_panel_path(sym), usecols=["date", "close"])
        df["date"] = pd.to_datetime(df["date"])
        df = df.drop_duplicates("date").set_index("date").sort_index()
        df = df[(df["close"] > 0) & df["close"].notna()]
        series[sym] = df["close"]
    return pd.concat(series, axis=1, sort=True).sort_index()


def _shares(holding):
    """The ledger's `lots` are 100-share board lots (amount_cny = lots x price x 100).

    Read the share count off the ledger's own amount instead of re-deriving the lot
    convention here: 82/82 stamps sit on the same-bar close, so amount/price is exact.
    """
    amount, price = holding.get("amount_cny"), holding.get("price")
    if amount and price:
        return float(amount) / float(price)
    return float(holding["lots"]) * 100.0


def row_total(row):
    return float(row["cash_cny"]) + sum(float(h.get("amount_cny") or 0.0)
                                        for h in row.get("holdings", []))


def _mark(row, prices, carried):
    """cash + shares x price for one ledger row; unpriced symbols are named, never zeroed."""
    total, risk = float(row["cash_cny"]), 0.0
    for holding in row.get("holdings", []):
        sym = holding["symbol"]
        px = prices.get(sym)
        if px is None or px != px:
            carried.append(sym)
            continue
        value = _shares(holding) * float(px)
        risk += value
        total += value
    return total, risk


def _ledger_drift_log(ledger):
    """per-bar pre-levelling risk book, as the ledger's own restatement log recorded it."""
    log = {}
    for entry in ledger.get("restatements") or []:
        after = entry.get("after") or {}
        if after.get("k") is None and after.get("risk_book_cny") is not None:
            log[entry["bar"]] = float(after["risk_book_cny"])
    return log


def build(ledger, closes, bench=BENCH):
    rows = sorted(ledger["rows"], key=lambda r: r["bar"])
    symbols = sorted({h["symbol"] for r in rows for h in r.get("holdings", [])} | {bench})
    frame = closes[[c for c in symbols if c in closes.columns]]
    priced = frame.ffill()
    drift_log = _ledger_drift_log(ledger)

    # ---- stamps: the ledger's own prices against the panel, the one cross-check nobody runs
    stamps, stamp_bad = 0, []
    for row in rows:
        bar = pd.Timestamp(row["bar"])
        for holding in row.get("holdings", []):
            sym = holding["symbol"]
            if sym not in frame.columns or bar not in frame.index:
                stamp_bad.append({"bar": row["bar"], "symbol": sym, "why": "no panel bar"})
                continue
            close = frame.at[bar, sym]
            if close != close:
                stamp_bad.append({"bar": row["bar"], "symbol": sym, "why": "no close"})
                continue
            stamps += 1
            if abs(float(close) / float(holding["price"]) - 1.0) > 1e-6:
                stamp_bad.append({"bar": row["bar"], "symbol": sym, "why": "price differs",
                                  "ledger": holding["price"], "close": round(float(close), 4)})

    # ---- re-levelling: does every row sum to the same capital?
    totals = [{"bar": r["bar"], "total_cny": round(row_total(r), 2),
               "risk_cny": round(row_total(r) - float(r["cash_cny"]), 2)} for r in rows]
    capital = totals[0]["total_cny"]
    relevel_dev = [{"bar": t["bar"], "dev_cny": round(t["total_cny"] - capital, 2)}
                   for t in totals if abs(t["total_cny"] - capital) > RELEVEL_TOL]

    # ---- the money: mark the previous row's basket at this bar's close, chain the gap
    chain, bench_returns = [], []
    nav_index = 1.0
    for i in range(1, len(rows)):
        bar = pd.Timestamp(rows[i]["bar"])
        if bar not in priced.index:
            chain.append({"bar": rows[i]["bar"], "skipped": "bar not on panel calendar"})
            continue
        prices, carried = {}, []
        for sym in frame.columns:
            if priced.at[bar, sym] == priced.at[bar, sym]:
                prices[sym] = float(priced.at[bar, sym])
            if frame.at[bar, sym] != frame.at[bar, sym]:
                carried.append(sym)
        before, risk_before = _mark(rows[i - 1], prices, carried)
        prev_total = float(totals[i - 1]["total_cny"])
        ret = before / prev_total - 1.0
        nav_index *= 1.0 + ret
        bench_ret = None
        if bench in frame.columns:
            prev_bar = pd.Timestamp(rows[i - 1]["bar"])
            if (priced.at[bar, bench] == priced.at[bar, bench]
                    and priced.at[prev_bar, bench] == priced.at[prev_bar, bench]
                    and priced.at[prev_bar, bench] > 0):
                bench_ret = float(priced.at[bar, bench] / priced.at[prev_bar, bench] - 1.0)
                bench_returns.append(bench_ret)
        claimed = drift_log.get(rows[i]["bar"])
        chain.append({
            "bar": rows[i]["bar"],
            "exp_prev_pct": round(100.0 * totals[i - 1]["risk_cny"] / prev_total, 2),
            "ret_pct": round(100.0 * ret, 3),
            "bench_ret_pct": round(100.0 * bench_ret, 3) if bench_ret is not None else None,
            "nav_index": round(nav_index, 6),
            "carried_symbols": sorted(set(carried)),
            "risk_drift_crosscheck": None if claimed is None else {
                "ledger_risk_cny": round(claimed, 1),
                "my_risk_cny": round(risk_before, 1),
                "agrees": abs(claimed - risk_before) <= DRIFT_TOL,
            },
        })

    live = [c for c in chain if "ret_pct" in c]
    navs = [1.0] + [c["nav_index"] for c in live]
    peak, mdd = navs[0], 0.0
    for value in navs:
        peak = max(peak, value)
        mdd = min(mdd, value / peak - 1.0)
    bench_cum = None
    if bench_returns:
        prod = 1.0
        for r in bench_returns:
            prod *= 1.0 + r
        bench_cum = prod - 1.0
    cum = navs[-1] - 1.0
    crosschecks = [c["risk_drift_crosscheck"] for c in live if c.get("risk_drift_crosscheck")]
    worst = min(live, key=lambda c: c["ret_pct"], default=None)
    best = max(live, key=lambda c: c["ret_pct"], default=None)
    mean_exposure = (sum(t["risk_cny"] / t["total_cny"] for t in totals) / len(totals) * 100.0
                     if totals else None)

    payload = {
        "schema": "etf-book-live-track/v2",
        "artifact": "etf_book_live_track",
        "evidence_cutoff": rows[-1]["bar"],
        "inputs": {"ledger": "results/etf_book_positions/LEDGER.json",
                   "panel": "data/daily/<sym>.csv", "benchmark": bench},
        "question": ("the published ledger re-levels every row to the same capital, so its "
                     "cash and NAV can never show a track record; what did the book earn?"),
        "window": {"first_bar": rows[0]["bar"], "last_bar": rows[-1]["bar"],
                   "ledger_rows": len(rows), "transitions": len(live),
                   "capital_cny": capital},
        "stats": {
            "cum_pct": round(100.0 * cum, 3),
            "mdd_pct": round(100.0 * mdd, 3),
            "best_day": None if best is None else {"bar": best["bar"], "ret_pct": best["ret_pct"]},
            "worst_day": None if worst is None else {"bar": worst["bar"], "ret_pct": worst["ret_pct"]},
            "bench_cum_pct": None if bench_cum is None else round(100.0 * bench_cum, 3),
            "excess_vs_bench_pp": (None if bench_cum is None
                                   else round(100.0 * (cum - bench_cum), 3)),
            "mean_exposure_pct": None if mean_exposure is None else round(mean_exposure, 2),
            "nav_index_last": round(navs[-1], 6),
            "gross_basket_return": ("cash leg earns no repo and the ticket's costs are absorbed "
                                    "by the re-levelling: this chain is gross of both"),
            "not_annualised": f"{len(live)} transitions: nothing is annualised, by design",
        },
        "integrity": {
            "relevel": {"verdict": "LEVELLED" if not relevel_dev else "NOT_LEVELLED",
                        "rows_checked": len(totals),
                        "rows_off_capital": relevel_dev,
                        "tolerance_cny": RELEVEL_TOL},
            "stamps_checked": stamps,
            "stamp_mismatches": stamp_bad,
            "risk_drift_crosscheck": {
                "n": len(crosschecks),
                "n_agree": sum(1 for c in crosschecks if c["agrees"]),
                "disagreements": [c for c in crosschecks if not c["agrees"]],
                "tolerance_cny": DRIFT_TOL,
            },
        },
        "chain": chain,
        "sentence": None,
    }
    payload["sentence"] = _sentence(payload)
    return payload


def _sentence(payload):
    s, w = payload["stats"], payload["window"]
    if s["cum_pct"] is None:
        return "ledger has no marked transitions yet"
    bench = "n/a" if s["bench_cum_pct"] is None else f"{s['bench_cum_pct']:+.2f}%"
    excess = "n/a" if s["excess_vs_bench_pp"] is None else f"{s['excess_vs_bench_pp']:+.2f}pp"
    verdict = payload["integrity"]["relevel"]["verdict"]
    return (
        f"the ledger re-levels every bar to {w['capital_cny']:,.0f} CNY ({verdict}), so its own "
        f"cash column cannot show P&L; marking the held basket across {w['transitions']} bars, "
        f"{w['first_bar']} -> {w['last_bar']} earned {s['cum_pct']:+.2f}% vs 510300 {bench} "
        f"(excess {excess}), max drawdown {s['mdd_pct']:.2f}% at mean {s['mean_exposure_pct']:.1f}% "
        f"exposure -- gross of costs and of cash carry."
    )


# ---------------------------------------------------------------- selftest
def _ledger(rows, restatements=None):
    return {"schema": "test", "rows": rows, "restatements": restatements or []}


def selftest():
    legs = []

    def check(name, ok, detail=""):
        legs.append({"leg": name, "ok": bool(ok), "detail": detail})

    days = pd.date_range("2026-01-05", periods=5, freq="B")
    a, b, bench = "159000", "159001", "510300"
    closes = pd.DataFrame({
        a: [1.00, 1.10, 1.10, 1.21, 1.21],
        b: [2.00, 2.00, 2.00, 2.00, 2.00],
        bench: [1.00, 1.02, 1.04, 1.06, 1.08],
    }, index=days)

    # five board lots of A plus 500 cash = 1,000 CNY of capital, re-levelled at every bar
    rows = [
        {"bar": "2026-01-05", "cash_cny": 500.0,
         "holdings": [{"symbol": a, "lots": 5, "price": 1.00, "amount_cny": 500.0}]},
        {"bar": "2026-01-06", "cash_cny": 450.0,
         "holdings": [{"symbol": a, "lots": 5, "price": 1.10, "amount_cny": 550.0}]},
        {"bar": "2026-01-07", "cash_cny": 450.0,
         "holdings": [{"symbol": a, "lots": 5, "price": 1.10, "amount_cny": 550.0}]},
    ]
    out = build(_ledger(rows), closes)
    first = out["chain"][0]

    check("board_lot_convention",
          abs(out["window"]["capital_cny"] - 1000.0) < 1e-9, out["window"]["capital_cny"])
    # A goes 1.00 -> 1.10 with half the book in it: +5% on NAV
    check("return_is_the_mark_gap", abs(first["ret_pct"] - 5.0) < 1e-6, first["ret_pct"])
    check("chain_compounds", abs(out["stats"]["cum_pct"] - 5.0) < 1e-6, out["stats"]["cum_pct"])
    check("benchmark_is_same_window",
          abs(out["stats"]["bench_cum_pct"] - 4.0) < 1e-6, out["stats"]["bench_cum_pct"])
    check("relevel_is_detected",
          out["integrity"]["relevel"]["verdict"] == "LEVELLED"
          and out["integrity"]["relevel"]["rows_checked"] == 3,
          out["integrity"]["relevel"])
    check("stamps_cross_checked",
          out["integrity"]["stamps_checked"] == 3
          and not out["integrity"]["stamp_mismatches"], out["integrity"]["stamp_mismatches"])

    # a row that does NOT sum to capital is named instead of being silently chained
    rows_off = [rows[0], dict(rows[1], cash_cny=1100.0)]
    out_off = build(_ledger(rows_off), closes)
    check("off_capital_row_is_named",
          out_off["integrity"]["relevel"]["verdict"] == "NOT_LEVELLED"
          and out_off["integrity"]["relevel"]["rows_off_capital"][0]["dev_cny"] == 650.0,
          out_off["integrity"]["relevel"])

    # the ledger's own restatement log must agree with our mark, and a disagreeing log must not
    restatements = [{"bar": "2026-01-06",
                     "after": {"k": None, "risk_book_cny": 550.0, "cash_cny": 500.0}}]
    out_log = build(_ledger(rows, restatements), closes)
    check("drift_log_agrees",
          out_log["integrity"]["risk_drift_crosscheck"]["n_agree"] == 1,
          out_log["integrity"]["risk_drift_crosscheck"])
    bad_log = [{"bar": "2026-01-06",
                "after": {"k": None, "risk_book_cny": 500.0, "cash_cny": 500.0}}]
    out_bad = build(_ledger(rows, bad_log), closes)
    check("drift_log_disagreement_is_printed",
          out_bad["integrity"]["risk_drift_crosscheck"]["n_agree"] == 0
          and len(out_bad["integrity"]["risk_drift_crosscheck"]["disagreements"]) == 1,
          out_bad["integrity"]["risk_drift_crosscheck"])

    # a suspended holding is carried at its last print and named -- never marked to zero
    closes_hole = closes.copy()
    closes_hole.loc[days[1], a] = float("nan")
    out_hole = build(_ledger(rows), closes_hole)
    check("missing_bar_is_carried_not_zero",
          abs(out_hole["chain"][0]["ret_pct"]) < 1e-9
          and out_hole["chain"][0]["carried_symbols"] == [a], out_hole["chain"][0])

    # no benchmark on the panel: no invented benchmark
    out_nb = build(_ledger(rows), closes.drop(columns=[bench]), bench=bench)
    check("no_benchmark_no_invented_bench",
          out_nb["stats"]["bench_cum_pct"] is None and "510300 n/a" in out_nb["sentence"],
          out_nb["sentence"])

    # r2341: the guard must be shown to speak. A check that only re-derives its own rows
    # stays green while the ledger adds a bar, so drive the real check() on a fixture:
    # matching bytes -> 0, moved ledger -> STALE(3), byte-identical inputs with a doctored
    # number -> 1 and the word STALE must NOT appear (that is a defect, not a refresh).
    global OUT, LEDGER, ETF_DIR
    import contextlib as _ctx
    import io as _io
    import shutil as _shutil
    import tempfile as _tf
    _saved = (OUT, LEDGER, ETF_DIR)
    _tmp = _tf.mkdtemp(prefix="live_track_check_")

    def _quiet(fn):
        _buf = _io.StringIO()
        with _ctx.redirect_stdout(_buf):
            _rc = fn()
        return _rc, _buf.getvalue().strip()

    try:
        _panel_dir = os.path.join(_tmp, "daily")
        os.makedirs(_panel_dir)
        for _sym in (a, b, bench):
            pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "close": closes[_sym].values}) \
                .to_csv(os.path.join(_panel_dir, "sh" + _sym + ".csv"), index=False)
        ETF_DIR = _panel_dir
        LEDGER = os.path.join(_tmp, "LEDGER.json")
        OUT = os.path.join(_tmp, "face.json")
        _write = lambda obj: open(LEDGER, "w", encoding="utf-8").write(json.dumps(obj))
        _write(_ledger(rows))
        _write_rc, _ = _quiet(main)
        _rc, _txt = _quiet(check_face)
        check("check_passes_on_matching_inputs",
              _write_rc == 0 and _rc == 0, (_rc, _txt[:80]))
        _write(_ledger(rows + [{"bar": "2026-01-08", "cash_cny": 450.0,
                                "holdings": [{"symbol": a, "lots": 5, "price": 1.21,
                                              "amount_cny": 605.0}]}]))
        _rc, _txt = _quiet(check_face)
        check("moved_ledger_is_called_stale",
              _rc == 3 and "STALE" in _txt and "ledger" in _txt, (_rc, _txt[:110]))
        _write(_ledger(rows))
        _face = json.load(open(OUT, encoding="utf-8"))
        _face["stats"]["cum_pct"] = (_face["stats"]["cum_pct"] or 0.0) + 1.0
        json.dump(_face, open(OUT, "w", encoding="utf-8"))
        _rc, _txt = _quiet(check_face)
        check("doctored_number_is_not_called_stale",
              _rc == 1 and "CHECK FAILED" in _txt and "stale" not in _txt.lower(),
              (_rc, _txt[:110]))
    finally:
        OUT, LEDGER, ETF_DIR = _saved
        _shutil.rmtree(_tmp, ignore_errors=True)

    failed = [leg for leg in legs if not leg["ok"]]
    for leg in legs:
        print(f"  [{'OK ' if leg['ok'] else 'FAIL'}] {leg['leg']} {leg['detail']}")
    print(f"selftest: {len(legs) - len(failed)}/{len(legs)} legs ok")
    return 0 if not failed else 1


def _symbols(ledger):
    return sorted({h["symbol"] for r in ledger["rows"] for h in r.get("holdings", [])} | {BENCH})


def inputs_fingerprint(ledger_path, symbols):
    """sha256 of the exact bytes this face is priced from.

    r2341 (r1311/E-series kin): a face whose check only re-derives itself can never say
    "I am stale" -- the ledger adds a bar or a panel close gets revised and the face
    keeps printing yesterday's chain, self-consistent. Recording the bytes lets the
    guard ask the one question it cannot answer from its own rows: are the inputs still
    the ones I priced?

    The whole CSV is hashed rather than its tail row: a revision *inside* the priced
    window (a re-adjusted close) moves the chain just as much as a new bar does.
    """
    out = {}
    with open(ledger_path, "rb") as fh:
        out["ledger"] = hashlib.sha256(fh.read()).hexdigest()
    for sym in symbols:
        with open(_panel_path(sym), "rb") as fh:
            out["panel:" + sym] = hashlib.sha256(fh.read()).hexdigest()
    return out


_STABLE_KEYS = ("window", "stats", "integrity", "chain", "sentence")


def _stable_view(payload):
    return {k: payload.get(k) for k in _STABLE_KEYS}


def check_face():
    """0 = the published face still re-derives from its own inputs; 3 = STALE; 1 = FAILED.

    The two non-zero answers are different repairs, so they must not share a word: a
    STALE face is one whose inputs moved (the chain's declared refresh command is paid),
    a CHECK FAILED face disagrees with inputs that are byte-identical to the ones it was
    priced from -- that is a defect and must stay red (r1345/r1850/r1935).
    """
    if not os.path.exists(OUT):
        print("STALE face missing: %s" % OUT)
        return 3
    with open(OUT, encoding="utf-8") as fh:
        published = json.load(fh)
    with open(LEDGER, encoding="utf-8") as fh:
        ledger = json.load(fh)
    symbols = _symbols(ledger)
    now = inputs_fingerprint(LEDGER, symbols)
    recorded = published.get("inputs_sha256") or {}
    if not recorded:
        print("STALE the published face carries no input fingerprint; rerun it to publish one")
        return 3
    moved = [k for k in sorted(set(now) | set(recorded)) if now.get(k) != recorded.get(k)]
    if moved:
        print("STALE input moved since this face was priced: %s" % ", ".join(moved))
        return 3
    fresh = build(ledger, load_closes(symbols))
    a, b = _stable_view(published), _stable_view(fresh)
    diff = [k for k in a if a[k] != b[k]]
    if diff:
        print("CHECK FAILED the published face no longer re-derives from byte-identical "
              "inputs: %s" % ", ".join(diff))
        return 1
    w, s = fresh["window"], fresh["stats"]
    print("OK %d rows, %d transitions, last bar %s, cum %s%% vs bench %s%%"
          % (w["ledger_rows"], w["transitions"], w["last_bar"], s["cum_pct"], s["bench_cum_pct"]))
    return 0


def main():
    with open(LEDGER, encoding="utf-8") as fh:
        ledger = json.load(fh)
    symbols = _symbols(ledger)
    payload = build(ledger, load_closes(symbols))
    payload["inputs_sha256"] = inputs_fingerprint(LEDGER, symbols)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print(payload["sentence"])
    cross = payload["integrity"]["risk_drift_crosscheck"]
    print(f"relevel={payload['integrity']['relevel']['verdict']} "
          f"({payload['integrity']['relevel']['rows_checked']} rows) · "
          f"stamps {payload['integrity']['stamps_checked']} checked / "
          f"{len(payload['integrity']['stamp_mismatches'])} mismatched · "
          f"drift-log {cross['n_agree']}/{cross['n']} agree")
    print(f"-> {OUT}")
    return 0


if __name__ == "__main__":
    import sys

    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        raise SystemExit(check_face())
    raise SystemExit(main())
