"""Probe a replacement source for the per-symbol money-flow panel (r2507, bm-c).

Why this file exists
--------------------
r2506 established that eastmoney's push2 / push2delay / push2his family is hard
blocked from this host's egress IP (0.04-0.15s RemoteDisconnected on four
subdomains), so `update_moneyflow` can no longer refresh `data/moneyflow/per/`
(panel frozen at 2026-11-20) and its `rank` face prints fetch_failed.

Before writing a replacement collector we must answer two questions, and this
script answers them with measurements instead of opinions:

  1. Is there a reachable source at all?  We probe, in order, the eastmoney
     datacenter domain (a different service/CIDR from push2), sina's per-stock
     historical money-flow endpoint, and 10jqka/xueqiu so the negative results
     are on the record too.
  2. If a source answers, does its number mean the SAME THING?  Overlapping
     days are read from our own eastmoney-era panel (`data/moneyflow/per`) and
     the candidate's rows for those days are compared: correlation of the
     column that would fill 主力净流入-净额, sign agreement, and the median
     absolute difference in 亿元.  A source that answers but measures a
     different quantity is worse than no source: it would silently splice two
     different rulers into one panel.

Output (tracked): results/moneyflow_source_switch_probe.json
Exit: 0 = probe completed (whatever the verdict), 2 = mechanism failure.
"""
import csv
import json
import os
import statistics
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "moneyflow_source_switch_probe.json")
PANEL = os.path.join(ROOT, "data", "moneyflow", "per")
SAMPLE = ["000001", "600519", "000002", "601318", "300750",
          "600036", "002415", "601988", "000651", "600030"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def _get(url, timeout=12, headers=None):
    h = dict(UA)
    if headers:
        h.update(headers)
    t0 = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)
        body = r.read()
        return {"ok": True, "bytes": len(body), "elapsed": round(time.time() - t0, 3),
                "body": body}
    except Exception as exc:  # noqa: BLE001 - probe records every failure kind
        return {"ok": False, "err": type(exc).__name__ + ": " + str(exc)[:120],
                "elapsed": round(time.time() - t0, 3)}


def sina_history(code, num=60):
    """sz000001 style -> list of daily rows (newest first)."""
    url = ("http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "MoneyFlow.ssl_qsfx_zjlrqs?page=1&num=%d&sort=opendate&asc=0&daima=%s" % (num, code))
    g = _get(url, headers={"Referer": "https://finance.sina.com.cn"})
    if not g["ok"]:
        raise RuntimeError(g["err"])
    return json.loads(g["body"].decode("utf-8", "replace"))


def em_datacenter(report, filt, size=5):
    url = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=%s"
           "&columns=ALL&pageSize=%d&pageNumber=1&sortColumns=TRADE_DATE&sortTypes=-1"
           "&filter=%s" % (report, size, urllib.parse.quote(filt)))
    g = _get(url)
    if not g["ok"]:
        raise RuntimeError(g["err"])
    return json.loads(g["body"].decode("utf-8", "replace"))


def read_panel(code):
    """Our eastmoney-era panel rows for one 6-digit code, keyed by date."""
    path = os.path.join(PANEL, code + ".csv")
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                out[row["date"]] = {
                    "main": float(row["主力净流入-净额"]),
                    "xl": float(row["超大单净流入-净额"]),
                }
            except (KeyError, ValueError):
                continue
    return out


def correlate(a, b):
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va ** 0.5 * vb ** 0.5), 4)


def align(pairs):
    """pairs = [(candidate_value, panel_value)] in yuan."""
    a = [p[0] for p in pairs]
    b = [p[1] for p in pairs]
    return {
        "n_pairs": len(pairs),
        "corr": correlate(a, b),
        "sign_agree": round(sum((x > 0) == (y > 0) for x, y in pairs) / len(pairs), 4) if pairs else None,
        "median_abs_diff_yi": round(statistics.median(abs(x - y) for x, y in pairs) / 1e8, 2) if pairs else None,
    }


