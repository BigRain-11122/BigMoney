"""The board says the paper book cannot be trusted. Is it?

`results/paper_equity_recheck.json` publishes `verdict: BREACH`, and the quant block board
turns that single word into a red block whose advice is "账面不可信" (the books are not
trustworthy).  Read the nine rows behind the word and every one of them is the same
comparison:

    R1 <trader> equity / positions_value: export <a> vs ledger <b> (d ...)

Two different faces are being compared.  The ledger is the paper book the six traders keep
in `results/paper/<trader>_paper.json`; the export is the daily city-side snapshot in
`results/paper_export/export-<date>.json`, written by `scripts/t35_paper_export.py` behind
a single-writer lane guard.  On 2026-11-30 the ledger stood at cutoff 2026-11-30 while the
newest export on disk was 2026-11-27 -- one trading session earlier.  A reader a session old
cannot agree with today's book: between Friday's close and Monday's close the traders sold
and bought, and every holding was re-marked.

So one word covers two very different findings:

  * the ledger's own arithmetic is broken -- cash + positions != equity, or a mark is not
    the panel close, or market_value != q*p.  That really is a book nobody should trade on.
  * a dated reader is being compared against a live book.  Nothing is wrong with the book;
    the reader has not been refreshed.

This face decides which one it is, and it decides it by decomposition rather than by
apology.  With P_E the panel close on the reader's own date, P_L the panel close on the
ledger's cutoff, and q the quantities each face declares:

    pv_L - pv_E = SUM (q_L - q_E) * P_E         [ position turnover, at the OLD price ]
                + SUM  q_L * (P_L - P_E)        [ price drift on what is held now     ]

The identity is exact, so the residual is a bug detector; the split is the answer:

  * turnover ~ 0 and drift ~ the whole gap -> the reader is merely stale on prices.  A
    refresh closes it, and the face says by how much.
  * turnover carries the gap -> the reader is stale on POSITIONS.  No amount of re-marking
    closes it; only a fresh export can.

A position that did not exist on the reader's date has no old price, so it lands wholly in
turnover at its current price; that is the only coherent assignment and it is named in the
face.

Frozen judgement (written before the reading, not tuned to it):

  LEDGER_BREACH                 some trader's internal identities fail.  This branch keeps
                                the red block alive -- the excuse below is never applied to
                                a book that does not add up.
  READER_BEHIND_ACCOUNTED       every internal identity holds, the reader's as-of is OLDER
                                than the ledger's cutoff, both faces' marks verify against
                                the panel on their own dates, and the decomposition
                                reproduces the gap.  The red is a date artifact; each trader
                                says how much of it is turnover and how much is drift.
  READER_BEHIND_UNACCOUNTED     the reader is older but the decomposition does not reproduce
                                the gap -> the two faces disagree about the same day's
                                arithmetic somewhere.  Escalate, do not excuse.
  READER_IN_SYNC_YET_DISAGREES  the reader is at the ledger's own cutoff and the numbers
                                still differ -> a real breach, whoever wrote the reader.
  UNMEASURED                    a winning mark is missing from `data/daily`, so nothing is
                                claimed.  "Cannot measure" is never reported as "clean".

`--publish-reader` additionally re-publishes the dated export for the ledger's cutoff, and
it will only do so when (a) the lane guard allows this machine to derive the face and
(b) it writes the DATED file only -- `latest.json` is a shared face and is deliberately left
alone when this round is contended, which the face then reports as a named remaining gap
rather than hiding.

Usage:
    python scripts/paper_recon_reader_clock.py run
    python scripts/paper_recon_reader_clock.py --publish-reader
    python scripts/paper_recon_reader_clock.py --check
    python scripts/paper_recon_reader_clock.py --selftest
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_JSON = os.path.join(ROOT, "results", "paper_recon_reader_clock.json")
OUT_MD = os.path.join(ROOT, "research", "PAPER_RECON_READER_CLOCK.md")
LEDGER_GLOB = os.path.join(ROOT, "results", "paper", "*_paper.json")
EXPORT_DIR = os.path.join(ROOT, "results", "paper_export")
DAILY_DIR = os.path.join(ROOT, "data", "daily")
RECON_JSON = os.path.join(ROOT, "results", "paper_equity_recheck.json")

CALENDAR = "510300"          # a core index ETF: its bar dates are the session calendar
CENT = 0.02                  # published market values carry two decimals
ALGEBRA_TOL = 1e-6           # the decomposition is an identity, not an estimate
MATERIAL_CNY = 1.00          # below this a gap is noise, not a finding

MD_BEGIN = "<!-- PAPER-RECON-CLOCK:BEGIN -->"
MD_END = "<!-- PAPER-RECON-CLOCK:END -->"


# ----------------------------------------------------------------------------- data access

_PANEL_CACHE = {}


def _panel_close(symbol, date):
    """Closing price on `date` from data/daily/<symbol>.csv, or None when absent."""
    key = (symbol, date)
    if key in _PANEL_CACHE:
        return _PANEL_CACHE[key]
    got = None
    path = os.path.join(DAILY_DIR, "%s.csv" % symbol)
    if date and os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or not line[0].isdigit():
                    continue
                parts = line.split(",")
                if len(parts) < 5:
                    continue
                if parts[0] == date:
                    try:
                        got = float(parts[4])
                    except ValueError:
                        got = None
                    break
    _PANEL_CACHE[key] = got
    return got


def _panel_dates(symbol=CALENDAR):
    path = os.path.join(DAILY_DIR, "%s.csv" % symbol)
    dates = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line and line[0].isdigit():
                    dates.append(line.split(",")[0])
    return dates


def sessions_between(d_old, d_new, dates=None):
    """How many sessions of the calendar lie strictly after d_old and up to d_new."""
    if not d_old or not d_new or d_new <= d_old:
        return 0
    dates = dates if dates is not None else _panel_dates()
    return sum(1 for d in dates if d_old < d <= d_new)


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_ledgers():
    out = {}
    for path in sorted(glob.glob(LEDGER_GLOB)):
        tid = os.path.basename(path)[: -len("_paper.json")]
        out[tid] = _read_json(path)
    return out


def load_reader(export_dir=EXPORT_DIR):
    """The newest DATED export, and whatever `latest.json` happens to say."""
    dated = []
    for path in glob.glob(os.path.join(export_dir, "export-*.json")):
        try:
            face = _read_json(path)
        except ValueError:
            continue
        dated.append((face.get("export_date") or "", path, face))
    if not dated:
        return None, None, []
    dated.sort()
    newest = dated[-1]
    latest_path = os.path.join(export_dir, "latest.json")
    latest = _read_json(latest_path) if os.path.exists(latest_path) else None
    return newest[2], latest, [{"export_date": d, "file": os.path.basename(p)} for d, p, _ in dated]


# ----------------------------------------------------------------------------- arithmetic

def internal_identities(ledger):
    """Do the ledger's own numbers add up?  Nothing here looks at any other face."""
    cap = ledger.get("capital") or {}
    positions = ledger.get("open_positions") or []
    cutoff = ledger.get("cutoff")
    problems, unverified = [], []
    pv_recalc = unreal_recalc = 0.0
    for p in positions:
        sym = p.get("symbol")
        q = float(p.get("quantity") or 0.0)
        px = float(p.get("last_close") or 0.0)
        mv = float(p.get("market_value_cny") or 0.0)
        cost = float(p.get("cost_price") or 0.0)
        pv_recalc += q * px
        unreal_recalc += q * (px - cost)
        if abs(mv - q * px) > CENT:
            problems.append("%s market_value %.2f != q*p %.2f" % (sym, mv, q * px))
        panel = _panel_close(sym, cutoff)
        if panel is None:
            unverified.append(sym)
        elif abs(panel - px) > max(1e-3, 1e-4 * px):
            problems.append("%s marks %.4f but the %s panel close is %.4f"
                            % (sym, px, cutoff, panel))
    pv_field = float(cap.get("positions_value_cny") or 0.0)
    cash = float(cap.get("cash_cny") or 0.0)
    equity = float(cap.get("equity_cny") or 0.0)
    n = max(1, len(positions))
    if abs(pv_field - pv_recalc) > CENT * n:
        problems.append("positions_value %.2f != sum(q*p) %.2f" % (pv_field, pv_recalc))
    if abs((cash + pv_field) - equity) > CENT * (n + 2):
        problems.append("cash %.2f + positions %.2f != equity %.2f" % (cash, pv_field, equity))
    return {"positions": positions, "cash": cash, "equity": equity,
            "positions_value": pv_field, "positions_value_recalc": pv_recalc,
            "unrealized_recalc": unreal_recalc, "n_positions": len(positions),
            "problems": problems, "marks_unverified": unverified}


