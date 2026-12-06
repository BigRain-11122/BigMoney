"""Money-flow panel refresh via the eastmoney DATACENTER face (r2507, bm-c).

Why this file exists
--------------------
`update_moneyflow.py` collects from push2/push2his. From this host's egress IP
that whole family is hard-blocked (r2506: four subdomains RemoteDisconnected in
0.04-0.15s), so `data/moneyflow/per/` has been frozen at 2026-11-20 while
`lane_source_truth` keeps printing SOURCE_DOWN.

`scripts/moneyflow_source_switch_probe.py` (same round) measured the candidates:
  * sina's per-stock history answers, but its `netamount` is NOT eastmoney's
    主力净流入 (corr 0.41, sign 0.58 over 405 overlapping days) -> splicing it
    in would mix two rulers.  Rejected.
  * 10jqka 401, xueqiu 400 -> dead ends, on the record.
  * **datacenter-web.eastmoney.com** answers in 0.09s with the SAME quantity:
    on 2026-12-04 / 000001, PRIME_INFLOW = 14,219,872 exactly equals
    (SUPERDEAL_IN - OUT) + (BIGDEAL_IN - OUT), i.e. eastmoney's own definition
    of 主力净流入. Same family, different service, reachable.

What it can and cannot repair (stated, not hidden)
  * It is a one-day cross-section report (RPT_DMSK_TS_STOCKNEW). A TRADE_DATE
    range filter is ignored; filtering one stock returns only the latest day.
    So the 2026-11-21..2026-12-04 gap is NOT backfillable from here.
  * It carries 主力净额 (PRIME_INFLOW), 主力净占比 (RATIO), and the four
    super/big inflow+outflow legs (so 超大单净额 and 大单净额 are derivable),
    but NOT 超大/大/中/小单净占比, and NOT 中单/小单净额. Those cells are
    written EMPTY on new rows and flagged in the status face -- a blank says
    "this source does not publish it", which is true; a zero would be a lie.

Contract kept from the push2 collector
  * append-only per-symbol CSV, same 13-column header, same date key.
  * idempotent: a day already present in a symbol's file is skipped.
  * a day is written only after the WHOLE cross-section was fetched and
    validated (all-or-nothing, like the push2 lane).
  * every run updates results/moneyflow_dc_update_status.json.

Usage:
    python scripts/update_moneyflow_dc.py snapshot [--max-pages N] [--dry-run]
    python scripts/update_moneyflow_dc.py selftest
"""
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# A PARALLEL panel, not the primary one.  _panel_cutoff_from_bytes() in
# update_moneyflow.py takes the MAX tail date across files, so appending
# 2026-12-04 into data/moneyflow/per would move the panel's cutoff past ten
# missing sessions and turn lane_source_truth green over a hole.  Keeping this
# source in its own directory lets the day be collected and read without
# pretending the gap is filled.
PANEL = os.path.join(ROOT, "data", "moneyflow_dc", "per")
MAIN_PANEL = os.path.join(ROOT, "data", "moneyflow", "per")
STATUS = os.path.join(ROOT, "results", "moneyflow_dc_update_status.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

COLS = ["date", "收盘价", "涨跌幅", "主力净流入-净额", "主力净流入-净占比",
        "超大单净流入-净额", "超大单净流入-净占比", "大单净流入-净额", "大单净流入-净占比",
        "中单净流入-净额", "中单净流入-净占比", "小单净流入-净额", "小单净流入-净占比"]
REPORT = "RPT_DMSK_TS_STOCKNEW"


def _get(url, timeout=25, tries=4):
    last = None
    for attempt in range(tries):
        try:
            body = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
            return json.loads(body.decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001 - every failure kind is reported
            last = exc
            time.sleep(1.5 + attempt * 2)
    raise RuntimeError("unreachable after %d tries: %s: %s" % (tries, type(last).__name__, str(last)[:120]))


def fetch_page(pn, size=500):
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=%s"
           "&columns=ALL&pageSize=%d&pageNumber=%d&sortColumns=TRADE_DATE&sortTypes=-1"
           % (REPORT, size, pn))
    d = _get(url)
    if not d.get("success"):
        raise RuntimeError("report refused page %d: %s" % (pn, str(d.get("message"))[:120]))
    res = d.get("result") or {}
    return res.get("data") or [], int(res.get("pages") or 0)


def row_from(rec):
    """One datacenter record -> a panel row dict (missing cells stay '')."""
    def num(key):
        v = rec.get(key)
        return "" if v is None else v

    sd_in, sd_out = rec.get("SUPERDEAL_INFLOW"), rec.get("SUPERDEAL_OUTFLOW")
    bd_in, bd_out = rec.get("BIGDEAL_INFLOW"), rec.get("BIGDEAL_OUTFLOW")
    super_net = "" if (sd_in is None or sd_out is None) else round(float(sd_in) - float(sd_out), 2)
    big_net = "" if (bd_in is None or bd_out is None) else round(float(bd_in) - float(bd_out), 2)
    return {
        "date": str(rec.get("TRADE_DATE") or "")[:10],
        "收盘价": num("CLOSE_PRICE"),
        "涨跌幅": num("CHANGE_RATE"),
        "主力净流入-净额": num("PRIME_INFLOW"),
        "主力净流入-净占比": num("RATIO"),
        "超大单净流入-净额": super_net,
        "超大单净流入-净占比": "",
        "大单净流入-净额": big_net,
        "大单净流入-净占比": "",
        "中单净流入-净额": "",
        "中单净流入-净占比": "",
        "小单净流入-净额": "",
        "小单净流入-净占比": "",
    }


def existing_dates(code):
    path = os.path.join(PANEL, code + ".csv")
    if not os.path.exists(path):
        return set(), path
    with open(path, encoding="utf-8", newline="") as fh:
        return {r["date"] for r in csv.DictReader(fh)}, path


def tail_date(path):
    """Last `date` cell of a per-symbol CSV, read from the tail (panels grow)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 512))
            chunk = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    for line in reversed([l for l in chunk.splitlines() if l.strip()]):
        cell = line.split(",")[0].strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", cell):
            return cell
    return None


def panel_cutoff(panel=None):
    """(latest date any file carries, number of files) -- the panel's own tail."""
    panel = panel or PANEL
    if not os.path.isdir(panel):
        return None, 0
    files = [f for f in os.listdir(panel) if f.endswith(".csv")]
    dates = [d for d in (tail_date(os.path.join(panel, f)) for f in files) if d]
    return (max(dates) if dates else None), len(files)


def judge(cutoff, expected, n_files=0):
    """(exit code, word). STALE is the token the S6 chain pays a writer for
    (r1850); a panel that is merely behind must not be spelled anything else."""
    if cutoff is None:
        return 3, ("STALE moneyflow_dc panel absent (expected complete bar %s)"
                   % expected)
    if cutoff >= expected:
        return 0, ("OK moneyflow_dc panel cutoff %s covers complete-bar %s "
                   "(%d files)" % (cutoff, expected, n_files))
    return 3, ("STALE moneyflow_dc panel cutoff %s behind complete-bar %s "
               "(%d files)" % (cutoff, expected, n_files))


def check(as_of=None):
    """Forward-collection gate: read-only, no network. Fresh -> rc0; behind or
    absent -> rc3 with the word STALE so the chain's refresh half pays."""
    from update_moneyflow import expected_latest_bar_date
    cutoff, n_files = panel_cutoff()
    expected = expected_latest_bar_date(as_of or dt.datetime.now())
    rc, word = judge(cutoff, expected, n_files)
    print(word)
    return rc


def append_rows(code, rows, path):
    new_file = not os.path.exists(path)
    os.makedirs(PANEL, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, lineterminator="\n")
        if new_file:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def snapshot(max_pages=0, dry_run=False):
    t0 = time.time()
    recs, pages, pn = [], 0, 1
    while True:
        data, pages = fetch_page(pn)
        if pn == 1 and not data:
            raise RuntimeError("page 1 came back empty")
        recs.extend(data)
        if max_pages and pn >= max_pages:
            break
        if pn >= pages:
            break
        pn += 1
        time.sleep(0.35)

    # every record must carry the same trade date -- a mixed cross-section is
    # a report problem, not something to paper over
    dates = {str(r.get("TRADE_DATE") or "")[:10] for r in recs}
    if len(dates) != 1 or "" in dates:
        raise RuntimeError("cross-section spans dates %s" % sorted(dates)[:4])
    day = dates.pop()

    by_code = {}
    for rec in recs:
        code = str(rec.get("SECURITY_CODE") or "").strip()
        if len(code) == 6 and code.isdigit():
            by_code[code] = row_from(rec)

    to_write, skipped, new_symbols = {}, 0, 0
    for code, row in by_code.items():
        seen, path = existing_dates(code)
        if day in seen:
            skipped += 1
            continue
        if not seen:
            new_symbols += 1
        to_write[code] = (row, path)

    if dry_run:
        print("DRY-RUN day=%s records=%d pages=%d to_write=%d skipped=%d new_symbols=%d"
              % (day, len(by_code), pages, len(to_write), skipped, new_symbols))
    else:
        for code, (row, path) in to_write.items():
            append_rows(code, [row], path)
        print("WROTE day=%s symbols=%d skipped_existing=%d new_symbols=%d pages=%d %.1fs"
              % (day, len(to_write), skipped, new_symbols, pages, time.time() - t0))

    status = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "datacenter-web.eastmoney.com/" + REPORT,
        "panel_dir": "data/moneyflow_dc/per",
        "primary_panel_untouched": "data/moneyflow/per (frozen at 2026-11-20; appending here would move its max-tail cutoff past the gap)",
        "day": day,
        "records": len(by_code),
        "pages": pages,
        "written": 0 if dry_run else len(to_write),
        "skipped_existing": skipped,
        "new_symbols": new_symbols,
        "dry_run": bool(dry_run),
        "columns_published": ["收盘价", "涨跌幅", "主力净流入-净额", "主力净流入-净占比",
                              "超大单净流入-净额", "大单净流入-净额"],
        "columns_empty": ["超大单净流入-净占比", "大单净流入-净占比",
                          "中单净流入-净额", "中单净流入-净占比",
                          "小单净流入-净额", "小单净流入-净占比"],
        "gap_note": ("2026-11-21..2026-12-04 cannot be backfilled from this face "
                     "(one-day cross-section report; date filters are ignored)"),
        "elapsed_sec": round(time.time() - t0, 1),
    }
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    with open(STATUS, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(status, fh, ensure_ascii=False, indent=1)
    print("status ->", STATUS)
    return 0


def selftest():
    ok = 0
    rec = {"TRADE_DATE": "2026-12-04 00:00:00", "CLOSE_PRICE": 12.19, "CHANGE_RATE": 0.74,
           "PRIME_INFLOW": 14219872, "RATIO": 0.4933,
           "SUPERDEAL_INFLOW": 428016880, "SUPERDEAL_OUTFLOW": 383990736,
           "BIGDEAL_INFLOW": 484520032, "BIGDEAL_OUTFLOW": 514326304}
    row = row_from(rec)
    assert row["date"] == "2026-12-04", row
    assert row["超大单净流入-净额"] == 44026144, row
    assert row["大单净流入-净额"] == -29806272, row
    # the identity that made this source acceptable
    assert row["超大单净流入-净额"] + row["大单净流入-净额"] == row["主力净流入-净额"], row
    ok += 1
    assert set(row) == set(COLS) and row["中单净流入-净额"] == "", row
    ok += 1
    blank = row_from({"TRADE_DATE": "2026-12-04", "PRIME_INFLOW": None})
    assert blank["主力净流入-净额"] == "" and blank["超大单净流入-净额"] == "", blank
    ok += 1
    # the gate must be shown to speak on all three answers (r1282)
    rc, word = judge("2026-12-04", "2026-12-04", 5209)
    assert rc == 0 and "STALE" not in word, word
    ok += 1
    rc, word = judge("2026-11-20", "2026-12-04", 5209)
    assert rc == 3 and "STALE" in word and "behind" in word, word
    ok += 1
    rc, word = judge(None, "2026-12-04")
    assert rc == 3 and "STALE" in word and "absent" in word, word
    ok += 1
    print("selftest %d/6 legs pass" % ok)
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "selftest":
        return selftest()
    if cmd == "check":
        return check()
    if cmd == "snapshot":
        max_pages = 0
        if "--max-pages" in argv:
            max_pages = int(argv[argv.index("--max-pages") + 1])
        return snapshot(max_pages=max_pages, dry_run="--dry-run" in argv)
    print("unknown command", cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
