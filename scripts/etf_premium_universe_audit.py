#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""etf_premium_universe_audit -- was the missing premium a data hole or a criterion?

WHY THIS FILE EXISTS
--------------------
r2780 left one red on the board: `etf_book_premium_leak` printed
`status = NO_IOPV_SNAPSHOT`.  Two very different stories fit that word:

  * the ticket's session board had not been written yet when the face was read -- a
    lag between two writers on the same chain, which heals itself; or
  * the board that WAS written no longer carries the name the ticket wants -- a hole
    in the snapshot universe, which does not heal by waiting.

The two cost different money and call for different repairs, and "wait one more day"
cannot tell them apart.  This face answers the card's question from the files alone:
for every session on disk, which names left the board, and did those names trade that
session?

WHAT THE FILES SAY (2026-12-07 .. 2026-12-11)
---------------------------------------------
The fallback board (sina, because the EM hosts refuse this host) is fetched in batches
of 80.  On 2026-12-08 exactly 80 names left the snapshot and 78 of them printed a
12-08 daily bar; on 12-09 exactly 80 more left and 79 of them printed a 12-09 bar.  The
two batches do not overlap.  Because the fallback universe was read from the NEWEST
snapshot, a name lost by one bad batch could never be requested again: 1,669 -> 1,589
-> 1,509 and flat thereafter.  The ticket's own first leg, 512040 (价值ETF富国), was in
the 12-08 batch; its daily bar kept printing and the source still answers for it today
(the `--probe` receipt), but our board stopped asking.

So the answer is: data plane, in two layers -- the missing SESSION snapshot is a
writer-ordering lag (heals when `etf_premium` lands), while the missing NAME is a
self-feeding universe (does not heal without a code change).  The code change lives in
`etf_premium_sina.py` (retry a failed batch; universe = union of the snapshots on
disk).  This face keeps the receipt, so the next decay is visible the day it happens
instead of being discovered by a red smoke leg three days later.

WHAT IT IS NOT
--------------
Not a re-pricing, not a re-selection, not a rewrite of any published snapshot.  The
old sessions keep the rows they were published with; the audit prices the HOLE, not a
hypothetical fuller board.