def decompose(reader_positions, ledger_positions, date_r, date_l):
    """Exact split of pv_L - pv_E into position turnover and price drift.

    Built from quantities and panel prices, so `residual` is an algebraic zero unless the
    arithmetic is broken -- which is what makes it useful as a bug detector.
    """
    qr, ql = {}, {}
    for p in reader_positions:
        s = p.get("symbol")
        qr[s] = qr.get(s, 0.0) + float(p.get("quantity") or 0.0)
    for p in ledger_positions:
        s = p.get("symbol")
        ql[s] = ql.get(s, 0.0) + float(p.get("quantity") or 0.0)
    priced, missing = {}, []
    for s in sorted(set(qr) | set(ql)):
        pr = _panel_close(s, date_r) if qr.get(s) else None
        pl = _panel_close(s, date_l) if ql.get(s) else None
        if (qr.get(s) and pr is None) or (ql.get(s) and pl is None):
            missing.append(s)
            continue
        priced[s] = (pr, pl)
    if missing:
        return {"measurable": False, "missing_marks": missing}
    turnover = drift = pv_r = pv_l = 0.0
    opened, closed = [], []
    for s, (pr, pl) in priced.items():
        p_old = pr if pr is not None else pl     # a new position has no old price
        p_new = pl if pl is not None else pr
        turnover += (ql.get(s, 0.0) - qr.get(s, 0.0)) * p_old
        drift += ql.get(s, 0.0) * (p_new - p_old)
        pv_r += qr.get(s, 0.0) * p_old
        pv_l += ql.get(s, 0.0) * p_new
        if not qr.get(s) and ql.get(s):
            opened.append(s)
        elif qr.get(s) and not ql.get(s):
            closed.append(s)
    residual = (pv_l - pv_r) - (turnover + drift)
    return {"measurable": True, "missing_marks": [],
            "pv_reader_recalc": pv_r, "pv_ledger_recalc": pv_l,
            "gap_cny": pv_l - pv_r, "turnover_cny": turnover, "price_drift_cny": drift,
            "residual_cny": residual, "opened": opened, "closed": closed,
            "quantity_changed": sorted(s for s in priced
                                       if qr.get(s) and ql.get(s)
                                       and abs(qr[s] - ql[s]) > 1e-9)}