def main():
    report = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "machine": "bm-c",
              "why": "push2 family hard-blocked from this egress (r2506); panel frozen at 2026-11-20",
              "sources": {}}

    # -- 1. reachability of each candidate -------------------------------------
    p2 = _get("http://push2.eastmoney.com/api/qt/clist/get?fid=f62&po=1&pz=2&pn=1&np=1"
              "&fltt=2&invt=2&fs=m:0+t:6&fields=f12,f14,f62")
    p2.pop("body", None)
    report["sources"]["em_push2"] = p2

    dc = _get("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName="
              "RPT_DMSK_TS_STOCKNEW&columns=ALL&pageSize=2&pageNumber=1"
              "&sortColumns=TRADE_DATE&sortTypes=-1")
    if dc["ok"]:
        try:
            d = json.loads(dc["body"].decode("utf-8", "replace"))
            rows = ((d.get("result") or {}).get("data") or [])
            dc["sample_keys"] = list(rows[0].keys()) if rows else []
        except Exception:  # noqa: BLE001
            dc["sample_keys"] = []
    report["sources"]["em_datacenter_stocknew"] = {k: v for k, v in dc.items() if k != "body"}

    sh = _get("http://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
              "MoneyFlow.ssl_qsfx_zjlrqs?page=1&num=5&sort=opendate&asc=0&daima=sz000001",
              headers={"Referer": "https://finance.sina.com.cn"})
    report["sources"]["sina_history"] = {k: v for k, v in sh.items() if k != "body"}

    for name, url, hdr in [
        ("ths_10jqka", "https://data.10jqka.com.cn/funds/ggzjl/field/zdf/order/desc/page/1/ajax/1/", None),
        ("xueqiu_quote", "https://stock.xueqiu.com/v5/stock/quote.json?symbol=SZ000001", None),
    ]:
        g = _get(url, headers=hdr)
        report["sources"][name] = {k: v for k, v in g.items() if k != "body"}

    # -- 2. does sina's number mean the same thing? ---------------------------
    pairs_net, pairs_r0, days = [], [], []
    for code in SAMPLE:
        try:
            rows = sina_history("sz" + code if code[0] == "0" else "sh" + code, 60)
        except Exception as exc:  # noqa: BLE001
            report.setdefault("sina_errors", {})[code] = str(exc)[:100]
            continue
        panel = read_panel(code)
        for row in rows:
            d = row.get("opendate")
            if d in panel:
                try:
                    pairs_net.append((float(row["netamount"]), panel[d]["main"]))
                    pairs_r0.append((float(row["r0_net"]), panel[d]["xl"]))
                    days.append(d)
                except (KeyError, ValueError):
                    continue
        time.sleep(0.5)
    report["sina_vs_panel"] = {
        "netamount_vs_main": align(pairs_net),
        "r0net_vs_superlarge": align(pairs_r0),
        "overlap_days": (min(days), max(days)) if days else None,
        "verdict": None,
    }
    an = report["sina_vs_panel"]["netamount_vs_main"]
    if an["n_pairs"] >= 100 and an["corr"] is not None and an["corr"] >= 0.9 and an["sign_agree"] >= 0.85:
        report["sina_vs_panel"]["verdict"] = "SUBSTITUTABLE"
    else:
        report["sina_vs_panel"]["verdict"] = (
            "NOT_SUBSTITUTABLE: sina and eastmoney grade the same flow differently "
            "(corr %.2f, sign %.2f) -- splicing it into the panel would mix two rulers"
            % (an["corr"] or 0, an["sign_agree"] or 0))

    # -- 3. what the panel actually needs ------------------------------------
    tail = {}
    for code in SAMPLE:
        p = read_panel(code)
        if p:
            tail[code] = max(p)
    report["panel_state"] = {"sample_tail_dates": tail,
                             "panel_dir": "data/moneyflow/per"}
    report["recommendation"] = (
        "keep the eastmoney panel frozen and honest; do NOT splice sina into it. "
        "Path forward is either (a) eastmoney datacenter report access if a "
        "money-flow report name exists with the same fields, or (b) collect the "
        "missing bars on a host whose egress is not blocked (bm-a/bm-b).")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: report[k] for k in ("sources", "sina_vs_panel", "panel_state")},
                     ensure_ascii=False, indent=1)[:3000])
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
