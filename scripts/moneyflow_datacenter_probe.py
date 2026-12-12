"""Can the datacenter report fill the days push2 refuses to serve?

r2574 found the moneyflow panel stopped at 2026-11-20 while the expected last bar is
2026-12-04, and that the reason is not "eastmoney blocked this machine" but a narrower
one: the push2 family (push2 / 82.push2 / push2delay) refuses at the host layer, while
datacenter-web answers in ~0.1 s. That leaves a concrete question this face answers with
measurements instead of a guess:

  1. AVAILABILITY -- for each trading day the panel is missing, does
     RPT_DMSK_TS_STOCKNEW actually carry a full cross-section for that day?
  2. SAME RULER -- on days the panel already has, does the report's PRIME_INFLOW equal
     the panel's 主力净流入-净额, and do CLOSE_PRICE / CHANGE_RATE / the super- and
     big-order nets agree? A backfill built on a different caliber would poison the
     panel silently, so this is measured per code, not assumed.
  3. COVERAGE -- which of the panel's 12 frozen value columns can this report supply at
     all? Missing columns are printed as missing, never as zero (r1850: zero and
     "not measured" are not the same thing).

The ratio columns are the interesting case: the report carries one ratio field (RATIO)
whose unit is not documented on the wire, so the face does not guess a unit -- it scores
both hypotheses (x1 = already per-cent, x100 = a fraction) against the panel and reports
which one the data supports, with the error under each.

    python scripts/moneyflow_datacenter_probe.py probe
    python scripts/moneyflow_datacenter_probe.py --check
    python scripts/moneyflow_datacenter_probe.py --selftest

Reads:  data/moneyflow/per/<code>.csv (frozen 12-column schema), data/moneyflow/_status
        proxy via results/moneyflow_update_status.json, data/daily/sh510300.csv (the
        in-repo ETF calendar), data/fundamental/eligibility.csv (the universe).
Writes: results/moneyflow_datacenter_probe.json (evidence_cutoff = the day the probe
        considers "today's bar", so a reader can tell whether the face is stale).

Exit: 0 = probe completed (whatever the verdict), 2 = mechanism failure (network / no
      calendar / no panel), 3 = --check found the published face stale or self-inconsistent.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_DIR = os.path.join(ROOT, "data", "moneyflow", "per")
STATUS = os.path.join(ROOT, "results", "moneyflow_update_status.json")
CALENDAR = os.path.join(ROOT, "data", "daily", "sh510300.csv")
UNIVERSE = os.path.join(ROOT, "data", "fundamental", "eligibility.csv")
OUT = os.path.join(ROOT, "results", "moneyflow_datacenter_probe.json")

BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"
REPORT = "RPT_DMSK_TS_STOCKNEW"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Referer": "https://data.eastmoney.com/",
}

# The panel's frozen schema (scripts/update_moneyflow.py, R58 probe A). Chinese names are
# the on-disk header and are kept verbatim -- they are data, not labels.
PANEL_COLS = [
    "date",
    "收盘价",
    "涨跌幅",
    "主力净流入-净额",
    "主力净流入-净占比",
    "超大单净流入-净额",
    "超大单净流入-净占比",
    "大单净流入-净额",
    "大单净流入-净占比",
    "中单净流入-净额",
    "中单净流入-净占比",
    "小单净流入-净额",
    "小单净流入-净占比",
]

# Columns this report can supply, and how. Anything absent from this map is a coverage
# gap and is printed as one.
COVERED = {
    "收盘价": "CLOSE_PRICE",
    "涨跌幅": "CHANGE_RATE",
    "主力净流入-净额": "PRIME_INFLOW",
    "主力净流入-净占比": "RATIO",           # unit decided by measurement, see ratio_hypothesis
    "超大单净流入-净额": "SUPERDEAL_NET",   # SUPERDEAL_INFLOW - SUPERDEAL_OUTFLOW
    "大单净流入-净额": "BIGDEAL_NET",       # BIGDEAL_INFLOW - BIGDEAL_OUTFLOW
}
ABSENT = [c for c in PANEL_COLS[1:] if c not in COVERED]

AMOUNT_FIELDS = ["主力净流入-净额", "超大单净流入-净额", "大单净流入-净额"]
PRICE_FIELDS = ["收盘价", "涨跌幅"]
AMOUNT_TOL = 1.0        # yuan; the report rounds to whole yuan
PRICE_TOL = 1e-4
RATIO_TOL = 0.05        # percentage points
MIN_ROWS = 4000         # a full A-share cross-section is ~5.2k names
SAMPLE_CODES = 500      # page 1 slab, sorted by code


class Mechanism(Exception):
    """Something this face reads is missing or unreachable -- never silently skipped."""


# --------------------------------------------------------------------------- io


def read_panel_row(code: str, day: str, per_dir: str | None = None):
    """One panel row, or None. Malformed/foreign files are honest misses, not zeros."""
    per_dir = per_dir or PANEL_DIR
    path = os.path.join(per_dir, "%s.csv" % code)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            header = fh.readline().strip().split(",")
            if header[: len(PANEL_COLS)] != PANEL_COLS:
                return None
            for line in fh:
                parts = line.strip().split(",")
                if not parts or parts[0] != day:
                    continue
                row = {"date": day}
                for i, name in enumerate(PANEL_COLS[1:], start=1):
                    if i < len(parts):
                        row[name] = parts[i]
                return row
    except OSError:
        return None
    return None


def read_calendar(path: str | None = None) -> list[str]:
    path = path or CALENDAR
    if not os.path.exists(path):
        raise Mechanism("no in-repo calendar at %s" % path)
    out = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        for r in rd:
            d = (r.get("date") or "").strip()
            if d:
                out.append(d)
    if not out:
        raise Mechanism("calendar %s has no dates" % path)
    return out


def read_universe(path: str | None = None) -> list[str]:
    path = path or UNIVERSE
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(fh)
        for r in rd:
            code = (r.get("code") or "").strip()
            if code and (r.get("eligible") or "").strip().lower() in ("true", "1"):
                out.append(code)
    return out


def panel_cutoff(per_dir: str | None = None) -> str | None:
    """Newest date any panel file carries -- derived from bytes, not from a stamp."""
    per_dir = per_dir or PANEL_DIR
    if not os.path.isdir(per_dir):
        return None
    best = None
    for name in os.listdir(per_dir):
        if not name.endswith(".csv"):
            continue
        path = os.path.join(per_dir, name)
        try:
            with open(path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 400))
                tail = fh.read().decode("utf-8", "ignore")
        except OSError:
            continue
        for line in reversed([ln for ln in tail.splitlines() if ln.strip()]):
            day = line.split(",")[0]
            if len(day) == 10 and day[4] == "-" and day[7] == "-":
                if best is None or day > best:
                    best = day
                break
    return best


def expected_latest_bar(now: _dt.datetime, dates: list[str]) -> str:
    """15:30 rule: today's bar counts as expected only after the close."""
    cutoff = now.strftime("%Y-%m-%d")
    if now.hour < 15 or (now.hour == 15 and now.minute < 30):
        eligible = [d for d in dates if d < cutoff]
    else:
        eligible = [d for d in dates if d <= cutoff]
    if not eligible:
        raise Mechanism("calendar has no bar at or before %s" % cutoff)
    return max(eligible)