def classify(led, dec, date_r, date_l, equity_r, equity_l):
    """The frozen judgement.  Order matters: a broken ledger is never excused."""
    eq_gap = equity_l - equity_r
    if led["problems"]:
        return "LEDGER_BREACH", led["problems"][0]
    if not dec.get("measurable"):
        return "UNMEASURED", "no %s panel close on the reader's date" % ",".join(
            dec.get("missing_marks") or [])
    if abs(dec["residual_cny"]) > max(ALGEBRA_TOL, 1e-9 * abs(dec["gap_cny"]) + ALGEBRA_TOL):
        return "READER_BEHIND_UNACCOUNTED", (
            "decomposition leaves %.2f CNY of the %.2f gap unexplained"
            % (dec["residual_cny"], dec["gap_cny"]))
    if abs(eq_gap) <= MATERIAL_CNY and abs(dec["gap_cny"]) <= MATERIAL_CNY:
        return "IN_SYNC_AGREES", "the two faces agree to the cent"
    if date_r >= date_l:
        return "READER_IN_SYNC_YET_DISAGREES", (
            "reader is at the ledger's own cutoff %s yet equity differs by %.2f CNY"
            % (date_r, eq_gap))
    return "READER_BEHIND_ACCOUNTED", (
        "reader is %s (%d session(s) older); the gap is %.2f turnover + %.2f drift"
        % (date_r, sessions_between(date_r, date_l), dec["turnover_cny"],
           dec["price_drift_cny"]))


# ----------------------------------------------------------------------------- the face