MODES
-----
  run       write results/etf_premium_universe_audit.json
  --probe   additionally ask sina about the ticket's missing legs (one request) and
            record whether the source still prints them -- evidence, not a snapshot
  --probe-all  the same question for every name the latest board lost, so the
            recoverable share is a number instead of a hope
  --check   re-derive every published count and the verdict from the same files;
            STALE when a snapshot moved under the face (the chain pays the refresh),
            CHECK FAILED when the numbers disagree on the same inputs (r1934)
  --selftest offline legs over synthetic boards (this file's own contract)

Exit codes: 0 ok / 2 cannot build (no snapshots) / 3 refused or drift.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

SNAP_DIR = os.path.join(ROOT, "data", "etf_premium", "snap")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
TICKET_DIR = os.path.join(ROOT, "results", "etf_book_order")
PREMIUM_LEAK_FACE = os.path.join(ROOT, "results", "etf_book_premium_leak.json")
OUT_JSON = os.path.join(ROOT, "results", "etf_premium_universe_audit.json")

ARTIFACT = "etf_premium_universe_audit"

# ---- frozen criteria (declared before the first run; --check echoes them back) ----
LOSS_TRADED_MIN_SHARE = 0.5   # >= half the names that vanished traded that session
TICKET_SHARE_WARN_PCT = 10.0  # a missing leg carrying >=10% of the order is named

CRITERIA = {
    "loss_traded_min_share": LOSS_TRADED_MIN_SHARE,
    "ticket_share_warn_pct": TICKET_SHARE_WARN_PCT,
}

VERDICT_SELF_FEEDING = "UNIVERSE_DECAY_IS_SELF_FEEDING"
VERDICT_LEGIT_SHRINK = "UNIVERSE_SHRANK_WITHOUT_TRADING"
VERDICT_STABLE = "UNIVERSE_STABLE"
VERDICT_NO_TICKET = "NO_TICKET"


# --------------------------------------------------------------------------------- io
def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def session_files(snap_dir=SNAP_DIR):
    """[(session, path)] in session order; a zero-byte file is not a snapshot."""
    out = []
    for p in sorted(glob.glob(os.path.join(snap_dir, "*.csv"))):
        try:
            if os.path.getsize(p) <= 0:
                continue
        except OSError:
            continue
        out.append((os.path.basename(p)[:-4], p))
    return out


def load_codes(path):
    """The code set of one snapshot.  `code` is the lane's own column (zfill 6)."""
    import pandas as pd
    df = pd.read_csv(path, usecols=["code"], dtype={"code": str})
    return set(df["code"].astype(str).str.zfill(6))


def inputs_digest(snap_dir=SNAP_DIR):
    """(sha16 over the snapshot bytes, n_files).  Content, not mtime (r2602 family)."""
    h = hashlib.sha256()
    files = session_files(snap_dir)
    for name, path in files:
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        h.update(b"\0")
    return h.hexdigest()[:16], len(files)


def daily_prefix(code):
    c = str(code).zfill(6)
    if not c.isdigit():
        return None
    if c[0] in ("5", "6", "9"):
        return "sh" + c
    if c[0] in ("1", "2", "3"):
        return "sz" + c
    return None


def traded_on(code, day, daily_dir=DAILY_DIR):
    """Did this name print a bar on `day`?  True/False, or None when there is no panel.

    Read-only over data/daily; a missing panel is "unknown", never "did not trade"
    (r98/E192: absent is not zero).
    """
    pre = daily_prefix(code)
    if not pre:
        return None
    p = os.path.join(daily_dir, "%s.csv" % pre)
    if not os.path.exists(p):
        return None
    want = str(day)[:10]
    with open(p, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith(want):
                return True
    return False


# ------------------------------------------------------------------------------ facts
def history(frames):
    """[{session, codes}] -> per-session facts, given as pure data (selftest-able)."""
    rows = []
    prev = None
    lost_so_far = set()
    recovered = []
    for item in frames:
        sess = item["session"]
        codes = set(item["codes"])
        if prev is None:
            lost, gained = set(), set()
        else:
            lost = prev - codes
            gained = codes - prev
        back = sorted(gained & lost_so_far) if lost_so_far else []
        if back:
            recovered.append({"session": sess, "names": back})
        lost_so_far |= lost
        rows.append({
            "session": sess,
            "n": len(codes),
            "lost_vs_prev": len(lost),
            "gained_vs_prev": len(gained),
            "names_lost": sorted(lost),
            "names_gained": sorted(gained),
        })
        prev = codes
    return rows, sorted(lost_so_far), recovered


def annotate_traded(rows, traded_fn):
    """Add `lost_traded` / `lost_traded_share_pct` to every session with a loss.

    `traded_fn(code, session)` is injected so the selftest can answer without disk.
    """
    for r in rows:
        lost = r.get("names_lost") or []
        if not lost:
            r["lost_traded"] = 0
            r["lost_untraded"] = 0
            r["lost_unknown"] = 0
            r["lost_traded_share_pct"] = None
            continue
        yes = no = unk = 0
        for c in lost:
            t = traded_fn(c, r["session"])
            if t is True:
                yes += 1
            elif t is False:
                no += 1
            else:
                unk += 1
        r["lost_traded"] = yes
        r["lost_untraded"] = no
        r["lost_unknown"] = unk
        r["lost_traded_share_pct"] = round(100.0 * yes / len(lost), 2)
    return rows


def verdict_of(rows, recovered):
    """The three words, recomputed from the rows -- never read from the payload."""
    if not rows:
        return VERDICT_STABLE
    latest_n = rows[-1]["n"]
    max_row = max(rows, key=lambda r: r["n"])
    loss_events = [r for r in rows if (r.get("lost_vs_prev") or 0) > 0]
    traded_events = [r for r in loss_events
                     if (r.get("lost_traded_share_pct") is not None
                         and r["lost_traded_share_pct"] >= 100.0 * LOSS_TRADED_MIN_SHARE)]
    if latest_n >= max_row["n"]:
        return VERDICT_STABLE
    if traded_events and not recovered:
        return VERDICT_SELF_FEEDING
    if loss_events:
        return VERDICT_LEGIT_SHRINK
    return VERDICT_STABLE


def ticket_facts(ticket_path=None):
    """The newest order ticket -> (path, session, legs, missing-vs-latest handled by caller)."""
    if ticket_path is None:
        cands = [p for p in sorted(glob.glob(os.path.join(TICKET_DIR, "TICKET-*.json")))
                 if not p.endswith("-card.json")]
        if not cands:
            return None
        ticket_path = cands[-1]
    d = _load_json(ticket_path)
    order = ((d.get("ticket") or {}).get("order")) or []
    legs = []
    for leg in order:
        legs.append({
            "symbol": str(leg.get("symbol") or "").zfill(6),
            "amount_cny": float(leg.get("amount") or 0.0),
            "weight": leg.get("weight"),
        })
    return {
        "path": os.path.relpath(ticket_path, ROOT).replace("\\", "/"),
        "session": str(d.get("evidence_cutoff") or "")[:10],
        "legs": legs,
        "book_amount_cny": float(((d.get("ticket") or {}).get("book_amount")) or 0.0),
    }


def ticket_coverage(ticket, latest_codes):
    """Which ticket legs the latest snapshot cannot price, and how much of the order they carry."""
    if not ticket:
        return None
    total = ticket.get("book_amount_cny") or sum(l["amount_cny"] for l in ticket["legs"])
    missing = []
    for leg in ticket["legs"]:
        if leg["symbol"] not in latest_codes:
            share = (100.0 * leg["amount_cny"] / total) if total else None
            missing.append({"symbol": leg["symbol"],
                            "amount_cny": round(leg["amount_cny"], 2),
                            "share_pct": (round(share, 4) if share is not None else None)})
    unpriced = round(sum(m["amount_cny"] for m in missing), 2)
    return {
        "n_legs": len(ticket["legs"]),
        "n_missing": len(missing),
        "missing": missing,
        "unpriced_amount_cny": unpriced,
        "unpriced_share_pct": (round(100.0 * unpriced / total, 4) if total else None),
        "order_amount_cny": round(total, 2),
    }


def probe_missing(missing, target_session, chunk=80):
    """Ask the same fallback endpoint: does the source still print these names?

    Evidence only.  It does not write a snapshot and does not re-price a published one.
    `missing` items are {symbol, amount_cny}; a name with no ticket amount still gets a
    price/NAV reading, just no CNY line.
    """
    if not missing:
        return None
    import etf_premium_sina as S
    syms = [S.sina_symbol(m["symbol"]) for m in missing]
    syms = [s for s in syms if s]
    if not syms:
        return None
    nav_syms = ["fu_" + s[2:] for s in syms]
    quotes, navs, errors = {}, {}, []
    for i in range(0, len(syms), chunk):
        try:
            quotes.update(S.parse_quote(S._get(syms[i:i + chunk])))
        except Exception as exc:                                  # noqa: BLE001
            errors.append("quote[%d]: %s: %s" % (i // chunk, type(exc).__name__, str(exc)[:100]))
        try:
            navs.update(S.parse_quote(S._get(nav_syms[i:i + chunk])))
        except Exception as exc:                                  # noqa: BLE001
            errors.append("nav[%d]: %s: %s" % (i // chunk, type(exc).__name__, str(exc)[:100]))
    if not quotes and errors:
        return {"status": "probe_failed", "errors": errors}
    out = {}
    for m in missing:
        sym = S.sina_symbol(m["symbol"])
        q = S.split_quote(quotes.get(sym, "")) if quotes.get(sym) else None
        n = S.split_nav(navs.get("fu_" + sym[2:], "")) if navs.get("fu_" + sym[2:]) else None
        price = q[1] if q else None
        session = q[3] if q else None
        nav = n[1] if n else None
        nav_session = n[3] if n else None
        prem = None
        if price and nav:
            prem = (price / nav - 1.0) * 100.0
        amt = m.get("amount_cny")
        out[m["symbol"]] = {
            "session_seen": session,
            "source_still_prints": session == str(target_session)[:10],
            "price": price,
            "nav": nav,
            "nav_session": nav_session,
            "premium_pct": (round(prem, 4) if prem is not None else None),
            "premium_paid_cny": (round(prem / 100.0 * amt, 2)
                                 if (prem is not None and amt is not None) else None),
        }
    return {"status": "ok", "asof": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "legs": out, "errors": errors}


def build_face(probe=False, probe_all=False):
    files = session_files()
    if not files:
        return None
    frames = []
    for sess, path in files:
        frames.append({"session": sess, "codes": load_codes(path)})
    rows, lost_ever, recovered = history(frames)
    rows = annotate_traded(rows, lambda c, d: traded_on(c, d))
    latest = rows[-1]
    latest_codes = frames[-1]["codes"]
    lost_now = [c for c in lost_ever if c not in latest_codes]
    ticket = ticket_facts()
    cov = ticket_coverage(ticket, latest_codes)
    probe_out = (probe_missing(cov["missing"], latest["session"])
                 if (probe and cov and cov["missing"]) else None)
    probe_all_out = None
    if probe_all and lost_now:
        pa = probe_missing([{"symbol": c, "amount_cny": None} for c in lost_now],
                           latest["session"])
        if pa and pa.get("status") == "ok":
            legs = pa["legs"]
            printed = [k for k, v in legs.items() if v["source_still_prints"]]
            pa["summary"] = {
                "n_probed": len(legs),
                "n_still_prints": len(printed),
                "n_not_printed": len(legs) - len(printed),
                "recoverable_share_pct": (round(100.0 * len(printed) / len(lost_now), 2)
                                          if lost_now else None),
                "examples": sorted(printed)[:8],
            }
        probe_all_out = pa
    verdict = verdict_of(rows, recovered)
    face_pointer = None
    if os.path.exists(PREMIUM_LEAK_FACE):
        try:
            pl = _load_json(PREMIUM_LEAK_FACE)
            face_pointer = {
                "path": os.path.relpath(PREMIUM_LEAK_FACE, ROOT).replace("\\", "/"),
                "ticket": pl.get("ticket"),
                "verdict": pl.get("verdict"),
                "premium_paid_cny": ((pl.get("totals") or {}).get("premium_paid_cny")),
                "n_unverifiable": ((pl.get("totals") or {}).get("n_unverifiable")),
            }
        except (OSError, ValueError):
            face_pointer = None
    digest, n_files = inputs_digest()
    max_row = max(rows, key=lambda r: r["n"])
    payload = {
        "artifact": ARTIFACT,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_cutoff": latest["session"],
        "criteria": dict(CRITERIA),
        "inputs": {"snapshots_sha": digest, "snapshots_n": n_files},
        "universe": {
            "sessions": len(rows),
            "first_session": rows[0]["session"],
            "latest_session": latest["session"],
            "latest_n": latest["n"],
            "max_n": max_row["n"],
            "max_session": max_row["session"],
            "decay_n": max_row["n"] - latest["n"],
            "decay_pct": (round(100.0 * (max_row["n"] - latest["n"]) / max_row["n"], 4)
                          if max_row["n"] else None),
            "names_lost_ever": len(lost_ever),
            "names_lost_still_missing": len(lost_now),
            "names_recovered": sum(len(r["names"]) for r in recovered),
        },
        "sessions": [{k: r[k] for k in
                      ("session", "n", "lost_vs_prev", "gained_vs_prev",
                       "lost_traded", "lost_untraded", "lost_unknown",
                       "lost_traded_share_pct")} for r in rows],
        "loss_events": [
            {"session": r["session"], "lost": r["lost_vs_prev"],
             "lost_traded": r["lost_traded"], "lost_untraded": r["lost_untraded"],
             "lost_unknown": r["lost_unknown"],
             "lost_traded_share_pct": r["lost_traded_share_pct"],
             "names": r["names_lost"]}
            for r in rows if r["lost_vs_prev"] > 0
        ],
        "recoveries": recovered,
        "ticket": cov,
        "ticket_source": (ticket or {}).get("path"),
        "probe": probe_out,
        "probe_all": probe_all_out,
        "face_at_build": face_pointer,
        "verdict": verdict,
        "verdict_reason": _reason(verdict, rows, lost_now),
        "rulers": {
            "universe": "code sets of data/etf_premium/snap/<session>.csv, in session order",
            "traded": "a name traded on the session it vanished when data/daily/<prefix><code>.csv "
                      "carries that date; a missing panel is unknown, never 'did not trade'",
            "money": "only the ticket legs the latest board cannot price; amounts are the "
                     "ticket's own, never a hypothetical fuller board",
        },
    }
    return payload


def _reason(verdict, rows, lost_now):
    if verdict == VERDICT_SELF_FEEDING:
        ev = [r for r in rows if (r.get("lost_traded_share_pct") or 0.0)
              >= 100.0 * LOSS_TRADED_MIN_SHARE]
        worst = ", ".join("%s lost %d (%s%% traded)" %
                          (r["session"], r["lost_vs_prev"], r["lost_traded_share_pct"])
                          for r in ev)
        return ("the board lost names that traded on the day they vanished and never got "
                "them back; the fallback universe is read from the newest snapshot, so a "
                "lost batch cannot be requested again (%s)" % worst)
    if verdict == VERDICT_LEGIT_SHRINK:
        return ("the board shrank, but the names that left did not trade that session -- "
                "a suspension or a delisting is a legitimate shrink, not a fetch hole")
    if verdict == VERDICT_STABLE:
        return "the latest board is not smaller than the largest one on disk"
    return ""


# ------------------------------------------------------------------------------- check
def check(path=OUT_JSON):
    if not os.path.exists(path):
        print("[check] no published face at %s" % path)
        return 2
    face = _load_json(path)
    fails = []
    if face.get("artifact") != ARTIFACT:
        fails.append("artifact %r != %r" % (face.get("artifact"), ARTIFACT))
    if face.get("criteria") != CRITERIA:
        fails.append("criteria echo %r != constants %r" % (face.get("criteria"), CRITERIA))
    digest, n_files = inputs_digest()
    stored = face.get("inputs") or {}
    if stored.get("snapshots_sha") != digest or stored.get("snapshots_n") != n_files:
        print("[check] STALE snapshots moved under this face (%r/%r -> %r/%r)"
              % (stored.get("snapshots_sha"), stored.get("snapshots_n"), digest, n_files))
        return 3
    # recompute every published count from the same files, then the verdict from them
    files = session_files()
    frames = [{"session": s, "codes": load_codes(p)} for s, p in files]
    rows, lost_ever, recovered = history(frames)
    rows = annotate_traded(rows, lambda c, d: traded_on(c, d))
    stored_sessions = face.get("sessions") or []
    if len(stored_sessions) != len(rows):
        fails.append("sessions published %d != files %d"
                     % (len(stored_sessions), len(rows)))
    for got, want in zip(rows, stored_sessions):
        for k in ("session", "n", "lost_vs_prev", "gained_vs_prev",
                  "lost_traded", "lost_untraded", "lost_unknown"):
            if got[k] != want.get(k):
                fails.append("%s %s: published %r != recomputed %r"
                             % (got["session"], k, want.get(k), got[k]))
    latest_codes = frames[-1]["codes"] if frames else set()
    cov = ticket_coverage(ticket_facts(), latest_codes)
    stored_cov = face.get("ticket") or {}
    if cov is None:
        fails.append("no ticket on disk but the face published a ticket block")
    else:
        if cov["n_missing"] != stored_cov.get("n_missing"):
            fails.append("ticket n_missing %r != recomputed %r"
                         % (stored_cov.get("n_missing"), cov["n_missing"]))
        if abs((cov["unpriced_amount_cny"] or 0.0)
               - (stored_cov.get("unpriced_amount_cny") or 0.0)) > 0.02:
            fails.append("ticket unpriced CNY %.2f != recomputed %.2f"
                         % (stored_cov.get("unpriced_amount_cny") or 0.0,
                            cov["unpriced_amount_cny"]))
        if [m["symbol"] for m in cov["missing"]] != \
                [m.get("symbol") for m in (stored_cov.get("missing") or [])]:
            fails.append("ticket missing legs %r != recomputed %r"
                         % ([m.get("symbol") for m in (stored_cov.get("missing") or [])],
                            [m["symbol"] for m in cov["missing"]]))
    word = verdict_of(rows, recovered)
    if word != face.get("verdict"):
        fails.append("verdict %r recomputes to %r" % (face.get("verdict"), word))
    # the probe is a receipt of one moment; it is re-derived only for arithmetic, never re-run
    probe = face.get("probe") or {}
    for sym, leg in ((probe.get("legs") or {}) if probe.get("status") == "ok" else {}).items():
        prem, paid = leg.get("premium_pct"), leg.get("premium_paid_cny")
        if prem is None or paid is None:
            continue
        amt = None
        for m in (cov["missing"] if cov else []):
            if m["symbol"] == sym:
                amt = m["amount_cny"]
        if amt is not None and abs(round(prem / 100.0 * amt, 2) - paid) > 0.02:
            fails.append("probe %s premium CNY %.2f != premium*amount %.2f"
                         % (sym, paid, prem / 100.0 * amt))
    # the all-names probe is a receipt too: its summary must equal its own legs, and
    # every name it asked about must be one the published loss events named
    pa = face.get("probe_all") or {}
    if pa.get("status") == "ok":
        legs = pa.get("legs") or {}
        summ = pa.get("summary") or {}
        printed = sum(1 for v in legs.values() if v.get("source_still_prints"))
        if summ.get("n_probed") != len(legs) or summ.get("n_still_prints") != printed:
            fails.append("probe_all summary %r != its own legs (%d probed, %d printed)"
                         % (summ, len(legs), printed))
        named = set()
        for ev in (face.get("loss_events") or []):
            named.update(ev.get("names") or [])
        stray = sorted(set(legs) - named)
        if stray:
            fails.append("probe_all asked about names no loss event carries: %s"
                         % ",".join(stray[:5]))
    if fails:
        print("[check] CHECK FAILED")
        for f in fails:
            print("  - " + f)
        return 1
    uni = face.get("universe") or {}
    print("[check] CHECK OK sessions=%d latest=%s n=%d max=%d decay=%d verdict=%s"
          % (uni.get("sessions"), uni.get("latest_session"), uni.get("latest_n"),
             uni.get("max_n"), uni.get("decay_n"), word))
    return 0


# ---------------------------------------------------------------------------- selftest
def selftest():
    legs = []
    bad = []

    def leg(name, cond, info=""):
        legs.append(name)
        if not cond:
            bad.append("%s %s" % (name, info))

    # L1 counts and the two directional sets
    rows, lost_ever, rec = history([
        {"session": "2026-01-05", "codes": ["a", "b", "c"]},
        {"session": "2026-01-06", "codes": ["a", "b"]},
        {"session": "2026-01-07", "codes": ["a", "b", "d"]},
    ])
    leg("L1 lost/gained counts follow the code sets", rows[1]["lost_vs_prev"] == 1
        and rows[1]["gained_vs_prev"] == 0 and rows[2]["gained_vs_prev"] == 1
        and rows[2]["lost_vs_prev"] == 0)
    leg("L1b lost_ever keeps a name that never returned", lost_ever == ["c"])

    # L2 a traded loss is a fetch hole; an untraded one is a legitimate shrink
    rows2 = annotate_traded([dict(r) for r in rows], lambda c, d: c == "c")
    leg("L2 a vanished name that traded that day is counted", rows2[1]["lost_traded"] == 1
        and rows2[1]["lost_traded_share_pct"] == 100.0)
    rows3 = annotate_traded([dict(r) for r in rows], lambda c, d: False)
    leg("L2b an untraded vanish is a suspension, not a fetch hole",
        rows3[1]["lost_traded"] == 0 and rows3[1]["lost_untraded"] == 1)

    # L3 the self-feeding verdict needs decay + a traded loss + no recovery
    rows4 = annotate_traded(history([
        {"session": "1", "codes": list("abcde")},
        {"session": "2", "codes": list("abc")},
    ])[0], lambda c, d: c in ("d", "e"))
    leg("L3 decay with traded losses and no recovery -> self-feeding",
        verdict_of(rows4, []) == VERDICT_SELF_FEEDING)
    leg("L3b decay whose losses did not trade -> legitimate shrink",
        verdict_of(annotate_traded(history([
            {"session": "1", "codes": list("abcde")},
            {"session": "2", "codes": list("abc")},
        ])[0], lambda c, d: False), []) == VERDICT_LEGIT_SHRINK)
    leg("L3c a name that comes back breaks the self-feeding verdict",
        verdict_of(annotate_traded(history([
            {"session": "1", "codes": list("abcde")},
            {"session": "2", "codes": list("abc")},
            {"session": "3", "codes": list("abcde")},
        ])[0], lambda c, d: c in ("d", "e")), [{"session": "3", "names": ["d", "e"]}])
        == VERDICT_STABLE)
    leg("L3d a flat board is stable", verdict_of([
        {"session": "1", "n": 5, "lost_vs_prev": 0, "gained_vs_prev": 0,
         "lost_traded_share_pct": None}], []) == VERDICT_STABLE)

    # L4 recovery detection reads the same sets
    _r, _l, rec2 = history([
        {"session": "1", "codes": ["a", "b", "c"]},
        {"session": "2", "codes": ["a", "b"]},
        {"session": "3", "codes": ["a", "b", "c"]},
    ])
    leg("L4 a returning name is recorded as a recovery", rec2 == [{"session": "3",
                                                                  "names": ["c"]}])

    # L5 ticket coverage prices the hole in the ticket's own money
    cov = ticket_coverage({"book_amount_cny": 400.0, "legs": [
        {"symbol": "510300", "amount_cny": 100.0},
        {"symbol": "512040", "amount_cny": 300.0},
    ]}, {"510300"})
    leg("L5 a missing leg is priced off the ticket's own amount",
        cov["n_missing"] == 1 and cov["missing"][0]["symbol"] == "512040"
        and cov["unpriced_amount_cny"] == 300.0 and cov["unpriced_share_pct"] == 75.0)

    # L6 a missing daily panel is unknown, not "did not trade"
    leg("L6 no panel -> unknown, never a suspension", traded_on("512040", "2026-12-08",
                                                               daily_dir="__nope__") is None)
    leg("L6b a non-numeric code gets no invented prefix", daily_prefix("ABCDEF") is None)

    # L7 the criteria echo is what the check compares
    leg("L7 criteria echo is the same dict the check compares",
        json.loads(json.dumps(CRITERIA)) == CRITERIA)

    print("selftest: %d/%d PASS" % (len(legs) - len(bad), len(legs)))
    for b in bad:
        print("[FAIL] " + b)
    return 0 if not bad else 1


# --------------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest"])
    ap.add_argument("--probe", action="store_true",
                    help="ask sina about the ticket's missing legs (evidence only)")
    ap.add_argument("--probe-all", action="store_true",
                    help="additionally ask sina about every name the latest board lost")
    args = ap.parse_args(argv)
    if args.cmd == "selftest":
        return selftest()
    if args.cmd == "check":
        return check()
    face = build_face(probe=args.probe, probe_all=args.probe_all)
    if face is None:
        print("no snapshots under %s" % SNAP_DIR)
        return 2
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=1)
    # the all-names probe is an investigation receipt, not a daily reading: keep it in
    # its own file so a routine chain cycle (which probes only the ticket's legs) does
    # not overwrite the one day someone asked the full question
    if args.probe_all and face.get("probe_all"):
        pa_path = os.path.join(ROOT, "results", "etf_premium_universe_probe_all.json")
        pa = {"artifact": "etf_premium_universe_probe_all",
              "session": face["evidence_cutoff"],
              "lost_still_missing": (face.get("universe") or {}).get("names_lost_still_missing"),
              "probe": face["probe_all"]}
        with open(pa_path, "w", encoding="utf-8") as f:
            json.dump(pa, f, ensure_ascii=False, indent=1)
        print("wrote %s" % os.path.relpath(pa_path, ROOT))
    uni = face["universe"]
    print("universe %d sessions: %d -> %d (max %d @ %s), decay %d (%.2f%%)"
          % (uni["sessions"], uni["max_n"], uni["latest_n"], uni["max_n"],
             uni["max_session"], uni["decay_n"], uni["decay_pct"] or 0.0))
    for ev in face["loss_events"]:
        print("  %s lost %d (traded %d, untraded %d, unknown %d)"
              % (ev["session"], ev["lost"], ev["lost_traded"], ev["lost_untraded"],
                 ev["lost_unknown"]))
    cov = face.get("ticket") or {}
    if cov:
        print("ticket %s: %d/%d legs unpriced = CNY %.2f (%.2f%% of the order)%s"
              % (face["ticket_source"], cov["n_missing"], cov["n_legs"],
                 cov["unpriced_amount_cny"], cov["unpriced_share_pct"] or 0.0,
                 (", probe: " + ", ".join(
                     "%s %s%%" % (s, (l.get("premium_pct")))
                     for s, l in ((face.get("probe") or {}).get("legs") or {}).items()))
                 if (face.get("probe") or {}).get("status") == "ok" else ""))
    print("verdict: %s" % face["verdict"])
    pa = (face.get("probe_all") or {}).get("summary")
    if pa:
        print("probe-all: %d/%d lost names still print the session (%.2f%%) e.g. %s"
              % (pa["n_still_prints"], pa["n_probed"], pa["recoverable_share_pct"] or 0.0,
                 ",".join(pa["examples"][:5])))
    print("wrote %s" % os.path.relpath(OUT_JSON, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