def http_json(url: str, timeout: float = 12.0) -> dict:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - every failure mode is a mechanism failure here
        raise Mechanism("%s: %r" % (url.split("?")[0], exc))


def fetch_day(day: str, time_=None) -> dict:
    """One day's cross-section. pageSize=SAMPLE_CODES: enough to score the ruler."""
    q = {
        "reportName": REPORT,
        "columns": "SECURITY_CODE,TRADE_DATE,CLOSE_PRICE,CHANGE_RATE,PRIME_INFLOW,RATIO,"
                   "SUPERDEAL_INFLOW,SUPERDEAL_OUTFLOW,BIGDEAL_INFLOW,BIGDEAL_OUTFLOW",
        "filter": "(TRADE_DATE='%s')" % day,
        "pageSize": str(SAMPLE_CODES),
        "pageNumber": "1",
        "sortColumns": "SECURITY_CODE",
        "sortTypes": "1",
    }
    url = BASE + "?" + urllib.parse.urlencode(q)
    payload = http_json(url)
    res = payload.get("result") or {}
    rows = res.get("data") or []
    return {"count": res.get("count") or 0, "pages": res.get("pages") or 0, "rows": rows}


# ------------------------------------------------------------------- arithmetic


def dc_row_to_panel(row: dict) -> dict:
    """Map one report row onto panel column names. Nets are derived, not guessed."""
    out = {}
    for col, src in COVERED.items():
        if src == "SUPERDEAL_NET":
            a = row.get("SUPERDEAL_INFLOW")
            b = row.get("SUPERDEAL_OUTFLOW")
            out[col] = None if a is None or b is None else float(a) - float(b)
        elif src == "BIGDEAL_NET":
            a = row.get("BIGDEAL_INFLOW")
            b = row.get("BIGDEAL_OUTFLOW")
            out[col] = None if a is None or b is None else float(a) - float(b)
        else:
            v = row.get(src)
            out[col] = None if v is None else float(v)
    return out


def _f(v):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def compare_row(panel: dict, mapped: dict) -> dict:
    """Field-level comparison. None on either side is UNMEASURED, never a match."""
    res = {}
    for col in PRICE_FIELDS + AMOUNT_FIELDS:
        pv = _f(panel.get(col))
        dv = mapped.get(col)
        if pv is None or dv is None:
            res[col] = {"status": "UNMEASURED", "panel": pv, "dc": dv}
            continue
        tol = PRICE_TOL if col in PRICE_FIELDS else AMOUNT_TOL
        gap = abs(pv - dv)
        res[col] = {
            "status": "MATCH" if gap <= tol else "MISMATCH",
            "panel": pv,
            "dc": dv,
            "gap": gap,
        }
    return res


def ratio_hypothesis(pairs: list[tuple[float, float]]) -> dict:
    """Score x1 and x100 against the panel and report both. The data picks the unit."""
    out = {}
    for name, scale in (("x1", 1.0), ("x100", 100.0)):
        errs = [abs(p - d * scale) for p, d in pairs if p is not None and d is not None]
        if not errs:
            out[name] = {"n": 0, "median_abs_err": None, "within_tol": 0}
            continue
        out[name] = {
            "n": len(errs),
            "median_abs_err": round(statistics.median(errs), 6),
            "within_tol": sum(1 for e in errs if e <= RATIO_TOL),
        }
    x1, x100 = out.get("x1", {}), out.get("x100", {})
    if (x1.get("n") or 0) == 0:
        out["verdict"] = "UNMEASURED"
    elif (x1.get("within_tol") or 0) >= (x100.get("within_tol") or 0):
        out["verdict"] = "RATIO_ALREADY_PERCENT"
    else:
        out["verdict"] = "RATIO_IS_FRACTION"
    return out


def field_verdict(stats: dict) -> str:
    """AGREES / DIFFERS / UNMEASURED from a {MATCH:n, MISMATCH:n, UNMEASURED:n} tally."""
    m = stats.get("MATCH", 0)
    x = stats.get("MISMATCH", 0)
    if m + x == 0:
        return "UNMEASURED"
    share = m / float(m + x)
    return "AGREES" if share >= 0.99 else "DIFFERS"


def missing_days(cutoff: str | None, expected: str, dates: list[str]) -> list[str]:
    """Trading days strictly after the panel's last row and at or before the expected bar."""
    return [d for d in dates if (cutoff is None or d > cutoff) and d <= expected]


def verdict_for(availability: list[dict], ruler_scored: bool, core_agrees: bool,
                columns_covered: int, columns_total: int) -> str:
    """Five facts, five words -- and no word that promises more than was measured.

    r2830: the retired word `DATACENTER_GAPS_THE_MISSING_DAYS` was a negative fact
    ("it does NOT cover all gap days") spelled like a capability ("it gaps the missing
    days"), and it sat ABOVE the ruler question, so a face written when 1 of 4 probed
    days answered never said whether the report's money numbers even agree with the
    panel. A reader -- or the next round's agent -- reads that as "the lane is
    recoverable". Order below answers the questions in the order a reader asks them:
    can it serve / is it the same ruler / does it cover the probed gap / how much of a row.
    """
    availability = availability or []
    probed = len(availability)
    servable = sum(1 for a in availability if a.get("full_cross_section"))
    if probed == 0:
        return "NOTHING_TO_BACKFILL"
    if servable == 0:
        return "DATACENTER_SERVES_NONE_OF_THE_PROBED_GAP"
    if not ruler_scored:
        # Rows exist for a gap day but no overlap day produced any: the report's numbers
        # have never been compared with the panel, so no fill claim is payable.
        return "DATACENTER_UNVERIFIED_AGAINST_PANEL"
    if not core_agrees:
        return "DATACENTER_IS_A_DIFFERENT_RULER"
    if servable < probed:
        return "DATACENTER_COVERS_PART_OF_THE_PROBED_GAP"
    if columns_covered < columns_total:
        return "DATACENTER_CAN_FILL_PART_OF_THE_ROW"
    return "DATACENTER_CAN_FILL_THE_ROW"