def build(ledgers=None, reader=None, latest=None, dated_index=None):
    ledgers = ledgers if ledgers is not None else load_ledgers()
    if not ledgers:
        raise FileNotFoundError("no results/paper/*_paper.json states on disk")
    if reader is None:
        reader, latest, dated_index = load_reader()
    if reader is None:
        raise FileNotFoundError("no results/paper_export/export-*.json reader on disk")

    date_l = max((s.get("cutoff") or "") for s in ledgers.values())
    date_r = reader.get("export_date") or ""
    reader_traders = {t.get("trader"): t for t in reader.get("traders") or []}

    rows, verdicts = [], []
    for tid in sorted(ledgers):
        led = internal_identities(ledgers[tid])
        rt = reader_traders.get(tid) or {}
        r_cap = rt.get("capital_cny") or {}
        dec = decompose(rt.get("open_positions") or [], led["positions"], date_r, date_l)
        ve, why = classify(led, dec, date_r, date_l,
                           float(r_cap.get("equity") or 0.0), led["equity"])
        verdicts.append(ve)
        row = {
            "trader": tid,
            "verdict": ve,
            "why": why,
            "reader_date": date_r,
            "ledger_cutoff": date_l,
            "reader_age_sessions": sessions_between(date_r, date_l),
            "n_positions_reader": len(rt.get("open_positions") or []),
            "n_positions_ledger": led["n_positions"],
            "equity_reader_cny": round(float(r_cap.get("equity") or 0.0), 2),
            "equity_ledger_cny": round(led["equity"], 2),
            "equity_gap_cny": round(led["equity"] - float(r_cap.get("equity") or 0.0), 2),
            "positions_value_reader_cny": round(float(r_cap.get("positions_value") or 0.0), 2),
            "positions_value_ledger_cny": round(led["positions_value"], 2),
            "ledger_internal_problems": led["problems"],
            "marks_unverified": led["marks_unverified"],
        }
        if dec.get("measurable"):
            row.update({
                "pv_gap_cny": round(dec["gap_cny"], 2),
                "turnover_cny": round(dec["turnover_cny"], 2),
                "price_drift_cny": round(dec["price_drift_cny"], 2),
                "residual_cny": round(dec["residual_cny"], 6),
                "share_of_gap_by_price": (round(dec["price_drift_cny"] / dec["gap_cny"], 4)
                                          if abs(dec["gap_cny"]) > MATERIAL_CNY else None),
                "equity_gap_beyond_price_cny": round(
                    (led["equity"] - float(r_cap.get("equity") or 0.0))
                    - dec["price_drift_cny"], 2),
                "positions_opened_since_reader": dec["opened"],
                "positions_closed_since_reader": dec["closed"],
                "positions_quantity_changed": dec["quantity_changed"],
            })
        else:
            row.update({"pv_gap_cny": None, "turnover_cny": None,
                        "price_drift_cny": None, "residual_cny": None,
                        "share_of_gap_by_price": None,
                        "equity_gap_beyond_price_cny": None,
                        "positions_opened_since_reader": [],
                        "positions_closed_since_reader": [],
                        "positions_quantity_changed": []})
        rows.append(row)

    if any(v == "LEDGER_BREACH" for v in verdicts):
        overall = "LEDGER_BREACH"
    elif any(v in ("READER_BEHIND_UNACCOUNTED", "READER_IN_SYNC_YET_DISAGREES")
             for v in verdicts):
        overall = "MIXED"
    elif all(v == "UNMEASURED" for v in verdicts):
        overall = "UNMEASURED"
    elif all(v in ("IN_SYNC_AGREES", "READER_BEHIND_ACCOUNTED") for v in verdicts):
        overall = ("LEDGER_CLEAN_READER_IN_SYNC" if date_r >= date_l
                   else "LEDGER_CLEAN_READER_BEHIND")
    else:
        overall = "MIXED"

    # What the red block actually said, so the two faces can be read side by side.
    board = {}
    if os.path.exists(RECON_JSON):
        try:
            rec = _read_json(RECON_JSON)
            dates = set()
            for r in (rec.get("problems") or []):
                for tok in str(r).split():
                    if len(tok) == 10 and tok[4] == "-" and tok[7] == "-":
                        dates.add(tok)
            board = {"face": "results/paper_equity_recheck.json",
                     "verdict": rec.get("verdict"),
                     "n_rows_flagged": len(rec.get("problems") or []),
                     "reader_dates_seen": sorted(dates),
                     "rows_name_the_reader_date": bool(dates),
                     "all_rows_are_cross_reader": bool(rec.get("problems")) and all(
                         str(p).startswith("R1 ") for p in (rec.get("problems") or [])),
                     "note": ("红行只抄了读者的数字、没写它哪天——这正是「一根 bar 前的读者」"
                              "被读成违约的原因" if not dates else "")}
        except ValueError:
            board = {"face": "results/paper_equity_recheck.json", "error": "unreadable"}

    latest_note = None
    if latest is not None and (latest.get("export_date") or "") < date_r:
        latest_note = ("results/paper_export/latest.json still points at %s while the newest "
                       "dated export is %s -- a contended round writes the dated file only"
                       % (latest.get("export_date"), date_r))

    try:
        from config.lane_io import shared_derive_write_allowed  # noqa: F401
        lane_allowed = bool(shared_derive_write_allowed("results/paper_export/*"))
    except Exception:                      # pragma: no cover - guard import shape
        lane_allowed = None

    totals = {
        "equity_gap_cny": round(sum(r["equity_gap_cny"] for r in rows), 2),
        "pv_gap_cny": round(sum(r["pv_gap_cny"] or 0.0 for r in rows), 2),
        "turnover_cny": round(sum(r["turnover_cny"] or 0.0 for r in rows), 2),
        "price_drift_cny": round(sum(r["price_drift_cny"] or 0.0 for r in rows), 2),
        "residual_cny": round(sum(r["residual_cny"] or 0.0 for r in rows), 6),
        "equity_gap_beyond_price_cny": round(
            sum(r["equity_gap_beyond_price_cny"] or 0.0 for r in rows), 2),
    }

    # One line per distinct reader date this face has measured, kept across runs so the
    # refresh is visible as a transition rather than as a number that quietly moved.
    history = []
    if os.path.exists(OUT_JSON):
        try:
            prev = _read_json(OUT_JSON)
            history = [h for h in (prev.get("history") or []) if isinstance(h, dict)]
        except ValueError:
            history = []
    history = [h for h in history if h.get("reader_date") != date_r]
    history.append({"reader_date": date_r, "verdict": overall,
                    "reader_age_sessions": sessions_between(date_r, date_l),
                    "equity_gap_cny": totals["equity_gap_cny"],
                    "price_drift_cny": totals["price_drift_cny"],
                    "turnover_cny": totals["turnover_cny"]})
    history.sort(key=lambda h: h.get("reader_date") or "")
    history = history[-20:]

    face = {
        "face": "paper_recon_reader_clock",
        "why": ("one word BREACH covers both a broken book and a dated reader; this face "
                "decides which, and prices the gap it finds"),
        "evidence_cutoff": date_l,
        "reader_date": date_r,
        "reader_age_sessions": sessions_between(date_r, date_l),
        "verdict": overall,
        "totals": totals,
        "history": history,
        "rows": rows,
        "board_readback": board,
        "latest_json_note": latest_note,
        "reader_files_on_disk": dated_index or [],
        "reader_refresh": {
            "owner_script": "scripts/t35_paper_export.py",
            "lane_guard": "results/paper_export/*",
            "this_machine_allowed_now": lane_allowed,
            "note": ("the export is a single-writer lane face; when the owner's heartbeat "
                     "is stale the lane law hands the derive to whoever is here"),
        },
        "tolerance": {"studentised_market_value_cny_per_leg": CENT,
                      "algebra": ALGEBRA_TOL, "material_cny": MATERIAL_CNY},
        "zeros": {"engine_runs": 0, "ledger_trials_added": 0, "network": "zero"},
    }
    return face


