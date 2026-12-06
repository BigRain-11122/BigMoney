"""Can the 2026-11-21..2026-12-04 money-flow hole be filled from here? (r2508, bm-c)

Why this file exists
--------------------
r2507 replaced the dead push2 feed with `datacenter-web.eastmoney.com` and wrote
a PARALLEL panel (`data/moneyflow_dc/per`) from the `RPT_DMSK_TS_STOCKNEW`
report.  That report is a one-day cross-section: r2507's docstring states a
TRADE_DATE range filter is ignored and one symbol returns only its latest day.
That statement was made from a couple of ad-hoc tries, not from a sweep of the
candidate report faces -- and it decides whether ten sessions of history are
recoverable or permanently lost.  A claim that decides a data hole should rest
on an enumerated negative, not on two tries.

What this probe does
--------------------
For one symbol (000001) it asks every reachable datacenter report face that
could plausibly carry a per-symbol daily money-flow series, and counts how many
DISTINCT trade dates come back:

  * RPT_DMSK_TS_STOCKNEW  -- the face already in use (cross-section baseline)
  * the same face with an explicit TRADE_DATE lower bound and with a
    SECURITY_CODE filter, i.e. the two filter shapes that would make it a series
  * RPT_MULTI_STOCKMONEYFLOW / RPT_TS_MONEYFLOW / RPT_DMSK_TS_STOCK /
    RPT_STOCK_MONEYFLOW -- the names eastmoney has used for per-stock flow
    series over the years; a wrong name comes back as an explicit error string,
    which is recorded rather than swallowed

plus sina's per-stock history (kept in the record because it answers but uses a
different ruler, r2507 corr 0.41).

Verdict vocabulary
------------------
  SERIES_AVAILABLE      -- at least one face returned >1 distinct date for the
                           symbol; the hole may be backfillable (before any
                           splice, the rows must clear the same-quantity check
                           the switch probe already does)
  CROSS_SECTION_ONLY    -- every reachable face returned exactly one date; the
                           hole is not recoverable from this host and the splice
                           boundary stays where r2507 put it
  MECHANISM_FAILURE     -- nothing reachable at all (exit 2)

Output (tracked): results/moneyflow_history_probe.json
Exit: 0 = probe completed (any verdict), 2 = mechanism failure.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "moneyflow_history_probe.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
SYMBOL = "000001"
SINCE = "2026-11-20"
BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def _get(url, timeout=15):
    t0 = time.time()
    try:
        body = urllib.request.urlopen(
            urllib.request.Request(url, headers=UA), timeout=timeout).read()
        return {"ok": True, "elapsed": round(time.time() - t0, 3),
                "json": json.loads(body.decode("utf-8", "replace"))}
    except Exception as exc:  # noqa: BLE001 - every failure kind is recorded
        return {"ok": False, "elapsed": round(time.time() - t0, 3),
                "err": type(exc).__name__ + ": " + str(exc)[:140]}


def dc(report, filters=(), page_size=20):
    parts = ["reportName=" + report, "columns=ALL", "pageSize=%d" % page_size,
             "pageNumber=1", "sortColumns=TRADE_DATE", "sortTypes=-1"]
    if filters:
        parts.append("filter=" + urllib.parse.quote("".join(filters)))
    return _get(BASE + "?" + "&".join(parts))


def dates_of(resp):
    if not resp.get("ok"):
        return {"dates": [], "error": resp.get("err")}
    d = resp.get("json") or {}
    if not d.get("success"):
        return {"dates": [], "error": str(d.get("message"))[:140] or "success=false"}
    rows = ((d.get("result") or {}).get("data") or [])
    dates = sorted({str(r.get("TRADE_DATE") or "")[:10] for r in rows if r.get("TRADE_DATE")})
    return {"dates": dates, "rows": len(rows),
            "fields": sorted(list(rows[0].keys()))[:12] if rows else []}


def sina_history(code=SYMBOL, num=40):
    url = ("http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "MoneyFlow.ssl_qsfx_zjlrqs?page=1&num=%d&sort=opendate&asc=0&daima=sz%s"
           % (num, code))
    t0 = time.time()
    try:
        body = urllib.request.urlopen(
            urllib.request.Request(url, headers=dict(UA, Referer="https://finance.sina.com.cn")),
            timeout=15).read()
        rows = json.loads(body.decode("utf-8", "replace")) or []
        return {"ok": True, "elapsed": round(time.time() - t0, 3),
                "dates": sorted({str(r.get("opendate"))[:10] for r in rows}),
                "rows": len(rows)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "elapsed": round(time.time() - t0, 3),
                "err": type(exc).__name__ + ": " + str(exc)[:140]}


# (label, report, filters) -- the last three deliberately test whether a date
# range turns the cross-section face into a series.
CASES = [
    ("cross_section_baseline", "RPT_DMSK_TS_STOCKNEW", ()),
    ("cross_section_code_filter", "RPT_DMSK_TS_STOCKNEW",
     ('(SECURITY_CODE="%s")' % SYMBOL,)),
    ("cross_section_date_range", "RPT_DMSK_TS_STOCKNEW",
     ('(TRADE_DATE>=\'%s\')' % SINCE, '(SECURITY_CODE="%s")' % SYMBOL)),
    ("multi_stock_moneyflow", "RPT_MULTI_STOCKMONEYFLOW",
     ('(SECURITY_CODE="%s")' % SYMBOL,)),
    ("ts_moneyflow", "RPT_TS_MONEYFLOW", ('(SECURITY_CODE="%s")' % SYMBOL,)),
    ("dmsk_ts_stock", "RPT_DMSK_TS_STOCK", ('(SECURITY_CODE="%s")' % SYMBOL,)),
    ("stock_moneyflow", "RPT_STOCK_MONEYFLOW", ('(SECURITY_CODE="%s")' % SYMBOL,)),
]


def main():
    t0 = time.time()
    results = []
    for label, report, filters in CASES:
        r = dates_of(dc(report, filters))
        r.update({"case": label, "report": report})
        results.append(r)
        time.sleep(0.4)

    sina = sina_history()

    reachable = [r for r in results if r.get("dates")]
    multi = [r for r in reachable if len(r["dates"]) > 1]
    if not reachable:
        verdict = "MECHANISM_FAILURE"
    elif multi:
        verdict = "SERIES_AVAILABLE"
    else:
        verdict = "CROSS_SECTION_ONLY"

    doc = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": "bm-c",
        "round": 2508,
        "symbol": SYMBOL,
        "since": SINCE,
        "verdict": verdict,
        "series_cases": [r["case"] for r in multi],
        "cases": results,
        "sina_history": sina,
        "elapsed_sec": round(time.time() - t0, 1),
        "reading": {
            "CROSS_SECTION_ONLY": "no reachable face returns a per-symbol daily series; "
                                  "the 2026-11-21..12-04 hole stays unrecoverable from this host "
                                  "and r2507's parallel-panel boundary is the honest one",
            "SERIES_AVAILABLE": "a series exists -- do NOT splice it until its rows clear the "
                                "same-quantity check (corr/sign vs overlapping panel days)",
        }.get(verdict, "nothing reachable: the hole question cannot be answered from here"),
    }
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    print(json.dumps({"verdict": verdict,
                      "reachable": [r["case"] for r in reachable],
                      "multi_date": [r["case"] for r in multi],
                      "sina_dates": len(sina.get("dates") or []),
                      "out": os.path.relpath(OUT, ROOT)}, ensure_ascii=False))
    return 0 if verdict != "MECHANISM_FAILURE" else 2


if __name__ == "__main__":
    sys.exit(main())