def verdict_facts(availability: list[dict], ruler_scored: bool, overlap_rows: int,
                  missing: int, probed: int) -> list[str]:
    """The same reading as the verdict, in sentences that cannot be read as its opposite.

    Every sentence is derived from the measured dicts; none is handwritten per run.
    """
    availability = availability or []
    servable = [a.get("day") for a in availability if a.get("full_cross_section")]
    return [
        "the report served %d of %d probed gap day(s) with a full cross-section%s"
        % (len(servable), len(availability),
           (" (" + ", ".join(str(d) for d in servable) + ")") if servable else ""),
        "the gap is %d trading day(s) wide and the probe asked %d of them -- a probe "
        "cannot speak for the days it never requested" % (missing, probed),
        ("the report's numbers were compared with the panel on %d overlap row(s)"
         % overlap_rows) if ruler_scored else
        "no overlap day returned any row: the report's numbers have NEVER been compared "
        "with the panel, so 'the gap is fillable' is not a measured claim",
    ]


# ------------------------------------------------------------------------ probe


def probe(sample_overlap_days: int = 2) -> dict:
    now = _dt.datetime.now()
    dates = read_calendar()
    expected = expected_latest_bar(now, dates)
    cutoff = panel_cutoff()
    if cutoff is None:
        raise Mechanism("no panel rows under %s" % PANEL_DIR)
    universe = read_universe()
    gap_days = missing_days(cutoff, expected, dates)
    # keep the probe bounded: the two days nearest the cutoff plus both ends of the gap
    if len(gap_days) > 4:
        gap_days_probe = [gap_days[0], gap_days[1], gap_days[-2], gap_days[-1]]
    else:
        gap_days_probe = list(gap_days)

    availability = []
    for day in gap_days_probe:
        got = fetch_day(day)
        availability.append({
            "day": day,
            "success": got["count"] > 0,
            "count": got["count"],
            "pages": got["pages"],
            "full_cross_section": got["count"] >= MIN_ROWS,
        })
        time.sleep(0.6)

    # Overlap days: the panel already has these, so the ruler can be scored exactly.
    overlap_req = [d for d in dates if d <= cutoff][-sample_overlap_days:]
    tally = {c: {"MATCH": 0, "MISMATCH": 0, "UNMEASURED": 0} for c in PRICE_FIELDS + AMOUNT_FIELDS}
    ratio_pairs: list[tuple[float, float]] = []
    overlap_detail = []
    mismatch_head = []
    for day in overlap_req:
        got = fetch_day(day)
        rows = got["rows"]
        if not rows:
            overlap_detail.append({"day": day, "rows": 0, "note": "report returned nothing"})
            continue
        used = 0
        day_tally = {c: {"MATCH": 0, "MISMATCH": 0, "UNMEASURED": 0} for c in PRICE_FIELDS + AMOUNT_FIELDS}
        for row in rows:
            code = str(row.get("SECURITY_CODE") or "")
            if not code:
                continue
            panel = read_panel_row(code, day)
            if panel is None:
                continue
            used += 1
            mapped = dc_row_to_panel(row)
            cmp_ = compare_row(panel, mapped)
            for col, verdict in cmp_.items():
                status = verdict["status"]
                tally[col][status] += 1
                day_tally[col][status] += 1
                if status == "MISMATCH" and len(mismatch_head) < 8:
                    mismatch_head.append({
                        "day": day, "code": code, "field": col,
                        "panel": verdict["panel"], "dc": verdict["dc"], "gap": verdict["gap"],
                    })
            pv = _f(panel.get("主力净流入-净占比"))
            dv = mapped.get("主力净流入-净占比")
            if pv is not None and dv is not None:
                ratio_pairs.append((pv, dv))
        overlap_detail.append({"day": day, "rows": len(rows), "matched_codes": used})
        time.sleep(0.6)

    field_verdicts = {
        c: {
            "verdict": field_verdict(tally[c]),
            "match": tally[c]["MATCH"],
            "mismatch": tally[c]["MISMATCH"],
            "unmeasured": tally[c]["UNMEASURED"],
        }
        for c in PRICE_FIELDS + AMOUNT_FIELDS
    }
    ratio = ratio_hypothesis(ratio_pairs)

    core_agrees = all(
        field_verdicts[c]["verdict"] == "AGREES" for c in AMOUNT_FIELDS + PRICE_FIELDS
    )
    columns_covered = len(COVERED)
    columns_total = len(PANEL_COLS) - 1
    overlap_rows_total = sum(int(d.get("rows") or 0) for d in overlap_detail)
    ruler_scored = overlap_rows_total > 0 and any(
        tally[c]["MATCH"] + tally[c]["MISMATCH"] > 0 for c in PRICE_FIELDS + AMOUNT_FIELDS
    )
    verdict = verdict_for(availability, ruler_scored, core_agrees,
                          columns_covered, columns_total)

    return {
        "ts": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": expected,
        "report": REPORT,
        "panel_cutoff": cutoff,
        "expected_latest_bar": expected,
        "missing_trading_days": len(gap_days),
        "missing_days": gap_days,
        "probed_gap_days": gap_days_probe,
        "availability": availability,
        "min_rows_for_cross_section": MIN_ROWS,
        "overlap_days": overlap_req,
        "overlap_detail": overlap_detail,
        "overlap_rows_total": overlap_rows_total,
        "ruler_scored": ruler_scored,
        "probed_days": len(availability),
        "servable_days_now": [a["day"] for a in availability if a.get("full_cross_section")],
        "field_verdicts": field_verdicts,
        "ratio_unit": ratio,
        "columns_covered": columns_covered,
        "columns_total": columns_total,
        "covered_columns": sorted(COVERED),
        "absent_columns": ABSENT,
        "mismatch_head": mismatch_head,
        "universe_n": len(universe),
        "verdict_facts": verdict_facts(availability, ruler_scored, overlap_rows_total,
                                       len(gap_days), len(gap_days_probe)),
        "verdict": verdict,
    }