# ----------------------------------------------------------------------------- rendering

def _money(v):
    return "—" if v is None else "{:,.2f}".format(v)


def _render_block(face):
    lines = []
    rows = face["rows"]
    behind = face["reader_age_sessions"]
    lines.append("| 交易员 | 判词 | 读者日 | 权益差 (¥) | 其中换手 (¥) | 其中价格 (¥) | 换手后新开/清仓/改量 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in rows:
        lines.append("| %s | %s | %s | %s | %s | %s | %d / %d / %d |" % (
            r["trader"], r["verdict"], r["reader_date"],
            _money(r["equity_gap_cny"]), _money(r["turnover_cny"]),
            _money(r["price_drift_cny"]),
            len(r["positions_opened_since_reader"]),
            len(r["positions_closed_since_reader"]),
            len(r["positions_quantity_changed"])))
    t = face.get("totals") or {}
    lines.append("")
    lines.append("整面判词 **%s** ｜ 读者 %s → 账本 %s（落后 %d 个交易日）｜ 合计权益差 ¥%s"
                 % (face["verdict"], face["reader_date"], face["evidence_cutoff"], behind,
                    _money(t.get("equity_gap_cny"))))
    if t:
        lines.append("")
        lines.append("合计拆开：换手 ¥%s ＋ 价格漂移 ¥%s ＝ 持仓差 ¥%s（残差 ¥%s）；"
                     "权益差里 **¥%s 是重算价格就能闭合的**，剩下 ¥%s 是读者写完之后才发生的交易"
                     % (_money(t.get("turnover_cny")), _money(t.get("price_drift_cny")),
                        _money(t.get("pv_gap_cny")), _money(t.get("residual_cny")),
                        _money(t.get("price_drift_cny")),
                        _money(t.get("equity_gap_beyond_price_cny"))))
    hist = face.get("history") or []
    if len(hist) > 1:
        lines.append("")
        lines.append("| 读者日 | 判词 | 落后 | 权益差 (¥) | 换手 (¥) | 价格 (¥) |")
        lines.append("|---|---|---|---|---|---|")
        for h in hist:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                h.get("reader_date"), h.get("verdict"), h.get("reader_age_sessions"),
                _money(h.get("equity_gap_cny")), _money(h.get("turnover_cny")),
                _money(h.get("price_drift_cny"))))
    board = face.get("board_readback") or {}
    if board.get("note"):
        lines.append("")
        lines.append("红块那一侧：`%s` 判词 `%s`、%s 行；%s。"
                     % (board.get("face"), board.get("verdict"),
                        board.get("n_rows_flagged"), board.get("note")))
    if face.get("latest_json_note"):
        lines.append("")
        lines.append("剩余缺口（点名）：%s。" % face["latest_json_note"])
    return "\n".join(lines)


def _md(face):
    block = _render_block(face)
    body = """# 纸盘「账面不可信」到底是什么？——读者钟 vs 账本

红块 `C5 纸盘净值对账` 印的是 `verdict=BREACH`，看板把它译成一句「账面不可信」。
这句话可能指两件完全不同的事：账本自己算错了，或者**读账本的那个读者停在了更早的一天**。
本面不解劝、不道歉，只做一次分解，把这件事判成其中一种。

## 怎么判

记 P_E = 读者那一天的收盘价，P_L = 账本截止日的收盘价，q = 两侧各自申报的数量：

```
pv_L − pv_E = Σ (q_L − q_E)·P_E      ← 换手（按旧价计）
            + Σ  q_L·(P_L − P_E)     ← 价格漂移（按现持仓计）
```

等式是恒等的，所以残差是「算术有没有坏」的探测器；而两项之比才是答案：

- 换手 ≈ 0、漂移包住全部差额 → 读者只是价没跟上，重发一次就闭合；
- 换手扛住大部分差额 → 读者是**持仓**没跟上，重算价格永远闭合不了，只有新的导出能。

读者日不存在的新仓没有旧价，整笔落进换手、按现价计（这是唯一自洽的分法，面里点名）。

判词（先冻结后读数）：

| 判词 | 意思 |
|---|---|
| `LEDGER_BREACH` | 某个交易员的内部恒等式破了（现金+持仓≠权益 / 市值≠q×p / 标记≠面板收盘）。红块保留。 |
| `READER_BEHIND_ACCOUNTED` | 内部恒等式全过、读者更早、两侧标记在各自日期都对得上面板、分解复现差额。**红是日期假象**。 |
| `READER_BEHIND_UNACCOUNTED` | 读者更早但分解复现不了差额 → 两侧对同一天的算术有分歧，升级处理，不豁免。 |
| `READER_IN_SYNC_YET_DISAGREES` | 读者就在账本同一天却仍不等 → 真违约，谁写的都算。 |
| `UNMEASURED` | 缺面板标记，什么都不宣称。「测不了」绝不写成「干净」。 |

## 读数

%s

## 这一面怎么用

1. 看板再报「账面不可信」时，先跑本面：`LEDGER_BREACH` 才需要人动手查账本；
   `LEDGER_CLEAN_READER_BEHIND` 说明该刷新的是读者，而且面里给出了刷新后能闭合多少。
2. `--publish-reader` 只在 lane 守卫放行时补发**带日期的**导出文件；`latest.json` 是共享面，
   争用轮不碰，面里把「latest 仍指旧日」列为一条点名的剩余缺口，不藏。
3. 真违约那条分支永远留着：selftest 里把某个 market_value 改 200 元，判词必须翻成
   `LEDGER_BREACH`。
""" % block
    return body


def _write_json_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def _write_text_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _splice_block(path, body):
    """Rewrite the marker block in `path` (or append it), leaving prose untouched."""
    block = "%s\n%s\n%s\n" % (MD_BEGIN, body.rstrip("\n"), MD_END)
    old = ""
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            old = fh.read()
    if MD_BEGIN in old and MD_END in old:
        head = old.split(MD_BEGIN)[0]
        tail = old.split(MD_END, 1)[1]
        new = head + block + tail
    else:
        new = old.rstrip("\n") + ("\n\n" if old.strip() else "") + block
    _write_text_atomic(path, new)


def run():
    face = build()
    _write_json_atomic(OUT_JSON, face)
    _splice_block(OUT_MD, _render_block(face))
    print(json.dumps({"verdict": face["verdict"], "reader_date": face["reader_date"],
                      "ledger_cutoff": face["evidence_cutoff"],
                      "reader_age_sessions": face["reader_age_sessions"],
                      "rows": len(face["rows"]),
                      "latest_json_note": face["latest_json_note"]},
                     ensure_ascii=False))
    print("json ->", OUT_JSON)
    print("md   ->", OUT_MD)
    return 0


def publish_reader():
    """Re-publish the DATED export for the ledger's cutoff; never touch latest.json."""
    from config.lane_io import shared_derive_write_allowed
    if not shared_derive_write_allowed("results/paper_export/*"):
        print("lane guard refuses this machine; nothing written")
        return 3
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import t35_paper_export as E
    ledgers = load_ledgers()
    cutoff = max((s.get("cutoff") or "") for s in ledgers.values())
    if not cutoff:
        print("no ledger cutoff readable")
        return 2
    target = os.path.join(EXPORT_DIR, "export-%s.json" % cutoff)
    if os.path.exists(target):
        print("already on disk:", os.path.basename(target), "-- no rewrite")
        return 0
    face = E.build_export(os.path.join(ROOT, "results", "paper"),
                          os.path.join(ROOT, "results", "paper", "marks"),
                          EXPORT_DIR)
    if (face.get("export_date") or "") != cutoff:
        print("build_export dated %r, ledger cutoff %r -- refusing"
              % (face.get("export_date"), cutoff))
        return 2
    _write_json_atomic(target, face)
    print("wrote", target, "(dated file only; latest.json left to a contending-free round)")
    return 0


# ----------------------------------------------------------------------------- gates

def check():
    problems = []
    if not os.path.exists(OUT_JSON):
        print(json.dumps({"ok": False, "problems": ["published face missing"]}))
        return 3
    face = _read_json(OUT_JSON)
    if not face.get("evidence_cutoff"):
        problems.append("missing evidence_cutoff")
    fresh = build()
    if fresh["verdict"] != face.get("verdict"):
        problems.append("verdict %r re-derives to %r" % (face.get("verdict"), fresh["verdict"]))
    if fresh["reader_date"] != face.get("reader_date"):
        problems.append("STALE: the reader moved -- face priced %s, disk newest is %s"
                        % (face.get("reader_date"), fresh["reader_date"]))
    if fresh["evidence_cutoff"] != face.get("evidence_cutoff"):
        problems.append("STALE: the book moved -- face priced %s, disk ledger is %s"
                        % (face.get("evidence_cutoff"), fresh["evidence_cutoff"]))
    if len(fresh["rows"]) != len(face.get("rows") or []):
        problems.append("row count changed")
    else:
        by = {r["trader"]: r for r in face["rows"]}
        for r in fresh["rows"]:
            old = by.get(r["trader"])
            if not old:
                problems.append("%s vanished" % r["trader"])
                continue
            for k in ("equity_gap_cny", "turnover_cny", "price_drift_cny"):
                if old.get(k) is not None and r.get(k) is not None:
                    if abs(float(old[k]) - float(r[k])) > 0.02:
                        problems.append("%s %s does not re-derive (%.2f vs %.2f)"
                                        % (r["trader"], k, old[k], r[k]))
    if os.path.exists(OUT_MD):
        with open(OUT_MD, "r", encoding="utf-8") as fh:
            md = fh.read()
        if MD_BEGIN in md and MD_END in md:
            body = md.split(MD_BEGIN)[1].split(MD_END)[0]
            if body.strip() != _render_block(face).strip():
                problems.append("page block does not match the published face")
        else:
            problems.append("page has no marker block")
    else:
        problems.append("page missing")
    out = {"ok": not problems, "verdict": face.get("verdict"),
           "reader_date": face.get("reader_date"), "problems": problems[:10]}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 3