DAYLINE = ("/api/qt/stock/fflow/daykline/get?lmt=0&klt=101&secid=1.600000"
           "&fields1=f1,f2,f3,f7&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,"
           "f61,f62,f63")

# The hosts the moneyflow lane has ever been pointed at, plus the two prefixes the CDN
# answers on. r2574 read "push2 family refuses this machine" off three of them; this list
# exists to tell a host apart from a family.
HOSTS = [
    "push2his.eastmoney.com",
    "1.push2his.eastmoney.com",
    "7.push2his.eastmoney.com",
    "83.push2his.eastmoney.com",
    "push2.eastmoney.com",
    "82.push2.eastmoney.com",
]

MATRIX_OUT = os.path.join(ROOT, "results", "moneyflow_endpoint_matrix.json")
FLAKE_ATTEMPTS = 12
GAP_SAMPLE_CODES = 6
RETRY_ATTEMPTS = 10


def classify_probe(status, klines: int, error: str | None) -> str:
    """REFUSED / NO_KLINES / SERVES_ROWS -- three different facts, three different words."""
    if status == "ERR":
        return "REFUSED" if "RemoteDisconnected" in (error or "") or "handshake" in (error or "") \
            else "ERROR_OTHER"
    if status != 200:
        return "HTTP_%s" % status
    return "SERVES_ROWS" if klines > 0 else "NO_KLINES"