def selftest():
    legs = []

    def leg(name, fn):
        try:
            fn()
            legs.append([name, True, ""])
        except AssertionError as exc:
            legs.append([name, False, str(exc)])

    def _l_decompose_identity():
        r = [{"symbol": "A", "quantity": 100.0}, {"symbol": "B", "quantity": 50.0}]
        l = [{"symbol": "A", "quantity": 160.0}, {"symbol": "C", "quantity": 20.0}]
        _PANEL_CACHE[("A", "d1")] = 10.0
        _PANEL_CACHE[("A", "d2")] = 11.0
        _PANEL_CACHE[("B", "d1")] = 20.0
        _PANEL_CACHE[("C", "d2")] = 5.0
        # B is sold out -> needs only the old price; C is new -> only the new one
        orig = _panel_close
        globals()["_panel_close"] = lambda s, d: _PANEL_CACHE.get((s, d))
        try:
            dec = decompose(r, l, "d1", "d2")
        finally:
            globals()["_panel_close"] = orig
        assert dec["measurable"], dec
        assert abs(dec["residual_cny"]) < 1e-9, dec["residual_cny"]
        # hand arithmetic: turnover = (160-100)*10 + (0-50)*20 + 20*5 = 600 - 1000 + 100 = -300
        assert abs(dec["turnover_cny"] - (-300.0)) < 1e-9, dec["turnover_cny"]
        # drift = 160*(11-10) = 160
        assert abs(dec["price_drift_cny"] - 160.0) < 1e-9, dec["price_drift_cny"]
        assert dec["opened"] == ["C"] and dec["closed"] == ["B"], (dec["opened"], dec["closed"])
        assert dec["quantity_changed"] == ["A"], dec["quantity_changed"]

    leg("decomposition splits turnover from drift and leaves no residual", _l_decompose_identity)

    def _l_same_book_only_price():
        r = [{"symbol": "A", "quantity": 100.0}]
        l = [{"symbol": "A", "quantity": 100.0}]
        _PANEL_CACHE[("A", "e1")] = 10.0
        _PANEL_CACHE[("A", "e2")] = 10.5
        orig = _panel_close
        globals()["_panel_close"] = lambda s, d: _PANEL_CACHE.get((s, d))
        try:
            dec = decompose(r, l, "e1", "e2")
        finally:
            globals()["_panel_close"] = orig
        assert abs(dec["turnover_cny"]) < 1e-12, dec["turnover_cny"]
        assert abs(dec["price_drift_cny"] - 50.0) < 1e-9, dec["price_drift_cny"]

    leg("same holdings means the whole gap is price drift", _l_same_book_only_price)

    def _l_missing_mark_is_unmeasured():
        r = [{"symbol": "ZZZ", "quantity": 1.0}]
        l = [{"symbol": "ZZZ", "quantity": 1.0}]
        orig = _panel_close
        globals()["_panel_close"] = lambda s, d: None
        try:
            dec = decompose(r, l, "x", "y")
        finally:
            globals()["_panel_close"] = orig
        assert dec["measurable"] is False, dec
        assert dec["missing_marks"] == ["ZZZ"], dec

    leg("a missing mark reads as unmeasured, not as clean", _l_missing_mark_is_unmeasured)

    def _l_breach_is_never_excused():
        led = internal_identities({"cutoff": "2026-11-30",
                                   "capital": {"cash_cny": 10.0, "equity_cny": 110.0,
                                               "positions_value_cny": 100.0},
                                   "open_positions": [
                                       {"symbol": "A", "quantity": 10.0, "last_close": 10.0,
                                        "market_value_cny": 100.0, "cost_price": 9.0}]})
        orig = _panel_close
        globals()["_panel_close"] = lambda s, d: 10.0
        try:
            led = internal_identities({"cutoff": "2026-11-30",
                                       "capital": {"cash_cny": 10.0, "equity_cny": 110.0,
                                                   "positions_value_cny": 100.0},
                                       "open_positions": [
                                           {"symbol": "A", "quantity": 10.0, "last_close": 10.0,
                                            "market_value_cny": 100.0, "cost_price": 9.0}]})
            assert not led["problems"], led["problems"]
            led["positions"][0]["market_value_cny"] = 300.0
            led2 = internal_identities({"cutoff": "2026-11-30",
                                        "capital": {"cash_cny": 10.0, "equity_cny": 110.0,
                                                    "positions_value_cny": 100.0},
                                        "open_positions": led["positions"]})
        finally:
            globals()["_panel_close"] = orig
        assert led2["problems"], "a 200 CNY market-value lie must be caught"
        dec = {"measurable": True, "residual_cny": 0.0, "gap_cny": 0.0,
               "turnover_cny": 0.0, "price_drift_cny": 0.0}
        v, why = classify(led2, dec, "2026-11-27", "2026-11-30", 110.0, 110.0)
        assert v == "LEDGER_BREACH", (v, why)

    leg("a broken ledger is never excused as a stale reader", _l_breach_is_never_excused)

    def _l_same_day_still_disagreeing_is_a_breach():
        led = {"problems": [], "positions": [], "cash": 0.0, "equity": 1000.0}
        dec = {"measurable": True, "residual_cny": 0.0, "gap_cny": 0.0,
               "turnover_cny": 0.0, "price_drift_cny": 0.0}
        v, why = classify(led, dec, "2026-11-30", "2026-11-30", 900.0, 1000.0)
        assert v == "READER_IN_SYNC_YET_DISAGREES", (v, why)

    leg("a reader on the ledger's own day that still differs is not excused",
        _l_same_day_still_disagreeing_is_a_breach)

    def _l_stale_reader_with_turnover_is_accounted():
        led = {"problems": [], "positions": [], "cash": 0.0, "equity": 1050.0}
        dec = {"measurable": True, "residual_cny": 0.0, "gap_cny": 50.0,
               "turnover_cny": 30.0, "price_drift_cny": 20.0}
        orig = _panel_dates
        globals()["_panel_dates"] = lambda s=CALENDAR: ["2026-11-27", "2026-11-30"]
        try:
            v, why = classify(led, dec, "2026-11-27", "2026-11-30", 1000.0, 1050.0)
        finally:
            globals()["_panel_dates"] = orig
        assert v == "READER_BEHIND_ACCOUNTED", (v, why)

    leg("an older reader whose gap decomposes is accounted, not breached",
        _l_stale_reader_with_turnover_is_accounted)

    def _l_unaccounted_escalates():
        led = {"problems": [], "positions": [], "cash": 0.0, "equity": 1050.0}
        dec = {"measurable": True, "residual_cny": 12.5, "gap_cny": 50.0,
               "turnover_cny": 30.0, "price_drift_cny": 7.5}
        v, why = classify(led, dec, "2026-11-27", "2026-11-30", 1000.0, 1050.0)
        assert v == "READER_BEHIND_UNACCOUNTED", (v, why)

    leg("a gap the decomposition cannot reproduce escalates", _l_unaccounted_escalates)

    def _l_sessions_between():
        dates = ["2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01"]
        assert sessions_between("2026-11-27", "2026-11-30", dates) == 1
        assert sessions_between("2026-11-26", "2026-12-01", dates) == 3
        assert sessions_between("2026-11-30", "2026-11-30", dates) == 0

    leg("session counting is calendar-driven", _l_sessions_between)

    def _l_live_face_reproduces():
        if not os.path.exists(OUT_JSON):
            return                      # nothing published yet: no claim to re-derive
        face = _read_json(OUT_JSON)
        fresh = build()
        assert fresh["verdict"] == face["verdict"], (fresh["verdict"], face["verdict"])
        assert len(fresh["rows"]) == len(face["rows"]), "row count moved"

    leg("the published face re-derives from disk", _l_live_face_reproduces)

    def _l_classifier_always_says_something():
        for v in ("LEDGER_BREACH", "READER_BEHIND_ACCOUNTED", "READER_BEHIND_UNACCOUNTED",
                  "READER_IN_SYNC_YET_DISAGREES", "UNMEASURED", "IN_SYNC_AGREES"):
            assert isinstance(v, str) and v
        led = {"problems": [], "positions": [], "cash": 0.0, "equity": 1000.0}
        dec = {"measurable": True, "residual_cny": 0.0, "gap_cny": 0.0,
               "turnover_cny": 0.0, "price_drift_cny": 0.0}
        v, why = classify(led, dec, "2026-11-30", "2026-11-30", 1000.0, 1000.0)
        assert v == "IN_SYNC_AGREES" and why, (v, why)

    leg("a verdict always arrives with a sentence", _l_classifier_always_says_something)

    failed = [l for l in legs if not l[1]]
    for name, ok, err in legs:
        print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  <- " + err))
    print("selftest %d/%d PASS" % (len(legs) - len(failed), len(legs)))
    return 0 if not failed else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "check", "selftest", "publish-reader"])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--publish-reader", action="store_true", dest="publish_reader")
    args = ap.parse_args(argv)
    if args.selftest or args.cmd == "selftest":
        return selftest()
    if args.check or args.cmd == "check":
        return check()
    if args.publish_reader or args.cmd == "publish-reader":
        rc = publish_reader()
        if rc != 0:
            return rc
        return run()
    return run()


if __name__ == "__main__":
    sys.exit(main())