def fetch_dayline(host: str, timeout: float = 8.0):
    """One daykline request against one host. Returns (status, klines, last_day, error)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request("https://" + host + DAYLINE, headers=HEADERS)
    try:
        with opener.open(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            klines = ((payload or {}).get("data") or {}).get("klines") or []
            last = str(klines[-1]).split(",")[0][:10] if klines else None
            return resp.status, len(klines), last, None
    except Exception as exc:  # noqa: BLE001
        return "ERR", 0, None, repr(exc)


def collector_rows(code: str, market: str):
    """Rows through the collector's OWN parser (zero reimplementation).

    scripts/update_moneyflow.fetch_one is the exact code path a refresh uses, so a gap
    day found here is a gap day the running collector would have written.
    """
    try:
        import importlib

        mod = importlib.import_module("update_moneyflow")
    except Exception as exc:  # noqa: BLE001
        raise Mechanism("cannot import update_moneyflow: %r" % exc)
    return mod.fetch_one(code, market)


def market_of(code: str) -> str:
    if code.startswith(("60", "68", "51", "58", "11")):
        return "sh"
    if code.startswith(("00", "30", "12", "15", "16", "18")):
        return "sz"
    return "bj"


def gap_coverage(rows: list[dict], gap_days: list[str]) -> dict:
    """How many of the gap days a row set actually carries. Missing != zero."""
    got = {str(r.get("date")) for r in rows}
    hit = [d for d in gap_days if d in got]
    return {
        "n_rows": len(rows),
        "covered": len(hit),
        "gap_days": len(gap_days),
        "first_gap_day_covered": bool(hit),
        "max_date": max(got) if got else None,
        "missing": [d for d in gap_days if d not in got],
    }


def matrix_verdict(collector_share: float, bare_share: float, any_host_reachable: bool) -> str:
    """The verdict follows the collector's own path -- the bare probe is a second opinion.

    A bare 0/12 while the collector path succeeds is not a contradiction: the two requests
    differ in UA and in the `ut=/_=` params, so one shape can be refused while the other
    is served. Which shape the LANE uses is the one that decides.
    """
    if collector_share >= 1.0 and bare_share >= 0.99:
        return "PUSH2HIS_STABLE"
    if collector_share > 0.0:
        return "PUSH2HIS_FLAKY_BUT_REACHABLE"
    if any_host_reachable:
        return "PUSH2HIS_SERVES_BUT_COLLECTOR_LOOSES_THE_GAP"
    return "PUSH2_FAMILY_REFUSES_EVERY_HOST"


def matrix() -> dict:
    """Is the gap unservable, or is one host in the family refusing while others serve?"""
    now = _dt.datetime.now()
    dates = read_calendar()
    expected = expected_latest_bar(now, dates)
    cutoff = panel_cutoff()
    if cutoff is None:
        raise Mechanism("no panel rows under %s" % PANEL_DIR)
    gap_days = missing_days(cutoff, expected, dates)

    per_host = []
    for host in HOSTS:
        status, klines, last, err = fetch_dayline(host)
        per_host.append({
            "host": host,
            "status": status,
            "klines": klines,
            "last_day": last,
            "verdict": classify_probe(status, klines, err),
            "error": err,
        })
        time.sleep(0.5)

    reachable = [h for h in per_host if h["verdict"] == "SERVES_ROWS"]
    serves_gap = [h for h in reachable if (h["last_day"] or "") >= expected]

    # Flake rate on the collector's own host: one success does not make it stable.
    flake = []
    for _ in range(FLAKE_ATTEMPTS):
        status, klines, last, err = fetch_dayline("push2his.eastmoney.com")
        flake.append({"status": status, "klines": klines,
                      "verdict": classify_probe(status, klines, err)})
        time.sleep(0.5)
    ok_share = sum(1 for f in flake if f["verdict"] == "SERVES_ROWS") / float(len(flake))

    # Would the running collector's own code path deliver the gap?
    universe = read_universe()
    sample = [c for c in universe[:GAP_SAMPLE_CODES]] or ["600000", "000001"]
    samples = []
    for code in sample:
        entry = {"code": code, "market": market_of(code)}
        try:
            rows = collector_rows(code, entry["market"])
            entry.update(gap_coverage(rows, gap_days))
            entry["ok"] = True
        except Exception as exc:  # noqa: BLE001
            entry.update({"ok": False, "error": repr(exc)[:160]})
        samples.append(entry)
        time.sleep(2.5)

    # Same code, many attempts: one success is a rescue, not a stable source. The number
    # this returns is the only honest basis for "how many retries does the lane need".
    retry_code = "600000"
    retry = []
    for _ in range(RETRY_ATTEMPTS):
        entry = {"ok": False}
        try:
            rows = collector_rows(retry_code, market_of(retry_code))
            entry = {"ok": True}
            entry.update(gap_coverage(rows, gap_days))
        except Exception as exc:  # noqa: BLE001
            entry["error"] = repr(exc)[:120]
        retry.append(entry)
        time.sleep(1.2)
    retry_ok = sum(1 for r in retry if r.get("ok"))
    retry_complete = sum(1 for r in retry if r.get("ok") and r.get("covered") == len(gap_days))

    covered = [s for s in samples if s.get("ok") and s.get("covered") == len(gap_days)]
    collector_share = len(covered) / float(len(samples)) if samples else 0.0
    verdict = matrix_verdict(collector_share, ok_share, bool(reachable))

    return {
        "ts": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "evidence_cutoff": expected,
        "panel_cutoff": cutoff,
        "expected_latest_bar": expected,
        "missing_trading_days": len(gap_days),
        "missing_days": gap_days,
        "hosts": per_host,
        "reachable_hosts": [h["host"] for h in reachable],
        "hosts_serving_the_gap": [h["host"] for h in serves_gap],
        "flake_attempts": len(flake),
        "flake_ok": sum(1 for f in flake if f["verdict"] == "SERVES_ROWS"),
        "flake_ok_share": round(ok_share, 3),
        "flake_detail": flake,
        "collector_gap_samples": samples,
        "collector_samples_complete": len(covered),
        "collector_samples_n": len(samples),
        "collector_ok_share": round(collector_share, 3),
        "collector_retry": {
            "code": retry_code,
            "attempts": len(retry),
            "ok": retry_ok,
            "ok_share": round(retry_ok / float(len(retry)), 3) if retry else 0.0,
            "gap_complete": retry_complete,
            "detail": retry,
        },
        "verdict": verdict,
    }


def check_matrix(payload: dict | None = None) -> tuple[int, dict]:
    problems = []
    if payload is None:
        if not os.path.exists(MATRIX_OUT):
            return 3, {"ok": False, "problems": ["no published matrix at %s" % MATRIX_OUT]}
        with open(MATRIX_OUT, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    now = _dt.datetime.now()
    try:
        expected = expected_latest_bar(now, read_calendar())
    except Mechanism as exc:
        return 2, {"ok": False, "problems": [str(exc)]}
    cutoff = panel_cutoff()
    if payload.get("panel_cutoff") != cutoff:
        problems.append("STALE: matrix was written on panel_cutoff=%r, the panel now ends %r"
                        % (payload.get("panel_cutoff"), cutoff))
    elif payload.get("expected_latest_bar") != expected:
        problems.append("STALE: matrix expected %r, today's expected bar is %r"
                        % (payload.get("expected_latest_bar"), expected))
    if payload.get("verdict") == "PUSH2HIS_STABLE" and (payload.get("flake_ok_share") or 0) < 0.99:
        problems.append("verdict claims STABLE below the 99% flake bar")
    if payload.get("reachable_hosts") and not payload.get("hosts_serving_the_gap") \
            and payload.get("verdict") == "PUSH2HIS_FLAKY_BUT_REACHABLE":
        problems.append("verdict claims the gap is served while no host serves it")
    share = payload.get("collector_ok_share")
    if payload.get("verdict") == "PUSH2HIS_FLAKY_BUT_REACHABLE" and not share:
        problems.append("FLAKY verdict with zero collector success share")
    if payload.get("verdict") == "PUSH2_FAMILY_REFUSES_EVERY_HOST" and share:
        problems.append("REFUSED verdict while the collector path succeeded (share=%r)" % share)
    return (0 if not problems else 3), {"ok": not problems, "problems": problems}


def check(payload: dict | None = None) -> tuple[int, dict]:
    """Re-derive the things the published face claims, from bytes on disk."""
    problems = []
    if payload is None:
        if not os.path.exists(OUT):
            return 3, {"ok": False, "problems": ["no published face at %s" % OUT]}
        with open(OUT, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    now = _dt.datetime.now()
    try:
        dates = read_calendar()
        expected = expected_latest_bar(now, dates)
    except Mechanism as exc:
        return 2, {"ok": False, "problems": [str(exc)]}
    cutoff = panel_cutoff()
    if payload.get("panel_cutoff") != cutoff:
        # The panel moved after the face was written: the availability reading is about
        # that older gap, and this face cannot re-label itself as current.
        problems.append(
            "STALE: face was written on panel_cutoff=%r, the panel now ends %r"
            % (payload.get("panel_cutoff"), cutoff)
        )
    elif payload.get("expected_latest_bar") != expected:
        problems.append(
            "STALE: face expected bar %r, today's expected bar is %r"
            % (payload.get("expected_latest_bar"), expected)
        )
    elif payload.get("missing_trading_days") != len(
        missing_days(cutoff, expected, dates)
    ):
        problems.append("missing-day count does not recompute")
    if payload.get("columns_total") != len(PANEL_COLS) - 1:
        problems.append("columns_total disagrees with the frozen schema")
    if sorted(payload.get("absent_columns") or []) != sorted(ABSENT):
        problems.append("absent_columns disagrees with the mapping")
    covered = payload.get("covered_columns") or []
    if sorted(covered) != sorted(COVERED):
        problems.append("covered_columns disagrees with the mapping")
    if payload.get("verdict") == "DATACENTER_CAN_FILL_THE_ROW" and ABSENT:
        problems.append("verdict claims a full row while columns are absent")
    # r2830: a fill claim is only payable on a scored ruler, and the retired word must
    # never come back through a stale or hand-edited face.
    probed = payload.get("probed_days")
    servable = payload.get("servable_days_now") or []
    if payload.get("verdict") == "DATACENTER_GAPS_THE_MISSING_DAYS":
        problems.append("retired verdict: that word spelled a negative fact as a capability")
    if isinstance(probed, int) and len(servable) > probed:
        problems.append("servable_days_now names more days than the probe asked")
    if payload.get("ruler_scored") and int(payload.get("overlap_rows_total") or 0) <= 0:
        problems.append("face says the ruler was scored on zero overlap rows")
    if payload.get("verdict") in ("DATACENTER_CAN_FILL_PART_OF_THE_ROW",
                                  "DATACENTER_CAN_FILL_THE_ROW",
                                  "DATACENTER_COVERS_PART_OF_THE_PROBED_GAP"):
        if not payload.get("ruler_scored"):
            problems.append("verdict promises coverage while the ruler was never scored")
    return (0 if not problems else 3), {"ok": not problems, "problems": problems}


# --------------------------------------------------------------------- selftest


def _mk_panel(tmp, code, rows):
    os.makedirs(tmp, exist_ok=True)
    path = os.path.join(tmp, "%s.csv" % code)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(PANEL_COLS) + "\n")
        for r in rows:
            fh.write(",".join(str(r.get(c, "")) for c in PANEL_COLS) + "\n")
    return tmp


def selftest() -> int:
    import tempfile

    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append((name, True, ""))
        except AssertionError as exc:
            legs.append((name, False, str(exc)))

    def t_nets():
        row = {
            "SUPERDEAL_INFLOW": 10.0, "SUPERDEAL_OUTFLOW": 4.0,
            "BIGDEAL_INFLOW": 7.0, "BIGDEAL_OUTFLOW": 9.0,
            "PRIME_INFLOW": -1.5, "CLOSE_PRICE": 10.0, "CHANGE_RATE": 1.0, "RATIO": 0.5,
        }
        m = dc_row_to_panel(row)
        assert m["超大单净流入-净额"] == 6.0, m
        assert m["大单净流入-净额"] == -2.0, m
        assert m["主力净流入-净额"] == -1.5

    leg("L1 net tiers are inflow minus outflow, signs kept", t_nets)

    def t_missing_null():
        m = dc_row_to_panel({"PRIME_INFLOW": None, "SUPERDEAL_INFLOW": 1.0,
                             "SUPERDEAL_OUTFLOW": None, "BIGDEAL_INFLOW": 1.0,
                             "BIGDEAL_OUTFLOW": 1.0, "CLOSE_PRICE": 1.0,
                             "CHANGE_RATE": 1.0, "RATIO": 1.0})
        assert m["主力净流入-净额"] is None
        assert m["超大单净流入-净额"] is None, "half a pair must not become a net"

    leg("L2 half a pair is unmeasured, not zero", t_missing_null)

    def t_compare_match():
        panel = {"收盘价": "10.00", "涨跌幅": "1.0", "主力净流入-净额": "-1500"}
        dc = {"收盘价": 10.0, "涨跌幅": 1.0, "主力净流入-净额": -1500.4}
        r = compare_row(panel, dc)
        assert r["收盘价"]["status"] == "MATCH"
        assert r["主力净流入-净额"]["status"] == "MATCH", r["主力净流入-净额"]

    leg("L3 same ruler inside tolerance reads MATCH", t_compare_match)

    def t_compare_mismatch():
        panel = {"收盘价": "10.00", "涨跌幅": "1.0", "主力净流入-净额": "-1500"}
        dc = {"收盘价": 10.0, "涨跌幅": 1.0, "主力净流入-净额": -150000.0}
        r = compare_row(panel, dc)
        assert r["主力净流入-净额"]["status"] == "MISMATCH"
        assert r["主力净流入-净额"]["gap"] == 148500.0

    leg("L4 a different caliber is a MISMATCH, not a rounding", t_compare_mismatch)

    def t_compare_unmeasured():
        r = compare_row({"主力净流入-净额": ""}, {"主力净流入-净额": 1.0})
        assert r["主力净流入-净额"]["status"] == "UNMEASURED"

    leg("L5 empty panel cell is UNMEASURED (not a match, not a mismatch)", t_compare_unmeasured)

    def t_ratio_unit():
        pairs = [(1.23, 1.23), (0.5, 0.5), (-2.0, -2.0)]
        assert ratio_hypothesis(pairs)["verdict"] == "RATIO_ALREADY_PERCENT"
        pairs2 = [(1.23, 0.0123), (0.5, 0.005)]
        assert ratio_hypothesis(pairs2)["verdict"] == "RATIO_IS_FRACTION"
        assert ratio_hypothesis([])["verdict"] == "UNMEASURED"

    leg("L6 the ratio unit is scored, not assumed", t_ratio_unit)

    def t_missing_days():
        dates = ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21"]
        assert missing_days("2026-11-19", "2026-11-21", dates) == ["2026-11-20", "2026-11-21"]
        assert missing_days("2026-11-21", "2026-11-21", dates) == []
        assert missing_days(None, "2026-11-19", dates) == ["2026-11-18", "2026-11-19"]

    leg("L7 gap = days strictly after the panel and at or before the expected bar", t_missing_days)

    def t_1530_rule():
        dates = ["2026-12-03", "2026-12-04"]
        before = _dt.datetime(2026, 12, 4, 15, 29)
        after = _dt.datetime(2026, 12, 4, 15, 30)
        assert expected_latest_bar(before, dates) == "2026-12-03"
        assert expected_latest_bar(after, dates) == "2026-12-04"

    leg("L8 the 15:30 close rule decides what 'expected' means", t_1530_rule)

    def t_panel_row_roundtrip():
        with tempfile.TemporaryDirectory() as tmp:
            _mk_panel(tmp, "000001", [
                {"date": "2026-11-20", "收盘价": "12.22", "涨跌幅": "1.5",
                 "主力净流入-净额": "-132873104"},
            ])
            row = read_panel_row("000001", "2026-11-20", per_dir=tmp)
            assert row and row["收盘价"] == "12.22", row
            assert read_panel_row("000001", "2026-11-19", per_dir=tmp) is None
            assert read_panel_row("999999", "2026-11-20", per_dir=tmp) is None

    leg("L9 panel row read matches the frozen header exactly", t_panel_row_roundtrip)

    def t_panel_foreign_schema():
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "000002.csv"), "w", encoding="utf-8") as fh:
                fh.write("date,junk\n2026-11-20,1\n")
            assert read_panel_row("000002", "2026-11-20", per_dir=tmp) is None

    leg("L10 a foreign schema is a miss, never a silent zero", t_panel_foreign_schema)

    def t_panel_cutoff():
        with tempfile.TemporaryDirectory() as tmp:
            _mk_panel(tmp, "000001", [{"date": "2026-11-19"}, {"date": "2026-11-20"}])
            _mk_panel(tmp, "600000", [{"date": "2026-11-18"}])
            assert panel_cutoff(per_dir=tmp) == "2026-11-20"

    leg("L11 cutoff is the newest date any panel file carries", t_panel_cutoff)

    def t_coverage_honesty():
        # 6 of 12 value columns: the report has no 中单/小单 tiers and no net-share for
        # the two big tiers. Saying so is the point of this leg.
        assert len(COVERED) == 6, len(COVERED)
        assert "中单净流入-净额" in ABSENT and "小单净流入-净额" in ABSENT
        assert "超大单净流入-净占比" in ABSENT and "大单净流入-净占比" in ABSENT

    leg("L12 coverage gap is enumerated, not glossed", t_coverage_honesty)

    def t_field_verdict():
        assert field_verdict({"MATCH": 100, "MISMATCH": 0, "UNMEASURED": 0}) == "AGREES"
        assert field_verdict({"MATCH": 90, "MISMATCH": 10, "UNMEASURED": 0}) == "DIFFERS"
        assert field_verdict({"MATCH": 0, "MISMATCH": 0, "UNMEASURED": 5}) == "UNMEASURED"

    leg("L13 a field verdict needs measurements behind it", t_field_verdict)

    def t_check_stale():
        with tempfile.TemporaryDirectory() as tmp:
            _mk_panel(tmp, "000001", [{"date": "2026-11-20"}])
            payload = {
                "panel_cutoff": "2026-11-19",
                "expected_latest_bar": "2026-11-20",
                "missing_trading_days": 0,
                "columns_total": len(PANEL_COLS) - 1,
                "absent_columns": ABSENT,
                "covered_columns": sorted(COVERED),
                "verdict": "DATACENTER_CAN_FILL_PART_OF_THE_ROW",
            }
            old = globals()["PANEL_DIR"]
            globals()["PANEL_DIR"] = tmp
            try:
                rc, rep = check(payload)
            finally:
                globals()["PANEL_DIR"] = old
            assert rc == 3 and any("STALE" in p for p in rep["problems"]), rep

    leg("L14 a face written on an older panel says STALE instead of looking fresh", t_check_stale)

    def _avail(n_full, n_partial=0):
        out = [{"day": "2026-12-%02d" % (i + 1), "success": True, "count": 5212,
                "pages": 11, "full_cross_section": True} for i in range(n_full)]
        out += [{"day": "2026-12-%02d" % (i + 20), "success": False, "count": 0,
                 "pages": 0, "full_cross_section": False} for i in range(n_partial)]
        return out

    def t_verdict_ladder():
        # nothing asked / nothing served / served but unscored / served and different /
        # served and agreeing but partial / full row
        assert verdict_for([], True, True, 6, 12) == "NOTHING_TO_BACKFILL"
        assert verdict_for(_avail(0, 4), True, True, 6, 12) == \
            "DATACENTER_SERVES_NONE_OF_THE_PROBED_GAP"
        assert verdict_for(_avail(1, 3), False, True, 6, 12) == \
            "DATACENTER_UNVERIFIED_AGAINST_PANEL"
        assert verdict_for(_avail(4), True, False, 6, 12) == "DATACENTER_IS_A_DIFFERENT_RULER"
        assert verdict_for(_avail(1, 3), True, True, 6, 12) == \
            "DATACENTER_COVERS_PART_OF_THE_PROBED_GAP"
        assert verdict_for(_avail(4), True, True, 6, 12) == \
            "DATACENTER_CAN_FILL_PART_OF_THE_ROW"
        assert verdict_for(_avail(4), True, True, 12, 12) == "DATACENTER_CAN_FILL_THE_ROW"

    leg("L20 the verdict answers served-first, ruler-second, never in between", t_verdict_ladder)

    def t_retired_word():
        # r2830: the word that read as a capability for a negative fact is gone for good.
        grid = []
        for n_full in (0, 1, 3, 4):
            for n_part in (0, 1, 3):
                for scored in (True, False):
                    for agrees in (True, False):
                        for cov in (6, 12):
                            grid.append(verdict_for(_avail(n_full, n_part), scored, agrees,
                                                    cov, 12))
        assert "DATACENTER_GAPS_THE_MISSING_DAYS" not in grid, grid
        # and no fill word may appear while the ruler was never scored
        unscored = [verdict_for(_avail(n, 4 - n), False, True, 6, 12) for n in (1, 2, 3)]
        assert not any("CAN_FILL" in v or "COVERS" in v for v in unscored), unscored

    leg("L21 an unscored ruler can never produce a fill word", t_retired_word)

    def t_facts_read_as_measured():
        facts = verdict_facts(_avail(1, 3), False, 0, 15, 4)
        assert "served 1 of 4" in facts[0], facts
        assert "asked 4" in facts[1] and "15 trading day(s)" in facts[1], facts
        assert "NEVER been compared" in facts[2], facts
        scored = verdict_facts(_avail(1, 3), True, 250, 15, 4)
        assert "250 overlap row(s)" in scored[2], scored

    leg("L22 the sentences carry the numbers they were measured with", t_facts_read_as_measured)

    def t_check_promises():
        base = {
            "panel_cutoff": "2026-11-20", "expected_latest_bar": "2026-11-20",
            "missing_trading_days": 0, "columns_total": len(PANEL_COLS) - 1,
            "absent_columns": ABSENT, "covered_columns": sorted(COVERED),
            "probed_days": 4, "servable_days_now": ["2026-12-11"],
            "overlap_rows_total": 0, "ruler_scored": False,
            "verdict": "DATACENTER_COVERS_PART_OF_THE_PROBED_GAP",
        }
        with tempfile.TemporaryDirectory() as tmp:
            _mk_panel(tmp, "000001", [{"date": "2026-11-20"}])
            old = globals()["PANEL_DIR"]
            globals()["PANEL_DIR"] = tmp
            try:
                rc, rep = check(dict(base))
                assert rc == 3 and any("ruler was never scored" in p for p in rep["problems"]), rep
                rc2, rep2 = check(dict(base, verdict="DATACENTER_GAPS_THE_MISSING_DAYS"))
                assert rc2 == 3 and any("retired verdict" in p for p in rep2["problems"]), rep2
                rc3, rep3 = check(dict(base, verdict="DATACENTER_UNVERIFIED_AGAINST_PANEL",
                                       servable_days_now=["2026-12-11", "2026-12-12"],
                                       probed_days=1))
                assert rc3 == 3 and any("more days than the probe asked" in p
                                        for p in rep3["problems"]), rep3
            finally:
                globals()["PANEL_DIR"] = old

    leg("L23 a published face cannot promise what it never measured", t_check_promises)

    def t_classify():
        assert classify_probe("ERR", 0, "RemoteDisconnected('...')") == "REFUSED"
        assert classify_probe("ERR", 0, "URLError(TimeoutError(...))") == "ERROR_OTHER"
        assert classify_probe(200, 0, None) == "NO_KLINES"
        assert classify_probe(200, 120, None) == "SERVES_ROWS"
        assert classify_probe(403, 0, None) == "HTTP_403"

    leg("L15 a refusal and an empty payload are different words", t_classify)

    def t_gap_coverage():
        rows = [{"date": "2026-11-21"}, {"date": "2026-11-24"}, {"date": "2026-12-04"}]
        got = gap_coverage(rows, ["2026-11-24", "2026-11-25", "2026-12-04"])
        assert got["covered"] == 2 and got["missing"] == ["2026-11-25"], got
        assert gap_coverage([], ["2026-11-24"])["covered"] == 0

    leg("L16 gap coverage counts the missing days, not just the newest row", t_gap_coverage)

    def t_market_of():
        assert market_of("600000") == "sh" and market_of("000001") == "sz"
        assert market_of("300750") == "sz" and market_of("830799") == "bj"

    leg("L17 the collector's market prefix is reused, not re-guessed", t_market_of)

    def t_check_matrix_stable():
        payload = {
            "panel_cutoff": "2026-11-20", "expected_latest_bar": "2026-12-04",
            "verdict": "PUSH2HIS_STABLE", "flake_ok_share": 0.5,
            "reachable_hosts": ["push2his.eastmoney.com"],
            "hosts_serving_the_gap": ["push2his.eastmoney.com"],
        }
        old = globals()["PANEL_DIR"]
        with tempfile.TemporaryDirectory() as tmp:
            _mk_panel(tmp, "000001", [{"date": "2026-11-20"}])
            cal = os.path.join(tmp, "cal.csv")
            with open(cal, "w", encoding="utf-8") as fh:
                fh.write("date\n2026-12-04\n")
            globals()["PANEL_DIR"] = tmp
            oldcal = globals()["CALENDAR"]
            globals()["CALENDAR"] = cal
            try:
                rc, rep = check_matrix(payload)
            finally:
                globals()["PANEL_DIR"] = old
                globals()["CALENDAR"] = oldcal
        assert rc == 3 and any("STABLE" in p for p in rep["problems"]), rep

    leg("L18 'stable' cannot be claimed below the flake bar", t_check_matrix_stable)

    def t_matrix_verdict():
        assert matrix_verdict(1.0, 1.0, True) == "PUSH2HIS_STABLE"
        assert matrix_verdict(0.33, 0.0, False) == "PUSH2HIS_FLAKY_BUT_REACHABLE"
        assert matrix_verdict(0.0, 0.5, True) == "PUSH2HIS_SERVES_BUT_COLLECTOR_LOOSES_THE_GAP"
        assert matrix_verdict(0.0, 0.0, False) == "PUSH2_FAMILY_REFUSES_EVERY_HOST"
        # the real reading this round produced: bare probe refused everywhere, the
        # collector's own request shape served the gap anyway
        assert matrix_verdict(0.33, 0.0, False) != "PUSH2_FAMILY_REFUSES_EVERY_HOST"

    leg("L19 the verdict follows the lane's own request shape", t_matrix_verdict)

    ok = sum(1 for _, good, _ in legs if good)
    for name, good, err in legs:
        print("[%s] %s%s" % ("PASS" if good else "FAIL", name, "" if good else " | " + err))
    print("selftest %d/%d" % (ok, len(legs)))
    return 0 if ok == len(legs) else 1


# -------------------------------------------------------------------------- cli


def main(argv):
    args = argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = args[0]
    if cmd == "--selftest":
        return selftest()
    if cmd == "--check":
        rc, rep = check()
        print(json.dumps(rep, ensure_ascii=False))
        return rc
    if cmd == "--check-matrix":
        rc, rep = check_matrix()
        print(json.dumps(rep, ensure_ascii=False))
        return rc
    if cmd == "hosts":
        try:
            payload = matrix()
        except Mechanism as exc:
            print(json.dumps({"ok": False, "mechanism_failure": str(exc)}, ensure_ascii=False))
            return 2
        os.makedirs(os.path.dirname(MATRIX_OUT), exist_ok=True)
        with open(MATRIX_OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(json.dumps({
            "panel_cutoff": payload["panel_cutoff"],
            "expected_latest_bar": payload["expected_latest_bar"],
            "missing_trading_days": payload["missing_trading_days"],
            "hosts": {h["host"]: [h["verdict"], h["last_day"]] for h in payload["hosts"]},
            "flake": "%d/%d" % (payload["flake_ok"], payload["flake_attempts"]),
            "collector_gap_samples": [
                [s["code"], s.get("covered"), s.get("gap_days")] for s in payload["collector_gap_samples"]
            ],
            "verdict": payload["verdict"],
            "out": os.path.relpath(MATRIX_OUT, ROOT),
        }, ensure_ascii=False, indent=1))
        return 0
    if cmd != "probe":
        print("unknown command %r (probe | --check | --selftest)" % cmd)
        return 2
    try:
        payload = probe()
    except Mechanism as exc:
        print(json.dumps({"ok": False, "mechanism_failure": str(exc)}, ensure_ascii=False))
        return 2
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps({
        "panel_cutoff": payload["panel_cutoff"],
        "expected_latest_bar": payload["expected_latest_bar"],
        "missing_trading_days": payload["missing_trading_days"],
        "availability": [(a["day"], a["count"], a["full_cross_section"]) for a in payload["availability"]],
        "field_verdicts": {k: v["verdict"] for k, v in payload["field_verdicts"].items()},
        "ratio_unit": payload["ratio_unit"].get("verdict"),
        "columns": "%d/%d" % (payload["columns_covered"], payload["columns_total"]),
        "verdict": payload["verdict"],
        "out": os.path.relpath(OUT, ROOT),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
